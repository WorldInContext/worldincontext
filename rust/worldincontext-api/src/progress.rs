//! What is known of each country, subject by subject, how recent it is, and what is left to do.

use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::{Date, OffsetDateTime};
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::now;
use crate::map::known_perspective;
use crate::names::{OtherName, other_names};

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ProgressRequest {
    /// Key of the viewpoint on borders, that says which countries exist today.
    #[param(example = "reference")]
    perspective: String,
    /// Language of the names, as a BCP 47 tag.
    #[param(example = "fr")]
    language: String,
}

/// How far the whole work is, today.
#[derive(Serialize, ToSchema)]
pub struct Progress {
    at: Date,
    /// In the order to show them. Group them by `sector`.
    topics: Vec<ProgressTopic>,
    /// By code. Always show those of what is shown.
    sources: Vec<ProgressSource>,
    /// Every country of the map of today, by identifier.
    countries: Vec<ProgressCountry>,
}

/// A subject that can be known about a country.
#[derive(Serialize, ToSchema)]
struct ProgressTopic {
    #[schema(example = "laws")]
    code: String,
    #[schema(example = "Lois")]
    name: String,
    #[schema(example = "Vie politique")]
    sector: String,
    /// False for what many countries never have, such as volcanoes: a country without it lacks
    /// nothing. Leave it out of any percentage.
    is_expected: bool,
    /// Data that ended more days ago than this is old. Null if it never gets old.
    recent_days: Option<i64>,
    /// Countries with some data. 0 for a topic that is only announced.
    countries: i64,
    /// Those of them whose data is recent.
    recent: i64,
    /// Last day known for any country. It can be a projection, after `at`. Null if the data has no
    /// end, or if there is none.
    last_day: Option<Date>,
    /// Codes of `sources`.
    sources: Vec<String>,
}

#[derive(Serialize, ToSchema)]
struct ProgressSource {
    code: String,
    name: String,
    /// Empty if it is not known, like the next two.
    publisher: String,
    url: String,
    license: String,
    /// When it was last read with success. Null if no import reads it.
    #[schema(value_type = Option<String>, format = DateTime)]
    read_at: Option<String>,
    /// Day of the copy that the data comes from, when the source could not be reached. Null if it
    /// comes from the source itself.
    copied_on: Option<Date>,
    /// How often it is read again, in days. Null for a fixed edition.
    refresh_days: Option<i64>,
    /// Whether it should already have been read again.
    is_late: bool,
}

#[derive(Serialize, ToSchema)]
struct ProgressCountry {
    territory_id: Uuid,
    /// As on the map: usually one name.
    names: Vec<String>,
    /// Only when `names` is empty: the names known in other languages.
    other_names: Vec<OtherName>,
    /// Topics with some data, among those that `is_expected`.
    known: i64,
    /// Those of them whose data is recent.
    recent: i64,
}

#[derive(Deserialize)]
struct TopicRow {
    code: String,
    name: String,
    sector: String,
    is_expected: bool,
    recent_days: Option<i64>,
    countries: i64,
    recent: i64,
    last_day: Option<Date>,
}

#[derive(Deserialize)]
struct SourceRow {
    topic: String,
    code: String,
    name: String,
    publisher: String,
    url: String,
    license: String,
    refresh_days: Option<i64>,
    read_at: Option<String>,
    copied_on: Option<Date>,
    is_late: bool,
}

#[derive(Deserialize)]
struct CountryRow {
    territory_id: Uuid,
    names: Vec<String>,
    known: i64,
    recent: i64,
}

/// What is known of the countries of today, topic by topic.
///
/// It is computed after each import, never typed in. What is missing here can exist: no source
/// was added for it yet.
#[utoipa::path(
    get,
    path = "/v1/progress",
    params(ProgressRequest),
    responses(
        (status = 200, body = Progress),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn progress(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<ProgressRequest>,
) -> Result<Json<Progress>, ApiError> {
    let at = today();
    let day = at.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let topics: Vec<TopicRow> = snapshot
        .fetch("progress_topics", &[("today", &day)])
        .await?;
    let read: Vec<SourceRow> = snapshot
        .fetch("progress_sources", &[("at", &now())])
        .await?;
    let countries: Vec<CountryRow> = snapshot
        .fetch(
            "progress_countries",
            &[
                ("today", &day),
                ("perspective", &request.perspective),
                ("language", &request.language),
            ],
        )
        .await?;
    let unnamed: Vec<_> = countries
        .iter()
        .filter(|country| country.names.is_empty())
        .map(|country| country.territory_id.to_string())
        .collect();
    let mut others = other_names(&mut snapshot, &day, &request.language, &unnamed).await?;

    let mut used: BTreeMap<String, Vec<String>> = BTreeMap::new();
    let mut sources = BTreeMap::new();
    for row in read {
        used.entry(row.topic).or_default().push(row.code.clone());
        sources
            .entry(row.code.clone())
            .or_insert_with(|| ProgressSource {
                code: row.code,
                name: row.name,
                publisher: row.publisher,
                url: row.url,
                license: row.license,
                read_at: row.read_at,
                copied_on: row.copied_on,
                refresh_days: row.refresh_days,
                is_late: row.is_late,
            });
    }
    Ok(Json(Progress {
        at,
        topics: topics
            .into_iter()
            .map(|row| ProgressTopic {
                sources: used.remove(&row.code).unwrap_or_default(),
                code: row.code,
                name: row.name,
                sector: row.sector,
                is_expected: row.is_expected,
                recent_days: row.recent_days,
                countries: row.countries,
                recent: row.recent,
                last_day: row.last_day,
            })
            .collect(),
        sources: sources.into_values().collect(),
        countries: countries
            .into_iter()
            .map(|row| ProgressCountry {
                other_names: others.remove(&row.territory_id).unwrap_or_default(),
                territory_id: row.territory_id,
                names: row.names,
                known: row.known,
                recent: row.recent,
            })
            .collect(),
    }))
}

/// What is known of one country, today.
#[derive(Serialize, ToSchema)]
pub struct TerritoryProgress {
    at: Date,
    territory_id: Uuid,
    /// By code. A topic of `/v1/progress` that is not here has no data for this country.
    topics: Vec<KnownTopic>,
}

#[derive(Serialize, ToSchema)]
struct KnownTopic {
    /// Among the topics of `/v1/progress`.
    #[schema(example = "laws")]
    code: String,
    /// False if the data ended too long ago: see `recent_days` of the topic.
    is_recent: bool,
    /// Null if the data has no start, or no date.
    first_day: Option<Date>,
    /// Null if it is still true, or has no date. It can be a projection, after `at`.
    last_day: Option<Date>,
    /// How far into the country the data goes: the country itself first, then its parts.
    levels: Vec<KnownLevel>,
    /// Codes of `sources` of `/v1/progress`.
    sources: Vec<String>,
}

#[derive(Serialize, ToSchema)]
struct KnownLevel {
    /// `country`, `division` (a region or a county) or `city`.
    #[schema(example = "country")]
    level: String,
    /// For the country: how many events, laws and so on, or null for figures. Under it: how many
    /// places have data. From the source that has the most.
    items: Option<i64>,
}

#[derive(Deserialize)]
struct EntryRow {
    topic: String,
    source: String,
    level: String,
    first_day: Option<Date>,
    last_day: Option<Date>,
    items: Option<i64>,
    is_recent: bool,
}

/// What is known of one country, topic by topic.
///
/// The answer is the same, without any topic, for something that does not exist.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/progress",
    params(("id" = Uuid, Path, description = "`territory_id` on the map")),
    responses(
        (status = 200, body = TerritoryProgress),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn of_territory(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
) -> Result<Json<TerritoryProgress>, ApiError> {
    let at = today();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<EntryRow> = snapshot
        .fetch(
            "progress_of_territory",
            &[
                ("territory_id", &id.to_string()),
                ("today", &at.to_string()),
            ],
        )
        .await?;
    let mut found: BTreeMap<String, Vec<EntryRow>> = BTreeMap::new();
    for row in rows {
        found.entry(row.topic.clone()).or_default().push(row);
    }
    Ok(Json(TerritoryProgress {
        at,
        territory_id: id,
        topics: found
            .into_iter()
            .map(|(code, rows)| known(code, &rows))
            .collect(),
    }))
}

fn known(code: String, rows: &[EntryRow]) -> KnownTopic {
    let sources: BTreeSet<_> = rows.iter().map(|row| row.source.clone()).collect();
    KnownTopic {
        code,
        is_recent: rows.iter().any(|row| row.is_recent),
        // Without a limit as soon as one has none: nothing comes before `None`.
        first_day: rows
            .iter()
            .map(|row| row.first_day)
            .min()
            .unwrap_or_default(),
        last_day: rows
            .iter()
            .map(|row| row.last_day)
            .collect::<Option<Vec<_>>>()
            .and_then(|days| days.into_iter().max()),
        levels: ["country", "division", "city"]
            .into_iter()
            .filter(|level| rows.iter().any(|row| row.level == *level))
            .map(|level| KnownLevel {
                level: level.into(),
                items: rows
                    .iter()
                    .filter(|row| row.level == level)
                    .filter_map(|row| row.items)
                    .max(),
            })
            .collect(),
        sources: sources.into_iter().collect(),
    }
}

fn today() -> Date {
    OffsetDateTime::now_utc().date()
}
