//! Portable files for a single architecture and database, verified before any docker load.

use crate::host::{
    Docker, Error, Instance, Result, fail, free_space, read_json, read_text, sync_dir, write_json,
};
use crate::manifest::{
    MAX_MANIFEST, Manifest, digest, hex, limited_file, limited_read, sha256, tag,
};
use crate::oci::{Receipt, Registry, Verified, verify};
use crate::source::{Channel, DOWNLOAD, ReleaseArgs, Source, copy_private};
use crate::{
    dns,
    ingress::{CertificateMode, Ingress},
};
use clap::{Args, Subcommand, ValueEnum};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File};
use std::path::{Component, Path, PathBuf};

const FILES: &str = "files.json";
const RELEASE: &str = "release-manifest.json";
const PROOF: &str = "release-provenance.jsonl";
const MAX_BUNDLE: u64 = 4 * 1024 * 1024 * 1024;
const README: &str = r#"# Banira offline deployment

On a Linux server with Docker and Compose, verify the bundle from trusted media
with Banira's native CLI, then import it into the target instance's cache:

    banira --root "$HOME/banira" bundle verify /media/banira-offline
    banira --root "$HOME/banira" bundle import /media/banira-offline
    banira --root "$HOME/banira" install --offline --version VERSION --tls-mode internal \
       --app-host school.example.edu --resource-host resources.example.net

Use the PostgreSQL variant with an existing, separately provisioned PostgreSQL 18
database, --pg-major 18, and a private --env-file. For an existing installation,
run update --offline --version VERSION --dry-run and then update --offline
--version VERSION --yes in a maintenance window. Copy the root CA fingerprint
and trust the certificate on managed learner devices before class.

If the host requires attestations, provide an independently trusted Sigstore
root with --trusted-root before verifying and importing. Preserve the official
release manifest and proof. No student data, credentials, or CA private keys
belong in this directory.
"#;

#[derive(Clone, Copy, ValueEnum)]
pub enum Arch {
    Amd64,
    Arm64,
}

impl Arch {
    pub fn label(self) -> &'static str {
        match self {
            Self::Amd64 => "amd64",
            Self::Arm64 => "arm64",
        }
    }
}

#[derive(Args)]
pub struct Create {
    #[arg(long)]
    pub version: String,
    #[arg(long, value_enum)]
    pub arch: Arch,
    #[arg(long)]
    pub pg_major: Option<u32>,
    #[arg(long)]
    pub output: PathBuf,
    #[arg(
        long,
        value_enum,
        help = "Ingress mode of the target instance (default: current instance or managed)"
    )]
    pub ingress_mode: Option<Proxy>,
    #[arg(
        long,
        help = "For historical releases without a CLI asset, include this verified native launcher"
    )]
    pub compatibility_cli: Option<PathBuf>,
}

#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize, ValueEnum)]
#[serde(rename_all = "lowercase")]
pub enum Proxy {
    #[default]
    Managed,
    External,
    Dns,
}

impl From<CertificateMode> for Proxy {
    fn from(mode: CertificateMode) -> Self {
        match mode {
            CertificateMode::External => Self::External,
            CertificateMode::Dns => Self::Dns,
            _ => Self::Managed,
        }
    }
}

pub fn instance_proxy(instance: &Instance) -> Result<Proxy> {
    Ok(Ingress::load(instance)?.map_or(Proxy::Managed, |ingress| ingress.tls_mode.into()))
}

#[derive(Subcommand)]
pub enum Action {
    /// Download the official release and selected OCI images for a disconnected school.
    Create(Create),
    /// Verify checksums, architecture and the official image identities.
    Verify {
        path: PathBuf,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
    /// Load verified local images and register their original digests.
    Import {
        path: PathBuf,
        #[arg(long)]
        trusted_root: Option<PathBuf>,
    },
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct LocalImages {
    pub application: Receipt,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub caddy: Option<Receipt>,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Inventory {
    schema_version: u32,
    version: String,
    arch: String,
    pg_major: Option<u32>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    ingress_mode: Option<Proxy>,
    files: BTreeMap<String, FileIdentity>,
}

#[derive(Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct FileIdentity {
    sha256: String,
    size: u64,
}

pub struct Bundle {
    manifest: Manifest,
    inventory: Inventory,
    app: Verified,
    caddy: Option<Verified>,
}

fn inventory(dir: &Path) -> Result<BTreeMap<String, FileIdentity>> {
    let mut files = BTreeMap::new();
    let mut directories = vec![dir.to_path_buf()];
    let mut bytes = 0u64;
    while let Some(path) = directories.pop() {
        for entry in fs::read_dir(&path)? {
            let entry = entry?;
            let file = entry.path();
            let name = file
                .strip_prefix(dir)
                .ok()
                .and_then(Path::to_str)
                .ok_or_else(|| Error::new("UNSAFE_BUNDLE_FILE", 3))?;
            let good_components = name.split('/').all(|part| {
                !part.is_empty()
                    && part.len() <= 128
                    && part.bytes().all(|byte| {
                        byte.is_ascii_alphanumeric() || matches!(byte, b'.' | b'-' | b'_')
                    })
            });
            if !good_components
                || file
                    .components()
                    .any(|component| matches!(component, Component::ParentDir))
            {
                return fail("UNSAFE_BUNDLE_FILE", 3);
            }
            if entry.file_type()?.is_dir() {
                if !matches!(
                    name,
                    "application"
                        | "application/blobs"
                        | "application/blobs/sha256"
                        | "caddy"
                        | "caddy/blobs"
                        | "caddy/blobs/sha256"
                ) {
                    return fail("UNSAFE_BUNDLE_FILE", 3);
                }
                directories.push(file);
            } else if entry.file_type()?.is_file() {
                if name == FILES {
                    continue;
                }
                let size = entry.metadata()?.len();
                bytes = bytes.saturating_add(size);
                if files.len() >= 200 || size == 0 || bytes > MAX_BUNDLE {
                    return fail("BUNDLE_SIZE_LIMIT", 3);
                }
                files.insert(
                    name.to_string(),
                    FileIdentity {
                        sha256: sha256(File::open(file)?)?,
                        size,
                    },
                );
            } else {
                return fail("UNSAFE_BUNDLE_FILE", 3);
            }
        }
    }
    Ok(files)
}

/// Only the historical Docker Hub image and the reviewed project build are
/// valid. A release archive cannot select another registry or redirect auth.
#[derive(Debug)]
pub struct ManagedImage {
    repository: &'static str,
    digest: String,
}

impl ManagedImage {
    pub fn from_compose(compose: &str) -> Result<Self> {
        let invalid = || Error::new("CADDY_IMAGE_UNPINNED", 3);
        let mut matches = compose.lines().filter_map(|line| {
            let image = line.trim().strip_prefix("image: ")?;
            if let Some(rest) = image.strip_prefix("caddy:") {
                Some(("caddy", rest))
            } else {
                let rest = image
                    .strip_prefix(crate::manifest::IMAGE)?
                    .strip_prefix(":proxy-")?;
                Some((crate::manifest::IMAGE, rest))
            }
        });
        let (repository, reference) = matches.next().ok_or_else(invalid)?;
        let (tag, hash) = reference.split_once('@').ok_or_else(invalid)?;
        if matches.next().is_some()
            || tag.is_empty()
            || tag.len() > 128
            || !tag
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
            || !digest(hash)
        {
            return Err(invalid());
        }
        Ok(Self {
            repository,
            digest: hash.to_owned(),
        })
    }

    pub fn reference(&self) -> String {
        format!("{}@{}", self.repository, self.digest)
    }

    pub fn export(
        &self,
        network: &crate::network::Network,
        dir: &Path,
        arch: &str,
    ) -> Result<Verified> {
        let registry = if self.repository == crate::manifest::IMAGE {
            Registry::application(network)?
        } else {
            Registry::official(network, false)?
        };
        registry.export(dir, &self.digest, None, arch)
    }
}

pub fn caddy_image(manifest: &Manifest, archive: &Path, scratch: &Path) -> Result<ManagedImage> {
    let temporary = tempfile::tempdir_in(scratch)?;
    let unpacked = manifest.unpack_archive(archive, temporary.path())?;
    ManagedImage::from_compose(&read_text(
        &unpacked.join("deploy/compose.yaml"),
        128 * 1024,
    )?)
}

fn elf(path: &Path, architecture: &str) -> Result<()> {
    use std::io::Read;
    let mut buffer = [0u8; 20];
    File::open(path)?.read_exact(&mut buffer)?;
    let id = u16::from_le_bytes([buffer[18], buffer[19]]);
    if buffer[..6] != [0x7f, b'E', b'L', b'F', 2, 1]
        || !matches!((architecture, id), ("amd64", 62) | ("arm64", 183))
    {
        return fail("WRONG_CLI_ARCHITECTURE", 3);
    }
    Ok(())
}

fn variant(pg: Option<u32>) -> String {
    pg.map_or_else(|| "base".into(), |major| format!("pg{major}"))
}

pub fn create(instance: &Instance, args: &Create, attestation: bool) -> Result<Value> {
    tag(&args.version)?;
    let mode = args.ingress_mode.unwrap_or(instance_proxy(instance)?);
    if mode == Proxy::External {
        crate::external::compatible_version(&args.version)?;
    }
    let output = &args.output;
    if output.exists() || output.is_symlink() {
        return fail("BUNDLE_OUTPUT_EXISTS", 3);
    }
    let parent = output
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    if free_space(parent)? < 2 * 1024 * 1024 * 1024 {
        return fail("DISK_SPACE", 3);
    }
    let source = Source::new(instance, attestation)?;
    let manifest = source.manifest(
        &ReleaseArgs {
            version: Some(args.version.clone()),
            ..ReleaseArgs::default()
        },
        Channel::Stable,
    )?;
    let work = tempfile::tempdir_in(parent)?;
    let dir = work.path().join("offline");
    fs::create_dir(&dir)?;
    let archive = source.archive(&manifest, &dir, None)?;
    let raw = limited_read(
        source.get(&format!("{DOWNLOAD}/{}/{RELEASE}", args.version))?,
        MAX_MANIFEST,
    )?;
    // The exact published bytes are necessary for later attestation verification.
    if serde_json::to_value(Manifest::load(&raw, true)?)? != serde_json::to_value(&manifest)? {
        return fail("PUBLISHED_MANIFEST_CHANGED", 3);
    }
    crate::host::atomic(&dir.join(RELEASE), &raw, 0o600)?;
    let proof = dir.join(PROOF);
    if let Ok(download) = source.get(&format!("{DOWNLOAD}/{}/{PROOF}", args.version)) {
        crate::host::atomic(&proof, &limited_read(download, 16 * 1024 * 1024)?, 0o600)?;
    }
    if attestation && !proof.is_file() {
        return fail("ATTESTATION_ASSET_MISSING", 3);
    }
    source.verify_proof(
        &dir.join(RELEASE),
        &args.version,
        proof.is_file().then_some(proof.as_path()),
        None,
    )?;
    let arch = args.arch.label();
    let cli = format!("banira-linux-{arch}");
    let binary = dir.join(&cli);
    if let Some(file) = &args.compatibility_cli {
        if args.version != "v0.3.0" || attestation {
            return fail("UNSUPPORTED_COMPATIBILITY_CLI", 3);
        }
        copy_private(file, &binary)?;
    } else {
        let address = format!("{DOWNLOAD}/{}/{cli}", args.version);
        let checksum = limited_read(source.get(&format!("{address}.sha256"))?, 1024)?;
        let checksum = String::from_utf8_lossy(&checksum);
        let expected = checksum
            .split_whitespace()
            .next()
            .filter(|value| hex(value, 64))
            .ok_or_else(|| Error::new("CLI_DIGEST_MISMATCH", 3))?;
        let binary_data = limited_read(source.get(&address)?, 64 * 1024 * 1024)?;
        if sha256(binary_data.as_slice())? != expected {
            return fail("CLI_DIGEST_MISMATCH", 3);
        }
        crate::host::atomic(&binary, &binary_data, 0o700)?;
        source.verify_proof(
            &binary,
            &args.version,
            proof.is_file().then_some(proof.as_path()),
            None,
        )?;
    }
    elf(&binary, arch)?;
    fs::set_permissions(&binary, std::os::unix::fs::PermissionsExt::from_mode(0o700))?;
    let selected = manifest
        .image(&variant(args.pg_major))
        .ok_or_else(|| Error::new("VARIANT_UNSUPPORTED", 3))?;
    Registry::application(&source.network)?.export(
        &dir.join("application"),
        &selected.digest,
        Some(&selected.platforms[arch]),
        arch,
    )?;
    match mode {
        Proxy::Managed => {
            caddy_image(&manifest, &archive, work.path())?.export(
                &source.network,
                &dir.join("caddy"),
                arch,
            )?;
        }
        Proxy::Dns => {
            let image = dns::cache_assets(&source, &manifest, &dir)?;
            Registry::dns(&source.network)?.export(
                &dir.join("caddy"),
                &image.digest,
                Some(&image.platforms[arch]),
                arch,
            )?;
        }
        Proxy::External => (),
    }
    let readme = README.replace("VERSION", &args.version);
    let readme = match mode {
        Proxy::Managed => readme,
        Proxy::External => {
            readme.replace("--tls-mode internal", "--tls-mode external")
                + "\nSet up the host reverse proxy and verify both HTTPS origins with banira doctor.\n"
        }
        Proxy::Dns => {
            readme.replace(
                "--tls-mode internal",
                "--tls-mode dns --dns-provider PROVIDER --dns-credentials /secure/dns.env",
            ) + "\nThe DNS image can be imported offline. Issuance and renewal require DNS API and ACME connectivity.\n"
        }
    };
    crate::host::atomic(&dir.join("README.txt"), readme.as_bytes(), 0o600)?;
    crate::host::atomic(
        &dir.join(format!("{}.sha256", manifest.archive.name)),
        format!("{}  {}\n", manifest.archive.sha256, manifest.archive.name).as_bytes(),
        0o600,
    )?;
    let records = inventory(&dir)?;
    write_json(
        &dir.join(FILES),
        &Inventory {
            schema_version: if mode == Proxy::Managed { 1 } else { 2 },
            version: args.version.clone(),
            arch: arch.into(),
            pg_major: args.pg_major,
            ingress_mode: (mode != Proxy::Managed).then_some(mode),
            files: records,
        },
    )?;
    fs::rename(dir, output)?;
    sync_dir(parent)?;
    Ok(json!({"version":args.version,"arch":arch,"pgMajor":args.pg_major,"bundle":output}))
}

pub fn verify_bundle(
    instance: &Instance,
    dir: &Path,
    trusted_root: Option<&Path>,
    attest: bool,
    architecture: &str,
) -> Result<Bundle> {
    if dir.is_symlink() || !dir.is_dir() {
        return fail("INVALID_BUNDLE", 3);
    }
    let stock: Inventory = read_json(&dir.join(FILES))?;
    if stock.arch != architecture {
        return fail("WRONG_ARCHITECTURE", 3);
    }
    let mode = match (stock.schema_version, stock.ingress_mode) {
        (1, None) => Proxy::Managed,
        (2, Some(mode @ (Proxy::External | Proxy::Dns))) => mode,
        _ => return fail("INVALID_BUNDLE_SCHEMA", 3),
    };
    if inventory(dir)? != stock.files {
        return fail("BUNDLE_DIGEST_MISMATCH", 3);
    }
    let manifest = Manifest::load(&limited_file(&dir.join(RELEASE), MAX_MANIFEST)?, true)?;
    if manifest.version != stock.version {
        return fail("MANIFEST_VERSION_MISMATCH", 3);
    }
    let cli = format!("banira-linux-{architecture}");
    let mut allowed = BTreeSet::from([
        RELEASE.to_string(),
        manifest.archive.name.clone(),
        format!("{}.sha256", manifest.archive.name),
        cli.clone(),
        "README.txt".into(),
    ]);
    let proof = dir.join(PROOF);
    if proof.is_file() {
        allowed.insert(PROOF.into());
    }
    if mode == Proxy::Dns {
        allowed.insert(dns::MANIFEST.into());
        if dir.join(dns::PROOF).is_file() {
            allowed.insert(dns::PROOF.into());
        }
    }
    let prefixes: &[_] = if mode == Proxy::External {
        &["application/"]
    } else {
        &["application/", "caddy/"]
    };
    for name in stock.files.keys() {
        let internal = prefixes.iter().any(|prefix| {
            name.strip_prefix(prefix).is_some_and(|rest| {
                matches!(rest, "index.json" | "platform.json")
                    || rest
                        .strip_prefix("blobs/sha256/")
                        .is_some_and(|hash| hex(hash, 64))
            })
        });
        if !internal && !allowed.contains(name) {
            return fail("UNEXPECTED_BUNDLE_FILE", 3);
        }
    }
    if attest && (trusted_root.is_none() || !proof.is_file()) {
        return fail("OFFLINE_ATTESTATION_REQUIRED", 3);
    }
    let source = Source::new(instance, attest)?;
    source.verify_proof(
        &dir.join(RELEASE),
        &stock.version,
        proof.is_file().then_some(proof.as_path()),
        trusted_root,
    )?;
    source.verify_proof(
        &dir.join(&cli),
        &stock.version,
        proof.is_file().then_some(proof.as_path()),
        trusted_root,
    )?;
    elf(&dir.join(cli), architecture)?;
    let archive = dir.join(&manifest.archive.name);
    manifest.verify_archive(&archive)?;
    let checksum = read_text(&dir.join(format!("{}.sha256", manifest.archive.name)), 1024)?;
    if checksum.split_whitespace().next() != Some(manifest.archive.sha256.as_str()) {
        return fail("BUNDLE_DIGEST_MISMATCH", 3);
    }
    let caddy = match mode {
        Proxy::Managed => {
            let scratch = tempfile::tempdir()?;
            let digest = caddy_image(&manifest, &archive, scratch.path())?.digest;
            Some(verify(&dir.join("caddy"), &digest, None, architecture)?)
        }
        Proxy::Dns => {
            let image = dns::bundle_image(&source, &manifest, dir, trusted_root)?;
            Some(verify(
                &dir.join("caddy"),
                &image.digest,
                Some(&image.platforms[architecture]),
                architecture,
            )?)
        }
        Proxy::External => {
            crate::external::compatible_version(&manifest.version)?;
            if dir.join("caddy").exists() {
                return fail("UNEXPECTED_BUNDLE_FILE", 3);
            }
            None
        }
    };
    let app = manifest
        .image(&variant(stock.pg_major))
        .ok_or_else(|| Error::new("VARIANT_UNSUPPORTED", 3))?;
    Ok(Bundle {
        app: verify(
            &dir.join("application"),
            &app.digest,
            Some(&app.platforms[architecture]),
            architecture,
        )?,
        caddy,
        manifest,
        inventory: stock,
    })
}

impl Bundle {
    pub fn summary(&self) -> Value {
        let mut report = json!({"verified":true,"version":self.manifest.version,"arch":self.inventory.arch,"pgMajor":self.inventory.pg_major,
            "application":self.app.receipt});
        if let Some(image) = &self.caddy {
            report["caddy"] = json!(image.receipt);
        }
        if let Some(mode) = self.inventory.ingress_mode {
            report["ingressMode"] = json!(mode);
        }
        report
    }

    pub fn import(
        self,
        instance: &Instance,
        dir: &Path,
        trusted_root: Option<&Path>,
    ) -> Result<Value> {
        instance.initialize()?;
        let _cache = cache_lock(instance)?;
        let docker = Docker::new(instance, "banira-offline-import")?;
        let arch = docker.preflight(Some(&self.manifest))?;
        if arch != self.inventory.arch {
            return fail("WRONG_ARCHITECTURE", 3);
        }
        let contents = self.summary();
        let application = self
            .app
            .load(&docker, &dir.join("application"), &instance.cache)?;
        let caddy = self
            .caddy
            .map(|image| image.load(&docker, &dir.join("caddy"), &instance.cache))
            .transpose()?;
        let received = cache_path(
            instance,
            &self.manifest.version,
            &variant(self.inventory.pg_major),
            self.inventory.ingress_mode.unwrap_or_default(),
        );
        fs::create_dir_all(&received)?;
        let source = Source::new(instance, false)?;
        let dest = received.join(&self.manifest.archive.name);
        copy_private(&dir.join(&self.manifest.archive.name), &dest)?;
        source.archive(&self.manifest, &received, Some(&dest))?;
        copy_private(&dir.join(RELEASE), &received.join(RELEASE))?;
        for asset in [PROOF, dns::MANIFEST, dns::PROOF] {
            let original = dir.join(asset);
            if original.is_file() {
                copy_private(&original, &received.join(asset))?;
            }
        }
        if let Some(root) = trusted_root {
            copy_private(root, &received.join("trusted-root.jsonl"))?;
        }
        write_json(
            &received.join("images.json"),
            &LocalImages { application, caddy },
        )?;
        Ok(contents)
    }
}

pub fn cache_path(instance: &Instance, version: &str, variant: &str, mode: Proxy) -> PathBuf {
    let base = instance.cache.join("offline").join(version).join(variant);
    match mode {
        Proxy::Managed => base,
        Proxy::External => base.join("external"),
        Proxy::Dns => base.join("dns"),
    }
}

pub fn cache_lock(instance: &Instance) -> Result<File> {
    let identity = sha256(instance.root.as_os_str().as_encoded_bytes())?;
    crate::host::lock(&format!("cache-{}", &identity[..40]))
}

pub fn stored_images(
    docker: &Docker<'_>,
    release: &crate::host::Release,
    arch: &str,
    mode: Proxy,
) -> Result<Option<LocalImages>> {
    let directory = cache_path(
        docker.instance,
        &release.version,
        release.variant.as_deref().unwrap_or("base"),
        mode,
    );
    if !directory.join("images.json").is_file() {
        return Ok(None);
    }
    let images: LocalImages = read_json(&directory.join("images.json"))?;
    if Some(images.application.index_digest.as_str()) != release.digest.as_deref()
        || images.application.architecture != arch
        || images
            .caddy
            .as_ref()
            .is_some_and(|caddy| caddy.architecture != arch)
        || images.caddy.is_none() != (mode == Proxy::External)
    {
        return fail("OFFLINE_IMAGE_IDENTITY", 3);
    }
    images.application.inspect(docker)?;
    if let Some(caddy) = &images.caddy {
        caddy.inspect(docker)?;
    }
    Ok(Some(images))
}

pub fn cached_args(
    instance: &Instance,
    args: &ReleaseArgs,
    postgres: Option<u32>,
    mode: Proxy,
) -> Result<ReleaseArgs> {
    if !args.offline || args.manifest.is_some() || args.archive.is_some() {
        return Ok(args.clone());
    }
    let version = args
        .version
        .as_deref()
        .ok_or_else(|| Error::new("OFFLINE_VERSION_REQUIRED", 3))?;
    tag(version)?;
    let directory = cache_path(instance, version, &variant(postgres), mode);
    let file = directory.join(RELEASE);
    if !file.is_file() {
        return fail("OFFLINE_BUNDLE_REQUIRED", 3);
    }
    let proof = directory.join(PROOF);
    let trusted = directory.join("trusted-root.jsonl");
    Ok(ReleaseArgs {
        manifest: Some(file),
        archive: Some(directory.join(crate::manifest::archive_name(version))),
        proof: args
            .proof
            .clone()
            .or_else(|| proof.is_file().then_some(proof)),
        trusted_root: args
            .trusted_root
            .clone()
            .or_else(|| trusted.is_file().then_some(trusted)),
        ..args.clone()
    })
}

pub fn attach_images(
    docker: &Docker<'_>,
    manifest: &Manifest,
    release: &mut crate::host::Release,
    args: &ReleaseArgs,
    arch: &str,
    source: &Source,
    mode: Proxy,
) -> Result<()> {
    if release.mode != "image" || (!args.offline && source.network.image_mirrors.is_empty()) {
        return Ok(());
    }
    release.local_images = stored_images(docker, release, arch, mode)?;
    if release.local_images.is_none() && !args.offline {
        let root = &docker.instance.cache;
        let scratch = tempfile::tempdir_in(root)?;
        let platform = manifest
            .image(release.variant.as_deref().unwrap_or("base"))
            .unwrap();
        let extracted = scratch.path().join("application");
        let application = Registry::application(&source.network)?
            .export(
                &extracted,
                &platform.digest,
                Some(&platform.platforms[arch]),
                arch,
            )?
            .load(docker, &extracted, root)?;
        let extracted = scratch.path().join("caddy");
        let caddy = match mode {
            Proxy::External => None,
            Proxy::Dns => {
                let image = release
                    .dns_image
                    .as_ref()
                    .ok_or_else(|| Error::new("INGRESS_MANIFEST_REQUIRED", 3))?;
                Some(
                    Registry::dns(&source.network)?
                        .export(
                            &extracted,
                            &image.digest,
                            Some(&image.platforms[arch]),
                            arch,
                        )?
                        .load(docker, &extracted, root)?,
                )
            }
            Proxy::Managed => {
                let archive = source.archive(manifest, root, args.archive.as_deref())?;
                Some(
                    caddy_image(manifest, &archive, scratch.path())?
                        .export(&source.network, &extracted, arch)?
                        .load(docker, &extracted, root)?,
                )
            }
        };
        let received = cache_path(
            docker.instance,
            &release.version,
            release.variant.as_deref().unwrap_or("base"),
            mode,
        );
        fs::create_dir_all(&received)?;
        let images = LocalImages { application, caddy };
        write_json(&received.join("images.json"), &images)?;
        release.local_images = Some(images);
    }
    if let Some(images) = &release.local_images {
        let app = manifest
            .image(release.variant.as_deref().unwrap_or("base"))
            .unwrap();
        let caddy = match (mode, &images.caddy) {
            (Proxy::External, None) => true,
            (Proxy::Dns, Some(receipt)) => release.dns_image.as_ref().is_some_and(|image| {
                receipt.index_digest == image.digest
                    && receipt.platform_digest == image.platforms[arch]
            }),
            (Proxy::Managed, Some(receipt)) => {
                let archive =
                    source.archive(manifest, &docker.instance.cache, args.archive.as_deref())?;
                receipt.index_digest
                    == caddy_image(manifest, &archive, &docker.instance.cache)?.digest
            }
            _ => false,
        };
        if !caddy || app.platforms[arch] != images.application.platform_digest {
            return fail("OFFLINE_IMAGE_IDENTITY", 3);
        }
    }
    Ok(())
}

#[cfg(test)]
mod managed_tests {
    use super::ManagedImage;

    #[test]
    fn managed_proxy_requires_one_pinned_and_trusted_source() {
        let hash = format!("sha256:{}", "a".repeat(64));
        let project = crate::manifest::IMAGE;
        let old = format!("image: caddy:2.11.9-alpine@{hash}");
        let current = format!("image: {project}:proxy-1234-1@{hash}");
        for (line, expected) in [(&old, "caddy"), (&current, project)] {
            let parsed = ManagedImage::from_compose(line).unwrap();
            assert_eq!(parsed.reference(), format!("{expected}@{hash}"));
        }
        for invalid in [
            format!("{old}\n{current}"),
            current.replace("proxy-", "app-"),
            current.replace("ghcr.io", "untrusted.example"),
            old.replace(&hash, "sha256:1234"),
            old.replace("2.11.9-alpine", ""),
            old.replace("caddy:", "caddy:other/path:"),
            String::from("image: caddy:latest"),
        ] {
            assert_eq!(
                ManagedImage::from_compose(&invalid).unwrap_err().code,
                "CADDY_IMAGE_UNPINNED"
            );
        }
    }
}
