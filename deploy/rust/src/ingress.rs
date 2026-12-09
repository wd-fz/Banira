//! Versioned host configuration for the public HTTPS origins and listeners.

use crate::host::{Error, Instance, Layout, Result, fail, hostname, secure_file, write_json};
use crate::manifest::strict_json;
use crate::tls;
use clap::Subcommand;
use reqwest::Url;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fmt;
use std::fs;
use std::io::ErrorKind;
use std::net::Ipv4Addr;
use std::os::unix::fs::MetadataExt;

pub const FILE: &str = "ingress.json";

#[derive(Subcommand)]
pub enum Action {
    /// Show the stored ingress contract or the defaults inferred for an older instance.
    Show,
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
}

impl Ingress {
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
        }
        .validate()
    }

    pub fn origins(&self) -> BTreeMap<String, String> {
        BTreeMap::from([
            ("app".into(), self.app_origin.to_string()),
            ("resource".into(), self.resource_origin.to_string()),
        ])
    }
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
