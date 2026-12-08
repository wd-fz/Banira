//! Opt-in host network policy and resumable cache downloads.

use crate::host::{
    Error, Instance, Result, atomic, fail, free_space, lock, read_text, secure_file, sync_dir,
};
use crate::manifest::{limited_file, sha256, strict_json};
use reqwest::blocking::{Client, ClientBuilder};
use reqwest::{Certificate, NoProxy, Proxy, Url};
use serde::Deserialize;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

#[derive(Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Network {
    pub proxy: Option<String>,
    pub no_proxy: Option<String>,
    pub ca_file: Option<PathBuf>,
    pub release_cache: Option<Url>,
    pub image_mirror: Option<Url>,
    pub mirror_user: Option<String>,
    pub mirror_password: Option<String>,
}

impl Network {
    pub fn load(instance: &Instance) -> Result<Self> {
        let path = instance.config.join("network.json");
        if !path.exists() {
            return Ok(Self::default());
        }
        if fs::symlink_metadata(&path)?.mode() & 0o077 != 0 {
            return fail("NETWORK_CONFIG_PERMISSIONS", 3);
        }
        let settings: Self =
            serde_json::from_value(strict_json(&secure_file(&path, 32_768, None)?)?)?;
        for url in [&settings.release_cache, &settings.image_mirror]
            .into_iter()
            .flatten()
        {
            if !safe_https(url)
                || url.query().is_some()
                || url.fragment().is_some()
                || url.path().contains('%')
            {
                return fail("UNTRUSTED_MIRROR", 3);
            }
        }
        if settings.image_mirror.is_some() && settings.image_mirror.as_ref().unwrap().path() != "/"
        {
            return fail("UNTRUSTED_MIRROR", 3);
        }
        if settings.mirror_user.is_some() != settings.mirror_password.is_some()
            || settings.mirror_user.is_some() && settings.image_mirror.is_none()
        {
            return fail("INVALID_MIRROR_CREDENTIALS", 3);
        }
        Ok(settings)
    }

    pub fn apply(&self, mut builder: ClientBuilder) -> Result<ClientBuilder> {
        if let Some(url) = &self.proxy {
            let parsed = Url::parse(url).map_err(|_| Error::new("INVALID_PROXY", 3))?;
            if !matches!(parsed.scheme(), "http" | "https")
                || parsed.host_str().is_none()
                || parsed.query().is_some()
                || parsed.fragment().is_some()
                || parsed.path() != "/"
            {
                return fail("INVALID_PROXY", 3);
            }
            let proxy = Proxy::all(url).map_err(|_| Error::new("INVALID_PROXY", 3))?;
            let bypass = self
                .no_proxy
                .clone()
                .or_else(|| std::env::var("NO_PROXY").ok())
                .or_else(|| std::env::var("no_proxy").ok());
            builder =
                builder.proxy(proxy.no_proxy(bypass.as_deref().and_then(NoProxy::from_string)));
        }
        if let Some(ca) = &self.ca_file {
            let certificates = Certificate::from_pem_bundle(&limited_file(ca, 512 * 1024)?)
                .map_err(|_| Error::new("INVALID_CA", 3))?;
            if certificates.is_empty() {
                return fail("INVALID_CA", 3);
            }
            for certificate in certificates {
                builder = builder.add_root_certificate(certificate);
            }
        }
        Ok(builder)
    }

    pub fn client(&self) -> Result<Client> {
        self.apply(
            Client::builder()
                .user_agent("Banira-Deployment/1")
                .connect_timeout(Duration::from_secs(8))
                .timeout(Duration::from_secs(75))
                .redirect(reqwest::redirect::Policy::none()),
        )?
        .build()
        .map_err(|_| Error::new("INVALID_HTTP_CLIENT", 3))
    }
}

pub fn safe_https(url: &Url) -> bool {
    url.scheme() == "https"
        && url.host_str().is_some()
        && url.username().is_empty()
        && url.password().is_none()
        && url.port_or_known_default() == Some(443)
}

pub fn transport(error: &reqwest::Error) -> Error {
    if error.is_timeout() {
        return Error::new("NETWORK_TIMEOUT", 3);
    }
    let mut source = std::error::Error::source(error);
    while let Some(cause) = source {
        let text = cause.to_string().to_ascii_lowercase();
        if text.contains("certificate")
            || text.contains("unknownissuer")
            || text.contains("tls handshake")
        {
            return Error::new("NETWORK_CERTIFICATE", 3);
        }
        source = cause.source();
    }
    Error::new("UPDATE_SOURCE_UNAVAILABLE", 3)
}

pub fn response_status(status: reqwest::StatusCode) -> Result<()> {
    match status.as_u16() {
        200 | 206 => Ok(()),
        401 | 403 | 407 => fail("NETWORK_ACCESS_DENIED", 3),
        404 => fail("NETWORK_ASSET_NOT_FOUND", 3),
        429 => fail("NETWORK_RATE_LIMITED", 3),
        _ => fail("UPDATE_SOURCE_UNAVAILABLE", 3),
    }
}

/// A partial file is usable only with a strong ETag and a matching Content-Range.
/// The final name is installed only after checking length and SHA-256.
pub fn download(
    path: &Path,
    size: u64,
    expected: &str,
    mut request: impl FnMut(u64, Option<&str>) -> Result<reqwest::blocking::Response>,
) -> Result<()> {
    let path_hash = sha256(path.as_os_str().as_encoded_bytes())?;
    let _guard = lock(&format!("download-{}", &path_hash[..40]))?;
    let parent = path.parent().ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let partial = parent.join(format!(".{name}.part"));
    let validator = parent.join(format!(".{name}.etag"));
    let checked = |file: &Path| -> bool {
        fs::symlink_metadata(file).is_ok_and(|meta| meta.is_file() && meta.len() == size)
            && File::open(file)
                .and_then(sha256)
                .is_ok_and(|sum| sum == expected)
    };
    if checked(path) {
        return Ok(());
    }
    let mut last = Error::new("UPDATE_SOURCE_UNAVAILABLE", 3);
    let deadline = Instant::now() + Duration::from_secs(180);
    for attempt in 0..4 {
        if Instant::now() >= deadline {
            return fail("NETWORK_TIMEOUT", 3);
        }
        let length = fs::symlink_metadata(&partial)
            .ok()
            .filter(|file| file.is_file())
            .map(|meta| meta.len())
            .unwrap_or(0);
        let etag = read_text(&validator, 1024)
            .ok()
            .filter(|value| strong_etag(value));
        let offset = if etag.is_some() && length < size {
            length
        } else {
            0
        };
        if free_space(parent)? < size.saturating_sub(offset) {
            return fail("DISK_SPACE", 3);
        }
        let outcome = (|| {
            let mut reply = request(offset, etag.as_deref())?;
            if reply.status().as_u16() == 416 {
                let _ = fs::remove_file(&partial);
                let _ = fs::remove_file(&validator);
                return fail("NETWORK_RANGE_RESET", 3);
            }
            response_status(reply.status())?;
            let current = reply
                .headers()
                .get(reqwest::header::ETAG)
                .and_then(|value| value.to_str().ok())
                .filter(|value| strong_etag(value))
                .map(str::to_string);
            let resumed = reply.status().as_u16() == 206;
            if resumed
                && (offset == 0
                    || current != etag
                    || reply
                        .headers()
                        .get(reqwest::header::CONTENT_RANGE)
                        .and_then(|value| value.to_str().ok())
                        != Some(format!("bytes {offset}-{}/{}", size - 1, size).as_str()))
            {
                let _ = fs::remove_file(&partial);
                let _ = fs::remove_file(&validator);
                return fail("NETWORK_RANGE_RESET", 3);
            }
            let count = if resumed { offset } else { 0 };
            if reply
                .content_length()
                .is_some_and(|length| length != size - count)
            {
                return fail("DOWNLOAD_LENGTH", 3);
            }
            let mut file = OpenOptions::new()
                .write(true)
                .create(true)
                .append(resumed)
                .truncate(!resumed)
                .mode(0o600)
                .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
                .open(&partial)?;
            if let Some(tag) = current {
                atomic(&validator, tag.as_bytes(), 0o600)?;
            } else {
                let _ = fs::remove_file(&validator);
            }
            let written = io::copy(&mut (&mut reply).take(size - count + 1), &mut file)
                .map_err(|_| Error::new("DOWNLOAD_INTERRUPTED", 3))?;
            file.sync_all()?;
            if written != size - count {
                return fail("DOWNLOAD_LENGTH", 3);
            }
            if !checked(&partial) {
                let _ = fs::remove_file(&partial);
                let _ = fs::remove_file(&validator);
                return fail("DOWNLOAD_DIGEST", 3);
            }
            fs::rename(&partial, path)?;
            let _ = fs::remove_file(&validator);
            sync_dir(parent)
        })();
        match outcome {
            Ok(()) => return Ok(()),
            Err(error)
                if matches!(
                    error.code,
                    "NETWORK_ACCESS_DENIED"
                        | "NETWORK_ASSET_NOT_FOUND"
                        | "NETWORK_CERTIFICATE"
                        | "DISK_SPACE"
                        | "DOWNLOAD_DIGEST"
                ) =>
            {
                return Err(error);
            }
            Err(error) => {
                last = error;
                if attempt < 3 {
                    std::thread::sleep(Duration::from_millis(300 * (1 << attempt)));
                }
            }
        }
    }
    Err(last)
}

fn strong_etag(value: &str) -> bool {
    (2..=1024).contains(&value.len())
        && value.starts_with('"')
        && value.ends_with('"')
        && !value.chars().any(char::is_control)
}
