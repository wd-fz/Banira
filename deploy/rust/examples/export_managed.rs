//! Prepare the exact managed proxy used by disconnected release acceptance.
//! Uses the same registry, redirect, digest and architecture checks as bundle create.
use banira_maintenance::{bundle::ManagedImage, host::Result, network::Network};
use std::path::Path;

fn main() -> Result<()> {
    let arch = std::env::args().nth(1).expect("target architecture");
    let compose = std::fs::read_to_string("deploy/compose.yaml")?;
    let image = ManagedImage::from_compose(&compose)?;
    image.export(&Network::default(), Path::new("managed-proxy"), &arch)?;
    println!("Verified {} for {arch}", image.reference());
    Ok(())
}
