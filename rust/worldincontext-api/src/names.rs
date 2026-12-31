use std::collections::BTreeMap;

use rust_django_bridge::query_engine::{Error, Snapshot};
use serde::{Deserialize, Serialize};
use utoipa::ToSchema;
use uuid::Uuid;

/// A name in another language than the one asked.
#[derive(Clone, Debug, Serialize, ToSchema)]
pub struct OtherName {
    /// BCP 47 tag.
    #[schema(example = "en")]
    language: String,
    #[schema(example = "Kingdom of France")]
    name: String,
}

#[derive(Deserialize)]
struct Row {
    territory_id: Uuid,
    language: String,
    name: String,
}

/// The names to fall back on, for those of `territories` without a name in `language` that day.
pub async fn other_names(
    snapshot: &mut Snapshot<'_>,
    day: &str,
    language: &str,
    territories: &[String],
) -> Result<BTreeMap<Uuid, Vec<OtherName>>, Error> {
    let parameters = [("valid_at", day), ("language", language)];
    let rows: Vec<Row> = snapshot
        .fetch_among(
            "territory_other_names",
            &parameters,
            "territory_id",
            territories,
        )
        .await?;
    let mut found: BTreeMap<Uuid, Vec<OtherName>> = BTreeMap::new();
    for row in rows {
        found.entry(row.territory_id).or_default().push(OtherName {
            language: row.language,
            name: row.name,
        });
    }
    Ok(found)
}
