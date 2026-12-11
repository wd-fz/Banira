//! Versioned, authenticated encryption for offline Operations identity recovery.

use crate::host::{Error, Result, fail, secure_file, sync_dir};
use argon2::{Algorithm, Argon2, Params, Version};
use ring::aead::{AES_256_GCM, Aad, LessSafeKey, Nonce, UnboundKey};
use serde::{Serialize, de::DeserializeOwned};
use std::io::Write;
use std::path::Path;
use zeroize::Zeroizing;

const FORMAT: &[u8] = b"BANIRA-OPS-SECURITY-1\0";
const SALT: usize = 16;
const NONCE: usize = 12;
const HEADER: usize = FORMAT.len() + SALT + NONCE;
const LIMIT: usize = 256 * 1024;

fn key(secret: &str, salt: &[u8]) -> Result<LessSafeKey> {
    let params = Params::new(65_536, 3, 1, None).map_err(|_| Error::new("OPS_SECURITY_KDF", 4))?;
    let mut derived = Zeroizing::new([0; 32]);
    Argon2::new(Algorithm::Argon2id, Version::V0x13, params)
        .hash_password_into(secret.as_bytes(), salt, derived.as_mut())
        .map_err(|_| Error::new("OPS_SECURITY_KDF", 4))?;
    UnboundKey::new(&AES_256_GCM, derived.as_ref())
        .map(LessSafeKey::new)
        .map_err(|_| Error::new("OPS_SECURITY_KDF", 4))
}

fn encrypt(secret: &str, document: &impl Serialize) -> Result<Vec<u8>> {
    let mut entropy = [0; SALT + NONCE];
    getrandom::fill(&mut entropy).map_err(|_| Error::new("OPS_RANDOM_FAILED", 4))?;
    let (salt, nonce) = entropy.split_at(SALT);
    let nonce = Nonce::try_assume_unique_for_key(nonce).expect("fixed nonce length");
    let mut data = [FORMAT, &entropy].concat();
    let mut payload = serde_json::to_vec(document)?;
    key(secret, salt)?
        .seal_in_place_append_tag(nonce, Aad::from(data.as_slice()), &mut payload)
        .map_err(|_| Error::new("OPS_SECURITY_ENCRYPT", 4))?;
    data.extend(payload);
    Ok(data)
}

fn decrypt<T: DeserializeOwned>(secret: &str, data: &mut [u8]) -> Result<T> {
    let invalid = || Error::new("OPS_SECURITY_INVALID", 3);
    if !data.starts_with(FORMAT) || data.len() < HEADER + AES_256_GCM.tag_len() {
        return Err(invalid());
    }
    let (header, payload) = data.split_at_mut(HEADER);
    let (salt, nonce) = header[FORMAT.len()..].split_at(SALT);
    let nonce = Nonce::try_assume_unique_for_key(nonce).expect("fixed nonce length");
    let document = key(secret, salt)?
        .open_in_place(nonce, Aad::from(header), payload)
        .map_err(|_| invalid())?;
    serde_json::from_slice(document).map_err(|_| invalid())
}

pub(crate) fn export<T: Serialize>(output: &Path, document: &T) -> Result<()> {
    let secret = Zeroizing::new(rpassword::prompt_password(
        "New Operations backup passphrase: ",
    )?);
    let check = Zeroizing::new(rpassword::prompt_password(
        "Confirm Operations backup passphrase: ",
    )?);
    if *secret != *check
        || !(20..=256).contains(&secret.chars().count())
        || secret.trim().is_empty()
    {
        return fail("OPS_SECURITY_PASSPHRASE", 3);
    }
    save_new(output, &encrypt(&secret, document)?)
}

pub(crate) fn save_new(output: &Path, data: &[u8]) -> Result<()> {
    let parent = output
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    let mut pending = tempfile::NamedTempFile::new_in(parent)?;
    pending.write_all(data)?;
    pending.as_file().sync_all()?;
    pending
        .persist_noclobber(output)
        .map_err(|error| error.error)?;
    sync_dir(parent)
}

pub(crate) fn import<T: DeserializeOwned>(input: &Path) -> Result<T> {
    use std::os::unix::fs::MetadataExt;
    let metadata = input.symlink_metadata()?;
    let owner = unsafe { libc::geteuid() };
    if !metadata.is_file() || metadata.mode() & 0o077 != 0 || metadata.uid() != owner {
        return fail("OPS_SECURITY_PRIVATE_FILE_REQUIRED", 3);
    }
    let mut data = Zeroizing::new(secure_file(input, LIMIT, Some(owner))?);
    let secret = Zeroizing::new(rpassword::prompt_password(
        "Operations backup passphrase: ",
    )?);
    if !(20..=256).contains(&secret.chars().count()) {
        return fail("OPS_SECURITY_INVALID", 3);
    }
    decrypt(&secret, &mut data)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{Value, json};

    #[test]
    fn backup_randomizes_and_authenticates_all_bytes() {
        let document = json!({"identities":[{"username":"fixture","role":"owner"}]});
        let secret = "synthetic backup passphrase";
        let mut envelope = encrypt(secret, &document).unwrap();
        assert_ne!(envelope, encrypt(secret, &document).unwrap());
        assert!(!envelope.windows(7).any(|bytes| bytes == b"fixture"));
        assert_eq!(
            decrypt::<Value>(secret, &mut envelope.clone()).unwrap(),
            document
        );
        assert!(decrypt::<Value>("another test passphrase", &mut envelope.clone()).is_err());
        envelope[HEADER + 2] ^= 1;
        assert!(decrypt::<Value>(secret, &mut envelope).is_err());
        assert!(decrypt::<Value>(secret, &mut b"legacy backup".to_vec()).is_err());
    }
}
