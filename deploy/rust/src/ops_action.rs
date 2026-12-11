//! Fixed capabilities shared by the Operations queue and host telemetry.

use crate::bundle::{self, Proxy};
use crate::host::{
    Docker, Release, Result, Settings, fail, read_json, secure_file, sync_dir,
};
use crate::manifest::{sha256, strict_json};
use crate::operations::{self, Backup};
use crate::source::{Channel, ReleaseArgs, Source};
use crate::{dns, ops, tls, transaction};
use serde_json::{Value, json};
use std::fs::{self, File};

pub(crate) fn command(
    docker: &Docker<'_>,
    release: &Release,
    name: &str,
    args: &[&str],
) -> Result<Value> {
    let mut call = vec![
        "exec",
        "-T",
        "app",
        "python",
        "/opt/banira/scripts/manage.py",
        name,
    ];
    call.extend_from_slice(args);
    Ok(strict_json(&docker.call(release, &call, 120)?)?)
}

pub(crate) fn backup_identity(
    docker: &Docker<'_>,
    settings: &Settings,
    id: &str,
) -> Result<Backup> {
    let dir = &docker.instance.backups;
    let receipt: Backup = read_json(&dir.join(format!("{id}.json")))?;
    let archive = dir.join(format!("{id}.zip"));
    if archive.is_symlink()
        || receipt.id != id
        || receipt.database != settings.layout.database
        || receipt.size != archive.metadata()?.len()
        || receipt.sha256 != sha256(File::open(&archive)?)?
    {
        return fail("OPS_BACKUP_IDENTITY", 3);
    }
    operations::verify_backup(&archive, &receipt.database)?;
    Ok(receipt)
}

pub(crate) fn prune(
    docker: &Docker<'_>,
    settings: &Settings,
    id: &str,
    approved: &str,
) -> Result<Value> {
    let receipt = backup_identity(docker, settings, id)?;
    if receipt.sha256 != approved {
        return fail("OPS_BACKUP_CHANGED", 3);
    }
    let dir = &docker.instance.backups;
    let newest = fs::read_dir(dir)?
        .filter_map(|entry| {
            let entry = entry.ok()?;
            let path = entry.path();
            let name = path.file_stem()?.to_str()?;
            (path.extension().is_some_and(|value| value == "json")
                && crate::host::conform(name, operations::BACKUP_ID, 30))
            .then_some(name.to_owned())
        })
        .max();
    if newest.as_deref() == Some(id) || operations::journal(docker.instance)?["backupId"] == id {
        return fail("OPS_BACKUP_PROTECTED", 3);
    }
    let trash = tempfile::tempdir_in(dir)?;
    let archive = dir.join(format!("{id}.zip"));
    let moved = trash.path().join("backup.zip");
    fs::rename(&archive, &moved)?;
    if let Err(error) = fs::rename(
        dir.join(format!("{id}.json")),
        trash.path().join("receipt.json"),
    ) {
        fs::rename(&moved, &archive)?;
        return Err(error.into());
    }
    sync_dir(dir)?;
    trash.close()?;
    Ok(json!({"backupId":id,"removed":true}))
}

pub(crate) fn restore(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    id: &str,
    apply: bool,
    approved: &str,
) -> Result<Value> {
    if backup_identity(docker, settings, id)?.sha256 != approved {
        return fail("OPS_BACKUP_CHANGED", 3);
    }
    let postgres = (settings.layout.database == "postgresql").then(|| {
        ops::directory(docker.instance).join(if apply {
            "postgres-recovery-url"
        } else {
            "postgres-trial-url"
        })
    });
    let (mut result, code) = transaction::restore(
        docker,
        release,
        settings,
        &transaction::Restore {
            backup: id.to_owned(),
            postgres_target: postgres,
            apply,
            yes: true,
            retain_unhealthy: false,
        },
    )?;
    if code != 0 {
        return fail("OPS_RESTORE_FAILED", code);
    }
    if let Some(fields) = result.as_object_mut() {
        fields.retain(|name, _| {
            matches!(
                name.as_str(),
                "backupId" | "version" | "schema" | "phase" | "trialPassed" | "applied"
            )
        });
    }
    Ok(result)
}

fn release_args(docker: &Docker<'_>, settings: &Settings, version: &str) -> Result<ReleaseArgs> {
    let args = ReleaseArgs {
        version: Some(version.to_owned()),
        offline: true,
        ..ReleaseArgs::default()
    };
    match bundle::cached_args(
        docker.instance,
        &args,
        settings.postgres_major,
        bundle::instance_proxy(docker.instance)?,
    ) {
        Ok(cached) => Ok(cached),
        Err(error) if error.code == "OFFLINE_BUNDLE_REQUIRED" => Ok(ReleaseArgs {
            offline: false,
            ..args
        }),
        Err(error) => Err(error),
    }
}

pub(crate) fn pin_release(
    docker: &Docker<'_>,
    settings: &Settings,
    version: &str,
) -> Result<Value> {
    let instance = docker.instance;
    let args = release_args(docker, settings, version)?;
    let source = Source::new(instance, settings.require_attestation)?;
    let manifest = source.manifest(&args, Channel::Stable)?;
    let arch = docker.preflight(Some(&manifest))?;
    let identity = operations::identity(&manifest, &arch, settings.postgres_major, false)?;
    let ingress = if bundle::instance_proxy(instance)? == Proxy::Dns {
        Some(dns::source_image(instance, &manifest, &source, &args)?.digest)
    } else {
        None
    };
    Ok(json!({"archive":identity.archive_digest,"digest":identity.digest,"ingress":ingress}))
}

pub(crate) fn update(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    id: &str,
    version: &str,
    dry_run: bool,
    pinned: &Value,
) -> Result<Value> {
    let options = transaction::Update {
        release: release_args(docker, settings, version)?,
        dry_run,
        yes: !dry_run,
        ..transaction::Update::default()
    };
    let approved = if dry_run {
        transaction::Approval::default()
    } else {
        transaction::Approval {
            id: Some(id),
            approved_digest: Some(pinned["digest"].as_str()),
            archive: pinned["archive"].as_str(),
            ingress_digest: pinned["ingress"].as_str(),
            ..transaction::Approval::default()
        }
    };
    let (value, code) = transaction::update(
        docker,
        release,
        settings,
        &options,
        settings.require_attestation,
        approved,
    )?;
    if code != 0 {
        return fail("OPS_UPGRADE_FAILED", code);
    }
    Ok(json!({"phase":value["phase"],"version":version,"dryRun":dry_run}))
}

pub(crate) fn tls_material(docker: &Docker<'_>) -> Result<Value> {
    let staging = ops::directory(docker.instance).join("certificate");
    let cert = secure_file(&staging.join("cert.pem"), 512 * 1024, None)?;
    let key = secure_file(&staging.join("key.pem"), 512 * 1024, None)?;
    let ca = staging.join("ca.pem");
    let ca = ca
        .is_file()
        .then(|| secure_file(&ca, 512 * 1024, None))
        .transpose()?;
    Ok(
        json!({"cert":sha256(cert.as_slice())?,"key":sha256(key.as_slice())?,
        "ca":ca.map(|bytes| sha256(bytes.as_slice())).transpose()?}),
    )
}

pub(crate) fn renew(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    pinned: &Value,
) -> Result<Value> {
    if tls_material(docker)? != *pinned {
        return fail("OPS_CERTIFICATE_CHANGED", 3);
    }
    let staging = ops::directory(docker.instance).join("certificate");
    let ca = staging.join("ca.pem");
    tls::renew(
        docker,
        release,
        &settings.layout.origins,
        &staging.join("cert.pem"),
        &staging.join("key.pem"),
        ca.is_file().then_some(ca.as_path()),
    )?;
    Ok(json!({"renewed":true}))
}

pub(crate) fn prefetch(docker: &Docker<'_>, settings: &Settings, version: &str) -> Result<Value> {
    operations::prefetch(
        docker.instance,
        &release_args(docker, settings, version)?,
        settings.postgres_major,
        None,
        settings.require_attestation,
    )?;
    Ok(json!({"version":version,"verified":true}))
}
