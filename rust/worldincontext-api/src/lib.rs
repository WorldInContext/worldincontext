//! The read API of WorldInContext: a map on a date, and what can be opened on it.

mod coverage;
mod map;
mod profile;

use axum::http::HeaderValue;
use axum::routing::get;
use axum::{Json, Router};
use django_rust_bridge::Bridge;
use serde::Serialize;
use utoipa::{OpenApi, ToSchema};

/// The contract of the clients, committed in `contracts/worldincontext/v1/openapi.json`.
#[derive(OpenApi)]
#[openapi(
    info(
        title = "WorldInContext",
        description = "Read-only API. No authentication yet: do not expose it publicly."
    ),
    paths(map::map, profile::profile, run_query),
    components(schemas(ErrorBody))
)]
pub struct ApiDoc;

/// Every error has this form. `code` is stable; `message` is for developers.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)] // describes django_rust_bridge::ErrorBody, which does not depend on OpenAPI
struct ErrorBody {
    error: ErrorDetail,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct ErrorDetail {
    #[schema(example = "invalid_parameter")]
    code: String,
    message: String,
}

/// The result of a named query. The columns of a row depend on the query and its version.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct QueryResult {
    query: String,
    version: u32,
    #[schema(value_type = Vec<Object>)]
    rows: Vec<serde_json::Value>,
}

/// Run a named query. Available: `perspectives`, the viewpoints a map can be drawn from
/// (`key`, `name`, `description`).
#[utoipa::path(
    get,
    path = "/v1/queries/{id}",
    params(("id" = String, Path, example = "perspectives")),
    responses(
        (status = 200, body = QueryResult),
        (status = 400, body = ErrorBody),
        (status = 404, body = ErrorBody, description = "No such query, or it is not public"),
    )
)]
#[allow(dead_code)] // served by django-rust-bridge
fn run_query() {}

/// The whole API.
pub fn app(bridge: Bridge, allowed_origins: Vec<HeaderValue>) -> Router {
    let routes = Router::new()
        .route("/v1/map", get(map::map))
        .route("/v1/territories/{id}", get(profile::profile))
        .route("/v1/openapi.json", get(async || Json(ApiDoc::openapi())));
    bridge.serve(routes, allowed_origins)
}
