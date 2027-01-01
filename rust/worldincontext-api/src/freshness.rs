//! How fresh each source is, to say it beside everything that comes from it.

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::ToSchema;

use crate::coverage::now;

#[derive(Serialize, ToSchema)]
pub struct Freshness {
    /// By code. One that is not here is not read by any import: nothing is known of it.
    sources: Vec<FreshSource>,
}

#[derive(Serialize, ToSchema)]
struct FreshSource {
    /// The one that every other route gives.
    #[schema(example = "assemblee-votes")]
    code: String,
    /// What it gives and who publishes it.
    name: String,
    /// When it was last read with success.
    #[schema(value_type = String, format = DateTime)]
    read_at: String,
    /// Day of the copy that the data comes from, when the source could not be reached: always
    /// show it. Null if it comes from the source itself.
    copied_on: Option<Date>,
    /// Whether it should already have been read again.
    is_late: bool,
    /// The texts that credit it, to find it from an answer that only gives such a text, such as
    /// the sources of the borders and of the points. Several sources can have the same one.
    citations: Vec<String>,
    /// What it is about, by code. Computed after each import.
    topics: Vec<FreshTopic>,
}

#[derive(Serialize, ToSchema)]
struct FreshTopic {
    /// Among the topics of `/v1/topics`.
    #[schema(example = "ballots")]
    code: String,
    #[schema(example = "Votes au parlement")]
    name: String,
    /// Last day known for any country. It can be a projection, after today. Null if the data has
    /// no end, or no date.
    last_day: Option<Date>,
}

#[derive(Deserialize)]
struct Row {
    source: String,
    name: String,
    read_at: String,
    copied_on: Option<Date>,
    is_late: bool,
    citations: Vec<String>,
    topic: Option<String>,
    topic_name: Option<String>,
    last_day: Option<Date>,
}

/// How fresh each source is: when it was read, until when it goes, and whether it is a copy.
#[utoipa::path(
    get,
    path = "/v1/freshness",
    responses(
        (status = 200, body = Freshness),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn freshness(State(bridge): State<Bridge>) -> Result<Json<Freshness>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot.fetch("freshness", &[("at", &now())]).await?;
    let mut sources: Vec<FreshSource> = Vec::new();
    // The rows of a source follow each other.
    for row in rows {
        if sources.last().is_none_or(|last| last.code != row.source) {
            sources.push(FreshSource {
                code: row.source,
                name: row.name,
                read_at: row.read_at,
                copied_on: row.copied_on,
                is_late: row.is_late,
                citations: row.citations,
                topics: Vec::new(),
            });
        }
        if let (Some(source), Some(code), Some(name)) =
            (sources.last_mut(), row.topic, row.topic_name)
        {
            source.topics.push(FreshTopic {
                code,
                name,
                last_day: row.last_day,
            });
        }
    }
    Ok(Json(Freshness { sources }))
}
