//! Managed ACME DNS-01 and the companion Caddy image identity.

use crate::host::{
    Compose, Docker, Error, Instance, Release, Result, Run, Settings, atomic, fail, hostname,
    secure_file, sync_dir,
};
use crate::ingress::Ingress;
use crate::manifest::{IMAGE, Manifest, digest, hex, limited_read, sha256, strict_json};
use crate::source::{DOWNLOAD, ReleaseArgs, Source};
use clap::{Args, ValueEnum};
use reqwest::blocking::Client;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs::{self, File, Permissions};
use std::io::ErrorKind;
use std::net::IpAddr;
use std::os::unix::fs::{MetadataExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::time::Duration;

pub const MANIFEST: &str = "ingress-manifest.json";
pub const PROOF: &str = "ingress-provenance.jsonl";
pub const CADDY_VERSION: &str = "v2.11.9";
pub const GO_VERSION: &str = "1.27.5";
pub const CONTAINER_CREDENTIALS: &str = "/run/banira-dns/credentials.env";
const PUBLIC_DNS: [&str; 2] = [
    "https://dns.alidns.com/resolve",
    "https://dns.google/resolve",
];

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize, ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Provider {
    Cloudflare,
    Tencentcloud,
    Alidns,
    Huaweicloud,
}

impl Provider {
    fn name(self) -> &'static str {
        match self {
            Self::Cloudflare => "cloudflare",
            Self::Tencentcloud => "tencentcloud",
            Self::Alidns => "alidns",
            Self::Huaweicloud => "huaweicloud",
        }
    }

    fn module(self) -> &'static str {
        if self == Self::Huaweicloud {
            "banira_huaweicloud"
        } else {
            self.name()
        }
    }

    pub(crate) fn api(self) -> &'static str {
        match self {
            Self::Cloudflare => "https://api.cloudflare.com/client/v4/",
            Self::Tencentcloud => "https://dnspod.tencentcloudapi.com/",
            Self::Alidns => "https://alidns.aliyuncs.com/",
            Self::Huaweicloud => "https://dns.myhuaweicloud.com/",
        }
    }

    pub fn keys(self) -> &'static [(&'static str, &'static str)] {
        match self {
            Self::Cloudflare => &[("api_token", "CF_API_TOKEN")],
            Self::Tencentcloud => &[
                ("secret_id", "TENCENTCLOUD_SECRET_ID"),
                ("secret_key", "TENCENTCLOUD_SECRET_KEY"),
            ],
            Self::Alidns => &[
                ("access_key_id", "ALIYUN_ACCESS_KEY_ID"),
                ("access_key_secret", "ALIYUN_ACCESS_KEY_SECRET"),
            ],
            Self::Huaweicloud => &[
                ("access_key_id", "HUAWEICLOUD_ACCESS_KEY_ID"),
                ("secret_access_key", "HUAWEICLOUD_SECRET_ACCESS_KEY"),
            ],
        }
    }
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Config {
    pub provider: Provider,
    pub staging: bool,
    pub propagation_timeout: u16,
    pub resolvers: Vec<IpAddr>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub ca_sha256: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub app_challenge_domain: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub resource_challenge_domain: Option<String>,
}

impl Config {
    pub fn validate(&self) -> Result<()> {
        if !(15..=600).contains(&self.propagation_timeout)
            || self.resolvers.len() > 4
            || self
                .resolvers
                .iter()
                .any(|ip| ip.is_unspecified() || ip.is_multicast())
            || self
                .ca_sha256
                .as_ref()
                .is_some_and(|digest| !self.staging || !hex(digest, 64))
        {
            return fail("INVALID_DNS_CONFIG", 3);
        }
        for domain in [&self.app_challenge_domain, &self.resource_challenge_domain]
            .into_iter()
            .flatten()
        {
            if hostname(domain)?.as_str() != domain {
                return fail("INVALID_DNS_CHALLENGE_DOMAIN", 3);
            }
        }
        Ok(())
    }

    pub fn directory_url(&self) -> &'static str {
        if self.staging {
            "https://acme-staging-v02.api.letsencrypt.org/directory"
        } else {
            "https://acme-v02.api.letsencrypt.org/directory"
        }
    }

    pub fn issuer(&self, resource: bool) -> String {
        let mut text = format!(
            "\ttls {{\n\t\tissuer acme {{\n\t\t\tdir {}\n\t\t\tdisable_http_challenge\n\t\t\tdisable_tlsalpn_challenge\n\t\t\tpropagation_timeout {}s\n",
            self.directory_url(),
            self.propagation_timeout,
        );
        if !self.resolvers.is_empty() {
            let resolvers = self
                .resolvers
                .iter()
                .map(|ip| std::net::SocketAddr::new(*ip, 53).to_string())
                .collect::<Vec<_>>();
            text.push_str(&format!("\t\t\tresolvers {}\n", resolvers.join(" ")));
        }
        let delegated = if resource {
            &self.resource_challenge_domain
        } else {
            &self.app_challenge_domain
        };
        if let Some(domain) = delegated {
            text.push_str(&format!("\t\t\tdns_challenge_override_domain {domain}\n"));
        }
        text.push_str(&format!("\t\t\tdns {} {{\n", self.provider.module()));
        for (option, env) in self.provider.keys() {
            text.push_str(&format!("\t\t\t\t{option} {{env.{env}}}\n"));
        }
        text.push_str("\t\t\t}\n\t\t}\n\t}\n");
        text
    }
}

#[derive(Args, Clone, Default)]
pub struct Options {
    #[arg(long, value_enum)]
    pub dns_provider: Option<Provider>,
    #[arg(
        long,
        help = "Private 0600 dotenv file containing only the provider's credentials"
    )]
    pub dns_credentials: Option<PathBuf>,
    #[arg(long, help = "Use the Let's Encrypt staging CA")]
    pub dns_staging: bool,
    #[arg(
        long,
        help = "Resolver IP for propagation checks, repeat up to four times"
    )]
    pub dns_resolver: Vec<IpAddr>,
    #[arg(long, value_parser = clap::value_parser!(u16).range(15..=600), help = "TXT propagation timeout in seconds (default: 120)")]
    pub dns_propagation_timeout: Option<u16>,
    #[arg(long, help = "Target of the app's delegated ACME challenge CNAME")]
    pub dns_app_challenge_domain: Option<String>,
    #[arg(
        long,
        help = "Target of the resource site's delegated ACME challenge CNAME"
    )]
    pub dns_resource_challenge_domain: Option<String>,
}

impl Options {
    pub fn specified(&self) -> bool {
        self.dns_provider.is_some()
            || self.dns_credentials.is_some()
            || self.dns_staging
            || !self.dns_resolver.is_empty()
            || self.dns_propagation_timeout.is_some()
            || self.dns_app_challenge_domain.is_some()
            || self.dns_resource_challenge_domain.is_some()
    }

    pub fn plan(&self, ca: Option<&[u8]>) -> Result<(Config, Vec<u8>)> {
        let provider = self
            .dns_provider
            .ok_or_else(|| Error::new("DNS_PROVIDER_REQUIRED", 3))?;
        let path = self
            .dns_credentials
            .as_deref()
            .ok_or_else(|| Error::new("DNS_CREDENTIALS_REQUIRED", 3))?;
        let config = Config {
            provider,
            staging: self.dns_staging,
            propagation_timeout: self.dns_propagation_timeout.unwrap_or(120),
            resolvers: self.dns_resolver.clone(),
            ca_sha256: ca.map(sha256).transpose()?,
            app_challenge_domain: self
                .dns_app_challenge_domain
                .as_deref()
                .map(hostname)
                .transpose()?,
            resource_challenge_domain: self
                .dns_resource_challenge_domain
                .as_deref()
                .map(hostname)
                .transpose()?,
        };
        config.validate()?;
        let credentials = read_credentials(path, provider)?;
        Ok((config, credentials))
    }
}

fn directory(instance: &Instance) -> PathBuf {
    instance.config.join("dns")
}

pub fn credentials(instance: &Instance) -> PathBuf {
    directory(instance).join("credentials.env")
}

fn read_credentials(path: &Path, provider: Provider) -> Result<Vec<u8>> {
    let metadata = fs::symlink_metadata(path)?;
    if metadata.mode() & 0o777 != 0o600 {
        return fail("DNS_CREDENTIAL_PERMISSIONS", 3);
    }
    let bytes = secure_file(path, 8192, Some(metadata.uid()))?;
    let contents =
        std::str::from_utf8(&bytes).map_err(|_| Error::new("INVALID_DNS_CREDENTIALS", 3))?;
    let mut values = BTreeMap::new();
    for line in contents.lines() {
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            return fail("INVALID_DNS_CREDENTIALS", 3);
        };
        if !provider.keys().iter().any(|(_, allowed)| key == *allowed)
            || !(8..=261).contains(&value.len())
            || !value
                .bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || b"-_./+=".contains(&byte))
            || values.insert(key, value).is_some()
        {
            return fail("INVALID_DNS_CREDENTIALS", 3);
        }
    }
    if values.len() != provider.keys().len() {
        return fail("INVALID_DNS_CREDENTIALS", 3);
    }
    if provider == Provider::Cloudflare {
        let token = values["CF_API_TOKEN"];
        let allowed = |part: &str| {
            part.bytes()
                .all(|byte| byte.is_ascii_alphanumeric() || b"-_".contains(&byte))
        };
        let legacy = (35..=50).contains(&token.len()) && allowed(token);
        let current = token
            .strip_prefix("cfut_")
            .or_else(|| token.strip_prefix("cfat_"))
            .is_some_and(|suffix| (32..=256).contains(&suffix.len()) && allowed(suffix));
        if !legacy && !current {
            return fail("INVALID_DNS_CREDENTIALS", 3);
        }
    }
    Ok(values
        .iter()
        .flat_map(|(key, value)| format!("{key}={value}\n").into_bytes())
        .collect())
}

pub fn configure(instance: &Instance, credentials: &[u8], ca: Option<&[u8]>) -> Result<()> {
    let dir = directory(instance);
    if dir.is_symlink() {
        return fail("UNSAFE_DNS_CONFIG", 3);
    }
    fs::create_dir_all(&dir)?;
    fs::set_permissions(&dir, Permissions::from_mode(0o700))?;
    atomic(&dir.join("credentials.env"), credentials, 0o600)?;
    if let Some(ca) = ca {
        atomic(&dir.join("staging-ca.pem"), ca, 0o600)?;
    }
    Ok(())
}

pub fn check_credentials(instance: &Instance, provider: Provider) -> Result<()> {
    let dir = fs::symlink_metadata(directory(instance))?;
    if !dir.is_dir() || dir.mode() & 0o077 != 0 {
        return fail("UNSAFE_DNS_CONFIG", 3);
    }
    read_credentials(&credentials(instance), provider).map(|_| ())
}

pub fn redact(instance: &Instance, provider: Provider, text: &mut String) -> Result<()> {
    let credentials = read_credentials(&credentials(instance), provider)?;
    for line in String::from_utf8_lossy(&credentials).lines() {
        if let Some((_, value)) = line.split_once('=') {
            *text = text.replace(value, "[redacted]");
        }
    }
    Ok(())
}

#[derive(Args)]
pub struct Rotate {
    #[arg(long)]
    pub credentials_file: PathBuf,
    #[arg(
        long,
        required = true,
        help = "DNS zone to verify with the provider; repeat for a second zone"
    )]
    pub zone: Vec<String>,
    #[arg(long)]
    pub yes: bool,
}

pub fn rotation_pending(instance: &Instance) -> bool {
    directory(instance).join("credentials.previous").exists()
}

fn restart(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    guard: &File,
) -> Result<()> {
    docker.compose(
        release,
        Compose::default(),
        &[
            "up",
            "-d",
            "--no-deps",
            "--no-build",
            "--pull",
            "never",
            "--force-recreate",
            "caddy",
        ],
        Run {
            project_lock: Some(guard),
            ..Run::timeout(120)
        },
    )?;
    crate::tls::wait_for_origins(docker.instance, &settings.layout.origins, 25)
}

fn finish_rotation(instance: &Instance) -> Result<()> {
    let dir = directory(instance);
    fs::remove_file(dir.join("credentials.previous"))?;
    sync_dir(&dir)
}

pub fn recover_rotation(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    guard: &File,
) -> Result<Value> {
    let instance = docker.instance;
    let config = crate::ingress::Ingress::load(instance)?
        .and_then(|item| item.dns)
        .ok_or_else(|| Error::new("DNS_MODE_REQUIRED", 3))?;
    let previous = read_credentials(
        &directory(instance).join("credentials.previous"),
        config.provider,
    )?;
    atomic(&credentials(instance), &previous, 0o600)?;
    restart(docker, release, settings, guard)
        .map_err(|_| Error::new("DNS_ROTATION_RECOVERY_REQUIRED", 5))?;
    finish_rotation(instance)?;
    Ok(json!({"ok":true,"dnsCredentials":"restored"}))
}

pub fn rotate(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    args: &Rotate,
    guard: &File,
) -> Result<Value> {
    let instance = docker.instance;
    let config = crate::ingress::Ingress::load(instance)?
        .and_then(|item| item.dns)
        .ok_or_else(|| Error::new("DNS_MODE_REQUIRED", 3))?;
    if args.zone.len() > 2 {
        return fail("INVALID_DNS_ZONE_COUNT", 3);
    }
    let zones = args
        .zone
        .iter()
        .map(|zone| hostname(zone))
        .collect::<Result<Vec<_>>>()?;
    let image = release
        .dns_image
        .as_ref()
        .ok_or_else(|| Error::new("INGRESS_MANIFEST_REQUIRED", 3))?
        .reference();
    let next = read_credentials(&args.credentials_file, config.provider)?;
    let dir = directory(instance);
    let scratch = tempfile::tempdir_in(&dir)?;
    let staged = scratch.path().join("credentials.env");
    atomic(&staged, &next, 0o600)?;
    let path = staged
        .to_str()
        .filter(|path| !path.contains([',', '\n', '\r']))
        .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let mount = format!("type=bind,src={path},dst={CONTAINER_CREDENTIALS},readonly");
    let mut probe = vec![
        "run",
        "--pull",
        "never",
        "--rm",
        "--mount",
        &mount,
        "--entrypoint",
        "/usr/bin/caddy",
        &image,
        "banira-dns-probe",
        config.provider.name(),
        CONTAINER_CREDENTIALS,
    ];
    probe.extend(zones.iter().map(String::as_str));
    docker
        .run(&probe, Run::timeout(35))
        .map_err(|_| Error::new("DNS_CREDENTIAL_VERIFICATION_FAILED", 3))?;
    let previous = read_credentials(&credentials(instance), config.provider)?;
    atomic(&dir.join("credentials.previous"), &previous, 0o600)?;
    atomic(&credentials(instance), &next, 0o600)?;
    if let Err(error) = restart(docker, release, settings, guard) {
        recover_rotation(docker, release, settings, guard)?;
        return Err(error);
    }
    finish_rotation(instance)?;
    Ok(json!({"ok":true,"provider":config.provider,"dnsCredentials":"verified"}))
}

pub fn trust_file(instance: &Instance, config: &Config) -> Result<Option<PathBuf>> {
    let Some(digest) = &config.ca_sha256 else {
        return Ok(None);
    };
    let path = directory(instance).join("staging-ca.pem");
    let pem = secure_file(&path, 512 * 1024, None)?;
    if sha256(pem.as_slice())? != *digest {
        return fail("DNS_CA_CHANGED", 3);
    }
    Ok(Some(path))
}

pub fn modules() -> BTreeMap<String, String> {
    [
        ("alidns", "v1.0.29"),
        ("cloudflare", "v0.2.4"),
        ("huaweicloud", "v1.0.1"),
        ("tencentcloud", "v0.4.3"),
    ]
    .map(|(module, version)| (module.into(), version.into()))
    .into_iter()
    .collect()
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Image {
    schema_version: u8,
    version: String,
    source_commit: String,
    repository: String,
    pub digest: String,
    pub platforms: BTreeMap<String, String>,
    caddy: String,
    go: String,
    providers: BTreeMap<String, String>,
}

impl Image {
    pub fn parse(bytes: &[u8], release: &Manifest) -> Result<Self> {
        let image: Self = serde_json::from_value(strict_json(bytes)?)
            .map_err(|_| Error::new("INVALID_INGRESS_MANIFEST", 3))?;
        if image.schema_version != 1
            || image.repository != IMAGE
            || image.version != release.version
            || image.source_commit != release.source_commit
            || !digest(&image.digest)
            || !image
                .platforms
                .keys()
                .map(String::as_str)
                .eq(["amd64", "arm64"])
            || !image.platforms.values().all(|value| digest(value))
            || image.caddy != CADDY_VERSION
            || image.go != GO_VERSION
            || image.providers != modules()
            || release.images.as_ref().is_some_and(|images| {
                std::iter::once(&images.base)
                    .chain(images.postgres.values())
                    .any(|app| app.digest == image.digest)
            })
        {
            return fail("INVALID_INGRESS_MANIFEST", 3);
        }
        Ok(image)
    }

    pub fn reference(&self) -> String {
        format!("{IMAGE}@{}", self.digest)
    }
}

pub fn source_image(
    instance: &Instance,
    release: &Manifest,
    source: &Source,
    args: &ReleaseArgs,
) -> Result<Image> {
    let from_release = args
        .manifest
        .as_ref()
        .and_then(|item| item.parent())
        .map(|dir| dir.join(MANIFEST));
    if let Some(file) = &args.ingress_manifest {
        return load_image(file, release, source, args);
    }
    if let Some(file) = from_release.as_deref() {
        if file.is_file() {
            return load_image(file, release, source, args);
        }
        if args.offline || args.local_build {
            return fail("INGRESS_MANIFEST_REQUIRED", 3);
        }
    }
    if args.offline {
        return fail("INGRESS_MANIFEST_REQUIRED", 3);
    }
    instance.initialize()?;
    let temp = tempfile::tempdir_in(&instance.cache)?;
    let file = temp.path().join(MANIFEST);
    let url = format!("{DOWNLOAD}/{}/{MANIFEST}", release.version);
    let bytes = limited_read(source.get(&url)?, 16_384)?;
    atomic(&file, &bytes, 0o600)?;
    load_image(&file, release, source, args)
}

pub fn cache_assets(source: &Source, release: &Manifest, directory: &Path) -> Result<Image> {
    let address = format!("{DOWNLOAD}/{}", release.version);
    let manifest = directory.join(MANIFEST);
    let bytes = limited_read(source.get(&format!("{address}/{MANIFEST}"))?, 16_384)?;
    let image = Image::parse(&bytes, release)?;
    atomic(&manifest, &bytes, 0o600)?;
    let proof = directory.join(PROOF);
    if let Ok(download) = source.get(&format!("{address}/{PROOF}")) {
        atomic(&proof, &limited_read(download, 16 * 1024 * 1024)?, 0o600)?;
    }
    if source.attest && !proof.is_file() {
        return fail("INGRESS_ATTESTATION_REQUIRED", 3);
    }
    source.verify_proof(
        &manifest,
        &release.version,
        proof.is_file().then_some(proof.as_path()),
        None,
    )?;
    Ok(image)
}

pub fn bundle_image(
    source: &Source,
    release: &Manifest,
    directory: &Path,
    trusted_root: Option<&Path>,
) -> Result<Image> {
    load_image(
        &directory.join(MANIFEST),
        release,
        source,
        &ReleaseArgs {
            offline: true,
            trusted_root: trusted_root.map(Path::to_owned),
            ..ReleaseArgs::default()
        },
    )
}

fn load_image(
    file: &Path,
    release: &Manifest,
    source: &Source,
    args: &ReleaseArgs,
) -> Result<Image> {
    let raw = match fs::symlink_metadata(file) {
        Ok(_) => secure_file(file, 16_384, None)?,
        Err(err) if err.kind() == ErrorKind::NotFound => {
            return fail("INGRESS_MANIFEST_REQUIRED", 3);
        }
        Err(err) => return Err(err.into()),
    };
    let image = Image::parse(&raw, release)?;
    let sibling = file.with_file_name(PROOF);
    let proof = args
        .ingress_proof
        .as_deref()
        .or(sibling.is_file().then_some(sibling.as_path()));
    if source.attest && args.offline && proof.is_none() {
        return fail("INGRESS_ATTESTATION_REQUIRED", 3);
    }
    source.verify_proof(file, &release.version, proof, args.trusted_root.as_deref())?;
    Ok(image)
}

pub fn check_image(docker: &Docker<'_>, image: &str, provider: Provider) -> Result<()> {
    let contents = docker.run(
        &[
            "run",
            "--pull",
            "never",
            "--rm",
            "--network",
            "none",
            "--entrypoint",
            "/usr/bin/caddy",
            image,
            "list-modules",
        ],
        Run::timeout(30),
    )?;
    if !module_loaded(&contents, provider) {
        return fail("DNS_PROVIDER_MODULE_MISSING", 3);
    }
    Ok(())
}

fn module_loaded(contents: &[u8], provider: Provider) -> bool {
    let expected = format!("dns.providers.{}", provider.module());
    String::from_utf8_lossy(contents)
        .lines()
        .any(|line| line == expected)
}

fn dns_name(name: &str) -> String {
    name.trim_end_matches('.').to_ascii_lowercase()
}

fn authoritative_zone(reply: &Value, owner: &str, expected: &str) -> Result<String> {
    if !matches!(reply["Status"].as_u64(), Some(0 | 3)) || reply["TC"] == true {
        return fail("DNS_PUBLIC_LOOKUP_FAILED", 4);
    }
    let answers = reply["Answer"].as_array().into_iter().flatten();
    let aliases: BTreeMap<_, _> = answers
        .clone()
        .filter(|record| record["type"] == 5)
        .filter_map(|record| {
            Some((
                dns_name(record["name"].as_str()?),
                dns_name(record["data"].as_str()?),
            ))
        })
        .collect();
    let mut target = owner;
    for _ in 0..=aliases.len() {
        let Some(alias) = aliases.get(target) else {
            break;
        };
        target = alias;
    }
    if aliases.contains_key(target) || target != expected {
        return fail("DNS_CHALLENGE_DELEGATION_MISMATCH", 4);
    }
    answers
        .chain(reply["Authority"].as_array().into_iter().flatten())
        .filter(|record| record["type"] == 6)
        .filter_map(|record| {
            let name = dns_name(record["name"].as_str()?);
            if name == owner {
                // An NS delegation can put the original challenge label at the zone apex.
                Some(name)
            } else {
                hostname(&name).ok()
            }
        })
        .filter(|zone| {
            target == zone || target.strip_suffix(zone).is_some_and(|p| p.ends_with('.'))
        })
        .max_by_key(String::len)
        .ok_or_else(|| Error::new("DNS_PUBLIC_AUTHORITY_UNVERIFIED", 4))
}

fn check_public_authority(client: Option<&Client>, host: &str, delegated: Option<&str>) -> Value {
    let owner = format!("_acme-challenge.{host}");
    let reply = client.and_then(|client| {
        PUBLIC_DNS.into_iter().find_map(|resolver| {
            let response = client
                .get(resolver)
                .header("Accept", "application/dns-json")
                .query(&[("name", owner.as_str()), ("type", "SOA")])
                .timeout(Duration::from_secs(4))
                .send()
                .ok()?
                .error_for_status()
                .ok()?;
            let bytes = limited_read(response, 65_536).ok()?;
            strict_json(&bytes).ok()
        })
    });
    match reply {
        Some(reply) => match authoritative_zone(&reply, &owner, delegated.unwrap_or(&owner)) {
            Ok(zone) => json!({"ok":true,"zone":zone}),
            Err(error) => json!({"ok":false,"errorCode":error.code}),
        },
        None => json!({"ok":false,"errorCode":"DNS_PUBLIC_LOOKUP_UNAVAILABLE"}),
    }
}

fn renewal_state(logs: &[u8], host: &str) -> Value {
    String::from_utf8_lossy(logs)
        .lines()
        .rev()
        .filter_map(|line| serde_json::from_str::<Value>(line).ok())
        .filter(|entry| entry["logger"] == "tls.renew" && entry["identifier"] == host)
        .find_map(|entry| {
            let state = match entry["msg"].as_str()? {
                "certificate renewed successfully" => "renewed",
                "could not get certificate from issuer" => "failed",
                "renewing certificate" => "inProgress",
                _ => return None,
            };
            let observed = entry["ts"]
                .as_f64()
                .and_then(|time| jiff::Timestamp::from_second(time as i64).ok())
                .map(|time| time.to_string());
            Some(json!({"state":state,"observedAt":observed}))
        })
        .unwrap_or_else(|| json!({"state":"unknown"}))
}

pub fn diagnostics(
    docker: &Docker<'_>,
    release: &Release,
    ingress: &Ingress,
    config: &Config,
) -> Value {
    if docker.instance.policy.allow_acme().is_err() {
        return json!({"provider":config.provider,"skipped":true,"reason":"networkPolicy"});
    }
    let client = crate::source::checked_client(None, true).ok();
    let public_dns = (!docker.instance.policy.local())
        .then(|| crate::source::checked_client(None, false).ok())
        .flatten();
    let acme = client.as_ref().is_some_and(|client| {
        client
            .get(config.directory_url())
            .timeout(Duration::from_secs(4))
            .send()
            .is_ok_and(|response| response.status().is_success())
    });
    let provider = client.as_ref().is_some_and(|client| {
        client
            .head(config.provider.api())
            .timeout(Duration::from_secs(4))
            .send()
            .is_ok()
    });
    let modules = docker
        .call(
            release,
            &["exec", "-T", "caddy", "caddy", "list-modules"],
            10,
        )
        .ok()
        .map(|bytes| module_loaded(&bytes, config.provider));
    let log = docker
        .call(
            release,
            &[
                "logs",
                "--no-color",
                "--no-log-prefix",
                "--tail",
                "300",
                "caddy",
            ],
            10,
        )
        .unwrap_or_default();
    let app = ingress.app_origin.hostname();
    let resource = ingress.resource_origin.hostname();
    json!({
        "provider":config.provider,
        "staging":config.staging,
        "credentialsValid":check_credentials(docker.instance, config.provider).is_ok(),
        "acmeReachable":acme,
        "providerApiReachable":provider,
        "moduleLoaded":modules,
        "publicAuthority":{
            "app":check_public_authority(public_dns.as_ref(), app, config.app_challenge_domain.as_deref()),
            "resource":check_public_authority(public_dns.as_ref(), resource, config.resource_challenge_domain.as_deref()),
        },
        "renewal":{
            "app":renewal_state(&log, app),
            "resource":renewal_state(&log, resource),
        },
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn public_dns_checks_delegation_and_authority_without_requiring_txt() {
        let owner = "_acme-challenge.app.school.example";
        let target = "app.validation.example";
        let reply = json!({
            "Status":3,
            "Answer":[{"type":5,"name":"_acme-challenge.APP.school.example.","data":"app.validation.example."}],
            "Authority":[{"type":6,"name":"validation.example.","data":"ns.validation.example."}],
        });
        assert_eq!(
            authoritative_zone(&reply, owner, target).unwrap(),
            "validation.example"
        );
        assert_eq!(
            authoritative_zone(&reply, owner, owner).unwrap_err().code,
            "DNS_CHALLENGE_DELEGATION_MISMATCH",
        );
        assert_eq!(
            authoritative_zone(
                &json!({"Status":3,"Authority":[{"type":6,"name":"school.example."}]}),
                owner,
                owner,
            )
            .unwrap(),
            "school.example",
        );
        assert_eq!(
            authoritative_zone(
                &json!({"Status":0,"Authority":[{"type":6,"name":"remote-school.example."}]}),
                owner,
                owner,
            )
            .unwrap_err()
            .code,
            "DNS_PUBLIC_AUTHORITY_UNVERIFIED",
        );
    }

    #[test]
    fn last_renewal_event_exposes_only_state_and_time() {
        let log = br#"
{"logger":"tls.renew","identifier":"app.school.example","msg":"certificate renewed successfully","ts":0.25}
{"logger":"tls.renew","identifier":"app.school.example","msg":"could not get certificate from issuer","ts":60.5,"error":"PRIVATE"}
{"logger":"tls.renew","identifier":"res.school.example","msg":"certificate renewed successfully","ts":120.75}
{"logger":"tls.obtain","identifier":"app.school.example","msg":"certificate obtained successfully","ts":180}
"#;
        assert_eq!(
            renewal_state(log, "app.school.example"),
            json!({
                "state":"failed","observedAt":"1970-01-01T00:01:00Z",
            })
        );
        assert_eq!(renewal_state(log, "res.school.example")["state"], "renewed");
        assert_eq!(
            renewal_state(log, "missing.school.example")["state"],
            "unknown"
        );
    }

    #[test]
    fn companion_manifest_binds_release_to_the_reviewed_oci_platforms() {
        let release = Manifest::load(
            include_bytes!("../tests/fixtures/v0.4.0-manifest.json"),
            true,
        )
        .unwrap();
        let hash = format!("sha256:{}", "1".repeat(64));
        let candidate = json!({
            "schemaVersion":1,"sourceCommit":release.source_commit,"version":release.version,"repository":IMAGE,
            "digest":hash,"platforms":{"amd64":hash,"arm64":hash},
            "providers":modules(),"caddy":CADDY_VERSION,"go":GO_VERSION,
        });
        let serialize = |value: &Value| serde_json::to_vec(value).unwrap();
        assert!(Image::parse(&serialize(&candidate), &release).is_ok());
        for (key, invalid) in [
            ("sourceCommit", json!("0".repeat(64))),
            ("repository", json!("docker.io/library/caddy")),
            ("providers", json!({"cloudflare":"v0.2.4"})),
            ("platforms", json!({"amd64":hash})),
            ("version", json!("v0.4.1")),
            (
                "digest",
                json!(release.images.as_ref().unwrap().base.digest),
            ),
        ] {
            let mut modified = candidate.clone();
            modified[key] = invalid;
            assert!(
                Image::parse(&serialize(&modified), &release).is_err(),
                "{key}"
            );
        }
    }
}
