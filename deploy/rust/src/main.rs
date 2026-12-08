use banira_maintenance::agent::{self, Agent, AgentInstall, UpgradeCli};
use banira_maintenance::bundle;
use banira_maintenance::host::{Docker, Error, Instance, Result, lock, private_umask};
use banira_maintenance::operations::{self, Adopt, Install};
use banira_maintenance::source::{Channel, Source};
use banira_maintenance::transaction::{self, Approval, Restore, Update};
use clap::{Parser, Subcommand, ValueEnum};
use serde_json::{Value, json};
use std::io::{self, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

/// Maintain a Banira Docker Compose instance.
#[derive(Parser)]
#[command(version, args_override_self = true)]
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
    Doctor {
        #[arg(
            long,
            help = "Report release connectivity and Docker registry access independently"
        )]
        network: bool,
    },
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
    /// Verify, back up, migrate and switch releases.
    #[command(args_override_self = true)]
    Update(Update),
    /// Reconcile an interrupted operation with running services and database schema.
    Resume,
    /// Verify a backup independently, or explicitly switch to the restored snapshot.
    Restore(Restore),
    /// Rehearse or apply recovery from a backup made by a previous release.
    Rollback(Restore),
    /// Independently replace the host executable and migrate its user service.
    UpgradeCli(UpgradeCli),
    /// Manage the opt-in host maintenance service.
    Agent {
        #[command(subcommand)]
        action: AgentAction,
    },
    /// Approve a single maintenance request and pin the candidate digest.
    Approve {
        request_id: String,
        #[arg(long)]
        yes: bool,
    },
    /// Prepare and verify a release without stopping any service.
    Prefetch {
        #[command(flatten)]
        release: banira_maintenance::source::ReleaseArgs,
        #[arg(long)]
        pg_major: Option<u32>,
    },
    /// Create, verify or import an offline deployment bundle.
    Bundle {
        #[command(subcommand)]
        action: bundle::Action,
    },
}

#[derive(Subcommand)]
enum AgentAction {
    Install(AgentInstall),
    Enable {
        #[arg(long)]
        yes: bool,
    },
    Run,
    Once,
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
        Operation::Bundle { action } => {
            let attest = cli.require_attestation
                || instance
                    .settings()
                    .is_ok_and(|state| state.require_attestation);
            let architecture = match std::env::consts::ARCH {
                "x86_64" => "amd64",
                "aarch64" => "arm64",
                _ => return Err(Error::new("UNSUPPORTED_PLATFORM", 3)),
            };
            return Ok((
                match action {
                    bundle::Action::Create(args) => bundle::create(instance, args, attest)?,
                    bundle::Action::Verify { path, trusted_root } => bundle::verify_bundle(
                        instance,
                        &std::fs::canonicalize(path)?,
                        trusted_root.as_deref(),
                        attest,
                        architecture,
                    )?
                    .summary(),
                    bundle::Action::Import { path, trusted_root } => {
                        let path = std::fs::canonicalize(path)?;
                        bundle::verify_bundle(
                            instance,
                            &path,
                            trusted_root.as_deref(),
                            attest,
                            architecture,
                        )?
                        .import(
                            instance,
                            &path,
                            trusted_root.as_deref(),
                        )?
                    }
                },
                0,
            ));
        }
        Operation::Prefetch { release, pg_major } => {
            return Ok((
                operations::prefetch(instance, release, *pg_major, cli.require_attestation)?,
                0,
            ));
        }
        Operation::Doctor { network: true } => {
            return operations::network_doctor(instance, cli.require_attestation);
        }
        _ => {}
    }
    let settings = instance.settings()?;
    let docker = Docker::new(instance, &settings.project)?;
    let release = instance.release(None)?;
    match operation {
        Operation::Status => return Ok((operations::status(&docker, &release, &settings)?, 0)),
        Operation::Doctor { network: false } => {
            let report = operations::doctor(&docker, &release, &settings)?;
            let code = if report["ok"] == true { 0 } else { 3 };
            return Ok((report, code));
        }
        Operation::CheckUpdate { channel } => {
            return operations::check_update(
                &Source::new(
                    instance,
                    cli.require_attestation || settings.require_attestation,
                )?,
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
        Operation::Agent {
            action: AgentAction::Run,
        } => {
            let mut agent = Agent::new(instance, &settings.project, settings.clone())?;
            agent.run()?;
            return Ok((json!({"ok":true}), 0));
        }
        _ => {}
    }
    let _guard = lock(&settings.project)?;
    let settings = instance.settings()?;
    let release = instance.release(None)?;
    match operation {
        Operation::Resume => return transaction::resume(&docker, &settings),
        Operation::Restore(args) | Operation::Rollback(args) => {
            if args.apply {
                confirmed(
                    "Switch to verified restored data? Changes made after this backup will be absent.",
                    args.yes,
                )?;
            }
            return transaction::restore(&docker, &release, &settings, args);
        }
        Operation::Approve { request_id, yes } => {
            confirmed(
                "Approve this version for the recorded maintenance window?",
                *yes,
            )?;
            return Ok((
                Agent::new(instance, &settings.project, settings.clone())?
                    .approve(request_id, &release, false)?,
                0,
            ));
        }
        Operation::Agent { action } => {
            let mut agent = Agent::new(instance, &settings.project, settings.clone())?;
            let result = match action {
                AgentAction::Install(args) => {
                    confirmed(
                        "Change the host maintenance service configuration?",
                        args.yes,
                    )?;
                    agent.install(args)?
                }
                AgentAction::Enable { yes } => {
                    confirmed("Change the host maintenance service configuration?", *yes)?;
                    agent.enable(&release)?
                }
                AgentAction::Once => agent.tick()?,
                AgentAction::Run => unreachable!(),
            };
            return Ok((result, 0));
        }
        _ => {}
    }
    transaction::assert_idle(instance)?;
    let result = match operation {
        Operation::Update(args) => {
            if !args.dry_run {
                confirmed(
                    "Start the update and enter a maintenance window after verification?",
                    args.yes,
                )?;
            }
            return transaction::update(
                &docker,
                &release,
                &settings,
                args,
                cli.require_attestation,
                Approval::default(),
            );
        }
        Operation::UpgradeCli(args) => {
            confirmed(
                "Independently replace the instance maintenance CLI?",
                args.yes,
            )?;
            agent::upgrade_cli(instance, &settings, args)?
        }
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
