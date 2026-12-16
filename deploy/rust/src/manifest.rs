//! SQLite release contract, including historical signed v1 manifests.

use jiff::Timestamp;
use semver::Version;
use serde::de::{self, MapAccess, SeqAccess, Visitor};
use serde::{Deserialize, Deserializer, Serialize};
use serde_json::{Map, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashSet};
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Read};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::{Component, Path};

pub const IMAGE: &str = "ghcr.io/wd-fz/banira";
pub const BASELINE: &str = "v0.2.0";
pub const MAX_MANIFEST: usize = 65_536;
pub const MAX_ARCHIVE: u64 = 512 * 1024 * 1024;
const MAX_EXPANDED: u64 = 2 * 1024 * 1024 * 1024;

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Manifest {
    pub schema_version: u32,
    pub version: String,
    pub source_commit: String,
    pub channel: String,
    pub published_at: String,
    pub schema_revision: String,
    pub archive: Archive,
    pub images: Option<Images>,
    pub min_docker_engine: String,
    pub min_compose_version: String,
    pub cli_protocol: u32,
    pub agent_protocol: u32,
    pub upgrade: Upgrade,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Archive {
    pub name: String,
    pub size: u64,
    pub sha256: String,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Images {
    pub repository: String,
    pub base: Image,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Image {
    pub digest: String,
    pub platforms: BTreeMap<String, String>,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Upgrade {
    pub minimum_version: String,
    pub manual_migration: bool,
    pub rollback: String,
}

fn invalid(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

pub fn hex(value: &str, length: usize) -> bool {
    value.len() == length
        && value
            .bytes()
            .all(|character| character.is_ascii_digit() || (b'a'..=b'f').contains(&character))
}

pub fn digest(value: &str) -> bool {
    value
        .strip_prefix("sha256:")
        .is_some_and(|sum| hex(sum, 64))
}

pub fn tag(value: &str) -> io::Result<Version> {
    if value.len() <= 80
        && let Some(value) = value.strip_prefix('v')
        && let Ok(version) = Version::parse(value)
        && version.build.is_empty()
    {
        return Ok(version);
    }
    Err(invalid("Invalid release tag"))
}

pub fn utc(value: &str) -> io::Result<Timestamp> {
    if value.len() == 20
        && value.as_bytes().get(10) == Some(&b'T')
        && value.ends_with('Z')
        && let Ok(timestamp) = value.parse::<Timestamp>()
    {
        return Ok(timestamp);
    }
    Err(invalid("Invalid UTC timestamp"))
}

pub fn archive_name(version: &str) -> String {
    format!("banira-{version}.tar.gz")
}

pub(crate) fn sha256_bytes(mut reader: impl Read) -> io::Result<[u8; 32]> {
    let mut hash = Sha256::new();
    let mut buffer = [0u8; 64 * 1024];
    loop {
        match reader.read(&mut buffer) {
            Ok(0) => return Ok(hash.finalize().into()),
            Ok(n) => hash.update(&buffer[..n]),
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
}

pub(crate) fn digest_hex(digest: &[u8]) -> String {
    digest.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub fn sha256(reader: impl Read) -> io::Result<String> {
    Ok(digest_hex(&sha256_bytes(reader)?))
}

pub fn limited_file(path: &Path, limit: usize) -> io::Result<Vec<u8>> {
    let file = File::open(path)?;
    limited_read(file, limit)
}

pub fn limited_read(input: impl Read, limit: usize) -> io::Result<Vec<u8>> {
    let mut data = Vec::new();
    input.take(limit as u64 + 1).read_to_end(&mut data)?;
    if data.len() > limit {
        return Err(invalid("Size limit exceeded"));
    }
    Ok(data)
}

// Validate duplicates before deserializing typed data, including dynamic map and unknown keys.
pub fn strict_json(raw: &[u8]) -> Result<Value, serde_json::Error> {
    serde_json::from_slice::<Unique>(raw).map(|decoded| decoded.0)
}

struct Unique(Value);

impl<'de> Deserialize<'de> for Unique {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct UniqueVisitor;

        impl<'de> Visitor<'de> for UniqueVisitor {
            type Value = Unique;

            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("JSON with unique object keys")
            }

            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Unique, A::Error> {
                let mut result = Map::new();
                while let Some((key, value)) = map.next_entry::<String, Unique>()? {
                    if result.insert(key, value.0).is_some() {
                        return Err(de::Error::custom("duplicate JSON key"));
                    }
                }
                Ok(Unique(Value::Object(result)))
            }

            fn visit_seq<A: SeqAccess<'de>>(self, mut seq: A) -> Result<Unique, A::Error> {
                let mut result = Vec::new();
                while let Some(next) = seq.next_element::<Unique>()? {
                    result.push(next.0);
                }
                Ok(Unique(Value::Array(result)))
            }

            fn visit_str<E: de::Error>(self, value: &str) -> Result<Unique, E> {
                Ok(Unique(value.into()))
            }

            fn visit_bool<E: de::Error>(self, value: bool) -> Result<Unique, E> {
                Ok(Unique(value.into()))
            }

            fn visit_i64<E: de::Error>(self, value: i64) -> Result<Unique, E> {
                Ok(Unique(value.into()))
            }

            fn visit_u64<E: de::Error>(self, value: u64) -> Result<Unique, E> {
                Ok(Unique(value.into()))
            }

            fn visit_f64<E: de::Error>(self, value: f64) -> Result<Unique, E> {
                Ok(Unique(value.into()))
            }

            fn visit_unit<E: de::Error>(self) -> Result<Unique, E> {
                Ok(Unique(Value::Null))
            }
        }

        deserializer.deserialize_any(UniqueVisitor)
    }
}

impl Manifest {
    pub fn load(raw: &[u8], require_images: bool) -> io::Result<Self> {
        if raw.len() > MAX_MANIFEST {
            return Err(invalid("Manifest too large"));
        }
        let mut value = strict_json(raw)?;
        // Discard the retired image group in signed v1 manifests, without
        // changing the bytes used by provenance checks or accepting it in new releases.
        if tag(value["version"].as_str().unwrap_or(""))? < tag("v0.7.0-0")?
            && let Some(images) = value["images"].as_object_mut()
        {
            images.remove("postgres");
        }
        if value.get("images").is_none() {
            return Err(invalid("Missing images field"));
        }
        let manifest: Self = serde_json::from_value(value)?;
        let version = tag(&manifest.version)?;
        let channel = if version.pre.is_empty() {
            "stable"
        } else {
            "prerelease"
        };
        let valid_tool = |tool: &str| {
            tool.len() <= 24
                && Version::parse(tool)
                    .is_ok_and(|version| version.pre.is_empty() && version.build.is_empty())
        };
        if manifest.schema_version != 1
            || manifest.cli_protocol != 1
            || manifest.agent_protocol != 1
            || manifest.channel != channel
            || !(hex(&manifest.source_commit, 40) || hex(&manifest.source_commit, 64))
            || !(12..=32).contains(&manifest.schema_revision.len())
            || !hex(&manifest.schema_revision, manifest.schema_revision.len())
            || !valid_tool(&manifest.min_docker_engine)
            || !valid_tool(&manifest.min_compose_version)
            || utc(&manifest.published_at).is_err()
            || manifest.archive.name != archive_name(&manifest.version)
            || !(1..=MAX_ARCHIVE).contains(&manifest.archive.size)
            || !hex(&manifest.archive.sha256, 64)
            || tag(&manifest.upgrade.minimum_version)? > version
            || manifest.upgrade.rollback != "verified-backup"
        {
            return Err(invalid("Release manifest does not match its contract"));
        }
        if let Some(images) = &manifest.images {
            if images.repository != IMAGE {
                return Err(invalid("Untrusted repository"));
            }
            let image = &images.base;
            if !digest(&image.digest)
                || !image
                    .platforms
                    .keys()
                    .map(String::as_str)
                    .eq(["amd64", "arm64"])
                || !image.platforms.values().all(|entry| digest(entry))
            {
                return Err(invalid("Invalid image descriptor"));
            }
        } else if require_images {
            return Err(invalid("Release has no verified images"));
        }
        Ok(manifest)
    }

    pub fn image(&self, variant: &str) -> Option<&Image> {
        let images = self.images.as_ref()?;
        (variant == "base").then_some(&images.base)
    }

    pub fn verify_archive(&self, path: &Path) -> io::Result<()> {
        let file = File::open(path)?;
        if file.metadata()?.len() != self.archive.size || sha256(file)? != self.archive.sha256 {
            return Err(invalid(
                "Archive length or SHA-256 differs from the official manifest",
            ));
        }
        Ok(())
    }

    /// Extract only regular files and directories inside a new scratch directory.
    pub fn unpack_archive(&self, path: &Path, directory: &Path) -> io::Result<std::path::PathBuf> {
        self.verify_archive(path)?;
        let prefix = format!("banira-{}", self.version);
        let mut seen = HashSet::new();
        let mut expanded = 0u64;
        let stream = flate2::read::GzDecoder::new(File::open(path)?);
        let mut archive = tar::Archive::new(stream);
        for entry in archive.entries()? {
            let mut entry = entry?;
            let path = entry.path()?.into_owned();
            let kind = entry.header().entry_type();
            let verified = path
                .components()
                .all(|part| matches!(part, Component::Normal(_)));
            if !verified
                || !path.starts_with(&prefix)
                || !matches!(kind, tar::EntryType::Regular | tar::EntryType::Directory)
                || !seen.insert(path.clone())
                || seen.len() > 20_000
            {
                return Err(invalid("Unexpected bundle member"));
            }
            expanded = expanded.saturating_add(entry.size());
            if expanded > MAX_EXPANDED {
                return Err(invalid("Expanded bundle exceeds size limit"));
            }
            let output = directory.join(path);
            if kind.is_dir() {
                fs::create_dir_all(output)?;
            } else {
                fs::create_dir_all(
                    output
                        .parent()
                        .ok_or_else(|| invalid("Missing member parent"))?,
                )?;
                let mut file = OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .mode(0o600)
                    .open(output)?;
                io::copy(&mut entry, &mut file)?;
                let mode = if entry.header().mode()? & 0o111 != 0 {
                    0o700
                } else {
                    0o600
                };
                file.set_permissions(fs::Permissions::from_mode(mode))?;
            }
        }
        let root = directory.join(prefix);
        if limited_file(&root.join("release-version"), 96)?
            != format!("{}\n", self.version).as_bytes()
        {
            return Err(invalid("Bundle version mismatch"));
        }
        Ok(root)
    }
}
