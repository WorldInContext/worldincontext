//! Which sources may be shown on a territory, and which one is trusted first.

use std::collections::{BTreeMap, BTreeSet};

use django_rust_bridge::query_engine::{Error, Snapshot};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::ToSchema;

use crate::coverage::{OPEN_PROFILE, TERRITORY};

/// Period of a figure, a term of office or works: `from` is included, `to` is not.
#[derive(Serialize, ToSchema)]
pub struct Period {
    pub from: Bound,
    pub to: Bound,
    /// False when it is only possibly valid on the day asked.
    pub certainly_valid: bool,
}

/// A date known more or less precisely. Both dates are null if it is `open` or `unknown`.
#[derive(Serialize, ToSchema)]
pub struct Bound {
    pub earliest: Option<Date>,
    pub latest: Option<Date>,
    /// `day`, `month`, `year`, `decade`, `century`, `approximate`, `open` or `unknown`.
    pub precision: String,
}

#[derive(Serialize, ToSchema)]
pub struct Source {
    pub code: String,
    pub name: String,
    pub publisher: String,
    /// Empty if there is none.
    pub url: String,
    /// Empty if it is not known.
    pub license: String,
    /// For this domain and territory: `official`, `international`, `community`, or null if it was
    /// not said. The reference is not always official: check before calling it so.
    #[schema(example = "official")]
    pub authority: Option<String>,
}

#[derive(Deserialize)]
struct SourceRow {
    code: String,
}

/// The place of a source, in the order in which sources are trusted.
#[derive(Deserialize)]
struct RuleRow {
    code: String,
    authority: String,
    support: String,
    position: i64,
    authority_rank: i64,
}

/// The sources of one domain on one territory and one day.
pub struct Sources {
    published: BTreeSet<String>,
    rules: BTreeMap<String, RuleRow>,
}

impl Sources {
    pub async fn fetch(
        snapshot: &mut Snapshot<'_>,
        domain: &str,
        key: &str,
        day: &str,
        now: &str,
    ) -> Result<Self, Error> {
        let subject = [
            ("domain", domain),
            ("subject_kind", TERRITORY),
            ("subject_key", key),
        ];
        let mut parameters = subject.to_vec();
        parameters.extend([("day", day), ("at", now), ("capability", OPEN_PROFILE)]);
        let published: Vec<SourceRow> = snapshot.fetch("published_sources", &parameters).await?;
        let rules: Vec<RuleRow> = snapshot.fetch("source_rules", &subject).await?;
        Ok(Self {
            published: published.into_iter().map(|row| row.code).collect(),
            rules: rules
                .into_iter()
                .map(|rule| (rule.code.clone(), rule))
                .collect(),
        })
    }

    pub fn authority(&self, code: &str) -> Option<String> {
        self.rules.get(code).map(|rule| rule.authority.clone())
    }

    /// The published rows in the order of trust of their sources, with their roles.
    ///
    /// Another source may have rows that are recorded but not published, or reserved. The first
    /// source that has a row is the reference. Same order as `SourceRanking` in
    /// django-data-coverage: sources without a rule come last.
    pub fn ranked<T>(&self, rows: Vec<T>, code: impl Fn(&T) -> &str) -> Vec<(T, String)> {
        let mut rows = rows;
        rows.retain(|row| self.published.contains(code(row)));
        let place = |code: &str| {
            let rule = self.rules.get(code);
            (
                rule.is_none(),
                rule.map(|rule| (rule.position, rule.authority_rank)),
            )
        };
        // Stable, so the rows of one source keep their order.
        rows.sort_by(|a, b| {
            let (a, b) = (code(a), code(b));
            (place(a), a).cmp(&(place(b), b))
        });
        let reference = rows.first().map(|row| code(row).to_owned());
        rows.into_iter()
            .map(|row| {
                let role = if Some(code(&row)) == reference.as_deref() {
                    "reference"
                } else {
                    self.rules
                        .get(code(&row))
                        .map_or("enrichment", |rule| &rule.support)
                };
                let role = role.to_owned();
                (row, role)
            })
            .collect()
    }
}
