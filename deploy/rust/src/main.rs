use banira_maintenance::agent::{self, Agent, AgentInstall, UpgradeCli};
use banira_maintenance::bundle;
use banira_maintenance::external;
use banira_maintenance::host::{Docker, Error, Instance, Result, lock, private_umask};
use banira_maintenance::ingress;
use banira_maintenance::operations::{self, Adopt, Install};
use banira_maintenance::ops;
use banira_maintenance::source::{Channel, Source};
use banira_maintenance::tls::{self, Mode};
use banira_maintenance::transaction::{self, Approval, Restore, Update};
use clap::{Parser, Subcommand, ValueEnum};
use serde_json::{Value, json};
use std::io::{self, IsTerminal, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

const VERSION: &str = match option_env!("BANIRA_BUILD_VERSION") {
    Some(version) => version,
    None => env!("CARGO_PKG_VERSION"),
};

/// Maintain a Banira Docker Compose instance.
#[derive(Parser)]
#[command(name = "banira", version = VERSION, args_override_self = true)]
struct Cli {
    /// Artifact and certificate access for this invocation. Packages always use local artifacts.
    #[arg(long, global = true, value_enum)]
    network_policy: Option<banira_maintenance::policy::Policy>,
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
    Install(Box<Install>),
    /// Adopt a legacy release without replacing its data.
    Adopt(Adopt),
    /// Check the published channel.
    CheckUpdate {
        /// Show installed CLI, running agent and application compatibility in a v2 report.
        #[arg(long)]
        all: bool,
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
        /// Include per-source and certificate-service probes without sending provider credentials.
        #[arg(long, requires = "network")]
        details: bool,
    },
    /// Create and verify a database and attachment backup.
    Backup {
        #[arg(long)]
        output: Option<PathBuf>,
    },
    /// Seal a verified ZIP for offline storage or authenticate and unpack it to a new ZIP.
    BackupCopy {
        #[arg(long)]
        input: PathBuf,
        #[arg(long)]
        output: PathBuf,
        #[arg(long)]
        key_file: PathBuf,
        #[arg(long)]
        decrypt: bool,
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
    #[command(hide = true)]
    CliContract,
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
        #[arg(long, value_enum)]
        ingress_mode: Option<bundle::Proxy>,
    },
    /// Validate or safely unpack a prebuilt offline release.
    Offline {
        #[command(subcommand)]
        action: banira_maintenance::offline::Action,
    },
    /// Create, verify or import a custom deployment bundle.
    Bundle {
        #[command(subcommand)]
        action: bundle::Action,
    },
    /// Export the internal CA or renew a managed school certificate.
    Tls {
        #[command(subcommand)]
        action: tls::Action,
    },
    /// Inspect the instance's network ingress.
    Ingress {
        #[command(subcommand)]
        action: ingress::Action,
    },
    /// Manage the optional Banira Operations control plane.
    Ops {
        #[command(subcommand)]
        action: ops::Action,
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
    if let Some(root) = installed {
        return Instance::new(root);
    }
    let home = std::env::var_os("HOME").ok_or_else(|| Error::new("HOME_UNAVAILABLE", 3))?;
    Instance::new(&Path::new(&home).join("banira"))
}

fn input(label: &str, default: &str) -> Result<String> {
    if default.is_empty() {
        eprint!("{label}: ");
    } else {
        eprint!("{label} [{default}]: ");
    }
    io::stderr().flush()?;
    let mut buffer = String::new();
    if io::stdin().read_line(&mut buffer)? == 0 {
        return Err(Error::new("INSTALL_INPUT_REQUIRED", 3));
    }
    let value = buffer.trim();
    Ok(if value.is_empty() { default } else { value }.to_owned())
}

fn guide(args: &mut Install) -> Result<()> {
    if args.app_host.is_none() {
        args.app_host = Some(input("App hostname", "")?);
    }
    if args.resource_host.is_none() {
        args.resource_host = Some(input(
            "Resource hostname (use a different site domain where possible)",
            "",
        )?);
    }
    let https = &mut args.https;
    if https.tls_mode.is_none() {
        https.tls_mode = Some(
            match input("HTTPS mode (public/internal/custom/external/dns)", "public")?.as_str() {
                "public" => Mode::Public,
                "internal" => Mode::Internal,
                "custom" => Mode::Custom,
                "external" => Mode::External,
                "dns" => Mode::Dns,
                _ => return Err(Error::new("INVALID_TLS_MODE", 3)),
            },
        );
    }
    if https.tls_mode == Some(Mode::Dns) {
        if https.dns.dns_provider.is_none() {
            let selected = input(
                "DNS provider (cloudflare/tencentcloud/alidns/huaweicloud)",
                "",
            )?;
            https.dns.dns_provider = Some(
                banira_maintenance::dns::Provider::from_str(&selected, true)
                    .map_err(|_| Error::new("DNS_PROVIDER_REQUIRED", 3))?,
            );
        }
        if https.dns.dns_credentials.is_none() {
            https.dns.dns_credentials = Some(PathBuf::from(input(
                "Private DNS credentials file (0600)",
                "",
            )?));
        }
    }
    if https.tls_mode == Some(Mode::Custom) {
        for (field, label) in [
            (&mut https.cert_file, "PEM certificate chain path"),
            (&mut https.key_file, "PEM private key path"),
        ] {
            if field.is_none() {
                *field = Some(PathBuf::from(input(label, "")?));
            }
        }
        if https.ca_file.is_none() {
            let trust = input("School CA PEM path (blank for host trust store)", "")?;
            https.ca_file = (!trust.is_empty()).then(|| PathBuf::from(trust));
        }
    }
    let listen = &mut args.listen;
    if https.tls_mode == Some(Mode::External) {
        if https.ca_file.is_none() {
            let ca = input(
                "External private CA PEM path (blank for host trust store)",
                "",
            )?;
            https.ca_file = (!ca.is_empty()).then(|| PathBuf::from(ca));
        }
        for (field, label, default) in [
            (
                &mut listen.https_port,
                "Public reverse proxy HTTPS port",
                "443",
            ),
            (&mut args.app_port, "Loopback app upstream port", "15000"),
            (
                &mut args.resource_port,
                "Loopback resource upstream port",
                "15001",
            ),
        ] {
            if field.is_none() {
                *field = Some(
                    input(label, default)?
                        .parse()
                        .map_err(|_| Error::new("INVALID_PORT", 3))?,
                );
            }
        }
    } else if listen.listen_address.is_none() {
        listen.listen_address = Some(
            input("IPv4 listen address", "0.0.0.0")?
                .parse()
                .map_err(|_| Error::new("INGRESS_INVALID_ADDRESS", 3))?,
        );
    }
    if matches!(
        https.tls_mode,
        Some(Mode::Internal | Mode::Custom | Mode::Dns)
    ) {
        if listen.https_port.is_none() {
            listen.https_port = Some(
                input("HTTPS port", "443")?
                    .parse()
                    .map_err(|_| Error::new("INVALID_PORT", 3))?,
            );
        }
        if listen.http_port.is_none() && !listen.disable_http {
            let http = input("HTTP port (or off for HTTPS only)", "80")?;
            if http.eq_ignore_ascii_case("off") {
                listen.disable_http = true;
            } else {
                listen.http_port = Some(http.parse().map_err(|_| Error::new("INVALID_PORT", 3))?);
            }
        }
    }
    if args.pg_major.is_none() {
        args.pg_major = match input("Database (sqlite/pg18)", "sqlite")?.as_str() {
            "sqlite" => None,
            "pg18" => Some(18),
            _ => return Err(Error::new("INVALID_DATABASE", 3)),
        };
    }
    if args.pg_major.is_some() && args.env_file.is_none() {
        args.env_file = Some(PathBuf::from(input(
            "Private dotenv path with BANIRA_DATABASE_URL",
            "",
        )?));
    }
    if !args.release.offline
        && !args.release.local_build
        && args.release.archive.is_none()
        && args.release.manifest.is_none()
    {
        args.release.offline = match input("Release source (online/imported)", "online")?.as_str() {
            "online" => false,
            "imported" => true,
            _ => return Err(Error::new("INVALID_RELEASE_SOURCE", 3)),
        };
    }
    if args.release.offline && args.release.version.is_none() && args.release.manifest.is_none() {
        args.release.version = Some(input("Imported release tag", "")?);
    }
    Ok(())
}

fn configure(cli: &mut Cli, instance: &mut Instance) -> Result<()> {
    use banira_maintenance::{
        ingress::{CertificateMode, Ingress},
        policy::Policy,
    };
    let packaged = matches!(cli.command, Operation::Offline { .. });
    let release = match &mut cli.command {
        Operation::Install(args) => Some(&mut args.release),
        Operation::Prefetch { release, .. } => Some(release),
        Operation::Update(args) => Some(&mut args.release),
        Operation::Offline {
            action: banira_maintenance::offline::Action::Deploy { options, .. },
        } => Some(&mut options.release),
        _ => None,
    };
    let policy = Policy::resolve(
        cli.network_policy,
        release.as_ref().is_some_and(|r| r.offline),
        packaged,
    )?;
    instance.policy = policy;
    if let Some(r) = release {
        r.offline = policy.local();
    }
    match &cli.command {
        Operation::Bundle {
            action: bundle::Action::Create(_),
        }
        | Operation::CheckUpdate { .. }
        | Operation::Agent {
            action: AgentAction::Run | AgentAction::Once,
        }
        | Operation::Approve { .. } => policy.allow_download()?,
        Operation::Tls {
            action: tls::Action::DnsCredentials(_),
        } => policy.allow_acme()?,
        Operation::Update(_)
        | Operation::Restart { .. }
        | Operation::Resume
        | Operation::Rollback(_)
        | Operation::Restore(_)
        | Operation::Ingress {
            action: ingress::Action::Configure(_),
        } if policy == Policy::Offline => {
            if Ingress::load(instance)?.is_some_and(|i| {
                matches!(i.tls_mode, CertificateMode::Dns | CertificateMode::Public)
            }) {
                policy.allow_acme()?;
            }
        }
        _ => {}
    }
    Ok(())
}

fn execute(instance: &Instance, cli: &Cli) -> Result<(Value, u8)> {
    let operation = &cli.command;
    if matches!(operation, Operation::CliContract) {
        return Ok((
            json!({"version":VERSION,"cliProtocol":1,"agentProtocol":1}),
            0,
        ));
    }
    match operation {
        Operation::Install(args) => {
            let mut args = args.as_ref().clone();
            let guided = !args.yes
                && !cli.json
                && io::stdin().is_terminal()
                && (args.app_host.is_none() || args.resource_host.is_none());
            if guided {
                guide(&mut args)?;
            }
            let plan = operations::plan_install(instance, &args)?;
            if args.release.offline && cli.network_policy.is_some() {
                let mode = args.https.tls_mode.unwrap_or(Mode::Public);
                let proxy = ingress::CertificateMode::from(mode).into();
                let local = bundle::cached_args(instance, &args.release, args.pg_major, proxy)?;
                Source::new(instance, cli.require_attestation)?
                    .manifest(&local, Channel::Stable)?;
            }
            if args.dry_run {
                return Ok((plan.summary, 0));
            }
            if guided {
                eprintln!("{:#}", plan.summary);
                confirmed("Install this Banira instance?", false)?;
            }
            return Ok((
                operations::install(instance, &args, plan, cli.require_attestation)?,
                0,
            ));
        }
        Operation::Adopt(args) => {
            return Ok((
                operations::adopt(instance, args, cli.require_attestation)?,
                0,
            ));
        }
        Operation::Offline { action } => {
            return Ok((
                banira_maintenance::offline::execute(instance, action, cli.require_attestation)?,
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
        Operation::Prefetch {
            release,
            pg_major,
            ingress_mode,
        } => {
            return Ok((
                operations::prefetch(
                    instance,
                    release,
                    *pg_major,
                    *ingress_mode,
                    cli.require_attestation,
                )?,
                0,
            ));
        }
        Operation::Doctor {
            network: true,
            details,
        } => {
            return operations::network_doctor(instance, cli.require_attestation, *details);
        }
        _ => {}
    }
    let settings = instance.settings()?;
    if let Operation::Ingress {
        action: ingress::Action::Show,
    } = operation
    {
        return Ok((ingress::show(instance, &settings.layout)?, 0));
    }
    if let Operation::Ingress {
        action: ingress::Action::Export(args),
    } = operation
    {
        return Ok((json!(external::export(instance, args)?), 0));
    }
    if let Operation::UpgradeCli(args) = operation {
        if !args.check && !args.dry_run {
            confirmed(
                "Independently replace the instance maintenance CLI?",
                args.yes,
            )?;
        }
        let _guard = lock(&settings.project)?;
        let current = instance.settings()?;
        if current.instance_id != settings.instance_id || current.project != settings.project {
            return Err(Error::new("INSTANCE_CHANGED", 3));
        }
        return Ok((
            agent::upgrade_cli(instance, &current, args, cli.require_attestation)?,
            0,
        ));
    }
    let docker = Docker::new(instance, &settings.project)?;
    let release = instance.release(None)?;
    match operation {
        Operation::Status => return Ok((operations::status(&docker, &release, &settings)?, 0)),
        Operation::Doctor { network: false, .. } => {
            let report = operations::doctor(&docker, &release, &settings)?;
            let code = if report["ok"] == true { 0 } else { 3 };
            return Ok((report, code));
        }
        Operation::CheckUpdate { channel, all } => {
            if *all {
                return agent::check_all(
                    instance,
                    &settings,
                    &release,
                    *channel,
                    cli.require_attestation,
                );
            }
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
            if matches!(service, Some(LogService::Caddy)) && external::active(instance)? {
                return Err(Error::new("TLS_MANAGED_BY_EXTERNAL_PROXY", 3));
            }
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
    let guard = lock(&settings.project)?;
    let settings = instance.settings()?;
    let release = instance.release(None)?;
    match operation {
        Operation::Ops { action } => {
            match action {
                ops::Action::Enable(args) => {
                    confirmed("Enable the private Operations listener?", args.yes)?
                }
                ops::Action::Disable { yes } => {
                    confirmed("Disable Operations and revoke its sessions?", *yes)?
                }
                ops::Action::ResetMfa { .. } => {
                    confirmed("Revoke the Operations user's enrolled MFA?", false)?
                }
                ops::Action::ImportSecurity { yes, .. } => confirmed(
                    "Import missing Operations identities in disabled state?",
                    *yes,
                )?,
                ops::Action::PruneAudit { yes, .. } => confirmed(
                    "Apply host retention to expired Operations security events?",
                    *yes,
                )?,
                ops::Action::Approve { request_id, yes } => {
                    eprintln!(
                        "{}",
                        serde_json::to_string_pretty(&banira_maintenance::ops_queue::preview(
                            instance, request_id
                        )?)?
                    );
                    confirmed(
                        "Approve this exact Operations request for execution in a safe teaching window?",
                        *yes,
                    )?
                }
                _ => (),
            }
            return Ok((
                ops::execute(&docker, &release, &settings, action, &guard)?,
                0,
            ));
        }
        Operation::Resume => {
            if banira_maintenance::dns::rotation_pending(instance) {
                return Ok((
                    banira_maintenance::dns::recover_rotation(
                        &docker, &release, &settings, &guard,
                    )?,
                    0,
                ));
            }
            if let Some(result) = ingress::resume(&docker, &release, &settings, &guard)? {
                return Ok(result);
            }
            return transaction::resume(&docker, &settings);
        }
        Operation::Ingress {
            action: ingress::Action::Configure(args),
        } => {
            if !args.dry_run {
                confirmed(
                    "Switch HTTPS listeners? Sync browser drafts before changing the public origin.",
                    args.yes,
                )?;
            }
            return Ok((
                ingress::configure(&docker, &release, &settings, args, &guard)?,
                0,
            ));
        }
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
                AgentAction::Once => agent.tick(&guard)?,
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
            tls::check_existing_acme(instance, &settings.layout.origins)?;
            return transaction::update(
                &docker,
                &release,
                &settings,
                args,
                cli.require_attestation,
                Approval::default(),
            );
        }
        Operation::Tls { action } => match action {
            tls::Action::ExportCa => tls::export_ca(&docker, &release)?,
            tls::Action::DnsCredentials(args) => {
                confirmed("Verify and replace the DNS credentials?", args.yes)?;
                banira_maintenance::dns::rotate(&docker, &release, &settings, args, &guard)?
            }
            tls::Action::Renew {
                cert_file,
                key_file,
                ca_file,
                yes,
            } => {
                confirmed("Replace the HTTPS certificate for both origins?", *yes)?;
                tls::renew(
                    &docker,
                    &release,
                    &settings.layout.origins,
                    cert_file,
                    key_file,
                    ca_file.as_deref(),
                )?
            }
        },
        Operation::BackupCopy {
            input,
            output,
            key_file,
            decrypt,
        } => {
            banira_maintenance::backup_crypto::convert(
                input,
                output,
                key_file,
                &settings.layout.database,
                *decrypt,
            )?;
            json!({"ok":true, "encrypted":!*decrypt})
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
            if matches!(service, Some(Service::Caddy)) && external::active(instance)? {
                return Err(Error::new("TLS_MANAGED_BY_EXTERNAL_PROXY", 3));
            }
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
    let mut cli = Cli::parse();
    let (mut value, code) = match root(&cli).and_then(|mut instance| {
        configure(&mut cli, &mut instance)?;
        execute(&instance, &cli)
    }) {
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
