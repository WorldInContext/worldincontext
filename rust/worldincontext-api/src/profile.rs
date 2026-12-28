use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{Coverage, OPEN_PROFILE, TERRITORY, coverage, now};
use crate::map::parsed;
use crate::names::{OtherName, other_names};

/// Indicators shown in each domain, until configurations are published by Django.
const INDICATORS: &[(&str, &[&str])] = &[("population", &["population"])];

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ProfileRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-01-01")]
    at: String,
    #[param(example = "population")]
    domain: String,
    /// Language of the names, as a BCP 47 tag.
    #[param(example = "fr")]
    language: String,
}

#[derive(Serialize, ToSchema)]
pub struct Profile {
    territory_id: Uuid,
    at: Date,
    domain: String,
    language: String,
    /// See the names of the map.
    names: Vec<String>,
    /// See the other names of the map.
    other_names: Vec<OtherName>,
    coverage: Coverage,
    /// Those of `coverage.last_day` if it is set, otherwise of the day asked.
    /// One per series, those of the reference first, then in the order of trust of the sources.
    /// Sources, populations and units differ: never add or average them.
    figures: Vec<Figure>,
}

#[derive(Serialize, ToSchema)]
struct Figure {
    #[schema(example = "population")]
    indicator: String,
    /// Exact number as published, in a string so that it is not rounded. Null if and only if
    /// `status` is `missing`, `not_applicable`, `not_collected` or `suppressed`: never show 0.
    #[schema(example = "53731387")]
    value: Option<String>,
    /// `reported`, `provisional`, `estimated`, `forecast`, or why there is no value.
    #[schema(example = "reported")]
    status: String,
    #[schema(example = "person")]
    unit: String,
    /// Who is counted, in the words of the source. Empty if it does not say.
    population: String,
    /// Dimension code to value code. Empty for the total.
    #[schema(value_type = Object)]
    dimensions: serde_json::Value,
    period: Period,
    /// True when it was measured on a single day before the day asked, less than a year ago, and is
    /// still the latest of its series: show its date. `certainly_valid` is then false.
    is_earlier: bool,
    published_on: Option<Date>,
    method: Option<Method>,
    /// What this figure is for, among those of the same indicator: `reference`, the one to show
    /// first; `enrichment`, a complement; or `validation`, to compare with the reference.
    #[schema(example = "reference")]
    role: String,
    source: Source,
}

/// Reference period of a figure, or period of works: `from` is included, `to` is not.
#[derive(Serialize, ToSchema)]
pub struct Period {
    pub from: Bound,
    pub to: Bound,
    /// False when it is only possibly valid on the day asked.
    pub certainly_valid: bool,
}

/// A date known more or less precisely. Both dates are null if it is `open` or `unknown`.
#[derive(Serialize, ToSchema)]
pub struct Bound {
    pub earliest: Option<Date>,
    pub latest: Option<Date>,
    /// `day`, `month`, `year`, `decade`, `century`, `approximate`, `open` or `unknown`.
    pub precision: String,
}

#[derive(Serialize, ToSchema)]
struct Method {
    code: String,
    version: String,
}

#[derive(Serialize, ToSchema)]
struct Source {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// For this domain and territory: `official`, `international`, `community`, or null if it was
    /// not said. The reference is not always official: check before calling it so.
    #[schema(example = "official")]
    authority: Option<String>,
}

#[derive(Deserialize)]
struct NameRow {
    name: String,
}

#[derive(Deserialize)]
struct SourceRow {
    code: String,
}

/// The place of a source, in the order in which sources are trusted.
#[derive(Deserialize)]
struct RuleRow {
    code: String,
    authority: String,
    support: String,
    position: i64,
    authority_rank: i64,
}

#[derive(Deserialize)]
struct ObservationRow {
    value: Option<String>,
    status: String,
    value_decimals: Option<usize>,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    is_earlier: bool,
    published_on: Option<Date>,
    unit: String,
    population: String,
    dimensions: serde_json::Value,
    method: Option<String>,
    method_version: Option<String>,
    source: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
}

/// The profile of a territory, with its figures and their sources.
///
/// It is refused unless the coverage grants `open_profile`, whatever the client shows. If the
/// data of the territory ends before the day asked, `coverage.last_day` is set and the figures are
/// those of that day. The answer is the same for a territory that does not exist, has no data, or has data that is
/// not public.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), ProfileRequest),
    responses(
        (status = 200, body = Profile),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`profile_unavailable`"),
    ),
    security(("bearer" = []))
)]
pub async fn profile(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<ProfileRequest>,
) -> Result<Json<Profile>, ApiError> {
    let key = id.to_string();
    let now = now();
    let mut snapshot = bridge.engine().snapshot().await?;
    let coverage = coverage(
        &mut snapshot,
        &request.domain,
        std::slice::from_ref(&key),
        &request.at,
        &now,
    )
    .await?
    .remove(&key)
    .filter(Coverage::opens)
    .ok_or_else(|| {
        ApiError::new(
            StatusCode::NOT_FOUND,
            "profile_unavailable",
            "This profile cannot be opened for this domain and this day.",
        )
    })?;

    let figures_day = coverage
        .last_day
        .map_or_else(|| request.at.clone(), |day| day.to_string());

    let names: Vec<NameRow> = snapshot
        .fetch(
            "territory_names",
            &[
                ("territory_id", &key),
                ("valid_at", &request.at),
                ("language", &request.language),
            ],
        )
        .await?;
    let other_names = other_names(
        &mut snapshot,
        &request.at,
        &request.language,
        std::slice::from_ref(&key),
    )
    .await?
    .remove(&id)
    .unwrap_or_default();
    // Another source may have figures that are recorded but not published, or reserved.
    let sources: Vec<SourceRow> = snapshot
        .fetch(
            "published_sources",
            &[
                ("domain", &request.domain),
                ("subject_kind", TERRITORY),
                ("subject_key", &key),
                ("day", &figures_day),
                ("at", &now),
                ("capability", OPEN_PROFILE),
            ],
        )
        .await?;
    let sources: BTreeSet<_> = sources.into_iter().map(|row| row.code).collect();
    let rules: Vec<RuleRow> = snapshot
        .fetch(
            "source_rules",
            &[
                ("domain", &request.domain),
                ("subject_kind", TERRITORY),
                ("subject_key", &key),
            ],
        )
        .await?;
    let rules: BTreeMap<_, _> = rules
        .into_iter()
        .map(|rule| (rule.code.clone(), rule))
        .collect();

    let indicators = INDICATORS
        .iter()
        .find(|(domain, _)| *domain == request.domain)
        .map_or(&[][..], |(_, indicators)| indicators);
    let mut figures = Vec::new();
    for indicator in indicators {
        let rows: Vec<ObservationRow> = snapshot
            .fetch(
                "figures",
                &[
                    ("indicator", indicator),
                    ("subject_kind", TERRITORY),
                    ("subject_key", &key),
                    ("day", &figures_day),
                ],
            )
            .await?;
        let rows = rows.into_iter().filter(|row| sources.contains(&row.source));
        figures.extend(
            ranked(rows.collect(), &rules)
                .into_iter()
                .map(|(row, role)| {
                    let authority = rules.get(&row.source).map(|rule| rule.authority.clone());
                    figure(indicator, row, role, authority)
                }),
        );
    }
    Ok(Json(Profile {
        territory_id: id,
        at: parsed(&request.at)?,
        domain: request.domain,
        language: request.language,
        names: names.into_iter().map(|row| row.name).collect(),
        other_names,
        coverage,
        figures,
    }))
}

/// The figures of one indicator in the order of trust of their sources, with their roles.
///
/// The first source that has a figure is the reference. Same order as `SourceRanking` in
/// django-data-coverage: sources without a rule come last.
fn ranked(
    mut rows: Vec<ObservationRow>,
    rules: &BTreeMap<String, RuleRow>,
) -> Vec<(ObservationRow, String)> {
    let place = |code: &str| {
        let rule = rules.get(code);
        (
            rule.is_none(),
            rule.map(|rule| (rule.position, rule.authority_rank)),
        )
    };
    // Stable, so the series of one source keep their order.
    rows.sort_by(|a, b| (place(&a.source), &a.source).cmp(&(place(&b.source), &b.source)));
    let reference = rows.first().map(|row| row.source.clone());
    rows.into_iter()
        .map(|row| {
            let role = if Some(&row.source) == reference.as_ref() {
                "reference"
            } else {
                rules
                    .get(&row.source)
                    .map_or("enrichment", |rule| &rule.support)
            };
            let role = role.to_owned();
            (row, role)
        })
        .collect()
}

fn figure(indicator: &str, row: ObservationRow, role: String, authority: Option<String>) -> Figure {
    Figure {
        indicator: indicator.into(),
        value: row
            .value
            .map(|value| as_published(&value, row.value_decimals)),
        status: row.status,
        unit: row.unit,
        population: row.population,
        dimensions: row.dimensions,
        period: Period {
            from: Bound {
                earliest: row.valid_from_earliest,
                latest: row.valid_from_latest,
                precision: row.valid_from_precision,
            },
            to: Bound {
                earliest: row.valid_to_earliest,
                latest: row.valid_to_latest,
                precision: row.valid_to_precision,
            },
            certainly_valid: row.certainly_valid,
        },
        is_earlier: row.is_earlier,
        published_on: row.published_on,
        method: row
            .method
            .zip(row.method_version)
            .map(|(code, version)| Method { code, version }),
        role,
        source: Source {
            code: row.source,
            name: row.source_name,
            publisher: row.source_publisher,
            url: row.source_url,
            license: row.source_license,
            authority,
        },
    }
}

/// `0.100000000000` with 2 decimals is `0.10`. The column always has more decimals than used.
fn as_published(value: &str, decimals: Option<usize>) -> String {
    match (value.split_once('.'), decimals) {
        (Some((whole, _)), Some(0)) => whole.into(),
        (Some((whole, fraction)), Some(decimals)) if decimals < fraction.len() => {
            format!("{whole}.{}", &fraction[..decimals])
        }
        _ => value.into(),
    }
}

#[cfg(test)]
mod tests {
    use super::as_published;

    #[test]
    fn decimals_are_those_of_the_source() {
        for (value, decimals, expected) in [
            ("0.100000000000", Some(2), "0.10"),
            ("53731387.000000000000", Some(0), "53731387"),
            ("-1.500000000000", Some(1), "-1.5"),
            ("1.123456789012", Some(12), "1.123456789012"),
            ("1.500000000000", None, "1.500000000000"),
        ] {
            assert_eq!(as_published(value, decimals), expected);
        }
    }
}
