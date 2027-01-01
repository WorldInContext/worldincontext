//! One field to find anything by its name: a country, a city, a person, a law, a company.

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::economy::works::searchable;
use crate::map::parsed;

/// How many results of each kind, when all of them are asked.
const FEW: u32 = 5;
/// How many when only one is.
const MANY: u32 = 50;
/// A shorter text is the start of too many names.
const SHORTEST: usize = 2;
/// More words only slow the search down.
const MOST_WORDS: usize = 12;
/// A word as short as `de` starts too many others: it is only completed at the end of the text.
const SHORT_WORD: usize = 3;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct SearchRequest {
    /// What was typed: the start of the words of a name, in any order, whatever their accents.
    /// Nothing is found with less than 2 letters.
    #[param(example = "saint-eti")]
    text: String,
    /// Day consulted. What did not exist that day is found too: see `day`.
    #[param(value_type = Date, example = "2025-06-01")]
    at: String,
    /// BCP 47 language of the names. A name that is not known in it is in French, or else in the
    /// language of its source.
    #[param(example = "fr")]
    language: String,
    /// Key of the viewpoint of the map that is open: a territory is shown on it if it can be.
    #[param(example = "reference")]
    perspective: Option<String>,
    /// To only find this kind, and up to 50 of them.
    #[param(example = "city")]
    kind: Option<String>,
}

/// What has this name.
#[derive(Serialize, ToSchema)]
pub struct SearchResults {
    at: Date,
    /// The best first. At most 5 of each kind, unless only one kind is asked.
    results: Vec<SearchResult>,
    /// The kinds of the results, with all that was found. The best first too.
    kinds: Vec<FoundKind>,
}

#[derive(Serialize, ToSchema)]
struct FoundKind {
    kind: String,
    #[schema(example = 37)]
    total: i64,
}

#[derive(Serialize, ToSchema)]
struct SearchResult {
    /// `country`, `division`, `city`, `person`, `law`, `company`, `institution` or `creation`. Ignore
    /// one you do not know.
    #[schema(example = "city")]
    kind: String,
    /// What the other routes ask for. The identifier of a territory, a company, an institution or a
    /// creation;
    /// `scheme/code` for a person, and `chamber/code` for a law: only the first `/` separates them.
    #[schema(example = "cfdc73dd-f771-4f6f-92fc-9075e036cf5d")]
    key: String,
    /// More precisely than `kind`: the type of a territory, such as `commune`, or the status of a
    /// law, such as `enacted`. Empty if it is not known.
    #[schema(example = "commune")]
    nature: String,
    name: String,
    /// What tells it apart from others with the same name, such as where it is. Can be empty.
    #[schema(example = "Loire, France")]
    detail: String,
    /// When it had this name. Null if there is no limit, or if it has no period.
    first_day: Option<Date>,
    /// Included.
    last_day: Option<Date>,
    /// The closest day to `at` when it can be shown.
    day: Date,
    /// Where it is drawn on that day. Null if it is not a territory, or if it is not drawn.
    map: Option<ResultMap>,
}

#[derive(Serialize, ToSchema)]
struct ResultMap {
    /// Key of the viewpoint of the whole map to start from.
    #[schema(example = "reference")]
    perspective: String,
    /// The territories to enter from there, in order. Empty if it is on the whole map.
    entered: Vec<Entered>,
}

/// As with `within` and `perspective` in `/v1/map`.
#[derive(Deserialize, Serialize, ToSchema)]
struct Entered {
    /// The one whose parts are shown.
    territory_id: Uuid,
    /// Key of the viewpoint that draws them.
    #[schema(example = "reference-level-2")]
    perspective: String,
}

#[derive(Deserialize)]
struct Row {
    total: i64,
    kind: String,
    key: String,
    nature: String,
    name: String,
    detail: String,
    first_day: Option<Date>,
    last_day: Option<Date>,
    day: Date,
    perspective: Option<String>,
    entered: Vec<Entered>,
}

/// Find a country, a city, a person, a law or a company by its name.
///
/// The names are those at the end of the last import.
#[utoipa::path(
    get,
    path = "/v1/search",
    params(SearchRequest),
    responses(
        (status = 200, body = SearchResults),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn search(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<SearchRequest>,
) -> Result<Json<SearchResults>, ApiError> {
    let at = parsed(&request.at)?;
    let text = searchable(&request.text);
    if text.chars().count() < SHORTEST {
        return Ok(Json(SearchResults {
            at,
            results: Vec::new(),
            kinds: Vec::new(),
        }));
    }
    let (words, most) = (
        tsquery(&text),
        if request.kind.is_some() { MANY } else { FEW }.to_string(),
    );
    let mut parameters = vec![
        ("words", &*words),
        ("text", &*text),
        ("at", &*request.at),
        ("language", &*request.language),
        ("most", &*most),
    ];
    parameters.extend(
        request
            .perspective
            .as_deref()
            .map(|key| ("perspective", key)),
    );
    parameters.extend(request.kind.as_deref().map(|kind| ("kind", kind)));
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot.fetch("search", &parameters).await?;
    let mut kinds: Vec<FoundKind> = Vec::new();
    let mut results = Vec::with_capacity(rows.len());
    for row in rows {
        if kinds.iter().all(|known| known.kind != row.kind) {
            kinds.push(FoundKind {
                kind: row.kind.clone(),
                total: row.total,
            });
        }
        results.push(SearchResult {
            kind: row.kind,
            key: row.key,
            nature: row.nature,
            name: row.name,
            detail: row.detail,
            first_day: row.first_day,
            last_day: row.last_day,
            day: row.day,
            map: row.perspective.map(|perspective| ResultMap {
                perspective,
                entered: row.entered,
            }),
        });
    }
    Ok(Json(SearchResults { at, results, kinds }))
}

/// Every word of `text`, which has only letters, digits and single spaces.
fn tsquery(text: &str) -> String {
    let words: Vec<_> = text.split(' ').take(MOST_WORDS).collect();
    let last = words.len() - 1;
    words
        .iter()
        .enumerate()
        .map(|(position, word)| {
            let is_whole = position < last && word.chars().count() <= SHORT_WORD;
            format!("'{word}'{}", if is_whole { "" } else { ":*" })
        })
        .collect::<Vec<_>>()
        .join(" & ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_words_are_only_completed_at_the_end() {
        assert_eq!(tsquery("loi de fin"), "'loi' & 'de' & 'fin':*");
        assert_eq!(tsquery("saint et"), "'saint':* & 'et':*");
    }
}
