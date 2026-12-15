//! Per-invocation permissions. A package pins bytes even if certificate traffic is allowed.
use crate::host::{Result, fail};

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
pub enum Policy {
    #[default]
    Online,
    Restricted,
    Offline,
}

impl Policy {
    pub fn resolve(requested: Option<Self>, legacy: bool, packaged: bool) -> Result<Self> {
        if legacy && requested.is_some_and(|p| p != Self::Offline) {
            return fail("NETWORK_POLICY_CONFLICT", 3);
        }
        Ok(match requested {
            None if legacy || packaged => Self::Offline,
            Some(Self::Online) if packaged => Self::Restricted,
            other => other.unwrap_or_default(),
        })
    }
    pub fn local(self) -> bool {
        self != Self::Online
    }
    pub fn allow_acme(self) -> Result<()> {
        if self == Self::Offline {
            return fail("OFFLINE_ACME_UNAVAILABLE", 3);
        }
        Ok(())
    }
    pub fn allow_download(self) -> Result<()> {
        if self.local() {
            return fail("NETWORK_POLICY_LOCAL_ONLY", 3);
        }
        Ok(())
    }
}
