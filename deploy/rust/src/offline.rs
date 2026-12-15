//! The outer archive is a transport. Each inner directory remains an ordinary
//! v1/v2 bundle and must independently pass the native OCI and release checks.
use crate::{
    bundle::{self, Bundle, Proxy},
    host::{Docker, Error, Instance, Result, fail, free_space, read_json, read_text, sync_dir},
    manifest::{hex, sha256, tag},
    source::Source,
};
mod storage;
use clap::Subcommand;
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::io::{self, Read};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};

const MANIFEST: &str = "offline-manifest.json";
const MODES: [&str; 3] = ["managed", "dns", "external"];
const MAX_FILES: usize = 640;
const MAX_EXPANDED: u64 = 6 * 1024 * 1024 * 1024;
const MAX_ARCHIVE: u64 = 2 * 1024 * 1024 * 1024 - 1;

#[derive(Subcommand)]
pub enum Action {
    /// Pack an already verified v1 directory as deterministic, content-addressed v2.
    Compact {
        path: PathBuf,
        /// Only include changes from this verified v0.5.1 tree.
        #[arg(long)]
        base: Option<PathBuf>,
        /// Existing private destination directory, outside the input package.
        #[arg(long)]
        output: PathBuf,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
    /// Verify and import exactly one entry point. DNS issuance still needs connectivity.
    Import {
        path: PathBuf,
        #[arg(long, value_enum, default_value = "managed")]
        ingress_mode: Proxy,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
    /// Install from a fixed package with internal HTTPS by default.
    #[command(name = "install")]
    Deploy {
        path: PathBuf,
        #[command(flatten)]
        options: Box<crate::operations::Install>,
    },
    /// Stage the matching package and check the existing deployment before switching.
    Upgrade {
        path: PathBuf,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
        #[arg(long)]
        dry_run: bool,
        #[arg(long)]
        yes: bool,
    },
    /// Check the complete package and all three inner bundles without Docker.
    Verify {
        path: PathBuf,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
    /// Verify the entire delta and installed base before entering the ordinary update transaction.
    ApplyDelta {
        archive: PathBuf,
        #[arg(long)]
        base: PathBuf,
        #[arg(long)]
        checksum: PathBuf,
        #[arg(long)]
        proof: Option<PathBuf>,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
        #[arg(long)]
        dry_run: bool,
        #[arg(long)]
        yes: bool,
    },
    /// Restore v1, v2 or a delta bound to an explicitly supplied base.
    Unpack {
        archive: PathBuf,
        #[arg(long)]
        base: Option<PathBuf>,
        #[arg(long)]
        checksum: PathBuf,
        #[arg(long)]
        output: PathBuf,
        #[arg(long)]
        proof: Option<PathBuf>,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Identity {
    sha256: String,
    size: u64,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Package {
    schema_version: u8,
    version: String,
    source_commit: String,
    arch: String,
    variant: String,
    modes: Vec<String>,
    images: Value,
    files: BTreeMap<String, Identity>,
}

impl Package {
    fn name(&self) -> String {
        format!(
            "banira-offline-{}{}-{}",
            self.version,
            if self.variant == "pg18" { "-pg18" } else { "" },
            self.arch
        )
    }

    fn load(dir: &Path) -> Result<Self> {
        if dir.is_symlink() || !dir.is_dir() {
            return fail("UNSAFE_OFFLINE_PATH", 3);
        }
        let pkg: Self = read_json(&dir.join(MANIFEST))
            .map_err(|_| Error::new("INVALID_OFFLINE_MANIFEST", 3))?;
        let arch = match std::env::consts::ARCH {
            "x86_64" => "amd64",
            "aarch64" => "arm64",
            _ => return fail("UNSUPPORTED_PLATFORM", 3),
        };
        if pkg.arch != arch {
            return fail("WRONG_ARCHITECTURE", 3);
        }
        if pkg.schema_version != 1
            || !matches!(pkg.variant.as_str(), "base" | "pg18")
            || pkg.modes != MODES
            || tag(&pkg.version).is_err()
            || pkg.files.len() >= MAX_FILES
        {
            return fail("INVALID_OFFLINE_MANIFEST", 3);
        }
        Ok(pkg)
    }

    fn check_tree(&self, dir: &Path) -> Result<()> {
        let cli = format!("banira-linux-{}", self.arch);
        let mut required = BTreeSet::from([
            "install.sh".to_string(),
            "README.md".into(),
            "cli-manifest.json".into(),
            format!("{cli}.sha256"),
            "native-evidence.json".into(),
            "verification.json".into(),
            format!("{cli}.spdx.json"),
        ]);
        for image in [&self.variant[..], "caddy", "caddy-dns"] {
            for report in ["spdx", "vulnerabilities"] {
                required.insert(format!("banira-{image}-{}.{report}.json", self.arch));
            }
        }
        let mut todo = vec![dir.to_owned()];
        let mut count = 0;
        let mut total = 0u64;
        while let Some(folder) = todo.pop() {
            for entry in fs::read_dir(folder)? {
                let entry = entry?;
                let path = entry.path();
                let name = path
                    .strip_prefix(dir)
                    .ok()
                    .and_then(Path::to_str)
                    .ok_or_else(unsafe_path)?;
                let meta = fs::symlink_metadata(&path)?;
                if !safe_name(name) {
                    return Err(unsafe_path());
                }
                if meta.is_dir() {
                    if !self
                        .files
                        .keys()
                        .any(|file| file.starts_with(&format!("{name}/")))
                    {
                        return Err(unsafe_path());
                    }
                    todo.push(path);
                    continue;
                }
                if !meta.is_file() || meta.nlink() != 1 {
                    return Err(unsafe_path());
                }
                if name == MANIFEST {
                    continue;
                }
                if !required.remove(name)
                    && !MODES.iter().any(|m| name.starts_with(&format!("{m}/")))
                {
                    return fail("UNEXPECTED_OFFLINE_FILE", 3);
                }
                count += 1;
                total = total.saturating_add(meta.len());
                if total > MAX_EXPANDED || count >= MAX_FILES || meta.len() == 0 {
                    return fail("OFFLINE_SIZE_LIMIT", 3);
                }
                let identity = self
                    .files
                    .get(name)
                    .ok_or_else(|| Error::new("UNEXPECTED_OFFLINE_FILE", 3))?;
                if meta.len() != identity.size || sha256(File::open(&path)?)? != identity.sha256 {
                    return fail("OFFLINE_DIGEST_MISMATCH", 3);
                }
            }
        }
        if count != self.files.len() || !required.is_empty() {
            return fail("OFFLINE_FILE_MISSING", 3);
        }
        let receipt: Value = read_json(&dir.join("cli-manifest.json"))?;
        let binary = &receipt["linux"][&self.arch];
        let expected = &self
            .files
            .get(&format!("managed/{cli}"))
            .ok_or_else(|| Error::new("OFFLINE_FILE_MISSING", 3))?;
        if receipt["schemaVersion"] != 1
            || receipt["version"] != self.version
            || receipt["sourceCommit"] != self.source_commit
            || binary["name"] != cli
            || binary["size"] != expected.size
            || binary["sha256"] != expected.sha256
            || read_text(&dir.join(format!("{cli}.sha256")), 256)?.trim()
                != format!("{}  {cli}", expected.sha256)
        {
            return fail("CLI_DIGEST_MISMATCH", 3);
        }
        let mut shared = vec![cli.as_str(), "release-manifest.json"];
        if !self.version.contains("-ci.") || dir.join("managed/release-provenance.jsonl").exists() {
            shared.push("release-provenance.jsonl");
            if !dir.join("dns/ingress-provenance.jsonl").is_file() {
                return fail("OFFLINE_PROOF_MISSING", 3);
            }
        }
        for item in shared {
            let common = self.files.get(&format!("managed/{item}"));
            if common.is_none()
                || MODES
                    .iter()
                    .any(|mode| self.files.get(&format!("{mode}/{item}")) != common)
            {
                return fail("OFFLINE_INPUT_MISMATCH", 3);
            }
        }
        let release: Value = read_json(&dir.join("managed/release-manifest.json"))?;
        if release["sourceCommit"] != self.source_commit {
            return fail("OFFLINE_INPUT_MISMATCH", 3);
        }
        Ok(())
    }

    fn verify(
        &self,
        instance: &Instance,
        dir: &Path,
        root: Option<&Path>,
        attest: bool,
        selected: Proxy,
    ) -> Result<Bundle> {
        self.check_tree(dir)?;
        // The inner format rejects parent components. Resolve only the caller's
        // container directory, never links or member paths within it.
        let dir = fs::canonicalize(dir)?;
        let mut result = None;
        for (name, mode) in MODES
            .into_iter()
            .zip([Proxy::Managed, Proxy::Dns, Proxy::External])
        {
            let checked =
                bundle::verify_bundle(instance, &dir.join(name), root, attest, &self.arch)?;
            let report = checked.summary();
            let pg = if self.variant == "base" {
                Value::Null
            } else {
                json!(18)
            };
            if report["version"] != self.version
                || report["pgMajor"] != pg
                || report["ingressMode"].as_str().unwrap_or("managed") != name
            {
                return fail("OFFLINE_VARIANT_MISMATCH", 3);
            }
            for (key, image) in [("application", "application"), ("caddy", name)] {
                if mode == Proxy::External && key == "caddy" {
                    continue;
                }
                let r = &report[key];
                if self.images[image]
                    != json!({"indexDigest":r["indexDigest"],"platformDigest":r["platformDigest"],"imageId":r["imageId"]})
                {
                    return fail("OFFLINE_IMAGE_IDENTITY", 3);
                }
            }
            if mode == selected {
                result = Some(checked);
            }
        }
        result.ok_or_else(|| Error::new("INVALID_OFFLINE_MANIFEST", 3))
    }
}

fn unsafe_path() -> Error {
    Error::new("UNSAFE_OFFLINE_PATH", 3)
}
fn safe_name(name: &str) -> bool {
    name.len() <= 255
        && name.split('/').all(|part| {
            !matches!(part, "" | "." | "..")
                && part.len() <= 128
                && part
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
        })
}

fn extract(input: impl Read, dir: &Path, base: &str) -> Result<()> {
    let mut archive = tar::Archive::new(input);
    let mut seen = BTreeSet::new();
    let mut total = 0_u64;
    for entry in archive.entries()?.raw(true) {
        let mut entry = entry?;
        let name = entry.path_bytes();
        let name = std::str::from_utf8(&name)
            .ok()
            .and_then(|value| value.strip_prefix(base))
            .and_then(|value| value.strip_prefix('/'))
            .filter(|value| safe_name(value))
            .ok_or_else(unsafe_path)?;
        if !entry.header().entry_type().is_file() || !seen.insert(name.to_owned()) {
            return Err(unsafe_path());
        }
        let size = entry.size();
        total = total.saturating_add(size);
        if size == 0 || size > MAX_ARCHIVE || total > MAX_EXPANDED || seen.len() > MAX_FILES {
            return fail("OFFLINE_SIZE_LIMIT", 3);
        }
        let target = dir.join(name);
        fs::create_dir_all(target.parent().unwrap())?;
        let mut file = File::options()
            .create_new(true)
            .write(true)
            .mode(
                if name == "install.sh"
                    || name.ends_with("/banira-linux-amd64")
                    || name.ends_with("/banira-linux-arm64")
                {
                    0o700
                } else {
                    0o600
                },
            )
            .open(target)?;
        if io::copy(&mut entry, &mut file)? != size {
            return fail("OFFLINE_TRUNCATED", 3);
        }
    }
    let mut padding = Vec::new();
    archive.into_inner().take(10241).read_to_end(&mut padding)?;
    if padding.len() > 10240 || padding.iter().any(|x| *x != 0) || !seen.contains(MANIFEST) {
        return fail("INVALID_OFFLINE_ARCHIVE", 3);
    }
    Ok(())
}

fn preflight(instance: &Instance, dir: &Path, pkg: &Package) -> Result<()> {
    let nearest = instance
        .root
        .ancestors()
        .find(|p| p.exists())
        .ok_or_else(unsafe_path)?;
    if free_space(nearest)? < 2 * 1024 * 1024 * 1024 {
        return fail("DISK_SPACE", 3);
    }
    let manifest = crate::manifest::Manifest::load(
        &crate::manifest::limited_file(
            &dir.join("managed/release-manifest.json"),
            crate::manifest::MAX_MANIFEST,
        )?,
        true,
    )?;
    if crate::manifest::utc(&manifest.published_at)?.as_second()
        > jiff::Timestamp::now().as_second() + 86400
    {
        return fail("SYSTEM_CLOCK_BEHIND_RELEASE", 3);
    }
    let docker = Docker::new(instance, "banira-preflight")?;
    if docker.preflight(Some(&manifest))? != pkg.arch {
        return fail("WRONG_ARCHITECTURE", 3);
    }
    Ok(())
}

fn import(
    instance: &Instance,
    dir: &Path,
    root: Option<&Path>,
    attest: bool,
    mode: Proxy,
) -> Result<Value> {
    let pkg = Package::load(dir)?;
    if instance.config.join("instance.json").exists() {
        let settings = instance.settings()?;
        if settings.postgres_major != (pkg.variant == "pg18").then_some(18) {
            return fail("OFFLINE_VARIANT_MISMATCH", 3);
        }
        crate::transaction::assert_idle(instance)?;
    }
    preflight(instance, dir, &pkg)?;
    let bundle = pkg.verify(instance, dir, root, attest, mode)?;
    let selected = match mode {
        Proxy::Managed => "managed",
        Proxy::Dns => "dns",
        Proxy::External => "external",
    };
    bundle.import(instance, &dir.join(selected), root)
}

fn install(
    instance: &Instance,
    dir: &Path,
    mut opts: crate::operations::Install,
    attest: bool,
) -> Result<Value> {
    let pkg = Package::load(dir)?;
    if instance.config.join("instance.json").exists()
        || instance.root.join("deploy/compose.yaml").exists()
    {
        return fail("INSTANCE_EXISTS", 3);
    }
    let pg = (pkg.variant == "pg18").then_some(18);
    if opts.pg_major.is_some() && opts.pg_major != pg || pg.is_none() && opts.env_file.is_some() {
        return fail("OFFLINE_VARIANT_MISMATCH", 3);
    }
    opts.pg_major = pg;
    if pg.is_some() {
        let path = opts
            .env_file
            .as_ref()
            .ok_or_else(|| Error::new("POSTGRES_ENV_FILE_REQUIRED", 3))?;
        let contents = crate::host::secure_file(path, 65536, None)?;
        if path.metadata()?.mode() & 0o077 != 0
            || !std::str::from_utf8(&contents).is_ok_and(|text| {
                text.lines()
                    .any(|line| line.trim_start().starts_with("BANIRA_DATABASE_URL="))
            })
        {
            return fail("PRIVATE_POSTGRES_ENV_REQUIRED", 3);
        }
    }
    let src = &mut opts.release;
    if src.archive.is_some()
        || src.manifest.is_some()
        || src.proof.is_some()
        || src.local_build
        || src.ingress_manifest.is_some()
        || src.ingress_proof.is_some()
        || src.version.as_ref().is_some_and(|v| *v != pkg.version)
    {
        return fail("OFFLINE_SOURCE_PINNED", 3);
    }
    src.offline = true;
    src.version = Some(pkg.version.clone());
    let mode = match opts
        .https
        .tls_mode
        .get_or_insert(crate::tls::Mode::Internal)
    {
        crate::tls::Mode::Custom | crate::tls::Mode::Internal => Proxy::Managed,
        crate::tls::Mode::External => Proxy::External,
        crate::tls::Mode::Public => {
            instance.policy.allow_acme()?;
            Proxy::Managed
        }
        crate::tls::Mode::Dns => {
            instance.policy.allow_acme()?;
            Proxy::Dns
        }
    };
    if !opts.dry_run && !opts.yes {
        return fail("CONFIRMATION_REQUIRED", 3);
    }
    preflight(instance, dir, &pkg)?;
    let plan = crate::operations::plan_install(instance, &opts)?;
    let docker = Docker::new(instance, &opts.project)?;
    plan.check_offline(&docker)?;
    let root = opts.release.trusted_root.as_deref();
    let bundle = pkg.verify(instance, dir, root, attest, mode)?;
    if opts.dry_run {
        return Ok(plan.summary);
    }
    let folder = match mode {
        Proxy::Managed => "managed",
        Proxy::Dns => "dns",
        Proxy::External => "external",
    };
    bundle.import(instance, &dir.join(folder), root)?;
    let mut report = crate::operations::install(instance, &opts, plan, attest)?;
    let settings = instance.settings()?;
    report["origins"] = json!(settings.layout.origins);
    report["root"] = json!(instance.root);
    report["cli"] = json!(instance.bin.join("banira"));
    report["check"] = json!([instance.bin.join("banira"), "doctor"]);
    Ok(report)
}

fn upgrade(
    instance: &Instance,
    base: Option<&storage::Base>,
    dir: &Path,
    trusted: Option<&Path>,
    attest: bool,
    preview: bool,
    yes: bool,
) -> Result<Value> {
    use crate::transaction::{self, Approval, Update};
    if !preview && !yes {
        return fail("CONFIRMATION_REQUIRED", 3);
    }
    let settings = instance.settings()?;
    let _lock = crate::host::lock(&settings.project)?;
    let settings = instance.settings()?;
    transaction::assert_idle(instance)?;
    let old = instance.release(None)?;
    if let Some(base) = base
        && (base.version != old.version
            || old.digest.is_none()
            || old.digest.as_deref() != base.images["application"]["indexDigest"].as_str())
    {
        return fail("DELTA_INSTANCE_MISMATCH", 3);
    }
    let mode = bundle::instance_proxy(instance)?;
    let pkg = Package::load(dir)?;
    if settings.postgres_major != (pkg.variant == "pg18").then_some(18) {
        return fail("OFFLINE_VARIANT_MISMATCH", 3);
    }
    if old.version == pkg.version {
        pkg.verify(instance, dir, trusted, attest, mode)?;
        return Ok(json!({"phase":"IDLE","current":old.version,"available":false}));
    }
    if tag(&pkg.version)? < tag(&old.version)? {
        return fail("UNSUPPORTED_UPGRADE", 3);
    }
    crate::tls::check_existing_acme(instance, &settings.layout.origins)?;
    import(instance, dir, trusted, attest, mode)?;
    let mut update = Update {
        release: crate::source::ReleaseArgs {
            offline: true,
            version: Some(pkg.version),
            ..Default::default()
        },
        dry_run: true,
        ..Default::default()
    };
    let docker = Docker::new(instance, &settings.project)?;
    let (plan, _) = transaction::update(
        &docker,
        &old,
        &settings,
        &update,
        attest,
        Approval::default(),
    )?;
    if preview {
        return Ok(plan);
    }
    update.dry_run = false;
    Ok(transaction::update(
        &docker,
        &old,
        &settings,
        &update,
        attest,
        Approval::default(),
    )?
    .0)
}

pub fn execute(instance: &Instance, action: &Action, required: bool) -> Result<Value> {
    let attest = required || instance.settings().is_ok_and(|s| s.require_attestation);
    match action {
        Action::Compact {
            path,
            base,
            output,
            trusted_root,
        } => storage::compact(
            instance,
            path,
            output,
            base.as_deref(),
            trusted_root.as_deref(),
            attest,
        ),
        Action::Deploy { path, options } => {
            install(instance, path, options.as_ref().clone(), attest)
        }
        Action::Import {
            path,
            ingress_mode,
            trusted_root,
        } => import(
            instance,
            path,
            trusted_root.as_deref(),
            attest,
            *ingress_mode,
        ),
        Action::Upgrade {
            path,
            trusted_root,
            dry_run,
            yes,
        } => upgrade(
            instance,
            None,
            path,
            trusted_root.as_deref(),
            attest,
            *dry_run,
            *yes,
        ),
        Action::Verify { path, trusted_root } => {
            let pkg = Package::load(path)?;
            Ok(pkg
                .verify(
                    instance,
                    path,
                    trusted_root.as_deref(),
                    attest,
                    Proxy::Managed,
                )?
                .summary())
        }
        Action::ApplyDelta {
            archive,
            base,
            checksum,
            proof,
            trusted_root,
            dry_run,
            yes,
        } => {
            if !dry_run && !yes {
                return fail("CONFIRMATION_REQUIRED", 3);
            }
            let stage = tempfile::tempdir_in(&instance.cache)?;
            let output = stage.path().join("verified");
            let report = execute(
                instance,
                &Action::Unpack {
                    archive: archive.clone(),
                    base: Some(base.clone()),
                    checksum: checksum.clone(),
                    output: output.clone(),
                    proof: proof.clone(),
                    trusted_root: trusted_root.clone(),
                },
                attest,
            )?;
            let id: storage::Base = serde_json::from_value(report["base"].clone())?;
            upgrade(
                instance,
                Some(&id),
                &output,
                trusted_root.as_deref(),
                attest,
                *dry_run,
                *yes,
            )
        }
        Action::Unpack {
            archive,
            base,
            checksum,
            output,
            proof,
            trusted_root,
        } => {
            let basename = archive
                .file_name()
                .and_then(|s| s.to_str())
                .ok_or_else(unsafe_path)?;
            let prefix = basename
                .strip_suffix(".tar.gz")
                .filter(|s| safe_name(s))
                .ok_or_else(unsafe_path)?;
            let expected = read_text(checksum, 512)?;
            let (digest, name) = expected
                .trim_end()
                .split_once("  ")
                .ok_or_else(|| Error::new("INVALID_OFFLINE_CHECKSUM", 3))?;
            if !hex(digest, 64)
                || name != basename
                || !archive.is_file()
                || archive.is_symlink()
                || archive.metadata()?.len() > MAX_ARCHIVE
                || sha256(File::open(archive)?)? != digest
            {
                return fail("OFFLINE_DIGEST_MISMATCH", 3);
            }
            if output.try_exists()? || output.is_symlink() {
                return fail("OFFLINE_OUTPUT_EXISTS", 3);
            }
            let parent = output
                .parent()
                .filter(|s| !s.as_os_str().is_empty())
                .unwrap_or(Path::new("."));
            if free_space(parent)? < archive.metadata()?.len() {
                return fail("DISK_SPACE", 3);
            }
            let stage = tempfile::tempdir_in(parent)?;
            extract(
                flate2::read::MultiGzDecoder::new(File::open(archive)?),
                stage.path(),
                prefix,
            )?;
            let pkg = Package::load(stage.path())?;
            let is_delta = prefix.starts_with("banira-delta-");
            if is_delta != base.is_some() {
                return fail("DELTA_BASE_REQUIRED", 3);
            }
            let basis = base
                .as_ref()
                .map(|path| {
                    storage::Basis::load(instance, path, &pkg, trusted_root.as_deref(), attest)
                })
                .transpose()?;
            let compact = is_delta || prefix.starts_with("banira-cas-");
            let stage = if compact {
                let tree = tempfile::tempdir_in(parent)?;
                storage::restore(&pkg, stage.path(), tree.path(), prefix, basis.as_ref())?;
                tree
            } else {
                stage
            };
            if !compact && prefix != pkg.name() {
                return fail("OFFLINE_VARIANT_MISMATCH", 3);
            }
            if attest {
                if proof.is_none() || trusted_root.is_none() {
                    return fail("OFFLINE_ATTESTATION_REQUIRED", 3);
                }
                Source::new(instance, true)?.verify_proof(
                    archive,
                    &pkg.version,
                    proof.as_deref(),
                    trusted_root.as_deref(),
                )?;
            }
            let mut result = pkg
                .verify(
                    instance,
                    stage.path(),
                    trusted_root.as_deref(),
                    attest,
                    Proxy::Managed,
                )?
                .summary();
            if let Some(basis) = basis {
                result["base"] = json!(basis.id);
            }
            fs::rename(stage.path(), output)?;
            sync_dir(parent)?;
            Ok(result)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn archive_rejects_unsafe_members() {
        for path in [
            "a/../b",
            "//a",
            "/absolute",
            "a/b/",
            "a//b",
            "a/./b",
            "..",
            "a\\b",
        ] {
            assert!(!safe_name(path));
        }
        for kind in [
            tar::EntryType::Link,
            tar::EntryType::Symlink,
            tar::EntryType::Block,
            tar::EntryType::Fifo,
            tar::EntryType::Regular,
        ] {
            let mut data = tar::Builder::new(Vec::new());
            for _ in 0..2 {
                let mut h = tar::Header::new_ustar();
                h.set_entry_type(kind);
                h.set_size(1);
                h.set_cksum();
                data.append_data(&mut h, "test/offline-manifest.json", &b"x"[..])
                    .unwrap();
            }
            let stage = tempfile::tempdir().unwrap();
            assert_eq!(
                extract(data.into_inner().unwrap().as_slice(), stage.path(), "test")
                    .unwrap_err()
                    .code,
                "UNSAFE_OFFLINE_PATH"
            );
        }
    }
}
