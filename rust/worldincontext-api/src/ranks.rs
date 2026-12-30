//! The rank of a territory among those of the same map, for each indicator.

use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use axum::http::StatusCode;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{OPEN_PROFILE, TERRITORY, now};
use crate::indicators::published;
use crate::map::{known_perspective, parsed};

/// An older figure stays on the map, but says too little of the day asked to be ranked.
const OLDEST: i32 = 10;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct RanksRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
    /// Key of the viewpoint on borders: the territory is compared with those of this map.
    #[param(example = "demo")]
    perspective: String,
    /// Only compare what this territory is divided into, as on the map.
    within: Option<Uuid>,
}

#[derive(Serialize, ToSchema)]
pub struct Ranks {
    territory_id: Uuid,
    at: Date,
    perspective: String,
    within: Option<Uuid>,
    /// In the order of `/v1/indicators`. Without those for which the territory has no figure to
    /// compare on that day, or only one that ended more than ten years before.
    ranks: Vec<Rank>,
}

#[derive(Serialize, ToSchema)]
struct Rank {
    /// Code of the indicator: see `/v1/indicators`.
    #[schema(example = "population")]
    indicator: String,
    /// 1 for the highest figure, which is not always the best: say what is ranked. Those with the
    /// same figure have the same rank, and the next one comes after all of them.
    #[schema(example = 20)]
    rank: usize,
    /// How many territories have a figure to compare, this one included.
    #[schema(example = 196)]
    among: usize,
    /// How many others have the same rank.
    #[schema(example = 0)]
    tied: usize,
}

#[derive(Deserialize)]
struct Shown {
    territory_id: Uuid,
}

#[derive(Deserialize)]
struct ComparedRow {
    indicator: String,
    subject_key: String,
    value: Option<String>,
    valid_to_latest: Option<Date>,
}

/// Where a territory stands among those of the same map, for each indicator.
///
/// The figures are those of the map on that day: they can be of different years.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/ranks",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), RanksRequest),
    responses(
        (status = 200, body = Ranks),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`, `within_required`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective`"),
    ),
    security(("bearer" = []))
)]
pub async fn ranks(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<RanksRequest>,
) -> Result<Json<Ranks>, ApiError> {
    let at = parsed(&request.at)?;
    let mut snapshot = bridge.engine().snapshot().await?;
    let perspective = known_perspective(&mut snapshot, &request.perspective).await?;
    if perspective.by_parent && request.within.is_none() {
        return Err(ApiError::new(
            StatusCode::BAD_REQUEST,
            "within_required",
            "This perspective is only drawn within one territory.",
        ));
    }
    let within = request.within.map(|id| id.to_string());
    let mut parameters = vec![
        ("valid_at", &*request.at),
        ("perspective", &*request.perspective),
        // The names are not read, but the query asks for their language.
        ("language", ""),
    ];
    parameters.extend(within.as_deref().map(|id| ("within", id)));
    let shown: Vec<Shown> = snapshot.fetch("map_territories", &parameters).await?;
    // A territory can have several shapes on that day.
    let shown: BTreeSet<_> = shown.iter().map(|one| one.territory_id).collect();
    let mut found = BTreeMap::new();
    if shown.contains(&id) {
        let keys: Vec<_> = shown.iter().map(Uuid::to_string).collect();
        let now = now();
        let rows: Vec<ComparedRow> = snapshot
            .fetch_among(
                "compared_figures",
                &[
                    ("subject_kind", TERRITORY),
                    ("day", &request.at),
                    ("at", &now),
                    ("capability", OPEN_PROFILE),
                ],
                "subject_key",
                &keys,
            )
            .await?;
        found = compared(rows, at);
    }
    let key = id.to_string();
    let ranks = published(&mut snapshot)
        .await?
        .into_iter()
        .filter_map(|indicator| rank(indicator.code, &key, &found))
        .collect();
    Ok(Json(Ranks {
        territory_id: id,
        at,
        perspective: request.perspective,
        within: request.within,
        ranks,
    }))
}

/// The value of each territory by indicator: that of its first row, which is the reference.
fn compared(rows: Vec<ComparedRow>, at: Date) -> BTreeMap<String, BTreeMap<String, f64>> {
    let mut found: BTreeMap<String, BTreeMap<String, Option<f64>>> = BTreeMap::new();
    for row in rows {
        let is_recent = row
            .valid_to_latest
            .is_none_or(|end| end.year() + OLDEST >= at.year());
        let value = row.value.filter(|_| is_recent);
        found
            .entry(row.indicator)
            .or_default()
            .entry(row.subject_key)
            // The next source must not take the place of a reference that says nothing.
            .or_insert_with(|| value.and_then(|value| value.parse().ok()));
    }
    let known = |values: BTreeMap<String, Option<f64>>| {
        let values = values.into_iter();
        values
            .filter_map(|(key, value)| Some((key, value?)))
            .collect()
    };
    found
        .into_iter()
        .map(|(indicator, values)| (indicator, known(values)))
        .collect()
}

fn rank(
    indicator: String,
    key: &str,
    found: &BTreeMap<String, BTreeMap<String, f64>>,
) -> Option<Rank> {
    let values = found.get(&indicator)?;
    let own = values.get(key)?;
    let count = |is: fn(&f64, &f64) -> bool| values.values().filter(|one| is(one, own)).count();
    Some(Rank {
        rank: count(|one, own| one > own) + 1,
        tied: count(|one, own| one == own) - 1,
        among: values.len(),
        indicator,
    })
}

#[cfg(test)]
mod tests {
    use time::macros::date;

    use super::{ComparedRow, compared, rank};

    #[test]
    fn the_highest_is_first_and_equals_share_their_rank() {
        let row = |key: &str, value: Option<&str>, end: Option<time::Date>| ComparedRow {
            indicator: "life".into(),
            subject_key: key.into(),
            value: value.map(Into::into),
            valid_to_latest: end,
        };
        let recent = Some(date!(2021 - 01 - 01));
        let rows = vec![
            row("a", Some("9.5"), recent),
            row("b", Some("80.1"), recent),
            row("c", Some("80.10"), None),
            row("d", Some("90"), recent),
            // Another source of the same territory.
            row("d", Some("1"), recent),
            row("missing", None, recent),
            row("missing", Some("99"), recent),
            row("old", Some("99"), Some(date!(2009 - 01 - 01))),
        ];
        let found = compared(rows, date!(2020 - 06 - 01));
        let of = |key: &str| {
            let rank = rank("life".into(), key, &found)?;
            Some((rank.rank, rank.among, rank.tied))
        };
        assert_eq!(of("d"), Some((1, 4, 0)));
        assert_eq!(of("b"), Some((2, 4, 1)));
        assert_eq!(of("c"), Some((2, 4, 1)));
        assert_eq!(of("a"), Some((4, 4, 0)));
        assert_eq!(of("missing"), None);
        assert_eq!(of("old"), None);
    }
}
