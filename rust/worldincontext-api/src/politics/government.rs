use std::collections::HashMap;

use axum::Json;
use axum::extract::State;
use django_rust_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};
use uuid::Uuid;

use crate::coverage::{TERRITORY, now};
use crate::indicators::{Bound, Period, Source};
use crate::map::parsed;
use crate::sources::Sources;

/// The domain of the coverage and of the rules that rank the sources.
const DOMAIN: &str = "government";

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct GovernmentRequest {
    /// Day to show.
    #[param(value_type = Date, example = "1980-06-01")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Government {
    territory_id: Uuid,
    at: Date,
    /// In the order to show them. Empty if no source says who was in charge: it does not mean
    /// that nobody was.
    offices: Vec<Office>,
}

#[derive(Serialize, ToSchema)]
struct Office {
    /// Kind of office: `head-of-state`, `head-of-government`, `government-member`, `mayor`…
    /// New ones can appear: show `role_name` for those that you do not know.
    #[schema(example = "head-of-state")]
    role: String,
    /// In French.
    #[schema(example = "Chef de l'État")]
    role_name: String,
    /// Tells apart two offices of the same role. Usually empty.
    code: String,
    /// True if several people normally hold it together, such as the members of a government.
    /// If it is false and there are several holders, they do not have to be right together: the
    /// sources disagree, or the day is in an uncertain transition.
    is_shared: bool,
    /// Those of the source trusted first, then those that only other sources name.
    holders: Vec<Holder>,
}

#[derive(Serialize, ToSchema)]
struct Holder {
    /// The same in every office and on every day.
    person_id: Uuid,
    #[schema(example = "Valéry Giscard d'Estaing")]
    name: String,
    /// What to ask `/v1/people/{scheme}/{code}/career` for. Null if no career is known by then.
    career: Option<CareerCode>,
    /// What each source says of this person in this office, the one trusted first at the top.
    /// Several sources for one person confirm each other.
    terms: Vec<Term>,
}

#[derive(Clone, Deserialize, Serialize, ToSchema)]
struct CareerCode {
    #[schema(example = "wikidata")]
    scheme: String,
    #[schema(example = "Q2124")]
    code: String,
}

#[derive(Deserialize)]
struct CareerRow {
    person_id: Uuid,
    #[serde(flatten)]
    career: CareerCode,
}

#[derive(Serialize, ToSchema)]
struct Term {
    /// Title or portfolio in the words of the source, so in its language. Often empty.
    title: String,
    /// Where the person was elected. Often empty.
    constituency: String,
    /// Time in office.
    period: Period,
    /// Why the term ended, in the words of the source. Often empty.
    end_reason: String,
    /// A web page that shows this very term. Often empty: `source.url` then helps.
    evidence: String,
    /// Among the sources of this office: `reference`, `enrichment` or `validation`.
    #[schema(example = "reference")]
    role: String,
    source: Source,
}

#[derive(Deserialize)]
struct Row {
    role: String,
    role_name: String,
    office_id: i64,
    office_code: String,
    is_shared: bool,
    person_id: Uuid,
    person_name: String,
    title: String,
    constituency: String,
    end_reason: String,
    evidence: String,
    valid_from_earliest: Option<Date>,
    valid_from_latest: Option<Date>,
    valid_from_precision: String,
    valid_to_earliest: Option<Date>,
    valid_to_latest: Option<Date>,
    valid_to_precision: String,
    certainly_valid: bool,
    source: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
}

/// Who was in charge of a territory on a day: a country, a region or a town.
///
/// The answer is the same, without any office, for a territory that does not exist, that has no
/// data, or whose data is not public.
#[utoipa::path(
    get,
    path = "/v1/territories/{id}/government",
    params(("id" = Uuid, Path, description = "`territory_id` on the map"), GovernmentRequest),
    responses(
        (status = 200, body = Government),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn government(
    State(bridge): State<Bridge>,
    ApiPath(id): ApiPath<Uuid>,
    ApiQuery(request): ApiQuery<GovernmentRequest>,
) -> Result<Json<Government>, ApiError> {
    let key = id.to_string();
    let subject = [("subject_kind", TERRITORY), ("subject_key", key.as_str())];
    let on = |day| [subject[0], subject[1], (day, request.at.as_str())];
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot.fetch("office_holders", &on("valid_at")).await?;
    let careers: Vec<CareerRow> = snapshot.fetch("leader_careers", &on("day")).await?;
    let careers = careers
        .into_iter()
        .map(|row| (row.person_id, row.career))
        .collect();
    let sources = Sources::fetch(&mut snapshot, DOMAIN, &key, &request.at, &now()).await?;
    // The rows are sorted by office.
    let mut offices: Vec<(i64, Vec<Row>)> = Vec::new();
    for row in rows {
        match offices.last_mut() {
            Some((office, rows)) if *office == row.office_id => rows.push(row),
            _ => offices.push((row.office_id, vec![row])),
        }
    }
    Ok(Json(Government {
        territory_id: id,
        at: parsed(&request.at)?,
        offices: offices
            .into_iter()
            .filter_map(|(_, rows)| office(rows, &sources, &careers))
            .collect(),
    }))
}

/// One office from its rows, or nothing if none of them is published.
fn office(
    rows: Vec<Row>,
    sources: &Sources,
    careers: &HashMap<Uuid, CareerCode>,
) -> Option<Office> {
    let mut office: Option<Office> = None;
    for (row, role) in sources.ranked(rows, |row| &row.source) {
        let office = office.get_or_insert_with(|| Office {
            role: row.role.clone(),
            role_name: row.role_name.clone(),
            code: row.office_code.clone(),
            is_shared: row.is_shared,
            holders: Vec::new(),
        });
        let person = row.person_id;
        let known = office.holders.iter().position(|h| h.person_id == person);
        let index = known.unwrap_or_else(|| {
            office.holders.push(Holder {
                person_id: person,
                name: row.person_name.clone(),
                career: careers.get(&person).cloned(),
                terms: Vec::new(),
            });
            office.holders.len() - 1
        });
        office.holders[index].terms.push(term(row, role, sources));
    }
    office
}

fn term(row: Row, role: String, sources: &Sources) -> Term {
    Term {
        title: row.title,
        constituency: row.constituency,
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
        end_reason: row.end_reason,
        evidence: row.evidence,
        role,
        source: Source {
            authority: sources.authority(&row.source),
            code: row.source,
            name: row.source_name,
            publisher: row.source_publisher,
            url: row.source_url,
            license: row.source_license,
        },
    }
}
