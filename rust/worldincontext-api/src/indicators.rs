//! The indicators that an administrator published, and their figures.

use std::collections::BTreeMap;

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::query_engine::{Error, Snapshot};
use django_rust_bridge::{ApiError, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::ToSchema;

use crate::coverage::{OPEN_PROFILE, TERRITORY};

/// The indicators to offer, in the order to show them. The first one is to show at the start.
#[derive(Serialize, ToSchema)]
pub struct Indicators {
    indicators: Vec<Indicator>,
}

/// What is measured, and how to show it. Nothing here has to be known by the client: an
/// administrator adds an indicator and changes its display at any time.
#[derive(Serialize, ToSchema)]
pub struct Indicator {
    #[schema(example = "life-expectancy")]
    pub code: String,
    #[schema(example = "Espérance de vie")]
    name: String,
    /// Empty if it is not given.
    definition: String,
    /// To show the indicators of a theme together, in the order given. Empty if there is none.
    #[schema(example = "Santé")]
    theme: String,
    /// The unit of the figures on the map.
    unit: Unit,
    /// Most decimals to show. Null to show the figures as they are.
    decimals: Option<i64>,
    scale: ColorScale,
    /// Whether one figure sums up a year, so that the countries can be ranked year after year with
    /// `/v1/race`. False for what comes in waves, such as an epidemic.
    is_yearly: bool,
    #[serde(skip)]
    is_on_maps: bool,
    /// What its figures can be broken down by. Often empty.
    dimensions: Vec<Dimension>,
}

/// An axis along which a total is broken down, such as the function of the public spending.
#[derive(Serialize, ToSchema)]
struct Dimension {
    /// The key of `dimensions` in a figure.
    #[schema(example = "public-function")]
    code: String,
    #[schema(example = "Fonction")]
    name: String,
    values: Vec<DimensionValue>,
}

#[derive(Serialize, ToSchema)]
struct DimensionValue {
    /// The value of `dimensions` in a figure.
    #[schema(example = "health")]
    code: String,
    #[schema(example = "Santé")]
    name: String,
}

#[derive(Serialize, ToSchema)]
pub struct Unit {
    #[schema(example = "year")]
    code: String,
    #[schema(example = "ans")]
    name: String,
    /// To write after a figure rather than the name. Empty if there is none.
    symbol: String,
}

/// The colours of the figures on the map. There is one more colour than limits.
#[derive(Serialize, ToSchema)]
struct ColorScale {
    /// Where each colour starts after the first one, in increasing order: a figure equal to a
    /// limit is above it. Exact numbers, in strings. The same on every date.
    #[schema(example = json!(["50", "60", "70.5"]))]
    limits: Vec<String>,
    /// Colour of the highest figures, such as `#2E9E5B`. Null for that of the theme.
    high: Option<String>,
    /// Colour of the lowest figures, for a scale with two sides. They meet at 0 if the
    /// limits go around it, otherwise in the middle. Null if there is only one side: the lowest
    /// figures are then the least coloured.
    low: Option<String>,
}

#[derive(Deserialize)]
struct IndicatorRow {
    code: String,
    name: String,
    definition: String,
    theme: String,
    decimals: Option<i64>,
    limits: String,
    color: String,
    low_color: String,
    unit: String,
    unit_name: String,
    unit_symbol: String,
    keeps_last: bool,
    has_territories: bool,
}

#[derive(Deserialize)]
struct DimensionRow {
    indicator: String,
    dimension: String,
    dimension_name: String,
    value: String,
    value_name: String,
}

#[derive(Serialize, ToSchema)]
pub struct Figure {
    /// Exact number as published, in a string so that it is not rounded. Null if and only if
    /// `status` is `missing`, `not_applicable`, `not_collected` or `suppressed`: never show 0.
    #[schema(example = "53731387")]
    pub value: Option<String>,
    /// `reported`, `provisional`, `estimated`, `forecast`, or why there is no value.
    #[schema(example = "reported")]
    pub status: String,
    unit: Unit,
    /// Who is counted, in the words of the source. Empty if it does not say.
    population: String,
    /// Dimension code to value code, named by `/v1/indicators`. Empty for the total. The totals of
    /// a source come before their parts.
    #[schema(value_type = Object)]
    dimensions: serde_json::Value,
    pub period: Period,
    /// True when it was measured on a single day before the day asked, less than a year ago, and is
    /// still the latest of its series: show its date. `certainly_valid` is then false.
    pub is_earlier: bool,
    published_on: Option<Date>,
    method: Option<Method>,
    /// What this figure is for, among those of the same indicator: `reference`, the one to show
    /// first; `enrichment`, a complement; or `validation`, to compare with the reference.
    #[schema(example = "reference")]
    role: String,
    pub source: Source,
}

/// Reference period of a figure, period of works or term of office: `from` is included, `to` is not.
#[derive(Clone, Serialize, ToSchema)]
pub struct Period {
    pub from: Bound,
    pub to: Bound,
    /// False when it is only possibly valid on the day asked.
    pub certainly_valid: bool,
}

/// A date known more or less precisely. Both dates are null if it is `open` or `unknown`.
#[derive(Clone, Serialize, ToSchema)]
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
pub struct Source {
    pub code: String,
    pub name: String,
    pub publisher: String,
    /// Empty if there is none.
    pub url: String,
    /// Empty if it is not known.
    pub license: String,
    /// For this indicator or domain, and this territory: `official`, `international`, `community`, or null if it
    /// was not said. The reference is not always official: check before calling it so.
    #[schema(example = "official")]
    pub authority: Option<String>,
}

#[derive(Deserialize)]
struct FigureRow {
    indicator: String,
    subject_key: String,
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
    unit_name: String,
    unit_symbol: String,
    population: String,
    dimensions: serde_json::Value,
    method: Option<String>,
    method_version: Option<String>,
    source: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
    authority: Option<String>,
    support: Option<String>,
}

/// What can be shown, and how: names, units and colours.
#[utoipa::path(
    get,
    path = "/v1/indicators",
    responses(
        (status = 200, body = Indicators),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn indicators(State(bridge): State<Bridge>) -> Result<Json<Indicators>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    Ok(Json(Indicators {
        indicators: on_maps(&mut snapshot).await?,
    }))
}

/// The published indicators that some territory has, in the order to show them.
pub async fn on_maps(snapshot: &mut Snapshot<'_>) -> Result<Vec<Indicator>, Error> {
    let mut indicators = published(snapshot).await?;
    indicators.retain(|indicator| indicator.is_on_maps);
    Ok(indicators)
}

/// The published indicators, even those that only airports or stations have.
pub async fn published(snapshot: &mut Snapshot<'_>) -> Result<Vec<Indicator>, Error> {
    let rows: Vec<IndicatorRow> = snapshot.fetch("indicators", &[]).await?;
    let mut dimensions = dimensions(snapshot).await?;
    let given = |color: String| (!color.is_empty()).then_some(color);
    let indicators = rows.into_iter().map(|row| Indicator {
        dimensions: dimensions.remove(&row.code).unwrap_or_default(),
        code: row.code,
        name: row.name,
        definition: row.definition,
        theme: row.theme,
        unit: Unit {
            code: row.unit,
            name: row.unit_name,
            symbol: row.unit_symbol,
        },
        decimals: row.decimals,
        scale: ColorScale {
            limits: row.limits.split_whitespace().map(Into::into).collect(),
            high: given(row.color),
            low: given(row.low_color),
        },
        is_yearly: row.keeps_last,
        is_on_maps: row.has_territories,
    });
    Ok(indicators.collect())
}

/// What each published indicator is broken down by.
async fn dimensions(
    snapshot: &mut Snapshot<'_>,
) -> Result<BTreeMap<String, Vec<Dimension>>, Error> {
    let rows: Vec<DimensionRow> = snapshot.fetch("indicator_dimensions", &[]).await?;
    let mut found: BTreeMap<String, Vec<Dimension>> = BTreeMap::new();
    for row in rows {
        let known = found.entry(row.indicator).or_default();
        // The rows of a dimension follow one another.
        if known.last().is_none_or(|last| last.code != row.dimension) {
            known.push(Dimension {
                code: row.dimension,
                name: row.dimension_name,
                values: Vec::new(),
            });
        }
        if let Some(last) = known.last_mut() {
            last.values.push(DimensionValue {
                code: row.value,
                name: row.value_name,
            });
        }
    }
    Ok(found)
}

/// Refuses an indicator that is not published, as if it did not exist.
pub async fn check_published(snapshot: &mut Snapshot<'_>, code: &str) -> Result<(), ApiError> {
    if on_maps(snapshot).await?.iter().any(|one| one.code == code) {
        return Ok(());
    }
    Err(ApiError::new(
        StatusCode::NOT_FOUND,
        "unknown_indicator",
        "This indicator does not exist.",
    ))
}

/// By subject then by indicator, the reference first.
pub type Figures = BTreeMap<String, BTreeMap<String, Vec<Figure>>>;

/// The figures of the subject `key` of a kind, such as a territory, on a day.
pub async fn figures(
    snapshot: &mut Snapshot<'_>,
    kind: &str,
    key: &str,
    day: &str,
    now: &str,
) -> Result<Figures, Error> {
    let parameters = [
        ("subject_kind", kind),
        ("subject_key", key),
        ("day", day),
        ("at", now),
        ("capability", OPEN_PROFILE),
    ];
    Ok(by_subject(snapshot.fetch("figures", &parameters).await?))
}

/// The figures of `territories` that a map compares: totals in the unit of the indicator.
pub async fn map_figures(
    snapshot: &mut Snapshot<'_>,
    indicator: &str,
    territories: &[String],
    day: &str,
    now: &str,
) -> Result<Figures, Error> {
    let parameters = [
        ("indicator", indicator),
        ("subject_kind", TERRITORY),
        ("day", day),
        ("at", now),
        ("capability", OPEN_PROFILE),
    ];
    let rows = snapshot
        .fetch_among("figures", &parameters, "subject_key", territories)
        .await?;
    Ok(by_subject(rows))
}

fn by_subject(rows: Vec<FigureRow>) -> Figures {
    let mut found: BTreeMap<String, BTreeMap<String, Vec<Figure>>> = BTreeMap::new();
    for mut row in rows {
        let subject = found
            .entry(std::mem::take(&mut row.subject_key))
            .or_default();
        let figures = subject
            .entry(std::mem::take(&mut row.indicator))
            .or_default();
        // The rows come in the order of trust of their sources. A source can have several series.
        let is_reference = figures
            .first()
            .is_none_or(|first| first.source.code == row.source);
        figures.push(figure(row, is_reference));
    }
    found
}

fn figure(row: FigureRow, is_reference: bool) -> Figure {
    let role = if is_reference {
        "reference".into()
    } else {
        row.support.unwrap_or_else(|| "enrichment".into())
    };
    Figure {
        value: row
            .value
            .map(|value| as_published(&value, row.value_decimals)),
        status: row.status,
        unit: Unit {
            code: row.unit,
            name: row.unit_name,
            symbol: row.unit_symbol,
        },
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
            authority: row.authority,
        },
    }
}

/// `0.100000000000` with 2 decimals is `0.10`. The column always has more decimals than used.
pub fn as_published(value: &str, decimals: Option<usize>) -> String {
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
