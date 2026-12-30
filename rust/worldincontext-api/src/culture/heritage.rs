use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};

use crate::economy::works::point;
use crate::indicators::{Bound, Period};
use crate::map::parsed;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct SitesRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1990-06-01")]
    at: String,
    /// `code` of one of the `kinds`. The first one if it is left out.
    #[param(example = "world-heritage")]
    kind: Option<String>,
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct SiteRequest {
    /// Day to judge whether the period is certain.
    #[param(value_type = Date, example = "1990-06-01")]
    at: String,
}

/// The sites of a kind on a day, the best known first.
#[derive(Serialize, ToSchema)]
pub struct Sites {
    at: Date,
    /// `code` of the kind that is given. Empty if there is none.
    kind: String,
    /// Every kind that has sites, whatever the day, in the order to show them.
    kinds: Vec<Kind>,
    sites: Vec<Site>,
    /// Those of the kind. Always show them: some licences require it.
    sources: Vec<HeritageSource>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Kind {
    #[schema(example = "world-heritage")]
    code: String,
    /// In French.
    #[schema(example = "Patrimoine mondial")]
    name: String,
    description: String,
    /// First day with sites. Null if some were always there, as far as the map goes.
    first_day: Option<Date>,
}

#[derive(Serialize, ToSchema)]
struct Site {
    id: i64,
    /// In French if it is known.
    name: String,
    /// What it is, such as a castle. Empty if it is not known.
    nature: String,
    /// The town, the region or the country of today, not of the day asked.
    location: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw.
    point: Option<[f64; 2]>,
    /// False when it is only possibly there, or listed, on that day.
    certainly_valid: bool,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct HeritageSource {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as which sites the source leaves out.
    note: String,
}

#[derive(Deserialize)]
struct SiteRow {
    id: i64,
    name: String,
    nature: String,
    location: String,
    latitude: Option<String>,
    longitude: Option<String>,
    certainly_valid: bool,
}

/// Everything that is known of a site.
#[derive(Serialize, ToSchema)]
pub struct SiteDetail {
    id: i64,
    kind: String,
    name: String,
    nature: String,
    location: String,
    /// What the start of `period` is: `built`, or `listed` for its protection. Then the site was
    /// already there before: never say that it was built that day.
    #[schema(example = "built")]
    starts_when: String,
    /// When it was built, in French words, even before the year 1. Empty if it is not known.
    #[schema(example = "XIIe siècle")]
    built: String,
    protections: Vec<Protection>,
    /// To its destruction, or to the end of its protection.
    period: Period,
    /// Its page in the source. Empty if there is none.
    url: String,
    /// `code` of the source.
    source: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Protection {
    #[schema(example = "Monument historique")]
    name: String,
    /// In words. Empty if it is not known.
    #[schema(example = "1862")]
    since: String,
}

#[derive(Deserialize)]
struct DetailRow {
    id: i64,
    kind: String,
    name: String,
    nature: String,
    location: String,
    starts_when: String,
    built: String,
    protections: Vec<Protection>,
    url: String,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    source: String,
}

/// The world heritage or the monuments of a day.
///
/// An empty area does not mean that nothing stood there.
#[utoipa::path(
    get,
    path = "/v1/heritage",
    params(SitesRequest),
    responses(
        (status = 200, body = Sites),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_kind`"),
    ),
    security(("bearer" = []))
)]
pub async fn sites(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<SitesRequest>,
) -> Result<Json<Sites>, ApiError> {
    let at = parsed(&request.at)?;
    let mut snapshot = bridge.engine().snapshot().await?;
    let kinds: Vec<Kind> = snapshot.fetch("heritage_kinds", &[]).await?;
    let kind = match request.kind {
        Some(code) if kinds.iter().any(|kind| kind.code == code) => code,
        Some(_) => {
            return Err(ApiError::new(
                StatusCode::NOT_FOUND,
                "unknown_kind",
                "No site is of this kind.",
            ));
        }
        None => kinds
            .first()
            .map(|kind| kind.code.clone())
            .unwrap_or_default(),
    };
    let rows: Vec<SiteRow> = snapshot
        .fetch(
            "heritage_sites",
            &[("valid_at", &*request.at), ("kind", &*kind)],
        )
        .await?;
    let sources = snapshot
        .fetch("heritage_sources", &[("kind", &*kind)])
        .await?;
    Ok(Json(Sites {
        at,
        kind,
        kinds,
        sites: rows
            .into_iter()
            .map(|row| Site {
                id: row.id,
                name: row.name,
                nature: row.nature,
                location: row.location,
                point: point(row.longitude.as_deref(), row.latitude.as_deref()),
                certainly_valid: row.certainly_valid,
            })
            .collect(),
        sources,
    }))
}

/// A site of the heritage: when it was built, and what protects it.
#[utoipa::path(
    get,
    path = "/v1/heritage/{id}",
    params(("id" = i64, Path, description = "`id` of a site of `/v1/heritage`"), SiteRequest),
    responses(
        (status = 200, body = SiteDetail),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_site`"),
    ),
    security(("bearer" = []))
)]
pub async fn site(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<i64>,
    ApiQuery(request): ApiQuery<SiteRequest>,
) -> Result<Json<SiteDetail>, ApiError> {
    let id = id.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<DetailRow> = snapshot
        .fetch(
            "heritage_site",
            &[("site_id", &*id), ("valid_at", &*request.at)],
        )
        .await?;
    let Some(row) = rows.into_iter().next() else {
        return Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "unknown_site",
            "This site is not known.",
        ));
    };
    Ok(Json(SiteDetail {
        id: row.id,
        kind: row.kind,
        name: row.name,
        nature: row.nature,
        location: row.location,
        starts_when: row.starts_when,
        built: row.built,
        protections: row.protections,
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
        url: row.url,
        source: row.source,
    }))
}
