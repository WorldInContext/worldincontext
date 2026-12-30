//! Changes the password of the user who is signed in.

use std::net::IpAddr;

use axum::extract::State;
use axum::http::{Extensions, HeaderMap, StatusCode};
use axum::response::Response;
use django_rust_bridge::{ApiError, ApiJson};
use serde::Deserialize;
use sqlx::AssertSqlSafe;

use crate::password;
use crate::session::{
    Account, Auth, Owner, SignedIn, bearer, digest, failed, refused, secret, unauthenticated,
};
use crate::sign_up::check_password;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Change {
    current_password: String,
    new_password: String,
}

impl Auth {
    /// The account that is signed in.
    pub(crate) async fn owner(&self, headers: &HeaderMap) -> Result<Owner, ApiError> {
        let token = bearer(headers).ok_or_else(unauthenticated)?;
        sqlx::query_as(AssertSqlSafe(self.sql().owner.as_str()))
            .bind(digest(token))
            .fetch_optional(self.pool())
            .await
            .map_err(failed)?
            .ok_or_else(unauthenticated)
    }

    /// Before what a stolen token must not be enough to do.
    pub(crate) async fn confirm_password(
        &self,
        account: &Account,
        password: String,
        client: IpAddr,
    ) -> Result<(), ApiError> {
        if !password::is_usable(&account.password) {
            return Err(ApiError::new(
                StatusCode::CONFLICT,
                "no_password",
                "This account has no password.",
            ));
        }
        // The token must not be enough to guess it either. No username has this form.
        let attempt = format!("\0{}", account.id);
        self.count_attempt(client, &attempt)?;
        let is_right = self
            .check_password(password, account.password.clone())
            .await?;
        if is_right != Ok(true) {
            return Err(refused());
        }
        self.forgive_attempt(client, &attempt);
        Ok(())
    }

    /// Every session of the account ends, since a password is often changed after a theft.
    pub(crate) async fn replace_password(
        &self,
        mut account: Account,
        password: String,
        iterations: u32,
        client: IpAddr,
    ) -> Result<Account, ApiError> {
        let encoded = self.hash_password(password, iterations).await?;
        let changed = sqlx::query(AssertSqlSafe(self.sql().change_password.as_str()))
            .bind(&account.id)
            .bind(&account.password)
            .bind(&encoded)
            .execute(self.pool())
            .await
            .map_err(failed)?;
        if changed.rows_affected() == 0 {
            return Err(refused()); // changed elsewhere in the meantime
        }
        tracing::info!(%client, user = account.id, "password changed");
        account.password = encoded;
        Ok(account)
    }
}

pub(crate) async fn route(
    State(auth): State<Auth>,
    headers: HeaderMap,
    extensions: Extensions,
    ApiJson(change): ApiJson<Change>,
) -> Result<Response, ApiError> {
    let iterations = auth.iterations().ok_or_else(ApiError::not_found)?;
    let client = auth.client(&headers, &extensions);
    let Owner { username, account } = auth.owner(&headers).await?;
    auth.confirm_password(&account, change.current_password, client)
        .await?;
    check_password(&change.new_password, &username)?;
    let account = auth
        .replace_password(account, change.new_password, iterations, client)
        .await?;
    // The session that asked for it had passed the second factor.
    let tokens = auth.new_session(account, client).await?;
    Ok(secret(SignedIn::Open(tokens)))
}
