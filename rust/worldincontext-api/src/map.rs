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

use crate::coverage::{Coverage, OPEN_PROFILE, TERRITORY, coverage, now, openings};
use crate::facts::Period;
use crate::indicators::{check_published, map_figures};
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
    /// Code of the indicator to compare, from `/v1/indicators`. Without it, the map has no figure.
    #[param(example = "population")]
    indicator: Option<String>,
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
    indicator: Option<String>,
    language: String,
    /// Tell the user which viewpoint the borders come from.
    perspective: Perspective,
    /// The territory whose parts are drawn. Null for the whole map.
    within: Option<Uuid>,
    /// Citations of the sources of the shapes on this map. Always show them: some licences
    /// require it.
    #[schema(example = json!(["Cliopatria 0.2.1, Seshat Global History Databank, CC BY 4.0"]))]
    sources: Vec<String>,
    /// The sources of the figures on this map. Always show them too.
    figure_sources: Vec<FigureSource>,
}

#[derive(Clone, Deserialize, Serialize, ToSchema)]
pub struct FigureSource {
    pub code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
}

/// The figure to colour a territory with: the first one of its profile that can be compared with
/// those of the others.
#[derive(Clone, Serialize, ToSchema)]
struct MapFigure {
    /// As in the profile: null when there is none, and `status` says why.
    #[schema(example = "53731387")]
    value: Option<String>,
    #[schema(example = "reported")]
    status: String,
    period: Period,
    /// True when it was measured before the day asked, and is still the latest of its series.
    is_earlier: bool,
    /// Code of the source, among `figure_sources`.
    source: String,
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
    pub by_parent: bool,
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
    /// Whether the profile opens on that day, for this indicator or another one.
    opens_profile: bool,
    /// What else can be opened on that day, with or without figures, such as `government`: see
    /// `/v1/territories/{id}/government`.
    #[schema(example = json!(["government"]))]
    open_domains: Vec<String>,
    /// For the indicator asked.
    coverage: Coverage,
    /// What can be drawn `within` this territory on that day. Often empty.
    divisions: Vec<Division>,
    /// In the unit of the indicator. Null if the territory has no figure to compare on that day:
    /// say so, and never take it for 0.
    figure: Option<MapFigure>,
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
struct DomainRow {
    subject_key: String,
    domain: String,
}

#[derive(Deserialize)]
struct ShapeRow {
    territory_id: Uuid,
    geometry_version_id: i64,
    certainly_valid: bool,
    names: Vec<String>,
    geometry: Box<RawValue>,
}

impl Perspective {
    /// Refuses to draw everything when there are too many shapes for one map.
    pub fn check_within(&self, is_within: bool) -> Result<(), ApiError> {
        if self.by_parent && !is_within {
            return Err(ApiError::new(
                StatusCode::BAD_REQUEST,
                "within_required",
                "This perspective is only drawn within one territory.",
            ));
        }
        Ok(())
    }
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

/// The territories on a day, their figures, and which ones can be opened.
#[utoipa::path(
    get,
    path = "/v1/map",
    params(MapRequest),
    responses(
        (status = 200, body = Map),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`, `within_required`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective` or `unknown_indicator`"),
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
    perspective.check_within(within.is_some())?;
    parameters.push(("language", &*request.language));
    let shapes: Vec<ShapeRow> = snapshot.fetch("territory_map", &parameters).await?;

    let shown: BTreeSet<_> = shapes.iter().map(|shape| shape.territory_id).collect();
    let shown: Vec<_> = shown.iter().map(Uuid::to_string).collect();
    let others = other_names(&mut snapshot, &request.at, &request.language, &shown).await?;
    let now = now();
    let open = openings(&mut snapshot, TERRITORY, &shown, &request.at, &now).await?;
    let rows: Vec<DomainRow> = snapshot
        .fetch_among(
            "open_domains",
            &[
                ("subject_kind", TERRITORY),
                ("day", &request.at),
                ("at", &now),
                ("capability", OPEN_PROFILE),
            ],
            "subject_key",
            &shown,
        )
        .await?;
    let mut domains: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for row in rows {
        domains.entry(row.subject_key).or_default().push(row.domain);
    }
    let divided = divisions(&mut snapshot, &request.at, &shown, &perspectives).await?;
    let mut covered = BTreeMap::new();
    let mut found = BTreeMap::new();
    if let Some(indicator) = &request.indicator {
        check_published(&mut snapshot, indicator).await?;
        covered = coverage(&mut snapshot, indicator, &shown, &request.at, &now).await?;
        found = map_figures(&mut snapshot, indicator, &shown, &request.at, &now).await?;
    }
    let mut figure_sources = BTreeMap::new();
    let mut compared = BTreeMap::new();
    for (key, indicators) in found {
        let first = indicators.into_values().flatten().next();
        let Some(figure) = first else {
            continue;
        };
        let source = figure.source;
        let code = source.code.clone();
        figure_sources
            .entry(code.clone())
            .or_insert_with(|| FigureSource {
                code: source.code,
                name: source.name,
                publisher: source.publisher,
                url: source.url,
                license: source.license,
            });
        let figure = MapFigure {
            value: figure.value,
            status: figure.status,
            period: figure.period,
            is_earlier: figure.is_earlier,
            source: code,
        };
        compared.insert(key, figure);
    }

    let features = shapes
        .into_iter()
        .map(|shape| {
            let key = shape.territory_id.to_string();
            Feature {
                kind: "Feature",
                id: shape.geometry_version_id,
                geometry: shape.geometry,
                properties: FeatureProperties {
                    territory_id: shape.territory_id,
                    opens_profile: open.contains_key(&key),
                    open_domains: domains.get(&key).cloned().unwrap_or_default(),
                    figure: compared.get(&key).cloned(),
                    // A territory can have several shapes on that day.
                    other_names: others.get(&shape.territory_id).cloned().unwrap_or_default(),
                    names: shape.names,
                    certainly_valid: shape.certainly_valid,
                    coverage: covered.get(&key).cloned().unwrap_or_default(),
                    divisions: divided
                        .get(&shape.territory_id)
                        .cloned()
                        .unwrap_or_default(),
                },
            }
        })
        .collect();
    Ok(Json(Map {
        kind: "FeatureCollection",
        context: MapContext {
            at: parsed(&request.at)?,
            indicator: request.indicator,
            language: request.language,
            perspective,
            within: request.within,
            sources: sources.into_iter().map(|row| row.source).collect(),
            figure_sources: figure_sources.into_values().collect(),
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
