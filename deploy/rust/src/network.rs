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

#[derive(Clone, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Mirror {
    pub url: Url,
    #[serde(default)]
    pub prefix: String,
    pub user: Option<String>,
    pub password: Option<String>,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(default, rename_all = "camelCase", deny_unknown_fields)]
pub struct Retry {
    max_attempts: u32,
    respect_retry_after: bool,
}

impl Default for Retry {
    fn default() -> Self {
        Self {
            max_attempts: 4,
            respect_retry_after: true,
        }
    }
}

fn retry_after(reply: &reqwest::blocking::Response) -> Option<u64> {
    let text = reply
        .headers()
        .get(reqwest::header::RETRY_AFTER)?
        .to_str()
        .ok()?
        .trim();
    text.parse().ok().or_else(|| {
        let time = jiff::fmt::rfc2822::parse(text)
            .ok()?
            .timestamp()
            .as_second();
        Some((time - jiff::Timestamp::now().as_second()).max(0) as u64)
    })
}

pub(crate) fn transient(code: &str) -> bool {
    matches!(
        code,
        "NETWORK_TIMEOUT"
            | "UPDATE_SOURCE_UNAVAILABLE"
            | "NETWORK_RATE_LIMITED"
            | "DOWNLOAD_INTERRUPTED"
    )
}

pub(crate) fn fallback(code: &str) -> bool {
    transient(code) || code == "NETWORK_ASSET_NOT_FOUND"
}

impl Retry {
    fn wait(self, attempt: u32, after: Option<u64>, error: &Error) -> bool {
        if attempt + 1 >= self.max_attempts
            || !(transient(error.code) || error.code == "NETWORK_RANGE_RESET")
        {
            return false;
        }
        let mut ms = 300u64 << attempt;
        if self.respect_retry_after
            && let Some(seconds) = after
        {
            if seconds > 30 {
                return false;
            }
            ms = ms.max(seconds * 1000);
        }
        std::thread::sleep(Duration::from_millis(
            ms + (getrandom::u32().unwrap_or(0) % 250) as u64,
        ));
        true
    }

    pub(crate) fn request(
        self,
        mut send: impl FnMut() -> Result<reqwest::blocking::Response>,
    ) -> Result<reqwest::blocking::Response> {
        for attempt in 0..self.max_attempts {
            let mut after = None;
            let result = send().and_then(|reply| {
                after = retry_after(&reply);
                response_status(reply.status())?;
                Ok(reply)
            });
            match result {
                Err(error) if self.wait(attempt, after, &error) => continue,
                result => return result,
            }
        }
        fail("INVALID_RETRY", 3)
    }
}

#[derive(Clone, Default, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Network {
    pub proxy: Option<String>,
    pub no_proxy: Option<String>,
    pub ca_file: Option<PathBuf>,
    pub release_cache: Option<Url>,
    pub image_mirror: Option<Url>,
    pub mirror_user: Option<String>,
    pub mirror_password: Option<String>,
    #[serde(default)]
    pub release_caches: Vec<Url>,
    #[serde(default)]
    pub image_mirrors: Vec<Mirror>,
    #[serde(default)]
    pub fallback_to_official: bool,
    #[serde(default)]
    pub retry: Retry,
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
        settings.normalize()
    }

    fn normalize(mut self) -> Result<Self> {
        let settings = &mut self;
        if !(1..=6).contains(&settings.retry.max_attempts) {
            return fail("INVALID_RETRY", 3);
        }
        if settings.release_cache.is_some() && !settings.release_caches.is_empty()
            || settings.image_mirror.is_some() && !settings.image_mirrors.is_empty()
            || settings.release_caches.len() > 6
            || settings.image_mirrors.len() > 6
        {
            return fail("NETWORK_SOURCE_CONFLICT", 3);
        }
        if let Some(url) = settings.release_cache.take() {
            settings.release_caches.push(url);
        }
        if let Some(url) = settings.image_mirror.take() {
            settings.image_mirrors.push(Mirror {
                url,
                prefix: String::new(),
                user: settings.mirror_user.take(),
                password: settings.mirror_password.take(),
            });
        }
        for url in settings
            .release_caches
            .iter()
            .chain(settings.image_mirrors.iter().map(|m| &m.url))
        {
            if !safe_https(url)
                || url.query().is_some()
                || url.fragment().is_some()
                || url.path().contains('%')
            {
                return fail("UNTRUSTED_MIRROR", 3);
            }
        }
        if settings.mirror_user.is_some() || settings.mirror_password.is_some() {
            return fail("INVALID_MIRROR_CREDENTIALS", 3);
        }
        for mirror in &settings.image_mirrors {
            if mirror.url.path() != "/"
                || mirror.prefix.len() > 128
                || (!mirror.prefix.is_empty()
                    && mirror.prefix.split('/').any(|part| {
                        part.is_empty()
                            || matches!(part, "." | "..")
                            || !part.bytes().all(|c| {
                                c.is_ascii_lowercase() || c.is_ascii_digit() || b"_-.".contains(&c)
                            })
                    }))
            {
                return fail("UNTRUSTED_MIRROR", 3);
            }
            if mirror.user.is_some() != mirror.password.is_some()
                || mirror
                    .user
                    .as_ref()
                    .is_some_and(|s| s.is_empty() || s.contains(':'))
                || mirror.password.as_ref().is_some_and(String::is_empty)
            {
                return fail("INVALID_MIRROR_CREDENTIALS", 3);
            }
        }
        Ok(self)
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
        408 => fail("NETWORK_TIMEOUT", 3),
        500..=599 => fail("UPDATE_SOURCE_UNAVAILABLE", 3),
        _ => fail("NETWORK_INVALID_RESPONSE", 3),
    }
}

/// A partial file is usable only with a strong ETag and a matching Content-Range.
/// The final name is installed only after checking length and SHA-256.
pub fn download(
    path: &Path,
    size: u64,
    expected: &str,
    request: impl FnMut(u64, Option<&str>) -> Result<reqwest::blocking::Response>,
) -> Result<()> {
    download_with(path, size, expected, Retry::default(), "", request)
}

pub(crate) fn download_with(
    path: &Path,
    size: u64,
    expected: &str,
    retry: Retry,
    scope: &str,
    mut request: impl FnMut(u64, Option<&str>) -> Result<reqwest::blocking::Response>,
) -> Result<()> {
    let path_hash = sha256(path.as_os_str().as_encoded_bytes())?;
    let _guard = lock(&format!("download-{}", &path_hash[..40]))?;
    let parent = path.parent().ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or_else(|| Error::new("UNSAFE_PATH", 3))?;
    let namespace = sha256(scope.as_bytes())?;
    let name = format!("{name}.{}", &namespace[..16]);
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
    for attempt in 0..retry.max_attempts {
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
        let mut after = None;
        let outcome = (|| {
            let mut reply = request(offset, etag.as_deref())?;
            after = retry_after(&reply);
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
            Err(error) if retry.wait(attempt, after, &error) => last = error,
            Err(error) => return Err(error),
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

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    #[test]
    fn protected_sources_migrate_and_fail_closed() {
        let temp = tempfile::tempdir().unwrap();
        let host = Instance::new(temp.path()).unwrap();
        fs::create_dir(&host.config).unwrap();
        let load = |value: serde_json::Value| {
            atomic(
                &host.config.join("network.json"),
                value.to_string().as_bytes(),
                0o600,
            )
            .unwrap();
            Network::load(&host)
        };
        let old=load(json!({"releaseCache":"https://cache.example/releases","imageMirror":"https://registry.example","mirrorUser":"u","mirrorPassword":"p"})).unwrap();
        assert_eq!(old.release_caches.len(), 1);
        assert_eq!(old.image_mirrors[0].user.as_deref(), Some("u"));
        assert!(!old.fallback_to_official);
        let new=load(json!({"releaseCaches":["https://a.example","https://b.example"],"imageMirrors":[{"url":"https://a.example","prefix":"ghcr.io","user":"u","password":"p"},{"url":"https://b.example"}]})).unwrap();
        let registry = crate::oci::Registry::application(&new).unwrap();
        drop(registry);
        assert_eq!(new.image_mirrors[1].user, None);
        for bad in [
            json!({"imageMirror":"https://a.example","imageMirrors":[{"url":"https://b.example"}]}),
            json!({"imageMirrors":[{"url":"https://u:p@a.example"}]}),
            json!({"imageMirrors":[{"url":"https://a.example","prefix":"ghcr.io/../b"}]}),
            json!({"imageMirrors":[{"url":"https://a.example","password":"p"}]}),
            json!({"retry":{"maxAttempts":7}}),
            json!({"releaseCache":"https://a.example","releaseCaches":["https://b.example"]}),
        ] {
            assert!(load(bad).is_err());
        }
        assert!(fallback("NETWORK_ASSET_NOT_FOUND"));
        for code in [
            "DOWNLOAD_DIGEST",
            "NETWORK_CERTIFICATE",
            "NETWORK_ACCESS_DENIED",
            "UNTRUSTED_SOURCE",
            "NETWORK_POLICY_LOCAL_ONLY",
        ] {
            assert!(!fallback(code));
        }
    }
    #[test]
    fn transient_responses_respect_both_retry_after_formats() {
        use std::io::BufRead;
        use std::io::Write;
        use std::net::TcpListener;
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let server = std::thread::spawn(move || {
            for (status, after) in [
                (429, "0"),
                (503, "Wed, 21 Oct 2015 07:28:00 GMT"),
                (200, "61"),
            ] {
                let (mut stream, _) = listener.accept().unwrap();
                for line in std::io::BufReader::new(&mut stream).lines() {
                    if line.unwrap().is_empty() {
                        break;
                    }
                }
                write!(stream,"HTTP/1.1 {status} fixture\r\nRetry-After: {after}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n").unwrap();
            }
        });
        let client = Client::builder()
            .no_proxy()
            .timeout(Duration::from_secs(2))
            .build()
            .unwrap();
        let result = Retry::default()
            .request(|| {
                let reply = client.get(format!("http://{address}")).send().unwrap();
                assert_eq!(
                    retry_after(&reply),
                    Some(if reply.status().is_success() { 61 } else { 0 })
                );
                Ok(reply)
            })
            .unwrap();
        assert!(result.status().is_success());
        server.join().unwrap();
    }
}
