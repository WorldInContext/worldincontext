//! What the chambers of a territory do: their sittings, their ballots and the votes of each person.
//!
//! The rows of the queries are answered as they are: see `contracts/parliament`.

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use rust_django_bridge::query_engine::Snapshot;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::{Date, Duration};
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::domain_opens;
use crate::map::parsed;

/// The domain of the coverage that opens the political life of a territory.
pub const DOMAIN: &str = "politics";
/// Days of agenda shown after the day asked.
const AGENDA_DAYS: i64 = 8;
/// How far to look for the next sitting when those days have none.
const LONGEST_RECESS_DAYS: i64 = 120;
const PAGE: i64 = 100;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ParliamentRequest {
    /// Day consulted.
    #[param(value_type = Date, example = "2026-12-18")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Parliament {
    territory_id: Uuid,
    at: Date,
    chambers: Vec<Chamber>,
}

#[derive(Serialize, ToSchema)]
struct Chamber {
    #[schema(example = "assemblee-nationale")]
    code: String,
    name: String,
    /// IANA name: show the times of the sittings in this zone.
    #[schema(example = "Europe/Paris")]
    timezone: String,
    url: String,
    /// The one of the day asked. Null between two legislatures, or if it is not known.
    legislature: Option<Legislature>,
    /// Day of `ballots`: the last one with ballots, until the day asked. It can be months
    /// earlier: always show it.
    ballots_on: Option<Date>,
    /// The days with ballots before `ballots_on` and after the day asked.
    previous_ballots_on: Option<Date>,
    next_ballots_on: Option<Date>,
    /// The last one first.
    ballots: Vec<BallotSummary>,
    /// From the day before the day asked to a week after. When there is none, those of the
    /// first day after it that has some.
    sittings: Vec<Sitting>,
}

#[derive(Deserialize)]
struct ChamberRow {
    code: String,
    name: String,
    timezone: String,
    url: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Legislature {
    code: String,
    name: String,
    starts_on: Option<Date>,
    /// Last day, included. Null if it is not over.
    ends_on: Option<Date>,
}

#[derive(Deserialize)]
struct Days {
    latest: Option<Date>,
    previous: Option<Date>,
    next: Option<Date>,
}

/// Numbers are null when the source does not publish them: never show 0 instead.
#[derive(Deserialize, Serialize, ToSchema)]
struct BallotSummary {
    /// Stays the same when the source corrects the ballot.
    id: Uuid,
    number: Option<i64>,
    title: String,
    /// `adopted`, `rejected` or `unknown`.
    #[schema(example = "adopted")]
    outcome: String,
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
    /// Code of the source: see `/v1/freshness`.
    source: String,
}

#[derive(Serialize, ToSchema)]
struct Sitting {
    code: String,
    /// `plenary`, `committee` or `other`.
    #[schema(example = "plenary")]
    kind: String,
    title: String,
    #[schema(value_type = String, format = DateTime)]
    starts_at: String,
    /// False when the source only gives the day: `starts_at` is then noon there, and only its
    /// day must be shown.
    time_known: bool,
    #[schema(value_type = Option<String>, format = DateTime)]
    ends_at: Option<String>,
    /// `planned`, `confirmed` or `cancelled`, as the agenda says. Not whether it is under way.
    #[schema(example = "confirmed")]
    status: String,
    room: String,
    url: String,
    /// Whether `/v1/chambers/{chamber}/sittings/{sitting}/report` has something to read.
    has_report: bool,
    /// Code of the source: see `/v1/freshness`.
    source: String,
    agenda: Vec<AgendaItem>,
}

#[derive(Deserialize)]
struct SittingRow {
    code: String,
    kind: String,
    title: String,
    starts_at: String,
    time_known: bool,
    ends_at: Option<String>,
    status: String,
    room: String,
    url: String,
    has_report: bool,
    source: String,
}

#[derive(Serialize, ToSchema)]
struct AgendaItem {
    title: String,
    /// Null if the point is not about a known text.
    text_url: Option<String>,
}

#[derive(Deserialize)]
struct AgendaRow {
    sitting: String,
    title: String,
    text_url: Option<String>,
}

pub fn not_found(code: &'static str, message: &'static str) -> ApiError {
    ApiError::new(StatusCode::NOT_FOUND, code, message)
}

/// The political life of a territory: the last ballots of its chambers, and their agenda.
///
/// Like a profile, it is refused unless the coverage grants `open_profile`, for the domain
/// `politics`.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/parliament",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), ParliamentRequest),
    responses(
        (status = 200, body = Parliament),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`profile_unavailable`"),
    ),
    security(("bearer" = []))
)]
pub async fn parliament(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<ParliamentRequest>,
) -> Result<Json<Parliament>, ApiError> {
    let key = id.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    if !domain_opens(&mut snapshot, DOMAIN, &key, &request.at).await? {
        return Err(not_found(
            "profile_unavailable",
            "This profile cannot be opened for this domain and this day.",
        ));
    }
    let at = parsed(&request.at)?;
    let rows: Vec<ChamberRow> = snapshot
        .fetch(
            "parliament_chambers",
            &[
                ("place_kind", crate::coverage::TERRITORY),
                ("place_key", &key),
            ],
        )
        .await?;
    let mut chambers = Vec::new();
    for row in rows {
        chambers.push(chamber(&mut snapshot, row, at).await?);
    }
    Ok(Json(Parliament {
        territory_id: id,
        at,
        chambers,
    }))
}

/// The last ballots of a chamber until a day.
struct LastBallots {
    on: Option<Date>,
    previous: Option<Date>,
    next: Option<Date>,
    ballots: Vec<BallotSummary>,
}

async fn last_ballots(
    snapshot: &mut Snapshot<'_>,
    code: &str,
    at: Date,
) -> Result<LastBallots, ApiError> {
    let day = at.to_string();
    let days: Vec<Days> = snapshot
        .fetch(
            "parliament_ballot_days",
            &[("chamber", code), ("day", &day)],
        )
        .await?;
    let days = days.into_iter().next();
    let (on, previous, next) = days.map_or((None, None, None), |d| (d.latest, d.previous, d.next));
    let ballots = match on {
        Some(day) => {
            let day = day.to_string();
            snapshot
                .fetch("parliament_ballots", &[("chamber", code), ("day", &day)])
                .await?
        }
        None => Vec::new(),
    };
    Ok(LastBallots {
        on,
        previous,
        next,
        ballots,
    })
}

#[derive(Serialize, ToSchema)]
pub struct Chambers {
    at: Date,
    /// Those that have voted by then, by name.
    chambers: Vec<ChamberBallots>,
}

#[derive(Serialize, ToSchema)]
struct ChamberBallots {
    #[schema(example = "assemblee-nationale")]
    code: String,
    name: String,
    /// Day of `ballots`: the last one with ballots, until the day asked. It can be months
    /// earlier: always show it.
    ballots_on: Date,
    /// The days with ballots before `ballots_on` and after the day asked.
    previous_ballots_on: Option<Date>,
    next_ballots_on: Option<Date>,
    /// The last one first.
    ballots: Vec<BallotSummary>,
}

#[derive(Deserialize)]
struct AnyChamberRow {
    code: String,
    name: String,
}

/// The last ballots of every chamber, wherever it is.
#[utoipa::path(
    get,
    path = "/v1/chambers",
    params(ParliamentRequest),
    responses(
        (status = 200, body = Chambers),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn chambers(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<ParliamentRequest>,
) -> Result<Json<Chambers>, ApiError> {
    let at = parsed(&request.at)?;
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<AnyChamberRow> = snapshot.fetch("parliament_all_chambers", &[]).await?;
    let mut chambers = Vec::new();
    for row in rows {
        let last = last_ballots(&mut snapshot, &row.code, at).await?;
        if let Some(ballots_on) = last.on {
            chambers.push(ChamberBallots {
                code: row.code,
                name: row.name,
                ballots_on,
                previous_ballots_on: last.previous,
                next_ballots_on: last.next,
                ballots: last.ballots,
            });
        }
    }
    Ok(Json(Chambers { at, chambers }))
}

async fn chamber(
    snapshot: &mut Snapshot<'_>,
    row: ChamberRow,
    at: Date,
) -> Result<Chamber, ApiError> {
    let code = row.code.as_str();
    let legislatures: Vec<Legislature> = snapshot
        .fetch("parliament_legislatures", &[("chamber", code)])
        .await?;
    let last = last_ballots(snapshot, code, at).await?;
    Ok(Chamber {
        legislature: legislatures
            .into_iter()
            .filter(|l| l.starts_on.is_some_and(|day| day <= at))
            .find(|l| l.ends_on.is_none_or(|day| day >= at)),
        ballots_on: last.on,
        previous_ballots_on: last.previous,
        next_ballots_on: last.next,
        ballots: last.ballots,
        sittings: next_sittings(snapshot, code, at).await?,
        code: row.code,
        name: row.name,
        timezone: row.timezone,
        url: row.url,
    })
}

/// The sittings of the coming days or, during a recess, those of the first day after it.
async fn next_sittings(
    snapshot: &mut Snapshot<'_>,
    chamber: &str,
    at: Date,
) -> Result<Vec<Sitting>, ApiError> {
    let mut found = sittings(snapshot, chamber, at, AGENDA_DAYS).await?;
    if found.is_empty() {
        found = sittings(snapshot, chamber, at, LONGEST_RECESS_DAYS).await?;
        // Instants are all written alike, so their first ten characters are their day.
        let day = |sitting: &Sitting| sitting.starts_at.get(..10).map(String::from);
        let first = found.iter().filter_map(day).min();
        found.retain(|sitting| day(sitting) == first);
    }
    Ok(found)
}

async fn sittings(
    snapshot: &mut Snapshot<'_>,
    chamber: &str,
    at: Date,
    days: i64,
) -> Result<Vec<Sitting>, ApiError> {
    // One day earlier, because a day does not start at the same instant everywhere.
    let start = at.saturating_sub(Duration::DAY);
    let end = at.saturating_add(Duration::days(days));
    let (start, end) = (format!("{start}T00:00:00Z"), format!("{end}T00:00:00Z"));
    let period = [("chamber", chamber), ("start", &*start), ("end", &*end)];
    let rows: Vec<SittingRow> = snapshot.fetch("parliament_sittings", &period).await?;
    let mut items: Vec<AgendaRow> = snapshot.fetch("parliament_agenda", &period).await?;
    let mut sittings = Vec::new();
    for row in rows {
        let (mine, others) = items.into_iter().partition(|item| item.sitting == row.code);
        items = others;
        let mine: Vec<AgendaRow> = mine;
        sittings.push(Sitting {
            code: row.code,
            kind: row.kind,
            title: row.title,
            starts_at: row.starts_at,
            time_known: row.time_known,
            ends_at: row.ends_at,
            status: row.status,
            room: row.room,
            url: row.url,
            has_report: row.has_report,
            source: row.source,
            agenda: mine
                .into_iter()
                .map(|item| AgendaItem {
                    title: item.title,
                    text_url: item.text_url.filter(|url| !url.is_empty()),
                })
                .collect(),
        });
    }
    Ok(sittings)
}

#[derive(Serialize, ToSchema)]
pub struct Ballot {
    #[serde(flatten)]
    ballot: BallotRow,
    /// The largest first.
    groups: Vec<GroupResult>,
    /// By name. Someone who is not listed did not necessarily abstain: see `detail`.
    votes: Vec<Vote>,
}

/// Numbers are null when the source does not publish them: never show 0 instead.
#[derive(Deserialize, Serialize, ToSchema)]
struct BallotRow {
    id: Uuid,
    number: Option<i64>,
    held_on: Date,
    title: String,
    /// In the words of the source.
    kind: String,
    /// `adopted`, `rejected` or `unknown`.
    #[schema(example = "adopted")]
    outcome: String,
    /// `full` if everyone who voted is listed, `dissenters` if only those who did not follow
    /// their group are, or `none`.
    #[schema(example = "full")]
    detail: String,
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
    /// Votes needed to adopt.
    required: Option<i64>,
    /// Page of the source about this ballot. Empty if there is none.
    url: String,
    /// When this version was imported.
    #[schema(value_type = String, format = DateTime)]
    recorded_at: String,
    chamber: String,
    chamber_name: String,
    /// How its room is set out: `semicircle`, `benches` that face each other, `horseshoe`,
    /// `circle` or `rows`. Empty if it is not known.
    #[schema(example = "semicircle")]
    chamber_layout: String,
    legislature: String,
    sitting: Option<String>,
    /// With `text_code`, the text of `/v1/chambers/{chamber}/texts/{code}`. Null if it is not known.
    text_chamber: Option<String>,
    text_code: Option<String>,
    text_title: Option<String>,
    text_url: Option<String>,
    source: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct GroupResult {
    code: String,
    name: String,
    short_name: String,
    /// `#rrggbb`, or empty.
    color: String,
    /// Where its members sit: 1 is the leftmost group. Null if it is not known, or if they do not
    /// sit together.
    place: Option<i64>,
    /// `for`, `against`, `abstention`, or empty if the source does not say.
    position: String,
    members: Option<i64>,
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Vote {
    /// With `code`, identifies the person.
    #[schema(example = "assemblee-nationale")]
    scheme: String,
    code: String,
    name: String,
    /// Code of a group of `groups`, or null.
    group_code: Option<String>,
    /// `for`, `against`, `abstention` or `not_voting`.
    #[schema(example = "for")]
    position: String,
    by_proxy: bool,
    /// What the person said after the ballot that they meant to vote, or empty. The result does
    /// not change.
    intended: String,
    /// Why they did not vote, or empty.
    reason: String,
}

/// A ballot, with the result of each group and the vote of each person.
#[utoipa::path(
    get,
    path = "/v1/ballots/{id}",
    params(("id" = Uuid, Path)),
    responses(
        (status = 200, body = Ballot),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_ballot`"),
    ),
    security(("bearer" = []))
)]
pub async fn ballot(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
) -> Result<Json<Ballot>, ApiError> {
    let id = id.to_string();
    let parameters = [("ballot", &*id)];
    let mut snapshot = bridge.engine().snapshot().await?;
    let found: Vec<BallotRow> = snapshot.fetch("parliament_ballot", &parameters).await?;
    let ballot = found
        .into_iter()
        .next()
        .ok_or_else(|| not_found("unknown_ballot", "This ballot does not exist."))?;
    Ok(Json(Ballot {
        ballot,
        groups: snapshot
            .fetch("parliament_ballot_groups", &parameters)
            .await?,
        votes: snapshot
            .fetch("parliament_ballot_votes", &parameters)
            .await?,
    }))
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct VotesRequest {
    /// Last day.
    #[param(value_type = Date, example = "2026-12-18")]
    until: String,
}

/// The last votes of a person, at most 100. Facts only: no score is computed from them.
#[derive(Serialize, ToSchema)]
pub struct PersonVotes {
    votes: Vec<PersonVote>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct PersonVote {
    ballot: Uuid,
    held_on: Date,
    number: Option<i64>,
    title: String,
    outcome: String,
    /// Name of the person, as the chamber writes it.
    name: String,
    /// Group of the person that day.
    group_name: Option<String>,
    /// See the votes of a ballot.
    position: String,
    by_proxy: bool,
    intended: String,
    reason: String,
    /// Code of the source: see `/v1/freshness`.
    source: String,
}

/// What a person voted, the last ballot first.
///
/// The list is empty for a person without any vote. It does not tell absences: a ballot in which
/// the person is not listed is not here.
#[utoipa::path(
    get,
    path = "/v1/people/{scheme}/{code}/votes",
    params(("scheme" = String, Path), ("code" = String, Path), VotesRequest),
    responses(
        (status = 200, body = PersonVotes),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn votes(
    State(bridge): State<Bridge>,
    ApiPath((scheme, code)): ApiPath<(String, String)>,
    ApiQuery(request): ApiQuery<VotesRequest>,
) -> Result<Json<PersonVotes>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let votes = snapshot
        .fetch(
            "parliament_person_votes",
            &[
                ("scheme", &scheme),
                ("code", &code),
                ("day", &request.until),
                ("limit", &PAGE.to_string()),
            ],
        )
        .await?;
    Ok(Json(PersonVotes { votes }))
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct DeclarationRequest {
    /// Day consulted: only what was public by then.
    #[param(value_type = String, format = Date, example = "2020-06-01")]
    at: String,
}

/// What a person declared of their interests. It states facts, and never that an interest
/// weighed on a vote.
#[derive(Serialize, ToSchema)]
pub struct Declaration {
    /// Office for which it was made, as published.
    role: String,
    filed_on: Date,
    /// Null if the source does not say.
    published_on: Option<Date>,
    /// The original document. Can be empty.
    url: String,
    /// Code of the source: see `/v1/freshness`.
    source: String,
    source_name: String,
    source_publisher: String,
    source_license: String,
    interests: Vec<Interest>,
}

#[derive(Deserialize)]
struct DeclarationRow {
    version: i64,
    role: String,
    filed_on: Date,
    published_on: Option<Date>,
    url: String,
    source: String,
    source_name: String,
    source_publisher: String,
    source_license: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Interest {
    /// `employment`, `consulting`, `leadership`, `shareholding`, `volunteering` or `office`.
    #[schema(example = "leadership")]
    kind: String,
    /// As declared. Can be empty.
    organization: String,
    activity: String,
    /// As precise as declared. Can be empty.
    #[schema(example = "2022-05")]
    starts: String,
    /// Empty if it was going on, or if the source does not say.
    ends: String,
}

/// The last declaration of interests of a person, that replaces the ones before.
#[utoipa::path(
    get,
    path = "/v1/people/{scheme}/{code}/declaration",
    params(("scheme" = String, Path), ("code" = String, Path), DeclarationRequest),
    responses(
        (status = 200, body = Declaration),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`declaration_not_found`"),
    ),
    security(("bearer" = []))
)]
pub async fn declaration(
    State(bridge): State<Bridge>,
    ApiPath((scheme, code)): ApiPath<(String, String)>,
    ApiQuery(request): ApiQuery<DeclarationRequest>,
) -> Result<Json<Declaration>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<DeclarationRow> = snapshot
        .fetch(
            "parliament_declaration",
            &[("scheme", &scheme), ("code", &code), ("day", &request.at)],
        )
        .await?;
    let Some(row) = rows.into_iter().next() else {
        return Err(not_found(
            "declaration_not_found",
            "No declaration of this person was public on this day.",
        ));
    };
    let version = row.version.to_string();
    Ok(Json(Declaration {
        interests: snapshot
            .fetch("parliament_interests", &[("declaration", &version)])
            .await?,
        role: row.role,
        filed_on: row.filed_on,
        published_on: row.published_on,
        url: row.url,
        source: row.source,
        source_name: row.source_name,
        source_publisher: row.source_publisher,
        source_license: row.source_license,
    }))
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ReportRequest {
    /// `position` of the last passage already read. Leave it out for the beginning.
    #[serde(default)]
    after: Option<u32>,
}

#[derive(Serialize, ToSchema)]
pub struct Report {
    passages: Vec<Passage>,
    /// To send in `after` for what follows. Null at the end.
    next: Option<i64>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Passage {
    position: i64,
    /// As the report names them. Empty if nobody is speaking.
    speaker: String,
    heading: String,
    /// Plain text.
    content: String,
    /// With `code`, identifies the speaker. Null if the report does not.
    scheme: Option<String>,
    code: Option<String>,
}

/// The official report of a sitting, 100 passages at a time.
#[utoipa::path(
    get,
    path = "/v1/chambers/{chamber}/sittings/{sitting}/report",
    params(("chamber" = String, Path), ("sitting" = String, Path), ReportRequest),
    responses(
        (status = 200, body = Report),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn report(
    State(bridge): State<Bridge>,
    ApiPath((chamber, sitting)): ApiPath<(String, String)>,
    ApiQuery(request): ApiQuery<ReportRequest>,
) -> Result<Json<Report>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let mut passages: Vec<Passage> = snapshot
        .fetch(
            "parliament_speeches",
            &[
                ("chamber", &chamber),
                ("sitting", &sitting),
                ("after", &request.after.unwrap_or(0).to_string()),
                ("limit", &(PAGE + 1).to_string()),
            ],
        )
        .await?;
    let more = passages.len() as i64 > PAGE;
    passages.truncate(PAGE as usize);
    Ok(Json(Report {
        next: passages.last().filter(|_| more).map(|last| last.position),
        passages,
    }))
}
