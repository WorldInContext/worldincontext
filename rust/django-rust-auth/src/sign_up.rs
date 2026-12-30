//! Creates accounts as Django would, without calling it.
//!
//! The rights of the new accounts are not chosen here: this server may not even write the columns
//! that make an administrator. PostgreSQL fills them in, with [`Accounts::sign_up_grants`].

use std::net::IpAddr;

use axum::extract::State;
use axum::http::{Extensions, HeaderMap, StatusCode};
use axum::response::Response;
use django_rust_bridge::{ApiError, ApiJson, quote};
use sqlx::{AssertSqlSafe, PgConnection};
use unicode_normalization::UnicodeNormalization;

use crate::accounts::Accounts;
use crate::password;
use crate::session::{Account, Auth, Credentials, SignedIn, account_columns, failed, secret};

/// The same limits as Django.
const LONGEST_USERNAME: usize = 150;
const SHORTEST_PASSWORD: usize = 8;

#[derive(Debug)]
pub(crate) struct SignUp {
    iterations: u32,
    create: String,
    account: String,
    link: Option<String>,
    add_email: Option<String>,
    email_known: Option<String>,
}

/// A user recognised by a service, or by a link sent by e-mail, but without an account.
pub(crate) struct Newcomer<'a> {
    /// The id of the service, and that of the user there.
    pub service: Option<(&'a str, &'a str)>,
    /// Only if it is verified.
    pub email: Option<String>,
}

impl SignUp {
    /// None if the accounts of this project need something that only Django can give.
    pub fn new(names: &Accounts) -> Option<Self> {
        let sign_up = names.sign_up.as_ref()?;
        let user = quote(&names.user_table);
        let id = quote(&names.user_columns.id);
        let username = quote(&names.user_columns.username);
        let password = quote(&names.user_columns.password);
        let (email, value) = match &sign_up.email {
            Some(column) => (format!(", {}", quote(column)), ", $3"),
            None => (String::new(), ""),
        };
        let social = names.social.as_ref();
        Some(Self {
            iterations: names.password_iterations?,
            // Django accepts Ada next to ada, which would let one pass for the other.
            create: format!(
                "INSERT INTO {user} ({username}, {password}{email})
                 SELECT $1, $2{value} WHERE $3::text IS NOT NULL AND NOT EXISTS (
                     SELECT FROM {user} AS u WHERE lower(u.{username}) = lower($1)
                 )
                 ON CONFLICT DO NOTHING RETURNING {id}::text"
            ),
            account: format!(
                "SELECT {} FROM {user} AS u WHERE u.{id}::text = $1",
                account_columns(names)
            ),
            link: social.map(|tables| {
                format!(
                    "INSERT INTO {} (user_id, provider, uid, extra_data, last_login, date_joined)
                     SELECT u.{id}, $2, $3, '{{}}', now(), now() FROM {user} AS u
                     WHERE u.{id}::text = $1",
                    quote(&tables.account_table)
                )
            }),
            add_email: social.map(|tables| {
                format!(
                    "INSERT INTO {} (user_id, email, verified, \"primary\")
                     SELECT u.{id}, $2, true, true FROM {user} AS u WHERE u.{id}::text = $1",
                    quote(&tables.email_table)
                )
            }),
            email_known: social.map(|tables| {
                format!(
                    "SELECT EXISTS (SELECT FROM {} WHERE verified AND email = $1)",
                    quote(&tables.email_table)
                )
            }),
        })
    }

    /// The id of the new account. None if the name is taken.
    async fn create(
        &self,
        connection: &mut PgConnection,
        username: &str,
        encoded: &str,
        email: &str,
    ) -> Result<Option<String>, ApiError> {
        sqlx::query_scalar(AssertSqlSafe(self.create.as_str()))
            .bind(username)
            .bind(encoded)
            .bind(email)
            .fetch_optional(connection)
            .await
            .map_err(failed)
    }

    async fn account(&self, connection: &mut PgConnection, id: &str) -> Result<Account, ApiError> {
        sqlx::query_as(AssertSqlSafe(self.account.as_str()))
            .bind(id)
            .fetch_one(connection)
            .await
            .map_err(failed)
    }
}

impl Auth {
    async fn sign_up(
        &self,
        credentials: Credentials,
        client: IpAddr,
    ) -> Result<SignedIn, ApiError> {
        let sign_up = self.sign_up_rules().ok_or_else(ApiError::not_found)?;
        let username: String = credentials.username.nfkc().collect();
        self.count_sign_up(client, &username)?;
        check_username(&username)?;
        check_password(&credentials.password, &username)?;
        self.count_sign_up(client, "\0created")?;
        let encoded = self
            .hash_password(credentials.password, sign_up.iterations)
            .await?;
        let mut connection = self.pool().acquire().await.map_err(failed)?;
        let id = sign_up
            .create(&mut connection, &username, &encoded, "")
            .await?;
        let id = id.ok_or_else(|| {
            ApiError::new(
                StatusCode::CONFLICT,
                "username_taken",
                "This username is taken.",
            )
        })?;
        let account = sign_up.account(&mut connection, &id).await?;
        drop(connection);
        tracing::info!(%client, user = id, "account created");
        self.open_session(account, client).await
    }

    /// An account without a password, linked to the service that recognised the user if any.
    pub(crate) async fn welcome(
        &self,
        sign_up: &SignUp,
        newcomer: Newcomer<'_>,
        client: IpAddr,
    ) -> Result<Account, ApiError> {
        self.count_sign_up(client, "\0created")?;
        let mut transaction = self.pool().begin().await.map_err(failed)?;
        if let (Some(email), Some(sql)) = (&newcomer.email, &sign_up.email_known) {
            let known: bool = sqlx::query_scalar(AssertSqlSafe(sql.as_str()))
                .bind(email)
                .fetch_one(&mut *transaction)
                .await
                .map_err(failed)?;
            if known {
                return Err(ApiError::new(
                    StatusCode::CONFLICT,
                    "email_taken",
                    "Another account has this address: sign in with it.",
                ));
            }
        }
        let email = newcomer.email.as_deref().unwrap_or_default();
        let wanted = username_from(email);
        let encoded = password::unusable();
        let mut id = None;
        for attempt in 0..5 {
            let username = match attempt {
                0 => wanted.clone(),
                _ => format!("{wanted}-{}", password::random_text(6).to_lowercase()),
            };
            id = sign_up
                .create(&mut transaction, &username, &encoded, email)
                .await?;
            if id.is_some() {
                break;
            }
        }
        let id = id.ok_or_else(|| failed(sqlx::Error::RowNotFound))?;
        if let (Some((provider, uid)), Some(sql)) = (newcomer.service, &sign_up.link) {
            sqlx::query(AssertSqlSafe(sql.as_str()))
                .bind(&id)
                .bind(provider)
                .bind(uid)
                .execute(&mut *transaction)
                .await
                .map_err(failed)?;
        }
        if let (false, Some(sql)) = (email.is_empty(), &sign_up.add_email) {
            sqlx::query(AssertSqlSafe(sql.as_str()))
                .bind(&id)
                .bind(email)
                .execute(&mut *transaction)
                .await
                .map_err(failed)?;
        }
        let account = sign_up.account(&mut transaction, &id).await?;
        transaction.commit().await.map_err(failed)?;
        let provider = newcomer.service.map(|(provider, _)| provider);
        tracing::info!(%client, user = id, provider, "account created");
        Ok(account)
    }
}

pub(crate) async fn route(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(credentials): ApiJson<Credentials>,
) -> Result<Response, ApiError> {
    let client = auth.client(&headers, &extensions);
    auth.sign_up(credentials, client).await.map(secret)
}

fn allowed(character: char) -> bool {
    character.is_alphanumeric() || "_.@+-".contains(character)
}

fn check_username(username: &str) -> Result<(), ApiError> {
    let length = username.chars().count();
    if (1..=LONGEST_USERNAME).contains(&length) && username.chars().all(allowed) {
        return Ok(());
    }
    Err(ApiError::new(
        StatusCode::UNPROCESSABLE_ENTITY,
        "invalid_username",
        "At most 150 letters, digits and @ . + - _ characters.",
    ))
}

pub(crate) fn check_password(password: &str, username: &str) -> Result<(), ApiError> {
    let guessable = password.chars().count() < SHORTEST_PASSWORD
        || password.chars().all(|character| character.is_ascii_digit())
        || password.to_lowercase() == username.to_lowercase()
        || password::is_common(password);
    if !guessable && password.len() <= 4096 {
        return Ok(());
    }
    Err(ApiError::new(
        StatusCode::UNPROCESSABLE_ENTITY,
        "weak_password",
        "At least 8 characters, not only digits, not the username, and not a common password.",
    ))
}

/// What comes before the @, which the user recognises.
fn username_from(email: &str) -> String {
    let name = email.split('@').next().unwrap_or_default();
    let name: String = name.nfkc().filter(|c| allowed(*c)).take(100).collect();
    if name.is_empty() { "user".into() } else { name }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_rules_are_those_of_django() {
        for name in ["ada", "Ada.L+1@example-x_y", "élodie", &"a".repeat(150)] {
            assert!(check_username(name).is_ok(), "{name}");
        }
        for name in ["", "a b", "a\0", "a/b", &"a".repeat(151)] {
            assert!(check_username(name).is_err(), "{name}");
        }
        assert!(check_password("élèves12", "ada").is_ok());
        for password in [
            "short12",
            "1234567890",
            "Ada.Lovelace",
            "Password1",
            &"a".repeat(5000),
        ] {
            assert!(check_password(password, "ada.lovelace").is_err());
        }
    }

    #[test]
    fn a_username_comes_from_the_address() {
        assert_eq!(username_from("ada.l@example.org"), "ada.l");
        assert_eq!(username_from("a!b@example.org"), "ab");
        assert_eq!(username_from(""), "user");
    }
}
