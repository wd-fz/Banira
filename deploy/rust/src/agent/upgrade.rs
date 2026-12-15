//! CLI replacement is independent of the application journal. The caller owns the
//! project lock throughout. Children only report version or protocol information.
use super::{is_elf, systemctl, unit_name, unit_path, write_unit};
use crate::host::{
    Error, Instance, Result, Run, Settings, atomic_file, fail, free_space, read_json, run,
    secure_file, sync_dir, write_json,
};
use crate::manifest::{Archive, MAX_MANIFEST, hex, limited_read, sha256, strict_json, tag};
use crate::source::{Channel, DOWNLOAD, ReleaseArgs, Source, copy_private};
use clap::Args;
use serde::Deserialize;
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    fs::{self, File},
    os::unix::fs::MetadataExt,
    path::{Path, PathBuf},
    process::Command,
    thread,
    time::Duration,
};

const LIMIT: usize = 64 * 1024 * 1024;
const TRANSACTION: &str = ".cli-transaction";

#[derive(Default, Args)]
pub struct UpgradeCli {
    #[arg(long,conflicts_with_all=["check","dry_run"])]
    pub yes: bool,
    /// Check for a newer CLI without installing it.
    #[arg(long, conflicts_with = "dry_run")]
    pub check: bool,
    /// Verify the candidate and preview the change.
    #[arg(long)]
    pub dry_run: bool,
    /// Pin a release tag, e.g. v0.6.0. Required for offline attestations.
    #[arg(long)]
    pub version: Option<String>,
    /// Local candidate, verified before execution.
    #[arg(long, requires = "checksum")]
    pub from: Option<PathBuf>,
    /// Trusted SHA-256 for --from or the external CLI performing migration.
    #[arg(long)]
    pub checksum: Option<PathBuf>,
    #[arg(long, requires = "version")]
    pub proof: Option<PathBuf>,
    #[arg(long)]
    pub trusted_root: Option<PathBuf>,
    /// Restore the trusted launcher and service saved by the last change.
    #[arg(long,conflicts_with_all=["from","checksum","version","proof","trusted_root","check","resume"])]
    pub restore_previous: bool,
    /// Recover a CLI change interrupted before commit.
    #[arg(long,conflicts_with_all=["from","checksum","version","proof","trusted_root","check","dry_run"])]
    pub resume: bool,
}
#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Index {
    schema_version: u32,
    version: String,
    source_commit: String,
    linux: BTreeMap<String, Archive>,
}

fn official(source: &Source, requested: Option<&str>, arch: &str) -> Result<(String, Archive)> {
    let release = source.manifest(
        &ReleaseArgs {
            version: requested.map(str::to_string),
            ..Default::default()
        },
        Channel::Stable,
    )?;
    let asset = cli_index(source, &release, &ReleaseArgs::default(), arch)?;
    Ok((release.version, asset))
}

fn companion(
    source: &Source,
    release: &crate::manifest::Manifest,
    args: &ReleaseArgs,
    name: &str,
) -> Result<Vec<u8>> {
    let version = &release.version;
    let raw = if let Some(path) = &args.manifest {
        secure_file(&path.with_file_name(name), MAX_MANIFEST, None)?
    } else {
        limited_read(
            source.get(&format!("{DOWNLOAD}/{version}/{name}"))?,
            MAX_MANIFEST,
        )?
    };
    if source.attest {
        let mut receipt = tempfile::NamedTempFile::new()?;
        std::io::Write::write_all(&mut receipt, &raw)?;
        source.verify_proof(
            receipt.path(),
            version,
            args.proof.as_deref(),
            args.trusted_root.as_deref(),
        )?;
    }
    Ok(raw)
}

fn cli_index(
    source: &Source,
    release: &crate::manifest::Manifest,
    args: &ReleaseArgs,
    arch: &str,
) -> Result<Archive> {
    let raw = companion(source, release, args, "cli-manifest.json")?;
    let version = release.version.as_str();
    let mut index: Index = serde_json::from_value(strict_json(&raw)?)?;
    if index.schema_version != 1
        || index.version != version
        || index.source_commit != release.source_commit
        || !index
            .linux
            .keys()
            .map(String::as_str)
            .eq(["amd64", "arm64"])
    {
        return fail("CLI_MANIFEST_INVALID", 3);
    }
    let asset = index
        .linux
        .remove(arch)
        .ok_or_else(|| Error::new("CLI_PLATFORM", 3))?;
    if asset.name != format!("banira-linux-{arch}")
        || !(1..=LIMIT as u64).contains(&asset.size)
        || !hex(&asset.sha256, 64)
    {
        return fail("CLI_MANIFEST_INVALID", 3);
    }
    Ok(asset)
}
fn version(path: &Path) -> Result<String> {
    let raw = run(
        Command::new(path).arg("--version"),
        Run::timeout(10),
        "CLI_EXECUTION_FAILED",
        "CLI_VERSION_INVALID",
    )?;
    let value = std::str::from_utf8(&raw)
        .unwrap_or_default()
        .trim()
        .strip_prefix("banira ")
        .ok_or_else(|| Error::new("CLI_VERSION_INVALID", 3))?;
    let value = format!("v{}", value.trim_start_matches('v'));
    tag(&value).map_err(|_| Error::new("CLI_VERSION_INVALID", 3))?;
    Ok(value)
}
fn digest(path: &Path) -> Result<String> {
    Ok(sha256(File::open(path)?)?)
}
fn check_protocol(path: &Path, expected: &str) -> Result<()> {
    let raw = run(
        Command::new(path).args(["--json", "cli-contract"]),
        Run::timeout(10),
        "CLI_EXECUTION_FAILED",
        "CLI_PROTOCOL_UNSUPPORTED",
    )?;
    let v = strict_json(&raw)?;
    if v["cliProtocol"] != 1
        || v["agentProtocol"] != 1
        || v["version"] != expected.trim_start_matches('v')
    {
        return fail("CLI_PROTOCOL_UNSUPPORTED", 3);
    }
    Ok(())
}

pub fn upgrade_cli(
    instance: &Instance,
    settings: &Settings,
    args: &UpgradeCli,
    required: bool,
) -> Result<Value> {
    if !args.resume {
        crate::transaction::assert_idle(instance)?;
    }
    replace_locked(instance, settings, args, required)
}

// Only the lock-owning host update transaction may call this while STAGED.
fn replace_locked(
    instance: &Instance,
    settings: &Settings,
    args: &UpgradeCli,
    required: bool,
) -> Result<Value> {
    let pending = instance.bin.join(TRANSACTION);
    let unit = unit_path(settings)?;
    if pending.is_symlink() || unit.is_symlink() || instance.bin.is_symlink() {
        return fail("UNSAFE_PATH", 3);
    }
    if args.resume {
        if !pending.is_dir() {
            return fail("NO_CLI_TRANSACTION", 3);
        }
        recover(instance, settings, &unit).map_err(|_| Error::new("CLI_RECOVERY_REQUIRED", 5))?;
        return Ok(json!({"ok":true,"phase":"RECOVERED"}));
    }
    let path = instance.bin.join("banira");
    if path.is_symlink() {
        return fail("UNSAFE_PATH", 3);
    }
    let installed = fs::metadata(&path)?;
    let exe = std::env::current_exe()?;
    let own = exe.metadata()?;
    let external = (installed.dev(), installed.ino()) != (own.dev(), own.ino());
    let old_digest = digest(&path)?;
    let current = if is_elf(&path)? {
        version(&path)?
    } else if instance.release(None)?.version == "v0.3.0" {
        "v0.3.0".into()
    } else {
        return fail("CLI_VERSION_INVALID", 3);
    };
    let arch = match std::env::consts::ARCH {
        "x86_64" => "amd64",
        "aarch64" => "arm64",
        _ => return fail("CLI_PLATFORM", 3),
    };
    let saved = instance.bin.join("previous-cli");
    if saved.is_symlink() {
        return fail("UNSAFE_PATH", 3);
    }
    let source = Source::new(instance, required || settings.require_attestation)?;
    let scratch = tempfile::tempdir_in(&instance.bin)?;
    let candidate = scratch.path().join(format!("banira-linux-{arch}"));
    let mut target = args.version.clone();
    let origin;
    let expected;
    let restore = args.restore_previous;
    if restore {
        origin = "previous";
        let prev = saved.join("banira");
        if !prev.is_file() || prev.is_symlink() {
            return fail("NO_PREVIOUS_CLI", 3);
        }
        let receipt: Value = read_json(&saved.join("change.json"))?;
        expected = receipt["oldDigest"].as_str().unwrap_or_default().to_owned();
        if receipt["instance"] != settings.instance_id || receipt["newDigest"] != old_digest {
            return fail("CLI_RESTORE_MISMATCH", 3);
        }
        verify_unit(&saved, &receipt)?;
        target = receipt["oldVersion"].as_str().map(str::to_owned);
        atomic_file(&candidate, &mut File::open(prev)?, 0o700)?;
    } else if args.from.is_some() || external {
        origin = if args.from.is_some() {
            "file"
        } else {
            "external"
        };
        let from = args.from.as_ref().unwrap_or(&exe);
        let bytes = if args.from.is_none() {
            // Cargo and some distribution packages hard-link the executing program.
            limited_read(File::open(&exe)?, LIMIT)?
        } else {
            secure_file(from, LIMIT, None)?
        };
        expected = if let Some(checksum) = &args.checksum {
            let raw = secure_file(checksum, 4096, None)?;
            String::from_utf8_lossy(&raw)
                .split_whitespace()
                .next()
                .filter(|v| hex(v, 64))
                .ok_or_else(|| Error::new("CLI_DIGEST_MISMATCH", 3))?
                .to_owned()
        } else if external && current == "v0.3.0" && !source.attest {
            sha256(bytes.as_slice())?
        } else {
            return fail("CLI_CHECKSUM_REQUIRED", 3);
        };
        atomic_file(&candidate, &mut bytes.as_slice(), 0o700)?;
    } else {
        if args.checksum.is_some() {
            return fail("CLI_FROM_REQUIRED", 3);
        }
        instance.policy.allow_download()?;
        origin = "release";
        let (v, asset) = official(&source, target.as_deref(), arch)?;
        source.cli_artifact(&v, &asset, scratch.path())?;
        fs::set_permissions(
            &candidate,
            std::os::unix::fs::PermissionsExt::from_mode(0o700),
        )?;
        target = Some(v);
        expected = asset.sha256;
    }
    if digest(&candidate)? != expected {
        return fail("CLI_DIGEST_MISMATCH", 3);
    }
    let legacy = restore && target.as_deref() == Some("v0.3.0") && !is_elf(&candidate)?;
    if !legacy && !is_elf(&candidate)? {
        return fail("CLI_PLATFORM", 3);
    }
    if !restore && source.attest {
        let v = target
            .as_deref()
            .ok_or_else(|| Error::new("CLI_ATTESTED_VERSION_REQUIRED", 3))?;
        tag(v)?;
        source.verify_proof(
            &candidate,
            v,
            args.proof.as_deref(),
            args.trusted_root.as_deref(),
        )?;
    }
    let next = if legacy {
        "v0.3.0".into()
    } else {
        version(&candidate)?
    };
    if target.as_ref().is_some_and(|v| v != &next) {
        return fail("CLI_VERSION_MISMATCH", 3);
    }
    if crate::ingress::Ingress::load(instance)?.is_some() {
        crate::external::compatible_version(&next)
            .map_err(|_| Error::new("INGRESS_CLI_DOWNGRADE", 3))?;
    }
    if restore
        && tag(&next)? < tag("v0.5.1")?
        && instance.current.exists()
        && tag(&instance.release(None)?.version)? >= tag("v0.6.0-0")?
    {
        return fail("CLI_RESTORE_INCOMPATIBLE", 3);
    }
    if !restore {
        let wanted = tag(&next)?;
        let have = tag(&current)?;
        if wanted.major != have.major || wanted < have && !(args.check && args.version.is_none()) {
            return fail("CLI_DOWNGRADE", 3);
        }
        if wanted == have && old_digest != expected {
            return fail("CLI_VERSION_COLLISION", 3);
        }
        if wanted > have {
            check_protocol(&candidate, &next)?;
        }
    }
    let available = if restore {
        expected != old_digest
    } else {
        tag(&next)? > tag(&current)?
    };
    let mut report = json!({"ok":true,"current":current,"candidate":next,"available":available,"source":origin,"sha256":expected,"updated":false});
    if args.check || args.dry_run || !available {
        return Ok(report);
    }
    if digest(&path)? != old_digest || digest(&candidate)? != expected {
        return fail("CLI_CHANGED", 3);
    }
    if free_space(&instance.bin)? < installed.len() + candidate.metadata()?.len() + 1024 * 1024 {
        return fail("DISK_SPACE", 3);
    }
    let running = if unit.is_file() {
        systemctl(&["show", "--property=LoadState", &unit_name(settings)])?;
        systemctl(&["is-active", "--quiet", &unit_name(settings)]).is_ok()
    } else {
        false
    };
    let stage = tempfile::tempdir_in(&instance.bin)?;
    atomic_file(&stage.path().join("banira"), &mut File::open(&path)?, 0o700)?;
    if unit.is_file() {
        copy_private(&unit, &stage.path().join("agent.service"))?;
    }
    let mut record = json!({"phase":"PREPARED","instance":settings.instance_id,"oldVersion":current,"newVersion":next,
        "oldDigest":old_digest,"newDigest":expected,"running":running,"unitDigest":unit_hash(stage.path())?});
    write_json(&stage.path().join("change.json"), &record)?;
    let retired = instance.bin.join(".cli-retired");
    if retired.exists() {
        fs::remove_dir_all(&retired)?;
    }
    fs::rename(stage.path(), &pending)?;
    sync_dir(&instance.bin)?;
    let result = (|| {
        if running {
            systemctl(&["stop", &unit_name(settings)])?;
        }
        atomic_file(&path, &mut File::open(&candidate)?, 0o700)?;
        if restore {
            restore_unit(&saved, &unit)?;
        } else if unit.is_file() {
            write_unit(instance, &unit)?;
        }
        record["phase"] = json!("REPLACED");
        write_json(&pending.join("change.json"), &record)?;
        if digest(&path)? != expected || (!legacy && version(&path)? != next) {
            return fail("CLI_VERIFY_FAILED", 4);
        }
        restart(
            instance,
            settings,
            &unit,
            running,
            pending.join("agent.service").exists(),
        )?;
        record["phase"] = json!("VERIFIED");
        write_json(&pending.join("change.json"), &record)?;
        if saved.exists() {
            fs::rename(&saved, &retired)?;
            sync_dir(&instance.bin)?;
        }
        fs::rename(&pending, &saved)?;
        Ok::<_, Error>(())
    })();
    if let Err(error) = result {
        recover(instance, settings, &unit).map_err(|_| Error::new("CLI_RECOVERY_REQUIRED", 5))?;
        return Err(error);
    }
    sync_dir(&instance.bin)?;
    if retired.is_dir() {
        let _ = fs::remove_dir_all(retired);
    }
    report["updated"] = json!(true);
    Ok(report)
}

fn unit_hash(dir: &Path) -> Result<Option<String>> {
    let file = dir.join("agent.service");
    if file.is_symlink() {
        return fail("UNSAFE_PATH", 3);
    }
    file.try_exists()?.then(|| digest(&file)).transpose()
}
fn verify_unit(dir: &Path, record: &Value) -> Result<()> {
    if record["unitDigest"] != json!(unit_hash(dir)?) {
        return fail("CLI_UNIT_MISMATCH", 5);
    }
    Ok(())
}
fn restore_unit(dir: &Path, unit: &Path) -> Result<()> {
    let old = dir.join("agent.service");
    if old.is_file() {
        copy_private(&old, unit)?;
    } else if unit.try_exists()? {
        fs::remove_file(unit)?;
        sync_dir(unit.parent().unwrap())?;
    }
    Ok(())
}
fn restart(
    instance: &Instance,
    settings: &Settings,
    unit: &Path,
    running: bool,
    had_unit: bool,
) -> Result<()> {
    if had_unit || unit.exists() {
        systemctl(&["daemon-reload"])?;
    }
    if running && !unit.is_file() {
        return fail("CLI_UNIT_MISMATCH", 5);
    }
    if !running {
        return Ok(());
    }
    let heartbeat = instance.root.join("bridge/status/heartbeat.json");
    let before = fs::read(&heartbeat).ok();
    let name = unit_name(settings);
    systemctl(&["start", &name])?;
    for _ in 0..25 {
        if let Ok(now) = fs::read(&heartbeat)
            && Some(&now) != before.as_ref()
            && serde_json::from_slice::<Value>(&now)
                .is_ok_and(|v| v["instanceId"] == settings.instance_id)
            && systemctl(&["is-active", "--quiet", &name]).is_ok()
        {
            return Ok(());
        }
        thread::sleep(Duration::from_secs(1));
    }
    fail("AGENT_HEARTBEAT_TIMEOUT", 4)
}
fn recover(instance: &Instance, settings: &Settings, unit: &Path) -> Result<()> {
    let pending = instance.bin.join(TRANSACTION);
    let old = pending.join("banira");
    let record: Value = read_json(&pending.join("change.json"))?;
    if record["instance"] != settings.instance_id
        || old.is_symlink()
        || record["oldDigest"] != digest(&old)?
    {
        return fail("CLI_RECOVERY_REQUIRED", 5);
    }
    verify_unit(&pending, &record)?;
    let running = record["running"]
        .as_bool()
        .ok_or_else(|| Error::new("CLI_RECOVERY_REQUIRED", 5))?;
    let had_unit = unit.exists();
    if had_unit && running {
        systemctl(&["stop", &unit_name(settings)])?;
    }
    let path = instance.bin.join("banira");
    atomic_file(&path, &mut File::open(old)?, 0o700)?;
    restore_unit(&pending, unit)?;
    restart(instance, settings, unit, running, had_unit)?;
    let retired = instance.bin.join(".cli-retired");
    if retired.exists() {
        fs::rename(retired, instance.bin.join("previous-cli"))?;
    }
    let discard = tempfile::tempdir_in(&instance.bin)?;
    fs::rename(&pending, discard.path().join("done"))?;
    sync_dir(&instance.bin)
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Compatibility {
    schema_version: u32,
    version: String,
    source_commit: String,
    minimum_cli: String,
    recommended_cli: String,
    agent_protocol: Protocol,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Protocol {
    minimum: u32,
    maximum: u32,
}

impl Compatibility {
    fn validate(&self, version: &str, commit: &str) -> Result<()> {
        if self.schema_version != 1
            || self.version != version
            || self.source_commit != commit
            || self.recommended_cli != version
            || tag(&self.minimum_cli)? > tag(version)?
            || self.agent_protocol.minimum == 0
            || self.agent_protocol.minimum > self.agent_protocol.maximum
        {
            return fail("COMPATIBILITY_INVALID", 3);
        }
        Ok(())
    }
    fn supports(&self, cli: &str) -> Result<bool> {
        Ok(tag(cli)? >= tag(&self.minimum_cli)?
            && tag(cli)?.major == tag(&self.version)?.major
            && (self.agent_protocol.minimum..=self.agent_protocol.maximum).contains(&1))
    }
}

fn compatibility(
    source: &Source,
    release: &crate::manifest::Manifest,
    args: &ReleaseArgs,
) -> Result<Compatibility> {
    let data = companion(source, release, args, "compatibility.json")?;
    let contract: Compatibility = serde_json::from_value(strict_json(&data)?)?;
    contract.validate(&release.version, &release.source_commit)?;
    Ok(contract)
}

fn running() -> String {
    format!(
        "v{}",
        option_env!("BANIRA_BUILD_VERSION").unwrap_or(env!("CARGO_PKG_VERSION"))
    )
}

fn installed(instance: &Instance) -> Result<String> {
    let path = instance.bin.join("banira");
    if path.is_symlink() || !is_elf(&path)? {
        return fail("CLI_VERSION_INVALID", 3);
    }
    version(&path)
}

pub(super) fn components(instance: &Instance, settings: &Settings) -> Value {
    let cli = installed(instance).ok();
    let agent = running();
    let same = cli.as_ref() == Some(&agent);
    json!({"schemaVersion":1,"instanceId":settings.instance_id,"cli":cli,"agent":agent,
        "protocol":1,"compatible":same,"sampledAt":crate::host::now()})
}

pub fn check_all(
    instance: &Instance,
    settings: &Settings,
    old: &crate::host::Release,
    channel: Channel,
    required: bool,
) -> Result<(Value, u8)> {
    let source = Source::new(instance, required || settings.require_attestation)?;
    let args = ReleaseArgs::default();
    let release = source.manifest(&args, channel)?;
    let app = tag(&old.version)?;
    let next = tag(&release.version)?;
    let cli = installed(instance)?;
    let arch = match std::env::consts::ARCH {
        "x86_64" => "amd64",
        "aarch64" => "arm64",
        _ => return fail("CLI_PLATFORM", 3),
    };
    let image = old
        .variant
        .as_deref()
        .and_then(|variant| release.image(variant));
    if next == app
        && old
            .digest
            .as_ref()
            .is_some_and(|d| image.is_none_or(|i| &i.digest != d))
    {
        return fail("PUBLISHED_DIGEST_CHANGED", 3);
    }
    let asset = cli_index(&source, &release, &args, arch)?;
    if tag(&cli)? == next && digest(&instance.bin.join("banira"))? != asset.sha256 {
        return fail("CLI_VERSION_COLLISION", 3);
    }
    let contract = (next >= tag("v0.6.0-0")?)
        .then(|| compatibility(&source, &release, &args))
        .transpose()?;
    let compatible = contract.as_ref().map(|c| c.supports(&cli)).transpose()?;
    let path = instance.root.join("bridge/status/components.json");
    let snapshot: Value = read_json(&path).unwrap_or_default();
    let observed = snapshot["sampledAt"]
        .as_str()
        .and_then(|s| s.parse::<jiff::Timestamp>().ok());
    let fresh = snapshot["instanceId"] == settings.instance_id
        && snapshot["schemaVersion"] == 1
        && observed.is_some_and(|at| {
            (-5..=90).contains(&(jiff::Timestamp::now().as_second() - at.as_second()))
        });
    let agent = snapshot["agent"]
        .as_str()
        .filter(|v| fresh && tag(v).is_ok());
    let agent_ok = contract.as_ref().and_then(|c| {
        agent.map(|_| {
            snapshot["protocol"] == 1
                && (c.agent_protocol.minimum..=c.agent_protocol.maximum).contains(&1)
        })
    });
    let available = app < next || tag(&cli)? < next;
    let app_ok = next.major == app.major
        && app >= tag(&release.upgrade.minimum_version)?
        && !release.upgrade.manual_migration;
    Ok((
        json!({"schemaVersion":2,"checkedAt":crate::host::now(),"channel":channel.label(),"source":"official","available":available,
            "cli":{"current":cli,"candidate":release.version,"compatible":compatible,"sha256":asset.sha256,"minimum":contract.map(|c|c.minimum_cli)},
            "agent":{"current":agent,"candidate":release.version,"compatible":agent_ok,"sampledAt":fresh.then_some(observed.map(|v|v.to_string()))},
            "application":{"current":old.version,"candidate":release.version,"digest":image.map(|i|&i.digest),"compatible":app_ok}
        }),
        if available { 0 } else { 2 },
    ))
}

pub(crate) fn coordinated(
    instance: &Instance,
    settings: &Settings,
    source: &Source,
    release: &crate::manifest::Manifest,
    args: &ReleaseArgs,
    arch: &str,
    preview: bool,
) -> Result<Value> {
    if !preview && crate::transaction::phase(&crate::operations::journal(instance)?) != "STAGED" {
        return fail("TRANSACTION_ACTIVE", 5);
    }
    let contract = compatibility(source, release, args)?;
    if !contract.supports(&running())? {
        return fail("UPGRADE_CLI_FIRST", 3);
    }
    let asset = cli_index(source, release, args, arch)?;
    let scratch = tempfile::tempdir_in(&instance.bin)?;
    let path = if let Some(file) = &args.manifest {
        file.with_file_name(&asset.name)
    } else {
        source.cli_artifact(&release.version, &asset, scratch.path())?
    };
    if fs::symlink_metadata(&path)?.len() != asset.size {
        return fail("DOWNLOAD_LENGTH", 3);
    }
    let checksum = scratch.path().join("verified.sha256");
    crate::host::atomic(&checksum, asset.sha256.as_bytes(), 0o600)?;
    let options = UpgradeCli {
        yes: !preview,
        dry_run: preview,
        version: Some(release.version.clone()),
        from: Some(path),
        checksum: Some(checksum),
        proof: args.proof.clone(),
        trusted_root: args.trusted_root.clone(),
        ..Default::default()
    };
    let mut result = replace_locked(instance, settings, &options, source.attest)?;
    result["source"] = json!(if args.manifest.is_some() {
        "local"
    } else {
        "official"
    });
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn compatibility_is_bound_to_version_revision_and_protocol() {
        let mut policy = Compatibility {
            schema_version: 1,
            version: "v0.6.0".into(),
            source_commit: "a".repeat(64),
            minimum_cli: "v0.5.1".into(),
            recommended_cli: "v0.6.0".into(),
            agent_protocol: Protocol {
                minimum: 1,
                maximum: 1,
            },
        };
        assert!(policy.validate("v0.6.0", &"a".repeat(64)).is_ok());
        assert!(policy.validate("v0.6.1", &"a".repeat(64)).is_err());
        assert!(policy.validate("v0.6.0", &"b".repeat(64)).is_err());
        assert!(!policy.supports("v0.5.0").unwrap());
        assert!(policy.supports("v0.5.1").unwrap());
        policy.agent_protocol = Protocol {
            minimum: 2,
            maximum: 2,
        };
        assert!(!policy.supports("v0.6.0").unwrap());
    }
}
