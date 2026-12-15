//! Installation, adoption, diagnostics and verified maintenance backups.

use crate::host::{
    Compose, Docker, Error, Instance, Layout, MANAGE, Release, Result, Run, SERVICES, Settings,
    atomic, conform, fail, free_space, hostname, lock, now, random, read_json, read_text, sync_dir,
    write_json,
};
use crate::ingress::{CertificateMode, Endpoint, Ingress, Listen, Origin};
use crate::manifest::{BASELINE, Manifest, hex, limited_read, sha256, strict_json, tag, utc};
use crate::source::{Channel, ReleaseArgs, Source, checked_client, optional_copy};
use crate::tls::{self, InstallTls, Mode};
use crate::{dns, external};
use clap::Args;
use jiff::{SignedDuration, Timestamp};
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File, OpenOptions};
use std::io::{self, IsTerminal, Write};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

pub const VOLUMES: [&str; 3] = ["data", "caddy-data", "caddy-config"];
pub const BACKUP_ID: &str = r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}$";
pub const PROBE: &str = r#"
import json
from pathlib import Path
from flask import current_app
from sqlalchemy import text
from banira import create_app
from banira.maintenance import pg_matching
from banira.models import db
with create_app().app_context():
    root = Path("/opt/banira/release-version")
    database = current_app.config["DATABASE_KIND"]
    schema = db.session.scalar(text("SELECT version_num FROM alembic_version"))
    server = int(db.session.scalar(text("SHOW server_version_num"))) // 10000 if database == "postgresql" else None
    try:
        if server:
            for utility in ("pg_dump", "pg_restore"):
                pg_matching(utility)
        compatible = True
    except ValueError:
        compatible = False
    print(json.dumps(dict(version=root.read_text().strip() if root.is_file() else None,
                          schema=schema, database=database, postgresMajor=server, matchingClient=compatible,
                          sandbox=current_app.config["PYTHON_WASM"].is_file())))
"#;

#[derive(Args, Clone)]
pub struct Install {
    #[command(flatten)]
    pub release: ReleaseArgs,
    #[arg(long)]
    pub app_host: Option<String>,
    #[arg(long)]
    pub resource_host: Option<String>,
    #[arg(long, default_value = "banira")]
    pub project: String,
    #[arg(long)]
    pub pg_major: Option<u32>,
    #[arg(
        long,
        help = "Optional host database settings in Compose dotenv format"
    )]
    pub env_file: Option<PathBuf>,
    #[arg(long, help = "Create a teacher interactively once healthy")]
    pub teacher: Option<String>,
    #[command(flatten)]
    pub https: InstallTls,
    #[command(flatten)]
    pub listen: Listen,
    #[arg(long, value_parser = clap::value_parser!(u16).range(1..), help = "External mode's loopback app upstream port")]
    pub app_port: Option<u16>,
    #[arg(long, value_parser = clap::value_parser!(u16).range(1..), help = "External mode's loopback resource upstream port")]
    pub resource_port: Option<u16>,
    #[arg(
        long,
        help = "Review the deployment without writing or starting services"
    )]
    pub dry_run: bool,
    #[arg(long, help = "Use explicit options without the interactive setup")]
    pub yes: bool,
}

#[derive(Args)]
pub struct Adopt {
    #[arg(long)]
    pub dry_run: bool,
    #[arg(long, default_value = "banira")]
    pub project: String,
}

pub fn prepare_gate(instance: &Instance) -> Result<()> {
    let directory = instance.config.join("maintenance");
    if directory.is_symlink() {
        return fail("UNSAFE_PATH", 3);
    }
    fs::create_dir_all(&directory)?;
    fs::set_permissions(&directory, fs::Permissions::from_mode(0o755))?;
    let service = json!({
        "environment":{"BANIRA_MAINTENANCE_FILE":"/run/banira-maintenance/enabled"},
        "volumes":[{"type":"bind","source":directory,"target":"/run/banira-maintenance","read_only":true}]
    });
    write_json(
        &instance.config.join("compose.maintenance.yaml"),
        &json!({"services":{"app":service,"worker":service}}),
    )
}

pub fn site_layer(instance: &Instance) -> Result<()> {
    let app = json!({"env_file":[{"path":instance.config.join(".env.app"),"required":false}]});
    let mut services = json!({"app":app,"worker":app});
    tls::apply_site(instance, &mut services)?;
    write_json(
        &instance.config.join("compose.site.yaml"),
        &json!({"services":services}),
    )
}

pub fn render(docker: &Docker<'_>, release: &Release, files: Compose<'_>) -> Result<Value> {
    Ok(strict_json(&docker.compose(
        release,
        files,
        &["config", "--format", "json"],
        Run::timeout(30),
    )?)?)
}

pub fn inspect(docker: &Docker<'_>, release: &Release, files: Compose<'_>) -> Result<Layout> {
    let config = render(docker, release, files)?;
    let services = config["services"]
        .as_object()
        .ok_or_else(|| Error::new("INVALID_COMPOSE", 3))?;
    let expected = external::services(docker.instance)?;
    let external = expected.contains(&external::GATEWAY);
    if services.len() != expected.len() || expected.iter().any(|name| !services.contains_key(*name))
    {
        return fail("EXTRA_SERVICES", 3);
    }
    let app = &services["app"];
    let worker = &services["worker"];
    let resources = &services["resources"];
    let mounts = resources["volumes"]
        .as_array()
        .ok_or_else(|| Error::new("RESOURCE_BOUNDARY_CHANGED", 3))?;
    let app_networks = app["networks"]
        .as_object()
        .ok_or_else(|| Error::new("RESOURCE_BOUNDARY_CHANGED", 3))?;
    let resource_networks = resources["networks"]
        .as_object()
        .ok_or_else(|| Error::new("RESOURCE_BOUNDARY_CHANGED", 3))?;
    if mounts.len() != if external { 2 } else { 1 }
        || !mounts.iter().any(|mount| {
            mount["read_only"] == true
                && mount["target"] == "/srv/homeworks"
                && mount["volume"]["subpath"] == "homeworks/public"
        })
        || resources["environment"].get("BANIRA_SECRET_KEY").is_some()
        || resource_networks.len() != 1
        || !resource_networks.contains_key("resources")
        || app_networks.contains_key("resources")
        || config["networks"]["resources"]["internal"] != true
        || resources["user"] != "10002:10001"
        || worker["user"] != "10001:10001"
    {
        return fail("RESOURCE_BOUNDARY_CHANGED", 3);
    }
    if external {
        let gateway = &services[external::GATEWAY];
        let networks = gateway["networks"]
            .as_object()
            .ok_or_else(|| Error::new("RESOURCE_BOUNDARY_CHANGED", 3))?;
        if networks.len() != 2
            || !networks.contains_key("resources")
            || !networks.contains_key("resource-publication")
            || app_networks.contains_key("resource-publication")
            || gateway.get("volumes").is_some()
            || gateway.get("environment").is_some()
            || gateway["read_only"] != true
            || gateway["user"] != "10002:10001"
            || gateway["image"] != docker.image(release)
            || [("app", app), ("resources", resources)]
                .into_iter()
                .any(|(site, service)| {
                    let token_file = external::token_file(docker.instance, site);
                    service["environment"]["BANIRA_EXTERNAL_PROXY_TOKEN_FILE"]
                        != external::CONTAINER_TOKEN
                        || !service["volumes"]
                            .as_array()
                            .into_iter()
                            .flatten()
                            .any(|mount| {
                                mount["target"] == external::CONTAINER_TOKEN
                                    && mount["type"] == "bind"
                                    && mount["read_only"] == true
                                    && mount["source"].as_str().map(Path::new)
                                        == Some(token_file.as_path())
                            })
                })
        {
            return fail("RESOURCE_BOUNDARY_CHANGED", 3);
        }
    }
    for service in [
        Some(app),
        Some(worker),
        Some(resources),
        services.get(external::GATEWAY),
    ]
    .into_iter()
    .flatten()
    {
        if service["volumes"]
            .as_array()
            .iter()
            .flat_map(|mounts| mounts.iter())
            .any(|mount| {
                ["source", "target"].iter().any(|name| {
                    mount[name].as_str().is_some_and(|field| {
                        field == "/var/run/docker.sock"
                            || field == "/run/docker.sock"
                            || field == "/var/run"
                            || field == "/run"
                    })
                })
            })
        {
            return fail("DOCKER_SOCKET_MOUNTED", 3);
        }
        if service["privileged"] == true || service["network_mode"] == "host" {
            return fail("PRIVILEGED_SERVICE", 3);
        }
        if release.mode == "image"
            && (service.get("build").is_some() || service["image"] != docker.image(release))
        {
            return fail("MIXED_IMAGES", 3);
        }
    }
    let service_origin = |service: &Value, key| {
        service["environment"][key]
            .as_str()
            .ok_or_else(|| Error::new("INVALID_ORIGINS", 3))
            .and_then(Origin::parse)
    };
    let app_origin = service_origin(app, "BANIRA_APP_ORIGIN")?;
    let resource_origin = service_origin(app, "BANIRA_RESOURCE_ORIGIN")?;
    if app_origin.hostname() == resource_origin.hostname() {
        return fail("INVALID_ORIGINS", 3);
    }
    for service in [worker, resources] {
        if app_origin != service_origin(service, "BANIRA_APP_ORIGIN")?
            || resource_origin != service_origin(service, "BANIRA_RESOURCE_ORIGIN")?
        {
            return fail("INVALID_ORIGINS", 3);
        }
    }
    let origins = BTreeMap::from([
        ("app".into(), app_origin.to_string()),
        ("resource".into(), resource_origin.to_string()),
    ]);
    if let Some(ingress) = Ingress::load(docker.instance)? {
        if ingress.origins() != origins {
            return fail("INGRESS_COMPOSE_MISMATCH", 3);
        }
        let listeners = ingress.listeners();
        for (name, service) in services {
            let expected_port = |target| match &ingress.endpoint {
                Endpoint::Managed { .. } => name == "caddy",
                Endpoint::External { .. } => {
                    (target == 5000 && name == "app")
                        || (target == 5001 && name == external::GATEWAY)
                }
            };
            let expected = listeners
                .iter()
                .filter(|(_, _, target)| expected_port(*target))
                .collect::<Vec<_>>();
            let bindings = service["ports"].as_array().map_or(&[][..], Vec::as_slice);
            if bindings.len() != expected.len()
                || expected.iter().any(|(ip, port, target)| {
                    !bindings.iter().any(|binding| {
                        binding["host_ip"] == ip.to_string()
                            && binding["published"]
                                .as_str()
                                .and_then(|value| value.parse::<u16>().ok())
                                == Some(*port)
                            && binding["target"] == *target
                            && binding["protocol"] == "tcp"
                    })
                })
            {
                return fail("INGRESS_COMPOSE_MISMATCH", 3);
            }
        }
    }
    let volume_names = if external { &VOLUMES[..1] } else { &VOLUMES };
    let volumes = volume_names
        .iter()
        .copied()
        .map(|name| {
            let value = config["volumes"][name]["name"]
                .as_str()
                .ok_or_else(|| Error::new("VOLUME_MISSING", 3))?;
            Ok((name.to_string(), value.to_string()))
        })
        .collect::<Result<_>>()?;
    let database = if app["environment"]["BANIRA_DATABASE_URL"]
        .as_str()
        .is_some_and(|url| !url.is_empty())
    {
        "postgresql"
    } else {
        "sqlite"
    };
    Ok(Layout {
        origins,
        volumes,
        database: database.to_string(),
    })
}

pub fn identity(manifest: &Manifest, arch: &str, pg: Option<u32>, local: bool) -> Result<Release> {
    let variant = pg.map_or_else(|| "base".to_string(), |major| format!("pg{major}"));
    let image = manifest.image(&variant);
    if !local && manifest.images.is_none() {
        return fail("NO_IMAGES", 3);
    }
    if !local && image.is_none_or(|image| !image.platforms.contains_key(arch)) {
        return fail("VARIANT_UNSUPPORTED", 3);
    }
    Ok(Release {
        version: manifest.version.clone(),
        mode: if local { "archive" } else { "image" }.into(),
        schema: Some(manifest.schema_revision.clone()),
        digest: image.filter(|_| !local).map(|item| item.digest.clone()),
        variant: Some(variant),
        archive_digest: Some(manifest.archive.sha256.clone()),
        legacy_image: None,
        local_images: None,
        dns_image: None,
    })
}

pub fn local_overlay(deploy: &Path, image: &str) -> Result<()> {
    let services: BTreeMap<_, _> = SERVICES[..3]
        .iter()
        .map(|name| (*name, json!({"image":image})))
        .collect();
    write_json(
        &deploy.join("compose.local.yaml"),
        &json!({"services":services}),
    )
}

pub fn stage(
    docker: &Docker<'_>,
    manifest: &Manifest,
    release: &Release,
    source: &Source,
    args: &ReleaseArgs,
) -> Result<Layout> {
    let instance = docker.instance;
    let target = instance.releases.join(&release.version);
    let provided = args
        .archive
        .as_deref()
        .map(|path| source.archive(manifest, &instance.cache, Some(path)))
        .transpose()?;
    if target.is_dir() {
        if instance.release(Some(&release.version))? != *release {
            return fail("STAGED_SOURCE_CHANGED", 3);
        }
    } else {
        let archive = match provided {
            Some(path) => path,
            None => source.archive(manifest, &instance.cache, None)?,
        };
        let scratch = tempfile::tempdir_in(&instance.releases)?;
        let unpacked = manifest.unpack_archive(&archive, scratch.path())?;
        if release.mode == "archive" {
            local_overlay(&unpacked.join("deploy"), &docker.image(release))?;
        }
        if let Some(caddy) = release
            .local_images
            .as_ref()
            .and_then(|images| images.caddy.as_ref())
        {
            write_json(
                &unpacked.join("deploy/compose.offline.yaml"),
                &json!({"services":{"caddy":{"image":caddy.name()?,"pull_policy":"never"}}}),
            )?;
        }
        fs::rename(unpacked, target)?;
        sync_dir(&instance.releases)?;
        instance.record(release)?;
    }
    site_layer(instance)?;
    if release.mode == "image" {
        let image = docker.image(release);
        if let Some(images) = &release.local_images {
            images.application.inspect(docker)?;
        } else if args.offline {
            docker
                .run(&["image", "inspect", &image], Run::timeout(30))
                .map_err(|_| Error::new("OFFLINE_IMAGE_MISSING", 3))?;
        } else {
            docker.pull(&image)?;
        }
    }
    inspect(docker, release, Compose::default())
}

pub fn prepare_images(
    docker: &Docker<'_>,
    release: &Release,
    pg: Option<u32>,
    offline: bool,
) -> Result<()> {
    if release.mode == "archive" {
        if offline {
            docker
                .run(
                    &["image", "inspect", &docker.image(release)],
                    Run::timeout(30),
                )
                .map_err(|_| Error::new("OFFLINE_IMAGE_MISSING", 3))?;
        } else {
            let mut args = vec!["build"];
            let major = pg.map(|major| format!("POSTGRES_CLIENT_MAJOR={major}"));
            if let Some(argument) = &major {
                args.extend(["--build-arg", argument]);
            }
            args.push("app");
            docker.call(release, &args, 1500)?;
        }
    }
    if external::active(docker.instance)? {
        return Ok(());
    }
    let rendered = render(docker, release, Compose::default())?;
    let caddy = rendered["services"]["caddy"]["image"]
        .as_str()
        .ok_or_else(|| Error::new("CADDY_IMAGE_MISSING", 3))?;

    let config = Ingress::load(docker.instance)?.and_then(|ingress| ingress.dns);
    if let Some(config) = config {
        if let Some(receipt) = release
            .local_images
            .as_ref()
            .and_then(|images| images.caddy.as_ref())
        {
            receipt.inspect(docker)?;
        } else if offline {
            docker
                .run(&["image", "inspect", caddy], Run::timeout(30))
                .map_err(|_| Error::new("OFFLINE_DNS_IMAGE_MISSING", 3))?;
        } else {
            docker.pull(caddy)?;
        }
        dns::check_image(docker, caddy, config.provider)?;
    } else if let Some(receipt) = release
        .local_images
        .as_ref()
        .and_then(|images| images.caddy.as_ref())
    {
        receipt.inspect(docker)?;
    } else if offline {
        docker
            .run(&["image", "inspect", caddy], Run::timeout(30))
            .map_err(|_| Error::new("OFFLINE_IMAGE_MISSING", 3))?;
    } else {
        docker.pull(caddy)?;
    }
    Ok(())
}

pub fn start(docker: &Docker<'_>, release: &Release) -> Result<()> {
    start_with(docker, release, Compose::default(), None)
}

pub(crate) fn start_with(
    docker: &Docker<'_>,
    release: &Release,
    files: Compose<'_>,
    project_lock: Option<&File>,
) -> Result<()> {
    if let Some(images) = &release.local_images {
        images.application.inspect(docker)?;
        if let Some(caddy) = &images.caddy {
            caddy.inspect(docker)?;
        }
    }
    docker.compose(
        release,
        files,
        &[
            "up",
            "-d",
            "--no-build",
            "--pull",
            "never",
            "--wait",
            "--wait-timeout",
            "180",
        ],
        Run {
            project_lock,
            ..Run::timeout(1200)
        },
    )?;
    Ok(())
}

pub struct InstallPlan {
    app: String,
    resource: String,
    https: tls::Plan,
    ingress: Ingress,
    preserve_site: bool,
    pub summary: Value,
}

impl InstallPlan {
    pub(crate) fn check_offline(&self, docker: &Docker<'_>) -> Result<()> {
        if ["app", "resource"].iter().any(|site| {
            self.summary["dns"][site]
                .as_array()
                .is_none_or(Vec::is_empty)
        }) {
            return fail("OFFLINE_DNS_UNAVAILABLE", 3);
        }
        Ingress::check_ports(docker, &self.ingress.ports(&[]))?;
        let volumes = docker.volumes()?;
        if !docker.container_ids()?.is_empty()
            || VOLUMES
                .iter()
                .any(|part| volumes.contains(&format!("{}_{part}", docker.project)))
        {
            return fail("COMPOSE_PROJECT_EXISTS", 3);
        }
        Ok(())
    }
}

pub fn plan_install(instance: &Instance, args: &Install) -> Result<InstallPlan> {
    if !args.dry_run && args.teacher.is_some() && !io::stdin().is_terminal() {
        return fail("INTERACTIVE_TEACHER_REQUIRED", 3);
    }
    let app = hostname(
        args.app_host
            .as_deref()
            .ok_or_else(|| Error::new("APP_HOST_REQUIRED", 3))?,
    )?;
    let resource = hostname(
        args.resource_host
            .as_deref()
            .ok_or_else(|| Error::new("RESOURCE_HOST_REQUIRED", 3))?,
    )?;
    if app == resource {
        return fail("SAME_ORIGIN", 3);
    }
    if !crate::host::project_name(&args.project) {
        return fail("INVALID_PROJECT", 3);
    }
    if let Some(version) = &args.release.version {
        tag(version)?;
    }
    if args.pg_major.is_some() && args.env_file.is_none() && !instance.envfile.is_file() {
        return fail("POSTGRES_ENV_FILE_REQUIRED", 3);
    }
    let https = tls::Plan::new(instance, &args.https, [&app, &resource])?;
    let mode = if https.site_override {
        CertificateMode::Site
    } else {
        https.mode.into()
    };
    if matches!(mode, CertificateMode::Dns | CertificateMode::Public) && args.release.offline {
        instance.policy.allow_acme()?;
    }
    let preserve_site = https.site_override || instance.config.join("compose.host.yaml").exists();
    if preserve_site && (args.listen.specified() || mode == CertificateMode::External) {
        return fail("INGRESS_ADMIN_OVERRIDE", 3);
    }
    let ingress = if mode == CertificateMode::External {
        if args.listen.http_port.is_some()
            || args.listen.disable_http
            || args.listen.listen_address.is_some()
        {
            return fail("EXTERNAL_MANAGED_LISTENER", 3);
        }
        let public_port = args.listen.https_port.unwrap_or(443);
        Ingress {
            schema_version: 1,
            app_origin: Origin::new(&app, public_port)?,
            resource_origin: Origin::new(&resource, public_port)?,
            endpoint: Endpoint::External {
                app_port: args.app_port.unwrap_or(15000),
                resource_port: args.resource_port.unwrap_or(15001),
            },
            tls_mode: mode,
            external_ca_sha256: https.external_ca.as_deref().map(sha256).transpose()?,
            dns: None,
        }
        .validate()?
    } else {
        if args.app_port.is_some() || args.resource_port.is_some() {
            return fail("EXTERNAL_PORTS_REQUIRE_EXTERNAL_TLS", 3);
        }
        args.listen
            .apply(Ingress::managed(&app, &resource, mode, https.dns_config())?)?
    };
    if args.release.offline && matches!(mode, CertificateMode::Public | CertificateMode::Dns) {
        tls::check_acme(instance, ingress.dns.as_ref())?;
    }
    let ports = ingress.ports(&[]);
    let mut summary = json!({
        "appOrigin":ingress.app_origin,"resourceOrigin":ingress.resource_origin,
        "dns":{"app":tls::addresses(&app),"resource":tls::addresses(&resource)},
        "listenPorts":ingress.listeners().iter().map(|(_,port,_)| *port).collect::<Vec<_>>(),
        "localPorts":ports,"tlsMode":mode,"ingress":ingress,
        "database":if args.pg_major.is_some(){"postgresql"}else{"sqlite"},"postgresMajor":args.pg_major,
        "imageMode":if args.release.offline{"offline"}else if args.release.local_build{"local-build"}else{"pinned-images"},
        "version":args.release.version,"channel":"stable","root":instance.root,"project":args.project,
        "backupPolicy":{"minimumFreeBytes":2147483648u64,"warnAfterDays":30,"retainDays":90}
    });
    if args.dry_run && !preserve_site && mode != CertificateMode::External {
        summary["caddyfile"] = json!(ingress.caddyfile()?);
    }
    Ok(InstallPlan {
        app,
        resource,
        https,
        ingress,
        preserve_site,
        summary,
    })
}

pub fn install(
    instance: &Instance,
    args: &Install,
    plan: InstallPlan,
    attestation: bool,
) -> Result<Value> {
    let proxy = plan.ingress.tls_mode.into();
    let resolved = crate::bundle::cached_args(instance, &args.release, args.pg_major, proxy)?;
    resolved.verify()?;
    let _guard = lock(&args.project)?;
    if instance.config.join("instance.json").exists()
        || instance.root.join("deploy/compose.yaml").exists()
    {
        return fail("INSTANCE_EXISTS", 3);
    }
    let docker = Docker::new(instance, &args.project)?;
    let volumes = docker.volumes()?;
    if !docker.container_ids()?.is_empty()
        || VOLUMES
            .iter()
            .any(|part| volumes.contains(&format!("{}_{part}", args.project)))
    {
        return fail("COMPOSE_PROJECT_EXISTS", 3);
    }
    let InstallPlan {
        app,
        resource,
        https,
        ingress,
        preserve_site,
        summary,
    } = plan;
    if !https.site_override {
        if https.mode == Mode::Public
            && ["app", "resource"]
                .iter()
                .any(|site| summary["dns"][site].as_array().is_none_or(Vec::is_empty))
        {
            return Err(Error::with_message(
                "PUBLIC_DNS_UNAVAILABLE",
                3,
                "Resolve both hostnames and make ports 80 and 443 reachable for ACME, or select internal HTTPS.",
            ));
        }
        Ingress::check_ports(&docker, &ingress.ports(&[]))?;
    }
    let source = Source::new(instance, attestation)?;
    let manifest = if args.release.archive.is_some() && args.release.manifest.is_none() {
        if args
            .release
            .version
            .as_deref()
            .is_some_and(|version| version != BASELINE)
        {
            return fail("OFFLINE_MANIFEST_REQUIRED", 3);
        }
        source.baseline()?
    } else {
        source.manifest(&resolved, Channel::Stable)?
    };
    let arch = docker.preflight(Some(&manifest))?;
    instance.initialize()?;
    if !instance.envfile.is_file() {
        let mut content = format!(
            "BANIRA_APP_HOST='{app}'\nBANIRA_RESOURCE_HOST='{resource}'\nBANIRA_SECRET_KEY='{}'\nBANIRA_RESOURCE_KEY='{}'\n",
            random(32)?,
            random(32)?,
        );
        if let Some(file) = &args.env_file {
            let extra = read_text(file, 65_536)?;
            let protected = Regex::new(r"(?m)^\s*(?:export\s+)?BANIRA_(?:APP_HOST|RESOURCE_HOST|SECRET_KEY|RESOURCE_KEY)\s*[:=]").unwrap();
            if protected.is_match(&extra) || extra.as_bytes().contains(&0) {
                return fail("INVALID_ENV", 3);
            }
            content.push_str(&extra);
            content.push('\n');
        }
        atomic(&instance.envfile, content.as_bytes(), 0o600)?;
    }
    let mut release = identity(
        &manifest,
        &arch,
        args.pg_major,
        args.release.local_build || manifest.images.is_none(),
    )?;
    if https.mode == Mode::External {
        external::compatible(&release)?;
    }
    if https.mode == Mode::Dns {
        release.dns_image = Some(dns::source_image(instance, &manifest, &source, &resolved)?);
    }
    https.configure(instance)?;
    if !preserve_site {
        ingress.save(instance)?;
    }
    crate::bundle::attach_images(
        &docker,
        &manifest,
        &mut release,
        &resolved,
        &arch,
        &source,
        proxy,
    )?;
    let layout = stage(&docker, &manifest, &release, &source, &resolved)?;
    if args.pg_major.is_some() != (layout.database == "postgresql")
        || layout.origins != ingress.origins()
    {
        return fail("DATABASE_VARIANT_OR_ORIGINS", 3);
    }
    let settings = Settings {
        instance_id: random(16)?,
        project: args.project.clone(),
        require_attestation: attestation,
        postgres_major: args.pg_major,
        layout,
        extra: BTreeMap::new(),
    };
    prepare_gate(instance)?;
    prepare_images(&docker, &release, args.pg_major, args.release.offline)?;
    instance.switch(&release.version)?;
    instance.install_cli(false)?;
    write_json(&instance.config.join("instance.json"), &settings)?;
    start(&docker, &release)?;
    let actual = probe(&docker, &release)?;
    if actual["matchingClient"] != true || actual["postgresMajor"] != json!(args.pg_major) {
        return fail("DATABASE_VARIANT", 4);
    }
    let public_ca = if https.mode == Mode::Internal {
        Some(tls::export_ca(&docker, &release)?)
    } else {
        None
    };
    if args.release.offline && matches!(https.mode, Mode::Dns | Mode::Public) {
        let seconds = ingress
            .dns
            .as_ref()
            .map_or(120, |cfg| u64::from(cfg.propagation_timeout) + 120);
        tls::wait_for_origins(instance,&settings.layout.origins,seconds)
            .map_err(|_|Error::with_message("ACME_NOT_READY",4,"Services started. Verify both hostnames, challenge access and DNS permissions with doctor before use."))?;
    } else if !https.site_override && !matches!(https.mode, Mode::External | Mode::Dns) {
        tls::wait_for_origins(
            instance,
            &settings.layout.origins,
            if https.mode == Mode::Public { 90 } else { 15 },
        )?;
    }
    if let Some(teacher) = &args.teacher {
        create_account(&docker, &release, "teacher", teacher)?;
    }
    let mut report = status(&docker, &release, &settings)?;
    if args.release.offline && matches!(https.mode, Mode::Dns | Mode::Public) {
        report["certificateReady"] = json!(true);
    }
    if let Some(ca) = public_ca {
        report["tls"] = ca;
    }
    Ok(report)
}

fn copy_tree(from: &Path, to: &Path) -> Result<()> {
    if !from.exists() {
        return Ok(());
    }
    let meta = fs::symlink_metadata(from)?;
    if meta.is_dir() {
        fs::create_dir_all(to)?;
        for entry in fs::read_dir(from)? {
            let entry = entry?;
            if !matches!(
                entry.file_name().to_str(),
                Some(".venv" | "node_modules" | "__pycache__" | "target")
            ) {
                copy_tree(&entry.path(), &to.join(entry.file_name()))?;
            }
        }
    } else if meta.is_file() {
        fs::copy(from, to)?;
    } else {
        return fail("UNSAFE_LEGACY_FILE", 3);
    }
    Ok(())
}

pub fn adopt(instance: &Instance, args: &Adopt, attestation: bool) -> Result<Value> {
    let _guard = lock(&args.project)?;
    let legacy = instance.root.join("deploy");
    let env = legacy.join(".env");
    if !legacy.join("compose.yaml").is_file()
        || !env.is_file()
        || instance.config.join("instance.json").exists()
    {
        return fail("LEGACY_LAYOUT_REQUIRED", 3);
    }
    let version = read_text(&instance.root.join("release-version"), 96)?
        .trim()
        .to_string();
    tag(&version)?;
    let docker = Docker::new(instance, &args.project)?;
    let mut release = Release {
        version,
        mode: "legacy".into(),
        digest: None,
        schema: None,
        variant: None,
        archive_digest: None,
        legacy_image: None,
        local_images: None,
        dns_image: None,
    };
    let files = Compose {
        directory: Some(&legacy),
        envfile: Some(&env),
        ..Compose::default()
    };
    let expected = inspect(&docker, &release, files)?;
    let volumes = docker.volumes()?;
    if expected
        .volumes
        .values()
        .any(|name| !volumes.contains(name))
    {
        return fail("LEGACY_VOLUME_MISSING", 3);
    }
    let raw = docker.compose(&release, files, &["ps", "-q", "app"], Run::timeout(30))?;
    let app = String::from_utf8_lossy(&raw);
    if !conform(app.trim(), r"^[0-9a-f]{12,64}$", 64) {
        return fail("LEGACY_NOT_RUNNING", 3);
    }
    let record = docker.text(&["inspect", "--format", "{{json .Config.Labels}}", app.trim()])?;
    let labels = strict_json(record.as_bytes())?;
    if labels["com.docker.compose.project.working_dir"]
        .as_str()
        .and_then(|path| fs::canonicalize(path).ok())
        .as_ref()
        != Some(&legacy)
    {
        return fail("OTHER_INSTANCE", 3);
    }
    let info = docker.app(&release, PROBE, false, files)?;
    if (!info["version"].is_null() && info["version"] != release.version)
        || info["matchingClient"] != true
        || info["schema"].as_str().is_none_or(str::is_empty)
    {
        return fail("LEGACY_VERSION_OR_CLIENT", 3);
    }
    let pg: Option<u32> = serde_json::from_value(info["postgresMajor"].clone())?;
    release.schema = info["schema"].as_str().map(str::to_string);
    release.variant = Some(pg.map_or_else(|| "base".to_string(), |major| format!("pg{major}")));
    let summary = json!({"schemaVersion":1,"version":release.version,"schema":release.schema,
        "origins":expected.origins,"volumes":expected.volumes,"database":expected.database});
    if args.dry_run {
        return Ok(summary);
    }
    instance.initialize()?;
    backup(&docker, &release, &expected.database, files, None)?;
    let local_tag = format!("banira-legacy-{}:{}", args.project, release.version);
    let image = docker.text(&["inspect", "--format", "{{.Image}}", app.trim()])?;
    if !crate::manifest::digest(&image) {
        return fail("INVALID_LEGACY_IMAGE", 3);
    }
    docker.run(&["image", "tag", &image, &local_tag], Run::timeout(30))?;
    let scratch = tempfile::tempdir_in(&instance.releases)?;
    let staged = scratch.path().join(&release.version);
    fs::create_dir(&staged)?;
    for entry in [
        "backend",
        "deploy",
        "frontend",
        "sdk",
        "scripts",
        "runtime",
        "specifications",
        "release-version",
    ] {
        copy_tree(&instance.root.join(entry), &staged.join(entry))?;
    }
    local_overlay(&staged.join("deploy"), &local_tag)?;
    fs::rename(staged, instance.releases.join(&release.version))?;
    for name in [".env", ".env.app", "compose.Caddyfile"] {
        optional_copy(&legacy.join(name), &instance.config.join(name))?;
    }
    site_layer(instance)?;
    release.legacy_image = Some(local_tag);
    instance.record(&release)?;
    instance.switch(&release.version)?;
    instance.install_cli(false)?;
    let settings = Settings {
        instance_id: random(16)?,
        project: args.project.clone(),
        require_attestation: attestation,
        postgres_major: pg,
        layout: expected,
        extra: BTreeMap::from([("legacyDirectory".to_string(), json!(legacy))]),
    };
    write_json(&instance.config.join("instance.json"), &settings)?;
    Ok(summary)
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Backup {
    pub schema_version: u32,
    pub id: String,
    pub created_at: String,
    pub version: String,
    pub database: String,
    pub schema: Option<String>,
    pub sha256: String,
    pub size: u64,
}

#[derive(Deserialize)]
struct BackupEntry {
    path: String,
    size: u64,
    sha256: String,
}

pub fn verify_backup(path: &Path, database: &str) -> Result<()> {
    verify_backup_file(File::open(path)?, database)
}

pub(crate) fn verify_backup_file(file: File, database: &str) -> Result<()> {
    let mut zip = zip::ZipArchive::new(file).map_err(|_| Error::new("BACKUP_MANIFEST", 4))?;
    zip.validate_header_consistency()
        .map_err(|_| Error::new("BACKUP_MANIFEST", 4))?;
    let manifest = zip
        .by_name("manifest.json")
        .map_err(|_| Error::new("BACKUP_MANIFEST", 4))?;
    if !manifest.is_file() || manifest.is_symlink() {
        return fail("BACKUP_MANIFEST", 4);
    }
    let value = strict_json(&limited_read(manifest, 16 * 1024 * 1024)?)?;
    if value["format"] != 1 {
        return fail("BACKUP_MANIFEST", 4);
    }
    let entries: Vec<BackupEntry> = serde_json::from_value(value["files"].clone())?;
    let mut names = BTreeSet::new();
    let expected = if database == "postgresql" {
        "db.pgdump"
    } else {
        "db.sqlite3"
    };
    let other = if database == "postgresql" {
        "db.sqlite3"
    } else {
        "db.pgdump"
    };
    let pattern = Regex::new(r"^(?:db\.(?:sqlite3|pgdump)|avatars/[a-f0-9]{32}\.webp|homeworks/public/[a-f0-9]{32}/[^\\:]+)$").unwrap();
    for entry in entries {
        let name = entry.path.as_str();
        if !names.insert(entry.path.clone())
            || !pattern.is_match(name)
            || name.split('/').any(|part| matches!(part, "" | "." | ".."))
            || name == other
        {
            return fail("BACKUP_PATH", 4);
        }
        let item = zip
            .by_name(name)
            .map_err(|_| Error::new("BACKUP_PATH", 4))?;
        if item.size() != entry.size || !item.is_file() || item.is_symlink() {
            return fail("BACKUP_LENGTH", 4);
        }
        if !hex(&entry.sha256, 64) || sha256(item)? != entry.sha256 {
            return fail("BACKUP_HASH", 4);
        }
    }
    if !names.contains(expected)
        || zip.len() != names.len() + 1
        || zip.file_names().any(|name| {
            name.map_or(true, |name| {
                name != "manifest.json" && !names.contains(name.as_ref())
            })
        })
    {
        return fail("BACKUP_CONTENTS", 4);
    }
    Ok(())
}

pub fn backup(
    docker: &Docker<'_>,
    release: &Release,
    database: &str,
    files: Compose<'_>,
    output: Option<&Path>,
) -> Result<Backup> {
    let dir = &docker.instance.backups;
    let id = format!(
        "{}-{}",
        Timestamp::now().strftime("%Y%m%dT%H%M%SZ"),
        random(6)?
    );
    let zip = dir.join(format!("{id}.zip"));
    let mut pending = tempfile::NamedTempFile::new_in(dir)?;
    // This fixed script only runs inside the published app image. No host input is interpolated.
    docker.compose(release, files, &["run", "--pull", "never", "--rm", "--no-deps", "-T", "app", "/bin/sh", "-ec",
        "umask 077; python /opt/banira/scripts/manage.py backup /tmp/banira-backup.zip >&2; cat /tmp/banira-backup.zip"],
        Run { output: Some(pending.as_file()), seconds: 3900, ..Run::default() })?;
    pending.flush()?;
    pending.as_file().sync_all()?;
    verify_backup(pending.path(), database)?;
    let record = Backup {
        schema_version: 1,
        id,
        created_at: now(),
        version: release.version.clone(),
        database: database.to_string(),
        schema: release.schema.clone(),
        sha256: sha256(File::open(pending.path())?)?,
        size: pending.as_file().metadata()?.len(),
    };
    pending
        .persist_noclobber(&zip)
        .map_err(|error| error.error)?;
    write_json(&dir.join(format!("{}.json", record.id)), &record)?;
    if let Some(output) = output {
        let mut target = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(output)?;
        io::copy(&mut File::open(&zip)?, &mut target)?;
        target.sync_all()?;
    }
    Ok(record)
}

pub fn prune_backups(
    instance: &Instance,
    release: &Release,
    settings: &Settings,
    days: Option<u32>,
    apply: bool,
) -> Result<Value> {
    let days = u64::from(days.unwrap_or_else(|| {
        u32::try_from(backup_policy(settings, "retainDays", 90)).unwrap_or(u32::MAX)
    }));
    if !(1..=3650).contains(&days) {
        return fail("INVALID_RETENTION", 3);
    }
    let mut valid = Vec::new();
    for entry in fs::read_dir(&instance.backups)? {
        let path = entry?.path();
        if path.extension().and_then(|value| value.to_str()) != Some("json") {
            continue;
        }
        let Some(id) = path
            .file_stem()
            .and_then(|stem| stem.to_str())
            .filter(|id| conform(id, BACKUP_ID, 30))
        else {
            continue;
        };
        let archive = path.with_extension("zip");
        if archive.is_symlink() || !archive.is_file() {
            continue;
        }
        let record: Backup = read_json(&path)?;
        if record.id == id
            && record.database == settings.layout.database
            && record.size == archive.metadata()?.len()
            && record.sha256 == sha256(File::open(archive)?)?
        {
            valid.push((utc(&record.created_at)?, record, path));
        }
    }
    valid.sort_by_key(|item| std::cmp::Reverse(item.0));
    let journal = journal(instance)?;
    let mut protected: BTreeSet<String> = ["backupId", "beforeRestoreBackup"]
        .into_iter()
        .filter_map(|field| journal[field].as_str().map(str::to_string))
        .collect();
    if let Some((_, recent, _)) = valid.first() {
        protected.insert(recent.id.clone());
    }
    let mut last = Value::Null;
    for file in fs::read_dir(&instance.history)? {
        let path = file?.path();
        if path.extension().and_then(|value| value.to_str()) != Some("json") {
            continue;
        }
        let recorded: Value = read_json(&path)?;
        if recorded["phase"] == "SUCCEEDED"
            && recorded["updatedAt"].as_str() > last["updatedAt"].as_str()
        {
            last = recorded;
        }
    }
    for version in [Some(release.version.as_str()), last["oldVersion"].as_str()]
        .into_iter()
        .flatten()
    {
        if let Some((_, record, _)) = valid
            .iter()
            .find(|(_, record, _)| record.version == version)
        {
            protected.insert(record.id.clone());
        }
    }
    let threshold = Timestamp::now() - SignedDuration::from_hours(days as i64 * 24);
    let expired: Vec<_> = valid
        .iter()
        .filter(|(stamp, record, _)| *stamp < threshold && !protected.contains(&record.id))
        .collect();
    if apply {
        for (_, _, path) in &expired {
            fs::remove_file(path.with_extension("zip"))?;
            fs::remove_file(path)?;
        }
        sync_dir(&instance.backups)?;
    }
    Ok(
        json!({"retentionDays":days,"applied":apply,"eligible":expired.iter().map(|(_, record, _)| &record.id).collect::<Vec<_>>() }),
    )
}

pub fn probe(docker: &Docker<'_>, release: &Release) -> Result<Value> {
    docker.app(release, PROBE, false, Compose::default())
}

pub fn worker(docker: &Docker<'_>, release: &Release) -> Result<Value> {
    Ok(strict_json(&docker.call(
        release,
        &[
            "exec", "-T", "worker", MANAGE[0], MANAGE[1], "worker", "status",
        ],
        30,
    )?)?)
}

pub fn journal(instance: &Instance) -> Result<Value> {
    if instance.journal.is_file() {
        read_json(&instance.journal)
    } else {
        Ok(json!({"phase":"IDLE"}))
    }
}

pub fn verify_running_images(docker: &Docker<'_>, release: &Release) -> Result<()> {
    let Some(images) = &release.local_images else {
        return Ok(());
    };
    let expected = external::services(docker.instance)?;
    let raw = docker.call(release, &["ps", "-q"], 30)?;
    let containers =
        std::str::from_utf8(&raw).map_err(|_| Error::new("RUNTIME_DIGEST_MISMATCH", 4))?;
    let mut args = vec![
        "inspect",
        "--format",
        r#"{{index .Config.Labels "com.docker.compose.service"}} {{.Image}}"#,
    ];
    args.extend(
        containers
            .lines()
            .filter(|id| conform(id, r"^[0-9a-f]{12,64}$", 64)),
    );
    if args.len() != 3 + expected.len() {
        return fail("RUNTIME_DIGEST_MISMATCH", 4);
    }
    let inspected = docker.text(&args)?;
    let found: BTreeMap<_, _> = inspected
        .lines()
        .filter_map(|row| row.split_once(' '))
        .collect();
    if !expected.iter().all(|name| {
        found.get(name).is_some_and(|id| {
            let receipt = if *name == "caddy" {
                images.caddy.as_ref()
            } else {
                Some(&images.application)
            };
            receipt.is_some_and(|receipt| receipt.matches(id))
        })
    }) {
        return fail("RUNTIME_DIGEST_MISMATCH", 4);
    }
    Ok(())
}

pub fn status(docker: &Docker<'_>, release: &Release, settings: &Settings) -> Result<Value> {
    let services = docker.services(release)?;
    let running = |role| {
        services
            .iter()
            .any(|service| service["Service"] == role && service["State"] == "running")
    };
    let runtime = running("app")
        .then(|| probe(docker, release).ok())
        .flatten();
    let jobs = running("worker")
        .then(|| worker(docker, release).ok())
        .flatten();
    let images: BTreeSet<_> = services
        .iter()
        .filter(|item| {
            item["State"] == "running"
                && item["Service"]
                    .as_str()
                    .is_some_and(|name| SERVICES[..3].contains(&name))
        })
        .filter_map(|item| item["Image"].as_str())
        .collect();
    let actual = release.digest.as_ref().filter(|_| {
        images == BTreeSet::from([docker.image(release).as_str()])
            && verify_running_images(docker, release).is_ok()
    });
    let mut report = json!({"schemaVersion":1,"instanceId":settings.instance_id,"mode":release.mode,"desiredVersion":release.version,
        "runningVersion":runtime.as_ref().map(|info| &info["version"]), "schema":runtime.as_ref().map(|info| &info["schema"]),
        "runtime":runtime,"worker":jobs,"services":services,"digest":release.digest,"runningDigest":actual,
        "transaction":journal(docker.instance)?});
    let ops = crate::ops::installed(docker.instance, settings);
    if !ops.is_null() {
        report["operationsConsole"] = ops;
    }
    if crate::ingress::pending(docker.instance)? {
        report["ingressChange"] = json!("pending");
    }
    if release.dns_image.is_some() || external::active(docker.instance)? {
        report["ingressReadiness"] = match tls_check(docker.instance, &settings.layout.origins) {
            Ok(()) => json!({"state":"verified"}),
            Err(error) => json!({"state":"pending","errorCode":error.code}),
        };
    }
    Ok(report)
}

pub fn tls_check(instance: &Instance, origins: &BTreeMap<String, String>) -> Result<()> {
    check_origins(instance, origins, false).map(|_| ())
}

pub(crate) fn check_origins(
    instance: &Instance,
    origins: &BTreeMap<String, String>,
    certificates: bool,
) -> Result<Value> {
    let ca = tls::trust_file(instance)?;
    let client = checked_client(ca.as_deref(), true)?;
    let mut details = json!({});
    for (name, path) in [("app", "/api/v1/health"), ("resource", "/sdk/banira.js")] {
        let response = client
            .get(format!("{}{path}", origins[name]))
            .timeout(std::time::Duration::from_secs(8))
            .send()
            .map_err(|error| tls::connection_error(&error))?;
        if response.status().is_redirection() {
            return fail("REDIRECTED_ORIGIN", 3);
        }
        if !response.status().is_success() {
            return fail("ORIGIN_HTTP_STATUS", 3);
        }
        if certificates {
            let der = response
                .extensions()
                .get::<reqwest::tls::TlsInfo>()
                .and_then(reqwest::tls::TlsInfo::peer_certificate)
                .ok_or_else(|| Error::new("TLS_CERT_UNAVAILABLE", 4))?;
            let (_, cert) = x509_parser::parse_x509_certificate(der)
                .map_err(|_| Error::new("TLS_CERT_INVALID", 4))?;
            details[name] = json!({
                "notAfter":Timestamp::from_second(cert.validity().not_after.timestamp()).map(|time| time.to_string()).ok(),
                "notBefore":Timestamp::from_second(cert.validity().not_before.timestamp()).map(|time| time.to_string()).ok(),
                "sha256":sha256(der)?,
            });
        }
        let bytes = limited_read(response, if name == "app" { 4096 } else { 2 * 1024 * 1024 })?;
        if name == "app" {
            if strict_json(&bytes)? != json!({"status":"ok"}) {
                return fail("APP_HEALTH_FAILED", 4);
            }
        } else if !String::from_utf8_lossy(&bytes)
            .contains(&format!("BANIRA_PARENT_ORIGIN__={}", json!(origins["app"])))
        {
            return fail("RESOURCE_ORIGIN_MISMATCH", 4);
        }
    }
    Ok(details)
}

fn backup_policy(settings: &Settings, field: &str, default: u64) -> u64 {
    settings
        .extra
        .get("backupPolicy")
        .and_then(|policy| policy[field].as_u64())
        .unwrap_or(default)
}

fn backup_health(instance: &Instance, settings: &Settings) -> Result<bool> {
    let limit = backup_policy(settings, "minimumFreeBytes", 2 * 1024 * 1024 * 1024);
    if free_space(&instance.backups)? < limit {
        return Ok(false);
    }
    let latest = fs::read_dir(&instance.backups)?
        .filter_map(|file| {
            let file = file.ok()?;
            let path = file.path();
            if path.extension().and_then(|name| name.to_str()) == Some("json")
                && path.with_extension("zip").is_file()
            {
                file.metadata()
                    .ok()?
                    .modified()
                    .ok()
                    .and_then(|stamp| Timestamp::try_from(stamp).ok())
            } else {
                None
            }
        })
        .max();
    let age = backup_policy(settings, "warnAfterDays", 30).min(3650);
    Ok(latest.is_none_or(|stamp| {
        stamp >= Timestamp::now() - SignedDuration::from_hours(age as i64 * 24)
    }))
}

pub fn doctor(docker: &Docker<'_>, release: &Release, settings: &Settings) -> Result<Value> {
    let mut result = status(docker, release, settings)?;
    let ingress = Ingress::load(docker.instance)?;
    let dns = ingress
        .as_ref()
        .and_then(|ingress| ingress.dns.as_ref().map(|config| (ingress, config)));
    let https = check_origins(
        docker.instance,
        &settings.layout.origins,
        dns.is_some() || external::active(docker.instance)?,
    );
    let checks = BTreeMap::from([
        ("docker", docker.preflight(None).is_ok()),
        ("disk", docker.space(512 * 1024 * 1024).is_ok()),
        (
            "dns",
            settings.layout.origins.values().all(|origin| {
                Origin::parse(origin)
                    .is_ok_and(|origin| !tls::addresses(origin.hostname()).is_empty())
            }),
        ),
        ("tls", https.is_ok()),
        (
            "volumes",
            docker.volumes().is_ok_and(|set| {
                settings
                    .layout
                    .volumes
                    .values()
                    .all(|item| set.contains(item))
            }),
        ),
        (
            "data",
            docker
                .call(
                    release,
                    &["exec", "-T", "app", MANAGE[0], MANAGE[1], "check-data"],
                    900,
                )
                .is_ok(),
        ),
        ("python", result["runtime"]["sandbox"] == true),
        ("worker", result["worker"]["lastHeartbeatAt"].is_string()),
        ("postgres", result["runtime"]["matchingClient"] == true),
        (
            "backup",
            backup_health(docker.instance, settings).unwrap_or(false),
        ),
    ]);
    result["ok"] = json!(checks.values().all(|value| *value));
    result["checks"] = json!(
        checks
            .into_iter()
            .map(|(key, value)| (key, json!({"ok":value})))
            .collect::<BTreeMap<_, _>>()
    );

    result["checks"]["tls"]["mode"] = tls::describe(docker.instance)?;
    if result["operationsConsole"]["enabled"] == true {
        result["checks"]["operationsConsole"] = json!({
            "ok":result["operationsConsole"]["state"] == "running",
            "state":result["operationsConsole"]["state"],
            "errorCode":result["operationsConsole"]["errorCode"],
        });
    }
    if let Some((ingress, config)) = dns {
        result["checks"]["tls"]["dns01"] = dns::diagnostics(docker, release, ingress, config);
    }
    match https {
        Ok(details) if details.as_object().is_some_and(|certs| !certs.is_empty()) => {
            result["checks"]["tls"]["certificates"] = details;
        }
        Err(error) => {
            result["checks"]["tls"]["errorCode"] = json!(error.code);
            result["checks"]["tls"]["message"] = json!(error.message);
        }
        _ => {}
    }
    Ok(result)
}

pub fn logs(docker: &Docker<'_>, release: &Release, service: Option<&str>) -> Result<String> {
    if service == Some("updater") {
        return Ok(serde_json::to_string(&journal(docker.instance)?)?);
    }
    let mut args = vec!["logs", "--no-color", "--tail", "120"];
    if let Some(service) = service {
        args.push(service);
    }
    let mut text = String::from_utf8_lossy(&docker.call(release, &args, 30)?).into_owned();
    let names = Regex::new("(?i)PASSWORD|KEY|TOKEN|SECRET|_URL").unwrap();
    for file in [
        &docker.instance.envfile,
        &docker.instance.config.join(".env.app"),
    ] {
        if file.is_file() {
            for line in read_text(file, 65_536)?.lines() {
                if let Some((key, secret)) = line.split_once('=')
                    && names.is_match(key)
                {
                    let secret = secret.trim().trim_matches(['\'', '"']);
                    if !secret.is_empty() {
                        text = text.replace(secret, "[redacted]");
                    }
                }
            }
        }
    }
    let urls = Regex::new(r"(?i)([a-z][a-z0-9+.-]*://)[^ /@]+@").unwrap();
    if let Some(config) = Ingress::load(docker.instance)?.and_then(|ingress| ingress.dns) {
        dns::redact(docker.instance, config.provider, &mut text)?;
    }
    let parameters =
        Regex::new(r"(?i)(password|secret|token|key|authorization)(\s*[:=]\s*)([^\s,;]+)").unwrap();
    let text = urls.replace_all(&text, "${1}[redacted]@");
    Ok(parameters
        .replace_all(&text, "${1}${2}[redacted]")
        .into_owned())
}

pub fn create_account(
    docker: &Docker<'_>,
    release: &Release,
    role: &str,
    username: &str,
) -> Result<()> {
    if !io::stdin().is_terminal() {
        return fail(
            if role == "admin" {
                "INTERACTIVE_ADMIN_REQUIRED"
            } else {
                "INTERACTIVE_TEACHER_REQUIRED"
            },
            3,
        );
    }
    docker.compose(
        release,
        Compose::default(),
        &[
            "exec", "app", MANAGE[0], MANAGE[1], role, "create", "--", username,
        ],
        Run {
            interactive: true,
            seconds: 900,
            ..Run::default()
        },
    )?;
    Ok(())
}

pub fn check_update(source: &Source, release: &Release, channel: Channel) -> Result<(Value, u8)> {
    let candidate = source.manifest(&ReleaseArgs::default(), channel)?;
    let available = tag(&candidate.version)? > tag(&release.version)?;
    let image = release
        .variant
        .as_deref()
        .and_then(|variant| candidate.image(variant));
    if candidate.version == release.version
        && release
            .digest
            .as_deref()
            .is_some_and(|digest| image.is_none_or(|image| image.digest != digest))
    {
        return fail("PUBLISHED_DIGEST_CHANGED", 3);
    }
    Ok((
        json!({"schemaVersion":1,"current":release.version,"currentDigest":release.digest,"available":available,
        "candidate":available.then_some(&candidate.version),"candidateDigest":image.map(|entry| &entry.digest),"channel":channel.label()}),
        if available { 0 } else { 2 },
    ))
}

pub fn prefetch(
    instance: &Instance,
    args: &ReleaseArgs,
    pg: Option<u32>,
    mode: Option<crate::bundle::Proxy>,
    attest: bool,
) -> Result<Value> {
    use crate::bundle::Proxy;
    let mode = mode.unwrap_or(crate::bundle::instance_proxy(instance)?);
    let settings = instance.settings().ok();
    let pg = pg.or(settings.as_ref().and_then(|state| state.postgres_major));
    let project = settings
        .as_ref()
        .map_or("banira", |state| state.project.as_str());
    // Use a separate cache lock. Running business containers and backup commands keep their own project lock.
    let _cache = crate::bundle::cache_lock(instance)?;
    instance.initialize()?;
    let docker = Docker::new(instance, project)?;
    let provider = Source::new(
        instance,
        attest
            || settings
                .as_ref()
                .is_some_and(|state| state.require_attestation),
    )?;
    let args = crate::bundle::cached_args(instance, args, pg, mode)?;
    let manifest = provider.manifest(&args, Channel::Stable)?;
    let arch = docker.preflight(Some(&manifest))?;
    let mut release = identity(&manifest, &arch, pg, args.local_build)?;
    let archive = provider.archive(&manifest, &instance.cache, args.archive.as_deref())?;
    let directory = crate::bundle::cache_path(
        instance,
        &manifest.version,
        release.variant.as_deref().unwrap_or("base"),
        mode,
    );
    fs::create_dir_all(&directory)?;
    match mode {
        Proxy::External => external::compatible(&release)?,
        Proxy::Dns => {
            let image = if let Some(manifest_path) = &args.manifest {
                let parent = manifest_path
                    .parent()
                    .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
                let sibling = parent.join(dns::MANIFEST);
                let companion = args.ingress_manifest.as_ref().unwrap_or(&sibling);
                let image = dns::source_image(instance, &manifest, &provider, &args)?;
                let proof = companion.with_file_name(dns::PROOF);
                for (file, name) in [
                    (companion.as_path(), dns::MANIFEST),
                    (args.ingress_proof.as_deref().unwrap_or(&proof), dns::PROOF),
                ] {
                    let destination = directory.join(name);
                    if file.is_file() && file != destination {
                        crate::source::copy_private(file, &destination)?;
                    }
                }
                image
            } else {
                dns::cache_assets(&provider, &manifest, &directory)?
            };
            release.dns_image = Some(image);
        }
        Proxy::Managed => (),
    }
    crate::bundle::attach_images(
        &docker,
        &manifest,
        &mut release,
        &args,
        &arch,
        &provider,
        mode,
    )?;
    if !args.offline && release.mode == "image" && release.local_images.is_none() {
        docker.pull(&docker.image(&release))?;
        match mode {
            Proxy::Dns => docker.pull(&release.dns_image.as_ref().unwrap().reference())?,
            Proxy::Managed => {
                let proxy = crate::bundle::caddy_image(&manifest, &archive, &instance.cache)?;
                docker.pull(&proxy.reference())?;
            }
            Proxy::External => (),
        }
    }
    for (original, filename) in [
        (Some(archive.as_path()), manifest.archive.name.as_str()),
        (args.proof.as_deref(), "release-provenance.jsonl"),
        (args.trusted_root.as_deref(), "trusted-root.jsonl"),
    ] {
        if let Some(path) = original
            && path != directory.join(filename)
        {
            crate::source::copy_private(path, &directory.join(filename))?;
        }
    }
    let raw = if let Some(file) = &args.manifest {
        crate::manifest::limited_file(file, crate::manifest::MAX_MANIFEST)?
    } else {
        if let Ok(proof) = provider.get(&format!(
            "{}/{}/release-provenance.jsonl",
            crate::source::DOWNLOAD,
            manifest.version
        )) {
            atomic(
                &directory.join("release-provenance.jsonl"),
                &limited_read(proof, 16 * 1024 * 1024)?,
                0o600,
            )?;
        }
        limited_read(
            provider.get(&format!(
                "{}/{}/release-manifest.json",
                crate::source::DOWNLOAD,
                manifest.version
            ))?,
            crate::manifest::MAX_MANIFEST,
        )?
    };
    if serde_json::to_value(Manifest::load(&raw, false)?)? != serde_json::to_value(&manifest)? {
        return fail("PUBLISHED_MANIFEST_CHANGED", 3);
    }
    atomic(&directory.join("release-manifest.json"), &raw, 0o600)?;
    Ok(
        json!({"prefetched":true,"version":manifest.version,"arch":arch,"databaseVariant":release.variant,"digest":release.digest}),
    )
}

fn probes(instance: &Instance, source: &Source, installed: bool) -> Result<Value> {
    let probe = |client: &reqwest::blocking::Client, url: &str, allowed: bool| {
        if !allowed {
            return json!({"status":"policySkipped"});
        }
        let response = client
            .head(url)
            .timeout(std::time::Duration::from_secs(6))
            .send();
        match response {
            Err(err) => json!({"status":crate::network::transport(&err).code}),
            Ok(reply) => {
                json!({"http":reply.status().as_u16(),"status":match reply.status().as_u16(){
                    401|403|407=>"authenticationRequired",429=>"rateLimited",500..=599=>"serviceError",
                    300..=399=>"redirectNotFollowed",_=>"reachable"
                }})
            }
        }
    };
    let net = &source.network;
    let client = net.client()?;
    let online = !instance.policy.local();
    let caches = net
        .release_caches
        .iter()
        .map(|c| probe(&client, c.as_str(), online))
        .collect::<Vec<_>>();
    let mirrors = net
        .image_mirrors
        .iter()
        .map(|m| probe(&client, &format!("{}v2/", m.url), online))
        .collect::<Vec<_>>();
    let direct = crate::source::checked_client(None, true)?;
    let certificates = instance.policy.allow_acme().is_ok();
    let dns = Ingress::load(instance)?.and_then(|i| i.dns);
    let mode = tls::describe(instance)?;
    let absent = json!({"status":"notConfigured"});
    let directory = dns.as_ref().map_or(
        "https://acme-v02.api.letsencrypt.org/directory",
        crate::dns::Config::directory_url,
    );
    Ok(json!({"api":probe(&client,crate::source::API,online),
        "releaseDownload":probe(&client,"https://github.com/wd-fz/Banira/releases/latest/download/cli-manifest.json",online),
        "ghcr":probe(&client,"https://ghcr.io/v2/",online),
        "releaseCaches":caches,"imageMirrors":mirrors,
        "acme":if installed && matches!(mode.as_str(),Some("dns"|"public")) {probe(&direct,directory,certificates)}else{absent.clone()},
        "dnsApi":dns.map_or(absent,|cfg|probe(&direct,cfg.provider.api(),certificates))}))
}

pub fn network_doctor(instance: &Instance, attest: bool, details: bool) -> Result<(Value, u8)> {
    let (mut value, status) = network_summary(instance, attest)?;
    if details {
        value["probes"] = probes(
            instance,
            &Source::new(instance, attest)?,
            instance.settings().is_ok(),
        )?;
    }
    Ok((value, status))
}

fn network_summary(instance: &Instance, attest: bool) -> Result<(Value, u8)> {
    let source = Source::new(instance, attest)?;
    let settings = instance.settings().ok();
    let docker = Docker::new(
        instance,
        settings
            .as_ref()
            .map_or("banira", |state| state.project.as_str()),
    )?;
    if instance.policy.local() {
        let skipped = json!({"skipped":true,"reason":"networkPolicy"});
        let result = docker.preflight(None);
        return Ok((
            json!({"ok":result.is_ok(),"release":skipped,"ghcr":skipped,"docker":{"ok":result.is_ok()}}),
            if result.is_ok() { 0 } else { 3 },
        ));
    }
    let dns = ["api.github.com", "ghcr.io"]
        .map(|host| (host, !tls::addresses(host).is_empty()))
        .into_iter()
        .collect::<BTreeMap<_, _>>();
    let release = source.latest(Channel::Stable);
    let registry = crate::oci::Registry::official(&source.network, true);
    let tool = docker.preflight(None);
    let daemon = docker
        .run(&["info", "--format", "{{json .}}"], Run::timeout(20))
        .ok()
        .and_then(|value| strict_json(&value).ok())
        .unwrap_or(Value::Null);
    let daemon_proxy = ["HTTPProxy", "HTTPSProxy"]
        .iter()
        .any(|name| daemon[name].as_str().is_some_and(|item| !item.is_empty()));
    let from_env = ["HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"]
        .iter()
        .any(|name| std::env::var_os(name).is_some());
    let check = |result: &dyn Fn() -> Option<&'static str>| match result() {
        Some(code) => json!({"ok":false,"errorCode":code}),
        None => json!({"ok":true}),
    };
    let tls = settings
        .as_ref()
        .map(|state| tls_check(instance, &state.layout.origins));
    let ok = release.is_ok()
        && registry.is_ok()
        && tool.is_ok()
        && tls.as_ref().is_none_or(Result::is_ok);
    Ok((
        json!({"ok":ok,"dns":dns,"release":check(&||release.as_ref().err().map(|error|error.code)),
        "ghcr":check(&||registry.as_ref().err().map(|error|error.code)),"docker":check(&||tool.as_ref().err().map(|error|error.code)),
        "originTls":tls.map(|outcome|check(&||outcome.as_ref().err().map(|error|error.code))),
        "cliProxy":if source.network.proxy.is_some(){"host-config"}else if from_env{"environment"}else{"direct"},
        "dockerDaemonProxyConfigured":daemon_proxy}),
        if ok { 0 } else { 3 },
    ))
}
