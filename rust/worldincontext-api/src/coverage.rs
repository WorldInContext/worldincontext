//! What can be opened, by the rules of `contracts/data-coverage`.

use std::collections::BTreeMap;

use django_rust_bridge::query_engine::{Error, Snapshot};
use serde::{Deserialize, Serialize};
use time::OffsetDateTime;
use time::format_description::well_known::Rfc3339;
use utoipa::ToSchema;

/// The kind of subject that a territory is, in the coverage and in the indicators.
pub const TERRITORY: &str = "territory";
/// The capability needed to read a profile.
pub const OPEN_PROFILE: &str = "open_profile";

/// What is available on a territory, for the domain and the day asked.
#[derive(Clone, Debug, Serialize, ToSchema)]
pub struct Coverage {
    /// `unavailable`, `identified`, `collecting`, `stale`, `partial` or `available`.
    ///
    /// It only describes the data: use `capabilities` to decide what can be opened.
    #[schema(example = "available")]
    pub status: String,
    /// Allowed actions. An action that is not listed is refused, by this API too.
    #[schema(example = json!(["open_profile"]))]
    pub capabilities: Vec<String>,
}

impl Default for Coverage {
    fn default() -> Self {
        Self {
            status: "unavailable".into(),
            capabilities: Vec::new(),
        }
    }
}

#[derive(Deserialize)]
struct StatusRow {
    subject_key: String,
    status: String,
}

#[derive(Deserialize)]
struct CapabilityRow {
    subject_key: String,
    capability: String,
}

/// The instant used to judge staleness, in the form that the engine reads.
pub fn now() -> String {
    let now = OffsetDateTime::now_utc().format(&Rfc3339);
    now.expect("the year has four digits")
}

/// Coverage by territory, or of the only territory `key`. Those without data are absent.
pub async fn coverage(
    snapshot: &mut Snapshot<'_>,
    domain: &str,
    key: Option<&str>,
    day: &str,
    now: &str,
) -> Result<BTreeMap<String, Coverage>, Error> {
    let mut parameters = vec![
        ("domain", domain),
        ("subject_kind", TERRITORY),
        ("day", day),
        ("at", now),
    ];
    parameters.extend(key.map(|key| ("subject_key", key)));
    let statuses: Vec<StatusRow> = snapshot.fetch("coverage_status", &parameters).await?;
    let mut found: BTreeMap<_, _> = statuses
        .into_iter()
        .map(|row| {
            let coverage = Coverage {
                status: row.status,
                capabilities: Vec::new(),
            };
            (row.subject_key, coverage)
        })
        .collect();
    let granted: Vec<CapabilityRow> = snapshot.fetch("coverage_capabilities", &parameters).await?;
    for row in granted {
        if let Some(coverage) = found.get_mut(&row.subject_key) {
            coverage.capabilities.push(row.capability);
        }
    }
    Ok(found)
}
