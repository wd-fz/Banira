//! The v1 Web bridge. Only the request inbox is writable by the Flask UID.

use crate::host::{Result, fail, secure_file};
use crate::manifest::{digest, hex, strict_json, tag, utc};
use jiff::{SignedDuration, Timestamp};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::Path;

pub const REQUEST_LIMIT: usize = 4096;
pub const STATUS_LIMIT: usize = 48 * 1024;
pub const PUBLIC_FIELDS: [&str; 8] = [
    "requestId",
    "revision",
    "state",
    "phase",
    "targetVersion",
    "notBefore",
    "expiresAt",
    "updatedAt",
];

#[derive(Clone, Copy, Debug, Deserialize, Eq, Ord, PartialEq, PartialOrd, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Action {
    Check,
    Update,
    Cancel,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Request {
    pub schema_version: u32,
    pub request_id: String,
    pub instance_id: String,
    pub action: Action,
    pub actor_id: String,
    pub not_before: String,
    pub expires_at: String,
    pub expected_current_version: String,
    pub expected_current_digest: Option<String>,
    pub target_version: Option<String>,
    pub reason: String,
    pub expected_revision: Option<u64>,
}

impl Request {
    pub fn read(
        path: &Path,
        instance: &str,
        clock: Timestamp,
        owner: u32,
    ) -> Result<(Self, Value)> {
        let encoded = strict_json(&secure_file(path, REQUEST_LIMIT, Some(owner))?)?;
        if encoded.as_object().is_none_or(|keys| keys.len() != 12) {
            return fail("INVALID_BRIDGE_REQUEST", 3);
        }
        let record: Self = serde_json::from_value(encoded.clone())?;
        let start = utc(&record.not_before)?;
        let end = utc(&record.expires_at)?;
        if record.schema_version != 1
            || record.instance_id != instance
            || [&record.request_id, &record.instance_id, &record.actor_id]
                .iter()
                .any(|value| !hex(value, 32))
            || tag(&record.expected_current_version).is_err()
            || record
                .expected_current_digest
                .as_deref()
                .is_some_and(|value| !digest(value))
            || record.reason.chars().count() > 400
            || record.reason.chars().any(|character| character < ' ')
            || end <= start
            || end > clock + SignedDuration::from_hours(31 * 24)
            || end.duration_since(start) > SignedDuration::from_hours(4)
        {
            return fail("INVALID_BRIDGE_REQUEST", 3);
        }
        let acceptable = match record.action {
            Action::Check => {
                record.target_version.is_none()
                    && record.expected_revision.is_none()
                    && end.duration_since(start) <= SignedDuration::from_mins(10)
            }
            Action::Update => {
                record
                    .target_version
                    .as_deref()
                    .is_some_and(|value| tag(value).is_ok())
                    && !record.reason.trim().is_empty()
                    && record.expected_revision.is_none()
            }
            Action::Cancel => {
                record.target_version.is_none()
                    && record
                        .expected_revision
                        .is_some_and(|value| (1..=1_000_000).contains(&value))
            }
        };
        if !acceptable {
            return fail("INVALID_BRIDGE_REQUEST", 3);
        }
        Ok((record, encoded))
    }
}

pub fn filename(name: &str) -> Option<(&str, Action)> {
    let (identity, action) = name.strip_suffix(".json")?.split_once('.')?;
    let action = match action {
        "check" => Action::Check,
        "update" => Action::Update,
        "cancel" => Action::Cancel,
        _ => return None,
    };
    hex(identity, 32).then_some((identity, action))
}

pub fn pending(value: &Value) -> bool {
    matches!(
        value["state"].as_str(),
        Some("PENDING_APPROVAL" | "APPROVED")
    )
}

pub fn active(value: &Value) -> bool {
    pending(value) || value["state"] == "EXECUTING"
}
