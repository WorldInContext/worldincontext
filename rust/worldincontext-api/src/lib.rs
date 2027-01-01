//! The read API of WorldInContext: a map on a date, and what can be opened on it.

mod coverage;
mod culture;
mod economy;
mod facts;
mod freshness;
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
mod search;
mod sources;
mod timeline;
mod topics;

use axum::http::HeaderValue;
use axum::middleware::from_fn_with_state;
use axum::routing::get;
use axum::{Json, Router};
use rust_django_bridge::{Access, Bridge, Memory, remembered};
use serde::Serialize;
use utoipa::openapi::security::{HttpAuthScheme, HttpBuilder, SecurityScheme};
use utoipa::{Modify, OpenApi, ToSchema};

use culture::{creations, front, heritage, people};
use economy::{companies, works};
use geography::{emblems, item};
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
                       has no `/v1/auth` routes.\n\n\
                       Besides the errors of each route, a body that is not the JSON expected gives \
                       `invalid_body` (400, 413, 415 or 422), and any route can answer 500 or 503 \
                       when the server fails or is busy. An account has 4 requests answered at \
                       once: the others wait, and get `too_many_requests` (429, with \
                       `Retry-After`) after 10 seconds."
    ),
    paths(
        login, refresh, logout, options, sign_up, change_password, authorize, login_with, ask_link, use_link, reset_password, add_email, verify_email, second_factor, second_factor_login, set_up_second_factor, activate_second_factor, deactivate_second_factor, renew_recovery_codes, preferences, save_preferences, indicators::indicators, map::map, race::race, profile::profile, ranks::ranks, government::government, emblems::emblems, item::item, links::links, timeline::timeline,
        parliament::parliament, laws::laws, laws::text, parliament::ballot, parliament::votes, parliament::chambers, parliament::declaration, career::person, career::career, parliament::report,
        network::network, front::front,
        heritage::sites, heritage::site,
        people::people, people::person, creations::creations, creations::creation,
        works::places, works::of_place, elections::elections, elections::map, elections::result, elections::of_territory, companies::companies, companies::company, companies::institutions, companies::institution,
        events::of_day, events::of_territory, events::conflict_zones,
        infrastructures::kinds, infrastructures::infrastructures, infrastructures::traffic,
        progress::progress, progress::of_territory, freshness::freshness, topics::topics, search::search, run_query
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
#[allow(dead_code)] // describes rust_django_bridge::ErrorBody, which does not depend on OpenAPI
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
        (status = 202, body = Challenge, description = "The account also asks for a code: send \
            it to `/v1/auth/second-factor/login`"),
        (status = 401, body = ErrorBody, description = "`invalid_credentials`, whatever the reason"),
        (status = 403, body = ErrorBody, description = "`second_factor_unsupported`: only Django \
            can check it"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    )
)]
#[allow(dead_code)] // served by rust-django-auth, like all the routes of /v1/auth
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

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SignInOptions {
    /// Whether anyone can create an account.
    sign_up: bool,
    /// Whether links can be sent by e-mail.
    emails: bool,
    /// The other services that can sign a user in, as configured in the back office.
    providers: Vec<SignInProvider>,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SignInProvider {
    #[schema(example = "google")]
    id: String,
    #[schema(example = "Google")]
    name: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct PasswordChange {
    current_password: String,
    new_password: String,
}

/// `state`, `nonce` and the verifier of `code_challenge` are random. Keep them on the device
/// until the user comes back, and use them once.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Departure {
    /// Where the user comes back, with `code` and `state`. The service must know this address.
    #[schema(example = "http://localhost:8090/")]
    redirect_uri: String,
    /// Check that it is the same when the user comes back.
    state: String,
    nonce: String,
    /// SHA-256 of the verifier, in base64url without padding.
    code_challenge: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Destination {
    url: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Return {
    redirect_uri: String,
    nonce: String,
    code: String,
    code_verifier: String,
}

/// How a user can sign in, besides with a password.
#[utoipa::path(get, path = "/v1/auth/options", responses((status = 200, body = SignInOptions)))]
#[allow(dead_code)]
fn options() {}

/// Create an account and sign in.
#[utoipa::path(
    post,
    path = "/v1/auth/signup",
    request_body = Credentials,
    responses(
        (status = 200, body = Tokens),
        (status = 404, body = ErrorBody, description = "Accounts cannot be created here"),
        (status = 409, body = ErrorBody, description = "`username_taken`"),
        (status = 422, body = ErrorBody, description = "`invalid_username` or `weak_password`"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    )
)]
#[allow(dead_code)]
fn sign_up() {}

/// Change the password of the user. All the sessions end: the answer is a new one.
#[utoipa::path(
    post,
    path = "/v1/auth/password",
    request_body = PasswordChange,
    responses(
        (status = 200, body = Tokens),
        (status = 401, body = ErrorBody, description = "`unauthenticated`, or \
            `invalid_credentials` if the current password is wrong"),
        (status = 409, body = ErrorBody, description = "`no_password`: the account only signs in \
            with another service"),
        (status = 422, body = ErrorBody, description = "`weak_password`"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn change_password() {}

/// The page to open so that the user signs in with another service.
#[utoipa::path(
    post,
    path = "/v1/auth/providers/{id}/authorize",
    params(("id" = String, Path, example = "google")),
    request_body = Departure,
    responses(
        (status = 200, body = Destination),
        (status = 404, body = ErrorBody),
        (status = 502, body = ErrorBody, description = "`provider_failed`: it is badly configured"),
        (status = 503, body = ErrorBody, description = "`provider_unavailable`"),
    )
)]
#[allow(dead_code)]
fn authorize() {}

/// Sign in with the code that the service gave to the user. If accounts can be created here, a
/// new user gets one.
#[utoipa::path(
    post,
    path = "/v1/auth/providers/{id}/login",
    params(("id" = String, Path, example = "google")),
    request_body = Return,
    responses(
        (status = 200, body = Tokens),
        (status = 202, body = Challenge, description = "The account also asks for a code: send \
            it to `/v1/auth/second-factor/login`"),
        (status = 401, body = ErrorBody, description = "`invalid_code`: start again"),
        (status = 403, body = ErrorBody, description = "`no_account` or \
            `second_factor_unsupported`"),
        (status = 404, body = ErrorBody),
        (status = 409, body = ErrorBody, description = "`email_taken`: by another account"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
        (status = 502, body = ErrorBody, description = "`provider_failed`: it is badly configured"),
        (status = 503, body = ErrorBody, description = "`provider_unavailable`"),
    )
)]
#[allow(dead_code)]
fn login_with() {}

#[derive(Serialize, ToSchema)]
#[serde(rename_all = "snake_case")]
#[allow(dead_code)]
enum LinkKind {
    SignIn,
    ResetPassword,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct WantedLink {
    kind: LinkKind,
    #[schema(example = "ada@example.org")]
    email: String,
}

/// What comes after `#sign_in=`, `#reset_password=` or `#verify_email=` in the link.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct LinkToken {
    token: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct ForgottenPassword {
    token: String,
    new_password: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct NewEmail {
    #[schema(example = "ada@example.org")]
    email: String,
    current_password: String,
}

/// Send a link by e-mail, which works once, for 15 minutes.
///
/// The answer does not tell whether an account has this address. If accounts can be created here,
/// a link to sign in also creates one.
#[utoipa::path(
    post,
    path = "/v1/auth/email-links",
    request_body = WantedLink,
    responses(
        (status = 202, description = "The link is sent if it can be of any use"),
        (status = 404, body = ErrorBody, description = "This server sends no e-mail"),
        (status = 422, body = ErrorBody, description = "`invalid_email`"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
        (status = 503, body = ErrorBody, description = "`emails_unavailable`"),
    )
)]
#[allow(dead_code)]
fn ask_link() {}

/// Sign in with a link. Wait for the user to confirm: some mailboxes open the links by themselves.
#[utoipa::path(
    post,
    path = "/v1/auth/email-links/login",
    request_body = LinkToken,
    responses(
        (status = 200, body = Tokens),
        (status = 202, body = Challenge, description = "The account also asks for a code: send \
            it to `/v1/auth/second-factor/login`"),
        (status = 403, body = ErrorBody, description = "`second_factor_unsupported`: only Django \
            can check it"),
        (status = 404, body = ErrorBody, description = "This server sends no e-mail"),
        (status = 409, body = ErrorBody, description = "`email_taken`: by several accounts"),
        (status = 410, body = ErrorBody, description = "`invalid_link`: ask for another one"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    )
)]
#[allow(dead_code)]
fn use_link() {}

/// Replace a forgotten password. All the sessions end: the answer is a new one.
#[utoipa::path(
    post,
    path = "/v1/auth/email-links/password",
    request_body = ForgottenPassword,
    responses(
        (status = 200, body = Tokens),
        (status = 202, body = Challenge, description = "The account also asks for a code: send \
            it to `/v1/auth/second-factor/login`"),
        (status = 403, body = ErrorBody, description = "`second_factor_unsupported`: only Django \
            can check it"),
        (status = 404, body = ErrorBody, description = "This server sends no e-mail"),
        (status = 410, body = ErrorBody, description = "`invalid_link`: ask for another one"),
        (status = 422, body = ErrorBody, description = "`weak_password`: the link still works"),
    )
)]
#[allow(dead_code)]
fn reset_password() {}

/// Send a link to an address that the user wants to add to the account.
#[utoipa::path(
    post,
    path = "/v1/auth/email",
    request_body = NewEmail,
    responses(
        (status = 202, description = "The link is sent, unless an account already has this address"),
        (status = 401, body = ErrorBody, description = "`unauthenticated`, or \
            `invalid_credentials` if the current password is wrong"),
        (status = 404, body = ErrorBody, description = "This server sends no e-mail"),
        (status = 409, body = ErrorBody, description = "`no_password`: choose one first, with a \
            link to reset it"),
        (status = 422, body = ErrorBody, description = "`invalid_email`"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
        (status = 503, body = ErrorBody, description = "`emails_unavailable`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn add_email() {}

/// Add the address that received the link to the account that asked for it.
#[utoipa::path(
    post,
    path = "/v1/auth/email/verify",
    request_body = LinkToken,
    responses(
        (status = 204, description = "The address can now sign in and replace a password"),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 403, body = ErrorBody, description = "`other_account`"),
        (status = 404, body = ErrorBody, description = "This server sends no e-mail"),
        (status = 409, body = ErrorBody, description = "`email_taken`: by another account"),
        (status = 410, body = ErrorBody, description = "`invalid_link`: ask for another one"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn verify_email() {}

/// The account was recognised, but also asks for a code.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Challenge {
    second_factor_token: String,
    /// In seconds.
    #[schema(example = 600)]
    expires_in: u64,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct ChallengeAnswer {
    second_factor_token: String,
    /// Of the application, or one of the recovery codes.
    #[schema(example = "123456")]
    code: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SecondFactor {
    enabled: bool,
    recovery_codes_left: u32,
    /// Whether activating it asks for the password.
    has_password: bool,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SecondFactorSetup {
    /// To type in the application, if the QR code cannot be used.
    secret: String,
    /// To show as a QR code.
    #[schema(example = "otpauth://totp/WorldInContext:ada?secret=…&issuer=WorldInContext")]
    url: String,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SecondFactorActivation {
    /// The one given by `setup`.
    secret: String,
    /// What the application shows, which proves that it has read the secret.
    code: String,
    /// Needed if the account has a password.
    current_password: Option<String>,
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct SecondFactorCode {
    /// Of the application, or one of the recovery codes.
    code: String,
}

/// They are only shown once. Each one replaces the application one time.
#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct RecoveryCodes {
    recovery_codes: Vec<String>,
}

/// Whether the account asks for a code after the password.
#[utoipa::path(
    get,
    path = "/v1/auth/second-factor",
    responses(
        (status = 200, body = SecondFactor),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = ErrorBody, description = "This server cannot check these codes"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn second_factor() {}

/// End a sign-in that waits for a code.
#[utoipa::path(
    post,
    path = "/v1/auth/second-factor/login",
    request_body = ChallengeAnswer,
    responses(
        (status = 200, body = Tokens),
        (status = 410, body = ErrorBody, description = "`invalid_challenge`: sign in again"),
        (status = 422, body = ErrorBody, description = "`wrong_code`, or used already"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    )
)]
#[allow(dead_code)]
fn second_factor_login() {}

/// A new secret for an application such as Google Authenticator. Nothing changes yet.
#[utoipa::path(
    post,
    path = "/v1/auth/second-factor/setup",
    responses(
        (status = 200, body = SecondFactorSetup),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = ErrorBody, description = "This server cannot check these codes"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn set_up_second_factor() {}

/// Ask for a code at each sign-in from now on. The other sessions of the account end.
#[utoipa::path(
    post,
    path = "/v1/auth/second-factor/activate",
    request_body = SecondFactorActivation,
    responses(
        (status = 200, body = RecoveryCodes),
        (status = 401, body = ErrorBody, description = "`unauthenticated`, or \
            `invalid_credentials` if the current password is wrong"),
        (status = 403, body = ErrorBody, description = "`sign_in_again`: an account without a \
            password must have signed in less than 10 minutes ago"),
        (status = 409, body = ErrorBody, description = "`second_factor_enabled`"),
        (status = 422, body = ErrorBody, description = "`wrong_code` or `invalid_secret`"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn activate_second_factor() {}

/// Stop asking for a code.
#[utoipa::path(
    post,
    path = "/v1/auth/second-factor/deactivate",
    request_body = SecondFactorCode,
    responses(
        (status = 204, description = "The password is enough again"),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 422, body = ErrorBody, description = "`wrong_code`, or used already"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn deactivate_second_factor() {}

/// New recovery codes. The previous ones stop working.
#[utoipa::path(
    post,
    path = "/v1/auth/second-factor/recovery-codes",
    request_body = SecondFactorCode,
    responses(
        (status = 200, body = RecoveryCodes),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 422, body = ErrorBody, description = "`wrong_code`, or used already"),
        (status = 429, body = ErrorBody, description = "`too_many_attempts`: see `Retry-After`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn renew_recovery_codes() {}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct Preferences {
    /// Null as long as the user has not chosen anything: use the default values.
    #[schema(value_type = Option<Object>)]
    appearance: (),
}

#[derive(Serialize, ToSchema)]
#[allow(dead_code)]
struct NewPreferences {
    /// Kept as it is: only the application knows what it means.
    #[schema(value_type = Object, example = json!({"theme": "atlas", "mode": "dark", "radius": 8}))]
    appearance: (),
}

/// What the user chose in the application.
#[utoipa::path(
    get,
    path = "/v1/auth/preferences",
    responses(
        (status = 200, body = Preferences),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn preferences() {}

/// Replace what the user chose in the application.
#[utoipa::path(
    post,
    path = "/v1/auth/preferences",
    request_body = NewPreferences,
    responses(
        (status = 204, description = "Saved"),
        (status = 401, body = ErrorBody, description = "`unauthenticated`"),
        (status = 422, body = ErrorBody, description = "`invalid_appearance`: a text holds a \
            null character"),
    ),
    security(("bearer" = []))
)]
#[allow(dead_code)]
fn save_preferences() {}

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
/// (`key`, `name`, `description`), and `translations`, what to show in a `language` (`en`) instead
/// of the French texts of the other answers (`text`, `translation`).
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
#[allow(dead_code)] // served by rust-django-bridge
fn run_query() {}

/// For the maps that are kept. One of the whole world takes a few megabytes.
const MEMORY: usize = 64 * 1024 * 1024;

/// The whole API. Its contract is public; the rest follows `access`.
pub fn app(bridge: Bridge, access: Access, allowed_origins: Vec<HeaderValue>) -> Router {
    let kept = from_fn_with_state(Memory::new(&bridge, MEMORY), remembered);
    let routes = Router::new()
        .route("/v1/indicators", get(indicators::indicators))
        .route("/v1/map", get(map::map).layer(kept))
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
        .route("/v1/territories/{id}/wikidata", get(item::item))
        .route("/v1/links/{kind}/{key}", get(links::links))
        .route("/v1/ballots/{id}", get(parliament::ballot))
        .route("/v1/people/{scheme}/{code}/votes", get(parliament::votes))
        .route(
            "/v1/people/{scheme}/{code}/declaration",
            get(parliament::declaration),
        )
        .route("/v1/people/{scheme}/{code}", get(career::person))
        .route("/v1/people/{scheme}/{code}/career", get(career::career))
        .route(
            "/v1/chambers/{chamber}/sittings/{sitting}/report",
            get(parliament::report),
        )
        .route("/v1/chambers", get(parliament::chambers))
        .route("/v1/network", get(network::network))
        .route("/v1/race", get(race::race))
        .route("/v1/topics", get(topics::topics))
        .route("/v1/search", get(search::search))
        .route("/v1/progress", get(progress::progress))
        .route("/v1/freshness", get(freshness::freshness))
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
        .route("/v1/biographies", get(people::people))
        .route("/v1/biographies/{code}", get(people::person))
        .route("/v1/creations", get(creations::creations))
        .route("/v1/creations/{code}", get(creations::creation))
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
