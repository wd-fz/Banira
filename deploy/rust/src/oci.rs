//! Select and verify registry objects by digest, including the selected platform and every layer.

use crate::host::{Docker, Error, Result, Run, atomic, fail, free_space, sync_dir};
use crate::manifest::{digest, limited_file, limited_read, sha256, strict_json};
use crate::network::{Network, Retry, download_with, fallback, safe_https, transport};
use flate2::read::MultiGzDecoder;
use reqwest::Url;
use reqwest::blocking::{Client, Response};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeSet;
use std::fs::{self, File};
use std::io::{self, Read, Seek};
use std::path::{Path, PathBuf};
use std::time::Duration;

const ACCEPT: &str = concat!(
    "application/vnd.oci.image.index.v1+json, ",
    "application/vnd.docker.distribution.manifest.list.v2+json, ",
    "application/vnd.oci.image.manifest.v1+json, ",
    "application/vnd.docker.distribution.manifest.v2+json"
);
const DOC_BYTES: usize = 4 * 1024 * 1024;
pub const MAX_BLOB: u64 = 750 * 1024 * 1024;
const MAX_IMAGE: u64 = 2 * 1024 * 1024 * 1024;

pub struct Registry {
    http: Client,
    endpoint: Url,
    repository: &'static str,
    token: Option<String>,
    credentials: Option<(String, String)>,
    mirror: bool,
    prefix: String,
    retry: Retry,
    remaining: Option<Box<Network>>,
}

impl Registry {
    pub fn official(network: &Network, application: bool) -> Result<Self> {
        let repository = if application {
            "wd-fz/banira"
        } else {
            "library/caddy"
        };
        Self::pull_registry(network, repository)
    }

    fn pull_registry(network: &Network, repository: &'static str) -> Result<Self> {
        let (query, service, endpoint) = if repository != "library/caddy" {
            ("https://ghcr.io/token", "ghcr.io", "https://ghcr.io/")
        } else {
            (
                "https://auth.docker.io/token",
                "registry.docker.io",
                "https://registry-1.docker.io/",
            )
        };
        let http = network.client()?;
        let response = network.retry.request(|| {
            http.get(query)
                .query(&[
                    ("service", service),
                    ("scope", &format!("repository:{repository}:pull")),
                ])
                .send()
                .map_err(|error| transport(&error))
        })?;
        let session = strict_json(&limited_read(response, 64 * 1024)?)?;
        let token = session["token"]
            .as_str()
            .filter(|token| token.len() < 16_384)
            .ok_or_else(|| Error::new("REGISTRY_AUTHENTICATION", 3))?;
        Ok(Self {
            http,
            endpoint: Url::parse(endpoint).unwrap(),
            repository,
            token: Some(token.into()),
            credentials: None,
            mirror: false,
            prefix: String::new(),
            retry: network.retry,
            remaining: None,
        })
    }

    pub fn application(network: &Network) -> Result<Self> {
        Self::project(network, "wd-fz/banira")
    }

    pub fn dns(network: &Network) -> Result<Self> {
        Self::project(network, "wd-fz/banira-caddy-dns")
    }

    fn project(network: &Network, repository: &'static str) -> Result<Self> {
        if let Some(mirror) = network.image_mirrors.first() {
            let remaining =
                (network.image_mirrors.len() > 1 || network.fallback_to_official).then(|| {
                    let mut next = network.clone();
                    next.image_mirrors.remove(0);
                    Box::new(next)
                });
            return Ok(Self {
                http: network.client()?,
                endpoint: mirror.url.clone(),
                repository,
                token: None,
                credentials: mirror.user.clone().zip(mirror.password.clone()),
                prefix: if mirror.prefix.is_empty() {
                    String::new()
                } else {
                    format!("{}/", mirror.prefix)
                },
                retry: network.retry,
                remaining,
                mirror: true,
            });
        }
        Self::pull_registry(network, repository)
    }

    fn request(
        &self,
        area: &str,
        identity: &str,
        offset: u64,
        validator: Option<&str>,
    ) -> Result<Response> {
        if !digest(identity) || !matches!(area, "manifests" | "blobs") {
            return fail("REGISTRY_INVALID_DIGEST", 3);
        }
        let mut uri = self
            .endpoint
            .join(&format!(
                "v2/{}{}/{area}/{identity}",
                self.prefix, self.repository
            ))
            .map_err(|_| Error::new("UNTRUSTED_MIRROR", 3))?;
        let object = uri.path().to_owned();
        for _ in 0..5 {
            let origin = uri.origin() == self.endpoint.origin();
            let redirect_allowed = area == "blobs"
                && !self.mirror
                && match uri.host_str() {
                    Some(
                        "pkg-containers.githubusercontent.com"
                        | "production.cloudflare.docker.com"
                        | "production.cloudfront.docker.com",
                    ) => true,
                    Some("docker-images-prod.s3.dualstack.us-east-1.amazonaws.com") => {
                        self.endpoint.host_str() == Some("registry-1.docker.io")
                    }
                    Some(name) => {
                        name.ends_with(".r2.cloudflarestorage.com") && name.starts_with("docker-")
                    }
                    None => false,
                };
            if !safe_https(&uri)
                || origin
                    && (uri.path() != object || uri.query().is_some() || uri.fragment().is_some())
                || !origin && !redirect_allowed
            {
                return Err(Error::new("UNTRUSTED_REGISTRY_REDIRECT", 3).diagnostic(
                    serde_json::json!({
                        "registryHost": self.endpoint.host_str(), "redirectHost": uri.host_str()
                    }),
                ));
            }
            let mut request = self
                .http
                .get(uri.clone())
                .header(reqwest::header::ACCEPT, ACCEPT)
                .timeout(Duration::from_secs(75));
            if origin {
                request = request.header(reqwest::header::CACHE_CONTROL, "no-cache");
                if let Some(token) = &self.token {
                    request = request.bearer_auth(token);
                }
                if let Some((user, password)) = &self.credentials {
                    request = request.basic_auth(user, Some(password));
                }
            }
            if let Some(tag) = validator.filter(|_| offset != 0) {
                request = request
                    .header(reqwest::header::RANGE, format!("bytes={offset}-"))
                    .header(reqwest::header::IF_RANGE, tag);
            }
            let response = request.send().map_err(|error| transport(&error))?;
            if !response.status().is_redirection() {
                return Ok(response);
            }
            uri = response
                .headers()
                .get(reqwest::header::LOCATION)
                .and_then(|value| value.to_str().ok())
                .and_then(|value| uri.join(value).ok())
                .ok_or_else(|| Error::new("UNTRUSTED_REGISTRY_REDIRECT", 3))?;
        }
        fail("UNTRUSTED_REGISTRY_REDIRECT", 3)
    }

    fn index(&self, dir: &Path, name: &str) -> Result<Value> {
        let reply = self
            .retry
            .request(|| self.request("manifests", name, 0, None))?;
        let buffer = limited_read(reply, DOC_BYTES)?;
        check_bytes(&buffer, name)?;
        atomic(&dir.join("index.json"), &buffer, 0o600)?;
        Ok(strict_json(&buffer)?)
    }

    pub fn export(
        &self,
        dir: &Path,
        index: &str,
        platform: Option<&str>,
        architecture: &str,
    ) -> Result<Verified> {
        match self.export_one(dir, index, platform, architecture) {
            Err(err) if fallback(err.code) && self.remaining.is_some() => Self::project(
                self.remaining.as_ref().unwrap(),
                self.repository,
            )?
            .export(dir, index, platform, architecture),
            other => other,
        }
    }

    fn export_one(
        &self,
        dir: &Path,
        index: &str,
        platform: Option<&str>,
        architecture: &str,
    ) -> Result<Verified> {
        fs::create_dir_all(dir.join("blobs/sha256"))?;
        let indexed = self.index(dir, index)?;
        let selected = select(&indexed, architecture, platform)?;
        let reply = self
            .retry
            .request(|| self.request("manifests", &selected.digest, 0, None))?;
        let buffer = limited_read(reply, DOC_BYTES)?;
        check_bytes(&buffer, &selected.digest)?;
        if buffer.len() as u64 != selected.size {
            return fail("REGISTRY_LENGTH", 3);
        }
        atomic(&dir.join("platform.json"), &buffer, 0o600)?;
        let document = as_image(strict_json(&buffer)?)?;
        for object in std::iter::once(&document.config).chain(document.layers.iter()) {
            let path = blob(dir, &object.digest)?;
            download_with(
                &path,
                object.size,
                &object.digest[7..],
                self.retry,
                &format!("{}{}{}", self.endpoint, self.prefix, self.repository),
                |offset, validator| self.request("blobs", &object.digest, offset, validator),
            )?;
        }
        verify(dir, index, platform, architecture)
    }
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct Descriptor {
    digest: String,
    size: u64,
    media_type: String,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
struct ImageDocument {
    schema_version: u32,
    config: Descriptor,
    layers: Vec<Descriptor>,
}

#[derive(Clone, Debug, Deserialize, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Receipt {
    pub index_digest: String,
    pub platform_digest: String,
    pub image_id: String,
    pub architecture: String,
    pub rootfs: Vec<String>,
}

impl Receipt {
    pub fn matches(&self, id: &str) -> bool {
        id == self.image_id || id == self.platform_digest
    }

    pub fn name(&self) -> Result<String> {
        if !digest(&self.image_id) || !digest(&self.index_digest) || !digest(&self.platform_digest)
        {
            return fail("IMAGE_RECEIPT_INVALID", 3);
        }
        Ok(format!("banira-offline:{}", &self.image_id[7..]))
    }

    pub fn inspect(&self, docker: &Docker<'_>) -> Result<()> {
        let output = docker
            .run(&["image", "inspect", &self.name()?], Run::timeout(30))
            .map_err(|_| Error::new("OFFLINE_IMAGE_MISSING", 3))?;
        let info = strict_json(&output)?;
        // The classic store identifies images by config digest. The containerd
        // store identifies them by the imported manifest's descriptor digest.
        if !info[0]["Id"].as_str().is_some_and(|id| self.matches(id))
            || info[0]["Os"] != "linux"
            || info[0]["Architecture"] != self.architecture
            || info[0]["RootFS"]["Layers"] != json!(self.rootfs)
        {
            return fail("OFFLINE_IMAGE_IDENTITY", 3);
        }
        Ok(())
    }
}

pub struct Verified {
    pub receipt: Receipt,
    document: ImageDocument,
    platform: Descriptor,
}

fn check_bytes(content: &[u8], expected: &str) -> Result<()> {
    if !digest(expected) || sha256(content)? != expected[7..] {
        return fail("REGISTRY_DIGEST", 3);
    }
    Ok(())
}

fn select(index: &Value, arch: &str, platform: Option<&str>) -> Result<Descriptor> {
    if !matches!(arch, "amd64" | "arm64") || index["schemaVersion"] != 2 {
        return fail("WRONG_ARCHITECTURE", 3);
    }
    let entries = index["manifests"]
        .as_array()
        .ok_or_else(|| Error::new("REGISTRY_INDEX", 3))?;
    let mut descriptors = entries.iter().filter(|descriptor| {
        descriptor["platform"]["os"] == "linux"
            && descriptor["platform"]["architecture"] == arch
            && descriptor["platform"]["variant"]
                .as_str()
                .is_none_or(|variant| arch == "arm64" && variant == "v8")
    });
    let selected = descriptors
        .next()
        .ok_or_else(|| Error::new("WRONG_ARCHITECTURE", 3))?;
    if descriptors.next().is_some() {
        return fail("REGISTRY_INDEX_AMBIGUOUS", 3);
    }
    let chosen: Descriptor = serde_json::from_value(selected.clone())?;
    if !digest(&chosen.digest)
        || platform.is_some_and(|wanted| chosen.digest != wanted)
        || chosen.size > DOC_BYTES as u64
    {
        return fail("REGISTRY_PLATFORM_DIGEST", 3);
    }
    Ok(chosen)
}

fn as_image(data: Value) -> Result<ImageDocument> {
    let document: ImageDocument = serde_json::from_value(data)?;
    let mut size = 0u64;
    for part in std::iter::once(&document.config).chain(document.layers.iter()) {
        size = size.saturating_add(part.size);
        if !digest(&part.digest) || part.size == 0 || part.size > MAX_BLOB || size > MAX_IMAGE {
            return fail("REGISTRY_SIZE_LIMIT", 3);
        }
    }
    if document.schema_version != 2
        || document.layers.is_empty()
        || document.layers.len() > 80
        || document.config.size > DOC_BYTES as u64
        || !matches!(
            document.config.media_type.as_str(),
            "application/vnd.docker.container.image.v1+json"
                | "application/vnd.oci.image.config.v1+json"
        )
        || document.layers.iter().any(|item| {
            !matches!(
                item.media_type.as_str(),
                "application/vnd.docker.image.rootfs.diff.tar.gzip"
                    | "application/vnd.oci.image.layer.v1.tar+gzip"
                    | "application/vnd.oci.image.layer.v1.tar"
            )
        })
    {
        return fail("REGISTRY_MEDIA_TYPE", 3);
    }
    Ok(document)
}

fn blob(dir: &Path, identity: &str) -> Result<PathBuf> {
    if !digest(identity) {
        return fail("REGISTRY_INVALID_DIGEST", 3);
    }
    Ok(dir.join("blobs/sha256").join(&identity[7..]))
}

pub fn verify(
    dir: &Path,
    index_digest: &str,
    platform: Option<&str>,
    arch: &str,
) -> Result<Verified> {
    let index = limited_file(&dir.join("index.json"), DOC_BYTES)?;
    check_bytes(&index, index_digest)?;
    let selected = select(&strict_json(&index)?, arch, platform)?;
    let manifest = limited_file(&dir.join("platform.json"), DOC_BYTES)?;
    check_bytes(&manifest, &selected.digest)?;
    if selected.size != manifest.len() as u64 {
        return fail("REGISTRY_LENGTH", 3);
    }
    let document = as_image(strict_json(&manifest)?)?;
    let config_path = blob(dir, &document.config.digest)?;
    let config = limited_file(&config_path, DOC_BYTES)?;
    if document.config.size != config.len() as u64 {
        return fail("REGISTRY_LENGTH", 3);
    }
    check_bytes(&config, &document.config.digest)?;
    let config = strict_json(&config)?;
    let rootfs: Vec<String> = serde_json::from_value(config["rootfs"]["diff_ids"].clone())?;
    if config["os"] != "linux"
        || config["architecture"] != arch
        || config["rootfs"]["type"] != "layers"
        || rootfs.len() != document.layers.len()
        || rootfs.iter().any(|entry| !digest(entry))
    {
        return fail("REGISTRY_CONFIG", 3);
    }
    let mut files = BTreeSet::from([document.config.digest[7..].to_string()]);
    for item in &document.layers {
        let path = blob(dir, &item.digest)?;
        if path.is_symlink()
            || path.metadata()?.len() != item.size
            || sha256(File::open(path)?)? != item.digest[7..]
        {
            return fail("REGISTRY_DIGEST", 3);
        }
        files.insert(item.digest[7..].into());
    }
    let found = fs::read_dir(dir.join("blobs/sha256"))?
        .map(|item| Ok(item?.file_name().to_string_lossy().into_owned()))
        .collect::<io::Result<BTreeSet<_>>>()?;
    if files != found {
        return fail("REGISTRY_EXTRA_FILES", 3);
    }
    Ok(Verified {
        document,
        receipt: Receipt {
            index_digest: index_digest.into(),
            architecture: arch.into(),
            platform_digest: selected.digest.clone(),
            image_id: format!("sha256:{}", sha256(File::open(config_path)?)?),
            rootfs,
        },
        platform: selected,
    })
}

fn append(builder: &mut tar::Builder<File>, name: &str, data: impl Read, size: u64) -> Result<()> {
    let mut header = tar::Header::new_gnu();
    header.set_mode(0o600);
    header.set_size(size);
    header.set_cksum();
    builder.append_data(&mut header, name, data)?;
    Ok(())
}

impl Verified {
    fn oci_archive(&self, tar: &mut tar::Builder<File>, dir: &Path) -> Result<()> {
        let layout = br#"{"imageLayoutVersion":"1.0.0"}"#;
        append(tar, "oci-layout", &layout[..], layout.len() as u64)?;
        let local_name = self.receipt.name()?;
        let index = serde_json::to_vec(&json!({
            "schemaVersion": 2,
            "mediaType": "application/vnd.oci.image.index.v1+json",
            "manifests": [{
                "mediaType": self.platform.media_type,
                "digest": self.platform.digest,
                "size": self.platform.size,
                "platform": {"os": "linux", "architecture":self.receipt.architecture},
                "annotations": {
                    "org.opencontainers.image.ref.name": local_name,
                    "io.containerd.image.name": format!("docker.io/library/{local_name}")
                }
            }]
        }))?;
        append(tar, "index.json", index.as_slice(), index.len() as u64)?;
        append(
            tar,
            &format!("blobs/sha256/{}", &self.platform.digest[7..]),
            File::open(dir.join("platform.json"))?,
            self.platform.size,
        )?;
        for descriptor in std::iter::once(&self.document.config).chain(&self.document.layers) {
            append(
                tar,
                &format!("blobs/sha256/{}", &descriptor.digest[7..]),
                File::open(blob(dir, &descriptor.digest)?)?,
                descriptor.size,
            )?;
        }
        Ok(())
    }

    fn classic_archive(
        &self,
        tar: &mut tar::Builder<File>,
        dir: &Path,
        scratch: &Path,
    ) -> Result<()> {
        let config = format!("{}.json", &self.document.config.digest[7..]);
        append(
            tar,
            &config,
            File::open(blob(dir, &self.document.config.digest)?)?,
            self.document.config.size,
        )?;
        let mut files = Vec::new();
        let mut total = 0u64;
        for (position, (descriptor, expected)) in self
            .document
            .layers
            .iter()
            .zip(&self.receipt.rootfs)
            .enumerate()
        {
            let compressed = File::open(blob(dir, &descriptor.digest)?)?;
            let reader: Box<dyn Read> = if descriptor.media_type.ends_with("gzip") {
                Box::new(MultiGzDecoder::new(compressed))
            } else {
                Box::new(compressed)
            };
            let mut layer = tempfile::tempfile_in(scratch)?;
            let size = io::copy(
                &mut reader.take(MAX_IMAGE.saturating_sub(total) + 1),
                &mut layer,
            )?;
            total = total.saturating_add(size);
            layer.rewind()?;
            if total > MAX_IMAGE || sha256(&mut layer)? != expected[7..] {
                return fail("REGISTRY_LAYER_IDENTITY", 3);
            }
            layer.rewind()?;
            let name = format!("layers/{position}/layer.tar");
            append(tar, &name, layer, size)?;
            files.push(name);
        }
        let data = serde_json::to_vec(
            &json!([{"Config":config,"RepoTags":[self.receipt.name()?],"Layers":files}]),
        )?;
        append(tar, "manifest.json", data.as_slice(), data.len() as u64)
    }

    /// Keep the original OCI manifest for containerd and the verified config for
    /// classic Docker. Local tags are aliases for these content identities.
    pub fn load(self, docker: &Docker<'_>, dir: &Path, scratch: &Path) -> Result<Receipt> {
        if self.receipt.inspect(docker).is_ok() {
            return Ok(self.receipt);
        }
        if free_space(scratch)? < MAX_IMAGE {
            return fail("DISK_SPACE", 3);
        }
        let driver = docker.text(&["info", "--format", "{{json .DriverStatus}}"])?;
        let containerd = strict_json(driver.as_bytes())?
            .as_array()
            .is_some_and(|rows| {
                rows.iter()
                    .any(|row| row[0] == "driver-type" && row[1] == "io.containerd.snapshotter.v1")
            });
        let image = tempfile::NamedTempFile::new_in(scratch)?;
        let mut tar = tar::Builder::new(image.as_file().try_clone()?);
        if containerd {
            self.oci_archive(&mut tar, dir)?;
        } else {
            self.classic_archive(&mut tar, dir, scratch)?;
        }
        tar.finish()?;
        image.as_file().sync_all()?;
        docker.run(
            &[
                "load",
                "--input",
                image
                    .path()
                    .to_str()
                    .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?,
            ],
            Run::timeout(1500),
        )?;
        self.receipt.inspect(docker)?;
        sync_dir(scratch)?;
        Ok(self.receipt)
    }
}

#[cfg(test)]
mod mirror_tests {
    use super::*;
    use crate::network::Mirror;
    use std::io::{BufRead, BufReader, Write};
    use std::net::TcpListener;
    use std::process::Command;
    use std::sync::Arc;

    #[test]
    fn authenticated_prefix_is_scoped_and_cross_origin_redirect_fails() {
        let dir = tempfile::tempdir().unwrap();
        for args in [
            vec![
                "req",
                "-x509",
                "-newkey",
                "ec",
                "-pkeyopt",
                "ec_paramgen_curve:P-256",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=mirror.example",
                "-addext",
                "subjectAltName=DNS:mirror.example",
                "-addext",
                "basicConstraints=CA:FALSE",
                "-keyout",
                "key.pem",
                "-outform",
                "DER",
                "-out",
                "cert.der",
            ],
            vec![
                "pkcs8", "-topk8", "-nocrypt", "-in", "key.pem", "-outform", "DER", "-out",
                "key.der",
            ],
        ] {
            assert!(
                Command::new("openssl")
                    .args(args)
                    .current_dir(dir.path())
                    .output()
                    .unwrap()
                    .status
                    .success()
            );
        }
        let der = fs::read(dir.path().join("cert.der")).unwrap();
        let key = rustls::pki_types::PrivatePkcs8KeyDer::from(
            fs::read(dir.path().join("key.der")).unwrap(),
        );
        let config = rustls::ServerConfig::builder_with_provider(crate::tls::crypto_provider())
            .with_safe_default_protocol_versions()
            .unwrap()
            .with_no_client_auth()
            .with_single_cert(vec![der.clone().into()], key.into())
            .unwrap();
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let fixture = std::thread::spawn(move || {
            let (socket, _) = listener.accept().unwrap();
            socket
                .set_read_timeout(Some(Duration::from_secs(5)))
                .unwrap();
            let mut tls = rustls::StreamOwned::new(
                rustls::ServerConnection::new(Arc::new(config)).unwrap(),
                socket,
            );
            let lines = BufReader::new(&mut tls)
                .lines()
                .map(|line| line.unwrap())
                .take_while(|line| !line.is_empty())
                .collect::<Vec<_>>();
            assert_eq!(
                lines[0],
                format!(
                    "GET /v2/ghcr.io/wd-fz/banira/blobs/sha256:{} HTTP/1.1",
                    "1".repeat(64)
                )
            );
            assert!(
                lines
                    .iter()
                    .any(|line| line.eq_ignore_ascii_case("authorization: Basic bGFiOnNhbXBsZQ=="))
            );
            tls.write_all(b"HTTP/1.1 302 Found\r\nLocation: https://ghcr.io/redirect\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").unwrap();
            tls.flush().unwrap();
        });
        let network = Network {
            image_mirrors: vec![Mirror {
                url: Url::parse("https://mirror.example/").unwrap(),
                prefix: "ghcr.io".into(),
                user: Some("lab".into()),
                password: Some("sample".into()),
            }],
            fallback_to_official: true,
            ..Default::default()
        };
        let mut registry = Registry::application(&network).unwrap();
        registry.http = Client::builder()
            .no_proxy()
            .redirect(reqwest::redirect::Policy::none())
            .resolve("mirror.example", address)
            .add_root_certificate(reqwest::Certificate::from_der(&der).unwrap())
            .build()
            .unwrap();
        let failure = registry
            .request("blobs", &format!("sha256:{}", "1".repeat(64)), 0, None)
            .unwrap_err();
        assert_eq!(failure.code, "UNTRUSTED_REGISTRY_REDIRECT");
        assert!(!fallback(failure.code));
        fixture.join().unwrap();
    }
}
