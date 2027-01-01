//! What ties a country to the others: alliances, sanctions, trade, aid, migration. And who owns
//! the media and the monuments.

use std::collections::HashMap;

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiPath, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::Date;
use utoipa::{IntoParams, ToSchema};

use crate::coverage::{TERRITORY, now};
use crate::facts::{CitedSource, Period};
use crate::map::parsed;

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct LinksRequest {
    /// Day to show.
    #[param(value_type = Date, example = "2024-06-01")]
    at: String,
    /// BCP 47 language of the names of the territories.
    #[param(example = "fr")]
    language: String,
}

/// The links of a country, an organization, a media, a person or a monument on a day.
#[derive(Serialize, ToSchema)]
pub struct Links {
    at: Date,
    /// In the order to show them. Empty if nothing is recorded: it does not mean that there was
    /// no link.
    groups: Vec<LinkGroup>,
    /// Those of the groups. Always show them: some licences require it.
    sources: Vec<CitedSource>,
}

/// Links of one kind, in one direction, from one source. Never add two groups: what a country
/// sells and what the others say they buy from it can be the same goods.
#[derive(Serialize, ToSchema)]
struct LinkGroup {
    #[schema(example = "exports")]
    kind: String,
    /// Title shared by several kinds. Empty if there is none.
    #[schema(example = "Commerce")]
    theme: String,
    /// What the partners are to the one asked, in French.
    #[schema(example = "Exporte vers")]
    name: String,
    description: String,
    /// Whether the links go from the one asked to its partners.
    is_origin: bool,
    /// Code of the source, among `sources`.
    source: String,
    /// What the values count, such as `USD` or `person`. Empty for links without a value.
    #[schema(example = "USD")]
    unit: String,
    /// What the values are about: the last period known on this day. Always show it: it can be
    /// up to five years older. Null for links without a value, and when each link has its own.
    period: Option<Period>,
    /// Sum of the values below. Null for links without a value, and when each link has its own
    /// period: those of different years must never be added.
    total: Option<i64>,
    /// The largest values first, or in the order of the names.
    links: Vec<Link>,
}

#[derive(Serialize, ToSchema)]
struct Link {
    partner: Partner,
    /// In the words of the source. Often empty.
    title: String,
    /// In the unit of the group. It can be negative, such as an aid that is paid back.
    value: Option<i64>,
    /// How long the link lasts or, with a value, what the value is about: always show it. Null
    /// when the group has a period.
    period: Option<Period>,
    /// A web page that shows this very link. Often empty: the one of the source then helps.
    evidence: String,
}

#[derive(Serialize, ToSchema)]
struct Partner {
    /// `territory`, `organization`, `media`, `person` or `monument`. With `key`, it leads to its own links.
    #[schema(example = "territory")]
    kind: String,
    /// The `territory_id` of the map, or an identifier of the source, such as a Wikidata item.
    key: String,
    /// Name on this day, in the language asked if it is known.
    name: String,
    /// What else is known of it. Only for a company, and for a monument that is on the map on this
    /// day. Null otherwise.
    page: Option<PartnerPage>,
}

#[derive(Clone, Deserialize, Serialize, ToSchema)]
struct PartnerPage {
    /// `companies`, or a topic of the map.
    #[schema(example = "companies")]
    topic: String,
    /// `id` in `/v1/companies`, `/v1/heritage` or `/v1/infrastructures`.
    id: String,
}

#[derive(Deserialize)]
struct PageRow {
    kind: String,
    key: String,
    #[serde(flatten)]
    page: PartnerPage,
}

/// By kind and key of the partner.
type Pages = HashMap<(String, String), PartnerPage>;

#[derive(Deserialize)]
struct Kind {
    code: String,
    name: String,
    reverse_name: String,
    description: String,
    theme: String,
    unit: String,
    keeps_each_last: bool,
}

#[derive(Deserialize)]
struct Name {
    territory_id: String,
    name: String,
}

#[derive(Deserialize)]
struct Row {
    kind: String,
    is_origin: bool,
    source: String,
    partner_kind: String,
    partner_key: String,
    partner_label: String,
    title: String,
    value: Option<i64>,
    evidence: String,
    #[serde(flatten)]
    period: Period,
}

/// What ties a country, or an organization of countries, to the others on a day. For a media or
/// for one of its owners: who owns it, and what it owns. For a monument: who owns, runs, built or
/// sponsors it.
///
/// The answer is the same, without any group, for something that does not exist.
#[utoipa::path(
    get,
    path = "/v1/links/{kind}/{key}",
    params(
        ("kind" = String, Path, description = "`territory`, `organization`, `media`, `person` or `monument`", example = "territory"),
        ("key" = String, Path, description = "`territory_id` on the map, or `key` of a partner"),
        LinksRequest
    ),
    responses(
        (status = 200, body = Links),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn links(
    State(bridge): State<Bridge>,
    ApiPath((party_kind, party_key)): ApiPath<(String, String)>,
    ApiQuery(request): ApiQuery<LinksRequest>,
) -> Result<Json<Links>, ApiError> {
    let at = request.at.as_str();
    let party = [
        ("party_kind", party_kind.as_str()),
        ("party_key", party_key.as_str()),
        ("valid_at", at),
    ];
    let day = [("valid_at", at), ("language", request.language.as_str())];
    let mut snapshot = bridge.engine().snapshot().await?;
    let rows: Vec<Row> = snapshot.fetch("links", &party).await?;
    let kinds: Vec<Kind> = snapshot.fetch("link_kinds", &[]).await?;
    let names: Vec<Name> = snapshot.fetch("link_names", &day).await?;
    let sources: Vec<CitedSource> = snapshot.fetch("link_sources", &[]).await?;
    let pages = if rows.iter().any(|row| has_page(&row.partner_kind)) {
        let now = now();
        let parameters = [party[0], party[1], party[2], ("at", &now)];
        snapshot.fetch("link_pages", &parameters).await?
    } else {
        Vec::new()
    };
    let groups = grouped(rows, &kinds, &named(names), &paged(pages));
    Ok(Json(Links {
        at: parsed(at)?,
        sources: sources
            .into_iter()
            .filter(|source| groups.iter().any(|group| group.source == source.code))
            .collect(),
        groups,
    }))
}

/// The best name of each territory: they are sorted.
fn named(rows: Vec<Name>) -> HashMap<String, String> {
    let mut names = HashMap::new();
    for row in rows {
        names.entry(row.territory_id).or_insert(row.name);
    }
    names
}

/// Whether the partners of this kind can have a page.
fn has_page(kind: &str) -> bool {
    matches!(kind, "organization" | "monument")
}

/// The best page of each partner: they are sorted.
fn paged(rows: Vec<PageRow>) -> Pages {
    let mut pages = HashMap::new();
    for row in rows {
        pages.entry((row.kind, row.key)).or_insert(row.page);
    }
    pages
}

/// The rows of a group follow each other.
fn grouped(
    rows: Vec<Row>,
    kinds: &[Kind],
    names: &HashMap<String, String>,
    pages: &Pages,
) -> Vec<LinkGroup> {
    let mut groups: Vec<LinkGroup> = Vec::new();
    for row in rows {
        let Some(kind) = kinds.iter().find(|kind| kind.code == row.kind) else {
            continue;
        };
        let same = groups.last().is_some_and(|group| {
            group.kind == row.kind && group.is_origin == row.is_origin && group.source == row.source
        });
        if !same {
            let shared = row.value.filter(|_| !kind.keeps_each_last);
            groups.push(LinkGroup {
                kind: row.kind.clone(),
                theme: kind.theme.clone(),
                name: if row.is_origin {
                    kind.name.clone()
                } else {
                    kind.reverse_name.clone()
                },
                description: kind.description.clone(),
                is_origin: row.is_origin,
                source: row.source.clone(),
                unit: kind.unit.clone(),
                period: shared.map(|_| row.period.clone()),
                total: shared.map(|_| 0),
                links: Vec::new(),
            });
        }
        let group = groups.last_mut().expect("one was just added");
        add(group, row, names, pages);
    }
    for group in &mut groups {
        if group.unit.is_empty() {
            // The names of the day are not those that sorted the rows.
            group.links.sort_by_cached_key(|link| {
                (link.partner.name.to_lowercase(), link.partner.key.clone())
            });
        }
    }
    groups
}

fn add(group: &mut LinkGroup, row: Row, names: &HashMap<String, String>, pages: &Pages) {
    let period = group.period.is_none().then(|| row.period.clone());
    if let Some(period) = period.as_ref().filter(|_| row.value.is_none()) {
        // A source can give two periods that overlap, for one membership.
        let known = group
            .links
            .iter_mut()
            .find(|link| link.partner.key == row.partner_key && link.title == row.title);
        if let Some(link) = known {
            if period.certainly_valid && link.period.as_ref().is_some_and(|p| !p.certainly_valid) {
                link.period = Some(period.clone());
                link.evidence = row.evidence;
            }
            return;
        }
    }
    if let (Some(total), Some(value)) = (&mut group.total, row.value) {
        *total = total.saturating_add(value);
    }
    let name = names
        .get(&row.partner_key)
        .filter(|_| row.partner_kind == TERRITORY)
        .cloned();
    let partner = (row.partner_kind, row.partner_key);
    let page = pages.get(&partner).cloned();
    group.links.push(Link {
        partner: Partner {
            kind: partner.0,
            key: partner.1,
            name: name.unwrap_or(row.partner_label),
            page,
        },
        title: row.title,
        value: row.value,
        period,
        evidence: row.evidence,
    });
}
