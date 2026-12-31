//! When and where a fact is true, and who says it: the same for every subject.

use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::ToSchema;

/// Reference period of a figure, period of works or term of office: `from` is included, `to` is not.
// It is read from the columns of a query, with `serde(flatten)` in the row.
#[derive(Clone, Deserialize, Serialize, ToSchema)]
#[serde(from = "PeriodColumns")]
pub struct Period {
    pub from: Bound,
    pub to: Bound,
    /// False when it is only possibly valid on the day asked.
    pub certainly_valid: bool,
}

/// `from` is included, `to` is not.
// Read as `Period`, by the queries that are not about a day.
#[derive(Clone, PartialEq, Eq, Hash, Deserialize, Serialize, ToSchema)]
#[serde(from = "BoundsColumns")]
pub struct Bounds {
    pub from: Bound,
    pub to: Bound,
}

/// A date known more or less precisely. Both dates are null if it is `open` or `unknown`.
#[derive(Clone, PartialEq, Eq, Hash, Serialize, ToSchema)]
pub struct Bound {
    pub earliest: Option<Date>,
    pub latest: Option<Date>,
    /// `day`, `month`, `year`, `decade`, `century`, `approximate`, `open` or `unknown`.
    pub precision: String,
}

#[derive(Deserialize)]
struct BoundsColumns {
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
}

#[derive(Deserialize)]
struct PeriodColumns {
    #[serde(flatten)]
    bounds: Bounds,
    certainly_valid: bool,
}

impl From<BoundsColumns> for Bounds {
    fn from(row: BoundsColumns) -> Self {
        Self {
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
        }
    }
}

impl From<PeriodColumns> for Period {
    fn from(row: PeriodColumns) -> Self {
        Self {
            from: row.bounds.from,
            to: row.bounds.to,
            certainly_valid: row.certainly_valid,
        }
    }
}

/// Who says it, to credit with what comes from there: some licences require it.
#[derive(Deserialize, Serialize, ToSchema)]
pub struct CitedSource {
    pub code: String,
    name: String,
    publisher: String,
    /// Empty if there is none.
    url: String,
    /// Empty if it is not known.
    license: String,
    /// What a reader must know, such as what the source leaves out.
    note: String,
}

/// The longitude and the latitude of a mark. None if one is missing: there is nothing to draw.
pub fn point(longitude: Option<&str>, latitude: Option<&str>) -> Option<[f64; 2]> {
    Some([longitude?.parse().ok()?, latitude?.parse().ok()?])
}
