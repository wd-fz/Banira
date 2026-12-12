//! Authenticated offline copies of verified v1 archives. Mirrors banira.backup_crypto.
//! No keys in arguments, subprocesses, logs, receipts or the backup directory.

use crate::host::{Error, Result, fail, sync_dir};
use ring::aead::{AES_256_GCM, Aad, LessSafeKey, Nonce, UnboundKey};
use ring::hmac;
use std::fs::{File, OpenOptions};
use std::io::{Read, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::Path;
use zeroize::Zeroizing;

const MAGIC: &[u8; 16] = b"BANIRA-BACKUP-1\0";
const CHUNK: usize = 1024 * 1024;

fn invalid() -> Error {
    Error::new("BACKUP_ENVELOPE_INVALID", 3)
}

fn input(path: &Path) -> Result<File> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    if !file.metadata()?.is_file() {
        return fail("BACKUP_FILE_REQUIRED", 3);
    }
    Ok(file)
}

fn stream(source: &mut File, target: &mut File, key: &[u8; 32], decrypt: bool) -> Result<()> {
    let mut header = [0u8; 56];
    if decrypt {
        source.read_exact(&mut header)?;
        if !header.starts_with(MAGIC) {
            return Err(invalid());
        }
    } else {
        header[..16].copy_from_slice(MAGIC);
        getrandom::fill(&mut header[16..48]).map_err(|_| invalid())?;
        header[48..].copy_from_slice(&source.metadata()?.len().to_be_bytes());
        target.write_all(&header)?;
    }
    let mut remaining = u64::from_be_bytes(header[48..].try_into().expect("header length"));
    if remaining == 0 {
        return Err(invalid());
    }
    let master = hmac::Key::new(hmac::HMAC_SHA256, key);
    let derived = hmac::sign(&master, &header);
    let cipher =
        LessSafeKey::new(UnboundKey::new(&AES_256_GCM, derived.as_ref()).map_err(|_| invalid())?);
    let mut block = Zeroizing::new(Vec::with_capacity(CHUNK + AES_256_GCM.tag_len()));
    let mut counter = 0u64;
    while remaining > 0 {
        let size = remaining.min(CHUNK as u64) as usize;
        let mut nonce = [0; 12];
        nonce[4..].copy_from_slice(&counter.to_be_bytes());
        let nonce = Nonce::assume_unique_for_key(nonce);
        block.resize(size + if decrypt { AES_256_GCM.tag_len() } else { 0 }, 0);
        source.read_exact(&mut block)?;
        if decrypt {
            let plain = cipher
                .open_in_place(nonce, Aad::from(header), &mut block)
                .map_err(|_| invalid())?;
            target.write_all(plain)?;
        } else {
            cipher
                .seal_in_place_append_tag(nonce, Aad::from(header), &mut *block)
                .map_err(|_| invalid())?;
            target.write_all(&block)?;
        }
        remaining -= size as u64;
        counter += 1;
    }
    if source.read(&mut [0; 1])? != 0 {
        return Err(invalid());
    }
    Ok(())
}

pub fn convert(
    archive: &Path,
    output: &Path,
    key_file: &Path,
    database: &str,
    decrypt: bool,
) -> Result<()> {
    let mut private = input(key_file)?;
    let meta = private.metadata()?;
    if meta.mode() & 0o077 != 0 || meta.nlink() != 1 || meta.len() != 32 {
        return fail("BACKUP_PRIVATE_KEY_REQUIRED", 3);
    }
    let mut key = Zeroizing::new([0u8; 32]);
    private.read_exact(&mut *key)?;
    let parent = output
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut source = input(archive)?;
    if !decrypt {
        crate::operations::verify_backup_file(source.try_clone()?, database)?;
        std::io::Seek::rewind(&mut source)?;
    }
    let mut pending = tempfile::NamedTempFile::new_in(parent)?;
    stream(&mut source, pending.as_file_mut(), &key, decrypt)?;
    pending.as_file().sync_all()?;
    if decrypt {
        crate::operations::verify_backup(pending.path(), database)?;
    }
    pending.persist_noclobber(output).map_err(|e| e.error)?;
    sync_dir(parent)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Seek;
    #[test]
    fn authenticated_chunks_and_trailer() {
        let mut plain = tempfile::tempfile().unwrap();
        let data = vec![7u8; CHUNK + 1];
        plain.write_all(&data).unwrap();
        plain.rewind().unwrap();
        let mut sealed = tempfile::tempfile().unwrap();
        let mut key = [0; 32];
        getrandom::fill(&mut key).unwrap();
        stream(&mut plain, &mut sealed, &key, false).unwrap();
        sealed.rewind().unwrap();
        let mut copy = tempfile::tempfile().unwrap();
        stream(&mut sealed, &mut copy, &key, true).unwrap();
        copy.rewind().unwrap();
        let mut result = vec![];
        copy.read_to_end(&mut result).unwrap();
        assert_eq!(result, data);
        sealed.write_all(&[42]).unwrap();
        sealed.rewind().unwrap();
        assert!(stream(&mut sealed, &mut copy, &key, true).is_err());
        sealed.set_len(CHUNK as u64 + 56 + 16).unwrap();
        sealed.rewind().unwrap();
        assert!(stream(&mut sealed, &mut copy, &key, true).is_err());
    }
}
