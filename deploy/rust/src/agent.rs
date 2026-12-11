//! Host service, durable approval ledger and coordinated CLI migration.

use crate::host::{
    Compose, Docker, Error, Instance, Release, Result, Run, Settings, atomic, atomic_file, fail,
    lock, now, read_json, run, secure_file, sync_dir, write_json, write_json_mode,
};
use crate::manifest::{hex, sha256, tag, utc};
use crate::operations::{journal, status};
use crate::protocol::{Action, PUBLIC_FIELDS, Request, STATUS_LIMIT, active, filename, pending};
use crate::source::{Channel, ReleaseArgs, Source, copy_private};
use crate::transaction::{
    Approval, Update, assert_idle, phase, pre_cutover, resume, terminal, update,
};
use clap::Args;
use jiff::{SignedDuration, Timestamp};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io;
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::thread;
use std::time::Duration;

const INTERVAL: Duration = Duration::from_secs(10);
const WEB_UID: u32 = 10001;

#[derive(Args)]
pub struct AgentInstall {
    #[arg(long)]
    pub auto_approve_stable: bool,
    #[arg(long)]
    pub offline_manifest: Option<PathBuf>,
    #[arg(long)]
    pub offline_archive: Option<PathBuf>,
    #[arg(long)]
    pub offline_proof: Option<PathBuf>,
    #[arg(long)]
    pub offline_trusted_root: Option<PathBuf>,
    #[arg(long)]
    pub offline_local_build: bool,
    #[arg(long)]
    pub yes: bool,
}

pub struct Agent<'a> {
    pub docker: Docker<'a>,
    pub settings: Settings,
    inbox: PathBuf,
    statuses: PathBuf,
    ledger: PathBuf,
    pub policy: PathBuf,
}

impl<'a> Agent<'a> {
    pub fn new(instance: &'a Instance, project: &'a str, settings: Settings) -> Result<Self> {
        let bridge = instance.root.join("bridge");
        Ok(Self {
            docker: Docker::new(instance, project)?,
            settings,
            inbox: bridge.join("requests"),
            statuses: bridge.join("status"),
            ledger: instance.state.join("agent"),
            policy: instance.config.join("agent.json"),
        })
    }

    fn instance(&self) -> &Instance {
        self.docker.instance
    }

    fn validate_dirs(&self) -> Result<()> {
        for path in [
            &self.instance().root.join("bridge"),
            &self.inbox,
            &self.statuses,
            &self.ledger,
        ] {
            if path.is_symlink() || !path.is_dir() {
                return fail("UNSAFE_BRIDGE_PATH", 3);
            }
        }
        Ok(())
    }

    fn with_id(&self, id: &str) -> Result<PathBuf> {
        if !hex(id, 32) {
            return fail("INVALID_REQUEST_ID", 3);
        }
        Ok(self.ledger.join(format!("{id}.json")))
    }

    fn public(&self, name: &str, value: &Value) -> Result<()> {
        if serde_json::to_vec_pretty(value)?.len() + 1 > STATUS_LIMIT || name.contains('/') {
            return fail("BRIDGE_STATUS_TOO_LARGE", 4);
        }
        write_json_mode(&self.statuses.join(name), value, 0o644)
    }

    fn summarize(record: &Value) -> Value {
        let data = PUBLIC_FIELDS
            .into_iter()
            .chain(["errorCode"])
            .map(|name| (name, record[name].clone()))
            .collect::<BTreeMap<_, _>>();
        json!(data)
    }

    fn publish(&self, id: &str, item: &Value) -> Result<()> {
        self.public(&format!("{id}.json"), &Self::summarize(item))
    }

    fn save(&self, item: &mut Value, state: &str, fields: Value) -> Result<()> {
        let id = item["requestId"]
            .as_str()
            .ok_or_else(|| Error::new("INVALID_REQUEST_ID", 3))?
            .to_string();
        if let Some(values) = fields.as_object() {
            for (key, value) in values {
                item[key] = value.clone();
            }
        }
        item["revision"] = json!(
            item["revision"]
                .as_u64()
                .unwrap_or_default()
                .saturating_add(1)
        );
        item["state"] = json!(state);
        item["updatedAt"] = json!(now());
        write_json(&self.with_id(&id)?, item)?;
        self.publish(&id, item)
    }

    fn records(&self) -> Result<Vec<Value>> {
        let mut retained = Vec::new();
        for entry in fs::read_dir(&self.ledger)? {
            let file = entry?.path();
            if file.extension().and_then(|name| name.to_str()) == Some("json")
                && file
                    .file_stem()
                    .and_then(|name| name.to_str())
                    .is_some_and(|id| hex(id, 32))
            {
                retained.push(read_json(&file)?);
            }
        }
        retained.sort_by(|left: &Value, right: &Value| {
            left["updatedAt"].as_str().cmp(&right["updatedAt"].as_str())
        });
        Ok(retained)
    }

    fn heartbeat(&self) -> Result<()> {
        self.public(
            "heartbeat.json",
            &json!({"schemaVersion":1,"instanceId":self.settings.instance_id,"at":now()}),
        )?;
        let journal = journal(self.instance())?;
        self.public("progress.json",&json!({"schemaVersion":1,"instanceId":self.settings.instance_id,
            "requestId":journal["operationId"],"phase":journal["phase"],"backupAt":journal["backupAt"]}))
    }

    fn snapshot(&self, release: &Release, records: &[Value]) -> Result<Value> {
        let previous: Value = read_json(&self.statuses.join("status.json")).unwrap_or(Value::Null);
        let installed = status(&self.docker, release, &self.settings).unwrap_or(Value::Null);
        if let Err(error) =
            crate::ops_monitor::publish(&self.docker, &self.settings, &installed, false)
        {
            eprintln!("{}", error.code);
        }
        let current = if installed["runningVersion"].is_null()
            && release.mode == "legacy"
            && installed["schema"].is_string()
            && installed["schema"] == json!(release.schema)
        {
            json!(release.version)
        } else {
            installed["runningVersion"].clone()
        };
        let mut check: Value =
            read_json(&self.ledger.join("candidate.json")).unwrap_or(previous["lastCheck"].clone());
        if check["candidate"]["version"]
            .as_str()
            .and_then(|version| tag(version).ok())
            .is_some_and(|next| tag(&release.version).is_ok_and(|current| next <= current))
        {
            check["candidate"] = Value::Null;
        }
        let data = journal(self.instance())?;
        let mut latest = records.iter().collect::<Vec<_>>();
        latest.sort_by_key(|item| std::cmp::Reverse(item["updatedAt"].as_str()));
        let requests: Vec<Value> = latest.into_iter().take(32).map(Self::summarize).collect();
        let result = json!({
            "schemaVersion":1,"instanceId":self.settings.instance_id,"mode":release.mode,"currentVersion":current,
            "currentDigest":installed["runningDigest"],"schemaRevision":installed["schema"],
            "lastCheck":check,"phase":data["phase"],"backupAt":data["backupAt"].as_str().or(previous["backupAt"].as_str()),
            "canRequest":release.mode!="legacy" && terminal(phase(&data)),"requests":requests
        });
        self.public("status.json", &result)?;
        Ok(result)
    }

    fn accept(
        &self,
        release: &Release,
        records: &mut Vec<Value>,
        message: &Request,
        mut payload: Value,
    ) -> Result<()> {
        let path = self.with_id(&message.request_id)?;
        let stale = message.expected_current_version != release.version
            || message.expected_current_digest != release.digest;
        let expired = utc(&message.expires_at)? <= Timestamp::now();
        if message.action == Action::Cancel {
            if stale || expired {
                return Ok(());
            }
            let operation = journal(self.instance())?;
            if let Some(item) = records
                .iter_mut()
                .find(|item| item["requestId"] == message.request_id)
            {
                let staging = item["state"] == "EXECUTING"
                    && operation["operationId"] == item["requestId"]
                    && pre_cutover(phase(&operation));
                if (pending(item) || staging)
                    && item["revision"].as_u64() == message.expected_revision
                {
                    self.save(item, "CANCELLED", json!({"cancelledBy":message.actor_id}))?;
                }
            }
            return Ok(());
        }
        if path.is_file() {
            return self.publish(&message.request_id, &read_json(&path)?);
        }
        let (state, error) = if expired {
            ("EXPIRED", Some("WINDOW_EXPIRED"))
        } else if stale {
            ("REJECTED", Some("CURRENT_VERSION_CONFLICT"))
        } else if message.action == Action::Update
            && records
                .iter()
                .any(|item| item["action"] == "update" && active(item))
        {
            ("REJECTED", Some("UPDATE_ALREADY_QUEUED"))
        } else if message.action == Action::Check
            && records.iter().rev().take(128).any(|item| {
                item["action"] == "check"
                    && item["state"] != "REJECTED"
                    && item["updatedAt"]
                        .as_str()
                        .and_then(|time| utc(time).ok())
                        .is_some_and(|time| time > Timestamp::now() - SignedDuration::from_mins(1))
            })
        {
            ("REJECTED", Some("CHECK_RATE_LIMITED"))
        } else {
            ("PENDING_APPROVAL", None)
        };
        self.save(&mut payload, state, json!({"errorCode":error}))?;
        records.push(payload);
        Ok(())
    }

    fn consume(
        &self,
        release: &Release,
        records: &mut Vec<Value>,
        only_cancel: Option<&str>,
    ) -> Result<()> {
        let mut batch = Vec::new();
        if let Some(id) = only_cancel {
            batch.push((
                Action::Cancel,
                id.to_string(),
                self.inbox.join(format!("{id}.cancel.json")),
            ));
        } else {
            for entry in fs::read_dir(&self.inbox)?.take(128) {
                let entry = entry?;
                let name = entry.file_name();
                let name = name.to_string_lossy();
                if let Some((id, action)) = filename(&name) {
                    batch.push((action, id.to_string(), entry.path()));
                } else if !entry.file_type()?.is_dir()
                    && (!name.starts_with(".tmp-")
                        || fs::symlink_metadata(entry.path())
                            .and_then(|metadata| metadata.modified())
                            .is_ok_and(|time| time.elapsed().is_ok_and(|age| age.as_secs() > 120)))
                {
                    let _ = fs::remove_file(entry.path());
                }
            }
        }
        batch.sort();
        for (action, id, path) in batch {
            if let Ok((message, data)) =
                Request::read(&path, &self.settings.instance_id, Timestamp::now(), WEB_UID)
                && message.request_id == id
                && message.action == action
            {
                self.accept(release, records, &message, data)?;
            }
            // Consuming or rejecting a bounded entry never follows links or opens arbitrary paths.
            let _ = fs::remove_file(path);
        }
        Ok(())
    }

    fn args(policy: &Value, version: Option<&str>) -> ReleaseArgs {
        let offline = &policy["offline"];
        ReleaseArgs {
            version: version.map(str::to_string),
            manifest: offline["manifest"].as_str().map(PathBuf::from),
            archive: offline["archive"].as_str().map(PathBuf::from),
            proof: offline["proof"].as_str().map(PathBuf::from),
            trusted_root: offline["trustedRoot"].as_str().map(PathBuf::from),
            offline: !offline.is_null(),
            local_build: offline["localBuild"] == true,
            ..ReleaseArgs::default()
        }
    }

    fn source(&self) -> Result<Source> {
        Source::new(self.instance(), self.settings.require_attestation)
    }

    fn candidate(
        &self,
        release: &Release,
        policy: &Value,
        wanted: Option<&str>,
    ) -> Result<Option<Value>> {
        let args = Self::args(policy, wanted);
        let source = self.source()?;
        let manifest = source.manifest(&args, Channel::Stable)?;
        let current = tag(&release.version)?;
        let next = tag(&manifest.version)?;
        if manifest.channel != "stable"
            || next <= current
            || next.major != current.major
            || current < tag(&manifest.upgrade.minimum_version)?
            || manifest.upgrade.manual_migration
        {
            return Ok(None);
        }
        let arch = self.docker.preflight(Some(&manifest))?;
        let image = release
            .variant
            .as_deref()
            .and_then(|name| manifest.image(name));
        if !args.local_build && image.is_none_or(|image| !image.platforms.contains_key(&arch)) {
            return Ok(None);
        }
        let mut candidate = json!({"version":manifest.version,"digest":image.filter(|_|!args.local_build).map(|image|&image.digest),
            "schemaRevision":manifest.schema_revision,"archiveDigest":manifest.archive.sha256,
            "notes":args.offline.then_some("由宿主机配置的离线发行包。")});
        if release.dns_image.is_some() {
            candidate["ingressDigest"] =
                json!(crate::dns::source_image(self.instance(), &manifest, &source, &args)?.digest);
        }
        Ok(Some(candidate))
    }

    fn jitter() -> Result<i64> {
        let mut bytes = [0; 2];
        getrandom::fill(&mut bytes).map_err(|_| Error::new("ENTROPY_UNAVAILABLE", 4))?;
        Ok(i64::from(u16::from_le_bytes(bytes) % 3600))
    }

    fn check(&self, release: &Release, policy: &mut Value) -> Result<Value> {
        let result = (|| {
            let mut candidate = self.candidate(release, policy, None)?;
            if let Some(item) = candidate.as_mut() {
                item.as_object_mut().unwrap().remove("archiveDigest");
                item.as_object_mut().unwrap().remove("ingressDigest");
                if policy["offline"].is_null() {
                    item["notes"] = json!(self.source()?.notes(item["version"].as_str().unwrap())?);
                }
            }
            Ok::<_, Error>(candidate)
        })();
        let value = match result {
            Ok(candidate) => json!({"checkedAt":now(),"candidate":candidate,"errorCode":null}),
            Err(_) => {
                let previous: Value =
                    read_json(&self.ledger.join("candidate.json")).unwrap_or(Value::Null);
                json!({"checkedAt":now(),"candidate":previous["candidate"],"errorCode":"UPDATE_SOURCE_UNAVAILABLE"})
            }
        };
        write_json(&self.ledger.join("candidate.json"), &value)?;
        policy["nextCheckAt"] = json!(
            (Timestamp::now() + SignedDuration::from_secs(86_400 + Self::jitter()?))
                .strftime("%Y-%m-%dT%H:%M:%SZ")
                .to_string()
        );
        write_json(&self.policy, policy)?;
        Ok(value)
    }

    pub fn approve(&self, id: &str, release: &Release, automatic: bool) -> Result<Value> {
        self.validate_dirs()?;
        crate::ingress::assert_idle(self.instance())?;
        if crate::external::active(self.instance())?
            && crate::operations::tls_check(self.instance(), &self.settings.layout.origins).is_err()
        {
            return fail("EXTERNAL_INGRESS_PENDING", 3);
        }
        let path = self.with_id(id)?;
        if !path.is_file() {
            return fail("UNKNOWN_REQUEST", 3);
        }
        let mut item: Value = read_json(&path)?;
        if item["action"] != "update" || item["state"] != "PENDING_APPROVAL" {
            return fail("REQUEST_NOT_PENDING", 3);
        }
        if expired(&item)
            || item["expectedCurrentVersion"] != release.version
            || item["expectedCurrentDigest"] != json!(release.digest)
        {
            return fail("STALE_REQUEST", 3);
        }
        let policy: Value = read_json(&self.policy)?;
        let candidate = self
            .candidate(release, &policy, item["targetVersion"].as_str())
            .map_err(|_| Error::new("CANDIDATE_UNAVAILABLE", 3))?
            .ok_or_else(|| Error::new("CANDIDATE_UNSUPPORTED", 3))?;
        let mut accepted = json!({"approvedAt":now(),"approvedDigest":candidate["digest"],
            "approvedArchive":candidate["archiveDigest"],"approval":if automatic {"stable-policy"} else {"host"}});
        if candidate["ingressDigest"].is_string() {
            accepted["approvedIngressDigest"] = candidate["ingressDigest"].clone();
        }
        self.save(&mut item, "APPROVED", accepted)?;
        Ok(Self::summarize(&item))
    }

    fn execute(&self, release: &Release, item: &mut Value, policy: &Value) -> Result<()> {
        let data = journal(self.instance())?;
        if item["state"] == "EXECUTING" && data["operationId"] == item["requestId"] {
            let result = if terminal(phase(&data)) || phase(&data) == "RECOVERY_REQUIRED" {
                data
            } else {
                resume(&self.docker, &self.settings)?.0
            };
            return self.save(
                item,
                phase(&result),
                json!({"phase":result["phase"],"errorCode":result["errorCode"]}),
            );
        }
        if expired(item) {
            return self.save(item, "EXPIRED", json!({"errorCode":"WINDOW_EXPIRED"}));
        }
        if item["expectedCurrentVersion"] != release.version
            || item["expectedCurrentDigest"] != json!(release.digest)
        {
            return self.save(
                item,
                "REJECTED",
                json!({"errorCode":"CURRENT_VERSION_CONFLICT"}),
            );
        }
        if utc(item["notBefore"].as_str().unwrap_or_default())? > Timestamp::now()
            || !terminal(phase(&data))
        {
            return Ok(());
        }
        self.save(item, "EXECUTING", json!({"phase":"CHECKING"}))?;
        let id = item["requestId"].as_str().unwrap_or_default().to_string();
        let digest = item["approvedDigest"].as_str().map(str::to_string);
        let archive = item["approvedArchive"].as_str().map(str::to_string);
        let ingress = item["approvedIngressDigest"].as_str().map(str::to_string);
        let args = Update {
            release: Self::args(policy, item["targetVersion"].as_str()),
            ..Update::default()
        };
        let mut guard = || {
            let mut candidates = vec![item.clone()];
            self.consume(release, &mut candidates, Some(&id))?;
            *item = candidates.remove(0);
            if item["state"] == "CANCELLED" {
                return fail("REQUEST_CANCELLED", 3);
            }
            if expired(item) {
                return fail("WINDOW_EXPIRED", 3);
            }
            Ok(())
        };
        let (result, _) = update(
            &self.docker,
            release,
            &self.settings,
            &args,
            false,
            Approval {
                id: Some(&id),
                approved_digest: Some(digest.as_deref()),
                archive: archive.as_deref(),
                ingress_digest: ingress.as_deref(),
                before_stop: Some(&mut guard),
            },
        )?;
        if item["state"] != "CANCELLED" {
            let current = if phase(&result) == "IDLE" {
                "FAILED_SAFE"
            } else {
                phase(&result)
            };
            self.save(
                item,
                current,
                json!({"phase":current,"errorCode":result["errorCode"]}),
            )?;
        }
        Ok(())
    }

    pub fn tick(&mut self, guard: &File) -> Result<Value> {
        self.validate_dirs()?;
        self.settings = self.instance().settings()?;
        let mut release = self.instance().release(None)?;
        let mut policy: Value = read_json(&self.policy)?;
        if policy["schemaVersion"] != 1 {
            return fail("AGENT_PROTOCOL", 3);
        }
        let mut records = self.records()?;
        self.heartbeat()?;
        self.consume(&release, &mut records, None)?;
        for item in &mut records {
            if pending(item) && expired(item) {
                self.save(item, "EXPIRED", json!({"errorCode":"WINDOW_EXPIRED"}))?;
            }
            if item["action"] == "check" && item["state"] == "PENDING_APPROVAL" {
                let checked = self.check(&release, &mut policy)?;
                self.save(item, "CHECKED", json!({"errorCode":checked["errorCode"]}))?;
            }
        }
        if utc(policy["nextCheckAt"].as_str().unwrap_or_default())? <= Timestamp::now() {
            self.check(&release, &mut policy)?;
        }
        for item in &mut records {
            if item["action"] != "update" {
                continue;
            }
            if item["state"] == "PENDING_APPROVAL" && policy["autoApproveStable"] == true {
                let id = item["requestId"].as_str().unwrap_or_default();
                if self.approve(id, &release, true).is_ok() {
                    *item = read_json(&self.with_id(id)?)?;
                }
            }
            if matches!(item["state"].as_str(), Some("APPROVED" | "EXECUTING")) {
                self.execute(&release, item, &policy)?;
                release = self.instance().release(None)?;
                self.settings = self.instance().settings()?;
            }
        }
        let ops = if assert_idle(self.instance()).is_ok() {
            crate::ops::reconcile(&self.docker, &release, &self.settings, Some(guard))
        } else {
            Ok(())
        };
        if let Err(error) =
            ops.and_then(|_| crate::ops_queue::tick(&self.docker, &release, &self.settings, guard))
        {
            eprintln!("{}", error.code);
        }
        self.snapshot(&release, &records)
    }

    pub fn run(&mut self) -> Result<()> {
        if !self.policy.is_file() {
            return fail("AGENT_NOT_INSTALLED", 3);
        }
        self.validate_dirs()?;
        let instance = self.instance().clone();
        let project = self.docker.project.to_string();
        let settings = self.settings.clone();
        thread::spawn(move || {
            let ticker =
                Agent::new(&instance, &project, settings).expect("validated agent project");
            loop {
                if ticker.heartbeat().is_err() {
                    eprintln!("AGENT_STATUS_IO");
                }
                thread::sleep(INTERVAL);
            }
        });
        loop {
            if let Ok(guard) = lock(self.docker.project)
                && let Err(error) = self.tick(&guard)
            {
                eprintln!("{}", error.code);
            }
            thread::sleep(INTERVAL);
        }
    }

    pub fn install(&self, args: &AgentInstall) -> Result<Value> {
        let instance = self.instance();
        assert_idle(instance)?;
        if instance.release(None)?.mode == "legacy" {
            return fail("AGENT_REQUIRES_MANAGED_RELEASE", 3);
        }
        if args.offline_manifest.is_some() != args.offline_archive.is_some()
            || (args.offline_proof.is_some()
                || args.offline_trusted_root.is_some()
                || args.offline_local_build)
                && args.offline_manifest.is_none()
        {
            return fail("OFFLINE_BUNDLE_REQUIRED", 3);
        }
        let offline = if let (Some(manifest), Some(archive)) =
            (&args.offline_manifest, &args.offline_archive)
        {
            let source = self.source()?;
            let path = fs::canonicalize(manifest)?;
            let archive = fs::canonicalize(archive)?;
            let proof = args
                .offline_proof
                .as_ref()
                .map(fs::canonicalize)
                .transpose()?;
            let trusted_root = args
                .offline_trusted_root
                .as_ref()
                .map(fs::canonicalize)
                .transpose()?;
            let manifest = source.manifest(
                &ReleaseArgs {
                    manifest: Some(path.clone()),
                    proof: proof.clone(),
                    trusted_root: trusted_root.clone(),
                    ..ReleaseArgs::default()
                },
                Channel::Stable,
            )?;
            source.archive(&manifest, &instance.cache, Some(&archive))?;
            json!({"manifest":path,"archive":archive,"proof":proof,"trustedRoot":trusted_root,"localBuild":args.offline_local_build})
        } else {
            Value::Null
        };
        for (path, mode) in [
            (&instance.root.join("bridge"), 0o700),
            (&self.inbox, 0o1777),
            (&self.statuses, 0o755),
            (&self.ledger, 0o700),
        ] {
            if path.is_symlink() {
                return fail("UNSAFE_BRIDGE_PATH", 3);
            }
            fs::create_dir_all(path)?;
            fs::set_permissions(path, fs::Permissions::from_mode(mode))?;
        }
        write_json(
            &self.policy,
            &json!({"schemaVersion":1,"autoApproveStable":args.auto_approve_stable,"offline":offline,
            "nextCheckAt":(Timestamp::now()+SignedDuration::from_secs(Self::jitter()?)).strftime("%Y-%m-%dT%H:%M:%SZ").to_string()}),
        )?;
        write_json(
            &instance.config.join("compose.agent.yaml"),
            &json!({"services":{"app":{
                "environment":{"BANIRA_UPDATE_INSTANCE":self.settings.instance_id,
                    "BANIRA_UPDATE_REQUESTS":"/run/banira-update/requests","BANIRA_UPDATE_STATUS":"/run/banira-update/status"},
                "volumes":[
                    {"type":"bind","source":self.inbox,"target":"/run/banira-update/requests"},
                    {"type":"bind","source":self.statuses,"target":"/run/banira-update/status","read_only":true}
                ]
            }}}),
        )?;
        instance.install_cli(false)?;
        if !is_elf(&instance.bin.join("banira"))? {
            return fail("UPGRADE_CLI_REQUIRED", 3);
        }
        let unit = unit_path(&self.settings)?;
        write_unit(instance, &unit)?;
        Ok(json!({"installed":true,"unit":unit_name(&self.settings)}))
    }

    pub fn enable(&self, release: &Release) -> Result<Value> {
        assert_idle(self.instance())?;
        self.validate_dirs()?;
        if !self.policy.is_file() || !unit_path(&self.settings)?.is_file() {
            return fail("AGENT_NOT_INSTALLED", 3);
        }
        self.docker.call(
            release,
            &[
                "up",
                "-d",
                "--no-deps",
                "--no-build",
                "--pull",
                "never",
                "--wait",
                "app",
            ],
            240,
        )?;
        let probe = r#"
import json, os
print(json.dumps(dict(requests=os.access(os.environ["BANIRA_UPDATE_REQUESTS"], os.W_OK)
    and os.getuid() == 10001, status=os.access(os.environ["BANIRA_UPDATE_STATUS"], os.R_OK)
    and not os.access(os.environ["BANIRA_UPDATE_STATUS"], os.W_OK))))
"#;
        if self.docker.app(release, probe, false, Compose::default())?
            != json!({"requests":true,"status":true})
        {
            return fail("AGENT_MOUNT_PERMISSIONS", 4);
        }
        systemctl(&["daemon-reload"])?;
        systemctl(&["enable", "--now", &unit_name(&self.settings)])?;
        Ok(json!({"enabled":true,"unit":unit_name(&self.settings)}))
    }
}

fn expired(value: &Value) -> bool {
    value["expiresAt"]
        .as_str()
        .and_then(|value| utc(value).ok())
        .is_none_or(|value| value <= Timestamp::now())
}

fn unit_name(settings: &Settings) -> String {
    format!("banira-maintenance-{}.service", settings.instance_id)
}

fn unit_path(settings: &Settings) -> Result<PathBuf> {
    let config = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|path| PathBuf::from(path).join(".config")))
        .ok_or_else(|| Error::new("HOME_UNAVAILABLE", 3))?;
    Ok(config.join("systemd/user").join(unit_name(settings)))
}

fn write_unit(instance: &Instance, unit: &Path) -> Result<()> {
    let argument = |path: &Path| {
        let path = path
            .to_str()
            .filter(|value| !value.chars().any(char::is_control))
            .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
        Ok::<_, Error>(serde_json::to_string(
            &path.replace('%', "%%").replace('$', "$$"),
        )?)
    };
    let content = format!(
        "[Unit]\nDescription=Banira host maintenance agent\n\n[Service]\nType=simple\nUMask=0077\nRestart=always\nRestartSec=10\nNoNewPrivileges=yes\nExecStart={} --root {} agent run\n\n[Install]\nWantedBy=default.target\n",
        argument(&instance.bin.join("banira"))?,
        argument(&instance.root)?
    );
    fs::create_dir_all(unit.parent().unwrap())?;
    atomic(unit, content.as_bytes(), 0o600)
}

fn systemctl(args: &[&str]) -> Result<Vec<u8>> {
    run(
        Command::new("systemctl").arg("--user").args(args),
        Run::timeout(45),
        "SYSTEMD_USER_UNAVAILABLE",
        "SYSTEMD_USER_UNAVAILABLE",
    )
}

fn is_elf(path: &Path) -> Result<bool> {
    let mut file = File::open(path)?;
    let mut bytes = [0; 20];
    use std::io::Read;
    if let Err(error) = file.read_exact(&mut bytes) {
        if error.kind() == io::ErrorKind::UnexpectedEof {
            return Ok(false);
        }
        return Err(error.into());
    }
    let machine = if cfg!(target_arch = "x86_64") {
        62
    } else if cfg!(target_arch = "aarch64") {
        183
    } else {
        0
    };
    Ok(bytes[..6] == [0x7f, b'E', b'L', b'F', 2, 1]
        && u16::from_le_bytes([bytes[18], bytes[19]]) == machine
        && machine != 0)
}

#[derive(Args)]
pub struct UpgradeCli {
    #[arg(long)]
    pub yes: bool,
    #[arg(
        long,
        help = "Compare this executable with the SHA-256 in the trusted release"
    )]
    pub checksum: Option<PathBuf>,
    #[arg(
        long,
        help = "Restore the previous launcher and unit without changing business data"
    )]
    pub restore_previous: bool,
}

/// The same project lock is held by the caller before either agent can perform a cutover.
pub fn upgrade_cli(instance: &Instance, settings: &Settings, args: &UpgradeCli) -> Result<Value> {
    assert_idle(instance)?;
    let unit = unit_path(settings)?;
    let name = unit_name(settings);
    let path = instance.bin.join("banira");
    let saved = instance.bin.join("previous-cli");
    let previous = saved.join("banira");
    let previous_unit = saved.join("agent.service");
    let current = std::env::current_exe()?;
    if !args.restore_previous {
        if !is_elf(&current)? {
            return fail("CLI_PLATFORM", 3);
        }
        if let Some(checksum) = &args.checksum {
            let raw = secure_file(checksum, 4096, None)?;
            let wanted = String::from_utf8_lossy(&raw);
            if wanted
                .split_whitespace()
                .next()
                .filter(|value| hex(value, 64))
                != Some(&sha256(File::open(&current)?)?)
            {
                return fail("CLI_DIGEST_MISMATCH", 3);
            }
        }
    } else if !previous.is_file() {
        return fail("NO_PREVIOUS_CLI", 3);
    }
    if args.restore_previous && crate::ingress::Ingress::load(instance)?.is_some() {
        if !is_elf(&previous)? || previous.is_symlink() {
            return fail("INGRESS_CLI_DOWNGRADE", 3);
        }
        let mut command = Command::new(&previous);
        command.arg("--version");
        let version = run(
            &mut command,
            Run::timeout(10),
            "INGRESS_CLI_DOWNGRADE",
            "INGRESS_CLI_DOWNGRADE",
        )?;
        let version = std::str::from_utf8(&version)
            .unwrap_or_default()
            .trim()
            .strip_prefix("banira ")
            .map(|value| format!("v{}", value.trim_start_matches('v')))
            .ok_or_else(|| Error::new("INGRESS_CLI_DOWNGRADE", 3))?;
        crate::external::compatible_version(&version)
            .map_err(|_| Error::new("INGRESS_CLI_DOWNGRADE", 3))?;
    }
    let running = unit.is_file() && systemctl(&["is-active", "--quiet", &name]).is_ok();
    if unit.is_file() {
        // Do not migrate an installed user unit if the service manager is unreachable.
        systemctl(&["show", "--property=LoadState", &name])?;
        if running {
            systemctl(&["stop", &name])?;
        }
    }
    let rollback = tempfile::tempdir_in(&instance.bin)?;
    let rollback_exec = rollback.path().join("executable");
    let rollback_unit = rollback.path().join("agent.service");
    let operation = (|| {
        if path.is_file() {
            copy_private(&path, &rollback_exec)?;
        }
        if unit.is_file() {
            copy_private(&unit, &rollback_unit)?;
        }
        if args.restore_previous {
            atomic_file(&path, &mut File::open(&previous)?, 0o700)?;
            if previous_unit.is_file() {
                copy_private(&previous_unit, &unit)?;
            } else if unit.is_file() {
                fs::remove_file(&unit)?;
            }
        } else {
            instance.install_cli(true)?;
            if unit.is_file() {
                write_unit(instance, &unit)?;
            }
        }
        if rollback_unit.is_file() || unit.is_file() {
            systemctl(&["daemon-reload"])?;
            if running && unit.is_file() {
                let heartbeat = instance.root.join("bridge/status/heartbeat.json");
                let before = fs::read(&heartbeat).ok();
                systemctl(&["start", &name])?;
                let mut verified = false;
                for _ in 0..25 {
                    if fs::read(&heartbeat)
                        .ok()
                        .is_some_and(|content| Some(content) != before)
                    {
                        verified = true;
                        break;
                    }
                    thread::sleep(Duration::from_secs(1));
                }
                if !verified {
                    return fail("AGENT_HEARTBEAT_TIMEOUT", 4);
                }
            }
        }
        Ok(())
    })();
    if let Err(error) = operation {
        if running {
            let _ = systemctl(&["stop", &name]);
        }
        if rollback_exec.is_file() {
            atomic_file(&path, &mut File::open(&rollback_exec)?, 0o700)?;
        }
        if rollback_unit.is_file() {
            copy_private(&rollback_unit, &unit)?;
            systemctl(&["daemon-reload"])?;
        }
        if running {
            systemctl(&["start", &name])?;
        }
        return Err(error);
    }
    if !args.restore_previous && rollback_exec.is_file() {
        fs::create_dir_all(&saved)?;
        copy_private(&rollback_exec, &previous)?;
        if rollback_unit.is_file() {
            copy_private(&rollback_unit, &previous_unit)?;
        } else if previous_unit.is_file() {
            fs::remove_file(&previous_unit)?;
        }
        sync_dir(&saved)?;
    }
    Ok(json!({"ok":true}))
}
