//! Bounded, allowlisted observations published by the host agent.

use crate::host::{Docker, Instance, Result, Settings, read_json, secure_file, write_json_mode};
use crate::manifest::{sha256, utc};
use crate::{ingress, operations, ops, ops_action, tls};
use jiff::{SignedDuration, Timestamp};
use rustls::pki_types::{CertificateDer, pem::PemObject};
use serde_json::{Value, json};
use std::collections::VecDeque;
use std::ffi::CString;
use std::fs;
use std::mem::MaybeUninit;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

fn cpu() -> Option<(u64, u64)> {
    let stat = fs::read_to_string("/proc/stat").ok()?;
    let mut values = stat.lines().next()?.split_whitespace();
    if values.next()? != "cpu" {
        return None;
    }
    let ticks = values
        .take(8)
        .map(str::parse::<u64>)
        .collect::<std::result::Result<Vec<_>, _>>()
        .ok()?;
    Some((ticks.get(3)? + ticks.get(4)?, ticks.iter().sum()))
}

fn memory() -> Option<(u64, u64)> {
    let mem = fs::read_to_string("/proc/meminfo").ok()?;
    let value = |field| {
        mem.lines().find_map(|line| {
            line.strip_prefix(field)?
                .split_whitespace()
                .next()?
                .parse::<u64>()
                .ok()?
                .checked_mul(1024)
        })
    };
    Some((value("MemAvailable:")?, value("MemTotal:")?))
}

fn disk(path: &Path) -> Option<(u64, u64)> {
    let path = CString::new(path.as_os_str().as_bytes()).ok()?;
    let mut output = MaybeUninit::<libc::statvfs>::uninit();
    // statvfs initializes the structure on success. The path is a host-owned instance directory.
    if unsafe { libc::statvfs(path.as_ptr(), output.as_mut_ptr()) } != 0 {
        return None;
    }
    let stats = unsafe { output.assume_init() };
    Some((
        stats.f_bavail.saturating_mul(stats.f_frsize),
        stats.f_blocks.saturating_mul(stats.f_frsize),
    ))
}

fn span(previous: &Value, cpu: Option<(u64, u64)>) -> Option<f64> {
    let (idle, total) = cpu?;
    let idle = idle.checked_sub(previous["cpuIdle"].as_u64()?)?;
    let total = total.checked_sub(previous["cpuTotal"].as_u64()?)?;
    (total > 0 && total >= idle).then(|| (total - idle) as f64 / total as f64 * 100.)
}

fn capacity(value: Option<(u64, u64)>) -> Value {
    value.map_or(
        Value::Null,
        |(free, total)| json!({"freeBytes":free,"totalBytes":total}),
    )
}

fn backups(instance: &Instance) -> Vec<Value> {
    let mut manifests = fs::read_dir(&instance.backups)
        .ok()
        .into_iter()
        .flatten()
        .filter_map(|entry| {
            let path = entry.ok()?.path();
            let id = path.file_name()?.to_str()?.strip_suffix(".json")?;
            crate::host::conform(id, operations::BACKUP_ID, 30).then_some(path)
        })
        .collect::<Vec<_>>();
    manifests.sort_unstable_by(|left, right| right.cmp(left));
    manifests.into_iter().take(24).filter_map(|path| {
        let record: operations::Backup = read_json(&path).ok()?;
        if path.file_stem()?.to_str()? != record.id || utc(&record.created_at).is_err() {
            return None;
        }
        let archive = fs::symlink_metadata(path.with_extension("zip")).ok();
        let state = match archive {
            Some(archive) if archive.is_file() && archive.len() == record.size => "available",
            Some(_) => "size-mismatch",
            None => "missing",
        };
        Some(json!({
            "id":record.id,"version":record.version,"createdAt":record.created_at,"sizeBytes":record.size,"state":state,
        }))
    }).collect()
}

fn management_certificate(instance: &Instance) -> Option<Value> {
    let pem = secure_file(
        &ops::directory(instance).join("tls/cert.pem"),
        128 * 1024,
        None,
    )
    .ok()?;
    let leaf = CertificateDer::from_pem_slice(&pem).ok()?;
    let (_, details) = x509_parser::parse_x509_certificate(&leaf).ok()?;
    Some(json!({
        "notAfter":Timestamp::from_second(details.validity().not_after.timestamp()).ok()?.to_string(),
        "notBefore":Timestamp::from_second(details.validity().not_before.timestamp()).ok()?.to_string(),
        "sha256":sha256(leaf.as_ref()).ok()?,
    }))
}

pub fn publish(
    docker: &Docker<'_>,
    settings: &Settings,
    installed: &Value,
    force: bool,
) -> Result<()> {
    let instance = docker.instance;
    if !ops::enabled(instance, settings)? {
        return Ok(());
    }
    let at = Timestamp::now();
    let path = ops::directory(instance).join("status/monitor.json");
    let previous: Value = read_json(&path).unwrap_or(Value::Null);
    if !force
        && previous["sampledAt"]
            .as_str()
            .and_then(|value| utc(value).ok())
            .is_some_and(|last| last <= at && last > at - SignedDuration::from_secs(30))
    {
        return Ok(());
    }
    let mut timeline: VecDeque<Value> =
        serde_json::from_value(previous["samples"].clone()).unwrap_or_default();
    let cpu = cpu();
    timeline.push_back(json!({
        "at":at.strftime("%Y-%m-%dT%H:%M:%SZ").to_string(),"cpuPercent":span(&previous,cpu),
        "memory":capacity(memory()),"disk":capacity(disk(&instance.root)),
    }));
    while timeline.len() > 120 {
        timeline.pop_front();
    }
    let services = installed["services"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(|row| {
            let name = row["Service"].as_str()?;
            let state = row["State"].as_str()?;
            let health = row["Health"]
                .as_str()
                .filter(|value| matches!(*value, "healthy" | "unhealthy" | "starting"));
            (matches!(
                name,
                "app" | "worker" | "resources" | "caddy" | "resource-gateway"
            ) && matches!(
                state,
                "running" | "restarting" | "exited" | "created" | "dead" | "paused"
            ))
            .then(|| json!({"name":name,"state":state,"health":health}))
        })
        .collect::<Vec<_>>();
    let jobs = ["QUEUED", "RUNNING", "SUCCEEDED", "FAILED", "CANCELLED"]
        .map(|state| {
            (
                state,
                installed["worker"]["states"]
                    .as_object()
                    .map(|counts| counts.get(state).and_then(Value::as_u64).unwrap_or(0)),
            )
        })
        .into_iter()
        .collect::<std::collections::BTreeMap<_, _>>();
    let mut tls = match operations::check_origins(instance, &settings.layout.origins, true) {
        Ok(certificates) => {
            json!({"ok":true,"mode":tls::describe(instance)?,"certificates":certificates})
        }
        Err(error) => json!({"ok":false,"mode":tls::describe(instance)?,"errorCode":error.code}),
    };
    if let Some(certificate) = management_certificate(instance) {
        if !tls["certificates"].is_object() {
            tls["certificates"] = json!({});
        }
        tls["certificates"]["operations"] = certificate;
    }
    let ingress = ingress::show(instance, &settings.layout)?;
    let release = instance.release(None)?;
    let database =
        ops_action::command(docker, &release, "ops-database", &["status"]).unwrap_or(Value::Null);
    let tasks = ops_action::command(docker, &release, "ops-jobs", &["list"]).unwrap_or(Value::Null);
    let mut logs = Vec::new();
    for service in crate::external::services(instance)? {
        let source = docker.call(
            &release,
            &[
                "logs",
                "--no-color",
                "--no-log-prefix",
                "--tail",
                "60",
                service,
            ],
            5,
        );
        let Ok(source) = source else { continue };
        for line in String::from_utf8_lossy(&source).lines() {
            if let Ok(event) = serde_json::from_str::<Value>(line) {
                let code = match (event["logger"].as_str(), event["msg"].as_str()) {
                    (Some("tls.renew"), Some("certificate renewed successfully")) => "TLS_RENEWED",
                    (Some("tls.renew"), Some("could not get certificate from issuer")) => {
                        "TLS_RENEW_FAILED"
                    }
                    _ => continue,
                };
                logs.push(json!({"service":service,"code":code,"at":event["ts"].as_u64()}));
            } else if let Some((_, id)) = line.split_once("database operation failed request_id=")
                && crate::manifest::hex(id.trim(), 32)
            {
                logs.push(json!({"service":service,"code":"DATABASE_OPERATION_FAILED","requestId":id.trim()}));
            }
        }
    }
    let (idle, total) = cpu.unzip();
    let backups = backups(instance);
    let candidate: Value =
        read_json(&instance.state.join("agent/candidate.json")).unwrap_or(Value::Null);
    let uptime = fs::read_to_string("/proc/uptime").ok().and_then(|data| {
        data.split_whitespace()
            .next()?
            .split('.')
            .next()?
            .parse::<u64>()
            .ok()
    });
    let snapshot = json!({
        "schemaVersion":1,"instanceId":settings.instance_id,"sampledAt":at.strftime("%Y-%m-%dT%H:%M:%SZ").to_string(),
        "source":"banira-host-agent","version":installed["runningVersion"],"desiredVersion":installed["desiredVersion"],"uptimeSeconds":uptime,
        "candidate":{"version":candidate["candidate"]["version"],"digest":candidate["candidate"]["digest"],"checkedAt":candidate["checkedAt"],"errorCode":candidate["errorCode"]},
        "services":services,"database":{"engine":settings.layout.database,"schema":installed["schema"],"diagnostics":database},
        "jobs":{"states":jobs,"oldestReadyAt":installed["worker"]["oldestReadyAt"],"heartbeatAt":installed["worker"]["lastHeartbeatAt"],"recent":tasks["items"]},
        "backup":{"latestId":backups.first().map(|item| &item["id"]),"items":backups,"lastTransactionBackupAt":installed["transaction"]["backupAt"]},
        "transaction":{"phase":installed["transaction"]["phase"],"errorCode":installed["transaction"]["errorCode"]},
        "network":{"origins":settings.layout.origins,"endpoint":ingress["ingress"]["endpoint"],
            "dnsProvider":ingress["ingress"]["dns"]["provider"],"tls":tls},
        "logs":logs.into_iter().rev().take(100).collect::<Vec<_>>(),
        "cpuIdle":idle,"cpuTotal":total,"samples":timeline,
    });
    write_json_mode(&path, &snapshot, 0o644)
}
