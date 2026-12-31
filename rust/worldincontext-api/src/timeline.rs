use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};

use crate::coverage::{OPEN_PROFILE, TERRITORY, now};
use crate::indicators::check_published;
use crate::map::known_perspective;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct TimelineRequest {
    /// Key of the viewpoint on borders: see the query `perspectives`.
    #[param(example = "demo")]
    perspective: String,
    /// Code of an indicator, from `/v1/indicators`. Without it, only the borders are described.
    #[param(example = "population")]
    indicator: Option<String>,
}

/// The days worth offering to the user.
#[derive(Serialize, ToSchema)]
pub struct Timeline {
    /// First day with borders. Null if the perspective has none.
    first_day: Option<Date>,
    /// Last day with borders. Null if some are still valid.
    last_day: Option<Date>,
    /// Day to show first: the most recent one when most territories with figures have one.
    /// Null if there are none.
    start_day: Option<Date>,
    /// When at least one territory has a figure, from the oldest. They do not touch each other.
    figures: Vec<DayRange>,
}

#[derive(Deserialize)]
struct BorderPeriod {
    first_day: Option<Date>,
    last_day: Option<Date>,
}

/// `from` is included, `to` is not. Null if there is no limit on that side.
#[derive(Debug, PartialEq, Serialize, ToSchema)]
struct DayRange {
    from: Option<Date>,
    to: Option<Date>,
}

#[derive(Deserialize)]
struct FigurePeriod {
    valid_from: Option<Date>,
    valid_to: Option<Date>,
}

#[derive(Deserialize)]
struct StartDay {
    day: Date,
}

/// The period that the map covers, and when the indicator has figures.
#[utoipa::path(
    get,
    path = "/v1/timeline",
    params(TimelineRequest),
    responses(
        (status = 200, body = Timeline),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
        (status = 404, body = crate::ErrorBody, description = "`unknown_perspective` or `unknown_indicator`"),
    ),
    security(("bearer" = []))
)]
pub async fn timeline(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<TimelineRequest>,
) -> Result<Json<Timeline>, ApiError> {
    let mut snapshot = bridge.engine().snapshot().await?;
    known_perspective(&mut snapshot, &request.perspective).await?;
    let borders: Vec<BorderPeriod> = snapshot
        .fetch("border_period", &[("perspective", &request.perspective)])
        .await?;
    let mut periods: Vec<FigurePeriod> = Vec::new();
    let mut start: Vec<StartDay> = Vec::new();
    if let Some(indicator) = &request.indicator {
        check_published(&mut snapshot, indicator).await?;
        let now = now();
        let parameters = [
            ("domain", &**indicator),
            ("subject_kind", TERRITORY),
            ("capability", OPEN_PROFILE),
            ("at", &now),
            ("perspective", &request.perspective),
        ];
        periods = snapshot.fetch("profile_periods", &parameters).await?;
        start = snapshot.fetch("start_day", &parameters).await?;
    }
    let (first_day, last_day) = borders
        .first()
        .map_or((None, None), |row| (row.first_day, row.last_day));
    let ranges = periods.into_iter().map(|row| DayRange {
        from: row.valid_from,
        to: row.valid_to,
    });
    Ok(Json(Timeline {
        first_day,
        last_day,
        start_day: start.first().map(|row| row.day),
        figures: joined(ranges.collect()),
    }))
}

/// Joins the ranges that overlap or follow each other.
fn joined(mut ranges: Vec<DayRange>) -> Vec<DayRange> {
    // `None` sorts first, which is right for a start without limit.
    ranges.sort_by_key(|range| range.from);
    let mut result: Vec<DayRange> = Vec::new();
    for range in ranges {
        match result.last_mut() {
            Some(last) if last.to.is_none() || range.from <= last.to => {
                if let (Some(end), Some(to)) = (last.to, range.to) {
                    last.to = Some(end.max(to));
                } else {
                    last.to = None;
                }
            }
            _ => result.push(range),
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use time::macros::date;

    use super::*;

    fn range(from: Option<Date>, to: Option<Date>) -> DayRange {
        DayRange { from, to }
    }

    #[test]
    fn ranges_are_joined_when_they_touch() {
        let (a, b, c, d) = (
            Some(date!(1980 - 01 - 01)),
            Some(date!(1981 - 01 - 01)),
            Some(date!(1982 - 01 - 01)),
            Some(date!(1990 - 01 - 01)),
        );
        assert_eq!(
            joined(vec![range(b, c), range(d, None), range(a, b)]),
            [range(a, c), range(d, None)]
        );
        assert_eq!(joined(vec![range(a, d), range(b, c)]), [range(a, d)]);
        assert_eq!(
            joined(vec![range(b, None), range(c, d), range(None, a)]),
            [range(None, a), range(b, None)]
        );
    }
}
