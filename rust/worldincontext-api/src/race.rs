//! The figures of every country, year after year, to see who overtakes whom.

use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use django_rust_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{OPEN_PROFILE, TERRITORY, now};
use crate::indicators::{as_published, check_published};
use crate::map::{FigureSource, known_perspective, parsed};
use crate::names::{OtherName, other_names};

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct RaceRequest {
    /// Code of an indicator that `is_yearly`, from `/v1/indicators`. Another one has no race.
    #[param(example = "population")]
    indicator: String,
    /// Key of the viewpoint on borders, that says which countries exist.
    #[param(example = "demo")]
    perspective: String,
    /// Day of the map whose countries are ranked, on every year. Normally today: those of today
    /// are then followed through time.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
    /// Language of the names, as a BCP 47 tag.
    #[param(example = "fr")]
    language: String,
}

/// One figure for each country and year: the one that the map shows on 1 July. Rank them to draw
/// the race.
#[derive(Serialize, ToSchema)]
pub struct Race {
    at: Date,
    indicator: String,
    /// First year of the race. It starts and ends when at least a quarter as many countries have a
    /// figure as in the best year: a country alone would always win. Null without any figure.
    #[schema(example = 1960)]
    from: Option<i64>,
    /// Last year, included.
    #[schema(example = 2025)]
    to: Option<i64>,
    /// Those with at least one figure in these years, by identifier.
    countries: Vec<Runner>,
    /// The sources of these figures. Always show them.
    sources: Vec<FigureSource>,
}

#[derive(Serialize, ToSchema)]
struct Runner {
    territory_id: Uuid,
    /// As on the map: usually one name.
    names: Vec<String>,
    /// Only when `names` is empty: the names known in other languages.
    other_names: Vec<OtherName>,
    /// One for each year from `from` to `to`: exact numbers, in strings, in the unit of the
    /// indicator. Null when there is none: the country does not run that year, and is never last.
    #[schema(example = json!([null, "53731387"]))]
    values: Vec<Option<String>>,
    /// The years whose value is a projection, not a measure.
    projected: Vec<i64>,
}

#[derive(Deserialize)]
struct CountryRow {
    territory_id: Uuid,
    names: Vec<String>,
}

#[derive(Deserialize)]
struct FigureRow {
    subject_key: String,
    year: i64,
    value: String,
    value_decimals: Option<usize>,
    status: String,
    source: String,
}

/// The figures of all the countries of a map, year after year.
#[utoipa::path(
    get,
    path = "/v1/race",
    params(RaceRequest),
    responses(
        (status = 200, body = Race),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective` or `unknown_indicator`"),
    ),
    security(("bearer" = []))
)]
pub async fn race(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<RaceRequest>,
) -> Result<Json<Race>, ApiError> {
    let at = parsed(&request.at)?;
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    check_published(&mut snapshot, &request.indicator).await?;
    let countries: Vec<CountryRow> = snapshot
        .fetch(
            "race_countries",
            &[
                ("valid_at", &request.at),
                ("perspective", &request.perspective),
                ("language", &request.language),
            ],
        )
        .await?;
    let keys: Vec<_> = countries
        .iter()
        .map(|country| country.territory_id.to_string())
        .collect();
    let now = now();
    let mut figures: Vec<FigureRow> = snapshot
        .fetch_among(
            "race",
            &[
                ("indicator", &request.indicator),
                ("subject_kind", TERRITORY),
                ("at", &now),
                ("capability", OPEN_PROFILE),
            ],
            "subject_key",
            &keys,
        )
        .await?;
    let years = years(figures.iter().map(|figure| figure.year));
    figures.retain(|figure| years.is_some_and(|(from, to)| (from..=to).contains(&figure.year)));

    let used: BTreeSet<_> = figures.iter().map(|figure| figure.source.clone()).collect();
    let mut sources: Vec<FigureSource> = snapshot
        .fetch("indicator_sources", &[("indicator", &request.indicator)])
        .await?;
    sources.retain(|source| used.contains(&source.code));
    let mut others = other_names(&mut snapshot, &request.at, &request.language, &keys).await?;
    let mut found: BTreeMap<String, Vec<FigureRow>> = BTreeMap::new();
    for figure in figures {
        let own = found.entry(figure.subject_key.clone()).or_default();
        own.push(figure);
    }
    let (from, to) = years.unzip();
    let countries = countries.into_iter().filter_map(|country| {
        let figures = found.remove(&country.territory_id.to_string())?;
        let (from, to) = years?;
        let mut values = vec![None; usize::try_from(to - from + 1).ok()?];
        let mut projected = Vec::new();
        for figure in figures {
            if figure.status == "forecast" {
                projected.push(figure.year);
            }
            let place = usize::try_from(figure.year - from).ok()?;
            values[place] = Some(as_published(&figure.value, figure.value_decimals));
        }
        Some(Runner {
            territory_id: country.territory_id,
            names: country.names,
            other_names: others.remove(&country.territory_id).unwrap_or_default(),
            values,
            projected,
        })
    });
    Ok(Json(Race {
        at,
        indicator: request.indicator,
        from,
        to,
        countries: countries.collect(),
        sources,
    }))
}

/// The first and the last year when enough countries have a figure. `figures` has the year of each.
fn years(figures: impl Iterator<Item = i64>) -> Option<(i64, i64)> {
    let mut counts: BTreeMap<i64, usize> = BTreeMap::new();
    for year in figures {
        *counts.entry(year).or_default() += 1;
    }
    let best = counts.values().max()?;
    let mut enough = counts.iter().filter(|(_, count)| *count * 4 >= *best);
    let first = *enough.next()?.0;
    Some((first, enough.next_back().map_or(first, |(year, _)| *year)))
}

#[cfg(test)]
mod tests {
    use super::years;

    #[test]
    fn a_country_alone_does_not_race() {
        // One country since 1900, eight from 1950 to 1952, then two, then one again.
        let mut figures: Vec<_> = (1900..=1954).collect();
        for year in 1950..=1952 {
            figures.extend([year; 7]);
        }
        figures.push(1953);
        assert_eq!(years(figures.into_iter()), Some((1950, 1953)));
        assert_eq!(years([1980].into_iter()), Some((1980, 1980)));
        assert_eq!(years(std::iter::empty()), None);
    }
}
