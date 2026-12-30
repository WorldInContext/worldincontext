//! The menu of the application: every subject, in the line and the sector where readers find it.

use axum::Json;
use axum::extract::State;
use django_rust_bridge::{ApiError, Bridge};
use serde::{Deserialize, Serialize};
use utoipa::ToSchema;

/// What can be looked at, whatever the day and the place.
#[derive(Serialize, ToSchema)]
pub struct Topics {
    /// In the order to show them. Group them by `line`, then by `sector`.
    topics: Vec<Topic>,
}

#[derive(Serialize, Deserialize, ToSchema)]
struct Topic {
    /// What it is about, then which one if there are several: `indicator:` and a code of
    /// `/v1/indicators`, `infrastructure:` and one of `/v1/infrastructure-kinds`, `heritage:` and
    /// one of `/v1/heritage`, `event:` and a category of `/v1/events`. Ignore one you do not know.
    #[schema(example = "infrastructure:roads")]
    code: String,
    #[schema(example = "Routes")]
    name: String,
    #[schema(example = "Transports et réseaux")]
    sector: String,
    /// `geography`, `history`, `politics`, `economy`, `society`, `nature`, `networks` or
    /// `culture`.
    #[schema(example = "networks")]
    line: String,
    /// False if nothing is known yet, for any country. It can still be on the map.
    is_known: bool,
}

/// The lines of the application, with their sectors and their subjects.
#[utoipa::path(
    get,
    path = "/v1/topics",
    responses(
        (status = 200, body = Topics),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn topics(State(bridge): State<Bridge>) -> Result<Json<Topics>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let topics = snapshot.fetch("topics", &[]).await?;
    Ok(Json(Topics { topics }))
}
