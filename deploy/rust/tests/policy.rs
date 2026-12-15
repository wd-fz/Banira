use banira_maintenance::policy::Policy::{self, *};
use std::process::Command;
#[test]
fn policy_matrix() {
    for (input, legacy, package, out) in [
        (None, false, false, Online),
        (None, true, false, Offline),
        (None, false, true, Offline),
        (Some(Online), false, true, Restricted),
        (Some(Restricted), false, true, Restricted),
        (Some(Offline), true, true, Offline),
    ] {
        let p = Policy::resolve(input, legacy, package).unwrap();
        assert_eq!(p, out);
        assert_eq!(p.allow_acme().is_ok(), out != Offline);
        assert_eq!(p.allow_download().is_ok(), out == Online);
    }
}
#[test]
fn refusal_precedes_download_or_writes() {
    let work = tempfile::tempdir().unwrap();
    let root = work.path().join("absent");
    for (args, code) in [
        (
            "check-update --network-policy restricted",
            "NETWORK_POLICY_LOCAL_ONLY",
        ),
        (
            "prefetch --offline --network-policy online",
            "NETWORK_POLICY_CONFLICT",
        ),
        (
            "offline install /missing --offline --network-policy restricted",
            "NETWORK_POLICY_CONFLICT",
        ),
        (
            "install --network-policy offline --tls-mode internal --app-host a.localhost --resource-host b.localhost --version v0.5.1 --dry-run",
            "OFFLINE_BUNDLE_REQUIRED",
        ),
        (
            "install --network-policy offline --tls-mode public --app-host a.localhost --resource-host b.localhost --dry-run",
            "OFFLINE_ACME_UNAVAILABLE",
        ),
    ] {
        let out = Command::new(env!("CARGO_BIN_EXE_banira"))
            .args(["--json", "--root"])
            .arg(&root)
            .args(args.split_whitespace())
            .output()
            .unwrap();
        assert_eq!(out.status.code(), Some(3), "{out:?}");
        let v: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
        assert_eq!(v["schemaVersion"], 1);
        assert_eq!(v["errorCode"], code, "{args}");
        assert!(!root.exists());
    }
}
