//! Official releases, checked archive cache and optional GitHub attestations.

use crate::host::{Error, Result, Run, fail, free_space, run, sync_dir};
use crate::manifest::{
    BASELINE, MAX_MANIFEST, Manifest, limited_file, limited_read, strict_json, tag,
};
use clap::{Args, ValueEnum};
use reqwest::blocking::{Client, Response};
use reqwest::{Certificate, Url, redirect};
use serde_json::{Value, json};
use std::fs::{self, File};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

pub const REPOSITORY: &str = "wd-fz/Banira";
pub const API: &str = "https://api.github.com/repos/wd-fz/Banira/releases";
pub const DOWNLOAD: &str = "https://github.com/wd-fz/Banira/releases/download";

#[derive(Clone, Copy, Default, ValueEnum)]
pub enum Channel {
    #[default]
    Stable,
    Prerelease,
}

impl Channel {
    pub fn label(self) -> &'static str {
        match self {
            Self::Stable => "stable",
            Self::Prerelease => "prerelease",
        }
    }
}

#[derive(Clone, Default, Args)]
pub struct ReleaseArgs {
    #[arg(long)]
    pub version: Option<String>,
    #[arg(long)]
    pub manifest: Option<PathBuf>,
    #[arg(long)]
    pub archive: Option<PathBuf>,
    #[arg(long, help = "GitHub attestation bundle for an offline manifest")]
    pub proof: Option<PathBuf>,
    #[arg(long, help = "Use the archive and local Docker build")]
    pub local_build: bool,
    #[arg(
        long,
        help = "Use a local manifest, archive and available Docker images"
    )]
    pub offline: bool,
}

impl ReleaseArgs {
    pub fn verify(&self) -> Result<()> {
        if self.offline && (self.archive.is_none() || self.manifest.is_none()) {
            return Err(Error::with_message(
                "OFFLINE_BUNDLE_REQUIRED",
                3,
                "Provide --archive and --manifest for offline mode",
            ));
        }
        if let Some(version) = &self.version {
            tag(version)?;
        }
        Ok(())
    }
}

pub fn checked_client(ca: Option<&Path>, direct: bool) -> Result<Client> {
    let mut builder = Client::builder()
        .user_agent("Banira-Deployment/1")
        .connect_timeout(Duration::from_secs(8))
        .timeout(Duration::from_secs(90))
        .redirect(redirect::Policy::none());
    if direct {
        builder = builder.no_proxy();
    }
    if let Some(file) = ca {
        let certificates = Certificate::from_pem_bundle(&limited_file(file, 512 * 1024)?)
            .map_err(|_| Error::new("INVALID_CA", 3))?;
        if certificates.is_empty() {
            return fail("INVALID_CA", 3);
        }
        for certificate in certificates {
            builder = builder.add_root_certificate(certificate);
        }
    }
    builder
        .build()
        .map_err(|_| Error::new("INVALID_HTTP_CLIENT", 3))
}

pub struct Source {
    pub attest: bool,
}

impl Source {
    pub fn get(&self, uri: &str) -> Result<Response> {
        let client = checked_client(None, false)?;
        let mut url = Url::parse(uri).map_err(|_| Error::new("UNTRUSTED_SOURCE", 3))?;
        for _ in 0..5 {
            if url.scheme() != "https"
                || url.port_or_known_default() != Some(443)
                || !url.username().is_empty()
                || url.password().is_some()
                || match url.host_str() {
                    Some("api.github.com") => {
                        !url.path().starts_with("/repos/wd-fz/Banira/releases")
                    }
                    Some("github.com") => {
                        !url.path().starts_with("/wd-fz/Banira/releases/download/")
                    }
                    Some(
                        "release-assets.githubusercontent.com" | "objects.githubusercontent.com",
                    ) => false,
                    _ => true,
                }
            {
                return fail("UNTRUSTED_SOURCE", 3);
            }
            let response = client
                .get(url.clone())
                .send()
                .map_err(|_| Error::new("UPDATE_SOURCE_UNAVAILABLE", 3))?;
            if response.status().is_redirection() {
                url = response
                    .headers()
                    .get(reqwest::header::LOCATION)
                    .and_then(|value| value.to_str().ok())
                    .and_then(|value| url.join(value).ok())
                    .ok_or_else(|| Error::new("UNTRUSTED_SOURCE", 3))?;
            } else {
                return response
                    .error_for_status()
                    .map_err(|_| Error::new("UPDATE_SOURCE_UNAVAILABLE", 3));
            }
        }
        fail("UNTRUSTED_SOURCE", 3)
    }

    fn official_json(&self, uri: &str) -> Result<Value> {
        Ok(strict_json(&limited_read(
            self.get(uri)?,
            2 * 1024 * 1024,
        )?)?)
    }

    pub fn latest(&self, channel: Channel) -> Result<String> {
        let records: Vec<Value> =
            serde_json::from_value(self.official_json(&format!("{API}?per_page=30"))?)?;
        records
            .iter()
            .filter_map(|record| {
                let name = record["tag_name"].as_str()?;
                let version = tag(name).ok()?;
                if record["draft"] != false
                    || (matches!(channel, Channel::Stable) && !version.pre.is_empty())
                {
                    return None;
                }
                Some((version, name))
            })
            .max()
            .map(|(_, name)| name.to_string())
            .ok_or_else(|| Error::new("NO_PUBLISHED_RELEASE", 3))
    }

    pub fn verify_proof(&self, manifest: &Path, version: &str, proof: Option<&Path>) -> Result<()> {
        if !self.attest {
            return Ok(());
        }
        let mut gh = Command::new("gh");
        gh.args(["attestation", "verify"]).arg(manifest).args([
            "--repo",
            REPOSITORY,
            "--signer-workflow",
            "wd-fz/Banira/.github/workflows/release.yml",
            "--source-ref",
            &format!("refs/tags/{version}"),
        ]);
        if let Some(bundle) = proof {
            gh.arg("--bundle").arg(bundle);
        }
        run(
            &mut gh,
            Run::timeout(75),
            "ATTESTATION_UNAVAILABLE",
            "ATTESTATION_INVALID",
        )
        .map(|_| ())
        .map_err(|error| Error::new(error.code, 3))
    }

    pub fn manifest(&self, args: &ReleaseArgs, channel: Channel) -> Result<Manifest> {
        args.verify()?;
        if let Some(file) = &args.manifest {
            let manifest = Manifest::load(&limited_file(file, MAX_MANIFEST)?, false)?;
            if args
                .version
                .as_ref()
                .is_some_and(|value| value != &manifest.version)
            {
                return fail("MANIFEST_VERSION_MISMATCH", 3);
            }
            self.verify_proof(file, &manifest.version, args.proof.as_deref())?;
            return Ok(manifest);
        }
        let version = args
            .version
            .clone()
            .map_or_else(|| self.latest(channel), Ok)?;
        let tag = tag(&version)?;
        let official = self.official_json(&format!("{API}/tags/{version}"))?;
        if official["tag_name"] != version
            || official["draft"] != false
            || official["prerelease"] != !tag.pre.is_empty()
        {
            return fail("RELEASE_NOT_PUBLISHED", 3);
        }
        if version == BASELINE {
            return self.baseline();
        }
        let assets = official["assets"]
            .as_array()
            .ok_or_else(|| Error::new("RELEASE_ASSETS_MISSING", 3))?;
        let raw = limited_read(
            self.get(&format!("{DOWNLOAD}/{version}/release-manifest.json"))?,
            MAX_MANIFEST,
        )?;
        let manifest = Manifest::load(&raw, true)?;
        let get_asset = |name: &str| {
            assets
                .iter()
                .find(|item| item["name"] == name && item["state"] == "uploaded")
        };
        let archive = get_asset(&manifest.archive.name)
            .ok_or_else(|| Error::new("RELEASE_ASSETS_MISSING", 3))?;
        if manifest.version != version
            || get_asset("release-manifest.json").is_none()
            || get_asset(&format!("{}.sha256", manifest.archive.name)).is_none()
            || archive["size"] != manifest.archive.size
            || archive["digest"]
                .as_str()
                .is_some_and(|value| value != format!("sha256:{}", manifest.archive.sha256))
        {
            return fail("RELEASE_ASSET_MISMATCH", 3);
        }
        if self.attest {
            let mut file = tempfile::NamedTempFile::new()?;
            file.write_all(&raw)?;
            self.verify_proof(file.path(), &version, None)?;
        }
        Ok(manifest)
    }

    pub fn notes(&self, version: &str) -> Result<String> {
        tag(version)?;
        let release = self.official_json(&format!("{API}/tags/{version}"))?;
        if release["tag_name"] != version || release["draft"] != false {
            return fail("RELEASE_NOT_PUBLISHED", 3);
        }
        Ok(release["body"]
            .as_str()
            .unwrap_or_default()
            .chars()
            .take(4_000)
            .collect())
    }

    pub fn archive(
        &self,
        manifest: &Manifest,
        cache: &Path,
        supplied: Option<&Path>,
    ) -> Result<PathBuf> {
        if let Some(path) = supplied {
            manifest.verify_archive(path)?;
            return Ok(path.to_path_buf());
        }
        let path = cache.join(&manifest.archive.name);
        if path.is_file() && manifest.verify_archive(&path).is_ok() {
            return Ok(path);
        }
        if free_space(cache)? < manifest.archive.size {
            return fail("DISK_SPACE", 3);
        }
        let mut scratch = tempfile::NamedTempFile::new_in(cache)?;
        let mut response = self.get(&format!(
            "{DOWNLOAD}/{}/{}",
            manifest.version, manifest.archive.name
        ))?;
        io::copy(
            &mut std::io::Read::take(&mut response, manifest.archive.size + 1),
            &mut scratch,
        )
        .map_err(|_| Error::new("UPDATE_SOURCE_UNAVAILABLE", 3))?;
        scratch.as_file().sync_all()?;
        manifest.verify_archive(scratch.path())?;
        scratch.persist(&path).map_err(|error| error.error)?;
        sync_dir(cache)?;
        Ok(path)
    }

    pub fn baseline(&self) -> Result<Manifest> {
        if self.attest {
            return fail("ATTESTED_MANIFEST_REQUIRED", 3);
        }
        Ok(Manifest::load(
            &serde_json::to_vec(&json!({
                "schemaVersion":1,"version":"v0.2.0","sourceCommit":"87d96031b6ec9a99d94893390c00e1082b63c413bfd17c4f2a28eb5bb4224e2c",
                "channel":"stable","publishedAt":"2026-12-06T12:09:36Z","schemaRevision":"92530ab46fa1","images":null,
                "archive":{"name":"banira-v0.2.0.tar.gz","size":24944524,"sha256":"42525c2f942a626708180c203fef0b2ec922ac271f58051ad12f0dd91f5dd0e0"},
                "minDockerEngine":"26.0.0","minComposeVersion":"2.40.3","cliProtocol":1,"agentProtocol":1,
                "upgrade":{"minimumVersion":"v0.2.0","manualMigration":false,"rollback":"verified-backup"}
            }))?,
            false,
        )?)
    }
}

pub fn copy_private(source: &Path, destination: &Path) -> Result<()> {
    crate::host::atomic_file(destination, &mut File::open(source)?, 0o600)?;
    Ok(())
}

pub fn optional_copy(source: &Path, destination: &Path) -> Result<()> {
    if fs::metadata(source).is_ok_and(|info| info.is_file()) {
        copy_private(source, destination)?;
    }
    Ok(())
}
