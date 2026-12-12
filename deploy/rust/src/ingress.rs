//! Versioned host configuration for the public HTTPS origins and listeners.

use crate::host::{
    Compose, Docker, Error, Instance, Layout, Release, Result, Settings, fail, hostname, read_json,
    secure_file, sync_dir, write_json,
};
use crate::manifest::{hex, strict_json};
use crate::tls;
use crate::{dns, external, operations, transaction};
use clap::{Args, Subcommand};
use reqwest::Url;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fmt;
use std::fs::{self, File};
use std::io::{ErrorKind, Write};
use std::net::{Ipv4Addr, TcpListener};
use std::os::unix::fs::MetadataExt;
use std::path::PathBuf;
use tempfile::NamedTempFile;

pub const FILE: &str = "ingress.json";
pub(crate) const CADDYFILE: &str = "/run/banira-ingress/Caddyfile";

#[derive(Subcommand)]
pub enum Action {
    /// Show the stored ingress contract or the defaults inferred for an older instance.
    Show,
    /// Review or apply changes to the managed IPv4 listeners.
    Configure(Configure),
    /// Render an authenticated, host-local external reverse proxy configuration.
    Export(external::Export),
}

#[derive(Args)]
pub struct Configure {
    #[command(flatten)]
    pub listen: Listen,
    #[arg(long)]
    pub dry_run: bool,
    #[arg(long)]
    pub yes: bool,
}

#[derive(Args, Clone, Default)]
pub struct Listen {
    #[arg(long, help = "IPv4 listener address (default: 0.0.0.0)")]
    pub listen_address: Option<Ipv4Addr>,
    #[arg(long, value_parser = clap::value_parser!(u16).range(1..), help = "Host HTTP port (default: 80)")]
    pub http_port: Option<u16>,
    #[arg(long, value_parser = clap::value_parser!(u16).range(1..), help = "Public HTTPS port (default: 443)")]
    pub https_port: Option<u16>,
    #[arg(
        long,
        conflicts_with = "http_port",
        help = "Disable the HTTP listener and redirects"
    )]
    pub disable_http: bool,
}

impl Listen {
    pub fn specified(&self) -> bool {
        self.listen_address.is_some()
            || self.http_port.is_some()
            || self.https_port.is_some()
            || self.disable_http
    }

    pub fn apply(&self, mut ingress: Ingress) -> Result<Ingress> {
        let Endpoint::Managed {
            listen_address,
            http_port,
            https_port,
        } = ingress.endpoint
        else {
            return fail("INGRESS_MUST_BE_MANAGED", 3);
        };
        let https_port = self.https_port.unwrap_or(https_port);
        ingress.endpoint = Endpoint::Managed {
            listen_address: self.listen_address.unwrap_or(listen_address),
            http_port: if self.disable_http {
                None
            } else {
                self.http_port.or(http_port)
            },
            https_port,
        };
        ingress.app_origin = Origin::new(ingress.app_origin.hostname(), https_port)?;
        ingress.resource_origin = Origin::new(ingress.resource_origin.hostname(), https_port)?;
        ingress.validate()
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(try_from = "String", into = "String")]
pub struct Origin {
    hostname: String,
    port: u16,
}

impl Origin {
    pub fn new(host: &str, port: u16) -> Result<Self> {
        if port == 0 {
            return fail("INVALID_PORT", 3);
        }
        Self::parse(&format!("https://{}:{port}", hostname(host)?))
    }

    pub fn parse(value: &str) -> Result<Self> {
        let authority = value
            .strip_prefix("https://")
            .map(|value| value.strip_suffix('/').unwrap_or(value))
            .ok_or_else(|| Error::new("INVALID_ORIGINS", 3))?;
        // Check the raw authority as well: URL parsing can normalize dotted paths,
        // strip control characters or accept an empty username.
        if authority.is_empty()
            || !authority
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'-' | b'.' | b':'))
            || authority.ends_with(':')
        {
            return fail("INVALID_ORIGINS", 3);
        }
        let url = Url::parse(value).map_err(|_| Error::new("INVALID_ORIGINS", 3))?;
        let host = url
            .domain()
            .ok_or_else(|| Error::new("INVALID_ORIGINS", 3))?;
        let port = url.port_or_known_default().unwrap_or(443);
        if port == 0 {
            return fail("INVALID_PORT", 3);
        }
        Ok(Self {
            hostname: hostname(host)?,
            port,
        })
    }

    pub fn hostname(&self) -> &str {
        &self.hostname
    }

    pub fn port(&self) -> u16 {
        self.port
    }

    pub fn authority(&self) -> String {
        if self.port == 443 {
            self.hostname.clone()
        } else {
            format!("{}:{}", self.hostname, self.port)
        }
    }
}

impl fmt::Display for Origin {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "https://{}", self.authority())
    }
}

impl TryFrom<String> for Origin {
    type Error = &'static str;

    fn try_from(value: String) -> std::result::Result<Self, Self::Error> {
        Self::parse(&value).map_err(|err| err.code)
    }
}

impl From<Origin> for String {
    fn from(value: Origin) -> Self {
        value.to_string()
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum CertificateMode {
    Public,
    Internal,
    Custom,
    Site,
    External,
    Dns,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(
    tag = "mode",
    rename_all = "lowercase",
    rename_all_fields = "camelCase",
    deny_unknown_fields
)]
pub enum Endpoint {
    Managed {
        listen_address: Ipv4Addr,
        http_port: Option<u16>,
        https_port: u16,
    },
    External {
        app_port: u16,
        resource_port: u16,
    },
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Ingress {
    pub schema_version: u8,
    pub app_origin: Origin,
    pub resource_origin: Origin,
    pub endpoint: Endpoint,
    pub tls_mode: CertificateMode,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub external_ca_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dns: Option<dns::Config>,
}

impl Ingress {
    pub fn managed(
        app: &str,
        resource: &str,
        tls_mode: CertificateMode,
        dns: Option<dns::Config>,
    ) -> Result<Self> {
        Self {
            schema_version: 1,
            app_origin: Origin::new(app, 443)?,
            resource_origin: Origin::new(resource, 443)?,
            endpoint: Endpoint::Managed {
                listen_address: Ipv4Addr::UNSPECIFIED,
                http_port: Some(80),
                https_port: 443,
            },
            tls_mode,
            external_ca_sha256: None,
            dns,
        }
        .validate()
    }

    pub fn validate(self) -> Result<Self> {
        if self.schema_version != 1 {
            return fail("UNSUPPORTED_INGRESS_SCHEMA", 3);
        }
        if self.app_origin.hostname() == self.resource_origin.hostname() {
            return fail("SAME_ORIGIN", 3);
        }
        if self.app_origin.port() != self.resource_origin.port() {
            return fail("INGRESS_ORIGIN_PORT_MISMATCH", 3);
        }
        match (self.tls_mode, &self.dns) {
            (CertificateMode::Dns, Some(config)) => config.validate()?,
            (CertificateMode::Dns, None) | (_, Some(_)) => return fail("INVALID_DNS_CONFIG", 3),
            _ => (),
        }
        if self
            .external_ca_sha256
            .as_ref()
            .is_some_and(|digest| self.tls_mode != CertificateMode::External || !hex(digest, 64))
        {
            return fail("INVALID_INGRESS_CA", 3);
        }
        match self.endpoint {
            Endpoint::Managed {
                listen_address,
                http_port,
                https_port,
            } => {
                if https_port == 0 || http_port == Some(0) || http_port == Some(https_port) {
                    return fail("INGRESS_PORT_CONFLICT", 3);
                }
                if listen_address.is_multicast() || listen_address.is_broadcast() {
                    return fail("INGRESS_INVALID_ADDRESS", 3);
                }
                if self.app_origin.port() != https_port {
                    return fail("INGRESS_ORIGIN_PORT_MISMATCH", 3);
                }
                if self.tls_mode == CertificateMode::External {
                    return fail("INGRESS_TLS_MODE", 3);
                }
                if self.tls_mode == CertificateMode::Public
                    && (http_port != Some(80) || https_port != 443)
                {
                    return Err(Error::with_message(
                        "PUBLIC_ACME_PORTS_REQUIRED",
                        3,
                        "Public ACME requires HTTP 80 and HTTPS 443. Select internal, custom or DNS-01 for other ports.",
                    ));
                }
            }
            Endpoint::External {
                app_port,
                resource_port,
            } => {
                if app_port == 0
                    || resource_port == 0
                    || app_port == resource_port
                    || [app_port, resource_port].contains(&self.app_origin.port())
                {
                    return fail("INGRESS_PORT_CONFLICT", 3);
                }
                if self.tls_mode != CertificateMode::External {
                    return fail("INGRESS_TLS_MODE", 3);
                }
            }
        }
        Ok(self)
    }

    pub fn load(instance: &Instance) -> Result<Option<Self>> {
        let path = instance.config.join(FILE);
        match fs::symlink_metadata(&path) {
            Err(error) if error.kind() == ErrorKind::NotFound => return Ok(None),
            Err(error) => return Err(error.into()),
            Ok(meta) if meta.mode() & 0o077 != 0 => return fail("INGRESS_CONFIG_PERMISSIONS", 3),
            Ok(_) => {}
        }
        let bytes = secure_file(&path, 16_384, None)?;
        let config: Self = serde_json::from_value(strict_json(&bytes)?)
            .map_err(|_| Error::new("INVALID_INGRESS_CONFIG", 3))?;
        config.validate().map(Some)
    }

    pub fn save(&self, instance: &Instance) -> Result<()> {
        self.clone().validate()?;
        write_json(&instance.config.join(FILE), self)
    }

    pub fn legacy(layout: &Layout, tls_mode: CertificateMode) -> Result<Self> {
        Self {
            schema_version: 1,
            app_origin: Origin::parse(layout.origins.get("app").map_or("", String::as_str))?,
            resource_origin: Origin::parse(
                layout.origins.get("resource").map_or("", String::as_str),
            )?,
            endpoint: Endpoint::Managed {
                listen_address: Ipv4Addr::UNSPECIFIED,
                http_port: Some(80),
                https_port: 443,
            },
            tls_mode,
            external_ca_sha256: None,
            dns: None,
        }
        .validate()
    }

    pub fn origins(&self) -> BTreeMap<String, String> {
        BTreeMap::from([
            ("app".into(), self.app_origin.to_string()),
            ("resource".into(), self.resource_origin.to_string()),
        ])
    }

    pub fn listeners(&self) -> Vec<(Ipv4Addr, u16, u16)> {
        match self.endpoint {
            Endpoint::Managed {
                listen_address,
                http_port,
                https_port,
            } => {
                let mut listeners = Vec::with_capacity(2);
                if let Some(port) = http_port {
                    listeners.push((listen_address, port, 80));
                }
                listeners.push((listen_address, https_port, 443));
                listeners
            }
            Endpoint::External {
                app_port,
                resource_port,
            } => vec![
                (Ipv4Addr::LOCALHOST, app_port, 5000),
                (Ipv4Addr::LOCALHOST, resource_port, 5001),
            ],
        }
    }

    pub fn ports(&self, current: &[(Ipv4Addr, u16)]) -> BTreeMap<String, &'static str> {
        self.listeners()
            .into_iter()
            .map(|(ip, port, _)| {
                let state = if current.iter().any(|(old_ip, old_port)| {
                    *old_port == port
                        && (*old_ip == ip || old_ip.is_unspecified() || ip.is_unspecified())
                }) {
                    "current"
                } else {
                    match TcpListener::bind((ip, port)) {
                        Ok(_) => "available",
                        Err(error) => match error.kind() {
                            ErrorKind::AddrInUse => "in-use",
                            ErrorKind::AddrNotAvailable => "address-not-assigned",
                            ErrorKind::PermissionDenied => "permission-denied",
                            _ => "unavailable",
                        },
                    }
                };
                (port.to_string(), state)
            })
            .collect()
    }

    pub fn check_ports(docker: &Docker<'_>, ports: &BTreeMap<String, &str>) -> Result<()> {
        for state in ports.values() {
            match *state {
                "available" | "current" => (),
                "in-use" => return fail("HTTPS_PORT_IN_USE", 3),
                "address-not-assigned" => return fail("INGRESS_ADDRESS_NOT_ASSIGNED", 3),
                "permission-denied" => {
                    // Docker publishes ports from the daemon's namespace and with its own UID.
                    let security =
                        docker.text(&["info", "--format", "{{json .SecurityOptions}}"])?;
                    if security.contains("name=rootless") {
                        return fail("INGRESS_BIND_PERMISSION", 3);
                    }
                }
                _ => return fail("INGRESS_BIND_UNAVAILABLE", 3),
            }
        }
        Ok(())
    }

    pub(crate) fn origins_env(&self) -> Value {
        json!({"environment":{
            "BANIRA_APP_ORIGIN":self.app_origin.to_string(),
            "BANIRA_RESOURCE_ORIGIN":self.resource_origin.to_string()
        }})
    }

    pub(crate) fn overlay(
        &self,
        instance: &Instance,
        release: &Release,
        image: &str,
    ) -> Result<NamedTempFile> {
        if self.tls_mode == CertificateMode::External {
            return external::overlay(instance, release, image, self);
        }
        if self.tls_mode == CertificateMode::Site
            || !matches!(self.endpoint, Endpoint::Managed { .. })
        {
            return fail("INGRESS_TLS_MODE", 3);
        }
        let mut file = NamedTempFile::new()?;
        let origins = self.origins_env();
        let ports = self.listeners().into_iter().map(|(ip, port, target)| {
            json!({"host_ip":ip,"published":port.to_string(),"target":target,"protocol":"tcp"})
        }).collect::<Vec<_>>();
        // Compose copies inline configs into the container root, which fails
        // with read_only. A stable, content-addressed bind also survives
        // process exits, Docker restarts and rollback to an earlier origin.
        let contents = self.caddyfile()?;
        let path = ingress_file(instance, &contents)?;
        let configs = json!({"banira_ingress":{"file":path}});
        let mut command = vec![
            "caddy",
            "run",
            "--config",
            CADDYFILE,
            "--adapter",
            "caddyfile",
        ];
        let dns_settings = if let Some(config) = &self.dns {
            let image = release
                .dns_image
                .as_ref()
                .filter(|image| crate::manifest::digest(&image.digest))
                .ok_or_else(|| Error::new("INGRESS_MANIFEST_REQUIRED", 3))?;
            dns::check_credentials(instance, config.provider)?;
            command.extend(["--envfile", dns::CONTAINER_CREDENTIALS]);
            let reference = release
                .local_images
                .as_ref()
                .and_then(|images| images.caddy.as_ref())
                .map_or_else(|| Ok(image.reference()), |receipt| receipt.name())?;
            let image = json!(reference);
            let volume = json!([{"type":"bind","source":dns::credentials(instance),"target":dns::CONTAINER_CREDENTIALS,
                "read_only":true,"bind":{"create_host_path":false}}]);
            format!(
                "    image: {image}\n    volumes: {volume}\n    cap_drop: [ALL]\n    cap_add: [NET_BIND_SERVICE]\n    security_opt: [no-new-privileges:true]\n"
            )
        } else {
            String::new()
        };
        let command = json!(command);
        let mount = json!([{"source":"banira_ingress","target":CADDYFILE}]);
        write!(
            file,
            "services:\n  app: {origins}\n  worker: {origins}\n  resources: {origins}\n  caddy:\n{dns_settings}    ports: !override {}\n    command: {command}\n    configs: {mount}\nconfigs: {configs}\n",
            json!(ports)
        )?;
        Ok(file)
    }

    pub(crate) fn caddyfile(&self) -> Result<String> {
        let Endpoint::Managed { http_port, .. } = self.endpoint else {
            return fail("INGRESS_MUST_BE_MANAGED", 3);
        };
        let tls = match self.tls_mode {
            CertificateMode::Public => String::new(),
            CertificateMode::Internal => "\ttls internal\n".into(),
            CertificateMode::Custom => {
                "\ttls /run/banira-tls/current/chain.pem /run/banira-tls/current/key.pem\n".into()
            }
            CertificateMode::Dns => String::new(),
            _ => return fail("INGRESS_TLS_MODE", 3),
        };
        let mut content = String::from(
            "{\n\tauto_https disable_redirects\n\tservers {\n\t\tprotocols h1 h2\n\t}\n}\n",
        );
        for (origin, upstream, resource) in [
            (&self.app_origin, "app:5000", false),
            (&self.resource_origin, "resources:5001", true),
        ] {
            let tls = self
                .dns
                .as_ref()
                .map_or_else(|| tls.clone(), |config| config.issuer(resource));
            let host = origin.hostname();
            let authority = origin.authority();
            if http_port.is_some() {
                content.push_str(&format!(
                    "http://{host}:80 {{\n\tredir {origin}{{uri}} 308\n}}\n"
                ));
            }
            let headers = if resource {
                "\t\theader_up -Cookie\n\t\theader_up -Authorization\n"
            } else {
                ""
            };
            let log = if resource {
                ""
            } else {
                "\tlog {\n\t\tformat filter {\n\t\t\twrap json\n\t\t\tfields {\n\t\t\t\trequest>uri delete\n\t\t\t\trequest>headers delete\n\t\t\t\trequest>remote_ip delete\n\t\t\t\trequest>client_ip delete\n\t\t\t\tresp_headers delete\n\t\t\t}\n\t\t}\n\t}\n"
            };
            content.push_str(&format!("https://{host}:443 {{\n{tls}\theader -Server\n\theader >Strict-Transport-Security \"max-age=31536000\"\n\tencode zstd gzip\n\treverse_proxy {upstream} {{\n\t\theader_up Host {authority}\n\t\theader_up X-Forwarded-Host {authority}\n\t\theader_up X-Forwarded-Proto https\n\t\theader_up -Forwarded\n\t\theader_up -X-Forwarded-Port\n\t\theader_up -X-Banira-Ops-Permit\n\t\theader_up -X-Banira-Proxy-Token\n{headers}\t}}\n{log}}}\n"));
        }
        Ok(content)
    }
}

fn ingress_file(instance: &Instance, contents: &str) -> Result<PathBuf> {
    let digest = crate::manifest::sha256(contents.as_bytes())?;
    let path = instance.config.join(format!("Caddyfile-{digest}"));
    if path.try_exists()? || path.is_symlink() {
        if secure_file(&path, 128 * 1024, None)? != contents.as_bytes() {
            return fail("INGRESS_CONFIG_CHANGED", 3);
        }
    } else {
        crate::host::atomic(&path, contents.as_bytes(), 0o600)?;
    }
    Ok(path)
}

pub fn show(instance: &Instance, layout: &Layout) -> Result<Value> {
    if let Some(config) = Ingress::load(instance)? {
        return Ok(json!({"ingress":config,"legacyInferred":false}));
    }
    let mode: CertificateMode = serde_json::from_value(tls::describe(instance)?)?;
    let config = Ingress::legacy(layout, mode)?;
    let mut summary = json!({"ingress":config,"legacyInferred":true});
    if mode == CertificateMode::Site || instance.config.join("compose.host.yaml").exists() {
        summary["warning"] = json!(
            "Review administrator-managed Caddy and Compose overrides before changing ingress. The listener values shown are historical defaults."
        );
    }
    Ok(summary)
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Change {
    schema_version: u8,
    instance_id: String,
    release: Release,
    previous: Option<Ingress>,
    previous_origins: BTreeMap<String, String>,
    outcome: Option<Outcome>,
}

#[derive(Clone, Copy, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Outcome {
    Applied,
    Restored,
}

fn change_file(instance: &Instance) -> PathBuf {
    instance.state.join("ingress-change.json")
}

pub(crate) fn pending(instance: &Instance) -> Result<bool> {
    match fs::symlink_metadata(change_file(instance)) {
        Ok(_) => Ok(true),
        Err(error) if error.kind() == ErrorKind::NotFound => Ok(false),
        Err(error) => Err(error.into()),
    }
}

pub(crate) fn assert_idle(instance: &Instance) -> Result<()> {
    if dns::rotation_pending(instance) {
        return fail("DNS_ROTATION_RECOVERY_REQUIRED", 5);
    }
    if pending(instance)? {
        return Err(Error::with_message(
            "INGRESS_CHANGE_ACTIVE",
            5,
            "Use banira resume to complete the ingress change.",
        ));
    }
    Ok(())
}

fn live_ports(docker: &Docker<'_>, release: &Release) -> Result<Vec<(Ipv4Addr, u16)>> {
    let ids = docker.call(release, &["ps", "-q", "caddy"], 30)?;
    let id = std::str::from_utf8(&ids).unwrap_or_default().trim();
    if id.is_empty() {
        return Ok(vec![]);
    }
    if !hex(id, 64) {
        return fail("INVALID_CONTAINER_ID", 4);
    }
    let raw = docker.text(&["inspect", "--format", "{{json .NetworkSettings.Ports}}", id])?;
    let bindings = strict_json(raw.as_bytes())?;
    let mut ports = Vec::new();
    for entry in bindings
        .as_object()
        .into_iter()
        .flat_map(|bindings| bindings.values())
    {
        for binding in entry.as_array().into_iter().flatten() {
            let ip = binding["HostIp"].as_str().and_then(|ip| ip.parse().ok());
            let port = binding["HostPort"]
                .as_str()
                .and_then(|port| port.parse().ok());
            if let (Some(ip), Some(port)) = (ip, port) {
                ports.push((ip, port));
            }
        }
    }
    Ok(ports)
}

fn record_outcome(instance: &Instance, change: &mut Change, outcome: Outcome) -> Result<()> {
    change.outcome = Some(outcome);
    write_json(&change_file(instance), change)
}

fn complete(instance: &Instance) -> Result<()> {
    transaction::gate(instance, false)?;
    fs::remove_file(change_file(instance))?;
    sync_dir(&instance.state)
}

fn activate(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    project_lock: &File,
) -> Result<()> {
    // The current schema was verified before the cutover. Only recreate listeners and processes.
    let scratch = tempfile::tempdir_in(&docker.instance.state)?;
    let overlay = scratch.path().join("compose.ingress-change.yaml");
    let rendered = operations::render(docker, release, Compose::default())?;
    let mut command = rendered["services"]["app"]["command"].clone();
    let migrator = format!(
        "{} {} db upgrade",
        crate::host::MANAGE[0],
        crate::host::MANAGE[1]
    );
    let script = command[2]
        .as_str()
        .ok_or_else(|| Error::new("UNKNOWN_APP_STARTUP", 3))?;
    if command[0] != "/bin/sh"
        || command[1] != "-ec"
        || script
            .lines()
            .filter(|line| line.trim() == migrator)
            .count()
            != 1
    {
        return fail("UNKNOWN_APP_STARTUP", 3);
    }
    command[2] = json!(
        script
            .lines()
            .filter(|line| line.trim() != migrator)
            .collect::<Vec<_>>()
            .join("\n")
    );
    write_json(&overlay, &json!({"services":{"app":{"command":command}}}))?;
    let files = Compose {
        extra: Some(&overlay),
        ..Compose::default()
    };
    if operations::inspect(docker, release, files)? != settings.layout {
        return fail("INGRESS_LAYOUT_CHANGED", 4);
    }
    operations::start_with(docker, release, files, Some(project_lock))?;
    tls::wait_for_origins(docker.instance, &settings.layout.origins, 15)?;
    transaction::verify(docker, release, settings)?;
    write_json(&docker.instance.config.join("instance.json"), settings)
}

fn restore_previous(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    change: &mut Change,
    project_lock: &File,
) -> Result<()> {
    let instance = docker.instance;
    transaction::gate(instance, true)?;
    if let Some(previous) = &change.previous {
        if previous.origins() != change.previous_origins {
            return fail("INVALID_INGRESS_JOURNAL", 5);
        }
        previous.save(instance)?;
    } else if let Err(error) = fs::remove_file(instance.config.join(FILE))
        && error.kind() != ErrorKind::NotFound
    {
        return Err(error.into());
    }
    sync_dir(&instance.config)?;
    let mut restored = settings.clone();
    restored.layout.origins.clone_from(&change.previous_origins);
    activate(docker, release, &restored, project_lock)?;
    record_outcome(instance, change, Outcome::Restored)
}

pub fn resume(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    project_lock: &File,
) -> Result<Option<(Value, u8)>> {
    let instance = docker.instance;
    if !pending(instance)? {
        return Ok(None);
    }
    let mut change: Change = read_json(&change_file(instance))?;
    if change.schema_version != 1
        || change.instance_id != settings.instance_id
        || change.release != *release
    {
        return fail("INVALID_INGRESS_JOURNAL", 5);
    }
    if change.outcome.is_none() {
        restore_previous(docker, release, settings, &mut change, project_lock)
            .map_err(|_| Error::new("INGRESS_RECOVERY_REQUIRED", 5))?;
    }
    complete(instance)?;
    Ok(Some((json!({"ok":true,"ingressChange":change.outcome}), 0)))
}

pub fn configure(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    args: &Configure,
    project_lock: &File,
) -> Result<Value> {
    let instance = docker.instance;
    transaction::assert_idle(instance)?;
    if ["compose.Caddyfile", "compose.host.yaml"]
        .iter()
        .any(|file| instance.config.join(file).exists())
    {
        return fail("INGRESS_ADMIN_OVERRIDE", 3);
    }
    let previous = Ingress::load(instance)?;
    let current = match &previous {
        Some(config) => config.clone(),
        None => Ingress::legacy(
            &settings.layout,
            serde_json::from_value(tls::describe(instance)?)?,
        )?,
    };
    if current.origins() != settings.layout.origins {
        return fail("INSTALLED_CONFIG_CHANGED", 3);
    }
    let new = args.listen.apply(current.clone())?;
    let ports = new.ports(&live_ports(docker, release)?);
    let plan = json!({"previous":current,"ingress":new,"localPorts":ports,
        "originsChanged":current.origins() != new.origins(),"dryRun":args.dry_run,
        "affectedBrowserState":"A changed origin affects sessions, offline drafts, PWA installations and bookmarks. Sync drafts before switching."});
    if args.dry_run || new == current {
        return Ok(plan);
    }
    Ingress::check_ports(docker, &ports)?;
    if operations::inspect(docker, release, Compose::default())? != settings.layout {
        return fail("INSTALLED_CONFIG_CHANGED", 3);
    }
    transaction::verify(docker, release, settings)?;
    transaction::teaching_window(docker, release, false)?;
    operations::prepare_gate(instance)?;
    let mut change = Change {
        schema_version: 1,
        instance_id: settings.instance_id.clone(),
        release: release.clone(),
        previous,
        previous_origins: settings.layout.origins.clone(),
        outcome: None,
    };
    let mut next = settings.clone();
    next.layout.origins = new.origins();
    write_json(&change_file(instance), &change)?;
    let applied = transaction::gate(instance, true)
        .and_then(|()| new.save(instance))
        .and_then(|()| activate(docker, release, &next, project_lock));
    if let Err(error) = applied {
        restore_previous(docker, release, settings, &mut change, project_lock)
            .map_err(|_| Error::new("INGRESS_RECOVERY_REQUIRED", 5))?;
        complete(instance)?;
        return Err(error);
    }
    record_outcome(instance, &mut change, Outcome::Applied)?;
    complete(instance)?;
    Ok(json!({"ok":true,"ingress":new}))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{PermissionsExt, symlink};

    fn layout() -> Layout {
        Layout {
            origins: BTreeMap::from([
                ("app".into(), "https://app.school.test".into()),
                ("resource".into(), "https://files.school.test".into()),
            ]),
            volumes: BTreeMap::new(),
            database: "sqlite".into(),
        }
    }

    #[test]
    fn protects_read_only_ingress_across_restarts() {
        let tmp = tempfile::tempdir().unwrap();
        let instance = Instance::new(tmp.path()).unwrap();
        fs::create_dir_all(&instance.config).unwrap();
        let first = ingress_file(&instance, "one").unwrap();
        let second = ingress_file(&instance, "two").unwrap();
        assert_ne!(first, second);
        assert_eq!(ingress_file(&instance, "one").unwrap(), first);
        fs::write(&first, "changed").unwrap();
        assert!(ingress_file(&instance, "one").is_err());
        fs::remove_file(&first).unwrap();
        std::os::unix::fs::symlink(second, first).unwrap();
        assert!(ingress_file(&instance, "one").is_err());
    }

    #[test]
    fn normalizes_https_origins_and_preserves_nonstandard_ports() {
        assert_eq!(
            Origin::parse("https://APP.School.test.:443/")
                .unwrap()
                .to_string(),
            "https://app.school.test"
        );
        let origin = Origin::parse("https://app.school.test:8443").unwrap();
        assert_eq!(origin.hostname(), "app.school.test");
        assert_eq!(origin.authority(), "app.school.test:8443");
        assert_eq!(origin.to_string(), "https://app.school.test:8443");
        for invalid in [
            "http://a.test",
            "https://a.test:0",
            "https://a.test:65536",
            "https://a.test:",
            "https://127.0.0.1",
            "https://[::1]",
            "https://0x7f.0.0.0x1",
            "https://admin@a.test",
            "https://@a.test",
            "https://a.test?",
            "https://a.test#",
            "https://a.test/.",
            "https://a.test/%2e",
            "https://a.test/dir",
            "https://a.test\\",
            "https://a.test\t",
            "https://é.test",
        ] {
            assert!(Origin::parse(invalid).is_err(), "{invalid:?}");
        }
        assert!(Origin::new("0x7f.0.0.0x1", 443).is_err());
    }

    #[test]
    fn rejects_shared_hostnames_and_invalid_listeners() {
        let config = Ingress::legacy(&layout(), CertificateMode::Internal).unwrap();
        let mut invalid = config.clone();
        invalid.resource_origin = Origin::parse("https://APP.SCHOOL.TEST:8443").unwrap();
        assert_eq!(invalid.validate().unwrap_err().code, "SAME_ORIGIN");
        let mut invalid = config.clone();
        invalid.endpoint = Endpoint::Managed {
            listen_address: Ipv4Addr::LOCALHOST,
            http_port: Some(443),
            https_port: 443,
        };
        assert_eq!(
            invalid.validate().unwrap_err().code,
            "INGRESS_PORT_CONFLICT"
        );
        let mut invalid = config.clone();
        invalid.endpoint = Endpoint::Managed {
            listen_address: Ipv4Addr::LOCALHOST,
            http_port: None,
            https_port: 443,
        };
        assert!(invalid.clone().validate().is_ok());
        invalid.tls_mode = CertificateMode::Public;
        assert_eq!(
            invalid.validate().unwrap_err().code,
            "PUBLIC_ACME_PORTS_REQUIRED"
        );
        let mut invalid = config;
        invalid.schema_version = 2;
        assert_eq!(
            invalid.validate().unwrap_err().code,
            "UNSUPPORTED_INGRESS_SCHEMA"
        );
    }

    #[test]
    fn infers_old_configuration_and_rejects_ambiguous_or_unprotected_files() {
        let directory = tempfile::tempdir().unwrap();
        let instance = Instance::new(directory.path()).unwrap();
        instance.initialize().unwrap();
        assert!(Ingress::load(&instance).unwrap().is_none());
        let summary = show(&instance, &layout()).unwrap();
        assert_eq!(summary["legacyInferred"], true);
        assert_eq!(
            summary["ingress"]["endpoint"],
            json!({
                "mode":"managed","listenAddress":"0.0.0.0","httpPort":80,"httpsPort":443
            })
        );
        assert!(!instance.config.join(FILE).exists());
        let config = Ingress::legacy(&layout(), CertificateMode::Public).unwrap();
        config.save(&instance).unwrap();
        assert_eq!(Ingress::load(&instance).unwrap(), Some(config.clone()));
        let path = instance.config.join(FILE);
        assert_eq!(fs::metadata(&path).unwrap().mode() & 0o777, 0o600);

        let serialized = serde_json::to_string(&config).unwrap();
        for field in [r#""schemaVersion":1,"#, r#""unknown":true,"#] {
            fs::write(&path, serialized.replacen('{', &format!("{{{field}"), 1)).unwrap();
            assert!(Ingress::load(&instance).is_err());
        }
        let invalid = serialized.replace("0.0.0.0", "::1");
        fs::write(&path, invalid).unwrap();
        assert!(Ingress::load(&instance).is_err());

        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(
            Ingress::load(&instance).unwrap_err().code,
            "INGRESS_CONFIG_PERMISSIONS"
        );
        fs::rename(&path, instance.config.join("original")).unwrap();
        symlink("original", path).unwrap();
        assert!(Ingress::load(&instance).is_err());
    }
}
