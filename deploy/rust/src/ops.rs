//! Host-owned identity and HTTPS admission for the optional Operations service.

use crate::host::{
    Docker, Error, Instance, Release, Result, Run, Settings, atomic, fail, random, read_json,
    write_json_mode,
};
use crate::ingress::Origin;
use crate::transaction;
use argon2::password_hash::{PasswordHasher, SaltString};
use argon2::{Algorithm, Argon2, Params, Version};
use clap::{Args, Subcommand, ValueEnum};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs;
use std::io::ErrorKind;
use std::net::{Ipv4Addr, SocketAddr, TcpListener};
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::time::Duration;
use zeroize::Zeroizing;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize, ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Role {
    Viewer,
    Operator,
    Owner,
}

#[derive(Subcommand)]
pub enum Action {
    /// Start the independent HTTPS service on a private management address.
    Enable(Enable),
    /// Revoke all Operations sessions and stop the management listener.
    Disable {
        #[arg(long)]
        yes: bool,
    },
    /// Create a named Operations identity with a password entered at the terminal.
    CreateUser {
        username: String,
        #[arg(long, value_enum, default_value = "viewer")]
        role: Role,
    },
    ResetPassword {
        username: String,
    },
    RevokeSessions {
        username: String,
    },
    ResetMfa {
        username: String,
    },
    SetRole {
        username: String,
        #[arg(value_enum)]
        role: Role,
    },
    DisableUser {
        username: String,
    },
    /// Activate a recovered or disabled identity with a new password and fresh MFA.
    ActivateUser {
        username: String,
    },
    /// Write an encrypted, independent Operations security roster.
    ExportSecurity {
        output: PathBuf,
    },
    /// Import missing identities as disabled entries while Operations is stopped.
    ImportSecurity {
        input: PathBuf,
        #[arg(long)]
        yes: bool,
    },
    /// Export recent independent security events and host decisions to a private file.
    ExportAudit {
        output: PathBuf,
    },
    /// Remove expired console-security events under host retention policy.
    PruneAudit {
        #[arg(value_parser = clap::value_parser!(u16).range(7..=3650))]
        retention_days: u16,
        #[arg(long)]
        yes: bool,
    },
    ListUsers,
    Status,
    /// Collect a fresh, allowlisted Operations sample.
    Refresh,
    /// Approve one immutable Operations request on the host.
    Approve {
        request_id: String,
        #[arg(long)]
        yes: bool,
    },
    /// Reject a pending Operations request on the host.
    Reject {
        request_id: String,
    },
}

#[derive(Args)]
pub struct Enable {
    #[arg(long, default_value = "127.0.0.1")]
    bind: Ipv4Addr,
    #[arg(long, default_value_t = 9443)]
    port: u16,
    #[arg(long)]
    host: String,
    #[arg(long)]
    cert_file: PathBuf,
    #[arg(long)]
    key_file: PathBuf,
    #[arg(long)]
    ca_file: Option<PathBuf>,
    #[arg(long)]
    owner: Option<String>,
    #[arg(long)]
    pub yes: bool,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct User {
    id: String,
    username: String,
    role: Role,
    active: bool,
    password_hash: String,
    generation: String,
    mfa_generation: String,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Control {
    schema_version: u8,
    instance_id: String,
    enabled: bool,
    origin: String,
    bind: Ipv4Addr,
    users: BTreeMap<String, User>,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Identity {
    username: String,
    id: String,
    role: Role,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct SecurityRoster {
    schema_version: u8,
    instance_id: String,
    origin: String,
    bind: Ipv4Addr,
    identities: Vec<Identity>,
}

pub fn directory(instance: &Instance) -> PathBuf {
    instance.config.join("ops")
}

pub(crate) fn mkdir(path: &Path, mode: u32) -> Result<()> {
    if path.is_symlink() {
        return fail("UNSAFE_OPS_DIRECTORY", 3);
    }
    fs::create_dir_all(path)?;
    fs::set_permissions(path, fs::Permissions::from_mode(mode))?;
    Ok(())
}

fn control_file(instance: &Instance) -> PathBuf {
    directory(instance).join("control/control.json")
}

pub(crate) fn enabled(instance: &Instance, settings: &Settings) -> Result<bool> {
    Ok(Control::load(instance, settings)?.enabled)
}

pub(crate) fn can_request(instance: &Instance, settings: &Settings, actor: &str) -> Result<bool> {
    let control = Control::load(instance, settings)?;
    Ok(control.enabled
        && control.users.values().any(|user| {
            user.id == actor && user.active && matches!(user.role, Role::Operator | Role::Owner)
        }))
}

impl Control {
    fn load(instance: &Instance, settings: &Settings) -> Result<Self> {
        let saved = match fs::symlink_metadata(control_file(instance)) {
            Ok(_) => read_json::<Self>(&control_file(instance))?,
            Err(error) if error.kind() == ErrorKind::NotFound => Self {
                schema_version: 1,
                instance_id: settings.instance_id.clone(),
                enabled: false,
                origin: String::new(),
                bind: Ipv4Addr::LOCALHOST,
                users: BTreeMap::new(),
            },
            Err(error) => return Err(error.into()),
        };
        if saved.schema_version != 1 || saved.instance_id != settings.instance_id {
            return fail("INVALID_OPS_CONTROL", 3);
        }
        Ok(saved)
    }

    fn save(&self, instance: &Instance) -> Result<()> {
        let dir = directory(instance);
        mkdir(&dir, 0o700)?;
        mkdir(&dir.join("control"), 0o755)?;
        // The read-only container mount is accessible to UID 10003. The host parent is private.
        write_json_mode(&control_file(instance), self, 0o444)
    }

    fn add(&mut self, name: &str, role: Role) -> Result<()> {
        let name = username(name)?;
        if self.users.contains_key(&name) || self.users.len() >= 64 {
            return fail("OPS_USER_EXISTS_OR_LIMIT", 3);
        }
        let password_hash = password()?;
        self.users.insert(
            name.clone(),
            User {
                id: random(16)?,
                username: name,
                role,
                active: true,
                password_hash,
                generation: random(16)?,
                mfa_generation: random(16)?,
            },
        );
        Ok(())
    }

    fn ensure_owner(&self) -> Result<()> {
        if self
            .users
            .values()
            .any(|user| user.active && user.role == Role::Owner)
        {
            return Ok(());
        }
        fail("OPS_OWNER_REQUIRED", 3)
    }

    fn user(&mut self, name: &str) -> Result<&mut User> {
        self.users
            .get_mut(&username(name)?)
            .ok_or_else(|| Error::new("OPS_USER_NOT_FOUND", 3))
    }

    fn export(&self) -> SecurityRoster {
        SecurityRoster {
            schema_version: 1,
            instance_id: self.instance_id.clone(),
            origin: self.origin.clone(),
            bind: self.bind,
            identities: self
                .users
                .values()
                .map(|user| Identity {
                    username: user.username.clone(),
                    id: user.id.clone(),
                    role: user.role,
                })
                .collect(),
        }
    }

    fn recover(&mut self, roster: SecurityRoster) -> Result<usize> {
        use crate::manifest::hex;
        use std::collections::BTreeSet;

        let mut names = BTreeSet::new();
        let mut ids = BTreeSet::new();
        if roster.schema_version != 1
            || !hex(&roster.instance_id, 32)
            || roster.identities.len() > 64
            || !roster.identities.iter().all(|entry| {
                username(&entry.username).is_ok_and(|name| name == entry.username)
                    && hex(&entry.id, 32)
                    && names.insert(&entry.username)
                    && ids.insert(&entry.id)
            })
        {
            return fail("OPS_SECURITY_INVALID", 3);
        }
        let missing: Vec<_> = roster
            .identities
            .into_iter()
            .filter(|entry| !self.users.contains_key(&entry.username))
            .collect();
        if missing.len() + self.users.len() > 64
            || missing
                .iter()
                .any(|entry| self.users.values().any(|user| user.id == entry.id))
        {
            return fail("OPS_SECURITY_IDENTITY_CONFLICT", 3);
        }
        let count = missing.len();
        for entry in missing {
            self.users.insert(
                entry.username.clone(),
                User {
                    id: entry.id,
                    username: entry.username,
                    role: entry.role,
                    active: false,
                    password_hash: String::new(),
                    generation: random(16)?,
                    mfa_generation: random(16)?,
                },
            );
        }
        Ok(count)
    }
}

fn username(name: &str) -> Result<String> {
    let name = name.to_ascii_lowercase();
    if !(3..=64).contains(&name.len())
        || !name.as_bytes()[0].is_ascii_alphanumeric()
        || !name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'_' | b'.'))
    {
        return fail("INVALID_OPS_USERNAME", 3);
    }
    Ok(name)
}

fn password() -> Result<String> {
    let first = Zeroizing::new(rpassword::prompt_password("New Operations password: ")?);
    let checked = Zeroizing::new(rpassword::prompt_password("Confirm Operations password: ")?);
    if first != checked || !(14..=256).contains(&first.chars().count()) || first.trim().is_empty() {
        return fail("OPS_INVALID_PASSWORD", 3);
    }
    let salt = SaltString::encode_b64(random(16)?.as_bytes())
        .map_err(|_| Error::new("OPS_RANDOM_FAILED", 4))?;
    let params = Params::new(65_536, 3, 1, None).map_err(|_| Error::new("OPS_ARGON2_FAILED", 4))?;
    Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
        .hash_password(first.as_bytes(), &salt)
        .map(|encoded| encoded.to_string())
        .map_err(|_| Error::new("OPS_ARGON2_FAILED", 4))
}

pub(crate) fn project(settings: &Settings) -> String {
    format!("banira-ops-{}", settings.instance_id)
}

fn business_network(settings: &Settings) -> String {
    format!("{}-business", project(settings))
}

fn business_gate(instance: &Instance, settings: &Settings, enabled: bool) -> Result<()> {
    let dir = directory(instance).join("business");
    mkdir(&dir, 0o755)?;
    let state = if enabled { "enabled" } else { "disabled" };
    atomic(
        &dir.join("gate"),
        format!("{}\n{state}\n", settings.instance_id).as_bytes(),
        0o444,
    )
}

fn ensure_business_network(docker: &Docker<'_>, settings: &Settings) -> Result<()> {
    let name = business_network(settings);
    let inspect = || {
        docker.text(&[
            "network",
            "inspect",
            "--format",
            "{{.Internal}} {{index .Labels \"org.banira.ops.instance\"}}",
            &name,
        ])
    };
    match inspect() {
        Ok(value) if value.trim() == format!("true {}", settings.instance_id) => return Ok(()),
        Ok(_) => return fail("UNSAFE_OPS_BUSINESS_NETWORK", 3),
        Err(_) => (),
    }
    let label = format!("org.banira.ops.instance={}", settings.instance_id);
    docker.run(
        &["network", "create", "--internal", "--label", &label, &name],
        Run::timeout(30),
    )?;
    Ok(())
}

pub(crate) fn business_overlay(
    docker: &Docker<'_>,
    release: &Release,
) -> Result<Option<tempfile::NamedTempFile>> {
    use std::io::Write as _;
    let instance = docker.instance;
    if !control_file(instance).is_file() || !release_has_ops(instance, release) {
        return Ok(None);
    }
    let settings = instance.settings()?;
    let control = Control::load(instance, &settings)?;
    if !control.enabled || docker.project != settings.project {
        return Ok(None);
    }
    let source = directory(instance).join("business");
    let overlay = json!({
        "services":{
            "app":{
                "networks":{"main":{},"ops-business":{"aliases":["ops-business"]}},
                "environment":{
                    "BANIRA_OPS_BUSINESS_KEY_FILE":"/run/banira-ops/business/key",
                    "BANIRA_OPS_BUSINESS_GATE_FILE":"/run/banira-ops/business/gate",
                },
                "volumes":[{
                    "type":"bind","source":source,"target":"/run/banira-ops/business","read_only":true,
                    "bind":{"create_host_path":false}
                }]
            },
            "resources":{"environment":{"BANIRA_OPS_MANAGEMENT_ORIGIN":control.origin}},
        },
        "networks":{"ops-business":{"external":true,"name":business_network(&settings)}},
    });
    let mut file = tempfile::NamedTempFile::new()?;
    serde_json::to_writer(file.as_file_mut(), &overlay)?;
    file.as_file_mut().flush()?;
    Ok(Some(file))
}

fn refresh_business_services(
    docker: &Docker<'_>,
    release: &Release,
    guard: &fs::File,
) -> Result<()> {
    docker.compose(
        release,
        Default::default(),
        &[
            "up",
            "-d",
            "--no-deps",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            "--wait-timeout",
            "120",
            "app",
            "resources",
        ],
        Run {
            project_lock: Some(guard),
            ..Run::timeout(150)
        },
    )?;
    Ok(())
}

fn compose(
    docker: &Docker<'_>,
    settings: &Settings,
    args: &[&str],
    seconds: u64,
    guard: Option<&fs::File>,
) -> Result<Vec<u8>> {
    let path = directory(docker.instance).join("compose.json");
    let path = path.to_str().ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let project = project(settings);
    let mut command = vec!["compose", "--project-name", &project, "-f", path];
    command.extend(args);
    docker.run(
        &command,
        Run {
            project_lock: guard,
            ..Run::timeout(seconds)
        },
    )
}

fn release_has_ops(instance: &Instance, release: &Release) -> bool {
    instance
        .releases
        .join(&release.version)
        .join("backend/ops_wsgi.py")
        .is_file()
}

fn audit_command(
    docker: &Docker<'_>,
    settings: &Settings,
    guard: &fs::File,
    action: &[&str],
) -> Result<Value> {
    let mut args = vec![
        "run",
        "--rm",
        "--no-deps",
        "--pull",
        "never",
        "-T",
        "ops",
        "python",
        "-m",
        "banira_ops.audit_archive",
    ];
    args.extend(action);
    let result = compose(docker, settings, &args, 60, Some(guard))?;
    Ok(serde_json::from_slice(&result)?)
}

fn setup(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    control: &Control,
    origin: &Origin,
) -> Result<()> {
    let dir = directory(docker.instance);
    // This file is mounted only in Operations, outside the writable identity volume.
    let factor_key = dir.join("control/factor.key");
    if factor_key.is_symlink() {
        return fail("UNSAFE_OPS_DIRECTORY", 3);
    }
    if !factor_key.try_exists()? {
        atomic(&factor_key, random(32)?.as_bytes(), 0o444)?;
    }
    mkdir(&dir.join("status"), 0o755)?;
    mkdir(&dir.join("requests"), 0o1777)?;
    mkdir(&dir.join("ledger"), 0o700)?;
    let read_only = |source: PathBuf, target: &str| {
        json!({
            "type":"bind","source":source,"target":target,"read_only":true,"bind":{"create_host_path":false},
        })
    };
    let config = json!({
        "services":{"ops":{
            "image":docker.image(release), "pull_policy":"never", "restart":"unless-stopped",
            "user":"10003:10003", "read_only":true, "tmpfs":["/tmp"], "cap_drop":["ALL"],
            "security_opt":["no-new-privileges:true"], "pids_limit":96, "mem_limit":"512m",
            "logging":{"driver":"json-file","options":{"max-size":"5m","max-file":"3"}},
            "command":[
                "gunicorn","--bind","0.0.0.0:9443","--workers","1","--threads","4","--timeout","90",
                "--certfile","/run/banira-ops/tls/cert.pem","--keyfile","/run/banira-ops/tls/key.pem","ops_wsgi:app"
            ],
            "environment":{
                "BANIRA_OPS_ORIGIN":control.origin,"BANIRA_OPS_INSTANCE":settings.instance_id,
                "BANIRA_OPS_APP_ORIGIN":settings.layout.origins["app"],
                "BANIRA_OPS_RESOURCE_ORIGIN":settings.layout.origins["resource"],
                "NO_PROXY":"127.0.0.1,localhost", "HTTP_PROXY":"", "HTTPS_PROXY":"", "ALL_PROXY":"",
            },
            "ports":[{"host_ip":control.bind,"published":origin.port().to_string(),"target":9443,"protocol":"tcp"}],
            "networks":["default","ops-business"],
            "volumes":[
                read_only(dir.join("control"), "/run/banira-ops/control"),
                read_only(dir.join("tls"), "/run/banira-ops/tls"),
                read_only(dir.join("status"), "/run/banira-ops/status"),
                read_only(dir.join("business"), "/run/banira-ops/business"),
                {"type":"bind","source":dir.join("requests"),"target":"/run/banira-ops/requests",
                 "bind":{"create_host_path":false}},
                {"type":"volume","source":"identity","target":"/var/lib/banira-ops"}
            ],
        }},
        "volumes":{"identity":{}},
        "networks":{"ops-business":{"external":true,"name":business_network(settings)}},
    });
    write_json_mode(&dir.join("compose.json"), &config, 0o600)
}

fn check_https(instance: &Instance, control: &Control, origin: &Origin) -> Result<()> {
    let mut builder = reqwest::blocking::Client::builder()
        .no_proxy()
        .redirect(reqwest::redirect::Policy::none())
        .timeout(Duration::from_secs(3))
        .resolve(
            origin.hostname(),
            SocketAddr::from((control.bind, origin.port())),
        );
    let ca = directory(instance).join("management-ca.pem");
    if ca.is_file() {
        let bytes = crate::host::secure_file(&ca, 512 * 1024, None)?;
        for root in reqwest::Certificate::from_pem_bundle(&bytes)
            .map_err(|_| Error::new("INVALID_CA", 3))?
        {
            builder = builder.add_root_certificate(root);
        }
    }
    let client = builder
        .build()
        .map_err(|_| Error::new("OPS_HTTPS_UNAVAILABLE", 4))?;
    for _ in 0..20 {
        if let Ok(response) = client.get(format!("{origin}/api/v1/ops/health")).send()
            && response.status().is_success()
        {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    fail("OPS_HTTPS_UNAVAILABLE", 4)
}

fn lifecycle(instance: &Instance) -> PathBuf {
    directory(instance).join("status/lifecycle.json")
}

pub(crate) fn suspension(instance: &Instance, settings: &Settings) -> Result<()> {
    if control_file(instance).is_file() && enabled(instance, settings)? {
        business_gate(instance, settings, false)?;
        write_json_mode(&lifecycle(instance), &json!({"state":"maintenance"}), 0o644)?;
    }
    Ok(())
}

pub(crate) fn installed(instance: &Instance, settings: &Settings) -> Value {
    if !control_file(instance).exists() {
        return Value::Null;
    }
    let state: Value =
        read_json(&lifecycle(instance)).unwrap_or_else(|_| json!({"state":"unavailable"}));
    match Control::load(instance, settings) {
        Ok(control) => json!({"enabled":control.enabled,"state":state["state"],
            "version":state["version"],"errorCode":state["errorCode"]}),
        Err(error) => json!({"state":"unavailable","errorCode":error.code}),
    }
}

fn stop(
    docker: &Docker<'_>,
    settings: &Settings,
    control: &mut Control,
    code: Option<&str>,
    guard: Option<&fs::File>,
) -> Result<()> {
    let instance = docker.instance;
    let dir = directory(instance);
    if dir.join("business").is_dir() {
        business_gate(instance, settings, false)?;
    }
    control.enabled = false;
    for user in control.users.values_mut() {
        user.generation = random(16)?;
    }
    control.save(instance)?;
    crate::ops_queue::disable(instance)?;
    if dir.join("compose.json").is_file() {
        if let Err(error) = compose(docker, settings, &["down"], 60, guard) {
            write_json_mode(
                &lifecycle(instance),
                &json!({"state":"stopping","errorCode":error.code}),
                0o644,
            )?;
            return Err(error);
        }
        write_json_mode(
            &lifecycle(instance),
            &json!({"state":"disabled","errorCode":code}),
            0o644,
        )?;
    }
    Ok(())
}

/// Run after a successful teaching cutover or from the native agent under the project lock.
pub(crate) fn reconcile(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    guard: Option<&fs::File>,
) -> Result<()> {
    let instance = docker.instance;
    if !control_file(instance).is_file() {
        return Ok(());
    }
    let mut control = Control::load(instance, settings)?;
    if !control.enabled {
        if installed(instance, settings)["state"] == "stopping" {
            stop(docker, settings, &mut control, None, guard)?;
        }
        return Ok(());
    }
    if !release_has_ops(instance, release) {
        return stop(
            docker,
            settings,
            &mut control,
            Some("OPS_RELEASE_UNSUPPORTED"),
            guard,
        );
    }
    let running =
        json!({"state":"running","version":release.version,"image":docker.image(release)});
    if read_json::<Value>(&lifecycle(instance)).is_ok_and(|saved| saved == running) {
        return Ok(());
    }
    let origin = Origin::parse(&control.origin)?;
    business_gate(instance, settings, false)?;
    let result = (|| {
        ensure_business_network(docker, settings)?;
        setup(docker, release, settings, &control, &origin)?;
        compose(
            docker,
            settings,
            &["up", "-d", "--pull", "never", "--no-build"],
            60,
            guard,
        )?;
        check_https(instance, &control, &origin)?;
        business_gate(instance, settings, true)?;
        write_json_mode(&lifecycle(instance), &running, 0o644)
    })();
    if let Err(error) = result {
        business_gate(instance, settings, false)?;
        write_json_mode(
            &lifecycle(instance),
            &json!({"state":"unavailable","errorCode":error.code}),
            0o644,
        )?;
        return Err(error);
    }
    Ok(())
}

fn enable(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    control: &mut Control,
    args: &Enable,
    guard: &fs::File,
) -> Result<Value> {
    let instance = docker.instance;
    transaction::assert_idle(instance)?;
    transaction::teaching_window(docker, release, false)?;
    if control.enabled {
        return fail("OPS_ALREADY_ENABLED", 3);
    }
    if !release_has_ops(instance, release) {
        return fail("OPS_RELEASE_UNSUPPORTED", 3);
    }
    if !(args.bind.is_loopback() || args.bind.is_private()) || args.port < 1024 {
        return fail("OPS_PRIVATE_LISTENER_REQUIRED", 3);
    }
    let origin = Origin::new(&args.host, args.port)?;
    if settings
        .layout
        .origins
        .values()
        .any(|value| Origin::parse(value).is_ok_and(|site| site.hostname() == origin.hostname()))
    {
        return fail("OPS_DISTINCT_HOST_REQUIRED", 3);
    }
    if let Err(error) = TcpListener::bind((args.bind, args.port))
        && error.kind() != ErrorKind::AddrNotAvailable
    {
        return fail("OPS_LISTENER_UNAVAILABLE", 3);
    }
    let material = crate::tls::credentials(
        &args.cert_file,
        &args.key_file,
        args.ca_file.as_deref(),
        &[origin.hostname()],
    )?;
    if let Some(name) = &args.owner {
        control.add(name, Role::Owner)?;
    }
    control.ensure_owner()?;
    docker.preflight(None)?;
    control.origin = origin.to_string();
    control.bind = args.bind;
    control.save(instance)?;
    let dir = directory(instance);
    let business = dir.join("business");
    mkdir(&business, 0o755)?;
    if !business.join("key").is_file() {
        atomic(&business.join("key"), random(32)?.as_bytes(), 0o444)?;
    }
    business_gate(instance, settings, false)?;
    ensure_business_network(docker, settings)?;
    let tls = dir.join("tls");
    mkdir(&tls, 0o755)?;
    atomic(&tls.join("cert.pem"), &material.cert, 0o444)?;
    atomic(&tls.join("key.pem"), &material.key, 0o444)?;
    if let Some(ca) = material.ca {
        atomic(&dir.join("management-ca.pem"), &ca, 0o600)?;
    } else if dir.join("management-ca.pem").is_file() {
        fs::remove_file(dir.join("management-ca.pem"))?;
        crate::host::sync_dir(&dir)?;
    }
    setup(docker, release, settings, control, &origin)?;
    write_json_mode(&lifecycle(instance), &json!({"state":"starting"}), 0o644)?;
    control.enabled = true;
    control.save(instance)?;
    let result = refresh_business_services(docker, release, guard)
        .and_then(|_| reconcile(docker, release, settings, Some(guard)));
    if let Err(error) = result {
        stop(docker, settings, control, Some(error.code), Some(guard))?;
        refresh_business_services(docker, release, guard)?;
        return Err(error);
    }
    Ok(json!({"enabled":true,"origin":control.origin,"bind":control.bind}))
}

pub fn execute(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    action: &Action,
    guard: &fs::File,
) -> Result<Value> {
    let instance = docker.instance;
    let mut control = Control::load(instance, settings)?;
    match action {
        Action::Status => {
            return Ok(json!({
                "enabled":control.enabled,"origin":control.origin,"bind":control.bind,"users":control.users.len(),
                "runtime":installed(instance, settings),
            }));
        }
        Action::Refresh => {
            if !control.enabled {
                return fail("OPS_DISABLED", 3);
            }
            transaction::assert_idle(instance)?;
            reconcile(docker, release, settings, Some(guard))?;
            let installed = crate::operations::status(docker, release, settings)?;
            crate::ops_monitor::publish(docker, settings, &installed, true)?;
            return Ok(json!({"ok":true}));
        }
        Action::Approve { request_id, .. } => {
            return crate::ops_queue::approve(docker, settings, request_id);
        }
        Action::Reject { request_id } => return crate::ops_queue::reject(instance, request_id),
        Action::ListUsers => {
            return Ok(json!({"users":control.users.values().map(|user| {
            json!({"id":user.id,"username":user.username,"role":user.role,"active":user.active})
        }).collect::<Vec<_>>()}));
        }
        Action::Enable(args) => {
            return enable(docker, release, settings, &mut control, args, guard);
        }
        Action::Disable { .. } => {
            let enabled = control.enabled;
            stop(docker, settings, &mut control, None, Some(guard))?;
            if enabled
                && transaction::assert_idle(instance).is_ok()
                && transaction::teaching_window(docker, release, false).is_ok()
            {
                refresh_business_services(docker, release, guard)?;
            }
            return Ok(json!({"ok":true,"enabled":false}));
        }
        Action::CreateUser { username, role } => control.add(username, *role)?,
        Action::ActivateUser { username } => {
            let user = control.user(username)?;
            if user.active {
                return fail("OPS_USER_ALREADY_ACTIVE", 3);
            }
            user.password_hash = password()?;
            user.active = true;
            user.generation = random(16)?;
            user.mfa_generation = random(16)?;
        }
        Action::ExportSecurity { output } => {
            crate::ops_security::export(output, &control.export())?;
            return Ok(json!({"exported":true,"users":control.users.len()}));
        }
        Action::ImportSecurity { input, .. } => {
            if control.enabled {
                return fail("OPS_DISABLE_BEFORE_SECURITY_IMPORT", 3);
            }
            let roster: SecurityRoster = crate::ops_security::import(input)?;
            let source = roster.instance_id.clone();
            let previous_origin = roster.origin.clone();
            let previous_bind = roster.bind;
            let imported = control.recover(roster)?;
            control.save(instance)?;
            return Ok(json!({"importedDisabled":imported,"sourceInstance":source,
                "previousOrigin":previous_origin,"previousBind":previous_bind}));
        }
        Action::ExportAudit { output } => {
            let mut archive = audit_command(docker, settings, guard, &["export"])?;
            archive["instanceId"] = json!(settings.instance_id);
            archive["hostRequests"] = json!(crate::ops_queue::audit(instance)?);
            let mut data = serde_json::to_vec_pretty(&archive)?;
            data.push(b'\n');
            crate::ops_security::save_new(output, &data)?;
            return Ok(json!({"exported":true}));
        }
        Action::PruneAudit { retention_days, .. } => {
            return audit_command(
                docker,
                settings,
                guard,
                &["prune", &retention_days.to_string()],
            );
        }
        Action::ResetPassword { username } => {
            let user = control.user(username)?;
            user.password_hash = password()?;
            user.generation = random(16)?;
        }
        Action::RevokeSessions { username } => control.user(username)?.generation = random(16)?,
        Action::ResetMfa { username } => {
            let user = control.user(username)?;
            user.generation = random(16)?;
            user.mfa_generation = random(16)?;
        }
        Action::SetRole { username, role } => {
            let user = control.user(username)?;
            user.role = *role;
            user.generation = random(16)?;
            if control.enabled {
                control.ensure_owner()?;
            }
        }
        Action::DisableUser { username } => {
            let user = control.user(username)?;
            user.active = false;
            user.generation = random(16)?;
            if control.enabled {
                control.ensure_owner()?;
            }
        }
    }
    control.save(instance)?;
    Ok(json!({"ok":true,"enabled":control.enabled}))
}
