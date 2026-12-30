use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{TERRITORY, now, openings};
use crate::indicators::{Figure, figures, on_maps};
use crate::map::parsed;
use crate::names::{OtherName, other_names};

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct ProfileRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-01-01")]
    at: String,
    /// Language of the names, as a BCP 47 tag.
    #[param(example = "fr")]
    language: String,
}

#[derive(Serialize, ToSchema)]
pub struct Profile {
    territory_id: Uuid,
    at: Date,
    language: String,
    /// See the names of the map.
    names: Vec<String>,
    /// See the other names of the map.
    other_names: Vec<OtherName>,
    /// Every published indicator, in the order of `/v1/indicators`.
    indicators: Vec<IndicatorFigures>,
}

#[derive(Serialize, ToSchema)]
struct IndicatorFigures {
    /// Code of the indicator: see `/v1/indicators`.
    #[schema(example = "population")]
    indicator: String,
    /// Set when all the figures of this territory end before the day asked: the last day with
    /// one. The figures are those of that day: say that they are old.
    last_day: Option<Date>,
    /// One per series, those of the reference first, then in the order of trust of the sources.
    /// Sources, populations and units differ: never add or average them. Empty if there is no
    /// figure on that day: say so.
    figures: Vec<Figure>,
}

#[derive(Deserialize)]
struct NameRow {
    name: String,
}

/// The profile of a territory, with its figures and their sources.
///
/// It opens when the map says so with `opens_profile`: when at least one indicator has figures
/// for that day, or only older ones. The answer is the same for a territory that does not exist,
/// has no data, or has data that is not public.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), ProfileRequest),
    responses(
        (status = 200, body = Profile),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`profile_unavailable`"),
    ),
    security(("bearer" = []))
)]
pub async fn profile(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<ProfileRequest>,
) -> Result<Json<Profile>, ApiError> {
    let key = id.to_string();
    let now = now();
    let mut snapshot = bridge.engine().snapshot().await?;
    let mut open = openings(
        &mut snapshot,
        TERRITORY,
        std::slice::from_ref(&key),
        &request.at,
        &now,
    )
    .await?
    .remove(&key)
    .ok_or_else(|| {
        ApiError::new(
            StatusCode::NOT_FOUND,
            "profile_unavailable",
            "This profile cannot be opened for this day.",
        )
    })?;
    let mut found = figures(&mut snapshot, TERRITORY, &key, &request.at, &now)
        .await?
        .remove(&key)
        .unwrap_or_default();
    let indicators = on_maps(&mut snapshot).await?.into_iter();
    let indicators = indicators.map(|indicator| IndicatorFigures {
        last_day: open.remove(&indicator.code).flatten(),
        figures: found.remove(&indicator.code).unwrap_or_default(),
        indicator: indicator.code,
    });
    let indicators = indicators.collect();

    let names: Vec<NameRow> = snapshot
        .fetch(
            "territory_names",
            &[
                ("territory_id", &key),
                ("valid_at", &request.at),
                ("language", &request.language),
            ],
        )
        .await?;
    let other_names = other_names(
        &mut snapshot,
        &request.at,
        &request.language,
        std::slice::from_ref(&key),
    )
    .await?
    .remove(&id)
    .unwrap_or_default();
    Ok(Json(Profile {
        territory_id: id,
        at: parsed(&request.at)?,
        language: request.language,
        names: names.into_iter().map(|row| row.name).collect(),
        other_names,
        indicators,
    }))
}
