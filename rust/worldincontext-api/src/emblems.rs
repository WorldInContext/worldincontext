use axum::Json;
use axum::extract::State;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::indicators::{Bound, Period};
use crate::map::parsed;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct EmblemsRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Emblems {
    territory_id: Uuid,
    at: Date,
    /// Flags first, then coats of arms. Empty if none is known: it does not mean that there was
    /// none. Several of a kind can be in use together, or be possible that day.
    emblems: Vec<Emblem>,
}

#[derive(Serialize, ToSchema)]
struct Emblem {
    /// `flag` or `coat-of-arms`. Never present a coat of arms as a flag.
    #[schema(example = "flag")]
    kind: String,
    /// True if it is known to be a proposal or a custom: say so. False does not mean that it is
    /// official.
    is_unofficial: bool,
    /// When it was in use. If a bound is `unknown`, it can be of another time: say so.
    period: Period,
    /// Web page that says so.
    evidence: String,
    image: Image,
}

/// Its author and its licence must be shown with it.
#[derive(Serialize, ToSchema)]
struct Image {
    #[schema(example = "image/png")]
    media_type: String,
    /// The file itself, in base64.
    content: String,
    /// Empty if it is not known.
    author: String,
    #[schema(example = "CC BY-SA 3.0")]
    license: String,
    /// Empty if there is none.
    license_url: String,
    /// Where the original is.
    page_url: String,
    /// Limits other than copyright, such as `insignia` or `nazi`: some countries restrict the
    /// use of these symbols.
    restrictions: Vec<String>,
}

#[derive(Deserialize)]
struct Row {
    kind: String,
    is_unofficial: bool,
    evidence: String,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    media_type: String,
    content: String,
    author: String,
    license: String,
    license_url: String,
    page_url: String,
    restrictions: String,
}

/// The flags and coats of arms of a territory on a day.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/emblems",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), EmblemsRequest),
    responses(
        (status = 200, body = Emblems),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn emblems(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<EmblemsRequest>,
) -> Result<Json<Emblems>, ApiError> {
    let key = id.to_string();
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot
        .fetch(
            "territory_emblems",
            &[("territory_id", &key), ("valid_at", &request.at)],
        )
        .await?;
    Ok(Json(Emblems {
        territory_id: id,
        at: parsed(&request.at)?,
        emblems: rows.into_iter().map(emblem).collect(),
    }))
}

fn emblem(row: Row) -> Emblem {
    let restrictions = row.restrictions.split('|').map(str::trim);
    Emblem {
        kind: row.kind,
        is_unofficial: row.is_unofficial,
        period: Period {
            from: Bound {
                earliest: row.valid_from_earliest,
                latest: row.valid_from_latest,
                precision: row.valid_from_precision,
            },
            to: Bound {
                earliest: row.valid_to_earliest,
                latest: row.valid_to_latest,
                precision: row.valid_to_precision,
            },
            certainly_valid: row.certainly_valid,
        },
        evidence: row.evidence,
        image: Image {
            media_type: row.media_type,
            content: row.content,
            author: row.author,
            license: row.license,
            license_url: row.license_url,
            page_url: row.page_url,
            restrictions: restrictions
                .filter(|word| !word.is_empty())
                .map(Into::into)
                .collect(),
        },
    }
}
