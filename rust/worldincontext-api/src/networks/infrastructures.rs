//! Roads, railways, ports, airports, power stations: what is built, where, and since when.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{INFRASTRUCTURE, OPEN_PROFILE, now, openings};
use crate::indicators::{Bound, Figure, Indicator, Period, as_published, figures, published};
use crate::map::{known_perspective, parsed};

/// `max_rows` of the query `infrastructures`.
const MOST: u32 = 10_000;

/// What can be shown, in the order to offer it.
#[derive(Serialize, ToSchema)]
pub struct InfrastructureKinds {
    kinds: Vec<InfrastructureKind>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct InfrastructureKind {
    #[schema(example = "power-plants")]
    code: String,
    #[schema(example = "Centrales électriques")]
    name: String,
    description: String,
    /// Whether they are lines, such as roads, rather than points.
    is_line: bool,
    /// What the sizes count. Empty if they have none.
    #[schema(example = "MW")]
    unit: String,
    /// In the order to show them.
    categories: Vec<InfrastructureCategory>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct InfrastructureCategory {
    #[schema(example = "nuclear")]
    code: String,
    #[schema(example = "Nucléaire")]
    name: String,
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct InfrastructuresRequest {
    /// Day to show.
    #[param(value_type = Date, example = "2020-06-01")]
    at: String,
    /// Code of one of `/v1/infrastructure-kinds`.
    #[param(example = "power-plants")]
    kind: String,
    /// Key of the viewpoint on borders: it draws the territory of `territory_id`.
    #[param(example = "reference")]
    perspective: String,
    /// Only those in this territory, as it was on that day. The whole world without it.
    territory_id: Option<Uuid>,
    /// Number of points, from 1 to 10,000.
    #[serde(default = "default_limit")]
    #[param(default = 500)]
    limit: u32,
}

fn default_limit() -> u32 {
    500
}

/// The infrastructures of one kind on a day: points or lines, never both.
#[derive(Serialize, ToSchema)]
pub struct Infrastructures {
    at: Date,
    /// Points known on that day. If it is more than the list, tell the user.
    total: i64,
    /// The largest first, then the most important ones.
    points: Vec<InfrastructurePoint>,
    /// The whole world only has the main lines: ask for a territory to have the others.
    lines: Vec<InfrastructureLines>,
    /// Every published source of this kind. Always show them: some licences require it.
    sources: Vec<InfrastructureSource>,
}

#[derive(Serialize, ToSchema)]
struct InfrastructurePoint {
    id: i64,
    /// The same when its source corrects it: ask for its figures with it.
    record: Uuid,
    /// Code of a category of the kind.
    #[schema(example = "nuclear")]
    category: String,
    /// In the source, or in its field, such as the IATA code of an airport. Empty if there is none.
    #[schema(example = "CDG")]
    code: String,
    /// Empty if it is not known.
    name: String,
    /// The town that it serves or where it is. Empty if it is not known.
    place: String,
    /// In the words of the source. Empty if it is not known.
    owner: String,
    /// Exact number, in the unit of the kind. Null if it is not known: never show 0.
    #[schema(example = "900.000")]
    size: Option<String>,
    longitude: f64,
    latitude: f64,
    /// From its opening to its closure. A source often knows neither.
    period: Period,
    /// A day on which the source says that it was there. Null if it does not say.
    seen_on: Option<Date>,
    /// A web page about it. Often empty.
    evidence: String,
    /// Code of the source, among `sources`.
    source: String,
}

/// Every line of a category, in one drawing. It is simplified: nobody can find their way with it.
#[derive(Deserialize, Serialize, ToSchema)]
struct InfrastructureLines {
    /// Code of a category of the kind.
    #[schema(example = "major")]
    category: String,
    /// Code of the source, among `sources`.
    source: String,
    /// Number of lines in the source. It depends on how it cuts them.
    lines: i64,
    /// False when the source no longer said on that day if they were still there.
    certainly_valid: bool,
    /// A GeoJSON `MultiLineString`.
    #[schema(value_type = Object)]
    shape: Box<RawValue>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct InfrastructureSource {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as what the source leaves out.
    note: String,
    /// First day with something to show.
    first_day: Option<Date>,
}

#[derive(Deserialize)]
struct PointRow {
    id: i64,
    record: Uuid,
    total: i64,
    category: String,
    code: String,
    name: String,
    place: String,
    owner: String,
    size: Option<String>,
    longitude: String,
    latitude: String,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    seen_on: Option<Date>,
    certainly_valid: bool,
    evidence: String,
    source: String,
}

/// What kinds of infrastructures there are: roads, airports, power stations…
#[utoipa::path(
    get,
    path = "/v1/infrastructure-kinds",
    responses(
        (status = 200, body = InfrastructureKinds),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn kinds(State(bridge): State<Bridge>) -> Result<Json<InfrastructureKinds>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let kinds = snapshot.fetch("infrastructure_kinds", &[]).await?;
    Ok(Json(InfrastructureKinds { kinds }))
}

/// The infrastructures of one kind on a day, in the world or in a territory.
///
/// An empty area does not mean that it had none. Many sources do not know since when an
/// infrastructure is there: it is then only shown from the day on which they saw it. The answer
/// is empty for a kind that does not exist.
#[utoipa::path(
    get,
    path = "/v1/infrastructures",
    params(InfrastructuresRequest),
    responses(
        (status = 200, body = Infrastructures),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn infrastructures(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<InfrastructuresRequest>,
) -> Result<Json<Infrastructures>, ApiError> {
    if !(1..=MOST).contains(&request.limit) {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "invalid_parameter",
            "The limit must be between 1 and 10,000.",
        ));
    }
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let limit = request.limit.to_string();
    let territory = request.territory_id.map(|id| id.to_string());
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("kind", &request.kind),
        ("perspective", &request.perspective),
    ];
    parameters.extend(territory.iter().map(|id| ("territory_id", &**id)));
    // A kind only has points or lines: the other list is empty.
    let lines = snapshot.fetch("infrastructure_lines", &parameters).await?;
    parameters.push(("limit", &limit));
    let rows: Vec<PointRow> = snapshot.fetch("infrastructures", &parameters).await?;
    let sources = snapshot
        .fetch("infrastructure_sources", &[("kind", &request.kind)])
        .await?;
    Ok(Json(Infrastructures {
        at: parsed(&request.at)?,
        total: rows.first().map_or(0, |row| row.total),
        points: rows.into_iter().filter_map(point).collect(),
        lines,
        sources,
    }))
}

fn point(row: PointRow) -> Option<InfrastructurePoint> {
    Some(InfrastructurePoint {
        id: row.id,
        record: row.record,
        category: row.category,
        code: row.code,
        name: row.name,
        place: row.place,
        owner: row.owner,
        size: row.size,
        longitude: row.longitude.parse().ok()?,
        latitude: row.latitude.parse().ok()?,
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
        seen_on: row.seen_on,
        evidence: row.evidence,
        source: row.source,
    })
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct FiguresRequest {
    /// Day to show.
    #[param(value_type = Date, example = "2019-06-01")]
    at: String,
}

/// What is counted in an infrastructure, such as the passengers of an airport.
#[derive(Serialize, ToSchema)]
pub struct InfrastructureFigures {
    at: Date,
    /// In the order to show them. Often empty: it does not mean that nobody uses it.
    indicators: Vec<InfrastructureTraffic>,
}

#[derive(Serialize, ToSchema)]
struct InfrastructureTraffic {
    /// Some of them are not in `/v1/indicators`, because no territory has them.
    indicator: Indicator,
    /// Set when all the figures end before the day asked: they are then those of that day.
    last_day: Option<Date>,
    /// Those of the day, as in the profile of a territory.
    figures: Vec<Figure>,
    /// One total a year, from the first to the last known. Years without a figure are left out.
    years: Vec<InfrastructureYear>,
}

#[derive(Serialize, ToSchema)]
struct InfrastructureYear {
    #[schema(example = 2019)]
    year: i64,
    /// Exact number, in the unit of the indicator.
    #[schema(example = "76150007")]
    value: String,
    /// See `status` in the figures of a territory.
    status: String,
    /// Code of the source. Two sources can count in different ways: never compare their years.
    source: String,
}

#[derive(Deserialize)]
struct YearRow {
    year: i64,
    value: String,
    value_decimals: Option<usize>,
    status: String,
    source: String,
}

/// The traffic of an airport or a station on a day, and year after year.
///
/// The answer is empty when nothing is known on that day nor before, and for an infrastructure that
/// does not exist.
#[utoipa::path(
    get,
    path = "/v1/infrastructures/{record}/figures",
    params(("record" = Uuid, Path, description = "`record` of the infrastructure"), FiguresRequest),
    responses(
        (status = 200, body = InfrastructureFigures),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn traffic(
    State(bridge): State<Bridge>,
    ApiPath(record): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<FiguresRequest>,
) -> Result<Json<InfrastructureFigures>, ApiError> {
    let at = parsed(&request.at)?;
    let (key, now) = (record.to_string(), now());
    let keys = std::slice::from_ref(&key);
    let mut snapshot = bridge.engine().snapshot().await?;
    let mut open = openings(&mut snapshot, INFRASTRUCTURE, keys, &request.at, &now)
        .await?
        .remove(&key)
        .unwrap_or_default();
    let mut found = figures(&mut snapshot, INFRASTRUCTURE, &key, &request.at, &now)
        .await?
        .remove(&key)
        .unwrap_or_default();
    let mut indicators = Vec::new();
    for indicator in published(&mut snapshot).await? {
        let Some(last_day) = open.remove(&indicator.code) else {
            continue;
        };
        let parameters = [
            ("indicator", &*indicator.code),
            ("subject_kind", INFRASTRUCTURE),
            ("at", &now),
            ("capability", OPEN_PROFILE),
        ];
        let years: Vec<YearRow> = snapshot
            .fetch_among("race", &parameters, "subject_key", keys)
            .await?;
        let figures = found.remove(&indicator.code).unwrap_or_default();
        let years = years.into_iter().map(|row| InfrastructureYear {
            year: row.year,
            value: as_published(&row.value, row.value_decimals),
            status: row.status,
            source: row.source,
        });
        indicators.push(InfrastructureTraffic {
            last_day,
            figures,
            years: years.collect(),
            indicator,
        });
    }
    Ok(Json(InfrastructureFigures { at, indicators }))
}
