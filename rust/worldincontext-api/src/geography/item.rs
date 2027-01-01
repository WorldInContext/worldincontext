//! The item of a territory in Wikidata, which leads to its articles in every language.

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::map::parsed;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ItemRequest {
    /// Day to show: a country can have had another item under a former regime.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct TerritoryItem {
    territory_id: Uuid,
    at: Date,
    /// Its page is `https://www.wikidata.org/wiki/{wikidata}`, the same in every language. Null if
    /// it is not known for sure.
    #[schema(example = "Q142")]
    wikidata: Option<String>,
}

#[derive(Deserialize)]
struct Row {
    wikidata: String,
}

/// The Wikidata item of a territory on a day.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/wikidata",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), ItemRequest),
    responses(
        (status = 200, body = TerritoryItem),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn item(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<ItemRequest>,
) -> Result<Json<TerritoryItem>, ApiError> {
    let key = id.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot
        .fetch(
            "territory_item",
            &[("territory_id", &key), ("valid_at", &request.at)],
        )
        .await?;
    Ok(Json(TerritoryItem {
        territory_id: id,
        at: parsed(&request.at)?,
        wikidata: rows.into_iter().next().map(|row| row.wikidata),
    }))
}
