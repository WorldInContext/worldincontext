//! The read API of WorldInContext: a map on a date, and what can be opened on it.

mod coverage;
mod culture;
mod economy;
mod geography;
mod history;
mod indicators;
mod links;
mod map;
mod names;
mod networks;
mod politics;
mod profile;
mod progress;
mod race;
mod ranks;
mod sources;
mod timeline;
mod topics;

use axum::http::HeaderValue;
use axum::routing::get;
use axum::{Json, Router};
use django_rust_bridge::{Access, Bridge};
use serde::Serialize;
use utoipa::openapi::security::{HttpAuthScheme, HttpBuilder, SecurityScheme};
use utoipa::{Modify, OpenApi, ToSchema};

use culture::{front, heritage};
use economy::{companies, works};
use geography::emblems;
use history::events;
use networks::infrastructures;
use politics::{career, elections, government, laws, network, parliament};

/// The contract of the clients, committed in `contracts/worldincontext/v1/openapi.json`.
#[derive(OpenApi)]
#[openapi(
    info(
        title = "WorldInContext",
        description = "Sign in with `POST /v1/auth/login`, then send the access token with every request. \
                       A server started for local development with `AUTH=off` needs no token and \
                       has no `/v1/auth` routes."
    ),
    paths(
        login, refresh, logout, indicators::indicators, map::map, race::race, profile::profile, ranks::ranks, government::government, emblems::emblems, links::links, timeline::timeline,
        parliament::parliament, laws::laws, laws::text, parliament::ballot, parliament::votes, parliament::chambers, parliament::declaration, career::career, parliament::report,
        network::network, front::front,
        heritage::sites, heritage::site,
        works::places, works::of_place, elections::elections, elections::map, elections::result, elections::of_territory, companies::companies, companies::company, companies::institutions, companies::institution,
        events::of_day, events::of_territory, events::conflict_zones,
        infrastructures::kinds, infrastructures::infrastructures, infrastructures::traffic,
        progress::progress, progress::of_territory, topics::topics, run_query
    ),
    components(schemas(ErrorBody)),
    modifiers(&Bearer)
)]
pub struct ApiDoc;

struct Bearer;

impl Modify for Bearer {
    fn modify(&self, document: &mut utoipa::openapi::OpenApi) {
        let scheme = HttpBuilder::new().scheme(HttpAuthScheme::Bearer).build();
        document
            .components
            .get_or_insert_default()
            .add_security_scheme("bearer", SecurityScheme::Http(scheme));
    }
}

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

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Credentials {
    username: String,
    password: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct RefreshToken {
    refresh_token: String,
}

/// Treat both tokens as secrets, and as opaque: their form can change.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Tokens {
    #[schema(example = "Bearer")]
    token_type: String,
    /// To send in `Authorization: Bearer …`.
    access_token: String,
    /// Life of the access token, in seconds.
    #[schema(example = 900)]
    expires_in: u64,
    /// Works once: each refresh gives a new one.
    refresh_token: String,
    /// In seconds.
    #[schema(example = 2592000)]
    refresh_expires_in: u64,
}

/// Sign in with an account of the back office.
#[utoipa::path(
    post,
    path = "/v1/auth/login",
    request_body = Credentials,
    responses(
        (status = 200, body = Tokens),
        (status = 401, body = ErrorBody, description = "`invalid_credentials`, whatever the reason"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    )
)]
#[allow(dead_code)] // served by django-rust-bridge, like the next two
fn login() {}

/// Exchange a refresh token for new tokens. The previous ones stop working.
///
/// Never send the same refresh token twice, even at the same time: it is taken for a theft, and
/// the user must sign in again.
#[utoipa::path(
    post,
    path = "/v1/auth/refresh",
    request_body = RefreshToken,
    responses(
        (status = 200, body = Tokens),
        (status = 401, body = ErrorBody, description = "`invalid_refresh_token`: sign in again"),
    )
)]
#[allow(dead_code)]
fn refresh() {}

/// Sign out. Both tokens stop working at once.
#[utoipa::path(
    post,
    path = "/v1/auth/logout",
    request_body = RefreshToken,
    responses((status = 204, description = "Signed out, or already was"))
)]
#[allow(dead_code)]
fn logout() {}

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
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = ErrorBody, description = "No such query, or it is not exposed"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)] // served by django-rust-bridge
fn run_query() {}

/// The whole API. Its contract is public; the rest follows `access`.
pub fn app(bridge: Bridge, access: Access, allowed_origins: Vec<HeaderValue>) -> Router {
    let routes = Router::new()
        .route("/v1/indicators", get(indicators::indicators))
        .route("/v1/map", get(map::map))
        .route("/v1/timeline", get(timeline::timeline))
        .route("/v1/territories/{id}", get(profile::profile))
        .route("/v1/territories/{id}/ranks", get(ranks::ranks))
        .route(
            "/v1/territories/{id}/government",
            get(government::government),
        )
        .route(
            "/v1/territories/{id}/parliament",
            get(parliament::parliament),
        )
        .route("/v1/territories/{id}/laws", get(laws::laws))
        .route("/v1/chambers/{chamber}/texts/{code}", get(laws::text))
        .route("/v1/territories/{id}/emblems", get(emblems::emblems))
        .route("/v1/links/{kind}/{key}", get(links::links))
        .route("/v1/ballots/{id}", get(parliament::ballot))
        .route("/v1/people/{scheme}/{code}/votes", get(parliament::votes))
        .route(
            "/v1/people/{scheme}/{code}/declaration",
            get(parliament::declaration),
        )
        .route("/v1/people/{scheme}/{code}/career", get(career::career))
        .route(
            "/v1/chambers/{chamber}/sittings/{sitting}/report",
            get(parliament::report),
        )
        .route("/v1/chambers", get(parliament::chambers))
        .route("/v1/network", get(network::network))
        .route("/v1/race", get(race::race))
        .route("/v1/topics", get(topics::topics))
        .route("/v1/progress", get(progress::progress))
        .route("/v1/territories/{id}/progress", get(progress::of_territory))
        .route("/v1/front", get(front::front))
        .route("/v1/companies", get(companies::companies))
        .route("/v1/companies/{id}", get(companies::company))
        .route("/v1/institutions", get(companies::institutions))
        .route("/v1/institutions/{id}", get(companies::institution))
        .route("/v1/events", get(events::of_day))
        .route("/v1/territories/{id}/events", get(events::of_territory))
        .route("/v1/conflict-zones", get(events::conflict_zones))
        .route("/v1/heritage", get(heritage::sites))
        .route("/v1/heritage/{id}", get(heritage::site))
        .route("/v1/infrastructure-kinds", get(infrastructures::kinds))
        .route("/v1/infrastructures", get(infrastructures::infrastructures))
        .route(
            "/v1/infrastructures/{record}/figures",
            get(infrastructures::traffic),
        )
        .route("/v1/elections", get(elections::elections))
        .route("/v1/elections/{code}/map", get(elections::map))
        .route(
            "/v1/elections/{code}/territories/{id}",
            get(elections::result),
        )
        .route(
            "/v1/territories/{id}/elections",
            get(elections::of_territory),
        )
        .route("/v1/works", get(works::places))
        .route("/v1/works/places/{id}", get(works::of_place));
    let public = Router::new().route("/v1/openapi.json", get(async || Json(ApiDoc::openapi())));
    bridge.serve(routes, public, access, allowed_origins)
}
