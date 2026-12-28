use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::query_engine::Snapshot;
use django_rust_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use time::Date;
use time::macros::format_description;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{Coverage, coverage, now};
use crate::names::{OtherName, other_names};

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
    /// Only draw what this territory is divided into: its regions, its municipalities… Needed for
    /// the viewpoints that are `by_parent`. See `divisions` on the map.
    within: Option<Uuid>,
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
    /// The territory whose parts are drawn. Null for the whole map.
    within: Option<Uuid>,
    /// Citations of the sources of the shapes on this map. Always show them: some licences
    /// require it.
    #[schema(example = json!(["Cliopatria 0.2.1, Seshat Global History Databank, CC BY 4.0"]))]
    sources: Vec<String>,
}

#[derive(Deserialize)]
struct MapSource {
    source: String,
}

#[derive(Clone, Deserialize, Serialize, ToSchema)]
pub struct Perspective {
    key: String,
    name: String,
    description: String,
    /// True when it has too many shapes for one map: it is only drawn `within` a territory.
    by_parent: bool,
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
    /// Only when `names` is empty: the names known in other languages. Show the language too.
    other_names: Vec<OtherName>,
    /// False when this shape is only possible on that day.
    certainly_valid: bool,
    coverage: Coverage,
    /// What can be drawn `within` this territory on that day. Often empty.
    divisions: Vec<Division>,
}

/// The parts of a territory, from one viewpoint.
#[derive(Clone, Serialize, ToSchema)]
struct Division {
    /// Key of the viewpoint to ask for.
    #[schema(example = "reference-level-2")]
    perspective: String,
    /// Its name.
    name: String,
    /// How many parts there are.
    territories: i64,
}

#[derive(Deserialize)]
struct DivisionRow {
    territory_id: Uuid,
    perspective: String,
    territories: i64,
}

#[derive(Deserialize)]
struct ShapeRow {
    territory_id: Uuid,
    geometry_version_id: i64,
    certainly_valid: bool,
    names: Vec<String>,
    geometry: Box<RawValue>,
}

/// The perspective of this key, or the error to answer.
pub async fn known_perspective(
    snapshot: &mut Snapshot<'_>,
    key: &str,
) -> Result<Perspective, ApiError> {
    find(&snapshot.fetch("perspectives", &[]).await?, key)
}

fn find(perspectives: &[Perspective], key: &str) -> Result<Perspective, ApiError> {
    perspectives
        .iter()
        .find(|perspective| perspective.key == key)
        .cloned()
        .ok_or_else(|| {
            ApiError::new(
                StatusCode::NOT_FOUND,
                "unknown_perspective",
                "This perspective does not exist.",
            )
        })
}

/// The territories on a day, and which ones can be opened.
#[utoipa::path(
    get,
    path = "/v1/map",
    params(MapRequest),
    responses(
        (status = 200, body = Map),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`, `within_required`"),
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
    let perspectives: Vec<Perspective> = snapshot.fetch("perspectives", &[]).await?;
    let within = request.within.map(|id| id.to_string());
    let within = within.as_deref().map(|id| ("within", id));
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("perspective", &*request.perspective),
    ];
    parameters.extend(within);
    let sources: Vec<MapSource> = snapshot.fetch("map_sources", &parameters).await?;
    let perspective = find(&perspectives, &request.perspective)?;
    if perspective.by_parent && within.is_none() {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "within_required",
            "This perspective is only drawn within one territory.",
        ));
    }
    parameters.push(("language", &*request.language));
    let shapes: Vec<ShapeRow> = snapshot.fetch("territory_map", &parameters).await?;

    let shown: BTreeSet<_> = shapes.iter().map(|shape| shape.territory_id).collect();
    let shown: Vec<_> = shown.iter().map(Uuid::to_string).collect();
    let others = other_names(&mut snapshot, &request.at, &request.language, &shown).await?;
    let now = now();
    let covered = coverage(&mut snapshot, &request.domain, &shown, &request.at, &now).await?;
    let divided = divisions(&mut snapshot, &request.at, &shown, &perspectives).await?;

    let features = shapes
        .into_iter()
        .map(|shape| Feature {
            kind: "Feature",
            id: shape.geometry_version_id,
            geometry: shape.geometry,
            properties: FeatureProperties {
                territory_id: shape.territory_id,
                // A territory can have several shapes on that day.
                other_names: others.get(&shape.territory_id).cloned().unwrap_or_default(),
                names: shape.names,
                certainly_valid: shape.certainly_valid,
                coverage: covered
                    .get(&shape.territory_id.to_string())
                    .cloned()
                    .unwrap_or_default(),
                divisions: divided
                    .get(&shape.territory_id)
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
            within: request.within,
            sources: sources.into_iter().map(|row| row.source).collect(),
        },
        features,
    }))
}

/// What each of `territories` is divided into, for those that are.
async fn divisions(
    snapshot: &mut Snapshot<'_>,
    day: &str,
    territories: &[String],
    perspectives: &[Perspective],
) -> Result<BTreeMap<Uuid, Vec<Division>>, ApiError> {
    let rows: Vec<DivisionRow> = snapshot
        .fetch_among(
            "territory_divisions",
            &[("valid_at", day)],
            "territory_id",
            territories,
        )
        .await?;
    let mut found: BTreeMap<Uuid, Vec<Division>> = BTreeMap::new();
    for row in rows {
        let name = find(perspectives, &row.perspective)?.name;
        found.entry(row.territory_id).or_default().push(Division {
            perspective: row.perspective,
            name,
            territories: row.territories,
        });
    }
    Ok(found)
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
