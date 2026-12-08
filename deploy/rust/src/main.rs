use banira_maintenance::host::{Docker, Error, Instance, Result, fail, lock, private_umask};
use banira_maintenance::operations::{self, Adopt, Install};
use banira_maintenance::source::{Channel, Source};
use clap::{Parser, Subcommand, ValueEnum};
use serde_json::{Value, json};
use std::io::{self, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

/// Maintain a Banira Docker Compose instance.
#[derive(Parser)]
#[command(version)]
struct Cli {
    #[arg(long, global = true)]
    root: Option<PathBuf>,
    #[arg(long, global = true, help = "Print a versioned JSON response")]
    json: bool,
    #[arg(long, global = true)]
    require_attestation: bool,
    #[command(subcommand)]
    command: Operation,
}

#[derive(Subcommand)]
enum Operation {
    /// Install a new instance.
    Install(Install),
    /// Adopt a legacy release without replacing its data.
    Adopt(Adopt),
    /// Check the published channel.
    CheckUpdate {
        #[arg(long, value_enum, default_value = "stable")]
        channel: Channel,
    },
    /// Report running and desired state.
    Status,
    /// Check origins, Docker, database and worker health.
    Doctor,
    /// Create and verify a database and attachment backup.
    Backup {
        #[arg(long)]
        output: Option<PathBuf>,
    },
    /// Preview removal of aged, unneeded snapshots.
    PruneBackups {
        #[arg(long)]
        keep_days: Option<u32>,
        #[arg(long)]
        apply: bool,
        #[arg(long)]
        yes: bool,
    },
    /// Read recent redacted logs.
    Logs {
        #[arg(value_enum)]
        service: Option<LogService>,
    },
    /// Restart the stack or a fixed service.
    Restart {
        #[arg(value_enum)]
        service: Option<Service>,
        #[arg(long)]
        yes: bool,
    },
    /// Create an administrator interactively.
    CreateAdmin { username: String },
}

#[derive(Clone, Copy, ValueEnum)]
enum Service {
    App,
    Worker,
    Resources,
    Caddy,
}

impl Service {
    fn name(self) -> &'static str {
        match self {
            Self::App => "app",
            Self::Worker => "worker",
            Self::Resources => "resources",
            Self::Caddy => "caddy",
        }
    }
}

#[derive(Clone, Copy, ValueEnum)]
enum LogService {
    App,
    Worker,
    Resources,
    Caddy,
    Updater,
}

impl LogService {
    fn name(self) -> &'static str {
        match self {
            Self::App => Service::App.name(),
            Self::Worker => Service::Worker.name(),
            Self::Resources => Service::Resources.name(),
            Self::Caddy => Service::Caddy.name(),
            Self::Updater => "updater",
        }
    }
}

fn confirmed(prompt: &str, yes: bool) -> Result<()> {
    if yes {
        return Ok(());
    }
    if io::stdin().is_terminal() {
        eprint!("{prompt} [y/N] ");
        io::stderr().flush()?;
        let mut line = String::new();
        io::stdin().read_line(&mut line)?;
        if line.trim().eq_ignore_ascii_case("y") {
            return Ok(());
        }
    }
    Err(Error::with_message(
        "CONFIRMATION_REQUIRED",
        3,
        "Explicit confirmation is required",
    ))
}

fn root(options: &Cli) -> Result<Instance> {
    if let Some(root) = &options.root {
        return Instance::new(root);
    }
    let binary = std::env::current_exe()?;
    let installed = binary
        .parent()
        .filter(|parent| {
            parent.file_name().is_some_and(|name| name == "bin")
                && parent
                    .parent()
                    .is_some_and(|root| root.join("config/instance.json").is_file())
        })
        .and_then(Path::parent);
    let home = std::env::var_os("HOME").ok_or_else(|| Error::new("HOME_UNAVAILABLE", 3))?;
    Instance::new(installed.unwrap_or(Path::new(&home).join("banira").as_path()))
}

fn execute(instance: &Instance, cli: &Cli) -> Result<(Value, u8)> {
    let operation = &cli.command;
    match operation {
        Operation::Install(args) => {
            return Ok((
                operations::install(instance, args, cli.require_attestation)?,
                0,
            ));
        }
        Operation::Adopt(args) => {
            return Ok((
                operations::adopt(instance, args, cli.require_attestation)?,
                0,
            ));
        }
        _ => {}
    }
    let settings = instance.settings()?;
    let docker = Docker::new(instance, &settings.project)?;
    let release = instance.release(None)?;
    match operation {
        Operation::Status => return Ok((operations::status(&docker, &release, &settings)?, 0)),
        Operation::Doctor => {
            let report = operations::doctor(&docker, &release, &settings)?;
            let code = if report["ok"] == true { 0 } else { 3 };
            return Ok((report, code));
        }
        Operation::CheckUpdate { channel } => {
            return operations::check_update(
                &Source {
                    attest: cli.require_attestation || settings.require_attestation,
                },
                &release,
                *channel,
            );
        }
        Operation::Logs { service } => {
            return Ok((
                json!(operations::logs(
                    &docker,
                    &release,
                    service.map(LogService::name)
                )?),
                0,
            ));
        }
        _ => {}
    }
    let _guard = lock(&settings.project)?;
    let settings = instance.settings()?;
    let release = instance.release(None)?;
    if !matches!(
        operations::journal(instance)?["phase"].as_str(),
        Some("IDLE" | "SUCCEEDED" | "FAILED_SAFE")
    ) {
        return fail("TRANSACTION_ACTIVE", 5);
    }
    let result = match operation {
        Operation::Backup { output } => json!(operations::backup(
            &docker,
            &release,
            &settings.layout.database,
            Default::default(),
            output.as_deref()
        )?),
        Operation::PruneBackups {
            keep_days,
            apply,
            yes,
        } => {
            if *apply {
                confirmed(
                    "Delete the verified backups eligible under the retention policy?",
                    *yes,
                )?;
            }
            operations::prune_backups(instance, &release, &settings, *keep_days, *apply)?
        }
        Operation::Restart { service, yes } => {
            confirmed("Restart the selected Banira services?", *yes)?;
            if let Some(service) = service {
                docker.call(&release, &["restart", service.name()], 240)?;
            } else {
                operations::start(&docker, &release)?;
            }
            operations::status(&docker, &release, &settings)?
        }
        Operation::CreateAdmin { username } => {
            operations::create_account(&docker, &release, "admin", username)?;
            json!({"ok":true})
        }
        _ => unreachable!("read-only commands handled before locking"),
    };
    Ok((result, 0))
}

fn main() -> ExitCode {
    private_umask();
    let cli = Cli::parse();
    let (mut value, code) = match root(&cli).and_then(|instance| execute(&instance, &cli)) {
        Ok((value, code)) => (value, code),
        Err(error) => (error.dto(), error.exit),
    };
    if let Some(object) = value.as_object_mut() {
        object.entry("schemaVersion").or_insert(json!(1));
    }
    if let Some(text) = value.as_str().filter(|_| !cli.json) {
        print!("{text}");
    } else if cli.json {
        println!("{value}");
    } else {
        println!("{value:#}");
    }
    ExitCode::from(code)
}
