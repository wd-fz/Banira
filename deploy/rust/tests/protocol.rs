use banira_maintenance::host::{atomic, now, random};
use banira_maintenance::protocol::{Action, Request, filename};
use jiff::{SignedDuration, Timestamp};
use serde_json::json;
use std::os::unix::fs::{MetadataExt, symlink};

#[test]
fn accepts_current_web_payload_and_rejects_unsafe_files() {
    let root = tempfile::tempdir().unwrap();
    let id = "a".repeat(32);
    let request = "b".repeat(32);
    let path = root.path().join(format!("{request}.update.json"));
    let message = json!({
        "schemaVersion":1,"instanceId":id,"requestId":request,"actorId":"e".repeat(32),
        "action":"update","notBefore":now(),"expiresAt":(Timestamp::now()+SignedDuration::from_hours(1)).strftime("%Y-%m-%dT%H:%M:%SZ").to_string(),
        "expectedCurrentVersion":"v0.3.0","expectedCurrentDigest":null,"targetVersion":"v0.4.0",
        "expectedRevision":null,"reason":"合成审批"
    });
    atomic(&path, &serde_json::to_vec(&message).unwrap(), 0o644).unwrap();
    let uid = path.metadata().unwrap().uid();
    let (parsed, encoded) = Request::read(&path, &id, Timestamp::now(), uid).unwrap();
    assert_eq!(encoded, message);
    assert_eq!(parsed.action, Action::Update);
    assert_eq!(
        filename(path.file_name().unwrap().to_str().unwrap()),
        Some((request.as_str(), Action::Update))
    );
    let symlink_path = root.path().join("link");
    symlink(&path, &symlink_path).unwrap();
    assert!(Request::read(&symlink_path, &id, Timestamp::now(), uid).is_err());
    assert!(Request::read(&path, &id, Timestamp::now(), uid + 1).is_err());
    assert!(Request::read(&path, &random(16).unwrap(), Timestamp::now(), uid).is_err());
    let mut unexpected = message;
    unexpected["command"] = "arbitrary".into();
    atomic(&path, &serde_json::to_vec(&unexpected).unwrap(), 0o644).unwrap();
    assert!(Request::read(&path, &id, Timestamp::now(), uid).is_err());
}
