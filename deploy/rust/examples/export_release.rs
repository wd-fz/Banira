//! Freeze GHCR's exact compressed descriptors from a *local* final release.
//! Never query releases/latest (the version is still a draft).
use banira_maintenance::{
    dns,
    host::Result,
    manifest::{MAX_MANIFEST, Manifest, limited_file},
    network::Network,
    oci::Registry,
};
use std::path::Path;

fn main() -> Result<()> {
    let arch = std::env::args().nth(1).expect("target architecture");
    let variant = std::env::args().nth(2).expect("base or pg18");
    let release = Manifest::load(
        &limited_file(Path::new("release/release-manifest.json"), MAX_MANIFEST)?,
        true,
    )?;
    let dns = dns::Image::parse(
        &limited_file(Path::new("release/ingress-manifest.json"), 16384)?,
        &release,
    )?;
    let app = release.image(&variant).expect("application descriptor");
    let network = Network::default();
    for (path, digest, platforms) in [
        ("application", &app.digest, &app.platforms),
        ("dns-proxy", &dns.digest, &dns.platforms),
    ] {
        let image = Registry::application(&network)?.export(
            Path::new(path),
            digest,
            Some(&platforms[&arch]),
            &arch,
        )?;
        println!("{path} {}", image.receipt.image_id);
    }
    Ok(())
}
