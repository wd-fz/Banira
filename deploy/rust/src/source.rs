//! Official releases, checked archive cache and optional GitHub attestations.

use crate::host::{Error, Instance, Result, Run, fail, run};
use crate::manifest::{
    BASELINE, MAX_MANIFEST, Manifest, limited_file, limited_read, strict_json, tag,
};
use crate::network::{Network, download_with, fallback, safe_https, transport};
use clap::{Args, ValueEnum};
use reqwest::blocking::{Client, Response};
use reqwest::{Certificate, Url, redirect};
use serde_json::{Value, json};
use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;

pub const REPOSITORY: &str = "wd-fz/Banira";
pub const API: &str = "https://api.github.com/repos/wd-fz/Banira/releases";
pub const DOWNLOAD: &str = "https://github.com/wd-fz/Banira/releases/download";

// Only the initial GitHub release-by-tag lookup may use the runner's read token.
// Never attach it to a redirect, mirror, asset or registry request.
fn accepts_release_token(url: &Url, hop: usize, mirror: Option<&Url>) -> bool {
    hop == 0
        && mirror.is_none()
        && url
            .as_str()
            .strip_prefix(API)
            .and_then(|path| path.strip_prefix("/tags/"))
            .is_some_and(|version| tag(version).is_ok())
}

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
    #[arg(long, help = "Companion DNS image manifest for a local release")]
    pub ingress_manifest: Option<PathBuf>,
    #[arg(
        long,
        requires = "ingress_manifest",
        help = "Attestation bundle for the DNS image manifest"
    )]
    pub ingress_proof: Option<PathBuf>,
    #[arg(long)]
    pub version: Option<String>,
    #[arg(long)]
    pub manifest: Option<PathBuf>,
    #[arg(long)]
    pub archive: Option<PathBuf>,
    #[arg(long, help = "GitHub attestation bundle for an offline manifest")]
    pub proof: Option<PathBuf>,
    #[arg(
        long,
        help = "Trusted Sigstore root provisioned separately for offline attestation"
    )]
    pub trusted_root: Option<PathBuf>,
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
        .tls_info(direct)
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
    policy: crate::policy::Policy,
    pub attest: bool,
    pub network: Network,
    host_trusted_root: Option<PathBuf>,
}

impl Source {
    pub fn new(instance: &Instance, attest: bool) -> Result<Self> {
        Ok(Self {
            attest,
            network: Network::load(instance)?,
            policy: instance.policy,
            host_trusted_root: Some(instance.config.join("trusted-root.jsonl"))
                .filter(|path| path.is_file()),
        })
    }
    pub fn get(&self, uri: &str) -> Result<Response> {
        self.network
            .retry
            .request(|| self.request(uri, 0, None, None))
    }

    fn request(
        &self,
        uri: &str,
        offset: u64,
        etag: Option<&str>,
        mirror: Option<&Url>,
    ) -> Result<Response> {
        self.policy.allow_download()?;
        let client = self.network.client()?;
        let mut url = Url::parse(uri).map_err(|_| Error::new("UNTRUSTED_SOURCE", 3))?;
        for hop in 0..5 {
            let cache = mirror.is_some_and(|cache| {
                url.origin() == cache.origin()
                    && url
                        .path()
                        .starts_with(&format!("{}/", cache.path().trim_end_matches('/')))
            });
            if !safe_https(&url)
                || if mirror.is_some() {
                    !cache
                } else {
                    match url.host_str() {
                        Some("api.github.com") => {
                            !url.path().starts_with("/repos/wd-fz/Banira/releases")
                        }
                        Some("github.com") => {
                            !url.path().starts_with("/wd-fz/Banira/releases/download/")
                        }
                        Some(
                            "release-assets.githubusercontent.com"
                            | "objects.githubusercontent.com",
                        ) => false,
                        _ => true,
                    }
                }
            {
                return fail("UNTRUSTED_SOURCE", 3);
            }
            let mut request = client.get(url.clone());
            if accepts_release_token(&url, hop, mirror)
                && let Ok(token) = std::env::var("BANIRA_CI_RELEASE_TOKEN")
                && !token.is_empty()
            {
                request = request.bearer_auth(token);
            }
            if let Some(etag) = etag.filter(|_| offset != 0) {
                request = request
                    .header(reqwest::header::RANGE, format!("bytes={offset}-"))
                    .header(reqwest::header::IF_RANGE, etag);
            }
            let response = request.send().map_err(|error| transport(&error))?;
            if response.status().is_redirection() {
                if mirror.is_some() {
                    return fail("UNTRUSTED_SOURCE", 3);
                }
                url = response
                    .headers()
                    .get(reqwest::header::LOCATION)
                    .and_then(|value| value.to_str().ok())
                    .and_then(|value| url.join(value).ok())
                    .ok_or_else(|| Error::new("UNTRUSTED_SOURCE", 3))?;
            } else {
                return Ok(response);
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

    pub fn verify_proof(
        &self,
        manifest: &Path,
        version: &str,
        proof: Option<&Path>,
        trusted_root: Option<&Path>,
    ) -> Result<()> {
        if !self.attest {
            return Ok(());
        }
        if self.policy.local()
            && (proof.is_none() || trusted_root.or(self.host_trusted_root.as_deref()).is_none())
        {
            return fail("OFFLINE_ATTESTATION_REQUIRED", 3);
        }
        let mut gh = Command::new("gh");
        // gh may sample even a local attestation verification for telemetry.
        // Limit these overrides to the verifier, including agent-initiated checks.
        gh.env("GH_TELEMETRY", "0")
            .env("GH_NO_UPDATE_NOTIFIER", "1")
            .env("GH_NO_EXTENSION_UPDATE_NOTIFIER", "1");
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
        if let Some(root) = trusted_root.or(self.host_trusted_root.as_deref()) {
            gh.arg("--custom-trusted-root").arg(root);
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
            if self.attest
                && args.offline
                && (args.proof.is_none()
                    || (args.trusted_root.is_none() && self.host_trusted_root.is_none()))
            {
                return fail("OFFLINE_ATTESTATION_REQUIRED", 3);
            }
            self.verify_proof(
                file,
                &manifest.version,
                args.proof.as_deref(),
                args.trusted_root.as_deref(),
            )?;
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
            self.verify_proof(file.path(), &version, None, None)?;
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

    pub(crate) fn cli_artifact(
        &self,
        version: &str,
        asset: &crate::manifest::Archive,
        dir: &Path,
    ) -> Result<PathBuf> {
        let path = dir.join(&asset.name);
        self.asset(&path, version, asset)?;
        Ok(path)
    }

    fn asset(&self, path: &Path, version: &str, asset: &crate::manifest::Archive) -> Result<()> {
        self.policy.allow_download()?;
        let caches = &self.network.release_caches;
        let official = caches.is_empty() || self.network.fallback_to_official;
        let mut sources = caches
            .iter()
            .map(Some)
            .chain(official.then_some(None))
            .peekable();
        while let Some(cache) = sources.next() {
            let root = cache.map_or(DOWNLOAD, |u| u.as_str().trim_end_matches('/'));
            let uri = format!("{root}/{version}/{}", asset.name);
            match download_with(
                path,
                asset.size,
                &asset.sha256,
                self.network.retry,
                &uri,
                |offset, etag| self.request(&uri, offset, etag, cache),
            ) {
                Err(err) if fallback(err.code) && sources.peek().is_some() => continue,
                outcome => return outcome,
            }
        }
        fail("UPDATE_SOURCE_UNAVAILABLE", 3)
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
        self.asset(&path, &manifest.version, &manifest.archive)?;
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn read_token_is_limited_to_direct_repository_tag_metadata() {
        let tag_url = Url::parse(&format!("{API}/tags/v0.4.0")).unwrap();
        assert!(accepts_release_token(&tag_url, 0, None));
        assert!(!accepts_release_token(&tag_url, 1, None));
        assert!(!accepts_release_token(&tag_url, 0, Some(&tag_url)));
        for url in [
            API,
            "https://api.github.com/repos/wd-fz/Banira/releases/tags/v0.4.0?x=1",
            "https://api.github.com/repos/wd-fz/Banira/releases/tags/v0.4.0/other",
            "https://api.github.com/repos/other/Banira/releases/tags/v0.4.0",
            "https://api.github.com.example.org/repos/wd-fz/Banira/releases/tags/v0.4.0",
            "http://api.github.com/repos/wd-fz/Banira/releases/tags/v0.4.0",
            "https://github.com/wd-fz/Banira/releases/download/v0.4.0/release-manifest.json",
            "https://release-assets.githubusercontent.com/file",
            "https://ghcr.io/v2/wd-fz/banira/manifests/v0.4.0",
        ] {
            assert!(!accepts_release_token(&Url::parse(url).unwrap(), 0, None));
        }
    }
}
