//! What the user who is signed in chose in the application.

use axum::extract::State;
use axum::http::{HeaderMap, StatusCode, header};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use django_rust_bridge::{ApiError, ApiJson};
use serde::Deserialize;
use serde_json::{Map, Value, json};
use sqlx::AssertSqlSafe;

use crate::session::{Auth, failed};

/// Only the application knows what the values mean, and which ones it uses by default.
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Preferences {
    appearance: Map<String, Value>,
}

pub(crate) fn routes() -> Router<Auth> {
    Router::new().route("/v1/auth/preferences", get(read).post(save))
}

/// Null as long as the user has not chosen anything.
async fn read(State(auth): State<Auth>, headers: HeaderMap) -> Result<Response, ApiError> {
    let owner = auth.owner(&headers).await?;
    let saved: Option<String> = sqlx::query_scalar(AssertSqlSafe(auth.sql().appearance.as_str()))
        .bind(&owner.account.id)
        .fetch_optional(auth.pool())
        .await
        .map_err(failed)?;
    // Always valid: PostgreSQL has read it.
    let appearance: Value = saved
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default();
    let body = Json(json!({ "appearance": appearance }));
    Ok(([(header::CACHE_CONTROL, "no-store")], body).into_response())
}

async fn save(
    State(auth): State<Auth>,
    headers: HeaderMap,
    ApiJson(body): ApiJson<Preferences>,
) -> Result<StatusCode, ApiError> {
    let owner = auth.owner(&headers).await?;
    let appearance = Value::Object(body.appearance).to_string();
    // PostgreSQL cannot keep this character.
    if appearance.contains("\\u0000") {
        return Err(ApiError::new(
            StatusCode::UNPROCESSABLE_ENTITY,
            "invalid_appearance",
            "A text holds a null character.",
        ));
    }
    sqlx::query(AssertSqlSafe(auth.sql().save_appearance.as_str()))
        .bind(&owner.account.id)
        .bind(appearance)
        .execute(auth.pool())
        .await
        .map_err(failed)?;
    Ok(StatusCode::NO_CONTENT)
}
