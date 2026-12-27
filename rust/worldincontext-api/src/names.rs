use std::collections::BTreeMap;

use django_rust_bridge::query_engine::{Error, Snapshot};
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

/// The names to fall back on, for the territories without a name in `language` on that day.
pub async fn other_names(
    snapshot: &mut Snapshot<'_>,
    day: &str,
    language: &str,
    territory: Option<&str>,
) -> Result<BTreeMap<Uuid, Vec<OtherName>>, Error> {
    let mut parameters = vec![("valid_at", day), ("language", language)];
    parameters.extend(territory.map(|id| ("territory_id", id)));
    let rows: Vec<Row> = snapshot.fetch("territory_other_names", &parameters).await?;
    let mut found: BTreeMap<Uuid, Vec<OtherName>> = BTreeMap::new();
    for row in rows {
        found.entry(row.territory_id).or_default().push(OtherName {
            language: row.language,
            name: row.name,
        });
    }
    Ok(found)
}
