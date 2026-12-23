//! Host-owned Caddy HTTPS configuration and certificate verification.

use crate::dns;
use crate::host::{
    Docker, Error, Instance, Release, Result, atomic, fail, random, read_json, secure_file,
    sync_dir, write_json,
};
use crate::ingress::{self, CertificateMode, Ingress, Origin};
use crate::manifest::{hex, sha256};
use clap::{Args, Subcommand, ValueEnum};
use rustls::client::{WebPkiServerVerifier, danger::ServerCertVerifier};
use rustls::crypto::ring;
use rustls::pki_types::{CertificateDer, PrivateKeyDer, ServerName, UnixTime, pem::PemObject};
use rustls::sign::CertifiedKey;
use rustls::{CertificateError, RootCertStore};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs;
use std::io::ErrorKind;
use std::net::ToSocketAddrs;
use std::os::unix::fs::symlink;
use std::path::{Path, PathBuf};
use std::sync::{Arc, mpsc};
use std::time::{Duration, Instant};

// Keep the static CLI and its local TLS test server on the same provider
// as reqwest. This helper does not change the process-wide TLS defaults.
pub(crate) fn crypto_provider() -> Arc<rustls::crypto::CryptoProvider> {
    #[expect(
        deprecated,
        reason = "ring lacks post-quantum key exchange, which certificate validation does not use"
    )]
    let provider = ring::default_provider();
    Arc::new(provider)
}

const PEM_LIMIT: usize = 512 * 1024;
const SITE: &str = "compose.Caddyfile";
const CONTAINER_DIR: &str = "/run/banira-tls";
const CADDYFILE: &str = "/run/banira-tls/current/Caddyfile";
const INTERNAL_ROOT: &str = "/data/caddy/pki/authorities/local/root.crt";

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize, ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Mode {
    Public,
    Internal,
    Custom,
    External,
    Dns,
}

impl From<Mode> for CertificateMode {
    fn from(mode: Mode) -> Self {
        match mode {
            Mode::Public => Self::Public,
            Mode::Internal => Self::Internal,
            Mode::Custom => Self::Custom,
            Mode::External => Self::External,
            Mode::Dns => Self::Dns,
        }
    }
}

#[derive(Args, Clone, Default)]
pub struct InstallTls {
    #[arg(long, value_enum, help = "HTTPS certificate mode (default: public)")]
    pub tls_mode: Option<Mode>,
    #[arg(
        long,
        requires = "key_file",
        help = "PEM server certificate and intermediate chain"
    )]
    pub cert_file: Option<PathBuf>,
    #[arg(
        long,
        requires = "cert_file",
        help = "PEM private key for the server certificate"
    )]
    pub key_file: Option<PathBuf>,
    #[arg(long, help = "Private CA PEM for custom or external HTTPS")]
    pub ca_file: Option<PathBuf>,
    #[command(flatten)]
    pub dns: dns::Options,
}

#[derive(Subcommand)]
pub enum Action {
    /// Export only the public root of the live Caddy internal CA.
    ExportCa,
    /// Verify access to the selected DNS zones and replace Caddy's private credential file.
    DnsCredentials(dns::Rotate),
    /// Validate and replace a managed school certificate in place.
    Renew {
        #[arg(long)]
        cert_file: PathBuf,
        #[arg(long)]
        key_file: PathBuf,
        #[arg(long)]
        ca_file: Option<PathBuf>,
        #[arg(long)]
        yes: bool,
    },
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct CertificateConfig {
    mode: Mode,
}

pub struct Plan {
    pub mode: Mode,
    pub site_override: bool,
    custom: Option<Credentials>,
    pub external_ca: Option<Vec<u8>>,
    dns: Option<DnsSetup>,
}

struct DnsSetup {
    config: dns::Config,
    credentials: Vec<u8>,
    ca: Option<Vec<u8>>,
}

pub(crate) struct Credentials {
    pub cert: Vec<u8>,
    pub key: Vec<u8>,
    pub ca: Option<Vec<u8>>,
}

fn certificates(bytes: &[u8]) -> Result<Vec<CertificateDer<'static>>> {
    let items = CertificateDer::pem_slice_iter(bytes)
        .collect::<std::result::Result<Vec<_>, _>>()
        .map_err(|_| Error::new("TLS_INVALID_CERTIFICATE_PEM", 3))?;
    let sections = bytes
        .windows(10)
        .filter(|block| *block == b"-----BEGIN")
        .count();
    if items.is_empty() || items.len() != sections || items.len() > 20 {
        return fail("TLS_INVALID_CERTIFICATE_PEM", 3);
    }
    Ok(items)
}

fn cert_error(error: &rustls::Error) -> Error {
    use CertificateError as Cert;
    let (code, message) = match error {
        rustls::Error::InvalidCertificate(Cert::Expired | Cert::ExpiredContext { .. }) => {
            ("TLS_CERT_EXPIRED", "The HTTPS certificate has expired.")
        }
        rustls::Error::InvalidCertificate(Cert::NotValidYet | Cert::NotValidYetContext { .. }) => (
            "TLS_CERT_NOT_YET_VALID",
            "Check the HTTPS certificate's validity window and host clock.",
        ),
        rustls::Error::InvalidCertificate(
            Cert::NotValidForName | Cert::NotValidForNameContext { .. },
        ) => (
            "TLS_CERT_HOSTNAME",
            "The HTTPS certificate SAN must cover both Banira hostnames.",
        ),
        rustls::Error::InvalidCertificate(Cert::UnknownIssuer) => (
            "TLS_CERT_UNTRUSTED",
            "Provide the complete intermediate chain and the trusted school root CA, if applicable.",
        ),
        _ => (
            "TLS_CERT_INVALID",
            "The HTTPS certificate chain could not be verified.",
        ),
    };
    Error::with_message(code, 3, message)
}

pub(crate) fn credentials(
    cert: &Path,
    key: &Path,
    ca: Option<&Path>,
    hosts: &[&str],
) -> Result<Credentials> {
    let cert = secure_file(cert, PEM_LIMIT, None)?;
    let key = secure_file(key, PEM_LIMIT, None)?;
    let ca = ca
        .map(|path| secure_file(path, PEM_LIMIT, None))
        .transpose()?;
    let chain = certificates(&cert)?;
    let mut keys = PrivateKeyDer::pem_slice_iter(&key);
    let private_key = keys
        .next()
        .transpose()
        .ok()
        .flatten()
        .filter(|_| {
            key.windows(10)
                .filter(|block| *block == b"-----BEGIN")
                .count()
                == 1
        })
        .ok_or_else(|| Error::new("TLS_INVALID_KEY_PEM", 3))?;
    let signing_key = ring::sign::any_supported_type(&private_key)
        .map_err(|_| Error::new("TLS_KEY_MISMATCH_OR_UNSUPPORTED", 3))?;
    let certified = CertifiedKey::new(chain, signing_key);
    certified
        .keys_match()
        .map_err(|_| Error::new("TLS_KEY_MISMATCH_OR_UNSUPPORTED", 3))?;
    let mut trusted = RootCertStore::empty();
    trusted.add_parsable_certificates(rustls_native_certs::load_native_certs().certs);
    if let Some(ca) = &ca {
        for root in certificates(ca)? {
            trusted.add(root).map_err(|_| Error::new("INVALID_CA", 3))?;
        }
    }
    let verifier =
        WebPkiServerVerifier::builder_with_provider(Arc::new(trusted), crypto_provider())
            .build()
            .map_err(|_| Error::new("TLS_TRUST_UNAVAILABLE", 3))?;
    let (leaf, chain) = certified.cert.split_first().unwrap();
    for host in hosts {
        let name = ServerName::try_from(*host).map_err(|_| Error::new("INVALID_HOSTNAME", 3))?;
        verifier
            .verify_server_cert(leaf, chain, &name, &[], UnixTime::now())
            .map_err(|error| cert_error(&error))?;
    }
    Ok(Credentials { cert, key, ca })
}

fn directory(instance: &Instance) -> PathBuf {
    instance.config.join("tls")
}

fn current(instance: &Instance) -> Result<Option<PathBuf>> {
    let dir = directory(instance);
    if dir.is_symlink() {
        return fail("INVALID_TLS_CONFIG", 3);
    }
    let name = match fs::read_link(dir.join("current")) {
        Ok(name) => name,
        Err(error) if error.kind() == ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    if !name.to_str().is_some_and(|name| hex(name, 24)) {
        return fail("INVALID_TLS_CONFIG", 3);
    }
    let path = dir.join(name);
    if path.is_symlink() || !path.is_dir() {
        return fail("INVALID_TLS_CONFIG", 3);
    }
    Ok(Some(path))
}

pub(crate) fn generation(instance: &Instance) -> Result<Option<String>> {
    Ok(current(instance)?.and_then(|path| path.file_name()?.to_str().map(str::to_owned)))
}

fn activate(instance: &Instance, name: &Path) -> Result<()> {
    let dir = directory(instance);
    let temp = tempfile::tempdir_in(&dir)?;
    symlink(name, temp.path().join("next"))?;
    fs::rename(temp.path().join("next"), dir.join("current"))?;
    sync_dir(&dir)
}

fn write_config(instance: &Instance, mode: Mode, keys: Option<&Credentials>) -> Result<()> {
    let dir = directory(instance);
    fs::create_dir_all(&dir)?;
    let generation = random(12)?;
    let temp = tempfile::tempdir_in(&dir)?;
    let directive = if let Some(keys) = keys {
        atomic(&temp.path().join("chain.pem"), &keys.cert, 0o600)?;
        atomic(&temp.path().join("key.pem"), &keys.key, 0o600)?;
        if let Some(ca) = &keys.ca {
            atomic(&temp.path().join("ca.pem"), ca, 0o600)?;
        }
        format!("tls {CONTAINER_DIR}/{generation}/chain.pem {CONTAINER_DIR}/{generation}/key.pem")
    } else {
        "tls internal".into()
    };
    let mut template = include_str!("../../compose.Caddyfile").to_string();
    for host in ["APP", "RESOURCE"] {
        let site = format!("{{$BANIRA_{host}_HOST}} {{");
        template = template.replace(&site, &format!("{site}\n\t{directive}"));
    }
    atomic(&temp.path().join("Caddyfile"), template.as_bytes(), 0o600)?;
    write_json(
        &temp.path().join("settings.json"),
        &CertificateConfig { mode },
    )?;
    fs::rename(temp.path(), dir.join(&generation))?;
    activate(instance, Path::new(&generation))
}

impl Plan {
    pub fn new(instance: &Instance, tls: &InstallTls, hosts: [&str; 2]) -> Result<Self> {
        let mode = tls.tls_mode.unwrap_or(Mode::Public);
        let site_override = instance.config.join(SITE).is_file();
        if site_override && tls.tls_mode.is_some() {
            return fail("TLS_SITE_CONFIG_EXISTS", 3);
        }
        let custom = match (mode, &tls.cert_file, &tls.key_file) {
            (Mode::Custom, Some(cert), Some(key)) => {
                Some(credentials(cert, key, tls.ca_file.as_deref(), &hosts)?)
            }
            (Mode::Custom, _, _) => return fail("TLS_CERT_KEY_REQUIRED", 3),
            (_, None, None) => None,
            _ => return fail("TLS_MODE_MUST_BE_CUSTOM", 3),
        };
        let external_ca = match (mode, &tls.ca_file) {
            (Mode::External, Some(path)) => {
                let pem = secure_file(path, PEM_LIMIT, None)?;
                certificates(&pem)?;
                Some(pem)
            }
            (Mode::External | Mode::Custom | Mode::Dns, _) | (_, None) => None,
            _ => return fail("TLS_CA_MODE", 3),
        };
        let dns = if mode == Mode::Dns {
            let ca = tls
                .ca_file
                .as_ref()
                .map(|path| -> Result<Vec<u8>> {
                    let pem = secure_file(path, PEM_LIMIT, None)?;
                    certificates(&pem)?;
                    Ok(pem)
                })
                .transpose()?;
            let (config, credentials) = tls.dns.plan(ca.as_deref())?;
            Some(DnsSetup {
                config,
                credentials,
                ca,
            })
        } else {
            if tls.dns.specified() {
                return fail("DNS_FLAGS_REQUIRE_DNS_MODE", 3);
            }
            None
        };
        if let Some(existing) = current(instance)? {
            let stored: CertificateConfig = read_json(&existing.join("settings.json"))?;
            if stored.mode != mode || site_override {
                return fail("TLS_CONFIG_ALREADY_STAGED", 3);
            }
        }
        Ok(Self {
            mode,
            site_override,
            custom,
            external_ca,
            dns,
        })
    }

    pub fn configure(&self, instance: &Instance) -> Result<()> {
        if self.mode == Mode::External {
            crate::external::configure(instance, self.external_ca.as_deref())?;
        } else if let Some(dns) = &self.dns {
            dns::configure(instance, &dns.credentials, dns.ca.as_deref())?;
        } else if self.mode != Mode::Public && current(instance)?.is_none() {
            write_config(instance, self.mode, self.custom.as_ref())?;
        }
        Ok(())
    }

    pub fn dns_config(&self) -> Option<dns::Config> {
        self.dns.as_ref().map(|setup| setup.config.clone())
    }
}

pub fn apply_site(instance: &Instance, services: &mut Value) -> Result<()> {
    let site = instance.config.join(SITE);
    if site.is_file() {
        services["caddy"] = json!({"volumes":[{"type":"bind","source":site,"target":"/etc/caddy/Caddyfile","read_only":true}]});
    } else if current(instance)?.is_some() {
        services["caddy"] = json!({
            "command":["caddy","run","--config",CADDYFILE,"--adapter","caddyfile"],
            "volumes":[{"type":"bind","source":directory(instance),"target":CONTAINER_DIR,"read_only":true}]
        });
    }
    Ok(())
}

pub fn trust_file(instance: &Instance) -> Result<Option<PathBuf>> {
    if let Some(ingress) = Ingress::load(instance)? {
        if ingress.tls_mode == CertificateMode::External {
            return crate::external::trust_file(instance, &ingress);
        }
        if let Some(config) = &ingress.dns {
            return dns::trust_file(instance, config);
        }
    }
    if !instance.config.join(SITE).is_file()
        && let Some(active) = current(instance)?
    {
        let settings: CertificateConfig = read_json(&active.join("settings.json"))?;
        if settings.mode == Mode::Custom {
            let ca = active.join("ca.pem");
            return Ok(ca.is_file().then_some(ca));
        }
    }
    let ca = instance.config.join("ca.pem");
    Ok(ca.is_file().then_some(ca))
}

pub fn describe(instance: &Instance) -> Result<Value> {
    if let Some(ingress) = Ingress::load(instance)? {
        return Ok(json!(ingress.tls_mode));
    }
    if instance.config.join(SITE).is_file() {
        return Ok(json!("site"));
    }
    if let Some(active) = current(instance)? {
        let settings: CertificateConfig = read_json(&active.join("settings.json"))?;
        return Ok(json!(settings.mode));
    }
    Ok(json!(Mode::Public))
}

pub fn export_ca(docker: &Docker<'_>, release: &Release) -> Result<Value> {
    // Read a fixed public certificate from Caddy's own data volume.
    let mode = describe(docker.instance)?;
    if mode == "external" {
        return fail("TLS_MANAGED_BY_EXTERNAL_PROXY", 3);
    }
    if mode == "dns" {
        return fail("TLS_DNS_RENEWS_AUTOMATICALLY", 3);
    }
    if mode != "internal" {
        return fail("TLS_MODE_MUST_BE_INTERNAL", 3);
    }
    let until = Instant::now() + Duration::from_secs(15);
    let pem = loop {
        match docker.call(release, &["exec", "-T", "caddy", "cat", INTERNAL_ROOT], 5) {
            Ok(cert) => break cert,
            Err(_) if Instant::now() < until => std::thread::sleep(Duration::from_secs(1)),
            Err(_) => return fail("INTERNAL_CA_NOT_READY", 4),
        }
    };
    let ca = docker.instance.config.join("ca.pem");
    let root = certificates(&pem)?;
    if root.len() != 1 {
        return fail("TLS_INVALID_CA", 3);
    }
    if ca.exists() {
        let old = certificates(&secure_file(&ca, PEM_LIMIT, None)?)?;
        if old != root {
            return fail("INTERNAL_CA_CHANGED", 4);
        }
    } else {
        atomic(&ca, &pem, 0o644)?;
    }
    Ok(json!({"caFile":ca,"sha256":sha256(root[0].as_ref())?,
        "trust":"Verify the SHA-256 fingerprint and distribute this public root using your institution's device-management policy."}))
}

pub fn connection_error(error: &reqwest::Error) -> Error {
    let mut cause = std::error::Error::source(error);
    while let Some(detail) = cause {
        if let Some(error) = detail.downcast_ref::<rustls::Error>() {
            return cert_error(error);
        }
        cause = detail.source();
    }
    Error::with_message(
        "ORIGIN_TLS_UNAVAILABLE",
        3,
        "Could not connect using HTTPS. Check DNS, listener and certificate trust for both origins.",
    )
}

pub fn addresses(host: &str) -> Vec<String> {
    let (tx, rx) = mpsc::channel();
    let hostname = host.to_owned();
    std::thread::spawn(move || {
        let resolved = (hostname.as_str(), 443)
            .to_socket_addrs()
            .map(|items| {
                items
                    .take(16)
                    .map(|item| item.ip().to_string())
                    .collect::<Vec<_>>()
            })
            .unwrap_or_default();
        let _ = tx.send(resolved);
    });
    rx.recv_timeout(Duration::from_secs(4)).unwrap_or_default()
}

/// Connectivity only. Do not send credentials, POST an order or write a TXT record.
pub(crate) fn check_acme(instance: &Instance, config: Option<&dns::Config>) -> Result<()> {
    instance.policy.allow_acme()?;
    let http = crate::source::checked_client(None, true)?;
    let timeout = Duration::from_secs(8);
    let uri = config.map_or(
        "https://acme-v02.api.letsencrypt.org/directory",
        dns::Config::directory_url,
    );
    if !http
        .get(uri)
        .timeout(timeout)
        .send()
        .is_ok_and(|r| r.status().is_success())
    {
        return fail("ACME_UNREACHABLE", 3);
    }
    if let Some(dns) = config
        && !http
            .head(dns.provider.api())
            .timeout(timeout)
            .send()
            .is_ok_and(|r| !r.status().is_server_error() && r.status().as_u16() != 429)
    {
        return fail("DNS_API_UNREACHABLE", 3);
    }
    Ok(())
}

pub fn check_existing_acme(instance: &Instance, origins: &BTreeMap<String, String>) -> Result<()> {
    if instance.policy.local() && matches!(describe(instance)?.as_str(), Some("dns" | "public")) {
        // Caddy can start automatic renewal immediately on reload, even with a valid leaf.
        instance.policy.allow_acme()?;
        let ingress = Ingress::load(instance)?;
        let config = ingress.as_ref().and_then(|i| i.dns.as_ref());
        if let Some(cfg) = config {
            dns::check_credentials(instance, cfg.provider)?;
        }
        crate::operations::tls_check(instance, origins)?;
        check_acme(instance, config)?;
    }
    Ok(())
}

pub fn wait_for_origins(
    instance: &Instance,
    origins: &BTreeMap<String, String>,
    seconds: u64,
) -> Result<()> {
    let until = Instant::now() + Duration::from_secs(seconds);
    loop {
        match crate::operations::tls_check(instance, origins) {
            Ok(()) => return Ok(()),
            Err(error) if Instant::now() >= until => return Err(error),
            _ => std::thread::sleep(Duration::from_secs(2)),
        }
    }
}

pub fn renew(
    docker: &Docker<'_>,
    release: &Release,
    origins: &BTreeMap<String, String>,
    cert: &Path,
    key: &Path,
    ca: Option<&Path>,
) -> Result<Value> {
    let instance = docker.instance;
    let mode = describe(instance)?;
    if mode == "external" {
        return fail("TLS_MANAGED_BY_EXTERNAL_PROXY", 3);
    }
    if mode == "dns" {
        return fail("TLS_DNS_RENEWS_AUTOMATICALLY", 3);
    }
    let previous = current(instance)?.ok_or_else(|| Error::new("TLS_MODE_MUST_BE_CUSTOM", 3))?;
    if describe(instance)? != "custom" {
        return fail("TLS_MODE_MUST_BE_CUSTOM", 3);
    }
    let old_ca = previous.join("ca.pem");
    let old_ca = old_ca.is_file().then_some(old_ca.as_path());
    let app = Origin::parse(&origins["app"])?;
    let resource = Origin::parse(&origins["resource"])?;
    let keys = credentials(
        cert,
        key,
        ca.or(old_ca),
        &[app.hostname(), resource.hostname()],
    )?;
    let caddyfile = if Ingress::load(instance)?.is_some() {
        ingress::CADDYFILE
    } else {
        CADDYFILE
    };
    write_config(instance, Mode::Custom, Some(&keys))?;
    let reload = || {
        docker.call(
            release,
            &[
                "exec",
                "-T",
                "caddy",
                "caddy",
                "reload",
                "--force",
                "--config",
                caddyfile,
                "--adapter",
                "caddyfile",
            ],
            20,
        )
    };
    if let Err(error) = reload().and_then(|_| wait_for_origins(instance, origins, 10)) {
        activate(instance, Path::new(previous.file_name().unwrap()))?;
        if reload().is_err() {
            return fail("TLS_RELOAD_RECOVERY_REQUIRED", 5);
        }
        return Err(error);
    }
    fs::remove_dir_all(&previous)?;
    sync_dir(&directory(instance))?;
    Ok(json!({"ok":true,"mode":"custom"}))
}
