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
use axum::middleware::{Next, from_fn_with_state};
use axum::response::{IntoResponse, Response};
use axum::routing::post;
use axum::{Json, Router};
use rust_django_bridge::query_engine::Error;
use rust_django_bridge::{Access, ApiError, ApiJson, Bridge, quote};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sqlx::{AssertSqlSafe, FromRow};
use tokio::sync::Semaphore;
use tracing::Instrument;
use unicode_normalization::UnicodeNormalization;

use crate::accounts::Accounts;
use crate::limiter::Limiter;
use crate::links::{self, EmailOptions, Emails};
use crate::second_factor::{self, Challenge, SecondFactor};
use crate::shares::Shares;
use crate::sign_up::{self, SignUp};
use crate::social::{self, Social};
use crate::{change, password, preferences};

/// Beyond, the sessions that were not refreshed for the longest time end. A web page opens one
/// each time it is loaded and forgets it: with fewer, that would sign the phone of the user out.
const SESSIONS_PER_ACCOUNT: u32 = 20;
/// How long a request can wait for the others of its account, less than the clients wait.
const LONGEST_WAIT: Duration = Duration::from_secs(10);

/// The API cannot sign users in. Nothing was served.
#[derive(Debug, thiserror::Error)]
pub enum StartError {
    #[error("{0}")]
    Manifest(String),
    #[error("{0}")]
    Options(String),
    /// Usually a migration or a right that is missing on this database.
    #[error("the database does not match the manifest:\n{}", .0.join("\n"))]
    Schema(Vec<String>),
    #[error(transparent)]
    Database(#[from] sqlx::Error),
    /// Other services cannot be called, for example without any trusted certificate.
    #[error(transparent)]
    Http(#[from] reqwest::Error),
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
    /// Whether anyone can create an account. The database account also needs the rights of
    /// [`Accounts::sign_up_grants`].
    pub sign_up: bool,
    /// Lets users sign in and reset their password with a link sent by e-mail. The database
    /// account also needs the rights of [`Accounts::email_grants`].
    pub emails: Option<EmailOptions>,
}

impl Default for AuthOptions {
    fn default() -> Self {
        Self {
            access_lifetime: Duration::from_secs(15 * 60),
            session_lifetime: Duration::from_secs(30 * 24 * 3600),
            client_ip_header: None,
            sign_up: false,
            emails: None,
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
    shares: Shares,
    /// Checking a password takes a whole core: leave some for the rest of the API.
    hashing: Semaphore,
    sql: Statements,
    social: Option<Social>,
    sign_up: Option<SignUp>,
    /// Apart, so that new accounts do not keep the others out.
    sign_ups: Limiter,
    emails: Option<Emails>,
    second_factor: Option<SecondFactor>,
    iterations: Option<u32>,
}

/// The table and column names come from the manifest, and are quoted.
#[derive(Debug)]
pub(crate) struct Statements {
    account: String,
    decoy: String,
    create: String,
    purge: String,
    keep_latest: String,
    find_refresh: String,
    rotate: String,
    delete: String,
    delete_family: String,
    /// The id of the account signed in with an access token.
    check: String,
    /// The account signed in with an access token.
    pub owner: String,
    pub change_password: String,
    pub appearance: String,
    pub save_appearance: String,
    /// The accounts with this verified address. None without django-allauth.
    by_email: Option<String>,
}

impl Statements {
    fn new(names: &Accounts) -> Self {
        let (user, session) = (quote(&names.user_table), quote(&names.session_table));
        let preferences = quote(&names.preferences_table);
        let id = quote(&names.user_columns.id);
        let username = quote(&names.user_columns.username);
        let password = quote(&names.user_columns.password);
        let active = active(names);
        let fingerprint = fingerprint(names);
        let later = |seconds: &str| format!("now() + make_interval(secs => {seconds})");
        let alive =
            format!("{active} AND s.expires_at > now() AND s.password_fingerprint = {fingerprint}");
        Self {
            account: format!(
                "SELECT {} FROM {user} AS u WHERE u.{username} = $1",
                account_columns(names)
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
            // Found by its family, which has an index, whatever the type of the ids.
            keep_latest: format!(
                "DELETE FROM {session} WHERE id IN (
                     SELECT s.id FROM {session} AS s
                     WHERE s.user_id = (SELECT user_id FROM {session} WHERE family_hash = $1)
                     ORDER BY s.refreshed_at DESC, s.id DESC OFFSET {SESSIONS_PER_ACCOUNT}
                 )"
            ),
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
            owner: format!(
                "SELECT {}, u.{username} AS username
                 FROM {session} AS s JOIN {user} AS u ON u.{id} = s.user_id
                 WHERE s.access_hash = $1 AND s.access_expires_at > now() AND {alive}",
                account_columns(names)
            ),
            change_password: format!(
                "UPDATE {user} AS u SET {password} = $3
                 WHERE u.{id}::text = $1 AND u.{password} = $2"
            ),
            appearance: format!(
                "SELECT appearance::text FROM {preferences} WHERE user_id::text = $1"
            ),
            save_appearance: format!(
                "INSERT INTO {preferences} (user_id, appearance, updated_at)
                 SELECT u.{id}, $2::jsonb, now() FROM {user} AS u WHERE u.{id}::text = $1
                 ON CONFLICT (user_id) DO UPDATE
                 SET appearance = EXCLUDED.appearance, updated_at = EXCLUDED.updated_at"
            ),
            by_email: names.social.as_ref().map(|tables| {
                format!(
                    "SELECT {}, u.{username} AS username
                     FROM {user} AS u JOIN {} AS e ON e.user_id = u.{id}
                     WHERE e.verified AND e.email = $1 LIMIT 2",
                    account_columns(names),
                    quote(&tables.email_table)
                )
            }),
            check: format!(
                "SELECT u.{id}::text
                 FROM {session} AS s JOIN {user} AS u ON u.{id} = s.user_id
                 WHERE s.access_hash = $1 AND s.access_expires_at > now() AND {alive}"
            ),
        }
    }
}

/// What a password stored for `u` becomes if it changes.
pub(crate) fn fingerprint(names: &Accounts) -> String {
    let password = quote(&names.user_columns.password);
    format!("encode(sha256(convert_to(u.{password}, 'UTF8')), 'hex')")
}

pub(crate) fn active(names: &Accounts) -> String {
    match &names.user_columns.is_active {
        Some(column) => format!("u.{}", quote(column)),
        None => "TRUE".into(),
    }
}

/// What an [`Account`] is made of, in a query where `u` is the table of the users.
pub(crate) fn account_columns(names: &Accounts) -> String {
    let id = quote(&names.user_columns.id);
    let has = |kinds: &str| match &names.second_factor {
        Some(tables) => format!(
            "EXISTS (SELECT FROM {} AS m WHERE m.user_id = u.{id}{kinds})",
            quote(&tables.authenticator_table)
        ),
        None => "FALSE".into(),
    };
    let can_check = names
        .second_factor
        .as_ref()
        .is_some_and(|t| t.codes.is_some());
    let codes = match can_check {
        true => has(" AND m.type IN ('totp', 'recovery_codes')"),
        false => "FALSE".into(),
    };
    format!(
        "u.{id}::text AS id, u.{} AS password, {} AS is_active,
         {} AS has_second_factor, {codes} AS has_codes",
        quote(&names.user_columns.password),
        active(names),
        has(""),
    )
}

#[derive(FromRow)]
pub(crate) struct Account {
    pub id: String,
    pub password: String,
    pub is_active: bool,
    has_second_factor: bool,
    /// Whether this crate can check it.
    has_codes: bool,
}

#[derive(FromRow)]
pub(crate) struct Owner {
    pub username: String,
    #[sqlx(flatten)]
    pub account: Account,
}

impl Account {
    /// Such as a security key: going on without asking for it would make it useless.
    pub fn refuse_unknown_factor(&self, client: IpAddr) -> Result<(), ApiError> {
        if self.has_codes || !self.has_second_factor {
            return Ok(());
        }
        tracing::warn!(%client, user = self.id, "refused: only Django can check the second factor of this account");
        Err(ApiError::new(
            StatusCode::FORBIDDEN,
            "second_factor_unsupported",
            "This account needs a second factor that this API cannot check.",
        ))
    }
}

#[derive(FromRow)]
struct Refreshed {
    id: i64,
    is_latest: bool,
    is_alive: bool,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Credentials {
    pub username: String,
    pub password: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RefreshToken {
    refresh_token: String,
}

#[derive(Serialize)]
pub(crate) struct Tokens {
    token_type: &'static str,
    access_token: String,
    /// In seconds.
    expires_in: u64,
    refresh_token: String,
    refresh_expires_in: u64,
}

/// How far a user who has proved to own an account has come.
pub(crate) enum SignedIn {
    Open(Tokens),
    /// The account also asks for a code.
    Waiting(Challenge),
}

impl Auth {
    /// `catalog` is that of the bridge, and `database_url` an account with the rights of
    /// [`Accounts::grants`]: preferably not the one that runs the queries.
    pub async fn connect(
        database_url: &str,
        catalog: &Path,
        options: AuthOptions,
    ) -> Result<Self, StartError> {
        let accounts = Accounts::load(catalog.with_file_name("manifest.json"))
            .map_err(StartError::Manifest)?;
        let connection = PgConnectOptions::from_str(database_url)?
            .application_name("rust-django-auth")
            .options([("statement_timeout", "5000")]);
        let pool = PgPoolOptions::new()
            .max_connections(10)
            .acquire_timeout(Duration::from_secs(5))
            .connect_with(connection)
            .await?;
        let mut differences = accounts.check(&pool).await?;
        if options.sign_up && differences.is_empty() {
            differences = accounts.check_sign_up(&pool).await?;
        }
        let emails = match options.emails.clone() {
            Some(emails) => Some(Emails::new(&accounts, emails).map_err(StartError::Options)?),
            None => None,
        };
        if emails.is_some() && differences.is_empty() {
            differences = accounts.check_emails(&pool).await?;
        }
        if !differences.is_empty() {
            return Err(StartError::Schema(differences));
        }
        let cores = std::thread::available_parallelism().map_or(1, usize::from);
        Ok(Self(Arc::new(Inner {
            pool,
            sign_up: SignUp::new(&accounts).filter(|_| options.sign_up),
            sign_ups: Limiter::default(),
            emails,
            second_factor: SecondFactor::new(&accounts),
            iterations: accounts.password_iterations,
            options,
            limiter: Limiter::default(),
            shares: Shares::default(),
            hashing: Semaphore::new((cores / 2).max(1)),
            sql: Statements::new(&accounts),
            social: Social::new(&accounts)?,
        })))
    }

    pub(crate) fn pool(&self) -> &PgPool {
        &self.0.pool
    }

    pub(crate) fn social(&self) -> Option<&Social> {
        self.0.social.as_ref()
    }

    pub(crate) fn email_links(&self) -> Option<&Emails> {
        self.0.emails.as_ref()
    }

    pub(crate) fn second_factor(&self) -> Option<&SecondFactor> {
        self.0.second_factor.as_ref()
    }

    pub(crate) fn sql(&self) -> &Statements {
        &self.0.sql
    }

    /// To write a password. None if only Django can.
    pub(crate) fn iterations(&self) -> Option<u32> {
        self.0.iterations
    }

    /// Lets only signed-in users read an API, and adds the routes `/v1/auth/…`.
    pub fn access(self) -> Access {
        Access::Restricted(Box::new(move |routes| {
            routes
                .route_layer(from_fn_with_state(self.clone(), require))
                .merge(self::routes(self))
        }))
    }

    /// None if accounts cannot be created here.
    pub(crate) fn sign_up_rules(&self) -> Option<&SignUp> {
        self.0.sign_up.as_ref()
    }

    pub(crate) fn client(&self, headers: &HeaderMap, extensions: &Extensions) -> IpAddr {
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

    /// `name` is that of the account, or anything that is unique to this attempt.
    pub(crate) fn count_attempt(&self, client: IpAddr, name: &str) -> Result<(), ApiError> {
        self.count(&self.0.limiter, client, name, "sign in")
    }

    pub(crate) fn count_sign_up(&self, client: IpAddr, name: &str) -> Result<(), ApiError> {
        self.count(&self.0.sign_ups, client, name, "create an account")
    }

    pub(crate) fn count(
        &self,
        limiter: &Limiter,
        client: IpAddr,
        name: &str,
        action: &str,
    ) -> Result<(), ApiError> {
        limiter
            .attempt(client, name, Instant::now())
            .map_err(|wait| {
                tracing::warn!(%client, "too many attempts to {action}");
                too_many(wait)
            })
    }

    /// The only account with this verified address.
    pub(crate) async fn owner_of(&self, email: &str) -> Result<Option<Owner>, ApiError> {
        let Some(sql) = &self.0.sql.by_email else {
            return Ok(None);
        };
        let mut owners: Vec<Owner> = sqlx::query_as(AssertSqlSafe(sql.as_str()))
            .bind(email)
            .fetch_all(self.pool())
            .await
            .map_err(failed)?;
        // Never choose between two accounts.
        Ok(owners.pop().filter(|_| owners.is_empty()))
    }

    pub(crate) fn forgive_attempt(&self, client: IpAddr, name: &str) {
        self.0.limiter.forgive(client, name);
    }

    async fn sign_in(
        &self,
        credentials: Credentials,
        client: IpAddr,
    ) -> Result<SignedIn, ApiError> {
        // Django normalizes usernames in the same way, but leaves passwords as they are.
        let username: String = credentials.username.nfkc().collect();
        let password = credentials.password;
        if username.len() > 1000 || username.contains('\0') || password.len() > 4096 {
            return Err(refused());
        }
        let Inner { pool, sql, .. } = &*self.0;
        self.count_attempt(client, &username)?;
        let forgive = || self.forgive_attempt(client, &username);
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
        let usable = account.filter(|account| password::is_usable(&account.password));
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
        self.open_session(account, client).await
    }

    /// For a user who has proved to own this account, but not with its second factor.
    pub(crate) async fn open_session(
        &self,
        account: Account,
        client: IpAddr,
    ) -> Result<SignedIn, ApiError> {
        account.refuse_unknown_factor(client)?;
        if account.has_codes {
            return self
                .challenge(&account, client)
                .await
                .map(SignedIn::Waiting);
        }
        self.new_session(account, client).await.map(SignedIn::Open)
    }

    /// Only once the second factor has been checked, if there is one.
    pub(crate) async fn new_session(
        &self,
        account: Account,
        client: IpAddr,
    ) -> Result<Tokens, ApiError> {
        let Inner { pool, sql, .. } = &*self.0;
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
        sqlx::query(AssertSqlSafe(sql.keep_latest.as_str()))
            .bind(digest(&family))
            .execute(pool)
            .await
            .map_err(failed)?;
        tracing::info!(%client, user = account.id, "signed in");
        Ok(self.tokens(access, &family, &secret))
    }

    /// The outer error means that the password was not checked.
    pub(crate) async fn check_password(
        &self,
        password: String,
        encoded: String,
    ) -> Result<Result<bool, password::Unsupported>, ApiError> {
        self.compute(move || password::verify(&password, &encoded))
            .await
    }

    pub(crate) async fn hash_password(
        &self,
        password: String,
        iterations: u32,
    ) -> Result<String, ApiError> {
        self.compute(move || password::encode(&password, iterations))
            .await
    }

    /// Runs what takes a whole core, when one is free.
    async fn compute<T: Send + 'static>(
        &self,
        work: impl FnOnce() -> T + Send + 'static,
    ) -> Result<T, ApiError> {
        let busy = || {
            ApiError::new(
                StatusCode::SERVICE_UNAVAILABLE,
                "unavailable",
                "The server is busy.",
            )
        };
        let permit = tokio::time::timeout(Duration::from_secs(10), self.0.hashing.acquire());
        let _permit = permit.await.map_err(|_| busy())?.map_err(|_| busy())?;
        tokio::task::spawn_blocking(work).await.map_err(|error| {
            tracing::error!(%error, "computing a password failed");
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

    /// The id of the account.
    async fn signed_in(&self, access_token: &str) -> Result<Option<String>, ApiError> {
        sqlx::query_scalar(AssertSqlSafe(self.0.sql.check.as_str()))
            .bind(digest(access_token))
            .fetch_optional(&self.0.pool)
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
pub(crate) fn random() -> String {
    let mut bytes = [0; 32];
    getrandom::fill(&mut bytes).expect("the system must provide random numbers");
    hexadecimal(&bytes)
}

pub(crate) fn digest(token: &str) -> String {
    hexadecimal(&Sha256::digest(token))
}

fn hexadecimal(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

pub(crate) fn failed(error: sqlx::Error) -> ApiError {
    Error::from(error).into()
}

pub(crate) fn too_many(wait: Duration) -> ApiError {
    ApiError {
        retry_after: Some(wait.as_secs() + 1),
        ..ApiError::new(
            StatusCode::TOO_MANY_REQUESTS,
            "too_many_attempts",
            "Too many attempts. Try again later.",
        )
    }
}

/// The same answer whatever the reason, which is only in the logs.
pub(crate) fn refused() -> ApiError {
    ApiError::new(
        StatusCode::UNAUTHORIZED,
        "invalid_credentials",
        "Wrong username or password.",
    )
}

fn routes(auth: Auth) -> Router<Bridge> {
    Router::new()
        .route("/v1/auth/login", post(login))
        .route("/v1/auth/refresh", post(refresh))
        .route("/v1/auth/logout", post(logout))
        .route("/v1/auth/signup", post(sign_up::route))
        .route("/v1/auth/password", post(change::route))
        .merge(social::routes())
        .merge(links::routes())
        .merge(second_factor::routes())
        .merge(preferences::routes())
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
    let tokens = auth.refresh(&body.refresh_token).await?;
    Ok(secret(SignedIn::Open(tokens)))
}

/// Succeeds even if the session has already ended.
async fn logout(
    State(auth): State<Auth>,
    ApiJson(body): ApiJson<RefreshToken>,
) -> Result<StatusCode, ApiError> {
    auth.sign_out(&body.refresh_token).await?;
    Ok(StatusCode::NO_CONTENT)
}

pub(crate) fn secret(signed_in: SignedIn) -> Response {
    let headers = [(header::CACHE_CONTROL, "no-store")];
    match signed_in {
        SignedIn::Open(tokens) => (headers, Json(tokens)).into_response(),
        SignedIn::Waiting(challenge) => {
            (StatusCode::ACCEPTED, headers, Json(challenge)).into_response()
        }
    }
}

pub(crate) fn bearer(headers: &HeaderMap) -> Option<&str> {
    let value = headers.get(header::AUTHORIZATION)?.to_str().ok()?;
    let (scheme, token) = value.split_once(' ')?;
    scheme
        .eq_ignore_ascii_case("bearer")
        .then_some(token.trim())
}

pub(crate) fn unauthenticated() -> ApiError {
    ApiError::new(
        StatusCode::UNAUTHORIZED,
        "unauthenticated",
        "Sign in, or refresh your tokens.",
    )
}

/// Let only signed-in clients through, and a few requests of each account at once.
async fn require(
    State(auth): State<Auth>,
    request: Request,
    next: Next,
) -> Result<Response, ApiError> {
    let account = match bearer(request.headers()) {
        Some(token) => auth.signed_in(token).await?,
        None => None,
    };
    let account = account.ok_or_else(unauthenticated)?;
    let turn = tokio::time::timeout(LONGEST_WAIT, auth.0.shares.turn(&account));
    let turn = turn.await.map_err(|_| {
        tracing::warn!(user = account, "too many requests at once");
        ApiError {
            retry_after: Some(1),
            ..ApiError::new(
                StatusCode::TOO_MANY_REQUESTS,
                "too_many_requests",
                "Too many requests at once. Try again.",
            )
        }
    })?;
    // PostgreSQL goes on with a query when the client leaves. Without a task of its own, the
    // request would then give its turn back at once, and leaving early would escape the limit.
    let answer = async move {
        let _turn = turn;
        next.run(request).await
    };
    let answer = tokio::spawn(answer.in_current_span());
    answer.await.map_err(|error| {
        tracing::error!(%error, "a request failed");
        ApiError::new(
            StatusCode::INTERNAL_SERVER_ERROR,
            "internal",
            "The server failed.",
        )
    })
}
