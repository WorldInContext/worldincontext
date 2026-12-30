//! Signs in with the services configured in django-allauth, such as Google.
//!
//! Django is never called: the applications, the accounts linked to them and the verified
//! addresses are read in the tables of allauth. The client sends the user to the service and
//! brings back a code, that only this server can exchange, with the secret of the application.

use std::collections::HashMap;
use std::net::IpAddr;
use std::sync::{Mutex, PoisonError};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use axum::extract::State;
use axum::http::{Extensions, HeaderMap, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use base64::Engine;
use base64::engine::general_purpose::URL_SAFE_NO_PAD;
use django_rust_bridge::{ApiError, ApiJson, ApiPath, quote};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use sqlx::{AssertSqlSafe, FromRow};
use url::Url;

use crate::accounts::Accounts;
use crate::session::{Account, Auth, Tokens, account_columns, digest, failed, secret};
use crate::sign_up::Newcomer;

/// How long the addresses published by a service are kept.
const ADDRESSES_LIFETIME: Duration = Duration::from_secs(3600);
/// Accepted difference between two clocks, in seconds.
const LEEWAY: u64 = 60;

#[derive(Debug)]
pub(crate) struct Social {
    http: reqwest::Client,
    addresses: Mutex<HashMap<String, (Addresses, Instant)>>,
    apps: String,
    linked: String,
    by_email: String,
}

/// An application, as entered in the admin of Django.
#[derive(FromRow)]
struct App {
    id: String,
    provider: String,
    name: String,
    client_id: String,
    secret: String,
    server_url: Option<String>,
    token_auth_method: Option<String>,
    uid_field: Option<String>,
    email_authentication: bool,
}

/// What a service says of itself: <https://openid.net/specs/openid-connect-discovery-1_0.html>.
#[derive(Clone, Debug, Deserialize)]
struct Addresses {
    issuer: String,
    authorization_endpoint: Url,
    token_endpoint: Url,
    #[serde(default)]
    token_endpoint_auth_methods_supported: Vec<String>,
}

#[derive(Serialize)]
struct Provider {
    id: String,
    name: String,
}

#[derive(Serialize)]
struct Options {
    /// Whether anyone can create an account.
    sign_up: bool,
    providers: Vec<Provider>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Departure {
    redirect_uri: String,
    state: String,
    nonce: String,
    code_challenge: String,
}

#[derive(Serialize)]
struct Destination {
    url: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Return {
    redirect_uri: String,
    nonce: String,
    code: String,
    code_verifier: String,
}

#[derive(Deserialize)]
struct Exchanged {
    id_token: String,
}

#[derive(Deserialize)]
struct Refusal {
    error: String,
}

#[derive(Deserialize)]
struct Claims {
    iss: String,
    aud: Audience,
    azp: Option<String>,
    exp: f64,
    nonce: Option<String>,
    email: Option<String>,
    #[serde(default)]
    email_verified: serde_json::Value,
    #[serde(flatten)]
    others: HashMap<String, serde_json::Value>,
}

#[derive(Deserialize)]
#[serde(untagged)]
enum Audience {
    One(String),
    Several(Vec<String>),
}

impl Social {
    /// None if the Django project does not use the social accounts of allauth.
    pub fn new(names: &Accounts) -> Result<Option<Self>, reqwest::Error> {
        let Some(tables) = &names.social else {
            return Ok(None);
        };
        // Only the first call matters; an application may have made its own choice before. sqlx uses
        // the same provider. It is deprecated for not resisting quantum computers: change both
        // together, since the other one is written in C and more difficult to compile.
        #[allow(deprecated)]
        let _ = rustls::crypto::ring::default_provider().install_default();
        let http = reqwest::Client::builder()
            .timeout(Duration::from_secs(10))
            // The secret must not follow a redirection.
            .redirect(reqwest::redirect::Policy::none())
            .build()?;
        let app = quote(&tables.app_table);
        let account = quote(&tables.account_table);
        let email = quote(&tables.email_table);
        let user = quote(&names.user_table);
        let id = quote(&names.user_columns.id);
        let columns = account_columns(names);
        Ok(Some(Self {
            http,
            addresses: Mutex::default(),
            // allauth writes the same id in the accounts that come from the application.
            apps: format!(
                "SELECT DISTINCT ON (id) * FROM (
                     SELECT coalesce(nullif(provider_id, ''), provider) AS id, provider, name,
                         client_id, secret, settings->>'server_url' AS server_url,
                         settings->>'token_auth_method' AS token_auth_method,
                         settings->>'uid_field' AS uid_field,
                         settings->'email_authentication' IS NOT DISTINCT FROM 'true'::jsonb
                             AS email_authentication,
                         {app}.id AS row
                     FROM {app}
                     WHERE client_id <> ''
                         AND settings->'hidden' IS DISTINCT FROM 'true'::jsonb
                         AND (provider = 'google' OR provider = 'openid_connect'
                              AND settings->>'server_url' IS NOT NULL)
                 ) AS app ORDER BY id, row"
            ),
            linked: format!(
                "SELECT {columns} FROM {user} AS u JOIN {account} AS a ON a.user_id = u.{id}
                 WHERE a.provider = $1 AND a.uid = $2"
            ),
            by_email: format!(
                "SELECT {columns} FROM {user} AS u JOIN {email} AS e ON e.user_id = u.{id}
                 WHERE e.verified AND e.email = $1 LIMIT 2"
            ),
        }))
    }

    async fn addresses(&self, app: &App) -> Result<Addresses, ApiError> {
        let url = app.discovery_url();
        let known = {
            let addresses = self
                .addresses
                .lock()
                .unwrap_or_else(PoisonError::into_inner);
            addresses.get(&url).cloned()
        };
        if let Some((addresses, since)) = known
            && since.elapsed() < ADDRESSES_LIFETIME
        {
            return Ok(addresses);
        }
        let parsed = Url::parse(&url).map_err(|error| app.unusable(&error))?;
        if !is_private(&parsed) {
            return Err(app.unusable(&"its server_url must use https"));
        }
        let response = self.http.get(parsed).send().await;
        let response = response.and_then(reqwest::Response::error_for_status);
        let addresses: Addresses = match response {
            Ok(response) => read(response).await.map_err(|error| app.unusable(&error))?,
            Err(error) => return Err(app.unreachable(&error)),
        };
        if !is_private(&addresses.authorization_endpoint) || !is_private(&addresses.token_endpoint)
        {
            return Err(app.unusable(&"it gives an address without https"));
        }
        self.addresses
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .insert(url, (addresses.clone(), Instant::now()));
        Ok(addresses)
    }

    /// What the service says of the user, in exchange for the code.
    async fn identify(&self, app: &App, back: &Return) -> Result<Claims, ApiError> {
        let addresses = self.addresses(app).await?;
        let mut form = vec![
            ("grant_type", "authorization_code"),
            ("code", &back.code),
            ("redirect_uri", &back.redirect_uri),
            ("code_verifier", &back.code_verifier),
        ];
        let mut request = self.http.post(addresses.token_endpoint.clone());
        if app.sends_secret_in_body(&addresses) {
            form.push(("client_id", &app.client_id));
            form.push(("client_secret", &app.secret));
        } else {
            // Encoded before the header is made, says RFC 6749, 2.3.1.
            let encode = |text: &str| -> String {
                Url::parse_with_params("x:", [("", text)])
                    .ok()
                    .and_then(|url| Some(url.query()?.trim_start_matches('=').to_owned()))
                    .unwrap_or_default()
            };
            request = request.basic_auth(encode(&app.client_id), Some(encode(&app.secret)));
        }
        let response = request.form(&form).send().await;
        let response = response.map_err(|error| app.unreachable(&error))?;
        let status = response.status();
        if status.is_server_error() {
            return Err(app.unreachable(&status));
        }
        if !status.is_success() {
            let refusal = read::<Refusal>(response).await.map(|body| body.error);
            let refusal = refusal.unwrap_or_else(|_| status.to_string());
            return Err(if refusal == "invalid_grant" {
                invalid_code()
            } else {
                app.unusable(&format!("it refused this server: {refusal:?}"))
            });
        }
        let answer: Exchanged = read(response).await.map_err(|error| app.unusable(&error))?;
        let claims = decode(&answer.id_token).ok_or_else(|| app.unusable(&"unreadable token"))?;
        let now = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default();
        claims
            .check(
                &addresses.issuer,
                &app.client_id,
                &back.nonce,
                now.as_secs(),
            )
            .map_err(|reason| {
                tracing::warn!(provider = app.id, reason, "token refused");
                invalid_code()
            })?;
        Ok(claims)
    }
}

impl App {
    fn discovery_url(&self) -> String {
        let server = match (&*self.provider, &self.server_url) {
            ("google", _) | (_, None) => "https://accounts.google.com",
            (_, Some(url)) => url.trim_end_matches('/'),
        };
        if server.contains("/.well-known/") {
            server.into()
        } else {
            format!("{server}/.well-known/openid-configuration")
        }
    }

    fn sends_secret_in_body(&self, addresses: &Addresses) -> bool {
        match self.token_auth_method.as_deref() {
            Some(method) => method == "client_secret_post",
            None => addresses
                .token_endpoint_auth_methods_supported
                .iter()
                .any(|method| method == "client_secret_post"),
        }
    }

    /// Someone must correct the application, here or at the service.
    fn unusable(&self, reason: &dyn std::fmt::Display) -> ApiError {
        tracing::error!(provider = self.id, %reason, "this service cannot be used");
        ApiError::new(
            StatusCode::BAD_GATEWAY,
            "provider_failed",
            "This service cannot be used to sign in.",
        )
    }

    fn unreachable(&self, reason: &dyn std::fmt::Display) -> ApiError {
        tracing::error!(provider = self.id, %reason, "this service does not answer");
        ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "provider_unavailable",
            "This service does not answer. Try again later.",
        )
    }
}

impl Claims {
    /// The signature is not checked: the token was not given by the client, but by the service
    /// itself over TLS, which OpenID Connect accepts instead (Core 1.0, 3.1.3.7, item 6).
    fn check(
        &self,
        issuer: &str,
        client_id: &str,
        nonce: &str,
        now: u64,
    ) -> Result<(), &'static str> {
        let meant_for_us = match &self.aud {
            Audience::One(audience) => audience == client_id,
            Audience::Several(audiences) => {
                audiences.iter().any(|audience| audience == client_id)
                    && (audiences.len() == 1 || self.azp.is_some())
            }
        };
        if self.iss != issuer {
            Err("another issuer")
        } else if !meant_for_us || self.azp.as_ref().is_some_and(|azp| azp != client_id) {
            Err("another application")
        } else if self.exp + (LEEWAY as f64) < now as f64 {
            Err("expired")
        } else if self.nonce.as_deref() != Some(nonce) {
            Err("another sign-in")
        } else {
            Ok(())
        }
    }

    fn uid(&self, field: &str) -> Option<String> {
        match self.others.get(field)? {
            serde_json::Value::String(text) if !text.is_empty() => Some(text.clone()),
            serde_json::Value::Number(number) => Some(number.to_string()),
            _ => None,
        }
    }

    fn verified_email(&self) -> Option<String> {
        let verified = self.email_verified == true || self.email_verified == "true";
        // allauth keeps the addresses in lower case.
        let email = self.email.as_ref().filter(|_| verified)?;
        Some(email.to_ascii_lowercase()).filter(|email| !email.contains('\0'))
    }
}

fn decode(token: &str) -> Option<Claims> {
    let claims = token.split('.').nth(1)?;
    serde_json::from_slice(&URL_SAFE_NO_PAD.decode(claims).ok()?).ok()
}

async fn read<T: DeserializeOwned>(response: reqwest::Response) -> Result<T, reqwest::Error> {
    response.json().await
}

/// Encrypted, or inside this machine for development.
fn is_private(url: &Url) -> bool {
    let local = matches!(url.host_str(), Some("localhost" | "127.0.0.1" | "[::1]"));
    url.scheme() == "https" || url.scheme() == "http" && local
}

fn invalid_code() -> ApiError {
    ApiError::new(
        StatusCode::UNAUTHORIZED,
        "invalid_code",
        "This code does not work, or no longer. Start again.",
    )
}

impl Auth {
    async fn apps(&self) -> Result<Vec<App>, ApiError> {
        let Some(social) = self.social() else {
            return Ok(vec![]);
        };
        sqlx::query_as(AssertSqlSafe(social.apps.as_str()))
            .fetch_all(self.pool())
            .await
            .map_err(failed)
    }

    async fn social_app(&self, id: &str) -> Result<(&Social, App), ApiError> {
        let app = self.apps().await?.into_iter().find(|app| app.id == id);
        self.social().zip(app).ok_or_else(ApiError::not_found)
    }

    async fn sign_in_with(
        &self,
        provider: &str,
        back: Return,
        client: IpAddr,
    ) -> Result<Tokens, ApiError> {
        let (social, app) = self.social_app(provider).await?;
        // Each code is new: only the limit of the address counts.
        let attempt = digest(&back.code);
        self.count_attempt(client, &attempt)?;
        let claims = social.identify(&app, &back).await?;
        let uid = claims
            .uid(app.uid_field.as_deref().unwrap_or("sub"))
            .ok_or_else(|| app.unusable(&"its token does not identify the user"))?;
        let mut account = self.find_account(social, &app, &uid, &claims).await?;
        if let (None, Some(sign_up)) = (&account, self.sign_up_rules()) {
            let newcomer = Newcomer {
                provider: &app.id,
                uid: &uid,
                email: claims.verified_email(),
            };
            account = Some(self.welcome(sign_up, newcomer, client).await?);
        }
        let Some(account) = account.filter(|account| account.is_active) else {
            tracing::warn!(%client, provider, "no active account for this user");
            return Err(ApiError::new(
                StatusCode::FORBIDDEN,
                "no_account",
                "No account here is linked to this user.",
            ));
        };
        self.forgive_attempt(client, &attempt);
        self.open_session(account, client).await
    }

    /// The account linked to this user or, if the application allows it, the one that has the
    /// same verified address.
    async fn find_account(
        &self,
        social: &Social,
        app: &App,
        uid: &str,
        claims: &Claims,
    ) -> Result<Option<Account>, ApiError> {
        let linked = sqlx::query_as(AssertSqlSafe(social.linked.as_str()))
            .bind(&app.id)
            .bind(uid)
            .fetch_optional(self.pool())
            .await
            .map_err(failed)?;
        let email = claims.verified_email().filter(|_| app.email_authentication);
        let (None, Some(email)) = (&linked, email) else {
            return Ok(linked);
        };
        let mut accounts: Vec<Account> = sqlx::query_as(AssertSqlSafe(social.by_email.as_str()))
            .bind(email)
            .fetch_all(self.pool())
            .await
            .map_err(failed)?;
        // Never choose between two accounts.
        Ok(accounts.pop().filter(|_| accounts.is_empty()))
    }
}

pub(crate) fn routes() -> Router<Auth> {
    Router::<Auth>::new()
        .route("/v1/auth/options", get(options))
        .route("/v1/auth/providers/{id}/authorize", post(authorize))
        .route("/v1/auth/providers/{id}/login", post(login))
}

/// How a user can sign in, besides with a password.
async fn options(State(auth): State<Auth>) -> Result<Json<Options>, ApiError> {
    let apps = auth.apps().await?.into_iter();
    let mut providers: Vec<_> = apps
        .map(|App { id, name, .. }| Provider { id, name })
        .collect();
    providers.sort_by(|a, b| a.name.cmp(&b.name));
    Ok(Json(Options {
        sign_up: auth.sign_up_rules().is_some(),
        providers,
    }))
}

/// The page of the service to open.
async fn authorize(
    State(auth): State<Auth>,
    ApiPath(id): ApiPath<String>,
    ApiJson(departure): ApiJson<Departure>,
) -> Result<Response, ApiError> {
    let (social, app) = auth.social_app(&id).await?;
    let mut url = social.addresses(&app).await?.authorization_endpoint;
    url.query_pairs_mut()
        .append_pair("response_type", "code")
        .append_pair("client_id", &app.client_id)
        .append_pair("scope", "openid email")
        .append_pair("redirect_uri", &departure.redirect_uri)
        .append_pair("state", &departure.state)
        .append_pair("nonce", &departure.nonce)
        .append_pair("code_challenge", &departure.code_challenge)
        .append_pair("code_challenge_method", "S256");
    let destination = Destination { url: url.into() };
    Ok(([(header::CACHE_CONTROL, "no-store")], Json(destination)).into_response())
}

async fn login(
    State(auth): State<Auth>,
    ApiPath(id): ApiPath<String>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(back): ApiJson<Return>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.sign_in_with(&id, back, client).await.map(secret)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{Value, json};

    /// The normal claims, with a few changes.
    fn check(changes: Value) -> Result<(), &'static str> {
        let mut claims = json!({"iss": "https://id.example", "aud": "app", "exp": 1000,
                                "nonce": "n", "sub": "7"});
        for (key, value) in changes.as_object().unwrap() {
            claims[key] = value.clone();
        }
        let token = format!("e30.{}.", URL_SAFE_NO_PAD.encode(claims.to_string()));
        let claims = decode(&token).unwrap();
        assert_eq!(claims.uid("sub").unwrap(), "7");
        claims.check("https://id.example", "app", "n", 1010)
    }

    #[test]
    fn a_token_must_be_for_this_sign_in() {
        assert_eq!(check(json!({})), Ok(()));
        assert_eq!(check(json!({"aud": ["app"]})), Ok(()));
        assert_eq!(check(json!({"aud": ["app", "b"], "azp": "app"})), Ok(()));
        for (changes, reason) in [
            (json!({"iss": "https://other.example"}), "another issuer"),
            (json!({"aud": "other"}), "another application"),
            (json!({"aud": []}), "another application"),
            (json!({"aud": ["app", "other"]}), "another application"),
            (json!({"azp": "other"}), "another application"),
            (json!({"exp": 900}), "expired"),
            (json!({"nonce": "other"}), "another sign-in"),
            (json!({"nonce": null}), "another sign-in"),
        ] {
            assert_eq!(check(changes.clone()), Err(reason), "{changes}");
        }
    }

    #[test]
    fn only_a_verified_address_counts() {
        let email = |verified: Value| {
            let claims = json!({"iss": "", "aud": "", "exp": 0, "email": "Ada@Example.org",
                                "email_verified": verified});
            serde_json::from_value::<Claims>(claims)
                .unwrap()
                .verified_email()
        };
        assert_eq!(email(json!(true)).unwrap(), "ada@example.org");
        assert_eq!(email(json!("true")).unwrap(), "ada@example.org");
        for verified in [json!(false), json!("false"), json!(null), json!(1)] {
            assert_eq!(email(verified), None);
        }
    }

    #[test]
    fn secrets_only_travel_encrypted() {
        for (url, expected) in [
            ("https://accounts.google.com/x", true),
            ("http://127.0.0.1:9000/", true),
            ("http://localhost.example.org/", false),
            ("http://id.example/", false),
            ("ftp://localhost/", false),
        ] {
            assert_eq!(is_private(&Url::parse(url).unwrap()), expected, "{url}");
        }
    }
}
