use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::now;
use crate::indicators::Bound;
use crate::map::{known_perspective, parsed};

/// The domains of the coverage that this module reads.
const COMPANIES: &str = "companies";
const INSTITUTIONS: &str = "institutions";
/// `max_rows` of the query `companies_map`.
const MOST: u32 = 10_000;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct CompaniesRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
    /// Key of the viewpoint on borders: it draws the territory of `territory_id`.
    #[param(example = "reference")]
    perspective: String,
    /// Only the companies inside this territory, as it was on that day. The whole world without it.
    territory_id: Option<Uuid>,
    /// Number of companies, from 1 to 10,000.
    #[serde(default = "default_limit")]
    #[param(default = 500)]
    limit: u32,
}

fn default_limit() -> u32 {
    500
}

/// The largest companies of a day, and how many there are.
#[derive(Serialize, ToSchema)]
pub struct Companies {
    at: Date,
    /// Companies known on that day. If it is more than the list, tell the user.
    total: i64,
    /// Those with the most employees first, then those whose number is not known.
    companies: Vec<CompanyPoint>,
    /// Every source of companies, the most trusted first. Some licences require to show them.
    sources: Vec<CompanySource>,
}

#[derive(Serialize, ToSchema)]
struct CompanyPoint {
    id: Uuid,
    /// The one it had on that day. Empty if it is not known.
    name: String,
    /// In the words of the source, or its code. Empty if it is not known.
    activity: String,
    /// Town of the headquarters.
    place: String,
    /// ISO 3166-1 alpha-2, today. Empty if it is not known.
    #[schema(example = "FR")]
    country: String,
    longitude: f64,
    latitude: f64,
    /// True when the position is that of the town, or was rounded: do not call it an address.
    is_approximate: bool,
    /// False when the company, or its headquarters there, is only possible on that day.
    certainly_valid: bool,
}

#[derive(Deserialize)]
struct CompanyRow {
    company_id: Uuid,
    total: i64,
    country: String,
    place: String,
    latitude: String,
    longitude: String,
    is_approximate: bool,
    certainly_valid: bool,
    name: String,
    activity: String,
}

/// The companies that existed on a day, where their headquarters were.
///
/// Only the large companies of some countries are recorded, so an empty area does not mean that
/// it had none. No person is ever given.
#[utoipa::path(
    get,
    path = "/v1/companies",
    params(CompaniesRequest),
    responses(
        (status = 200, body = Companies),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn companies(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<CompaniesRequest>,
) -> Result<Json<Companies>, ApiError> {
    list(&bridge, COMPANIES, &request).await
}

/// The public institutions of a day, where they sat: parliaments, ministries, high courts and
/// public offices.
///
/// The answer has the form of the companies: `activity` says what the institution is, and
/// `place` is the building or the town. An empty area does not mean that it had none. Who holds
/// an office is never given.
#[utoipa::path(
    get,
    path = "/v1/institutions",
    params(CompaniesRequest),
    responses(
        (status = 200, body = Companies),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn institutions(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<CompaniesRequest>,
) -> Result<Json<Companies>, ApiError> {
    list(&bridge, INSTITUTIONS, &request).await
}

async fn list(
    bridge: &Bridge,
    domain: &str,
    request: &CompaniesRequest,
) -> Result<Json<Companies>, ApiError> {
    if !(1..=MOST).contains(&request.limit) {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "invalid_parameter",
            "The limit must be between 1 and 10,000.",
        ));
    }
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let now = now();
    let limit = request.limit.to_string();
    let territory = request.territory_id.map(|id| id.to_string());
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("at", &now),
        ("perspective", &request.perspective),
        ("limit", &limit),
        ("domain", domain),
    ];
    parameters.extend(territory.iter().map(|id| ("territory_id", &**id)));
    let rows: Vec<CompanyRow> = snapshot.fetch("companies_map", &parameters).await?;
    let sources = snapshot
        .fetch("company_sources", &[("at", &now), ("domain", domain)])
        .await?;
    Ok(Json(Companies {
        at: parsed(&request.at)?,
        sources,
        total: rows.first().map_or(0, |row| row.total),
        companies: rows
            .into_iter()
            .filter_map(|row| {
                Some(CompanyPoint {
                    id: row.company_id,
                    name: row.name,
                    activity: row.activity,
                    place: row.place,
                    country: row.country,
                    longitude: row.longitude.parse().ok()?,
                    latitude: row.latitude.parse().ok()?,
                    is_approximate: row.is_approximate,
                    certainly_valid: row.certainly_valid,
                })
            })
            .collect(),
    }))
}

/// One company, with its history.
#[derive(Serialize, ToSchema)]
pub struct Company {
    id: Uuid,
    /// Everything the sources say, over the whole history: the most recent first, then the most
    /// trusted source. Sources can disagree: name the one you show.
    facts: Vec<CompanyFact>,
}

#[derive(Serialize, ToSchema)]
struct CompanyFact {
    /// `code`; `life`, from the creation to the closure; `headquarters`; `name`, `activity`,
    /// `legal-form`, `workforce`, and maybe others later: ignore those you do not know.
    #[schema(example = "name")]
    kind: String,
    /// The town for `headquarters`, empty for `life`.
    value: String,
    /// What `value` means when it is a code; the register for `code`. Empty if there is nothing
    /// to add.
    label: String,
    /// For `code`, the key of the register, such as `siren` or `lei`. Empty otherwise.
    scheme: String,
    /// For `headquarters`, ISO 3166-1 alpha-2. Empty otherwise or if it is not known.
    country: String,
    /// For `headquarters`, whether the position on the map is that of the town, or was rounded.
    is_approximate: Option<bool>,
    period: Bounds,
    source: CompanySource,
}

/// `from` is included, `to` is not.
#[derive(Serialize, ToSchema)]
pub struct Bounds {
    pub from: Bound,
    pub to: Bound,
}

#[derive(Serialize, Deserialize, ToSchema)]
struct CompanySource {
    code: String,
    name: String,
    publisher: String,
    url: String,
    license: String,
    /// `official`, `international`, `community`, or null if it was not said.
    #[schema(example = "official")]
    authority: Option<String>,
}

#[derive(Deserialize)]
struct FactRow {
    kind: String,
    value: String,
    label: String,
    scheme: String,
    country: String,
    is_approximate: Option<bool>,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    origin: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
    source_authority: Option<String>,
}

/// What the sources say of a company, with its former names, activities and headquarters.
///
/// The answer is the same for a company that does not exist and for one that no published source
/// describes.
#[utoipa::path(
    get,
    path = "/v1/companies/{id}",
    params(("id" = Uuid, Path, description = "`id` in the list of companies")),
    responses(
        (status = 200, body = Company),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_company`"),
    ),
    security(("bearer" = []))
)]
pub async fn company(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
) -> Result<Json<Company>, ApiError> {
    history(&bridge, COMPANIES, id).await
}

/// What the sources say of an institution, with its former names and seats.
#[utoipa::path(
    get,
    path = "/v1/institutions/{id}",
    params(("id" = Uuid, Path, description = "`id` in the list of institutions")),
    responses(
        (status = 200, body = Company),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_company`"),
    ),
    security(("bearer" = []))
)]
pub async fn institution(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
) -> Result<Json<Company>, ApiError> {
    history(&bridge, INSTITUTIONS, id).await
}

async fn history(bridge: &Bridge, domain: &str, id: Uuid) -> Result<Json<Company>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<FactRow> = snapshot
        .fetch(
            "company_facts",
            &[
                ("company_id", &id.to_string()),
                ("at", &now()),
                ("domain", domain),
            ],
        )
        .await?;
    if rows.is_empty() {
        return Err(ApiError::new(
            StatusCode::NOT_FOUND,
            "unknown_company",
            "This company is not known.",
        ));
    }
    let facts = rows
        .into_iter()
        .map(|row| CompanyFact {
            kind: row.kind,
            value: row.value,
            label: row.label,
            scheme: row.scheme,
            country: row.country,
            is_approximate: row.is_approximate,
            period: Bounds {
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
            },
            source: CompanySource {
                code: row.origin,
                name: row.source_name,
                publisher: row.source_publisher,
                url: row.source_url,
                license: row.source_license,
                authority: row.source_authority,
            },
        })
        .collect();
    Ok(Json(Company { id, facts }))
}
