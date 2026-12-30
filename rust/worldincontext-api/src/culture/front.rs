//! The front page of a day: the ballot that mattered most, and how it came to it.
//!
//! No sentence is made up here, and nobody chooses the news: [`lead`] is the only rule. The words
//! come from the titles of the chambers.

use axum::Json;
use axum::extract::State;
use django_rust_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::{Date, Duration};
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::map::parsed;

/// A front page speaks of the last days only.
const WEEK: Duration = Duration::days(6);
/// How far to look for the other ballots on the same text.
const JOURNEY: Duration = Duration::days(3 * 366);
/// Motions of censure follow each other within a crisis, not through the years.
const CRISIS: Duration = Duration::days(31);
const MOST_STEPS: usize = 8;
const MOST_OTHERS: usize = 8;

/// The stage of a text that the two chambers of France wrote together.
const COMMITTEE: &str = "texte de la commission mixte paritaire";
/// How the Senate starts to tell the past of a text, inside its name.
const PAST: &[&str] = &[
    "adopté",
    "modifié",
    "rejeté",
    "considéré",
    "en nouvelle",
    "en deuxième",
];

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct FrontRequest {
    /// Day of the page.
    #[param(value_type = Date, example = "2026-12-18")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Front {
    at: Date,
    /// The main ballot of the last day that had one, less than a week before `at`: show its day. A
    /// motion of censure comes before a solemn ballot, and a solemn ballot before the others. Then
    /// the one with the most votes. Null if there is none.
    lead: Option<Story>,
    /// The other ballots of these seven days on a whole text, the last ones first.
    others: Vec<FrontBallot>,
    /// Where the ballots come from. Always show them.
    sources: Vec<FrontSource>,
}

#[derive(Serialize, ToSchema)]
struct Story {
    ballot: FrontBallot,
    /// The `territory_id` of the country of the chamber.
    #[schema(value_type = Uuid)]
    territory_id: String,
    /// The ballots before it on the same text, in any chamber, the first one first; for a motion of
    /// censure, the others of the last month. They are found by the title: some can be missing.
    before: Vec<FrontBallot>,
    /// From the first ballot of the same chamber on this text. Null if there is none, or if one of
    /// the two does not name everyone.
    changes: Option<Changes>,
}

#[derive(Clone, Serialize, ToSchema)]
struct FrontBallot {
    /// See `/v1/ballots/{id}`.
    id: Uuid,
    number: Option<i64>,
    held_on: Date,
    #[schema(example = "assemblee-nationale")]
    chamber: String,
    chamber_name: String,
    /// What is decided, from the title.
    #[schema(example = "proposition de loi relative au droit à l'aide à mourir")]
    subject: String,
    /// Stage of the text. Empty if the title does not say.
    #[schema(example = "lecture définitive")]
    stage: String,
    is_censure: bool,
    /// `adopted`, `rejected` or `unknown`.
    #[schema(example = "adopted")]
    outcome: String,
    /// Null when the source does not publish it: never show 0 instead.
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
    /// Votes needed to adopt. Null if it is not published.
    required: Option<i64>,
}

/// What the people who voted both times did. It never says why.
#[derive(Serialize, ToSchema)]
struct Changes {
    /// The first of the two ballots, among `before`.
    since: Uuid,
    /// How many people voted both times.
    people: i64,
    /// How many of them voted the same way.
    same: i64,
    /// The others, the most common change first.
    moves: Vec<Move>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Move {
    /// `for`, `against` or `abstention`.
    #[schema(example = "abstention")]
    was: String,
    #[schema(example = "against")]
    became: String,
    people: i64,
}

#[derive(Clone, PartialEq, Serialize, ToSchema)]
struct FrontSource {
    code: String,
    publisher: String,
    license: String,
}

#[derive(Clone, Deserialize)]
struct Row {
    id: Uuid,
    number: Option<i64>,
    held_on: Date,
    title: String,
    is_censure: bool,
    is_solemn: bool,
    outcome: String,
    votes_for: Option<i64>,
    votes_against: Option<i64>,
    abstentions: Option<i64>,
    required: Option<i64>,
    names_everyone: bool,
    chamber: String,
    chamber_name: String,
    territory: String,
    source: String,
    publisher: String,
    license: String,
}

impl Row {
    fn voters(&self) -> i64 {
        [self.votes_for, self.votes_against, self.abstentions]
            .into_iter()
            .flatten()
            .sum()
    }

    /// Whether both decide on the same text.
    fn is_about(&self, other: &Row) -> bool {
        self.is_censure == other.is_censure
            && (self.is_censure || key(&subject(&self.title).0) == key(&subject(&other.title).0))
    }

    fn shown(&self) -> FrontBallot {
        let (subject, stage) = subject(&self.title);
        FrontBallot {
            id: self.id,
            number: self.number,
            held_on: self.held_on,
            chamber: self.chamber.clone(),
            chamber_name: self.chamber_name.clone(),
            subject,
            stage,
            is_censure: self.is_censure,
            outcome: self.outcome.clone(),
            votes_for: self.votes_for,
            votes_against: self.votes_against,
            abstentions: self.abstentions,
            required: self.required,
        }
    }
}

/// What mattered most in the chambers around a day, and how it came to it.
#[utoipa::path(
    get,
    path = "/v1/front",
    params(FrontRequest),
    responses(
        (status = 200, body = Front),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn front(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<FrontRequest>,
) -> Result<Json<Front>, ApiError> {
    let at = parsed(&request.at)?;
    let since = at.saturating_sub(JOURNEY).to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot
        .fetch(
            "front_ballots",
            &[("until", &request.at), ("since", &since)],
        )
        .await?;
    let week = at.saturating_sub(WEEK);
    let Some(main) = lead(rows.iter().filter(|row| row.held_on >= week)) else {
        return Ok(Json(Front {
            at,
            lead: None,
            others: Vec::new(),
            sources: Vec::new(),
        }));
    };
    let before = before(main, &rows);
    let first = before
        .iter()
        .find(|row| !row.is_censure && row.names_everyone && row.chamber == main.chamber);
    let changes = match first {
        Some(first) if main.names_everyone => {
            let ids = (first.id.to_string(), main.id.to_string());
            let moves = snapshot
                .fetch("front_moves", &[("first", &*ids.0), ("second", &*ids.1)])
                .await?;
            Some(changes(first.id, moves))
        }
        _ => None,
    };
    // A ballot of the week that is already in the story is not told twice.
    let others: Vec<_> = rows
        .iter()
        .rev()
        .filter(|row| row.held_on >= week && row.id != main.id)
        .filter(|row| !before.iter().any(|told| told.id == row.id))
        .take(MOST_OTHERS)
        .collect();
    let mut sources = Vec::new();
    for row in [main]
        .into_iter()
        .chain(before.iter().copied())
        .chain(others.iter().copied())
    {
        let source = FrontSource {
            code: row.source.clone(),
            publisher: row.publisher.clone(),
            license: row.license.clone(),
        };
        if !sources.contains(&source) {
            sources.push(source);
        }
    }
    Ok(Json(Front {
        at,
        lead: Some(Story {
            ballot: main.shown(),
            territory_id: main.territory.clone(),
            before: before.into_iter().map(Row::shown).collect(),
            changes: changes.filter(|changes| changes.people > 0),
        }),
        others: others.into_iter().map(Row::shown).collect(),
        sources,
    }))
}

/// The one to put first: see [`Front::lead`].
fn lead<'a>(rows: impl Iterator<Item = &'a Row>) -> Option<&'a Row> {
    rows.max_by_key(|row| (row.held_on, row.is_censure, row.is_solemn, row.voters()))
}

/// The ballots before `main` on the same text. `rows` are in the order of their days.
fn before<'a>(main: &Row, rows: &'a [Row]) -> Vec<&'a Row> {
    let mut found: Vec<_> = rows
        .iter()
        .filter(|row| row.id != main.id && row.held_on <= main.held_on && row.is_about(main))
        .filter(|row| !main.is_censure || main.held_on - row.held_on <= CRISIS)
        .collect();
    found.drain(..found.len().saturating_sub(MOST_STEPS));
    found
}

fn changes(since: Uuid, rows: Vec<Move>) -> Changes {
    let people = rows.iter().map(|row| row.people).sum();
    let (same, moves): (Vec<_>, Vec<_>) = rows.into_iter().partition(|row| row.was == row.became);
    Changes {
        since,
        people,
        same: same.iter().map(|row| row.people).sum(),
        moves,
    }
}

/// What a title is about, and the stage of the text. The Senate and the National Assembly do not
/// write them alike: « Sur l'ensemble du projet de loi, adopté par l'Assemblée nationale, relatif
/// à… » and « L'ensemble du projet de loi relatif à… (nouvelle lecture). »
fn subject(title: &str) -> (String, String) {
    let title = title.replace('’', "'");
    let mut words = title.trim().trim_end_matches('.').trim_end();
    let mut stage = String::new();
    if let Some((start, end)) = words
        .strip_suffix(')')
        .and_then(|inside| inside.rsplit_once('('))
        && ["lecture", "commission mixte paritaire"]
            .iter()
            .any(|word| end.contains(word))
    {
        stage = end.into();
        words = start.trim_end();
    }
    words = after(words, &["Sur "]);
    if let Some((_, whole)) = words.split_once("constituant l'ensemble ") {
        words = whole;
    }
    words = after(words, &["L'ensemble ", "l'ensemble "]);
    if let Some((_, text)) = words.split_once("élaboré par la commission mixte paritaire") {
        stage = COMMITTEE.into();
        let text = text.trim_start_matches([',', ' ']);
        // "modifié par les amendements du Gouvernement, sur le projet de loi…"
        words = text
            .split_once("sur ")
            .filter(|_| text.starts_with("modifié"))
            .map_or(text, |(_, text)| text);
        words = after(words, &["sur "]);
    }
    if let Some((text, _)) = words.split_once("dans la rédaction du texte ") {
        stage = COMMITTEE.into();
        words = text.trim_end_matches([',', ' ']);
    }
    if let Some((text, _)) = words.split_once(" (procédure accélérée") {
        words = text;
    }
    words = after(words, &["du texte ", "le texte "]);
    words = after(
        words,
        &[
            "du ", "de la ", "de l'", "La ", "la ", "Le ", "le ", "L'", "l'",
        ],
    );
    if let Some((start, rest)) = words.split_once("déposée en application de l'article 49")
        && let Some((_, by)) = rest.split_once("Constitution")
    {
        let [start, by] = [start, by].map(|part| part.trim_matches([',', ' ']));
        return (format!("{start} déposée {by}"), stage);
    }
    // Between two commas, the Senate tells the past of the text.
    let mut subject = String::new();
    let mut separator = "";
    for part in words.split(", ") {
        let starts = |words: &[&str]| words.iter().any(|word| part.starts_with(word));
        // Such as "considéré comme adopté en application de l'article 49, alinéa 3, de la
        // Constitution".
        let goes_on = separator == " " && starts(&["alinéa ", "de la Constitution"]);
        if !subject.is_empty() && (goes_on || starts(PAST)) {
            // Such as "adopté par l'Assemblée nationale en nouvelle lecture".
            if let Some((_, reading)) = part.split_once("en ").filter(|_| part.ends_with("lecture"))
                && stage.is_empty()
            {
                stage = reading.into();
            }
            separator = " ";
        } else {
            subject.push_str(separator);
            subject.push_str(part);
            separator = ", ";
        }
    }
    (subject, stage)
}

/// `words` without the first of `starts` that it has.
fn after<'a>(words: &'a str, starts: &[&str]) -> &'a str {
    starts
        .iter()
        .find_map(|start| words.strip_prefix(start))
        .unwrap_or(words)
}

/// The letters and digits alone: two chambers do not use the same spaces and commas.
fn key(subject: &str) -> String {
    let letters = subject.chars().filter(|letter| letter.is_alphanumeric());
    letters.flat_map(char::to_lowercase).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn titles_say_what_is_decided_and_at_which_stage() {
        for (title, about, stage) in [
            (
                "L'ensemble de la proposition de loi relative au droit à l'aide à mourir (lecture définitive).",
                "proposition de loi relative au droit à l'aide à mourir",
                "lecture définitive",
            ),
            (
                "Sur l’ensemble du projet de loi, adopté par l'Assemblée nationale en nouvelle lecture, relatif à l'eau, au gaz et à l'air",
                "projet de loi relatif à l'eau, au gaz et à l'air",
                "nouvelle lecture",
            ),
            (
                "Sur l'ensemble du texte élaboré par la commission mixte paritaire sur le projet de loi de finances pour 2027",
                "projet de loi de finances pour 2027",
                "texte de la commission mixte paritaire",
            ),
            (
                "Sur l'ensemble du texte élaboré par la commission mixte paritaire, modifié par l'amendement du Gouvernement, sur le projet de loi relatif à la crise",
                "projet de loi relatif à la crise",
                "texte de la commission mixte paritaire",
            ),
            (
                "Sur l’article 1er constituant l'ensemble de la proposition de loi visant à la nationalisation (deuxième lecture)",
                "proposition de loi visant à la nationalisation",
                "deuxième lecture",
            ),
            (
                "La première partie du projet de loi de finances pour 2026 (première lecture).",
                "première partie du projet de loi de finances pour 2026",
                "première lecture",
            ),
            (
                "La motion de censure déposée en application de l'article 49, alinéa 3, de la Constitution par M. Vallaud et 60 députés.",
                "motion de censure déposée par M. Vallaud et 60 députés",
                "",
            ),
            (
                "La motion de censure, déposée en application de l'article 49, alinéa 2, de la Constitution, par Mme Panot.",
                "motion de censure déposée par Mme Panot",
                "",
            ),
            (
                "Sur l'ensemble du projet de loi, considéré comme adopté par l'Assemblée nationale en application de l'article 49, alinéa 3, de la Constitution, pour la croissance",
                "projet de loi pour la croissance",
                "",
            ),
            (
                "Sur l'ensemble du projet de loi relatif à l'eau, dans la rédaction du texte proposé par la commission mixte paritaire",
                "projet de loi relatif à l'eau",
                "texte de la commission mixte paritaire",
            ),
            (
                "La déclaration du Gouvernement sur la défense (application de l'article 50-1 de la Constitution).",
                "déclaration du Gouvernement sur la défense (application de l'article 50-1 de la Constitution)",
                "",
            ),
            ("Budget 2020 (demo)", "Budget 2020 (demo)", ""),
        ] {
            assert_eq!(subject(title), (about.into(), stage.into()));
        }
    }

    #[test]
    fn a_text_is_found_again_whatever_its_commas() {
        let [mine, other] = ["Loi de l’eau, et du gaz", "loi de l'eau et du gaz"];
        assert_eq!(key(mine), key(other));
        assert_ne!(key(mine), key("loi de l'eau"));
    }

    #[test]
    fn changes_do_not_count_those_who_stayed() {
        let rows = [("for", "for", 9), ("abstention", "against", 3)];
        let rows = rows.map(|(was, became, people)| Move {
            was: was.into(),
            became: became.into(),
            people,
        });
        let changes = changes(Uuid::nil(), rows.into());
        assert_eq!((changes.people, changes.same), (12, 9));
        assert_eq!(changes.moves.len(), 1);
    }
}
