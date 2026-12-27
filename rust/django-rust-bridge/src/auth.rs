//! Signs in the accounts of Django, and recognises them afterwards.
//!
//! Tokens are random and only their hashes are stored, in a table that Django creates. Each
//! request looks its token up: signing out, deactivating an account or changing its password
//! takes effect at once, and there is no signing key to protect.

use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::path::Path;
use std::str::FromStr;
use std::sync::Arc;
use std::time::{Duration, Instant};

use axum::extract::{ConnectInfo, DefaultBodyLimit, Request, State};
use axum::http::{Extensions, HeaderMap, HeaderName, StatusCode, header};
use axum::middleware::Next;
use axum::response::{IntoResponse, Response};
use axum::routing::post;
use axum::{Json, Router};
use rust_query_engine::Error;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sqlx::{AssertSqlSafe, FromRow};
use tokio::sync::Semaphore;
use unicode_normalization::UnicodeNormalization;

use crate::http::ApiJson;
use crate::limiter::Limiter;
use crate::manifest::quote;
use crate::{ApiError, Bridge, Manifest, StartError, password};

/// Who can use the API.
#[derive(Clone, Debug)]
pub enum Access {
    /// Anyone who can reach it. Only for development, on your own machine.
    Open,
    /// The active accounts of Django, once signed in.
    Authenticated(Auth),
}

#[derive(Clone, Debug)]
pub struct AuthOptions {
    /// How long an access token lasts.
    pub access_lifetime: Duration,
    /// How long a client stays signed in without refreshing its tokens.
    pub session_lifetime: Duration,
    /// Header in which your proxy writes the address of the client, such as `x-real-ip`. The
    /// proxy must overwrite it, or clients could escape the limit on attempts. Without it, the
    /// address is that of the connection.
    pub client_ip_header: Option<HeaderName>,
}

impl Default for AuthOptions {
    fn default() -> Self {
        Self {
            access_lifetime: Duration::from_secs(15 * 60),
            session_lifetime: Duration::from_secs(30 * 24 * 3600),
            client_ip_header: None,
        }
    }
}

/// Checks passwords and tokens.
#[derive(Clone, Debug)]
pub struct Auth(Arc<Inner>);

#[derive(Debug)]
struct Inner {
    pool: PgPool,
    options: AuthOptions,
    limiter: Limiter,
    /// Checking a password takes a whole core: leave some for the rest of the API.
    hashing: Semaphore,
    sql: Statements,
}

/// The table and column names come from the manifest, and are quoted.
#[derive(Debug)]
struct Statements {
    account: String,
    decoy: String,
    create: String,
    purge: String,
    find_refresh: String,
    rotate: String,
    delete: String,
    delete_family: String,
    check: String,
}

impl Statements {
    fn new(manifest: &Manifest) -> Self {
        let names = &manifest.auth;
        let (user, session) = (quote(&names.user_table), quote(&names.session_table));
        let id = quote(&names.user_columns.id);
        let username = quote(&names.user_columns.username);
        let password = quote(&names.user_columns.password);
        let active = match &names.user_columns.is_active {
            Some(column) => format!("u.{}", quote(column)),
            None => "TRUE".into(),
        };
        let fingerprint = format!("encode(sha256(convert_to(u.{password}, 'UTF8')), 'hex')");
        let later = |seconds: &str| format!("now() + make_interval(secs => {seconds})");
        let alive =
            format!("{active} AND s.expires_at > now() AND s.password_fingerprint = {fingerprint}");
        Self {
            account: format!(
                "SELECT u.{id}::text AS id, u.{password} AS password, {active} AS is_active
                 FROM {user} AS u WHERE u.{username} = $1"
            ),
            decoy: format!(
                "SELECT u.{password} FROM {user} AS u
                 WHERE u.{password} LIKE '%$%' AND u.{password} NOT LIKE '!%' LIMIT 1"
            ),
            // Only if the password that was checked is still the current one.
            create: format!(
                "INSERT INTO {session} (user_id, access_hash, access_expires_at, family_hash,
                     refresh_hash, password_fingerprint, created_at, refreshed_at, expires_at)
                 SELECT u.{id}, $3, {}, $4, $5, {fingerprint}, now(), now(), {}
                 FROM {user} AS u
                 WHERE u.{id}::text = $1 AND u.{password} = $2 AND {active}",
                later("$6"),
                later("$7"),
            ),
            purge: format!("DELETE FROM {session} WHERE expires_at <= now()"),
            find_refresh: format!(
                "SELECT s.id, s.refresh_hash = $2 AS is_latest, {alive} AS is_alive
                 FROM {session} AS s JOIN {user} AS u ON u.{id} = s.user_id
                 WHERE s.family_hash = $1 FOR UPDATE OF s"
            ),
            rotate: format!(
                "UPDATE {session} SET access_hash = $2, access_expires_at = {},
                     refresh_hash = $3, refreshed_at = now(), expires_at = {} WHERE id = $1",
                later("$4"),
                later("$5"),
            ),
            delete: format!("DELETE FROM {session} WHERE id = $1"),
            delete_family: format!("DELETE FROM {session} WHERE family_hash = $1"),
            check: format!(
                "SELECT EXISTS (
                     SELECT FROM {session} AS s JOIN {user} AS u ON u.{id} = s.user_id
                     WHERE s.access_hash = $1 AND s.access_expires_at > now() AND {alive}
                 )"
            ),
        }
    }
}

#[derive(FromRow)]
struct Account {
    id: String,
    password: String,
    is_active: bool,
}

#[derive(FromRow)]
struct Refreshed {
    id: i64,
    is_latest: bool,
    is_alive: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Credentials {
    username: String,
    password: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RefreshToken {
    refresh_token: String,
}

#[derive(Serialize)]
struct Tokens {
    token_type: &'static str,
    access_token: String,
    /// In seconds.
    expires_in: u64,
    refresh_token: String,
    refresh_expires_in: u64,
}

impl Auth {
    /// `catalog` is that of the bridge, and `database_url` an account with the rights of
    /// [`Manifest::auth_grants`]: preferably not the one that runs the queries.
    pub async fn connect(
        database_url: &str,
        catalog: &Path,
        options: AuthOptions,
    ) -> Result<Self, StartError> {
        let manifest = Manifest::load(catalog.with_file_name("manifest.json"))
            .map_err(StartError::Manifest)?;
        let connection = PgConnectOptions::from_str(database_url)?
            .application_name("django-rust-bridge auth")
            .options([("statement_timeout", "5000")]);
        let pool = PgPoolOptions::new()
            .max_connections(10)
            .acquire_timeout(Duration::from_secs(5))
            .connect_with(connection)
            .await?;
        let differences = manifest.check_auth(&pool).await?;
        if !differences.is_empty() {
            return Err(StartError::Schema(differences));
        }
        let cores = std::thread::available_parallelism().map_or(1, usize::from);
        Ok(Self(Arc::new(Inner {
            pool,
            options,
            limiter: Limiter::default(),
            hashing: Semaphore::new((cores / 2).max(1)),
            sql: Statements::new(&manifest),
        })))
    }

    fn client(&self, headers: &HeaderMap, extensions: &Extensions) -> IpAddr {
        let announced = self.0.options.client_ip_header.as_ref().and_then(|name| {
            // A proxy that appends to a list writes the only trustworthy address last.
            let value = headers.get_all(name).iter().next_back()?.to_str().ok()?;
            value.rsplit(',').next()?.trim().parse().ok()
        });
        let connected = extensions.get::<ConnectInfo<SocketAddr>>();
        announced
            .or(connected.map(|info| info.0.ip()))
            .unwrap_or(Ipv4Addr::UNSPECIFIED.into())
    }

    async fn sign_in(&self, credentials: Credentials, client: IpAddr) -> Result<Tokens, ApiError> {
        // Django normalizes usernames in the same way, but leaves passwords as they are.
        let username: String = credentials.username.nfkc().collect();
        let password = credentials.password;
        if username.len() > 1000 || username.contains('\0') || password.len() > 4096 {
            return Err(refused());
        }
        let Inner {
            pool, limiter, sql, ..
        } = &*self.0;
        if let Err(wait) = limiter.attempt(client, &username, Instant::now()) {
            tracing::warn!(%client, "too many attempts to sign in");
            return Err(ApiError {
                retry_after: Some(wait.as_secs() + 1),
                ..ApiError::new(
                    StatusCode::TOO_MANY_REQUESTS,
                    "too_many_attempts",
                    "Too many attempts. Try again later.",
                )
            });
        }
        let forgive = || limiter.forgive(client, &username);
        let account: Option<Account> = sqlx::query_as(AssertSqlSafe(sql.account.as_str()))
            .bind(&username)
            .fetch_optional(pool)
            .await
            .map_err(|error| {
                forgive();
                failed(error)
            })?;
        // Without an account to check, check the password of any other and ignore the answer:
        // the time taken must not tell which usernames exist.
        let decoy: Option<String> = sqlx::query_scalar(AssertSqlSafe(sql.decoy.as_str()))
            .fetch_optional(pool)
            .await
            .map_err(failed)?;
        let usable = account
            .filter(|account| !account.password.is_empty() && !account.password.starts_with('!'));
        let encoded = usable.as_ref().map(|account| account.password.clone());
        let checked = self
            .check_password(password, encoded.or(decoy).unwrap_or_default())
            .await
            .inspect_err(|_| forgive())?;

        let account = match (usable, checked) {
            (Some(account), Ok(true)) if account.is_active => account,
            (Some(account), Err(password::Unsupported)) => {
                tracing::error!(
                    user = account.id,
                    "the password of this account has a format that is not supported: reset it"
                );
                return Err(refused());
            }
            (account, _) => {
                let user = account.map(|account| account.id);
                tracing::warn!(%client, user, "sign-in refused");
                return Err(refused());
            }
        };
        forgive();

        let (access, family, secret) = (random(), random(), random());
        let options = &self.0.options;
        sqlx::query(AssertSqlSafe(sql.purge.as_str()))
            .execute(pool)
            .await
            .map_err(failed)?;
        let created = sqlx::query(AssertSqlSafe(sql.create.as_str()))
            .bind(&account.id)
            .bind(&account.password)
            .bind(digest(&access))
            .bind(digest(&family))
            .bind(digest(&secret))
            .bind(options.access_lifetime.as_secs_f64())
            .bind(options.session_lifetime.as_secs_f64())
            .execute(pool)
            .await
            .map_err(failed)?;
        if created.rows_affected() == 0 {
            return Err(refused());
        }
        tracing::info!(%client, user = account.id, "signed in");
        Ok(self.tokens(access, &family, &secret))
    }

    /// The outer error means that the password was not checked.
    async fn check_password(
        &self,
        password: String,
        encoded: String,
    ) -> Result<Result<bool, password::Unsupported>, ApiError> {
        let busy = || {
            ApiError::new(
                StatusCode::SERVICE_UNAVAILABLE,
                "unavailable",
                "The server is busy.",
            )
        };
        let permit = tokio::time::timeout(Duration::from_secs(10), self.0.hashing.acquire());
        let _permit = permit.await.map_err(|_| busy())?.map_err(|_| busy())?;
        tokio::task::spawn_blocking(move || password::verify(&password, &encoded))
            .await
            .map_err(|error| {
                tracing::error!(%error, "checking a password failed");
                busy()
            })
    }

    async fn refresh(&self, token: &str) -> Result<Tokens, ApiError> {
        let invalid = || {
            ApiError::new(
                StatusCode::UNAUTHORIZED,
                "invalid_refresh_token",
                "Sign in again.",
            )
        };
        let (family, secret) = token.split_once('.').ok_or_else(invalid)?;
        let sql = &self.0.sql;
        let mut transaction = self.0.pool.begin().await.map_err(failed)?;
        let found: Option<Refreshed> = sqlx::query_as(AssertSqlSafe(sql.find_refresh.as_str()))
            .bind(digest(family))
            .bind(digest(secret))
            .fetch_optional(&mut *transaction)
            .await
            .map_err(failed)?;
        let session = found.ok_or_else(invalid)?;
        if !(session.is_latest && session.is_alive) {
            // An old token of this session means that two clients have it: one stole it.
            if !session.is_latest {
                tracing::warn!(
                    session = session.id,
                    "a refresh token was used twice: session ended"
                );
            }
            sqlx::query(AssertSqlSafe(sql.delete.as_str()))
                .bind(session.id)
                .execute(&mut *transaction)
                .await
                .map_err(failed)?;
            transaction.commit().await.map_err(failed)?;
            return Err(invalid());
        }
        let (access, secret) = (random(), random());
        let options = &self.0.options;
        sqlx::query(AssertSqlSafe(sql.rotate.as_str()))
            .bind(session.id)
            .bind(digest(&access))
            .bind(digest(&secret))
            .bind(options.access_lifetime.as_secs_f64())
            .bind(options.session_lifetime.as_secs_f64())
            .execute(&mut *transaction)
            .await
            .map_err(failed)?;
        transaction.commit().await.map_err(failed)?;
        Ok(self.tokens(access, family, &secret))
    }

    async fn sign_out(&self, token: &str) -> Result<(), ApiError> {
        let family = token.split_once('.').map_or(token, |(family, _)| family);
        sqlx::query(AssertSqlSafe(self.0.sql.delete_family.as_str()))
            .bind(digest(family))
            .execute(&self.0.pool)
            .await
            .map_err(failed)?;
        Ok(())
    }

    async fn is_signed_in(&self, access_token: &str) -> Result<bool, ApiError> {
        sqlx::query_scalar(AssertSqlSafe(self.0.sql.check.as_str()))
            .bind(digest(access_token))
            .fetch_one(&self.0.pool)
            .await
            .map_err(failed)
    }

    fn tokens(&self, access_token: String, family: &str, secret: &str) -> Tokens {
        Tokens {
            token_type: "Bearer",
            access_token,
            expires_in: self.0.options.access_lifetime.as_secs(),
            refresh_token: format!("{family}.{secret}"),
            refresh_expires_in: self.0.options.session_lifetime.as_secs(),
        }
    }
}

/// 256 random bits: too many to guess, so a fast hash is enough to store them.
fn random() -> String {
    let mut bytes = [0; 32];
    getrandom::fill(&mut bytes).expect("the system must provide random numbers");
    hexadecimal(&bytes)
}

fn digest(token: &str) -> String {
    hexadecimal(&Sha256::digest(token))
}

pub(crate) fn hexadecimal(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

fn failed(error: sqlx::Error) -> ApiError {
    Error::from(error).into()
}

/// The same answer whatever the reason, which is only in the logs.
fn refused() -> ApiError {
    ApiError::new(
        StatusCode::UNAUTHORIZED,
        "invalid_credentials",
        "Wrong username or password.",
    )
}

pub(crate) fn routes(auth: Auth) -> Router<Bridge> {
    Router::new()
        .route("/v1/auth/login", post(login))
        .route("/v1/auth/refresh", post(refresh))
        .route("/v1/auth/logout", post(logout))
        .layer(DefaultBodyLimit::max(16 * 1024))
        .with_state(auth)
}

async fn login(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(credentials): ApiJson<Credentials>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.sign_in(credentials, client).await.map(secret)
}

async fn refresh(
    State(auth): State<Auth>,
    ApiJson(body): ApiJson<RefreshToken>,
) -> Result<Response, ApiError> {
    auth.refresh(&body.refresh_token).await.map(secret)
}

/// Succeeds even if the session has already ended.
async fn logout(
    State(auth): State<Auth>,
    ApiJson(body): ApiJson<RefreshToken>,
) -> Result<StatusCode, ApiError> {
    auth.sign_out(&body.refresh_token).await?;
    Ok(StatusCode::NO_CONTENT)
}

fn secret(tokens: Tokens) -> Response {
    ([(header::CACHE_CONTROL, "no-store")], Json(tokens)).into_response()
}

/// Let only signed-in clients through.
pub(crate) async fn require(
    State(auth): State<Auth>,
    request: Request,
    next: Next,
) -> Result<Response, ApiError> {
    let token = request
        .headers()
        .get(header::AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split_once(' '))
        .filter(|(scheme, _)| scheme.eq_ignore_ascii_case("bearer"))
        .map(|(_, token)| token.trim().to_owned());
    let signed_in = match token {
        Some(token) => auth.is_signed_in(&token).await?,
        None => false,
    };
    if signed_in {
        Ok(next.run(request).await)
    } else {
        Err(ApiError::new(
            StatusCode::UNAUTHORIZED,
            "unauthenticated",
            "Sign in, or refresh your tokens.",
        ))
    }
}
