//! Links sent by e-mail: to sign in, to replace a forgotten password, or to verify an address.
//!
//! This is the only case where Django is called. It creates the link and sends it, and only
//! answers with a status: the link never goes through this server before its reader opens it.

use std::net::IpAddr;

use axum::Router;
use axum::extract::State;
use axum::http::{Extensions, HeaderMap, StatusCode};
use axum::response::Response;
use axum::routing::post;
use django_rust_bridge::{ApiError, ApiJson, quote};
use serde::Deserialize;
use serde_json::{Value, json};
use sqlx::{AssertSqlSafe, FromRow};
use url::Url;

use crate::accounts::Accounts;
use crate::limiter::Limiter;
use crate::session::{Auth, SignedIn, digest, failed, secret};
use crate::sign_up::{Newcomer, check_password};
use crate::social::http_client;

/// The longest address that Django stores.
const LONGEST_EMAIL: usize = 254;
const SHORTEST_SECRET: usize = 32;

/// Where Django sends e-mails for this server, with `django_rust_bridge.urls`.
#[derive(Clone)]
pub struct EmailOptions {
    /// Nobody else should reach this address. Without https, only use a private network.
    pub url: Url,
    /// The same as in the settings of Django, 32 characters or more.
    pub secret: String,
}

/// The secret must not end up in the logs.
impl std::fmt::Debug for EmailOptions {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "EmailOptions({})", self.url)
    }
}

#[derive(Debug)]
pub(crate) struct Emails {
    http: reqwest::Client,
    options: EmailOptions,
    /// Apart, so that asking for links does not prevent from signing in.
    requests: Limiter,
    find: String,
    consume: String,
    cancel: String,
    add_email: String,
}

/// What a link proves.
#[derive(FromRow)]
struct Proof {
    email: String,
    /// Only to verify an address.
    user_id: Option<String>,
}

#[derive(Clone, Copy, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Kind {
    SignIn,
    ResetPassword,
}

const SIGN_IN: &str = "sign_in";
const RESET_PASSWORD: &str = "reset_password";
const VERIFY_EMAIL: &str = "verify_email";

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Wanted {
    kind: Kind,
    email: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Link {
    token: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct NewPassword {
    token: String,
    new_password: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct NewEmail {
    email: String,
    current_password: String,
}

impl Emails {
    pub fn new(names: &Accounts, options: EmailOptions) -> Result<Self, String> {
        let social = names.social.as_ref().ok_or(
            "links by e-mail need the verified addresses of django-allauth: install \
             allauth.socialaccount and export the manifest again",
        )?;
        if options.secret.len() < SHORTEST_SECRET {
            return Err(format!(
                "the secret of the e-mails must have {SHORTEST_SECRET} characters or more"
            ));
        }
        let link = quote(&names.email_link_table);
        let email = quote(&social.email_table);
        let user = quote(&names.user_table);
        let id = quote(&names.user_columns.id);
        let valid = "token_hash = $1 AND kind = $2 AND used_at IS NULL AND expires_at > now()";
        let proof = "email, user_id::text AS user_id";
        Ok(Self {
            http: http_client().map_err(|error| error.to_string())?,
            options,
            requests: Limiter::default(),
            find: format!("SELECT {proof} FROM {link} WHERE {valid}"),
            consume: format!("UPDATE {link} SET used_at = now() WHERE {valid} RETURNING {proof}"),
            cancel: format!(
                "UPDATE {link} SET used_at = now() WHERE email = $1 AND used_at IS NULL"
            ),
            add_email: format!(
                "INSERT INTO {email} (user_id, email, verified, \"primary\")
                 SELECT u.{id}, $2, true, NOT EXISTS (
                     SELECT FROM {email} AS e WHERE e.user_id = u.{id} AND e.\"primary\"
                 )
                 FROM {user} AS u WHERE u.{id}::text = $1 AND NOT EXISTS (
                     SELECT FROM {email} AS e
                     WHERE e.verified AND e.email = $2 AND e.user_id <> u.{id}
                 )
                 ON CONFLICT (user_id, email) DO UPDATE SET verified = true"
            ),
        })
    }

    /// Ask Django for an e-mail. It answers before knowing whether someone will receive it.
    async fn ask(&self, message: Value) -> Result<(), ApiError> {
        let request = self.http.post(self.options.url.clone());
        let request = request.bearer_auth(&self.options.secret).json(&message);
        let reason = match request.send().await {
            Ok(response) => match response.status() {
                StatusCode::ACCEPTED => return Ok(()),
                StatusCode::BAD_REQUEST => return Err(invalid_email()),
                status => status.to_string(),
            },
            Err(error) => error.to_string(),
        };
        tracing::error!(reason, "Django did not accept to send an e-mail");
        Err(ApiError::new(
            StatusCode::SERVICE_UNAVAILABLE,
            "emails_unavailable",
            "E-mails cannot be sent for the moment. Try again later.",
        ))
    }
}

fn invalid_email() -> ApiError {
    ApiError::new(
        StatusCode::UNPROCESSABLE_ENTITY,
        "invalid_email",
        "This is not an e-mail address.",
    )
}

fn invalid_link() -> ApiError {
    ApiError::new(
        StatusCode::GONE,
        "invalid_link",
        "This link does not work, or no longer. Ask for another one.",
    )
}

fn email_taken() -> ApiError {
    ApiError::new(
        StatusCode::CONFLICT,
        "email_taken",
        "Another account has this address: sign in with it.",
    )
}

impl Auth {
    fn emails(&self) -> Result<&Emails, ApiError> {
        self.email_links().ok_or_else(ApiError::not_found)
    }

    fn count_email(&self, client: IpAddr, email: &str) -> Result<(), ApiError> {
        if email.len() > LONGEST_EMAIL {
            return Err(invalid_email());
        }
        self.count(&self.emails()?.requests, client, email, "ask for an e-mail")
    }

    /// The link still works afterwards.
    async fn read_link(&self, kind: &str, token: &str) -> Result<Proof, ApiError> {
        self.proof(&self.emails()?.find, kind, token).await
    }

    /// Only the first call succeeds, even if there are two at the same time.
    async fn use_link(&self, kind: &str, token: &str) -> Result<Proof, ApiError> {
        self.proof(&self.emails()?.consume, kind, token).await
    }

    async fn proof(&self, sql: &str, kind: &str, token: &str) -> Result<Proof, ApiError> {
        sqlx::query_as(AssertSqlSafe(sql))
            .bind(digest(token))
            .bind(kind)
            .fetch_optional(self.pool())
            .await
            .map_err(failed)?
            .ok_or_else(invalid_link)
    }

    async fn sign_in_with_link(&self, token: &str, client: IpAddr) -> Result<SignedIn, ApiError> {
        let Proof { email, .. } = self.use_link(SIGN_IN, token).await?;
        let account = match (self.owner_of(&email).await?, self.sign_up_rules()) {
            (Some(owner), _) => owner.account,
            (None, Some(sign_up)) => {
                let newcomer = Newcomer {
                    service: None,
                    email: Some(email),
                };
                self.welcome(sign_up, newcomer, client).await?
            }
            (None, None) => return Err(invalid_link()),
        };
        if !account.is_active {
            return Err(invalid_link());
        }
        self.open_session(account, client).await
    }

    /// Every session of the account ends, then a new one starts.
    async fn reset_password(&self, new: NewPassword, client: IpAddr) -> Result<SignedIn, ApiError> {
        let emails = self.emails()?;
        let iterations = self.iterations().ok_or_else(ApiError::not_found)?;
        // The link must still work after a password that is refused.
        let Proof { email, .. } = self.read_link(RESET_PASSWORD, &new.token).await?;
        let owner = self.owner_of(&email).await?.ok_or_else(invalid_link)?;
        if !owner.account.is_active {
            return Err(invalid_link());
        }
        owner.account.refuse_unknown_factor(client)?;
        check_password(&new.new_password, &owner.username)?;
        self.use_link(RESET_PASSWORD, &new.token).await?;
        sqlx::query(AssertSqlSafe(emails.cancel.as_str()))
            .bind(&email)
            .execute(self.pool())
            .await
            .map_err(failed)?;
        let account = self
            .replace_password(owner.account, new.new_password, iterations, client)
            .await?;
        // An e-mail does not replace the second factor.
        self.open_session(account, client).await
    }

    async fn verify_email(&self, headers: &HeaderMap, token: &str) -> Result<(), ApiError> {
        let emails = self.emails()?;
        // Whoever opens the link must be the one who asked for it. Otherwise someone could add
        // the address of a victim to their own account, and wait for the victim to click.
        let account = self.owner(headers).await?.account;
        let proof = self.read_link(VERIFY_EMAIL, token).await?;
        if proof.user_id.as_ref() != Some(&account.id) {
            return Err(ApiError::new(
                StatusCode::FORBIDDEN,
                "other_account",
                "Sign in with the account that asked for this link.",
            ));
        }
        self.use_link(VERIFY_EMAIL, token).await?;
        let added = sqlx::query(AssertSqlSafe(emails.add_email.as_str()))
            .bind(&account.id)
            .bind(&proof.email)
            .execute(self.pool())
            .await
            .map_err(|error| match error.as_database_error() {
                Some(database) if database.is_unique_violation() => email_taken(),
                _ => failed(error),
            })?;
        if added.rows_affected() == 0 {
            return Err(email_taken());
        }
        tracing::info!(user = account.id, "address verified");
        Ok(())
    }
}

pub(crate) fn routes() -> Router<Auth> {
    Router::new()
        .route("/v1/auth/email-links", post(ask))
        .route("/v1/auth/email-links/login", post(login))
        .route("/v1/auth/email-links/password", post(reset))
        .route("/v1/auth/email", post(add))
        .route("/v1/auth/email/verify", post(verify))
}

/// The answer is the same whether an account has this address or not.
async fn ask(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(wanted): ApiJson<Wanted>,
) -> Result<StatusCode, ApiError> {
    let email = wanted.email.trim().to_lowercase();
    let emails = auth.emails()?;
    auth.count_email(auth.client(&headers, &extensions), &email)?;
    let kind = match wanted.kind {
        Kind::SignIn => SIGN_IN,
        Kind::ResetPassword => RESET_PASSWORD,
    };
    let can_sign_up = auth.sign_up_rules().is_some();
    let message = json!({"kind": kind, "email": email, "sign_up": can_sign_up});
    emails.ask(message).await?;
    Ok(StatusCode::ACCEPTED)
}

async fn login(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(link): ApiJson<Link>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.sign_in_with_link(&link.token, client)
        .await
        .map(secret)
}

async fn reset(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(new): ApiJson<NewPassword>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.reset_password(new, client).await.map(secret)
}

/// An address opens the account for good: a stolen token must not be enough to add one.
async fn add(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(new): ApiJson<NewEmail>,
) -> Result<StatusCode, ApiError> {
    let email = new.email.trim().to_lowercase();
    let emails = auth.emails()?;
    let client = auth.client(&headers, &extensions);
    let account = auth.owner(&headers).await?.account;
    auth.confirm_password(&account, new.current_password, client)
        .await?;
    auth.count_email(client, &email)?;
    let message = json!({"kind": VERIFY_EMAIL, "email": email, "user_id": account.id});
    emails.ask(message).await?;
    Ok(StatusCode::ACCEPTED)
}

async fn verify(
    State(auth): State<Auth>,
    headers: HeaderMap,
    ApiJson(link): ApiJson<Link>,
) -> Result<StatusCode, ApiError> {
    auth.verify_email(&headers, &link.token).await?;
    Ok(StatusCode::NO_CONTENT)
}
