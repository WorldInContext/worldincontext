use std::collections::BTreeSet;

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::is_combining_mark;
use utoipa::{IntoParams, ToSchema};

use crate::indicators::{Bound, Period};
use crate::map::parsed;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct WorksRequest {
    /// Day to show: the works whose period contains it.
    #[param(value_type = Date, example = "2025-06-01")]
    at: String,
    /// Words to find in the titles, whatever their accents and punctuation. Separate
    /// alternatives with commas.
    #[param(example = "rond-point, giratoire")]
    search: Option<String>,
    /// What to show: public works if it is not said.
    #[serde(default)]
    #[param(inline)]
    nature: Nature,
}

/// What public money pays for. The three are never added: a grant can pay for a contract.
#[derive(Clone, Copy, Default, Deserialize, ToSchema)]
#[serde(rename_all = "lowercase")]
enum Nature {
    #[default]
    Works,
    /// The other contracts: supplies and services.
    Purchases,
    /// Money given without anything in return, such as to an association.
    Grants,
}

impl Nature {
    const fn as_str(self) -> &'static str {
        match self {
            Self::Works => "works",
            Self::Purchases => "purchases",
            Self::Grants => "grants",
        }
    }
}

/// The places with public works on a day.
#[derive(Serialize, ToSchema)]
pub struct WorkPlaces {
    at: Date,
    /// Every published source of this nature, even without works on that day. Always show those of the works:
    /// some licences require it.
    sources: Vec<WorkSource>,
    /// Citations of the sources of the points. Always show them with the marks: some licences
    /// require it.
    point_sources: BTreeSet<String>,
    places: Vec<WorkPlace>,
    /// Works whose source gives no place at all.
    works_without_place: i64,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct WorkSource {
    code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as which works the source leaves out.
    note: String,
    /// First day with works. Null if there is no limit.
    first_day: Option<Date>,
    /// Last day with works, included. Null if there is no limit.
    last_day: Option<Date>,
}

#[derive(Serialize, ToSchema)]
struct WorkPlace {
    id: i64,
    /// Register of the code.
    #[schema(example = "insee-commune")]
    scheme: String,
    code: String,
    /// Empty if it is not known.
    name: String,
    /// How precise the place is, such as `municipality` or `department`. The works are somewhere
    /// in it: only `address` is their own location.
    #[schema(example = "municipality")]
    level: String,
    /// Longitude and latitude of the mark to draw. Null if there is nothing to draw: then give
    /// the place in a list.
    point: Option<[f64; 2]>,
    /// Number of works on that day.
    works: i64,
}

#[derive(Deserialize)]
struct PlaceRow {
    id: Option<i64>,
    scheme: Option<String>,
    code: Option<String>,
    name: Option<String>,
    level: Option<String>,
    latitude: Option<String>,
    longitude: Option<String>,
    citation: Option<String>,
    works: i64,
}

/// The works of a place on a day.
#[derive(Serialize, ToSchema)]
pub struct PlaceWorks {
    at: Date,
    /// What the kinds of amounts mean, in the order to show them.
    amount_kinds: Vec<AmountKind>,
    /// The 1000 with the largest amounts at most, from the largest. Several can describe the same
    /// works, such as two phases or two grants: never add them.
    works: Vec<Work>,
    /// How many there are, with those that are not given.
    total: i64,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct AmountKind {
    #[schema(example = "planned_cost")]
    code: String,
    #[schema(example = "Coût prévu")]
    name: String,
    description: String,
    /// False for a part of the funding, such as a grant.
    is_cost: bool,
}

#[derive(Serialize, ToSchema)]
struct Work {
    id: i64,
    /// Identifier in the source. Empty if it gives none.
    reference: String,
    /// In the words of the source.
    title: String,
    /// The public body in charge. Empty if the source does not say.
    owner: String,
    /// Funding programme. Empty if there is none.
    program: String,
    /// Type of works, only if the source states it.
    category: Option<Category>,
    /// Only what the source gives, one amount of each kind at most. When there is no cost, say
    /// so: never show 0.
    amounts: Vec<Amount>,
    /// The companies chosen for the works, or who receives the grant. Empty if the source gives
    /// none.
    contractors: Vec<Contractor>,
    period: Period,
    published_on: Option<Date>,
    /// Code of the source, among those of the places.
    source: String,
}

#[derive(Serialize, ToSchema)]
struct Category {
    #[schema(example = "cpv")]
    scheme: String,
    code: String,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Amount {
    /// See `amount_kinds`. Amounts of different kinds cannot be compared.
    #[schema(example = "planned_cost")]
    kind: String,
    /// Exact number, in a string so that it is not rounded.
    #[schema(example = "271336.00")]
    value: String,
    /// ISO 4217 code.
    #[schema(example = "EUR")]
    currency: String,
    /// Whether taxes are included. Null if the source does not say.
    with_tax: Option<bool>,
}

#[derive(Deserialize, Serialize, ToSchema)]
struct Contractor {
    name: String,
    /// Register of the code, as in the codes of a company. Empty if the code is not known.
    #[schema(example = "siren")]
    scheme: String,
    code: String,
}

#[derive(Deserialize)]
struct WorkRow {
    id: i64,
    reference: String,
    title: String,
    owner_name: String,
    program: String,
    category_scheme: String,
    category_code: String,
    amounts: Vec<Amount>,
    contractors: Vec<Contractor>,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    published_on: Option<Date>,
    source: String,
    total: i64,
}

/// Where there are public works on a day, and how many.
#[utoipa::path(
    get,
    path = "/v1/works",
    params(WorksRequest),
    responses(
        (status = 200, body = WorkPlaces),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn places(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<WorksRequest>,
) -> Result<Json<WorkPlaces>, ApiError> {
    let search = wanted(request.search.as_deref())?;
    let nature = ("nature", request.nature.as_str());
    let mut parameters = vec![("valid_at", &*request.at), nature];
    parameters.extend(search.as_deref().map(|words| ("search", words)));
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<PlaceRow> = snapshot.fetch("work_places", &parameters).await?;
    let sources = snapshot.fetch("work_sources", &[nature]).await?;
    let mut works_without_place = 0;
    let mut point_sources = BTreeSet::new();
    let mut places = Vec::with_capacity(rows.len());
    for row in rows {
        let point = point(row.longitude.as_deref(), row.latitude.as_deref());
        if let (Some(_), Some(citation)) = (point, row.citation)
            && !citation.is_empty()
        {
            point_sources.insert(citation);
        }
        match row.id {
            None => works_without_place += row.works,
            Some(id) => places.push(WorkPlace {
                id,
                scheme: row.scheme.unwrap_or_default(),
                code: row.code.unwrap_or_default(),
                name: row.name.unwrap_or_default(),
                level: row.level.unwrap_or_default(),
                point,
                works: row.works,
            }),
        }
    }
    Ok(Json(WorkPlaces {
        at: parsed(&request.at)?,
        sources,
        point_sources,
        places,
        works_without_place,
    }))
}

/// The public works of a place, with their amounts.
///
/// The list is empty for a place that does not exist.
#[utoipa::path(
    get,
    path = "/v1/works/places/{id}",
    params(("id" = i64, Path, description = "`id` of a place of `/v1/works`"), WorksRequest),
    responses(
        (status = 200, body = PlaceWorks),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn of_place(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<i64>,
    ApiQuery(request): ApiQuery<WorksRequest>,
) -> Result<Json<PlaceWorks>, ApiError> {
    let search = wanted(request.search.as_deref())?;
    let id = id.to_string();
    let mut parameters = vec![
        ("place_id", &*id),
        ("valid_at", &*request.at),
        ("nature", request.nature.as_str()),
    ];
    parameters.extend(search.as_deref().map(|words| ("search", words)));
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<WorkRow> = snapshot.fetch("works_of_place", &parameters).await?;
    let amount_kinds = snapshot.fetch("work_amount_kinds", &[]).await?;
    Ok(Json(PlaceWorks {
        at: parsed(&request.at)?,
        amount_kinds,
        total: rows.first().map_or(0, |row| row.total),
        works: rows.into_iter().map(work).collect(),
    }))
}

fn work(row: WorkRow) -> Work {
    Work {
        id: row.id,
        reference: row.reference,
        title: row.title,
        owner: row.owner_name,
        program: row.program,
        category: (!row.category_code.is_empty()).then_some(Category {
            scheme: row.category_scheme,
            code: row.category_code,
        }),
        amounts: row.amounts,
        contractors: row.contractors,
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
        published_on: row.published_on,
        source: row.source,
    }
}

pub fn point(longitude: Option<&str>, latitude: Option<&str>) -> Option<[f64; 2]> {
    Some([longitude?.parse().ok()?, latitude?.parse().ok()?])
}

/// The alternatives of a search, in the form that the query compares. None finds everything.
fn wanted(search: Option<&str>) -> Result<Option<String>, ApiError> {
    let Some(search) = search.filter(|text| !text.trim().is_empty()) else {
        return Ok(None);
    };
    let words: Vec<_> = search
        .split(',')
        .map(searchable)
        .filter(|words| !words.is_empty())
        .collect();
    if words.is_empty() {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "invalid_parameter",
            "The search has no letter and no digit.",
        ));
    }
    Ok(Some(words.join(",")))
}

/// Same result as `django_public_works.text.searchable`, which prepared the titles.
fn searchable(text: &str) -> String {
    let plain: String = text
        .to_lowercase()
        .nfkd()
        .filter(|char| !is_combining_mark(*char))
        .collect();
    let words = plain.split(|char: char| !char.is_alphanumeric());
    words
        .filter(|word| !word.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
}

#[cfg(test)]
mod tests {
    use serde_json::Value;

    use super::*;

    #[test]
    fn titles_are_compared_as_in_python() {
        let cases = include_str!("../../../../contracts/public-works/v1/searchable.json");
        let cases: Vec<Value> = serde_json::from_str(cases).unwrap();
        assert!(!cases.is_empty());
        for case in cases {
            assert_eq!(
                searchable(case["text"].as_str().unwrap()),
                case["searchable"]
            );
        }
    }

    #[test]
    fn a_search_has_alternatives() {
        let found = |search| wanted(search).ok().flatten();
        assert_eq!(
            found(Some("Rond-Point, , Giratoire")).as_deref(),
            Some("rond point,giratoire")
        );
        assert_eq!(found(None), None);
        assert_eq!(found(Some(" ")), None);
        assert!(wanted(Some("?, !")).is_err());
    }
}
