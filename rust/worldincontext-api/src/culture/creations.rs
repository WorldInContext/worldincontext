//! The best known discoveries and works, with their authors.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::culture::people::PeopleDomain;
use crate::facts::{CitedSource, point};
use crate::map::{known_perspective, parsed};

/// `max_rows` of the query `creations`.
const MOST: u32 = 10_000;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct CreationsRequest {
    /// Day to show. It also chooses the borders of `territory_id`.
    #[param(value_type = Date, example = "1905-06-01")]
    at: String,
    /// `code` of one of the `domains`. The first one if it is left out.
    #[param(example = "sciences")]
    domain: Option<String>,
    /// Key of the viewpoint on borders: it draws the territory of `territory_id`.
    #[param(example = "reference")]
    perspective: String,
    /// Only those of this territory, as it was on that day. The whole world without it.
    territory_id: Option<Uuid>,
    /// Which ones to give.
    #[serde(default)]
    #[param(inline)]
    period: Period,
    /// Number of creations, from 1 to 10,000.
    #[serde(default = "default_limit")]
    #[param(default = 1000)]
    limit: u32,
}

fn default_limit() -> u32 {
    1000
}

/// `decade`: those of the ten years before that day. `past`: all those made before it. `all`: those
/// of every time, and those that nobody dates.
#[derive(Clone, Copy, Default, Deserialize, ToSchema)]
#[serde(rename_all = "lowercase")]
enum Period {
    Decade,
    #[default]
    Past,
    All,
}

/// The known discoveries or works of a domain, the best known first.
#[derive(Serialize, ToSchema)]
pub struct KnownCreations {
    at: Date,
    /// `code` of the domain that is given. Empty if there is none.
    domain: String,
    /// Every domain that has creations, whatever the day, in the order to show them.
    domains: Vec<PeopleDomain>,
    /// Creations found. If it is more than the list, tell the user.
    total: i64,
    creations: Vec<Creation>,
    /// Always show them: some licences require it.
    sources: Vec<CitedSource>,
}

#[derive(Serialize, ToSchema)]
struct Creation {
    #[schema(example = "Q12418")]
    code: String,
    #[schema(example = "La Joconde")]
    name: String,
    /// In a few words. Empty if it is not known.
    description: String,
    /// Empty if nobody is named.
    authors: Vec<Author>,
    /// Such as the impressionism. Empty if it is not known.
    movement: String,
    /// When, in words. Empty if it is not known.
    #[schema(example = "1503")]
    made: String,
    /// What is at `point`: where it was `made`, the `site` where it stands, the museum where it is
    /// `kept` today, or only the `country` it comes from. Empty if no place is known.
    #[schema(example = "kept")]
    place_kind: String,
    /// The place, by its name of today. Empty if it is not known.
    location: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw.
    point: Option<[f64; 2]>,
    /// Its page in the source. Empty if there is none.
    url: String,
    /// `code` of the one of the `sources` that describes it.
    source: String,
    /// False when it was only possibly made before that day.
    certainly_valid: bool,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Author {
    /// See `/v1/biographies/{code}`: some authors are not known there.
    #[schema(example = "Q762")]
    code: String,
    #[schema(example = "Léonard de Vinci")]
    name: String,
}

#[derive(Deserialize)]
struct Row {
    code: String,
    name: String,
    description: String,
    authors: Vec<Author>,
    movement: String,
    made: String,
    place_kind: String,
    location: String,
    latitude: Option<String>,
    longitude: Option<String>,
    url: String,
    source: String,
    certainly_valid: bool,
    total: i64,
}

/// A discovery or a work, whatever the day.
#[derive(Serialize, ToSchema)]
pub struct CreationDetail {
    creation: Told,
    /// The one that describes it. Always show it: some licences require it.
    sources: Vec<CitedSource>,
}

/// The same as in the list, without what depends on a day.
#[derive(Serialize, ToSchema)]
struct Told {
    code: String,
    name: String,
    /// In a few words. Empty if it is not known.
    description: String,
    /// Empty if nobody is named.
    authors: Vec<Author>,
    /// Such as the impressionism. Empty if it is not known.
    movement: String,
    /// When, in words. Empty if it is not known.
    made: String,
    /// See `/v1/creations`.
    place_kind: String,
    /// The place, by its name of today. Empty if it is not known.
    location: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw.
    point: Option<[f64; 2]>,
    /// Its page in the source. Empty if there is none.
    url: String,
}

#[derive(Deserialize)]
struct ToldRow {
    code: String,
    name: String,
    description: String,
    authors: Vec<Author>,
    movement: String,
    made: String,
    place_kind: String,
    location: String,
    latitude: Option<String>,
    longitude: Option<String>,
    url: String,
    source: String,
}

/// A discovery or a work, by its code.
#[utoipa::path(
    get,
    path = "/v1/creations/{code}",
    params(("code" = String, Path, example = "Q12418")),
    responses(
        (status = 200, body = CreationDetail),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_creation`"),
    ),
    security(("bearer" = []))
)]
pub async fn creation(
    State(bridge): State<Bridge>,
    ApiPath(code): ApiPath<String>,
) -> Result<Json<CreationDetail>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<ToldRow> = snapshot.fetch("creation", &[("code", &*code)]).await?;
    let Some(row) = rows.into_iter().next() else {
        return Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "unknown_creation",
            "No published source describes this creation.",
        ));
    };
    let mut sources: Vec<CitedSource> = snapshot.fetch("creation_sources", &[]).await?;
    sources.retain(|source| source.code == row.source);
    Ok(Json(CreationDetail {
        creation: Told {
            point: point(row.longitude.as_deref(), row.latitude.as_deref()),
            code: row.code,
            name: row.name,
            description: row.description,
            authors: row.authors,
            movement: row.movement,
            made: row.made,
            place_kind: row.place_kind,
            location: row.location,
            url: row.url,
        },
        sources,
    }))
}

/// The best known discoveries and works made before a day, in the world or in a territory.
///
/// One without a known place is only in the list of the world. A work that is kept in a country was
/// often made in another one: say what the place is.
#[utoipa::path(
    get,
    path = "/v1/creations",
    params(CreationsRequest),
    responses(
        (status = 200, body = KnownCreations),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_domain` or `unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn creations(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<CreationsRequest>,
) -> Result<Json<KnownCreations>, ApiError> {
    let at = parsed(&request.at)?;
    if !(1..=MOST).contains(&request.limit) {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "invalid_parameter",
            "The limit must be between 1 and 10,000.",
        ));
    }
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let domains: Vec<PeopleDomain> = snapshot.fetch("creation_domains", &[]).await?;
    let domain = PeopleDomain::chosen(&domains, request.domain)?;
    let limit = request.limit.to_string();
    let territory = request.territory_id.map(|id| id.to_string());
    let period = match request.period {
        Period::Decade => "decade",
        Period::Past => "past",
        Period::All => "all",
    };
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("domain", &domain),
        ("perspective", &request.perspective),
        ("period", period),
        ("limit", &limit),
    ];
    parameters.extend(territory.iter().map(|id| ("territory_id", &**id)));
    let rows: Vec<Row> = snapshot.fetch("creations", &parameters).await?;
    let sources = snapshot.fetch("creation_sources", &[]).await?;
    Ok(Json(KnownCreations {
        at,
        domain,
        domains,
        total: rows.first().map_or(0, |row| row.total),
        creations: rows
            .into_iter()
            .map(|row| Creation {
                point: point(row.longitude.as_deref(), row.latitude.as_deref()),
                code: row.code,
                name: row.name,
                description: row.description,
                authors: row.authors,
                movement: row.movement,
                made: row.made,
                place_kind: row.place_kind,
                location: row.location,
                url: row.url,
                source: row.source,
                certainly_valid: row.certainly_valid,
            })
            .collect(),
        sources,
    }))
}
