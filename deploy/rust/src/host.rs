//! Private instance paths, shared project locking and bounded host process execution.

use crate::manifest::{IMAGE, Manifest, hex, limited_file, limited_read, strict_json, tag};
use jiff::Timestamp;
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::ffi::CString;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read};
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt, symlink};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::thread;
use std::time::Duration;
use tempfile::NamedTempFile;
use wait_timeout::ChildExt;

pub const SERVICES: [&str; 4] = ["app", "worker", "resources", "caddy"];
pub const MANAGE: [&str; 2] = ["python", "/opt/banira/scripts/manage.py"];
pub const HOST_JSON_BYTES: usize = 8 * 1024 * 1024;

pub type Result<T> = std::result::Result<T, Error>;

#[derive(Debug)]
pub struct Error {
    pub code: &'static str,
    pub exit: u8,
    pub message: &'static str,
    diagnostic: Option<Value>,
}

impl Error {
    pub fn new(code: &'static str, exit: u8) -> Self {
        Self {
            code,
            exit,
            message: code,
            diagnostic: None,
        }
    }

    pub fn with_message(code: &'static str, exit: u8, message: &'static str) -> Self {
        Self {
            code,
            exit,
            message,
            diagnostic: None,
        }
    }

    pub fn dto(&self) -> Value {
        let mut response =
            json!({"schemaVersion":1, "ok":false, "errorCode":self.code, "message":self.message});
        if let Some(diagnostic) = &self.diagnostic {
            response["diagnostic"] = diagnostic.clone();
        }
        response
    }

    pub fn diagnostic(mut self, diagnostic: Value) -> Self {
        self.diagnostic = Some(diagnostic);
        self
    }
}

impl From<io::Error> for Error {
    fn from(_: io::Error) -> Self {
        Self::with_message(
            "PREFLIGHT_OR_IO",
            3,
            "Release, deployment configuration or storage could not be verified.",
        )
    }
}

impl From<serde_json::Error> for Error {
    fn from(_: serde_json::Error) -> Self {
        io::Error::other("Invalid JSON").into()
    }
}

pub fn fail<T>(code: &'static str, exit: u8) -> Result<T> {
    Err(Error::new(code, exit))
}

pub fn private_umask() {
    // Set once at startup, before any threads are created.
    unsafe { libc::umask(0o077) };
}

pub fn random(bytes: usize) -> Result<String> {
    let mut data = vec![0u8; bytes];
    getrandom::fill(&mut data).map_err(|_| Error::new("ENTROPY_UNAVAILABLE", 4))?;
    Ok(data.iter().map(|byte| format!("{byte:02x}")).collect())
}

pub fn now() -> String {
    Timestamp::now().strftime("%Y-%m-%dT%H:%M:%SZ").to_string()
}

pub fn conform(value: &str, regex: &str, limit: usize) -> bool {
    value.len() <= limit
        && Regex::new(regex)
            .expect("static validation pattern")
            .is_match(value)
}

pub fn hostname(value: &str) -> Result<String> {
    let normalized = value.trim_end_matches('.').to_ascii_lowercase();
    let labels: Vec<_> = normalized.split('.').collect();
    if normalized.len() > 253
        || labels.len() < 2
        || !labels
            .last()
            .unwrap()
            .bytes()
            .any(|byte| byte.is_ascii_alphabetic())
        || !labels.iter().all(|label| {
            (1..=63).contains(&label.len())
                && label
                    .as_bytes()
                    .first()
                    .is_some_and(u8::is_ascii_alphanumeric)
                && label
                    .as_bytes()
                    .last()
                    .is_some_and(u8::is_ascii_alphanumeric)
                && label
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
        })
    {
        return Err(Error::with_message(
            "INVALID_DOMAIN",
            3,
            "Use a DNS hostname without a scheme, port or path",
        ));
    }
    Ok(normalized)
}

pub fn atomic(path: &Path, data: &[u8], mode: u32) -> Result<()> {
    let mut reader = data;
    atomic_file(path, &mut reader, mode)
}

pub fn atomic_file(path: &Path, input: &mut impl Read, mode: u32) -> Result<()> {
    let directory = path.parent().ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let mut temporary = NamedTempFile::new_in(directory)?;
    io::copy(input, temporary.as_file_mut())?;
    temporary
        .as_file()
        .set_permissions(fs::Permissions::from_mode(mode))?;
    temporary.as_file().sync_all()?;
    temporary.persist(path).map_err(|failure| failure.error)?;
    sync_dir(directory)
}

pub fn sync_dir(directory: &Path) -> Result<()> {
    File::open(directory)?.sync_all()?;
    Ok(())
}

pub fn write_json(path: &Path, value: &impl Serialize) -> Result<()> {
    write_json_mode(path, value, 0o600)
}

pub fn write_json_mode(path: &Path, value: &impl Serialize, mode: u32) -> Result<()> {
    let mut serialized = serde_json::to_vec_pretty(value)?;
    serialized.push(b'\n');
    atomic(path, &serialized, mode)
}

pub fn secure_file(path: &Path, limit: usize, owner: Option<u32>) -> Result<Vec<u8>> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file()
        || meta.nlink() != 1
        || meta.mode() & 0o022 != 0
        || owner.is_some_and(|uid| meta.uid() != uid)
        || meta.len() == 0
        || meta.len() > limit as u64
    {
        return fail("UNSAFE_FILE", 3);
    }
    Ok(limited_read(file, limit)?)
}

pub fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T> {
    Ok(serde_json::from_value(strict_json(&secure_file(
        path,
        HOST_JSON_BYTES,
        None,
    )?)?)?)
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct Release {
    pub version: String,
    pub mode: String,
    pub digest: Option<String>,
    pub schema: Option<String>,
    pub variant: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub archive_digest: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub legacy_image: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub local_images: Option<crate::bundle::LocalImages>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub dns_image: Option<crate::dns::Image>,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct Layout {
    pub origins: BTreeMap<String, String>,
    pub volumes: BTreeMap<String, String>,
    pub database: String,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Settings {
    pub instance_id: String,
    pub project: String,
    pub require_attestation: bool,
    #[serde(flatten)]
    pub layout: Layout,
    #[serde(flatten)]
    pub extra: BTreeMap<String, Value>,
}

#[derive(Clone, Debug)]
pub struct Instance {
    pub policy: crate::policy::Policy,
    pub root: PathBuf,
    pub config: PathBuf,
    pub releases: PathBuf,
    pub backups: PathBuf,
    pub state: PathBuf,
    pub history: PathBuf,
    pub cache: PathBuf,
    pub bin: PathBuf,
    pub current: PathBuf,
    pub envfile: PathBuf,
    pub journal: PathBuf,
}

impl Instance {
    pub fn new(root: &Path) -> Result<Self> {
        let root = fs::canonicalize(root).or_else(|error| {
            if error.kind() == io::ErrorKind::NotFound {
                std::path::absolute(root)
            } else {
                Err(error)
            }
        })?;
        Ok(Self {
            policy: Default::default(),
            config: root.join("config"),
            releases: root.join("releases"),
            backups: root.join("backups"),
            state: root.join("state"),
            history: root.join("state/operations"),
            cache: root.join("cache"),
            bin: root.join("bin"),
            current: root.join("current"),
            envfile: root.join("config/.env"),
            journal: root.join("state/transaction.json"),
            root,
        })
    }

    pub fn initialize(&self) -> Result<()> {
        for directory in [
            &self.root,
            &self.config,
            &self.releases,
            &self.backups,
            &self.state,
            &self.history,
            &self.cache,
            &self.bin,
        ] {
            if directory.is_symlink() {
                return fail("UNSAFE_PATH", 3);
            }
            fs::create_dir_all(directory)?;
        }
        Ok(())
    }

    pub fn settings(&self) -> Result<Settings> {
        let settings = read_json::<Settings>(&self.config.join("instance.json")).map_err(|_| {
            Error::with_message(
                "NOT_MANAGED",
                3,
                "Run banira install or banira adopt for this instance",
            )
        })?;
        if !hex(&settings.instance_id, 32) || !project_name(&settings.project) {
            return fail("NOT_MANAGED", 3);
        }
        if settings.layout.database != "sqlite" {
            return fail("UNSUPPORTED_DATABASE", 3);
        }
        Ok(settings)
    }

    pub fn release(&self, version: Option<&str>) -> Result<Release> {
        let current;
        let version = match version {
            Some(version) => version,
            None => {
                current = fs::canonicalize(&self.current)?;
                if current.parent() != Some(self.releases.as_path()) {
                    return fail("INVALID_CURRENT", 3);
                }
                current
                    .file_name()
                    .and_then(|name| name.to_str())
                    .ok_or_else(|| Error::new("INVALID_CURRENT", 3))?
            }
        };
        tag(version)?;
        let record: Release = read_json(&self.state.join(format!("{version}.json")))?;
        if record.version != version
            || record.variant.as_deref().is_some_and(|v| v != "base")
            || !matches!(record.mode.as_str(), "legacy" | "image" | "archive")
        {
            return fail("INVALID_RELEASE_STATE", 3);
        }
        Ok(record)
    }

    pub fn record(&self, release: &Release) -> Result<()> {
        tag(&release.version)?;
        write_json(
            &self.state.join(format!("{}.json", release.version)),
            release,
        )
    }

    pub fn switch(&self, version: &str) -> Result<()> {
        tag(version)?;
        if !self
            .releases
            .join(version)
            .join("deploy/compose.yaml")
            .is_file()
        {
            return fail("RELEASE_NOT_STAGED", 4);
        }
        let temp = tempfile::tempdir_in(&self.root)?;
        let link = temp.path().join("next");
        symlink(Path::new("releases").join(version), &link)?;
        fs::rename(link, &self.current)?;
        sync_dir(&self.root)
    }

    pub fn install_cli(&self, replace: bool) -> Result<()> {
        let path = self.bin.join("banira");
        if replace || !path.exists() {
            atomic_file(&path, &mut File::open(std::env::current_exe()?)?, 0o700)?;
        }
        Ok(())
    }
}

pub fn project_name(project: &str) -> bool {
    conform(project, r"^[a-z0-9][a-z0-9_-]*$", 60)
}

pub fn lock(project: &str) -> Result<File> {
    if !project_name(project) {
        return fail("INVALID_PROJECT", 3);
    }
    let file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(format!("/tmp/banira-compose-{project}.lock"))
        .map_err(|_| Error::new("INSTANCE_LOCKED", 3))?;
    if !file.metadata()?.is_file() || file.metadata()?.nlink() != 1 {
        return fail("INSTANCE_LOCKED", 3);
    }
    file.try_lock().map_err(|_| {
        Error::with_message(
            "INSTANCE_LOCKED",
            3,
            "Another operation owns this Compose project",
        )
    })?;
    Ok(file)
}

pub struct Run<'a> {
    pub seconds: u64,
    pub interactive: bool,
    pub input: Option<&'a File>,
    pub output: Option<&'a File>,
    pub limit: usize,
    pub project_lock: Option<&'a File>,
}

impl Default for Run<'_> {
    fn default() -> Self {
        Self {
            seconds: 180,
            interactive: false,
            input: None,
            output: None,
            limit: HOST_JSON_BYTES,
            project_lock: None,
        }
    }
}

impl Run<'_> {
    pub fn timeout(seconds: u64) -> Self {
        Self {
            seconds,
            ..Self::default()
        }
    }
}

/// Noninteractive children are isolated into a process group and forcibly stopped on timeout.
pub fn run(
    command: &mut Command,
    options: Run<'_>,
    unavailable: &'static str,
    failed: &'static str,
) -> Result<Vec<u8>> {
    if let Some(lock) = options.project_lock {
        let fd = lock.as_raw_fd();
        // A Docker command that survives an interrupted CLI still owns the project.
        unsafe {
            command.pre_exec(move || {
                if libc::fcntl(fd, libc::F_SETFD, 0) == -1 {
                    return Err(io::Error::last_os_error());
                }
                Ok(())
            });
        }
    }
    if !options.interactive {
        command
            .process_group(0)
            .stdin(match options.input {
                Some(file) => Stdio::from(file.try_clone()?),
                None => Stdio::null(),
            })
            .stdout(match options.output {
                Some(file) => Stdio::from(file.try_clone()?),
                None => Stdio::piped(),
            })
            // The CLI's stable diagnostic never prints untrusted tool errors or secrets.
            .stderr(Stdio::null());
    }
    let mut child = command.spawn().map_err(|_| Error::new(unavailable, 4))?;
    let output = child.stdout.take();
    let reader = output.map(|pipe| {
        thread::spawn(move || {
            let mut stream = pipe;
            let mut raw = Vec::new();
            (&mut stream)
                .take(options.limit as u64 + 1)
                .read_to_end(&mut raw)?;
            io::copy(&mut stream, &mut io::sink())?;
            if raw.len() > options.limit {
                return Err(io::Error::other("process output limit"));
            }
            Ok(raw)
        })
    });
    let status = child.wait_timeout(Duration::from_secs(options.seconds))?;
    if status.is_none() {
        if !options.interactive {
            // This is the dedicated group created above, with the spawned child's pid as pgid.
            unsafe { libc::kill(-(child.id() as i32), libc::SIGKILL) };
        } else {
            let _ = child.kill();
        }
        let _ = child.wait();
    }
    let result = reader
        .map(|reader| reader.join().map_err(|_| Error::new(failed, 4)))
        .transpose()?;
    match status {
        None => fail(unavailable, 4),
        Some(status) if !status.success() => fail(failed, 4),
        _ => result
            .unwrap_or(Ok(Vec::new()))
            .map_err(|_| Error::new(failed, 4)),
    }
}

#[derive(Clone, Copy, Default)]
pub struct Compose<'a> {
    pub directory: Option<&'a Path>,
    pub envfile: Option<&'a Path>,
    pub extra: Option<&'a Path>,
    pub restore_trial: bool,
}

pub struct Docker<'a> {
    pub instance: &'a Instance,
    pub project: &'a str,
}

impl<'a> Docker<'a> {
    pub fn new(instance: &'a Instance, project: &'a str) -> Result<Self> {
        if !project_name(project) {
            return fail("INVALID_PROJECT", 3);
        }
        Ok(Self { instance, project })
    }

    pub fn command() -> Command {
        let mut command = Command::new("docker");
        for (key, _) in std::env::vars_os() {
            let name = key.to_string_lossy();
            if name.starts_with("BANIRA_") || name.starts_with("COMPOSE_") {
                command.env_remove(key);
            }
        }
        command.env("COMPOSE_ANSI", "never");
        command
    }

    pub fn run(&self, args: &[&str], options: Run<'_>) -> Result<Vec<u8>> {
        run(
            Self::command().args(args),
            options,
            "DOCKER_UNAVAILABLE",
            "DOCKER_COMMAND_FAILED",
        )
    }

    pub fn text(&self, args: &[&str]) -> Result<String> {
        Ok(String::from_utf8_lossy(&self.run(args, Run::default())?)
            .trim()
            .to_string())
    }

    pub fn preflight(&self, manifest: Option<&Manifest>) -> Result<String> {
        let engine: Value = strict_json(&self.run(
            &["version", "--format", "{{json .Server}}"],
            Run::timeout(20),
        )?)?;
        let compose = self.text(&["compose", "version", "--short"])?;
        let pattern = Regex::new(r"^v?([0-9]+\.[0-9]+\.[0-9]+)").unwrap();
        for (actual, required) in [
            (
                engine["Version"].as_str().unwrap_or_default(),
                manifest.map_or("26.0.0", |item| &item.min_docker_engine),
            ),
            (
                compose.as_str(),
                manifest.map_or("2.40.3", |item| &item.min_compose_version),
            ),
        ] {
            let installed = pattern
                .captures(actual)
                .and_then(|caps| semver::Version::parse(&caps[1]).ok());
            if installed.is_none_or(|version| version < semver::Version::parse(required).unwrap()) {
                return fail("TOOLS_TOO_OLD", 3);
            }
        }
        let arch = engine["Arch"].as_str().unwrap_or_default();
        if engine["Os"] != "linux" || !matches!(arch, "amd64" | "arm64") {
            return fail("UNSUPPORTED_PLATFORM", 3);
        }
        Ok(arch.to_string())
    }

    pub fn container_ids(&self) -> Result<Vec<String>> {
        let data = self.text(&[
            "ps",
            "-aq",
            "--filter",
            &format!("label=com.docker.compose.project={}", self.project),
        ])?;
        Ok(data.lines().map(str::to_string).collect())
    }

    pub fn volumes(&self) -> Result<BTreeSet<String>> {
        Ok(self
            .text(&["volume", "ls", "--format", "{{.Name}}"])?
            .lines()
            .map(str::to_string)
            .collect())
    }

    pub fn image(&self, release: &Release) -> String {
        if let Some(images) = &release.local_images
            && let Ok(name) = images.application.name()
        {
            return name;
        }
        match release.mode.as_str() {
            "legacy" => release
                .legacy_image
                .as_deref()
                .unwrap_or("banira-server:local")
                .to_string(),
            "archive" => format!("banira-server:{}", release.version),
            _ => format!("{IMAGE}@{}", release.digest.as_deref().unwrap_or_default()),
        }
    }

    pub fn compose(
        &self,
        release: &Release,
        path: Compose<'_>,
        args: &[&str],
        options: Run<'_>,
    ) -> Result<Vec<u8>> {
        let released = self.instance.releases.join(&release.version).join("deploy");
        let directory = path.directory.unwrap_or(&released);
        let envfile = path.envfile.unwrap_or(&self.instance.envfile);
        let mut docker = Self::command();
        docker
            .args([
                "compose",
                "--project-name",
                self.project,
                "--project-directory",
            ])
            .arg(directory)
            .arg("--env-file")
            .arg(envfile)
            .arg("-f")
            .arg(directory.join("compose.yaml"));
        if release.mode != "legacy" || release.legacy_image.is_some() {
            let overlay = if release.mode == "image" {
                "compose.image.yaml"
            } else {
                "compose.local.yaml"
            };
            docker.arg("-f").arg(directory.join(overlay));
        }
        for layer in ["host", "site", "maintenance", "storage", "agent"] {
            let file = self.instance.config.join(format!("compose.{layer}.yaml"));
            if file.is_file() && (matches!(layer, "site" | "storage") || release.mode != "legacy") {
                docker.arg("-f").arg(file);
            }
        }
        if release
            .local_images
            .as_ref()
            .is_some_and(|images| images.caddy.is_some())
        {
            docker.arg("-f").arg(directory.join("compose.offline.yaml"));
        }
        if let Some(extra) = path.extra {
            docker.arg("-f").arg(extra);
        }
        let ingress_overlay = if path.restore_trial {
            None
        } else {
            crate::ingress::Ingress::load(self.instance)?
                .map(|ingress| ingress.overlay(self.instance, release, &self.image(release)))
                .transpose()?
        };
        if let Some(overlay) = &ingress_overlay {
            docker.arg("-f").arg(overlay.path());
        }
        let ops_overlay = if path.restore_trial {
            None
        } else {
            crate::ops::business_overlay(self, release)?
        };
        if let Some(overlay) = &ops_overlay {
            docker.arg("-f").arg(overlay.path());
        }
        docker.env("BANIRA_DEPLOYMENT_MODE", &release.mode).env(
            "BANIRA_RESOLVED_DIGEST",
            release.digest.as_deref().unwrap_or_default(),
        );
        if release.mode == "image" {
            docker.env("BANIRA_IMAGE", self.image(release));
        }
        run(
            docker.args(args),
            options,
            "DOCKER_UNAVAILABLE",
            "DOCKER_COMMAND_FAILED",
        )
    }

    pub fn call(&self, release: &Release, args: &[&str], seconds: u64) -> Result<Vec<u8>> {
        self.compose(release, Compose::default(), args, Run::timeout(seconds))
    }

    pub fn app(
        &self,
        release: &Release,
        source: &str,
        detached: bool,
        files: Compose<'_>,
    ) -> Result<Value> {
        let mut args = if detached {
            vec!["run", "--pull", "never", "--rm", "--no-deps", "-T", "app"]
        } else {
            vec!["exec", "-T", "app"]
        };
        args.extend(["python", "-c", source]);
        Ok(strict_json(&self.compose(
            release,
            files,
            &args,
            Run::timeout(120),
        )?)?)
    }

    pub fn services(&self, release: &Release) -> Result<Vec<Value>> {
        let raw = self.call(release, &["ps", "-a", "--format", "json"], 30)?;
        let output = String::from_utf8_lossy(&raw);
        let output = output.trim();
        let rows: Vec<Value> = if output.starts_with('[') {
            serde_json::from_slice(output.as_bytes())?
        } else {
            output
                .lines()
                .map(serde_json::from_str)
                .collect::<std::result::Result<_, _>>()?
        };
        Ok(rows.iter().filter(|item| item["Service"].as_str().is_some_and(|name| SERVICES.contains(&name) || name == crate::external::GATEWAY))
            .map(|item| json!({"Service":item["Service"],"State":item["State"],"Health":item["Health"],"Image":item["Image"]}))
            .collect())
    }

    pub fn pull(&self, image: &str) -> Result<()> {
        self.instance.policy.allow_download()?;
        self.run(&["pull", image], Run::timeout(900))?;
        Ok(())
    }

    pub fn space(&self, required: u64) -> Result<()> {
        let host = free_space(&self.instance.root)?;
        let docker = self.text(&["info", "--format", "{{.DockerRootDir}}"])?;
        let storage = free_space(Path::new(&docker)).ok();
        if host < required || storage.is_some_and(|available| available < required) {
            return Err(Error::with_message(
                "DISK_SPACE",
                3,
                "Insufficient space for the release and backup",
            ));
        }
        Ok(())
    }
}

pub fn free_space(path: &Path) -> Result<u64> {
    let path =
        CString::new(path.as_os_str().as_bytes()).map_err(|_| Error::new("UNSAFE_PATH", 3))?;
    // The system fills the statvfs structure before it is read.
    let mut state = std::mem::MaybeUninit::<libc::statvfs>::uninit();
    if unsafe { libc::statvfs(path.as_ptr(), state.as_mut_ptr()) } != 0 {
        return Err(io::Error::last_os_error().into());
    }
    let state = unsafe { state.assume_init() };
    Ok(state.f_bavail.saturating_mul(state.f_frsize))
}

pub fn read_text(path: &Path, limit: usize) -> Result<String> {
    String::from_utf8(limited_file(path, limit)?).map_err(|_| Error::new("INVALID_TEXT", 3))
}
