use banira_maintenance::manifest::{Manifest, strict_json, tag};

const PUBLISHED: &[u8] = include_bytes!("fixtures/v0.3.0-manifest.json");
const PUBLISHED_NATIVE: &[u8] = include_bytes!("fixtures/v0.4.0-manifest.json");

#[test]
fn reads_unmodified_published_manifest() {
    let published = Manifest::load(PUBLISHED, true).unwrap();
    assert_eq!(published.version, "v0.3.0");
    assert_eq!(published.schema_revision, "fe51b93d2c40");
    assert_eq!(published.image("base").unwrap().platforms.len(), 2);
    assert_eq!(published.archive.size, 25_002_158);

    let published = Manifest::load(PUBLISHED_NATIVE, true).unwrap();
    assert_eq!(published.version, "v0.4.0");
    assert_eq!(published.schema_revision, "fe51b93d2c40");
    assert_eq!(published.image("base").unwrap().platforms.len(), 2);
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

#[test]
fn new_releases_allow_only_the_base_image_for_both_architectures() {
    let mut value = strict_json(PUBLISHED_NATIVE).unwrap();
    value["version"] = "v0.7.0".into();
    value["archive"]["name"] = "banira-v0.7.0.tar.gz".into();
    let load =
        |value: &serde_json::Value| Manifest::load(&serde_json::to_vec(value).unwrap(), true);
    assert!(load(&value).is_err());
    value["images"]
        .as_object_mut()
        .unwrap()
        .retain(|key, _| key == "base" || key == "repository");
    let release = load(&value).unwrap();
    assert!(release.image("base").is_some());
    assert!(release.image("external").is_none());
    value["images"]["other"] = value["images"]["base"].clone();
    assert!(load(&value).is_err());
    value["images"].as_object_mut().unwrap().remove("other");
    value["images"]["base"]["platforms"]
        .as_object_mut()
        .unwrap()
        .remove("arm64");
    assert!(load(&value).is_err());
}

#[test]
fn reject_external_instance_before_touching_its_data() {
    use banira_maintenance::host::Instance;
    use std::fs;

    let root = tempfile::tempdir().unwrap();
    let instance = Instance::new(root.path()).unwrap();
    instance.initialize().unwrap();
    let file = instance.config.join("instance.json");
    let mut settings = serde_json::json!({
        "instanceId":"a".repeat(32), "project":"school", "requireAttestation":true,
        "origins":{}, "volumes":{}, "database":"external"
    });
    let original = serde_json::to_vec(&settings).unwrap();
    fs::write(&file, &original).unwrap();
    assert_eq!(
        instance.settings().unwrap_err().code,
        "UNSUPPORTED_DATABASE"
    );
    assert_eq!(fs::read(&file).unwrap(), original);
    assert!(!instance.journal.exists());
    settings["database"] = "sqlite".into();
    fs::write(&file, serde_json::to_vec(&settings).unwrap()).unwrap();
    assert!(instance.settings().unwrap().require_attestation);
}
