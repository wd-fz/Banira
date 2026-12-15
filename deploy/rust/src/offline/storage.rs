//! A compact transport for the byte-identical v1 tree. The v1 inventory is
//! authoritative for every destination, including the three independent bundles.
use super::*;
use crate::host::secure_file;
use serde::Serialize;
use std::io::Write;
use std::time::Instant;

const STORAGE: &str = "storage.json";

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
struct Storage {
    schema_version: u8,
    manifest_sha256: String,
}

fn prefix(pkg: &Package) -> String {
    pkg.name().replacen("banira-offline-", "banira-cas-", 1)
}

fn inventory(pkg: &Package) -> Result<(BTreeMap<&str, &str>, u64)> {
    let mut files = BTreeMap::new();
    let mut total = 0u64;
    for (name, id) in &pkg.files {
        if !safe_name(name)
            || matches!(name.as_str(), MANIFEST | STORAGE)
            || !hex(&id.sha256, 64)
            || id.size == 0
            || id.size > MAX_ARCHIVE
        {
            return Err(unsafe_path());
        }
        total = total.saturating_add(id.size);
        if total > MAX_EXPANDED {
            return fail("OFFLINE_SIZE_LIMIT", 3);
        }
        let first = files.entry(id.sha256.as_str()).or_insert(name.as_str());
        if pkg.files[*first].size != id.size {
            return fail("OFFLINE_DIGEST_MISMATCH", 3);
        }
    }
    Ok((files, total))
}

fn append<W: Write>(
    out: &mut tar::Builder<W>,
    name: &str,
    reader: impl Read,
    len: u64,
) -> Result<()> {
    let mut header = tar::Header::new_ustar();
    header.set_mode(0o600);
    header.set_size(len);
    header.set_mtime(0);
    header.set_uid(0);
    header.set_gid(0);
    out.append_data(&mut header, name, reader.take(len))?;
    Ok(())
}

fn member(path: &Path, id: &Identity) -> Result<File> {
    let mut file = File::options()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file() || meta.nlink() != 1 || meta.len() != id.size || sha256(&file)? != id.sha256
    {
        return fail("OFFLINE_DIGEST_MISMATCH", 3);
    }
    std::io::Seek::rewind(&mut file)?;
    Ok(file)
}

pub(super) fn compact(
    instance: &Instance,
    dir: &Path,
    output: &Path,
    trusted: Option<&Path>,
    attest: bool,
) -> Result<Value> {
    let start = Instant::now();
    let pkg = Package::load(dir)?;
    pkg.verify(instance, dir, trusted, attest, Proxy::Managed)?;
    let manifest = secure_file(&dir.join(MANIFEST), crate::manifest::MAX_MANIFEST, None)?;
    let descriptor = Storage {
        schema_version: 2,
        manifest_sha256: sha256(&manifest[..])?,
    };
    let raw = serde_json::to_vec(&descriptor)?;
    let stem = prefix(&pkg);
    let name = format!("{stem}.tar.gz");
    let archive = output.join(&name);
    let receipt = output.join(format!("{name}.sha256"));
    if output.is_symlink() || !output.is_dir() || archive.try_exists()? || receipt.try_exists()? {
        return fail("OFFLINE_OUTPUT_EXISTS", 3);
    }
    let (blobs, total) = inventory(&pkg)?;
    let bytes: u64 = blobs.values().map(|file| pkg.files[*file].size).sum();
    if free_space(output)? < bytes + 1024 * 1024 {
        return fail("DISK_SPACE", 3);
    }
    let mut temp = tempfile::NamedTempFile::new_in(output)?;
    let gzip = flate2::GzBuilder::new()
        .mtime(0)
        .write(temp.as_file_mut(), flate2::Compression::fast());
    let mut tar = tar::Builder::new(gzip);
    for (file, content) in [(MANIFEST, &manifest), (STORAGE, &raw)] {
        append(
            &mut tar,
            &format!("{stem}/{file}"),
            &content[..],
            content.len() as u64,
        )?;
    }
    for (digest, file) in &blobs {
        let id = &pkg.files[*file];
        append(
            &mut tar,
            &format!("{stem}/blobs/{digest}"),
            member(&dir.join(file), id)?,
            id.size,
        )?;
    }
    tar.into_inner()?.finish()?.sync_all()?;
    let size = temp.as_file().metadata()?.len();
    if size > MAX_ARCHIVE {
        return fail("OFFLINE_SIZE_LIMIT", 3);
    }
    let checksum = sha256(File::open(temp.path())?)?;
    let mut check = tempfile::NamedTempFile::new_in(output)?;
    writeln!(check, "{checksum}  {name}")?;
    check.as_file().sync_all()?;
    temp.persist_noclobber(&archive).map_err(|e| e.error)?;
    check.persist_noclobber(&receipt).map_err(|e| e.error)?;
    sync_dir(output)?;
    Ok(
        json!({"schemaVersion":2,"name":name,"sha256":checksum,"size":size,"references":pkg.files.len(),"blobs":blobs.len(),
       "expandedBytes":total,"uniqueBytes":bytes,"buildMillis":start.elapsed().as_millis()}),
    )
}

pub(super) fn restore(pkg: &Package, src: &Path, dst: &Path, stem: &str) -> Result<()> {
    let storage: Storage = read_json(&src.join(STORAGE))?;
    if storage.schema_version != 2
        || stem != prefix(pkg)
        || storage.manifest_sha256 != sha256(File::open(src.join(MANIFEST))?)?
    {
        return fail("OFFLINE_STORAGE_MISMATCH", 3);
    }
    let (blobs, total) = inventory(pkg)?;
    // extract() has created only private directories and exclusive regular files.
    let pool = src.join("blobs");
    if fs::read_dir(src)?.count() != 3 || pool.is_symlink() || !pool.is_dir() {
        return fail("UNEXPECTED_OFFLINE_FILE", 3);
    }
    let mut missing = blobs.clone();
    for item in fs::read_dir(&pool)? {
        let item = item?;
        let name = item.file_name();
        let digest = name.to_str().ok_or_else(unsafe_path)?;
        let file = missing
            .remove(digest)
            .ok_or_else(|| Error::new("UNEXPECTED_OFFLINE_FILE", 3))?;
        member(&item.path(), &pkg.files[file])?;
    }
    if !missing.is_empty() {
        return fail("OFFLINE_FILE_MISSING", 3);
    }
    if free_space(dst)? < total + 1024 * 1024 {
        return fail("DISK_SPACE", 3);
    }
    fs::copy(src.join(MANIFEST), dst.join(MANIFEST))?;
    for (name, id) in &pkg.files {
        let target = dst.join(name);
        fs::create_dir_all(target.parent().unwrap())?;
        let mode = if name == "install.sh" || name.ends_with(&format!("/banira-linux-{}", pkg.arch))
        {
            0o700
        } else {
            0o600
        };
        let mut file = File::options()
            .create_new(true)
            .write(true)
            .mode(mode)
            .open(&target)?;
        let mut input = File::open(pool.join(&id.sha256))?;
        if io::copy(&mut input, &mut file)? != id.size {
            return fail("OFFLINE_TRUNCATED", 3);
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn package() -> Package {
        let id = sha256(&b"abc"[..]).unwrap();
        serde_json::from_value(
            json!({"schemaVersion":1,"version":"v0.6.0","sourceCommit":"a".repeat(64),
            "arch":"amd64","variant":"base","modes":MODES,"images":{},
            "files":{"dns/a":{"sha256":id,"size":3},"managed/a":{"sha256":id,"size":3}}}),
        )
        .unwrap()
    }
    #[test]
    fn unsafe_or_conflicting_references_fail_closed() {
        let mut p = package();
        let (blobs, total) = inventory(&p).unwrap();
        assert_eq!((blobs.len(), total), (1, 6));
        p.files.get_mut("dns/a").unwrap().size = 4;
        assert!(inventory(&p).is_err());
        let id = p.files.remove("managed/a").unwrap();
        p.files.insert("../escape".into(), id);
        assert!(inventory(&p).is_err());
    }
    #[test]
    fn complete_pool_only_and_no_hard_links() {
        let p = package();
        let dir = tempfile::tempdir().unwrap();
        let out = tempfile::tempdir().unwrap();
        let pool = dir.path().join("blobs");
        fs::create_dir(&pool).unwrap();
        fs::write(dir.path().join(MANIFEST), b"{}").unwrap();
        let descriptor = Storage {
            schema_version: 2,
            manifest_sha256: sha256(&b"{}"[..]).unwrap(),
        };
        crate::host::write_json(&dir.path().join(STORAGE), &descriptor).unwrap();
        let apply = || restore(&p, dir.path(), out.path(), &prefix(&p));
        assert!(apply().is_err());
        let file = pool.join(&p.files["dns/a"].sha256);
        fs::write(&file, b"bad").unwrap();
        assert!(apply().is_err());
        fs::write(&file, b"abc").unwrap();
        fs::write(pool.join("extra"), b"abc").unwrap();
        assert!(apply().is_err());
        fs::remove_file(pool.join("extra")).unwrap();
        assert_eq!(fs::read_dir(out.path()).unwrap().count(), 0);
        apply().unwrap();
        for name in p.files.keys() {
            assert_eq!(fs::metadata(out.path().join(name)).unwrap().nlink(), 1);
        }
    }
}
