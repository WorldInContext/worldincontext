//! The offices that a person held, and the studies. Nothing else of the person is read: see `person_career.sql`.

use std::collections::HashSet;

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use utoipa::{IntoParams, ToSchema};

use super::parliament::not_found;
use crate::facts::Bounds;

#[derive(Serialize, ToSchema)]
pub struct Person {
    scheme: String,
    code: String,
    /// Usual full name, as beside the votes or the office.
    name: String,
    /// Code of `/v1/biographies/{code}`, for someone whose life is told too. Null if no source ties
    /// both.
    #[schema(example = "Q2124")]
    biography: Option<String>,
    /// Item of Wikidata: see `/v1/territories/{id}/wikidata`. Null if no source ties both.
    #[schema(example = "Q2124")]
    wikidata: Option<String>,
}

#[derive(Deserialize)]
struct PersonRow {
    name: String,
    biography: Option<String>,
    wikidata: Option<String>,
}

/// The name of someone who votes, declared interests or held an office.
#[utoipa::path(
    get,
    path = "/v1/people/{scheme}/{code}",
    params(("scheme" = String, Path), ("code" = String, Path)),
    responses(
        (status = 200, body = Person),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`person_not_found`"),
    ),
    security(("bearer" = []))
)]
pub async fn person(
    State(bridge): State<Bridge>,
    ApiPath((scheme, code)): ApiPath<(String, String)>,
) -> Result<Json<Person>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<PersonRow> = snapshot
        .fetch("person", &[("scheme", &scheme), ("code", &code)])
        .await?;
    let Some(row) = rows.into_iter().next() else {
        return Err(not_found(
            "person_not_found",
            "No published source names a person with this code.",
        ));
    };
    Ok(Json(Person {
        scheme,
        code,
        name: row.name,
        biography: row.biography,
        wikidata: row.wikidata,
    }))
}

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct CareerRequest {
    /// Day consulted: only the roles that had started, or may have.
    #[param(value_type = String, format = Date, example = "2020-06-01")]
    at: String,
}

/// Empty for a person whose career is not known.
#[derive(Serialize, ToSchema)]
pub struct Career {
    /// The main roles first, then the most recent ones.
    roles: Vec<CareerRole>,
}

#[derive(Serialize, ToSchema)]
struct CareerRole {
    /// In the words of the source. Can be empty.
    title: String,
    /// What the title means, such as `member_of_parliament` or `mayor`. Others may come later.
    /// `student` is for studies: the title is then the degree, and few of them have dates.
    #[schema(example = "member_of_parliament")]
    role: String,
    /// False for a committee, a study group, studies and the like.
    is_main: bool,
    /// Empty if it is not known.
    organization: String,
    /// Part of the organization, when the source says it, or the class of a student. Can be empty.
    body: String,
    /// Number of the legislature, or empty.
    #[schema(example = "17")]
    legislature: String,
    /// Where the person was elected, or empty.
    constituency: String,
    constituency_number: String,
    period: Bounds,
    source: CareerSource,
}

#[derive(Serialize, ToSchema)]
struct CareerSource {
    code: String,
    name: String,
    /// Empty when it is not known.
    publisher: String,
    url: String,
    license: String,
}

#[derive(Clone, PartialEq, Eq, Hash, Deserialize)]
struct RoleRow {
    title: String,
    role: String,
    is_main: bool,
    organization: String,
    body: String,
    legislature: String,
    constituency: String,
    constituency_number: String,
    #[serde(flatten)]
    period: Bounds,
    origin: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
}

/// Whether a title is only the number of a Wikidata item, which has no name in our languages.
fn is_item(title: &str) -> bool {
    title.strip_prefix('Q').is_some_and(|number| {
        !number.is_empty() && number.bytes().all(|digit| digit.is_ascii_digit())
    })
}

/// The dated roles of someone who votes or speaks, studies included.
///
/// A second source only adds the studies, and the offices that it describes with their end.
/// Each one keeps its real end, even after the day consulted.
#[utoipa::path(
    get,
    path = "/v1/people/{scheme}/{code}/career",
    params(("scheme" = String, Path), ("code" = String, Path), CareerRequest),
    responses(
        (status = 200, body = Career),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn career(
    State(bridge): State<Bridge>,
    ApiPath((scheme, code)): ApiPath<(String, String)>,
    ApiQuery(request): ApiQuery<CareerRequest>,
) -> Result<Json<Career>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<RoleRow> = snapshot
        .fetch(
            "person_career",
            &[("scheme", &scheme), ("code", &code), ("day", &request.at)],
        )
        .await?;
    let mut said = HashSet::new();
    let roles = rows
        .into_iter()
        .map(|mut row| {
            if is_item(&row.title) {
                row.title.clear();
            }
            row
        })
        // Wikidata can say the same thing in two statements.
        .filter(|row| said.insert(row.clone()))
        .map(|row| CareerRole {
            title: row.title,
            role: row.role,
            is_main: row.is_main,
            organization: row.organization,
            body: row.body,
            legislature: row.legislature,
            constituency: row.constituency,
            constituency_number: row.constituency_number,
            period: row.period,
            source: CareerSource {
                code: row.origin,
                name: row.source_name,
                publisher: row.source_publisher,
                url: row.source_url,
                license: row.source_license,
            },
        })
        .collect();
    Ok(Json(Career { roles }))
}
