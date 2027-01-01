//! The best known people: where they were, and the steps of their lives.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::facts::{Bounds, CitedSource, point};
use crate::map::{known_perspective, parsed};

/// `max_rows` of the query `people`.
const MOST: u32 = 10_000;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct PeopleRequest {
    /// Day to show. It also chooses the borders of `territory_id`.
    #[param(value_type = Date, example = "1905-06-01")]
    at: String,
    /// `code` of one of the `domains`. The first one if it is left out.
    #[param(example = "sciences")]
    domain: Option<String>,
    /// Key of the viewpoint on borders: it draws the territory of `territory_id`.
    #[param(example = "reference")]
    perspective: String,
    /// Only the people of this territory, as it was on that day. The whole world without it.
    territory_id: Option<Uuid>,
    /// Which place of their life to use.
    #[serde(default)]
    #[param(inline)]
    place: Place,
    /// Which people to give.
    #[serde(default)]
    #[param(inline)]
    period: Lives,
    /// Number of people, from 1 to 10,000.
    #[serde(default = "default_limit")]
    #[param(default = 1000)]
    limit: u32,
}

fn default_limit() -> u32 {
    1000
}

/// `life`: where they were last known to be on that day, or any place of their life when `period`
/// is `all`. `birth`: where they were born.
#[derive(Clone, Copy, Default, Deserialize, ToSchema)]
#[serde(rename_all = "lowercase")]
enum Place {
    #[default]
    Life,
    Birth,
}

/// `day`: those who were alive on that day. `all`: those of every time.
#[derive(Clone, Copy, Default, Deserialize, ToSchema)]
#[serde(rename_all = "lowercase")]
enum Lives {
    #[default]
    Day,
    All,
}

/// The known people of a domain, the best known first.
#[derive(Serialize, ToSchema)]
pub struct KnownPeople {
    at: Date,
    /// `code` of the domain that is given. Empty if there is none.
    domain: String,
    /// Every domain that has people, whatever the day, in the order to show them.
    domains: Vec<PeopleDomain>,
    /// KnownPeople found. If it is more than the list, tell the user.
    total: i64,
    people: Vec<Personality>,
    /// Always show them: some licences require it.
    sources: Vec<CitedSource>,
}

#[derive(Deserialize, Serialize, ToSchema)]
pub struct PeopleDomain {
    #[schema(example = "sciences")]
    code: String,
    /// In French.
    #[schema(example = "Scientifiques")]
    name: String,
    description: String,
}

impl PeopleDomain {
    /// The one that is asked for, or the first one. Empty if there is none.
    pub fn chosen(domains: &[Self], asked: Option<String>) -> Result<String, ApiError> {
        match asked {
            Some(code) if domains.iter().any(|domain| domain.code == code) => Ok(code),
            Some(_) => Err(ApiError::new(
                StatusCode::NOT_FOUND,
                "unknown_domain",
                "Nothing is of this domain.",
            )),
            None => Ok(domains
                .first()
                .map(|domain| domain.code.clone())
                .unwrap_or_default()),
        }
    }
}

#[derive(Serialize, ToSchema)]
struct Personality {
    /// See `/v1/biographies/{code}`.
    #[schema(example = "Q7186")]
    code: String,
    name: String,
    /// In a few words. Empty if it is not known.
    #[schema(example = "physicienne et chimiste polono-française")]
    description: String,
    /// In words. Empty if it is not known.
    #[schema(example = "1867")]
    born: String,
    /// In words. Empty for someone alive, or if it is not known.
    #[schema(example = "1934")]
    died: String,
    /// What happened at `point`: `birth`, `study`, `work`, `residence` or `death`. Empty if no place
    /// is known. It never says the nationality.
    #[schema(example = "work")]
    place_kind: String,
    /// The town, by its name of today. Empty if it is not known.
    location: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw.
    point: Option<[f64; 2]>,
    /// False when the person was only possibly alive on that day.
    certainly_valid: bool,
}

#[derive(Deserialize)]
struct Row {
    code: String,
    name: String,
    description: String,
    born: String,
    died: String,
    place_kind: String,
    location: String,
    latitude: Option<String>,
    longitude: Option<String>,
    certainly_valid: bool,
    total: i64,
}

/// A person, and the steps of their life.
#[derive(Serialize, ToSchema)]
pub struct PersonDetail {
    code: String,
    name: String,
    description: String,
    /// Codes of the domains.
    domains: Vec<String>,
    born: String,
    died: String,
    /// From the birth to the death.
    period: Bounds,
    /// Its page in the source. Empty if there is none.
    url: String,
    /// `code` of the source that describes the person: the one to trust first.
    source: String,
    /// In the order of their start. Those that nobody dates come last: show them apart.
    steps: Vec<LifeStep>,
    /// Their known discoveries and works, in the order of their dates. Those that nobody dates come
    /// last.
    creations: Vec<PersonCreation>,
    /// Those of the person, of the steps and of the creations. Always show them: some licences require it.
    sources: Vec<CitedSource>,
}

#[derive(Serialize, ToSchema)]
struct LifeStep {
    /// `birth`, `study`, `work`, `residence`, `award` or `death`.
    #[schema(example = "study")]
    kind: String,
    /// The school, the employer or the award. Empty if only the place is known.
    title: String,
    /// Such as a diploma. Often empty.
    detail: String,
    /// The town, by its name of today. Empty if it is not known.
    location: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw.
    point: Option<[f64; 2]>,
    /// An `unknown` start is a step without a date, and an `unknown` end does not mean that it
    /// still goes on.
    period: Bounds,
    /// Its page in the source. Empty if there is none.
    url: String,
    /// `code` of the source.
    source: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct PersonCreation {
    #[schema(example = "Q12418")]
    code: String,
    name: String,
    /// In a few words. Empty if it is not known.
    description: String,
    /// `code` of a domain, which can be another one than those of the person.
    #[schema(example = "arts")]
    domain: String,
    /// When, in words. Empty if it is not known.
    #[schema(example = "1503")]
    made: String,
    /// Where it was made or is kept. Empty if it is not known.
    location: String,
    /// Its page in the source. Empty if there is none.
    url: String,
    /// `code` of the source.
    source: String,
}

#[derive(Deserialize)]
struct PersonRow {
    code: String,
    name: String,
    description: String,
    domains: Vec<String>,
    born: String,
    died: String,
    url: String,
    #[serde(flatten)]
    period: Bounds,
    source: String,
}

#[derive(Deserialize)]
struct StepRow {
    kind: String,
    title: String,
    detail: String,
    location: String,
    latitude: Option<String>,
    longitude: Option<String>,
    url: String,
    #[serde(flatten)]
    period: Bounds,
    source: String,
}

#[derive(Deserialize)]
struct Ranked {
    code: String,
}

/// The best known people of a day, or of every time, in the world or in a territory.
///
/// Someone without a known place is only in the list of the world. An empty area does not mean that
/// nobody known lived there.
#[utoipa::path(
    get,
    path = "/v1/biographies",
    params(PeopleRequest),
    responses(
        (status = 200, body = KnownPeople),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_domain` or `unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn people(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<PeopleRequest>,
) -> Result<Json<KnownPeople>, ApiError> {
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
    let domains: Vec<PeopleDomain> = snapshot.fetch("biography_domains", &[]).await?;
    let domain = PeopleDomain::chosen(&domains, request.domain)?;
    let limit = request.limit.to_string();
    let territory = request.territory_id.map(|id| id.to_string());
    let place = match request.place {
        Place::Life => "life",
        Place::Birth => "birth",
    };
    let period = match request.period {
        Lives::Day => "day",
        Lives::All => "all",
    };
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("domain", &domain),
        ("perspective", &request.perspective),
        ("place", place),
        ("period", period),
        ("limit", &limit),
    ];
    parameters.extend(territory.iter().map(|id| ("territory_id", &**id)));
    let rows: Vec<Row> = snapshot.fetch("people", &parameters).await?;
    let sources = snapshot.fetch("biography_sources", &[]).await?;
    Ok(Json(KnownPeople {
        at,
        domain,
        domains,
        total: rows.first().map_or(0, |row| row.total),
        people: rows
            .into_iter()
            .map(|row| Personality {
                point: point(row.longitude.as_deref(), row.latitude.as_deref()),
                code: row.code,
                name: row.name,
                description: row.description,
                born: row.born,
                died: row.died,
                place_kind: row.place_kind,
                location: row.location,
                certainly_valid: row.certainly_valid,
            })
            .collect(),
        sources,
    }))
}

/// A known person: their studies, their work, their awards, and where.
#[utoipa::path(
    get,
    path = "/v1/biographies/{code}",
    params(("code" = String, Path, description = "`code` of a person of `/v1/biographies`")),
    responses(
        (status = 200, body = PersonDetail),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_person`"),
    ),
    security(("bearer" = []))
)]
pub async fn person(
    State(bridge): State<Bridge>,
    ApiPath(code): ApiPath<String>,
) -> Result<Json<PersonDetail>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<PersonRow> = snapshot
        .fetch("biography_person", &[("person", &*code)])
        .await?;
    let ranks: Vec<Ranked> = snapshot.fetch("biography_ranks", &[]).await?;
    let rank = |source: &str| ranks.iter().position(|ranked| ranked.code == source);
    let Some(row) = rows.into_iter().min_by_key(|row| rank(&row.source)) else {
        return Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "unknown_person",
            "This person is not known.",
        ));
    };
    let steps: Vec<StepRow> = snapshot
        .fetch("biography_steps", &[("person", &*code)])
        .await?;
    let told: Vec<PersonCreation> = snapshot
        .fetch("biography_creations", &[("person", &*code)])
        .await?;
    // The same one from several sources: the one to trust first.
    let best = |code: &str| {
        told.iter()
            .filter(|one| one.code == code)
            .map(|one| rank(&one.source))
            .min()
    };
    let kept: Vec<bool> = told
        .iter()
        .map(|one| best(&one.code) == Some(rank(&one.source)))
        .collect();
    let creations: Vec<PersonCreation> = told
        .into_iter()
        .zip(kept)
        .filter_map(|(one, is_kept)| is_kept.then_some(one))
        .collect();
    let mut sources: Vec<CitedSource> = snapshot.fetch("biography_sources", &[]).await?;
    for source in snapshot
        .fetch::<CitedSource>("creation_sources", &[])
        .await?
    {
        if sources.iter().all(|known| known.code != source.code) {
            sources.push(source);
        }
    }
    sources.retain(|source| {
        source.code == row.source
            || steps.iter().any(|step| step.source == source.code)
            || creations.iter().any(|one| one.source == source.code)
    });
    Ok(Json(PersonDetail {
        code: row.code,
        name: row.name,
        description: row.description,
        domains: row.domains,
        born: row.born,
        died: row.died,
        period: row.period,
        url: row.url,
        source: row.source,
        steps: steps
            .into_iter()
            .map(|step| LifeStep {
                point: point(step.longitude.as_deref(), step.latitude.as_deref()),
                kind: step.kind,
                title: step.title,
                detail: step.detail,
                location: step.location,
                period: step.period,
                url: step.url,
                source: step.source,
            })
            .collect(),
        creations,
        sources,
    }))
}
