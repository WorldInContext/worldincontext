//! The laws of a territory: how each one was made, what it does, and the ballots about it.

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::{Date, Duration};
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{TERRITORY, domain_opens};
use crate::map::parsed;
use crate::politics::parliament::{DOMAIN, not_found};

/// How many laws, and how many texts under way, are listed at most.
const LONGEST_LIST: i64 = 50;
/// A text on which nothing happened for longer is likely to be forgotten.
const FORGOTTEN_AFTER_DAYS: i64 = 180;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct LawsRequest {
    /// Day consulted.
    #[param(value_type = Date, example = "2026-12-18")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Laws {
    territory_id: Uuid,
    at: Date,
    /// The last ones signed until the day asked, the latest first.
    laws: Vec<Law>,
    /// The texts under way on the day asked, the one that moved last first. Those that were only
    /// introduced are left out, and those that did not move for six months.
    moving: Vec<MovingText>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Law {
    /// With `code`, gives `/v1/chambers/{chamber}/texts/{code}`.
    chamber: String,
    code: String,
    title: String,
    /// In the words of the source.
    kind: String,
    /// Official number. Can be empty.
    #[schema(example = "2026-300")]
    law_number: String,
    enacted_on: Date,
    /// First day from which it applies, at least in part. A part that applies from a day before
    /// the law only counts if there is no other. Null if the source does not say.
    in_force_on: Option<Date>,
    /// Code of the source: see `/v1/freshness`.
    source: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct MovingText {
    /// With `code`, gives `/v1/chambers/{chamber}/texts/{code}`.
    chamber: String,
    code: String,
    title: String,
    kind: String,
    /// Day of its last step, until the day asked.
    moved_on: Date,
    /// What happened then, and who did it. `body` can be empty.
    step: String,
    body: String,
    /// Code of the source: see `/v1/freshness`.
    source: String,
}

/// The last laws of a territory, and the texts that its chambers are examining.
///
/// Like the political life of the territory, it is refused unless the coverage grants
/// `open_profile`, for the domain `politics`.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/laws",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), LawsRequest),
    responses(
        (status = 200, body = Laws),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`profile_unavailable`"),
    ),
    security(("bearer" = []))
)]
pub async fn laws(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<LawsRequest>,
) -> Result<Json<Laws>, ApiError> {
    let key = id.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    if !domain_opens(&mut snapshot, DOMAIN, &key, &request.at).await? {
        return Err(not_found(
            "profile_unavailable",
            "This profile cannot be opened for this domain and this day.",
        ));
    }
    let at = parsed(&request.at)?;
    let since = at
        .saturating_sub(Duration::days(FORGOTTEN_AFTER_DAYS))
        .to_string();
    let limit = LONGEST_LIST.to_string();
    let place = [
        ("place_kind", TERRITORY),
        ("place_key", &*key),
        ("day", &*request.at),
        ("limit", &*limit),
    ];
    let laws = snapshot.fetch("parliament_laws", &place).await?;
    let [kind, key, day, limit] = place;
    let moving = snapshot
        .fetch(
            "parliament_moving_texts",
            &[kind, key, day, ("since", &since), limit],
        )
        .await?;
    Ok(Json(Laws {
        territory_id: id,
        at,
        laws,
        moving,
    }))
}

#[derive(Serialize, ToSchema)]
pub struct Text {
    chamber: String,
    chamber_name: String,
    code: String,
    title: String,
    /// In the words of the source.
    kind: String,
    /// `pending`, `enacted`, `adopted` (such as a resolution, that never becomes a law),
    /// `rejected`, `withdrawn`, `lapsed`, or empty if the source does not say. It is the one of
    /// today.
    #[schema(example = "enacted")]
    status: String,
    /// Official number of the law. Empty if it is not one.
    law_number: String,
    /// What it does, in the words and the language of the source. Plain text, or empty.
    summary: String,
    /// The whole text, in its last known version. Can be empty.
    document_url: String,
    /// Code of the source: see `/v1/freshness`.
    source: String,
    source_name: String,
    source_publisher: String,
    source_license: String,
    /// What each chamber says of it.
    pages: Vec<Page>,
    /// In their order, with those after the day consulted.
    steps: Vec<Step>,
    /// Those of every chamber, the last one first.
    ballots: Vec<TextBallot>,
}

#[derive(Deserialize)]
struct TextRow {
    version: i64,
    chamber: String,
    chamber_name: String,
    code: String,
    title: String,
    kind: String,
    status: String,
    law_number: String,
    summary: String,
    document_url: String,
    source: String,
    source_name: String,
    source_publisher: String,
    source_license: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Page {
    chamber_name: String,
    url: String,
}

/// One moment of the life of a text. Every text but `kind` and `title` can be empty.
#[derive(Deserialize, Serialize, ToSchema)]
struct Step {
    happened_on: Date,
    /// `introduced`, `committee`, `adopted`, `rejected`, `withdrawn`, `review`, `vetoed`,
    /// `enacted`, `published`, `in_force` or `other`. A law can apply in several times: it then
    /// has several `in_force`.
    #[schema(example = "adopted")]
    kind: String,
    title: String,
    /// Who did it, such as a chamber.
    body: String,
    /// Such as the second reading.
    stage: String,
    detail: String,
    url: String,
}

/// Numbers are null when the source does not publish them: never show 0 instead.
#[derive(Deserialize, Serialize, ToSchema)]
struct TextBallot {
    /// The one of `/v1/ballots/{id}`.
    id: Uuid,
    held_on: Date,
    chamber_name: String,
    number: Option<i64>,
    title: String,
    /// `adopted`, `rejected` or `unknown`.
    outcome: String,
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
}

/// The life of a text, from its introduction to the day it applies, with its ballots.
///
/// Two chambers can follow the same text, each with its own code: both give the same answer, whose
/// `chamber` and `code` can differ from those asked.
#[utoipa::path(
    get,
    path = "/v1/chambers/{chamber}/texts/{code}",
    params(("chamber" = String, Path), ("code" = String, Path)),
    responses(
        (status = 200, body = Text),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_text`"),
    ),
    security(("bearer" = []))
)]
pub async fn text(
    State(bridge): State<Bridge>,
    ApiPath((chamber, code)): ApiPath<(String, String)>,
) -> Result<Json<Text>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<TextRow> = snapshot
        .fetch(
            "parliament_text",
            &[("chamber", &*chamber), ("text", &*code)],
        )
        .await?;
    let row = rows
        .into_iter()
        .next()
        .ok_or_else(|| not_found("unknown_text", "This text does not exist."))?;
    let version = row.version.to_string();
    let parameters = [("text", &*version)];
    Ok(Json(Text {
        pages: snapshot.fetch("parliament_text_pages", &parameters).await?,
        steps: snapshot.fetch("parliament_text_steps", &parameters).await?,
        ballots: snapshot
            .fetch("parliament_text_ballots", &parameters)
            .await?,
        chamber: row.chamber,
        chamber_name: row.chamber_name,
        code: row.code,
        title: row.title,
        kind: row.kind,
        status: row.status,
        law_number: row.law_number,
        summary: row.summary,
        document_url: row.document_url,
        source: row.source,
        source_name: row.source_name,
        source_publisher: row.source_publisher,
        source_license: row.source_license,
    }))
}
