//! Host-local proxy authentication and isolated resource port publication.

use crate::host::{Error, Instance, Release, Result, atomic, fail, random, secure_file};
use crate::ingress::{Endpoint, Ingress};
use crate::manifest::{hex, sha256, tag};
use clap::{Args, ValueEnum};
use serde_json::{Value, json};
use std::fs::{self, Permissions};
use std::io::Write;
use std::os::unix::fs::{MetadataExt, PermissionsExt};
use std::path::{Path, PathBuf};
use tempfile::NamedTempFile;

pub const GATEWAY: &str = "resource-gateway";
pub const SERVICES: [&str; 4] = ["app", "worker", "resources", GATEWAY];
pub const CONTAINER_TOKEN: &str = "/run/banira-external/proxy-token";

pub fn active(instance: &Instance) -> Result<bool> {
    Ok(Ingress::load(instance)?
        .is_some_and(|ingress| matches!(ingress.endpoint, Endpoint::External { .. })))
}

pub fn services(instance: &Instance) -> Result<&'static [&'static str]> {
    Ok(if active(instance)? {
        &SERVICES
    } else {
        &crate::host::SERVICES
    })
}

#[derive(Clone, Copy, ValueEnum)]
pub enum Format {
    Nginx,
    Caddy,
}

impl Format {
    fn auth_file(self, instance: &Instance, site: &str) -> PathBuf {
        let filename = match self {
            Self::Nginx => "nginx-auth.conf",
            Self::Caddy => "caddy-auth.caddy",
        };
        directory(instance).join(format!("{site}-{filename}"))
    }
}

#[derive(Args)]
pub struct Export {
    #[arg(long, value_enum)]
    pub format: Format,
    #[arg(
        long,
        help = "Absolute certificate-chain path on the reverse proxy host"
    )]
    pub cert_file: PathBuf,
    #[arg(long, help = "Absolute certificate key path on the reverse proxy host")]
    pub key_file: PathBuf,
}

fn directory(instance: &Instance) -> PathBuf {
    instance.config.join("external")
}

pub fn token_file(instance: &Instance, site: &str) -> PathBuf {
    directory(instance).join(format!("{site}-proxy-token"))
}

pub fn configure(instance: &Instance, ca: Option<&[u8]>) -> Result<()> {
    let dir = directory(instance);
    if dir.is_symlink() {
        return fail("UNSAFE_EXTERNAL_CONFIG", 3);
    }
    fs::create_dir_all(&dir)?;
    fs::set_permissions(&dir, Permissions::from_mode(0o700))?;
    for site in ["app", "resources"] {
        let token_path = token_file(instance, site);
        if !token_path.exists() {
            // The private host directory protects files readable by the container UIDs.
            atomic(&token_path, random(32)?.as_bytes(), 0o444)?;
        }
        let token = read_token(instance, site)?;
        atomic(
            &Format::Nginx.auth_file(instance, site),
            format!("proxy_set_header X-Banira-Proxy-Token {token};\n").as_bytes(),
            0o600,
        )?;
        atomic(
            &Format::Caddy.auth_file(instance, site),
            format!("header_up X-Banira-Proxy-Token {token}\n").as_bytes(),
            0o600,
        )?;
    }
    if let Some(ca) = ca {
        atomic(&dir.join("ca.pem"), ca, 0o600)?;
    }
    Ok(())
}

fn read_token(instance: &Instance, site: &str) -> Result<String> {
    let dir = fs::symlink_metadata(directory(instance))?;
    if !dir.is_dir() || dir.mode() & 0o077 != 0 {
        return fail("UNSAFE_EXTERNAL_CONFIG", 3);
    }
    let token = secure_file(&token_file(instance, site), 64, Some(dir.uid()))?;
    let token = std::str::from_utf8(&token).map_err(|_| Error::new("INVALID_PROXY_TOKEN", 3))?;
    if !hex(token, 64) {
        return fail("INVALID_PROXY_TOKEN", 3);
    }
    Ok(token.to_owned())
}

pub fn trust_file(instance: &Instance, ingress: &Ingress) -> Result<Option<PathBuf>> {
    let Some(expected) = &ingress.external_ca_sha256 else {
        return Ok(None);
    };
    let path = directory(instance).join("ca.pem");
    let pem = secure_file(&path, 512 * 1024, None)?;
    if sha256(pem.as_slice())? != *expected {
        return fail("EXTERNAL_CA_CHANGED", 3);
    }
    Ok(Some(path))
}

pub fn compatible(release: &Release) -> Result<()> {
    compatible_version(&release.version)
}

pub fn compatible_version(version: &str) -> Result<()> {
    let version = tag(version)?;
    if (version.major, version.minor, version.patch) < (0, 4, 1) {
        return Err(Error::with_message(
            "INGRESS_RELEASE_UNSUPPORTED",
            3,
            "External ingress needs a release with authenticated proxy support (v0.4.1 or newer).",
        ));
    }
    Ok(())
}

pub fn overlay(
    instance: &Instance,
    release: &Release,
    image: &str,
    ingress: &Ingress,
) -> Result<NamedTempFile> {
    compatible(release)?;
    if read_token(instance, "app")? == read_token(instance, "resources")? {
        return fail("INVALID_PROXY_TOKEN", 3);
    }
    let Endpoint::External {
        app_port,
        resource_port,
    } = ingress.endpoint
    else {
        return fail("INGRESS_MUST_BE_EXTERNAL", 3);
    };
    let mut app = ingress.origins_env();
    app["environment"]["BANIRA_EXTERNAL_PROXY_TOKEN_FILE"] = json!(CONTAINER_TOKEN);
    let worker = ingress.origins_env();
    let mut resources = app.clone();
    for (site, service) in [("app", &mut app), ("resources", &mut resources)] {
        service["volumes"] = json!([{
            "type":"bind","source":token_file(instance, site),
            "target":CONTAINER_TOKEN,"read_only":true,"bind":{"create_host_path":false}
        }]);
    }
    let proxy = json!({
        "image": image,
        "pull_policy":"never",
        "restart":"unless-stopped",
        "command":["python","/opt/banira/backend/banira/ingress_gateway.py"],
        "user":"10002:10001","read_only":true,"cap_drop":["ALL"],
        "security_opt":["no-new-privileges:true"],"pids_limit":64,"mem_limit":"96m",
        "ports":[binding(resource_port, 5001)],
        "networks":["resources","resource-publication"],
        "depends_on":{"resources":{"condition":"service_healthy"}},
        "healthcheck":{
            "test":["CMD","python","-c","import socket; socket.create_connection(('127.0.0.1',5001),2).close()"],
            "interval":"5s","timeout":"3s","retries":6
        }
    });
    let port = json!([binding(app_port, 5000)]);
    let mut file = NamedTempFile::new()?;
    writeln!(
        file,
        "services:\n  app:\n    environment: {}\n    volumes: {}\n    ports: !override {port}\n  worker: {worker}\n  resources: {resources}\n  {GATEWAY}: {proxy}\n  caddy:\n    profiles: !override [banira-managed-caddy]\n    ports: !override []\nnetworks:\n  resource-publication: {{driver: bridge}}",
        app["environment"], app["volumes"],
    )?;
    Ok(file)
}

fn binding(port: u16, target: u16) -> Value {
    json!({"host_ip":"127.0.0.1","published":port.to_string(),"target":target,"protocol":"tcp"})
}

fn quoted_path(path: &Path) -> Result<String> {
    let text = path
        .to_str()
        .filter(|value| {
            path.is_absolute()
                && value
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || b"/-._ ".contains(&byte))
        })
        .ok_or_else(|| Error::new("INVALID_PROXY_PATH", 3))?;
    Ok(serde_json::to_string(text)?)
}

pub fn export(instance: &Instance, args: &Export) -> Result<String> {
    let ingress =
        Ingress::load(instance)?.ok_or_else(|| Error::new("INGRESS_MUST_BE_EXTERNAL", 3))?;
    let Endpoint::External {
        app_port,
        resource_port,
    } = ingress.endpoint
    else {
        return fail("INGRESS_MUST_BE_EXTERNAL", 3);
    };
    let cert = quoted_path(&args.cert_file)?;
    let key = quoted_path(&args.key_file)?;
    let server_port = ingress.app_origin.port();
    let mut output = String::new();
    for (origin, local_port, resource) in [
        (&ingress.app_origin, app_port, false),
        (&ingress.resource_origin, resource_port, true),
    ] {
        let host = origin.hostname();
        let authority = origin.authority();
        let site = if resource { "resources" } else { "app" };
        let auth = quoted_path(&args.format.auth_file(instance, site))?;
        match args.format {
            Format::Nginx => {
                let strip = if resource {
                    "        proxy_set_header Cookie \"\";\n        proxy_set_header Authorization \"\";\n"
                } else {
                    ""
                };
                output.push_str(&format!(
                    r#"server {{
    listen {server_port} ssl;
    server_name {host};
    server_tokens off;
    proxy_hide_header Strict-Transport-Security;
    add_header Strict-Transport-Security "max-age=31536000" always;
    ssl_certificate {cert};
    ssl_certificate_key {key};
    if ($host != {host}) {{ return 421; }}
    if ($ssl_server_name != {host}) {{ return 421; }}
    client_max_body_size 128m;
    location / {{
        proxy_pass http://127.0.0.1:{local_port};
        proxy_http_version 1.1;
        proxy_read_timeout 120s;
        proxy_send_timeout 120s;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_set_header Host {authority};
        proxy_set_header X-Forwarded-Host {authority};
        proxy_set_header X-Forwarded-Port {server_port};
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header Forwarded "";
        proxy_set_header X-Banira-Ops-Permit "";
        # The default access log includes signed URIs and personal identifiers.
        access_log off;
{strip}        include {auth};
    }}
}}
"#
                ));
            }
            Format::Caddy => {
                let strip = if resource {
                    "        header_up -Cookie\n        header_up -Authorization\n"
                } else {
                    ""
                };
                output.push_str(&format!(
                    r#"{origin} {{
    tls {cert} {key}
    header -Server
    header >Strict-Transport-Security "max-age=31536000"
    @wrong_sni expression `{{http.request.tls.server_name}} != "{host}"`
    respond @wrong_sni 421
    request_body {{
        max_size 128MiB
    }}
    reverse_proxy 127.0.0.1:{local_port} {{
        flush_interval -1
        header_up Host {authority}
        header_up X-Forwarded-Host {authority}
        header_up X-Forwarded-Port {server_port}
        header_up X-Forwarded-Proto https
        header_up X-Forwarded-For {{http.request.remote.host}}
        header_up -Forwarded
        header_up -X-Banira-Ops-Permit
{strip}        import {auth}
    }}
}}
"#
                ));
            }
        }
    }
    Ok(output)
}
