//! What can be opened, by the rules of `contracts/data-coverage`.

use std::collections::BTreeMap;

use django_rust_bridge::query_engine::{Error, Snapshot};
use serde::{Deserialize, Serialize};
use time::format_description::well_known::Rfc3339;
use time::{Date, OffsetDateTime};
use utoipa::ToSchema;

/// The kind of subject that a territory is, in the coverage and in the indicators.
pub const TERRITORY: &str = "territory";
/// The kind of subject that an airport or a station is, in the same places.
pub const INFRASTRUCTURE: &str = "infrastructure";
/// The column of the queries on coverage that has the identifier of a territory.
const KEY: &str = "subject_key";
/// The capability needed to read a profile.
pub const OPEN_PROFILE: &str = "open_profile";

/// What is available on a territory, for the indicator and the day asked.
#[derive(Clone, Debug, Serialize, ToSchema)]
pub struct Coverage {
    /// `unavailable`, `identified`, `collecting`, `stale`, `partial` or `available`.
    ///
    /// It only describes the data: use `opens_profile` to know if the profile opens.
    #[schema(example = "available")]
    pub status: String,
    /// Allowed actions. An action that is not listed is refused, by this API too.
    #[schema(example = json!(["open_profile"]))]
    pub capabilities: Vec<String>,
    /// Set when the figures of this territory end before the day asked: the last day with one.
    /// The figures given are then those of that day: say that they are old.
    pub last_day: Option<Date>,
}

impl Default for Coverage {
    fn default() -> Self {
        Self {
            status: "unavailable".into(),
            capabilities: Vec::new(),
            last_day: None,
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

#[derive(Deserialize)]
struct LastDayRow {
    subject_key: String,
    day: Date,
}

/// The instant used to judge staleness, in the form that the engine reads.
pub fn now() -> String {
    let now = OffsetDateTime::now_utc().format(&Rfc3339);
    now.expect("the year has four digits")
}

/// Coverage of an indicator, for those of `territories` that have some data.
pub async fn coverage(
    snapshot: &mut Snapshot<'_>,
    indicator: &str,
    territories: &[String],
    day: &str,
    now: &str,
) -> Result<BTreeMap<String, Coverage>, Error> {
    // The domain of the coverage is the code of the indicator.
    let mut parameters = vec![
        ("domain", indicator),
        ("subject_kind", TERRITORY),
        ("day", day),
        ("at", now),
    ];
    let statuses: Vec<StatusRow> = snapshot
        .fetch_among("coverage_status", &parameters, KEY, territories)
        .await?;
    let mut found: BTreeMap<_, _> = statuses
        .into_iter()
        .map(|row| {
            let coverage = Coverage {
                status: row.status,
                ..Coverage::default()
            };
            (row.subject_key, coverage)
        })
        .collect();
    let granted: Vec<CapabilityRow> = snapshot
        .fetch_among("coverage_capabilities", &parameters, KEY, territories)
        .await?;
    for row in granted {
        if let Some(coverage) = found.get_mut(&row.subject_key) {
            coverage.capabilities.push(row.capability);
        }
    }
    parameters.push(("capability", OPEN_PROFILE));
    let ended: Vec<LastDayRow> = snapshot
        .fetch_among("last_days", &parameters, KEY, territories)
        .await?;
    for row in ended {
        found.entry(row.subject_key).or_default().last_day = Some(row.day);
    }
    Ok(found)
}

#[derive(Deserialize)]
struct OpeningRow {
    indicator: String,
    subject_key: String,
    last_day: Option<Date>,
}

/// The published indicators that open the profile of each subject of `kind` in `subjects`.
/// The day is set when their figures all end before the day asked.
pub async fn openings(
    snapshot: &mut Snapshot<'_>,
    kind: &str,
    subjects: &[String],
    day: &str,
    now: &str,
) -> Result<BTreeMap<String, BTreeMap<String, Option<Date>>>, Error> {
    let parameters = [
        ("subject_kind", kind),
        ("day", day),
        ("at", now),
        ("capability", OPEN_PROFILE),
    ];
    let rows: Vec<OpeningRow> = snapshot
        .fetch_among("openings", &parameters, KEY, subjects)
        .await?;
    let mut found: BTreeMap<_, BTreeMap<_, _>> = BTreeMap::new();
    for row in rows {
        let subject = found.entry(row.subject_key).or_default();
        subject.insert(row.indicator, row.last_day);
    }
    Ok(found)
}

/// Whether the territory `key` opens in a domain that is not an indicator, such as `politics`.
pub async fn domain_opens(
    snapshot: &mut Snapshot<'_>,
    domain: &str,
    key: &str,
    day: &str,
) -> Result<bool, Error> {
    let now = now();
    let parameters = [
        ("domain", domain),
        ("subject_kind", TERRITORY),
        ("subject_key", key),
        ("day", day),
        ("at", &now),
    ];
    let granted: Vec<CapabilityRow> = snapshot.fetch("coverage_capabilities", &parameters).await?;
    Ok(granted.iter().any(|row| row.capability == OPEN_PROFILE))
}
