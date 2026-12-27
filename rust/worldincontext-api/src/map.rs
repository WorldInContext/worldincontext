use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use time::Date;
use time::macros::format_description;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{Coverage, coverage, now};

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct MapRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
    /// Key of the viewpoint on borders. There is no default: see the query `perspectives`.
    #[param(example = "demo")]
    perspective: String,
    /// What the user consults: it decides what can be opened.
    #[param(example = "population")]
    domain: String,
    /// Language of the names, as a BCP 47 tag.
    #[param(example = "fr")]
    language: String,
}

/// A GeoJSON `FeatureCollection`, with the context that was used.
#[derive(Serialize, ToSchema)]
pub struct Map {
    #[serde(rename = "type")]
    #[schema(example = "FeatureCollection")]
    kind: &'static str,
    context: MapContext,
    features: Vec<Feature>,
}

#[derive(Serialize, ToSchema)]
struct MapContext {
    at: Date,
    domain: String,
    language: String,
    /// Tell the user which viewpoint the borders come from.
    perspective: Perspective,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Perspective {
    key: String,
    name: String,
    description: String,
}

#[derive(Serialize, ToSchema)]
struct Feature {
    #[serde(rename = "type")]
    #[schema(example = "Feature")]
    kind: &'static str,
    /// Identifies this shape. The territory is in `properties`.
    id: i64,
    /// A GeoJSON geometry: usually a polygon, but a territory can be a point.
    #[schema(value_type = Object)]
    geometry: Box<RawValue>,
    properties: FeatureProperties,
}

#[derive(Serialize, ToSchema)]
struct FeatureProperties {
    /// Stable identifier. It can appear twice when the date of a border change is uncertain.
    territory_id: Uuid,
    /// Usually one name; several when the date of a change is uncertain; none if not known in
    /// this language.
    names: Vec<String>,
    /// False when this shape is only possible on that day.
    certainly_valid: bool,
    coverage: Coverage,
}

#[derive(Deserialize)]
struct ShapeRow {
    territory_id: Uuid,
    geometry_version_id: i64,
    certainly_valid: bool,
    names: Vec<String>,
    geometry: Box<RawValue>,
}

/// The territories on a day, and which ones can be opened.
#[utoipa::path(
    get,
    path = "/v1/map",
    params(MapRequest),
    responses(
        (status = 200, body = Map),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn map(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<MapRequest>,
) -> Result<Json<Map>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let shapes: Vec<ShapeRow> = snapshot
        .fetch(
            "territory_map",
            &[
                ("valid_at", &request.at),
                ("perspective", &request.perspective),
                ("language", &request.language),
            ],
        )
        .await?;
    let perspectives: Vec<Perspective> = snapshot.fetch("perspectives", &[]).await?;
    let perspective = perspectives
        .into_iter()
        .find(|perspective| perspective.key == request.perspective)
        .ok_or_else(|| {
            ApiError::new(
                StatusCode::NOT_FOUND,
                "unknown_perspective",
                "This perspective does not exist.",
            )
        })?;
    let now = now();
    let covered = coverage(&mut snapshot, &request.domain, None, &request.at, &now).await?;

    let features = shapes
        .into_iter()
        .map(|shape| Feature {
            kind: "Feature",
            id: shape.geometry_version_id,
            geometry: shape.geometry,
            properties: FeatureProperties {
                territory_id: shape.territory_id,
                names: shape.names,
                certainly_valid: shape.certainly_valid,
                coverage: covered
                    .get(&shape.territory_id.to_string())
                    .cloned()
                    .unwrap_or_default(),
            },
        })
        .collect();
    Ok(Json(Map {
        kind: "FeatureCollection",
        context: MapContext {
            at: parsed(&request.at)?,
            domain: request.domain,
            language: request.language,
            perspective,
        },
        features,
    }))
}

/// The engine has already accepted this date.
pub fn parsed(day: &str) -> Result<Date, ApiError> {
    Date::parse(day, format_description!("[year]-[month]-[day]")).map_err(|_| {
        ApiError::new(
            StatusCode::BAD_REQUEST,
            "invalid_parameter",
            "The date is not valid.",
        )
    })
}
