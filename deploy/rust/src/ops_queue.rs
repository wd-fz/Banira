//! Versioned Ops requests and host-only approvals.

use crate::host::{
    Compose, Docker, Error, Instance, Release, Result, Run, Settings, conform, fail, now,
    read_json, secure_file, write_json, write_json_mode,
};
use crate::manifest::{hex, sha256, strict_json, utc};
use crate::{operations, ops, ops_action, ops_monitor, transaction};
use jiff::{SignedDuration, Timestamp};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::fs::{self, File};
use std::path::{Path, PathBuf};

const LIMIT: usize = 8192;
const OUTSTANDING: usize = 64;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
pub(crate) enum Action {
    #[serde(rename = "status.refresh")]
    Status,
    #[serde(rename = "network.diagnose")]
    Network,
    #[serde(rename = "tls.diagnose")]
    Tls,
    #[serde(rename = "service.restart")]
    Restart,
    #[serde(rename = "backup.create")]
    Backup,
    #[serde(rename = "backup.verify")]
    VerifyBackup,
    #[serde(rename = "database.check")]
    CheckDatabase,
    #[serde(rename = "database.maintain")]
    MaintainDatabase,
    #[serde(rename = "jobs.retry")]
    RetryJob,
    #[serde(rename = "backup.restore-drill")]
    RestoreDrill,
    #[serde(rename = "backup.apply")]
    ApplyBackup,
    #[serde(rename = "backup.prune")]
    PruneBackup,
    #[serde(rename = "release.prefetch")]
    Prefetch,
    #[serde(rename = "release.preflight")]
    Preflight,
    #[serde(rename = "release.update")]
    Update,
    #[serde(rename = "tls.renew")]
    RenewTls,
}

impl Action {
    fn approval(self) -> bool {
        matches!(
            self,
            Self::Restart
                | Self::Backup
                | Self::MaintainDatabase
                | Self::RetryJob
                | Self::RestoreDrill
                | Self::ApplyBackup
                | Self::PruneBackup
                | Self::Update
                | Self::RenewTls
        )
    }
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(crate) struct Request {
    schema_version: u8,
    instance_id: String,
    request_id: String,
    actor_id: String,
    audit_id: String,
    created_at: String,
    expires_at: String,
    action: Action,
    params: Value,
}

#[derive(Clone, Copy, Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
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

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Empty {}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Restart {
    service: Service,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct BackupId {
    backup_id: String,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct JobId {
    job_id: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Maintenance {
    operation: MaintenanceKind,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
enum MaintenanceKind {
    Analyze,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Version {
    version: String,
}

enum Command {
    Sample,
    Restart(Service),
    Backup,
    VerifyBackup(String),
    Database(&'static str),
    RetryJob(String),
    Restore(String, bool),
    PruneBackup(String),
    Prefetch(String),
    Update(String, bool),
    RenewTls,
}

impl Request {
    fn parse(raw: &[u8], identity: &str, id: &str, time: Timestamp) -> Result<(Self, Command)> {
        let value = strict_json(raw)?;
        let request: Self =
            serde_json::from_value(value).map_err(|_| Error::new("INVALID_OPS_REQUEST", 3))?;
        if request.schema_version != 1
            || request.instance_id != identity
            || request.request_id != id
            || !hex(&request.actor_id, 32)
            || !hex(&request.audit_id, 32)
        {
            return fail("INVALID_OPS_REQUEST", 3);
        }
        let created = utc(&request.created_at)?;
        let expires = utc(&request.expires_at)?;
        if created > time + SignedDuration::from_secs(30)
            || expires <= created
            || expires > created + SignedDuration::from_hours(2)
        {
            return fail("INVALID_OPS_WINDOW", 3);
        }
        let command = request.command()?;
        Ok((request, command))
    }

    fn command(&self) -> Result<Command> {
        let params = self.params.clone();
        Ok(match self.action {
            Action::Status | Action::Network | Action::Tls => {
                serde_json::from_value::<Empty>(params)?;
                Command::Sample
            }
            Action::Restart => Command::Restart(serde_json::from_value::<Restart>(params)?.service),
            Action::Backup => {
                serde_json::from_value::<Empty>(params)?;
                Command::Backup
            }
            Action::VerifyBackup
            | Action::RestoreDrill
            | Action::ApplyBackup
            | Action::PruneBackup => {
                let id = serde_json::from_value::<BackupId>(params)?.backup_id;
                if !conform(&id, operations::BACKUP_ID, 30) {
                    return fail("INVALID_BACKUP_ID", 3);
                }
                match self.action {
                    Action::RestoreDrill => Command::Restore(id, false),
                    Action::ApplyBackup => Command::Restore(id, true),
                    Action::PruneBackup => Command::PruneBackup(id),
                    _ => Command::VerifyBackup(id),
                }
            }
            Action::CheckDatabase => {
                serde_json::from_value::<Empty>(params)?;
                Command::Database("check")
            }
            Action::MaintainDatabase => {
                match serde_json::from_value::<Maintenance>(params)?.operation {
                    MaintenanceKind::Analyze => Command::Database("analyze"),
                }
            }
            Action::RetryJob => {
                let id = serde_json::from_value::<JobId>(params)?.job_id;
                if !hex(&id, 32) {
                    return fail("OPS_INVALID_JOB_ID", 3);
                }
                Command::RetryJob(id)
            }
            Action::Prefetch | Action::Preflight | Action::Update => {
                let version = serde_json::from_value::<Version>(params)?.version;
                if !conform(&version, r"^v[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$", 23) {
                    return fail("OPS_STABLE_VERSION_REQUIRED", 3);
                }
                if self.action == Action::Prefetch {
                    Command::Prefetch(version)
                } else {
                    Command::Update(version, self.action == Action::Preflight)
                }
            }
            Action::RenewTls => {
                serde_json::from_value::<Empty>(params)?;
                Command::RenewTls
            }
        })
    }
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
enum Phase {
    PendingApproval,
    Approved,
    Scheduled,
    Running,
    Succeeded,
    FailedSafe,
    RecoveryRequired,
    Cancelled,
    Expired,
}

impl Phase {
    fn pending(self) -> bool {
        matches!(
            self,
            Self::PendingApproval | Self::Approved | Self::Scheduled
        )
    }
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Approval {
    schema_version: u8,
    request_id: String,
    request_digest: String,
    approved_at: String,
    expires_at: String,
    host_uid: u32,
    #[serde(default)]
    pinned: Value,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Record {
    request: Request,
    digest: String,
    phase: Phase,
    revision: u32,
    updated_at: String,
    approval: Option<Approval>,
    error_code: Option<String>,
    result: Value,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Cancellation {
    schema_version: u8,
    actor_id: String,
    request_id: String,
}

fn records(instance: &Instance) -> PathBuf {
    ops::directory(instance).join("ledger")
}

fn record(instance: &Instance, id: &str) -> Result<PathBuf> {
    if !hex(id, 32) {
        return fail("INVALID_OPS_REQUEST_ID", 3);
    }
    Ok(records(instance).join(format!("{id}.json")))
}

fn input(instance: &Instance, id: &str) -> PathBuf {
    ops::directory(instance)
        .join("requests")
        .join(format!("{id}.json"))
}

fn updated(instance: &Instance, item: &Record) -> Result<()> {
    write_json(&record(instance, &item.request.request_id)?, item)?;
    let safe = json!({
        "requestId":item.request.request_id,"actorId":item.request.actor_id,"auditId":item.request.audit_id,
        "action":item.request.action,"params":item.request.params,"state":item.phase,"revision":item.revision,
        "updatedAt":item.updated_at,"expiresAt":item.request.expires_at,"errorCode":item.error_code,"result":item.result,
    });
    write_json_mode(
        &ops::directory(instance)
            .join("status")
            .join(format!("request-{}.json", item.request.request_id)),
        &safe,
        0o644,
    )
}

fn change(instance: &Instance, item: &mut Record, phase: Phase, code: Option<&str>) -> Result<()> {
    item.phase = phase;
    item.revision = item.revision.saturating_add(1);
    item.updated_at = now();
    item.error_code = code.map(str::to_string);
    updated(instance, item)
}

fn list(instance: &Instance) -> Result<Vec<Record>> {
    let mut all = Vec::new();
    let dir = records(instance);
    if !dir.is_dir() {
        return Ok(all);
    }
    for entry in fs::read_dir(dir)? {
        let entry = entry?;
        let path = entry.path();
        if path.extension().is_some_and(|ext| ext == "json")
            && path
                .file_stem()
                .and_then(|id| id.to_str())
                .is_some_and(|id| hex(id, 32))
        {
            all.push(read_json(&path)?);
        }
    }
    Ok(all)
}

pub(crate) fn audit(instance: &Instance) -> Result<Vec<Value>> {
    let mut records = list(instance)?;
    records.sort_by(|left, right| right.updated_at.cmp(&left.updated_at));
    Ok(records.into_iter().take(4000).map(|item| {
        json!({"request":item.request,"digest":item.digest,"state":item.phase,"revision":item.revision,
            "updatedAt":item.updated_at,"errorCode":item.error_code,
            "approval":item.approval.map(|approval| json!({
                "requestDigest":approval.request_digest,"approvedAt":approval.approved_at,
                "expiresAt":approval.expires_at,"hostUid":approval.host_uid,
            }))})
    }).collect())
}

fn uid_from_map(contents: &str, container_uid: u32) -> Option<u32> {
    contents.lines().find_map(|line| {
        let mut fields = line.split_whitespace().map(str::parse::<u32>);
        let inner = fields.next()?.ok()?;
        let outer = fields.next()?.ok()?;
        let count = fields.next()?.ok()?;
        let offset = container_uid.checked_sub(inner)?;
        (offset < count)
            .then(|| outer.checked_add(offset))
            .flatten()
    })
}

fn requester_uid(docker: &Docker<'_>, settings: &Settings) -> Result<u32> {
    let project = format!(
        "label=com.docker.compose.project={}",
        ops::project(settings)
    );
    let ids = docker.text(&[
        "ps",
        "--filter",
        &project,
        "--filter",
        "label=com.docker.compose.service=ops",
        "--format",
        "{{.ID}}",
    ])?;
    let mut rows = ids.lines();
    let id = rows
        .next()
        .filter(|value| hex(value, 12))
        .ok_or_else(|| Error::new("OPS_QUEUE_IDENTITY_UNAVAILABLE", 3))?;
    if rows.next().is_some() {
        return fail("OPS_QUEUE_IDENTITY_UNAVAILABLE", 3);
    }
    let pid = docker
        .text(&["inspect", "--format", "{{.State.Pid}}", id])?
        .trim()
        .parse::<u32>()
        .map_err(|_| Error::new("OPS_QUEUE_IDENTITY_UNAVAILABLE", 3))?;
    let map = fs::read_to_string(format!("/proc/{pid}/uid_map"))?;
    uid_from_map(&map, 10003).ok_or_else(|| Error::new("OPS_QUEUE_IDENTITY_UNAVAILABLE", 3))
}

fn ingest(
    instance: &Instance,
    settings: &Settings,
    inbox: &Path,
    owner: u32,
    all: &mut Vec<Record>,
) -> Result<()> {
    let time = Timestamp::now();
    let mut count = all.iter().filter(|item| item.phase.pending()).count();
    for entry in fs::read_dir(inbox)?.take(OUTSTANDING * 4) {
        let file = entry?.path();
        let Some(id) = file
            .file_stem()
            .and_then(|value| value.to_str())
            .filter(|id| hex(id, 32))
        else {
            continue;
        };
        if file.extension().is_none_or(|ext| ext != "json")
            || all.iter().any(|item| item.request.request_id == id)
            || count >= OUTSTANDING
        {
            continue;
        }
        let Ok(raw) = secure_file(&file, LIMIT, Some(owner)) else {
            continue;
        };
        let Ok((request, _)) = Request::parse(&raw, &settings.instance_id, id, time) else {
            continue;
        };
        let authorized = ops::can_request(instance, settings, &request.actor_id)?;
        let (phase, reason) = if !authorized {
            (Phase::FailedSafe, Some("OPS_ROLE_REQUIRED"))
        } else if utc(&request.expires_at)? <= time {
            (Phase::Expired, Some("OPS_REQUEST_EXPIRED"))
        } else if request.action.approval() {
            (Phase::PendingApproval, None)
        } else {
            (Phase::Scheduled, None)
        };
        let item = Record {
            request,
            digest: sha256(raw.as_slice())?,
            phase,
            revision: 1,
            updated_at: now(),
            approval: None,
            error_code: reason.map(str::to_string),
            result: Value::Null,
        };
        updated(instance, &item)?;
        count += usize::from(phase.pending());
        all.push(item);
    }
    Ok(())
}

fn received_digest(instance: &Instance, id: &str, owner: u32) -> Result<String> {
    Ok(sha256(
        secure_file(&input(instance, id), LIMIT, Some(owner))?.as_slice(),
    )?)
}

fn cancelled(instance: &Instance, request: &Request, owner: u32) -> bool {
    let path = ops::directory(instance)
        .join("requests")
        .join(format!("{}.cancel", request.request_id));
    secure_file(&path, LIMIT, Some(owner))
        .ok()
        .and_then(|data| strict_json(&data).ok())
        .and_then(|value| serde_json::from_value::<Cancellation>(value).ok())
        .is_some_and(|item| {
            item.schema_version == 1
                && item.actor_id == request.actor_id
                && item.request_id == request.request_id
        })
}

pub(crate) fn approve(docker: &Docker<'_>, settings: &Settings, id: &str) -> Result<Value> {
    let instance = docker.instance;
    let mut item: Record = read_json(&record(instance, id)?)?;
    let time = Timestamp::now();
    if item.phase != Phase::PendingApproval
        || utc(&item.request.expires_at)? <= time
        || received_digest(instance, id, requester_uid(docker, settings)?)? != item.digest
        || !ops::can_request(instance, settings, &item.request.actor_id)?
    {
        return fail("OPS_APPROVAL_CONFLICT", 3);
    }
    let pinned = match item.request.command()? {
        Command::Restore(id, _) | Command::PruneBackup(id) => json!({
            "backup":ops_action::backup_identity(docker, settings, &id)?.sha256,
        }),
        Command::Update(version, false) => ops_action::pin_release(docker, settings, &version)?,
        Command::RenewTls => ops_action::tls_material(docker)?,
        _ => Value::Null,
    };
    item.approval = Some(Approval {
        schema_version: 1,
        request_id: id.to_string(),
        request_digest: item.digest.clone(),
        approved_at: now(),
        expires_at: utc(&item.request.expires_at)?
            .min(time + SignedDuration::from_secs(300))
            .strftime("%Y-%m-%dT%H:%M:%SZ")
            .to_string(),
        host_uid: unsafe { libc::geteuid() },
        pinned,
    });
    change(instance, &mut item, Phase::Approved, None)?;
    Ok(json!({"requestId":id,"state":item.phase,"digest":item.digest}))
}

pub fn preview(instance: &Instance, id: &str) -> Result<Value> {
    let item: Record = read_json(&record(instance, id)?)?;
    let impact = match item.request.action {
        Action::ApplyBackup => {
            "The restored backup replaces active teaching data. Changes made after the backup stay in the preserved prior storage."
        }
        Action::PruneBackup => {
            "The named, verified backup is permanently removed when the host protection policy permits it."
        }
        Action::Update => {
            "A verified release is staged and applied with the existing backup and recovery transaction."
        }
        Action::MaintainDatabase => {
            "Run the database engine's fixed ANALYZE command during a safe teaching window."
        }
        _ => "Run the named action against the recorded instance and parameters.",
    };
    Ok(
        json!({"request":item.request,"state":item.phase,"requestDigest":item.digest,"impact":impact}),
    )
}

pub(crate) fn reject(instance: &Instance, id: &str) -> Result<Value> {
    let mut item: Record = read_json(&record(instance, id)?)?;
    if !item.phase.pending() {
        return fail("OPS_APPROVAL_CONFLICT", 3);
    }
    change(
        instance,
        &mut item,
        Phase::FailedSafe,
        Some("OPS_HOST_REJECTED"),
    )?;
    Ok(json!({"requestId":id,"state":item.phase}))
}

fn execute(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    command: Command,
    item: &Record,
    guard: &File,
) -> Result<Value> {
    match command {
        Command::Sample => {
            let status = operations::status(docker, release, settings)?;
            ops_monitor::publish(docker, settings, &status, true)?;
            Ok(json!({"sampledAt":now()}))
        }
        Command::Restart(service) => {
            transaction::teaching_window(docker, release, false)?;
            if !crate::external::services(docker.instance)?.contains(&service.name()) {
                return fail("OPS_SERVICE_UNAVAILABLE", 3);
            }
            docker.compose(
                release,
                Compose::default(),
                &["restart", service.name()],
                Run {
                    project_lock: Some(guard),
                    ..Run::timeout(180)
                },
            )?;
            crate::tls::wait_for_origins(docker.instance, &settings.layout.origins, 35)?;
            Ok(json!({"service":service.name()}))
        }
        Command::Backup => {
            transaction::teaching_window(docker, release, false)?;
            let backup = operations::backup(
                docker,
                release,
                &settings.layout.database,
                Compose::default(),
                None,
            )?;
            Ok(json!({"backupId":backup.id,"size":backup.size,"sha256":backup.sha256}))
        }
        Command::VerifyBackup(id) => {
            ops_action::backup_identity(docker, settings, &id)?;
            Ok(json!({"backupId":id,"verified":true}))
        }
        Command::Database(operation) => {
            if operation == "analyze" {
                transaction::teaching_window(docker, release, false)?;
            }
            ops_action::command(docker, release, "ops-database", &[operation])
        }
        Command::RetryJob(id) => {
            transaction::teaching_window(docker, release, false)?;
            ops_action::command(docker, release, "ops-jobs", &["retry", &id])
        }
        Command::Restore(id, apply) => {
            transaction::teaching_window(docker, release, false)?;
            ops_action::restore(
                docker,
                release,
                settings,
                &id,
                apply,
                approved_value(item, "backup")?,
            )
        }
        Command::PruneBackup(id) => {
            transaction::teaching_window(docker, release, false)?;
            ops_action::prune(docker, settings, &id, approved_value(item, "backup")?)
        }
        Command::Prefetch(version) => ops_action::prefetch(docker, settings, &version),
        Command::Update(version, dry_run) => ops_action::update(
            docker,
            release,
            settings,
            &item.request.request_id,
            &version,
            dry_run,
            item.approval
                .as_ref()
                .map_or(&Value::Null, |approval| &approval.pinned),
        ),
        Command::RenewTls => {
            transaction::teaching_window(docker, release, false)?;
            ops_action::renew(
                docker,
                release,
                settings,
                &item
                    .approval
                    .as_ref()
                    .ok_or_else(|| Error::new("OPS_APPROVAL_REQUIRED", 3))?
                    .pinned,
            )
        }
    }
}

fn approved_value<'a>(item: &'a Record, field: &str) -> Result<&'a str> {
    item.approval
        .as_ref()
        .and_then(|approval| approval.pinned[field].as_str())
        .ok_or_else(|| Error::new("OPS_APPROVAL_REQUIRED", 3))
}

pub(crate) fn disable(instance: &Instance) -> Result<()> {
    for mut item in list(instance)? {
        if item.phase.pending() {
            change(instance, &mut item, Phase::Cancelled, Some("OPS_DISABLED"))?;
        } else if item.phase == Phase::Running {
            change(
                instance,
                &mut item,
                Phase::RecoveryRequired,
                Some("OPS_INTERRUPTED"),
            )?;
        }
    }
    Ok(())
}

pub(crate) fn tick(
    docker: &Docker<'_>,
    release: &Release,
    settings: &Settings,
    guard: &File,
) -> Result<()> {
    let instance = docker.instance;
    if !ops::enabled(instance, settings)? {
        return Ok(());
    }
    let inbox = ops::directory(instance).join("requests");
    if !inbox.is_dir() || fs::read_dir(&inbox)?.next().is_none() {
        return Ok(());
    }
    let mut all = list(instance)?;
    let owner = requester_uid(docker, settings)?;
    ingest(instance, settings, &inbox, owner, &mut all)?;
    let mut executed = false;
    for item in &mut all {
        let id = item.request.request_id.clone();
        let time = Timestamp::now();
        if item.phase == Phase::Running {
            change(
                instance,
                item,
                Phase::RecoveryRequired,
                Some("OPS_INTERRUPTED"),
            )?;
        }
        if item.phase.pending() {
            if cancelled(instance, &item.request, owner) {
                change(instance, item, Phase::Cancelled, None)?;
            } else if utc(&item.request.expires_at)? <= time {
                change(instance, item, Phase::Expired, Some("OPS_REQUEST_EXPIRED"))?;
            } else if !ops::can_request(instance, settings, &item.request.actor_id)?
                || !received_digest(instance, &id, owner).is_ok_and(|digest| digest == item.digest)
            {
                change(
                    instance,
                    item,
                    Phase::FailedSafe,
                    Some("OPS_REQUEST_CHANGED"),
                )?;
            } else if matches!(item.phase, Phase::Scheduled | Phase::Approved) && !executed {
                if item.request.action.approval()
                    && !item.approval.as_ref().is_some_and(|approval| {
                        approval.schema_version == 1
                            && approval.request_id == id
                            && approval.request_digest == item.digest
                            && utc(&approval.expires_at).is_ok_and(|expires| expires > time)
                    })
                {
                    change(instance, item, Phase::Expired, Some("OPS_APPROVAL_EXPIRED"))?;
                } else if transaction::assert_idle(instance).is_ok()
                    && !crate::ingress::pending(instance)?
                {
                    executed = true;
                    let command = item.request.command()?;
                    change(instance, item, Phase::Running, None)?;
                    match execute(docker, release, settings, command, item, guard) {
                        Ok(data) => {
                            item.result = data;
                            change(instance, item, Phase::Succeeded, None)?;
                        }
                        Err(error) => {
                            let phase = if matches!(
                                item.request.action,
                                Action::Restart
                                    | Action::ApplyBackup
                                    | Action::Update
                                    | Action::RenewTls
                            ) && error.exit != 3
                            {
                                Phase::RecoveryRequired
                            } else {
                                Phase::FailedSafe
                            };
                            change(instance, item, phase, Some(error.code))?;
                        }
                    }
                }
            }
        }
        if !item.phase.pending() && item.phase != Phase::Running {
            for path in [input(instance, &id), inbox.join(format!("{id}.cancel"))] {
                if path.is_file() {
                    let _ = fs::remove_file(path);
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn maps_rootful_and_rootless_operations_identity() {
        assert_eq!(uid_from_map("0 0 4294967295", 10003), Some(10003));
        assert_eq!(
            uid_from_map("0 1000 1\n1 100000 65536", 10003),
            Some(110002)
        );
        assert_eq!(uid_from_map("0 1000 1", 10003), None);
    }

    #[test]
    fn strictly_admits_versioned_requests() {
        let id = "b".repeat(32);
        let identity = "a".repeat(32);
        let time = Timestamp::now();
        let mut request = json!({
            "schemaVersion":1,"instanceId":identity,"requestId":id,"actorId":"c".repeat(32),"auditId":"d".repeat(32),
            "createdAt":time.strftime("%Y-%m-%dT%H:%M:%SZ").to_string(),
            "expiresAt":(time + SignedDuration::from_secs(300)).strftime("%Y-%m-%dT%H:%M:%SZ").to_string(),
            "action":"service.restart","params":{"service":"worker"}
        });
        assert!(
            Request::parse(&serde_json::to_vec(&request).unwrap(), &identity, &id, time).is_ok()
        );
        request["params"]["argv"] = json!(["other"]);
        assert!(
            Request::parse(&serde_json::to_vec(&request).unwrap(), &identity, &id, time).is_err()
        );
        assert!(
            Request::parse(
                br#"{"schemaVersion":1,"schemaVersion":1}"#,
                &identity,
                &id,
                time
            )
            .is_err()
        );
    }
}
