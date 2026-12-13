use banira_maintenance::manifest::{Manifest, strict_json, tag};

const PUBLISHED: &[u8] = include_bytes!("fixtures/v0.3.0-manifest.json");
const PUBLISHED_NATIVE: &[u8] = include_bytes!("fixtures/v0.4.0-manifest.json");

#[test]
fn reads_unmodified_published_manifest() {
    let published = Manifest::load(PUBLISHED, true).unwrap();
    assert_eq!(published.version, "v0.3.0");
    assert_eq!(published.schema_revision, "fe51b93d2c40");
    assert_eq!(published.image("pg18").unwrap().platforms.len(), 2);
    assert_eq!(published.archive.size, 25_002_158);

    let published = Manifest::load(PUBLISHED_NATIVE, true).unwrap();
    assert_eq!(published.version, "v0.4.0");
    assert_eq!(published.schema_revision, "fe51b93d2c40");
    assert_eq!(published.image("base").unwrap().platforms.len(), 2);
    assert_eq!(published.image("pg18").unwrap().platforms.len(), 2);
    assert_eq!(published.archive.size, 25_097_465);
}

#[test]
fn enforces_legacy_schema_and_tag_order() {
    let mut value = strict_json(PUBLISHED).unwrap();
    value["unexpected"] = true.into();
    assert!(Manifest::load(&serde_json::to_vec(&value).unwrap(), true).is_err());
    assert!(strict_json(br#"{"outer":[{"digest":"a","digest":"b"}]}"#).is_err());
    assert!(tag("v0.3.0").unwrap() > tag("v0.3.0-rc.10").unwrap());
    assert!(tag("v0.3.0-rc.10").unwrap() > tag("v0.3.0-rc.2").unwrap());
    assert!(tag("v0.3.0+sha256").is_err());
}

#[test]
fn installed_cli_resolves_instance_without_home() {
    use std::fs;
    use std::process::Command;

    let work = tempfile::tempdir().unwrap();
    let run = |binary: &std::path::Path| {
        let result = Command::new(binary)
            .env_remove("HOME")
            .args(["--json", "offline", "verify"])
            .arg(work.path().join("missing"))
            .output()
            .unwrap();
        assert_eq!(result.status.code(), Some(3));
        strict_json(&result.stdout).unwrap()["errorCode"].clone()
    };
    let bin = work.path().join("bin");
    fs::create_dir(&bin).unwrap();
    let cli = bin.join("banira");
    fs::copy(env!("CARGO_BIN_EXE_banira"), &cli).unwrap();
    assert_eq!(run(&cli), "HOME_UNAVAILABLE");
    fs::create_dir(work.path().join("config")).unwrap();
    fs::write(work.path().join("config/instance.json"), "{}").unwrap();
    assert_eq!(run(&cli), "UNSAFE_OFFLINE_PATH");
}
