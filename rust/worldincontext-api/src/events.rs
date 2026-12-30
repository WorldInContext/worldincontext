use std::collections::BTreeSet;

use axum::Json;
use axum::extract::State;
use django_rust_bridge::query_engine::Snapshot;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use serde_json::value::RawValue;
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::indicators::{Bound, Period};
use crate::map::{known_perspective, parsed};

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct EventsRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1918-06-01")]
    at: String,
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct TerritoryEventsRequest {
    /// Day of the outline of the territory. The events are those of its whole history.
    #[param(value_type = Date, example = "1918-06-01")]
    at: String,
    /// Key of the viewpoint on borders that draws the outline.
    #[param(example = "reference")]
    perspective: String,
}

/// Events, the oldest first.
#[derive(Serialize, ToSchema)]
pub struct Events {
    at: Date,
    /// They can overlap, such as a pandemic and one of its waves: never add their deaths.
    events: Vec<Event>,
    /// Every published source. Always show those of the events: some licences require it.
    sources: Vec<EventSource>,
    /// Citations of the sources of the points. Always show them with the marks: some licences
    /// require it.
    point_sources: BTreeSet<String>,
}

#[derive(Serialize, ToSchema)]
struct Event {
    id: i64,
    /// What kind of event it is: `epidemic`, `war`, `revolution`, `treaty`, `invention`,
    /// `conflict` for an armed conflict since 1989, `fight` for a battle or a siege, `earthquake`,
    /// `eruption`, `volcanic-accident` for deaths on a volcano without a confirmed eruption, or
    /// `news` for a fact of the day. New ones can appear: show `category_name` for those that you
    /// do not know.
    #[schema(example = "epidemic")]
    category: String,
    /// In French.
    #[schema(example = "Épidémie")]
    category_name: String,
    /// In French. For an epidemic, its usual name or its disease.
    #[schema(example = "Variole")]
    title: String,
    /// Where it happened, in the words of the source. Empty if it does not say.
    location: String,
    /// The places recognized in `location`. Some can be missing, and it can be empty: then only
    /// `location` says where it happened.
    places: Vec<EventPlace>,
    /// Deaths of the whole event, never of each place, often estimated. Null if the source gives
    /// no number: never show 0.
    deaths: Option<i64>,
    /// Set when the source only says that there were fewer deaths than this.
    deaths_below: Option<i64>,
    /// The works that the source relies on. Empty if there is none.
    citation: String,
    /// A remark of the source, in its language. Often empty.
    note: String,
    /// From the first day to the day after the last one. Often, only the years are known.
    period: Period,
    /// `code` of the source.
    source: String,
}

#[derive(Serialize, ToSchema)]
struct EventPlace {
    id: i64,
    /// Empty if it is not known.
    name: String,
    /// Longitude and latitude of the mark to draw: the middle of a region or of a country. Null
    /// if there is nothing to draw.
    point: Option<[f64; 2]>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct EventSource {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as which events the source leaves out.
    note: String,
}

#[derive(Deserialize)]
struct PlaceRow {
    id: i64,
    name: String,
    longitude: Option<f64>,
    latitude: Option<f64>,
    citation: String,
}

#[derive(Deserialize)]
struct EventRow {
    id: i64,
    category: String,
    category_name: String,
    title: String,
    location: String,
    places: Vec<PlaceRow>,
    deaths: Option<i64>,
    deaths_below: Option<i64>,
    citation: String,
    note: String,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    source: String,
}

/// What was happening in the world on a day: epidemics, wars, battles, revolutions, treaties,
/// inventions, eruptions.
///
/// The earthquakes and the news only last a moment: the earthquakes of the 365 days before are
/// given too, and the news of the 7 days before, with their own `period`.
///
/// An empty area does not mean that nothing happened there.
#[utoipa::path(
    get,
    path = "/v1/events",
    params(EventsRequest),
    responses(
        (status = 200, body = Events),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn of_day(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<EventsRequest>,
) -> Result<Json<Events>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    list(&mut snapshot, &request.at, &[]).await
}

/// Everything that is known to have happened in a territory, inside its outline on a day.
///
/// An event is given if one of its places is there: it can have happened elsewhere too. One of a
/// larger place, such as a country for one of its towns, is not given. An earthquake or a volcano
/// under the sea is given to the coasts less than 1 degree away.
///
/// The answer is the same, without any event, for a territory that does not exist.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/events",
    params(
        ("id" = Uuid, Path, description = "`territory_id` on the map"),
        TerritoryEventsRequest
    ),
    responses(
        (status = 200, body = Events),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn of_territory(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<TerritoryEventsRequest>,
) -> Result<Json<Events>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let id = id.to_string();
    let place = [
        ("territory_id", &*id),
        ("perspective", &request.perspective),
    ];
    list(&mut snapshot, &request.at, &place).await
}

/// Where the fighting was around a day.
#[derive(Serialize, ToSchema)]
pub struct ConflictZones {
    at: Date,
    /// One per war, or per fight whose war is not known. They can overlap.
    zones: Vec<ConflictZone>,
    /// Every published source of events. Always show those of the zones: some licences require it.
    sources: Vec<EventSource>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct ConflictZone {
    /// The event of the war, or of the fight.
    id: i64,
    /// In French.
    #[schema(example = "Première Guerre mondiale")]
    title: String,
    /// Battles and sieges known in the 183 days before and after. 0 when the source gives the
    /// fighting month by month: see `deaths`.
    fights: i64,
    /// Those that were surely going on that very day.
    ongoing_fights: i64,
    /// About how many died in the fights of these 367 days, when the source gives them by month or
    /// by longer periods. Null if the source does not say: never show 0.
    deaths: Option<i64>,
    /// The land and the sea less than 150 km from these battles, or 75 km from the fights that a
    /// source gives month by month, in GeoJSON. It is computed: not a front line, nor the land
    /// that an army held.
    #[schema(value_type = Object)]
    shape: Box<RawValue>,
    /// The same for the battles of that very day, or the fights of that very month. Null if there is none.
    #[schema(value_type = Option<Object>)]
    ongoing_shape: Option<Box<RawValue>>,
    /// `code` of the source of the fights.
    source: String,
}

/// Where the fighting was around a day, war by war.
///
/// It is drawn from the fights that are known. An empty area does not mean that
/// there was peace.
#[utoipa::path(
    get,
    path = "/v1/conflict-zones",
    params(EventsRequest),
    responses(
        (status = 200, body = ConflictZones),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn conflict_zones(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<EventsRequest>,
) -> Result<Json<ConflictZones>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    Ok(Json(ConflictZones {
        at: parsed(&request.at)?,
        zones: snapshot
            .fetch("conflict_zones", &[("valid_at", &request.at)])
            .await?,
        sources: snapshot.fetch("event_sources", &[]).await?,
    }))
}

async fn list(
    snapshot: &mut Snapshot<'_>,
    at: &str,
    place: &[(&str, &str)],
) -> Result<Json<Events>, ApiError> {
    let parameters = [&[("valid_at", at)], place].concat();
    let rows: Vec<EventRow> = snapshot.fetch("events", &parameters).await?;
    let sources = snapshot.fetch("event_sources", &[]).await?;
    let point_sources = rows
        .iter()
        .flat_map(|row| &row.places)
        .filter(|place| place.latitude.is_some() && !place.citation.is_empty())
        .map(|place| place.citation.clone())
        .collect();
    Ok(Json(Events {
        at: parsed(at)?,
        events: rows.into_iter().map(event).collect(),
        sources,
        point_sources,
    }))
}

fn event(row: EventRow) -> Event {
    Event {
        id: row.id,
        category: row.category,
        category_name: row.category_name,
        title: row.title,
        location: row.location,
        places: row
            .places
            .into_iter()
            .map(|place| EventPlace {
                id: place.id,
                name: place.name,
                point: place.longitude.zip(place.latitude).map(Into::into),
            })
            .collect(),
        deaths: row.deaths,
        deaths_below: row.deaths_below,
        citation: row.citation,
        note: row.note,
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
        source: row.source,
    }
}
