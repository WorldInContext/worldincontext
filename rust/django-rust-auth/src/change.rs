//! Changes the password of the user who is signed in.

use axum::extract::State;
use axum::http::{Extensions, HeaderMap, StatusCode};
use axum::response::Response;
use django_rust_bridge::{ApiError, ApiJson};
use serde::Deserialize;
use sqlx::AssertSqlSafe;

use crate::password;
use crate::session::{Auth, Owner, bearer, digest, failed, refused, secret, unauthenticated};
use crate::sign_up::check_password;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Change {
    current_password: String,
    new_password: String,
}

/// Every session of the account ends, since a password is often changed after a theft. The answer
/// holds the tokens of a new one.
pub(crate) async fn route(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(change): ApiJson<Change>,
) -> Result<Response, ApiError> {
    let iterations = auth.iterations().ok_or_else(ApiError::not_found)?;
    let client = auth.client(&headers, &extensions);
    let token = bearer(&headers).ok_or_else(unauthenticated)?;
    let owner: Option<Owner> = sqlx::query_as(AssertSqlSafe(auth.sql().owner.as_str()))
        .bind(digest(token))
        .fetch_optional(auth.pool())
        .await
        .map_err(failed)?;
    let Owner {
        username,
        mut account,
    } = owner.ok_or_else(unauthenticated)?;
    account.refuse_second_factor(client)?;
    if !password::is_usable(&account.password) {
        return Err(ApiError::new(
            StatusCode::CONFLICT,
            "no_password",
            "This account has no password: it signs in with another service.",
        ));
    }
    // A stolen token must not be enough to guess the password. No username has this form.
    let attempt = format!("\0{}", account.id);
    auth.count_attempt(client, &attempt)?;
    let current = auth
        .check_password(change.current_password, account.password.clone())
        .await?;
    if current != Ok(true) {
        return Err(refused());
    }
    auth.forgive_attempt(client, &attempt);
    check_password(&change.new_password, &username)?;
    let encoded = auth.hash_password(change.new_password, iterations).await?;
    let changed = sqlx::query(AssertSqlSafe(auth.sql().change_password.as_str()))
        .bind(&account.id)
        .bind(&account.password)
        .bind(&encoded)
        .execute(auth.pool())
        .await
        .map_err(failed)?;
    if changed.rows_affected() == 0 {
        return Err(refused()); // changed elsewhere in the meantime
    }
    tracing::info!(%client, user = account.id, "password changed");
    account.password = encoded;
    auth.open_session(account, client).await.map(secret)
}
