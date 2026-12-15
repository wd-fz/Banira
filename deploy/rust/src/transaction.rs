//! A journaled cutover, with backup isolation and phase-dependent recovery.

use crate::host::{
    Compose, Docker, Error, Instance, MANAGE, Release, Result, Run, SERVICES, Settings, atomic,
    conform, fail, now, random, read_json, secure_file, sync_dir, write_json,
};
use crate::manifest::{digest_hex, hex, sha256, sha256_bytes, tag};
use crate::operations::{
    BACKUP_ID, Backup, PROBE, backup, identity, inspect, journal, prepare_gate, prepare_images,
    probe, stage, start, tls_check, verify_backup, verify_running_images, worker,
};
use crate::source::{Channel, ReleaseArgs, Source};
use clap::Args;
use jiff::{SignedDuration, Timestamp};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::os::unix::fs::MetadataExt;
use std::path::PathBuf;

const GUARDS: &str = include_str!("probes/guards.py");
const DATA_SIZE: &str = include_str!("probes/data_size.py");
const EMPTY_PG: &str = include_str!("probes/empty_pg.py");

#[derive(Clone, Default, Args)]
pub struct Update {
    /// Also verify and update the native CLI and its agent before the application cutover.
    #[arg(long)]
    pub all: bool,
    #[command(flatten)]
    pub release: ReleaseArgs,
    #[arg(long, value_enum, default_value = "stable")]
    pub channel: Channel,
    #[arg(long)]
    pub dry_run: bool,
    #[arg(long)]
    pub yes: bool,
}

#[derive(Args)]
pub struct Restore {
    #[arg(long)]
    pub backup: String,
    #[arg(long)]
    pub postgres_target: Option<PathBuf>,
    #[arg(long)]
    pub apply: bool,
    #[arg(long)]
    pub yes: bool,
    #[arg(
        long,
        help = "In manual recovery, preserve failed data when a fresh backup is impossible"
    )]
    pub retain_unhealthy: bool,
}

pub fn terminal(phase: &str) -> bool {
    matches!(phase, "IDLE" | "SUCCEEDED" | "FAILED_SAFE")
}

pub fn pre_cutover(phase: &str) -> bool {
    matches!(phase, "CHECKING" | "PREFLIGHT" | "STAGED")
}

fn can_restart(phase: &str) -> bool {
    matches!(
        phase,
        "MAINTENANCE" | "BACKING_UP" | "BACKUP_VERIFIED" | "SWITCHING"
    )
}

pub fn phase(data: &Value) -> &str {
    data["phase"].as_str().unwrap_or("UNKNOWN")
}

pub fn assert_idle(instance: &Instance) -> Result<()> {
    if instance.bin.join(".cli-transaction").try_exists()? {
        return fail("CLI_RECOVERY_REQUIRED", 5);
    }
    crate::ingress::assert_idle(instance)?;
    if !terminal(phase(&journal(instance)?)) {
        return Err(Error::with_message(
            "TRANSACTION_ACTIVE",
            5,
            "Inspect banira status and use banira resume before another operation",
        ));
    }
    Ok(())
}

fn config_digest(instance: &Instance) -> Result<String> {
    let mut hash = Sha256::new();
    for name in [
        ".env",
        ".env.app",
        "instance.json",
        "compose.host.yaml",
        "compose.storage.yaml",
        "compose.agent.yaml",
        "compose.Caddyfile",
        "ca.pem",
    ] {
        hash.update(name.as_bytes());
        hash.update([0]);
        let path = instance.config.join(name);
        if path.is_file() {
            hash.update(sha256_bytes(File::open(path)?)?);
        }
    }
    // Keep the digest of pre-ingress instances and their in-flight journals unchanged.
    if crate::ingress::Ingress::load(instance)?.is_some() {
        let name = crate::ingress::FILE;
        hash.update(name.as_bytes());
        hash.update([0]);
        hash.update(sha256_bytes(File::open(instance.config.join(name))?)?);
        if let Some(generation) = crate::tls::generation(instance)? {
            hash.update(b"tls/current\0");
            hash.update(generation.as_bytes());
        }
    }
    Ok(digest_hex(&hash.finalize()))
}

struct Transaction<'a> {
    instance: &'a Instance,
    record: Value,
    dry_run: bool,
}

impl<'a> Transaction<'a> {
    fn new(
        instance: &'a Instance,
        old: &Release,
        kind: &str,
        request: Option<&str>,
        dry_run: bool,
    ) -> Result<Self> {
        let identity = request.map(str::to_string).map_or_else(|| random(16), Ok)?;
        if !hex(&identity, 32) {
            return fail("INVALID_REQUEST_ID", 3);
        }
        let mut result = Self {
            instance,
            dry_run,
            record: json!({
                "schemaVersion":1,"operationId":identity,"kind":kind,"startedAt":now(),"oldVersion":old.version,
                "oldDigest":old.digest,"oldSchema":old.schema,"configSha256":config_digest(instance)?,"writesOpened":false
            }),
        };
        if let Some(image) = &old.dns_image {
            result.record["oldIngressDigest"] = json!(image.digest);
        }
        Ok(result)
    }

    fn enter(&mut self, next: &str, details: Value) -> Result<()> {
        if let Some(fields) = details.as_object() {
            for (key, value) in fields {
                self.record[key] = value.clone();
            }
        }
        self.record["phase"] = json!(next);
        self.record["updatedAt"] = json!(now());
        if terminal(next) || next == "RECOVERY_REQUIRED" {
            self.record["completedAt"] = self.record["updatedAt"].clone();
        }
        if !self.dry_run {
            let id = self.record["operationId"]
                .as_str()
                .filter(|id| hex(id, 32))
                .ok_or_else(|| Error::new("INVALID_TRANSACTION", 5))?;
            write_json(&self.instance.journal, &self.record)?;
            write_json(
                &self.instance.history.join(format!("{id}.json")),
                &self.record,
            )?;
        }
        Ok(())
    }
}

pub(crate) fn gate(instance: &Instance, closed: bool) -> Result<()> {
    let maintenance = instance.config.join("maintenance");
    let flag = maintenance.join("enabled");
    if closed {
        return atomic(&flag, b"maintenance\n", 0o600);
    }
    if flag.exists() {
        fs::remove_file(flag)?;
        sync_dir(&maintenance)?;
    }
    Ok(())
}

pub(crate) fn teaching_window(docker: &Docker<'_>, release: &Release, stopped: bool) -> Result<()> {
    let state = docker.app(release, GUARDS, stopped, Compose::default())?;
    if ["classroom", "deadline", "jobs"]
        .into_iter()
        .any(|test| state[test] != false)
    {
        return Err(Error::with_message(
            "TEACHING_WINDOW",
            3,
            "An active classroom, imminent deadline or pending work blocks maintenance",
        ));
    }
    Ok(())
}

fn stop_writes(docker: &Docker<'_>, release: &Release) -> Result<()> {
    gate(docker.instance, true)?;
    docker.call(release, &["stop", "--timeout", "70", "app"], 100)?;
    docker.call(release, &["stop", "worker", "resources"], 200)?;
    if docker.services(release)?.iter().any(|item| {
        item["State"] == "running"
            && item["Service"]
                .as_str()
                .is_some_and(|name| SERVICES[..3].contains(&name))
    }) {
        return fail("SERVICES_STILL_RUNNING", 4);
    }
    Ok(())
}

pub(crate) fn verify(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
) -> Result<BTreeMap<String, Value>> {
    let actual = probe(docker, release)?;
    if (actual["version"] != release.version
        && !(release.mode == "legacy" && actual["version"].is_null()))
        || actual["schema"] != json!(release.schema)
    {
        return fail("RUNTIME_IDENTITY_MISMATCH", 4);
    }
    if actual["database"] != settings.layout.database
        || actual["postgresMajor"] != json!(settings.postgres_major)
        || actual["matchingClient"] != true
        || actual["sandbox"] != true
    {
        return fail("RUNTIME_COMPATIBILITY", 4);
    }
    let entries: BTreeMap<_, _> = docker
        .services(release)?
        .into_iter()
        .filter_map(|item| {
            item["Service"]
                .as_str()
                .map(str::to_string)
                .map(|name| (name, item))
        })
        .collect();
    let expected = crate::external::services(docker.instance)?;
    if entries.len() != expected.len()
        || expected.iter().any(|name| {
            entries.get(*name).is_none_or(|item| {
                item["State"] != "running" || (*name != "caddy" && item["Health"] != "healthy")
            })
        })
    {
        return fail("SERVICES_UNHEALTHY", 4);
    }
    if release.mode == "image"
        && expected
            .iter()
            .filter(|name| **name != "caddy")
            .any(|name| entries[*name]["Image"] != docker.image(release))
    {
        return fail("RUNTIME_DIGEST_MISMATCH", 4);
    }
    verify_running_images(docker, release)?;
    docker.call(
        release,
        &["exec", "-T", "app", MANAGE[0], MANAGE[1], "check-data"],
        900,
    )?;
    let recent = worker(docker, release)?;
    let heartbeat = recent["lastHeartbeatAt"]
        .as_str()
        .and_then(|stamp| stamp.parse::<Timestamp>().ok())
        .ok_or_else(|| Error::new("WORKER_HEARTBEAT", 4))?;
    let id_raw = docker.call(release, &["ps", "-q", "worker"], 30)?;
    let id = String::from_utf8_lossy(&id_raw);
    if !conform(id.trim(), r"^[0-9a-f]{12,64}$", 64) {
        return fail("WORKER_HEARTBEAT", 4);
    }
    let started = docker
        .text(&["inspect", "--format", "{{.State.StartedAt}}", id.trim()])?
        .parse::<Timestamp>()
        .map_err(|_| Error::new("WORKER_HEARTBEAT", 4))?;
    if heartbeat < started - SignedDuration::from_secs(1)
        || !(0..=180).contains(&Timestamp::now().duration_since(heartbeat).as_secs())
    {
        return fail("WORKER_HEARTBEAT", 4);
    }
    tls_check(docker.instance, &settings.layout.origins)?;
    Ok(entries)
}

fn finish(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    transaction: &mut Transaction<'_>,
) -> Result<()> {
    let services = verify(docker, release, settings)?;
    docker.instance.switch(&release.version)?;
    transaction.enter(
        "VERIFYING",
        json!({"services":services,"writesOpened":true}),
    )?;
    gate(docker.instance, false)?;
    transaction.enter("SUCCEEDED", json!({"errorCode":null}))?;
    reconcile_operations(docker, release, settings);
    Ok(())
}

fn reconcile_operations(docker: &Docker<'_>, release: &Release, settings: &Settings) {
    if let Err(error) = crate::ops::reconcile(docker, release, settings, None) {
        eprintln!("{}", error.code);
    }
}

fn failure(
    docker: &Docker<'_>,
    old: &Release,
    settings: &Settings,
    transaction: &mut Transaction<'_>,
    code: &str,
) -> Result<()> {
    let phase = phase(&transaction.record);
    if pre_cutover(phase) {
        return transaction.enter("FAILED_SAFE", json!({"errorCode":code}));
    }
    if can_restart(phase) && transaction.record["kind"] == "update" {
        let recover = || -> Result<()> {
            if docker.app(old, PROBE, true, Compose::default())?["schema"] != json!(old.schema) {
                return fail("SCHEMA_CHANGED", 5);
            }
            start(docker, old)?;
            verify(docker, old, settings)?;
            docker.instance.switch(&old.version)?;
            gate(docker.instance, false)
        };
        if recover().is_ok() {
            transaction.enter("FAILED_SAFE", json!({"errorCode":code}))?;
            reconcile_operations(docker, old, settings);
            return Ok(());
        }
    }
    transaction.enter("RECOVERY_REQUIRED", json!({"errorCode":code}))
}

#[derive(Default)]
pub struct Approval<'a> {
    pub id: Option<&'a str>,
    pub approved_digest: Option<Option<&'a str>>,
    pub archive: Option<&'a str>,
    pub ingress_digest: Option<&'a str>,
    pub before_stop: Option<&'a mut dyn FnMut() -> Result<()>>,
}

pub fn update(
    docker: &Docker<'_>,
    old: &Release,
    settings: &Settings,
    options: &Update,
    must_attest: bool,
    mut approval: Approval<'_>,
) -> Result<(Value, u8)> {
    let instance = docker.instance;
    let proxy = crate::bundle::instance_proxy(instance)?;
    let args =
        crate::bundle::cached_args(instance, &options.release, settings.postgres_major, proxy)?;
    args.verify()?;
    assert_idle(instance)?;
    let mut transaction = Transaction::new(instance, old, "update", approval.id, options.dry_run)?;
    transaction.enter("CHECKING", Value::Null)?;
    let result = (|| {
        let source = Source::new(instance, must_attest || settings.require_attestation)?;
        let manifest =
            source
                .manifest(&args, options.channel)
                .map_err(|error| match error.code {
                    "UPDATE_SOURCE_UNAVAILABLE" => Error::new(error.code, 4),
                    "PREFLIGHT_OR_IO" => Error::new("UPDATE_VERIFICATION_FAILED", 4),
                    _ => error,
                })?;
        let new_version = tag(&manifest.version)?;
        let old_version = tag(&old.version)?;
        if options.all && approval.id.is_some() {
            return fail("HOST_UPDATE_ONLY", 3);
        }
        if new_version == old_version {
            if options.all {
                if old.digest.as_ref().is_some_and(|d| {
                    old.variant
                        .as_deref()
                        .and_then(|v| manifest.image(v))
                        .is_none_or(|im| &im.digest != d)
                }) || old
                    .archive_digest
                    .as_ref()
                    .is_some_and(|d| d.trim_start_matches("sha256:") != manifest.archive.sha256)
                {
                    return fail("PUBLISHED_DIGEST_CHANGED", 3);
                }
                let arch = docker.preflight(Some(&manifest))?;
                transaction.enter("STAGED",json!({"application":"CURRENT","cliPhase":"VERIFYING","targetVersion":manifest.version}))?;
                let cli = crate::agent::coordinated(
                    instance,
                    settings,
                    &source,
                    &manifest,
                    &args,
                    &arch,
                    options.dry_run,
                )?;
                let status = if cli["available"] == true { 0 } else { 2 };
                transaction.enter(
                    if options.dry_run {
                        "PREFLIGHT"
                    } else {
                        "SUCCEEDED"
                    },
                    json!({"cli":cli,"cliPhase":if options.dry_run{"PREVIEW"}else{"VERIFIED"}}),
                )?;
                return Ok((transaction.record.clone(), status));
            }
            transaction.enter("FAILED_SAFE", json!({"errorCode":"ALREADY_CURRENT"}))?;
            return Ok((
                json!({"phase":"IDLE","current":old.version,"available":false}),
                2,
            ));
        }
        if new_version < old_version
            || new_version.major != old_version.major
            || old_version < tag(&manifest.upgrade.minimum_version)?
            || manifest.upgrade.manual_migration
        {
            return fail("UNSUPPORTED_UPGRADE", 3);
        }
        transaction.enter("PREFLIGHT", Value::Null)?;
        let arch = docker.preflight(Some(&manifest))?;
        let mut release = identity(
            &manifest,
            &arch,
            settings.postgres_major,
            options.release.local_build,
        )?;
        if old.dns_image.is_some() {
            release.dns_image = Some(crate::dns::source_image(
                instance, &manifest, &source, &args,
            )?);
        }
        if let Some(image) = &release.dns_image {
            if approval.id.is_some() && approval.ingress_digest != Some(&image.digest) {
                return fail("APPROVED_INGRESS_DIGEST_CHANGED", 3);
            }
            transaction.record["targetIngressDigest"] = json!(image.digest);
        }
        if approval
            .approved_digest
            .is_some_and(|value| value != release.digest.as_deref())
        {
            return fail("APPROVED_DIGEST_CHANGED", 3);
        }
        if approval
            .archive
            .is_some_and(|value| Some(value) != release.archive_digest.as_deref())
        {
            return fail("APPROVED_ARCHIVE_CHANGED", 3);
        }
        transaction.enter("PREFLIGHT", json!({"targetVersion":release.version,"targetDigest":release.digest,"targetSchema":release.schema}))?;
        let data = docker.app(old, DATA_SIZE, false, Compose::default())?;
        let bytes = data["bytes"]
            .as_u64()
            .ok_or_else(|| Error::new("DATA_SIZE_UNAVAILABLE", 3))?;
        docker.space(
            (1024u64.pow(3) + 2 * manifest.archive.size).saturating_add(bytes.saturating_mul(3)),
        )?;
        if inspect(docker, old, Compose::default())? != settings.layout {
            return fail("INSTALLED_CONFIG_CHANGED", 3);
        }
        let volumes = docker.volumes()?;
        if settings
            .layout
            .volumes
            .values()
            .any(|name| !volumes.contains(name))
        {
            return fail("VOLUME_MISSING", 3);
        }
        let services = verify(docker, old, settings)?;
        teaching_window(docker, old, false)?;
        crate::bundle::attach_images(
            docker,
            &manifest,
            &mut release,
            &args,
            &arch,
            &source,
            proxy,
        )?;
        if !options.dry_run {
            prepare_gate(instance)?;
        }
        let layout = stage(docker, &manifest, &release, &source, &args)?;
        if layout != settings.layout {
            return fail("NEW_CONFIG_INCOMPATIBLE", 3);
        }
        if options.dry_run {
            let mut preview = json!({"phase":"PREFLIGHT","dryRun":true,"current":old.version,"candidate":release.version,"digest":release.digest});
            if options.all {
                preview["cli"] = crate::agent::coordinated(
                    instance, settings, &source, &manifest, &args, &arch, true,
                )?;
            }
            return Ok((preview, 0));
        }
        prepare_images(
            docker,
            &release,
            settings.postgres_major,
            options.release.offline,
        )?;
        transaction.enter("STAGED", json!({"services":services}))?;
        if transaction.record["configSha256"] != config_digest(instance)? {
            return fail("CONFIG_CHANGED", 3);
        }
        teaching_window(docker, old, false)?;
        if options.all {
            transaction.enter("STAGED", json!({"cliPhase":"VERIFYING"}))?;
            let cli = crate::agent::coordinated(
                instance, settings, &source, &manifest, &args, &arch, false,
            )?;
            transaction.enter("STAGED", json!({"cli":cli,"cliPhase":"VERIFIED"}))?;
            teaching_window(docker, old, false)?;
            if transaction.record["configSha256"] != config_digest(instance)? {
                return fail("CONFIG_CHANGED", 3);
            }
        }
        if let Some(hook) = &mut approval.before_stop {
            hook()?;
        }
        transaction.enter("MAINTENANCE", Value::Null)?;
        crate::ops::suspension(instance, settings)?;
        stop_writes(docker, old)?;
        teaching_window(docker, old, true)?;
        transaction.enter("BACKING_UP", Value::Null)?;
        let saved = backup(
            docker,
            old,
            &settings.layout.database,
            Compose::default(),
            None,
        )?;
        transaction.enter(
            "BACKUP_VERIFIED",
            json!({"backupId":saved.id,"backupSha256":saved.sha256,"backupAt":saved.created_at}),
        )?;
        transaction.enter("SWITCHING", Value::Null)?;
        transaction.enter("MIGRATING", Value::Null)?;
        start(docker, &release)?;
        transaction.enter("VERIFYING", Value::Null)?;
        finish(docker, &release, settings, &mut transaction)?;
        Ok((transaction.record.clone(), 0))
    })();
    match result {
        Err(error) if !options.dry_run => {
            failure(docker, old, settings, &mut transaction, error.code)?;
            let status = if phase(&transaction.record) == "RECOVERY_REQUIRED" {
                5
            } else {
                error.exit
            };
            Ok((transaction.record, status))
        }
        other => other,
    }
}

pub fn resume(docker: &Docker<'_>, settings: &Settings) -> Result<(Value, u8)> {
    let instance = docker.instance;
    let mut transaction = Transaction {
        instance,
        record: journal(instance)?,
        dry_run: false,
    };
    let current = phase(&transaction.record);
    if terminal(current) {
        reconcile_operations(docker, &instance.release(None)?, settings);
        return Ok((transaction.record, 0));
    }
    if pre_cutover(current) || can_restart(current) {
        let old = instance.release(Some(
            transaction.record["oldVersion"]
                .as_str()
                .ok_or_else(|| Error::new("INVALID_TRANSACTION", 5))?,
        ))?;
        failure(docker, &old, settings, &mut transaction, "INTERRUPTED")?;
        let code = if phase(&transaction.record) == "RECOVERY_REQUIRED" {
            5
        } else {
            0
        };
        return Ok((transaction.record, code));
    }
    let attempt = (|| -> Result<()> {
        let version = transaction.record["targetVersion"]
            .as_str()
            .ok_or_else(|| Error::new("INVALID_TRANSACTION", 5))?;
        let release = instance.release(Some(version))?;
        if transaction.record["kind"] == "update"
            && transaction.record["targetIngressDigest"]
                != json!(release.dns_image.as_ref().map(|image| &image.digest))
        {
            return fail("INGRESS_IMAGE_CHANGED", 5);
        }
        let mut effective = settings.clone();
        if transaction.record["kind"] == "restore" {
            let layout = inspect(docker, &release, Compose::default())?;
            if transaction.record["targetVolume"] != layout.volumes["data"] {
                return fail("RESTORE_NOT_SWITCHED", 5);
            }
            verify(
                docker,
                &release,
                &Settings {
                    layout: layout.clone(),
                    ..settings.clone()
                },
            )?;
            effective.layout = layout;
            write_json(&instance.config.join("instance.json"), &effective)?;
        } else if transaction.record["configSha256"] != config_digest(instance)? {
            return fail("CONFIG_CHANGED", 5);
        }
        // Reconciliation only verifies an already-running stack. It never starts a migration.
        finish(docker, &release, &effective, &mut transaction)
    })();
    if attempt.is_err() {
        transaction.enter(
            "RECOVERY_REQUIRED",
            json!({"errorCode":"INTERRUPTED_OR_UNVERIFIED"}),
        )?;
        return Ok((transaction.record, 5));
    }
    Ok((transaction.record, 0))
}

fn postgres_target(args: &Restore, database: &str) -> Result<Option<String>> {
    if database != "postgresql" {
        if args.postgres_target.is_some() {
            return fail("DATABASE_VARIANT", 3);
        }
        return Ok(None);
    }
    let file = args
        .postgres_target
        .as_ref()
        .ok_or_else(|| Error::new("POSTGRES_TARGET_REQUIRED", 3))?;
    if fs::symlink_metadata(file)?.mode() & 0o077 != 0 {
        return fail("POSTGRES_TARGET_REQUIRED", 3);
    }
    let value = String::from_utf8(secure_file(file, 8192, None)?)
        .map_err(|_| Error::new("INVALID_POSTGRES_TARGET", 3))?;
    let value = value.trim();
    let url = reqwest::Url::parse(value).map_err(|_| Error::new("INVALID_POSTGRES_TARGET", 3))?;
    if !matches!(
        url.scheme(),
        "postgresql" | "postgres" | "postgresql+psycopg"
    ) || url.host_str().is_none()
        || matches!(url.path(), "" | "/")
        || value.chars().any(char::is_whitespace)
    {
        return fail("INVALID_POSTGRES_TARGET", 3);
    }
    Ok(Some(value.into()))
}

fn storage_layer(volume: &str, pg: Option<&str>) -> Value {
    let mut layer = json!({"volumes":{"data":{"name":volume}}});
    if let Some(pg) = pg {
        let environment = json!({"environment":{"BANIRA_DATABASE_URL":pg.replace('$',"$$")}});
        layer["services"] = json!({"app":environment,"worker":environment});
    }
    layer
}

pub fn restore(
    docker: &Docker<'_>,
    old: &Release,
    settings: &Settings,
    args: &Restore,
) -> Result<(Value, u8)> {
    let instance = docker.instance;
    crate::ingress::assert_idle(instance)?;
    let previous = journal(instance)?;
    if !terminal(phase(&previous)) && phase(&previous) != "RECOVERY_REQUIRED" {
        return fail("TRANSACTION_ACTIVE", 5);
    }
    if !conform(&args.backup, BACKUP_ID, 30) {
        return fail("INVALID_BACKUP_ID", 3);
    }
    let saved: Backup = read_json(&instance.backups.join(format!("{}.json", args.backup)))?;
    let path = instance.backups.join(format!("{}.zip", args.backup));
    if path.is_symlink()
        || saved.id != args.backup
        || saved.database != settings.layout.database
        || saved.size != path.metadata()?.len()
        || saved.sha256 != sha256(File::open(&path)?)?
    {
        return fail("BACKUP_IDENTITY_MISMATCH", 3);
    }
    verify_backup(&path, &saved.database)?;
    let target = instance.release(Some(&saved.version))?;
    if target.schema != saved.schema || target.variant != old.variant {
        return fail("BACKUP_RELEASE_MISMATCH", 3);
    }
    if args.apply {
        match crate::bundle::instance_proxy(instance)? {
            crate::bundle::Proxy::External => crate::external::compatible(&target)?,
            crate::bundle::Proxy::Dns if target.dns_image.is_none() => {
                return fail("INGRESS_ROLLBACK_UNSUPPORTED", 3);
            }
            _ => (),
        }
    }
    let pg = postgres_target(args, &saved.database)?;
    docker.space((512 * 1024 * 1024).max(saved.size.saturating_mul(4)))?;
    let volume = format!("{}_recovery_{}", docker.project, random(8)?);
    let scratch = tempfile::tempdir_in(&instance.state)?;
    let layer = scratch.path().join("compose.restore.yaml");
    let storage = storage_layer(&volume, pg.as_deref());
    write_json(&layer, &storage)?;
    let files = Compose {
        extra: Some(&layer),
        restore_trial: true,
        ..Compose::default()
    };
    let mut preserved = false;
    let result = (|| {
        if pg.is_some() && docker.app(&target, EMPTY_PG, true, files)?["empty"] != true {
            return fail("POSTGRES_TARGET_NOT_EMPTY", 3);
        }
        docker.compose(&target, files, &["run","--pull","never","--rm","--no-deps","-T","app","/bin/sh","-ec",
            "umask 077; cat > /tmp/banira-restore.zip; python /opt/banira/scripts/manage.py restore --yes /tmp/banira-restore.zip >&2; python /opt/banira/scripts/manage.py check-data >&2"],
            Run {input:Some(&File::open(&path)?),seconds:3900,..Run::default()})?;
        let actual = docker.app(&target, PROBE, true, files)?;
        if actual["schema"] != json!(target.schema)
            || actual["database"] != settings.layout.database
        {
            return fail("RESTORE_SCHEMA_MISMATCH", 4);
        }
        let mut result = json!({"backupId":saved.id,"version":target.version,"schema":target.schema,
            "dataAfter":saved.created_at,"trialPassed":true,"applied":false});
        if !args.apply {
            result["postgresTrialRetained"] = json!(pg.is_some());
            return Ok((result, 0));
        }
        prepare_gate(instance)?;
        let mut transaction = Transaction::new(instance, old, "restore", None, false)?;
        let installed = instance.config.join("compose.storage.yaml");
        if installed.is_file() {
            crate::source::copy_private(
                &installed,
                &scratch.path().join("compose.storage.previous.yaml"),
            )?;
        }
        transaction.enter("MAINTENANCE",json!({"targetVersion":target.version,"targetDigest":target.digest,
            "targetVolume":volume,"preservedVolume":settings.layout.volumes["data"],"backupId":saved.id,
            "backupSha256":saved.sha256,"backupAt":saved.created_at}))?;
        let changed = (|| {
            crate::ops::suspension(instance, settings)?;
            stop_writes(docker, old)?;
            transaction.enter("BACKING_UP", Value::Null)?;
            if phase(&previous) != "RECOVERY_REQUIRED" || !args.retain_unhealthy {
                let before = backup(
                    docker,
                    old,
                    &settings.layout.database,
                    Compose::default(),
                    None,
                )?;
                transaction.enter("BACKUP_VERIFIED", json!({"beforeRestoreBackup":before.id}))?;
            }
            transaction.enter("SWITCHING", Value::Null)?;
            preserved = true;
            write_json(&installed, &storage)?;
            transaction.enter("MIGRATING", Value::Null)?;
            start(docker, &target)?;
            let layout = inspect(docker, &target, Compose::default())?;
            let effective = Settings {
                layout,
                ..settings.clone()
            };
            verify(docker, &target, &effective)?;
            write_json(&instance.config.join("instance.json"), &effective)?;
            finish(docker, &target, &effective, &mut transaction)?;
            Ok::<(), Error>(())
        })();
        if changed.is_err() {
            transaction.enter(
                "RECOVERY_REQUIRED",
                json!({"errorCode":"RESTORE_SWITCH_FAILED"}),
            )?;
            return Ok((transaction.record, 5));
        }
        result["applied"] = json!(true);
        transaction
            .record
            .as_object_mut()
            .unwrap()
            .append(result.as_object_mut().unwrap());
        Ok((transaction.record, 0))
    })();
    if preserved {
        let _kept = scratch.keep();
    } else if docker.volumes()?.contains(&volume) {
        docker.run(&["volume", "rm", &volume], Run::timeout(30))?;
    }
    result
}

#[cfg(test)]
mod journal_tests {
    use super::*;

    #[test]
    fn retains_pre_ingress_config_digest_with_multi_buffer_input() {
        let folder = tempfile::tempdir().unwrap();
        let instance = Instance::new(folder.path()).unwrap();
        instance.initialize().unwrap();
        fs::write(&instance.envfile, b"LEGACY=1\n").unwrap();
        fs::write(instance.config.join("ca.pem"), vec![b'a'; 150_013]).unwrap();
        // Independent SHA-256 vector: ordered names, NULs and raw file digests.
        assert_eq!(
            config_digest(&instance).unwrap(),
            "d2e7e74ea2b3fb8fd5b349dcf49f0d0c25470a8fd069285af7337c3e5e0bfc58"
        );
    }
}
