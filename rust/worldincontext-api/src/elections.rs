//! Elections and referendums, and who came first in each territory.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::TERRITORY;
use crate::map::known_perspective;

/// Every election that has results, the latest first.
#[derive(Serialize, ToSchema)]
pub struct Elections {
    elections: Vec<Election>,
    /// Always show the source of an election with its results: some licences require it.
    sources: Vec<ElectionSource>,
}

/// One round of an election, or a referendum.
#[derive(Serialize, ToSchema)]
struct Election {
    #[schema(example = "fr-referendum-2005")]
    code: String,
    /// `president`, `parliament`, `european`, `regional`, `local`, `municipal`, `referendum` or
    /// `other`.
    #[schema(example = "referendum")]
    kind: String,
    /// In French, with its year. The rounds of an election have the same name.
    name: String,
    /// From 1. Null if there is only one.
    round: Option<i64>,
    /// Asked to the voters of a referendum. Empty for an election.
    question: String,
    held_on: Date,
    /// The territory that voted. Its result is in `summary`.
    territory_id: Option<Uuid>,
    /// What a reader must know about these results. Often empty.
    note: String,
    /// `code` of the source.
    source: String,
    /// Null if the source only gives the results of parts of the territory.
    summary: Option<Summary>,
}

/// Who voted in a place, and who came first there.
#[derive(Serialize, ToSchema)]
struct Summary {
    /// Null if the source does not say, like the two others: never show 0.
    registered: Option<i64>,
    voters: Option<i64>,
    /// Votes for one of the choices. The shares are computed from it.
    expressed: Option<i64>,
    /// The most voted for: several if they are tied. It does not mean that they were elected.
    leading: Vec<Votes>,
}

/// What a candidate, a list, a party or an answer received.
#[derive(Deserialize, Serialize, ToSchema)]
struct Votes {
    /// Stable among the choices of this election.
    code: String,
    #[schema(example = "Non")]
    name: String,
    /// A party, or the label that an administration gave: the candidate may disagree with it.
    /// Null if there is none.
    affiliation: Option<String>,
    /// Such as `#1F6FB2`. Empty if there is none: choose one, the same for the whole election.
    color: String,
    votes: i64,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct ElectionSource {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as what the source leaves out.
    note: String,
}

#[derive(Deserialize)]
struct ElectionRow {
    code: String,
    kind: String,
    name: String,
    round: Option<i64>,
    question: String,
    held_on: Date,
    place_key: String,
    note: String,
    source: String,
    registered: Option<i64>,
    voters: Option<i64>,
    expressed: Option<i64>,
    leading: Vec<Votes>,
}

#[derive(Deserialize)]
struct ResultRow {
    election: String,
    kind: String,
    name: String,
    round: Option<i64>,
    held_on: Date,
    place_key: String,
    registered: Option<i64>,
    voters: Option<i64>,
    expressed: Option<i64>,
    leading: Vec<Votes>,
}

#[derive(Deserialize)]
struct DrawnRow {
    territory_id: Uuid,
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ElectionMapRequest {
    /// Day of the map, usually that of the election: the territories can change after it.
    #[param(value_type = Date, example = "2005-05-29")]
    at: String,
    /// The same as for `/v1/map`.
    #[param(example = "reference")]
    perspective: String,
    /// The same as for `/v1/map`.
    within: Option<Uuid>,
}

/// Who came first in the territories of a map.
#[derive(Serialize, ToSchema)]
pub struct ElectionMap {
    election: String,
    /// Only those that have a result.
    territories: Vec<TerritoryResult>,
}

#[derive(Serialize, ToSchema)]
struct TerritoryResult {
    territory_id: Uuid,
    #[serde(flatten)]
    summary: Summary,
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct TerritoryElectionsRequest {
    /// Only the elections held until this day.
    #[param(value_type = Date, example = "2005-05-29")]
    at: String,
}

/// The elections of a territory, the latest first.
#[derive(Serialize, ToSchema)]
pub struct TerritoryElections {
    results: Vec<PastResult>,
}

#[derive(Serialize, ToSchema)]
struct PastResult {
    /// `code` of an election of `/v1/elections`, like the next three.
    election: String,
    kind: String,
    name: String,
    round: Option<i64>,
    held_on: Date,
    #[serde(flatten)]
    summary: Summary,
}

/// The whole result of an election in a territory.
#[derive(Deserialize, Serialize, ToSchema)]
pub struct ElectionResult {
    /// Name of the place in the source.
    label: String,
    /// Null if the source does not say, like the other numbers: never show 0.
    registered: Option<i64>,
    voters: Option<i64>,
    /// Blank votes. Null too if the source counts them with the spoiled ones: both together are
    /// then `voters - expressed`, unless `expressed` is higher.
    blank: Option<i64>,
    spoiled: Option<i64>,
    /// Votes for one of the choices, as the source counts them. Higher than `voters` where each
    /// one has several votes: it is then not a share of them.
    expressed: Option<i64>,
    published_on: Option<Date>,
    /// The most voted for first. One that is missing could not be voted for there.
    votes: Vec<Votes>,
}

/// The elections and referendums that are known, and who came first.
#[utoipa::path(
    get,
    path = "/v1/elections",
    responses(
        (status = 200, body = Elections),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn elections(State(bridge): State<Bridge>) -> Result<Json<Elections>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<ElectionRow> = snapshot.fetch("elections", &[]).await?;
    let sources = snapshot.fetch("election_sources", &[]).await?;
    Ok(Json(Elections {
        elections: rows.into_iter().map(election).collect(),
        sources,
    }))
}

/// Who came first in each territory of a map: countries, regions, municipalities.
#[utoipa::path(
    get,
    path = "/v1/elections/{code}/map",
    params(("code" = String, Path, description = "`code` of an election"), ElectionMapRequest),
    responses(
        (status = 200, body = ElectionMap),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`, `within_required`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn map(
    State(bridge): State<Bridge>,
    ApiPath(code): ApiPath<String>,
    ApiQuery(request): ApiQuery<ElectionMapRequest>,
) -> Result<Json<ElectionMap>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let perspective = known_perspective(&mut snapshot, &request.perspective).await?;
    let within = request.within.map(|id| id.to_string());
    perspective.check_within(within.is_some())?;
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("perspective", &*request.perspective),
    ];
    parameters.extend(within.as_deref().map(|id| ("within", id)));
    let drawn: Vec<DrawnRow> = snapshot.fetch("drawn_territories", &parameters).await?;
    let drawn: Vec<_> = drawn
        .iter()
        .map(|row| row.territory_id.to_string())
        .collect();
    let rows: Vec<ResultRow> = snapshot
        .fetch_among(
            "election_results",
            &[("election", &code), ("place_kind", TERRITORY)],
            "place_key",
            &drawn,
        )
        .await?;
    let territories = rows.into_iter().filter_map(|row| {
        Some(TerritoryResult {
            territory_id: row.place_key.parse().ok()?,
            summary: Summary {
                registered: row.registered,
                voters: row.voters,
                expressed: row.expressed,
                leading: row.leading,
            },
        })
    });
    Ok(Json(ElectionMap {
        territories: territories.collect(),
        election: code,
    }))
}

/// The whole result of an election in a territory.
#[utoipa::path(
    get,
    path = "/v1/elections/{code}/territories/{id}",
    params(
        ("code" = String, Path, description = "`code` of an election"),
        ("id" = Uuid, Path, description = "`territory_id` on the map"),
    ),
    responses(
        (status = 200, body = ElectionResult),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`result_not_found`"),
    ),
    security(("bearer" = []))
)]
pub async fn result(
    State(bridge): State<Bridge>,
    ApiPath((code, id)): ApiPath<(String, Uuid)>,
) -> Result<Json<ElectionResult>, ApiError> {
    let id = id.to_string();
    let parameters = [
        ("election", &*code),
        ("place_kind", TERRITORY),
        ("place_key", &id),
    ];
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<ElectionResult> = snapshot.fetch("election_result", &parameters).await?;
    rows.into_iter().next().map(Json).ok_or_else(|| {
        ApiError::new(
            StatusCode::NOT_FOUND,
            "result_not_found",
            "No result is known for this election in this territory.",
        )
    })
}

/// The elections held in a territory until a day, and who came first there.
///
/// The list is empty for a territory that does not exist.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/elections",
    params(
        ("id" = Uuid, Path, description = "`territory_id` on the map"),
        TerritoryElectionsRequest
    ),
    responses(
        (status = 200, body = TerritoryElections),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn of_territory(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<TerritoryElectionsRequest>,
) -> Result<Json<TerritoryElections>, ApiError> {
    let id = id.to_string();
    let parameters = [
        ("place_kind", TERRITORY),
        ("place_key", &*id),
        ("until", &*request.at),
    ];
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<ResultRow> = snapshot.fetch("election_results", &parameters).await?;
    let results = rows.into_iter().map(|row| PastResult {
        election: row.election,
        kind: row.kind,
        name: row.name,
        round: row.round,
        held_on: row.held_on,
        summary: Summary {
            registered: row.registered,
            voters: row.voters,
            expressed: row.expressed,
            leading: row.leading,
        },
    });
    Ok(Json(TerritoryElections {
        results: results.collect(),
    }))
}

fn election(row: ElectionRow) -> Election {
    let is_known = row.voters.is_some() || !row.leading.is_empty();
    Election {
        code: row.code,
        kind: row.kind,
        name: row.name,
        round: row.round,
        question: row.question,
        held_on: row.held_on,
        territory_id: row.place_key.parse().ok(),
        note: row.note,
        source: row.source,
        summary: is_known.then_some(Summary {
            registered: row.registered,
            voters: row.voters,
            expressed: row.expressed,
            leading: row.leading,
        }),
    }
}
