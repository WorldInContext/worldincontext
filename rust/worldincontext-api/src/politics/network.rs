//! Who is linked to what: the organizations that several people declare.
//!
//! Only facts that the declarations state. A link never says that an interest weighed on a vote.

use std::collections::{BTreeMap, BTreeSet};

use axum::Json;
use axum::extract::State;
use rust_django_bridge::{ApiError, ApiQuery, Bridge};
use serde::{Deserialize, Serialize};
use time::{Date, Duration};
use unicode_normalization::UnicodeNormalization;
use unicode_normalization::char::is_combining_mark;
use utoipa::{IntoParams, ToSchema};

use crate::map::parsed;

/// Someone who has not voted for so long may have left the chamber.
const RECENT: Duration = Duration::days(120);

/// What people write in place of a name, as [`key`] gives it: legal forms, ways to work, and
/// bodies that each department or town has. Two people who write one of them do not share an
/// organization.
const NOT_NAMES: &[&str] = &[
    "ACTIVITELIBERALE",
    "ADIL",
    "ASSOCIATION",
    "AUCUN",
    "AUCUNE",
    "AUTEUR",
    "AUTOENTREPRENEUR",
    "AUTOENTREPRISE",
    "AVOCAT",
    "CAISSEDESECOLES",
    "CAISSELOCALECREDITAGRICOLE",
    "CCAS",
    "CDCI",
    "CDEN",
    "CENTRECOMMUNALDACTIONSOCIALE",
    "CIAS",
    "COLLEGE",
    "COLLEGEDEPARTEMENTALCONSULTATIFDELACOMMISSIONREGIONALEDUFONDSPOURLEDEVELOPPEMENTDELAVIEASSOCIATIVE",
    "COLLEGES",
    "COMITEDEPARTEMENTALDUTOURISME",
    "COMMISSIONCONSULTATIVEDESSERVICESPUBLICSLOCAUX",
    "COMMISSIONDEPARTEMENTALECONSULTATIVEDESGENSDUVOYAGE",
    "COMMUNE",
    "COMPTETITRES",
    "CONSEILDEPARTEMENTAL",
    "CONSEILDEPARTEMENTALDELACITOYENNETEETDELAUTONOMIE",
    "CONSEILDEPARTEMENTALDELASECURITECIVILE",
    "CONSEILDEPARTEMENTALDELEDUCATIONNATIONALE",
    "CONSEILDEPARTEMENTALDEPREVENTIONDELADELINQUANCEDAIDEAUXVICTIMESETDELUTTECONTRELADROGUELESDERIVESSECTAIRESETLESVIOLENCESFAITESAUXFEMMES",
    "CONSEILMUNICIPAL",
    "CONSEILREGIONAL",
    "EARL",
    "EHPAD",
    "EIRL",
    "ENTREPRENEURINDIVIDUEL",
    "ENTREPRISEINDIVIDUELLE",
    "EURL",
    "FDVA",
    "GAEC",
    "GFA",
    "GFR",
    "GROUPEMENTFONCIERAGRICOLE",
    "GROUPEMENTFORESTIER",
    "HOPITAL",
    "INDEPENDANT",
    "INDIVIDUEL",
    "LIBERAL",
    "LYCEE",
    "MAIRIE",
    "MICROENTREPRENEUR",
    "MICROENTREPRISE",
    "MISSIONLOCALE",
    "MOIMEME",
    "NEANT",
    "OFFICEDETOURISME",
    "PEA",
    "PROFESSIONLIBERALE",
    "SA",
    "SARL",
    "SAS",
    "SASU",
    "SCEA",
    "SCI",
    "SCIFAMILIALE",
    "SCM",
    "SCP",
    "SCPI",
    "SDIS",
    "SELARL",
    "SERVICEDEPARTEMENTALDINCENDIEETDESECOURS",
    "SERVICEDEPARTEMENTALDINCENDIEETDESECOURSSDIS",
    "SICTOM",
    "SMICTOM",
    "SNC",
    "SOCIETECIVILEIMMOBILIERE",
    "TRAVAILLEURINDEPENDANT",
    "UNIVERSITE",
];

/// Legal forms that some people add at the end of a name.
const ENDINGS: &[&str] = &["AG", "NV", "PLC", "SA", "SAS", "SE"];

#[derive(Deserialize, IntoParams)]
#[serde(deny_unknown_fields)]
#[into_params(parameter_in = Query)]
pub struct NetworkRequest {
    /// Day consulted: only what was public by then.
    #[param(value_type = Date, example = "2026-12-18")]
    at: String,
}

#[derive(Serialize, ToSchema)]
pub struct Network {
    at: Date,
    /// First day of the votes that tell who sits in a chamber.
    since: Date,
    /// How many people voted since then and have a public declaration, linked or not.
    declared: usize,
    /// Those with a link, by name.
    people: Vec<NetworkPerson>,
    /// Those that at least two of these people declare, the most declared first.
    organizations: Vec<NetworkOrganization>,
    sources: Vec<NetworkSource>,
}

#[derive(Serialize, ToSchema)]
struct NetworkPerson {
    /// With `code`, identifies the person.
    #[schema(example = "assemblee-nationale")]
    scheme: String,
    code: String,
    name: String,
    /// Where they last voted.
    chamber: String,
    chamber_name: String,
    /// The one of their last vote. Null if it is not known.
    group_name: Option<String>,
    /// `#rrggbb`. Null if it is not known.
    group_color: Option<String>,
}

#[derive(Serialize, ToSchema)]
struct NetworkOrganization {
    /// One of the ways it is declared. It is known by its name only: other spellings than those
    /// with another accent, capital or legal form are separate organizations, and two organizations
    /// with the same name are one.
    #[schema(example = "TotalEnergies")]
    name: String,
    links: Vec<NetworkLink>,
}

#[derive(Serialize, ToSchema, PartialEq, Eq, PartialOrd, Ord)]
struct NetworkLink {
    /// Rank in `people`, from 0.
    person: usize,
    /// `employment`, `consulting`, `leadership`, `shareholding` or `volunteering`.
    #[schema(example = "shareholding")]
    kind: String,
}

#[derive(Serialize, ToSchema, PartialEq, Eq, PartialOrd, Ord)]
struct NetworkSource {
    publisher: String,
    name: String,
    url: String,
    license: String,
    /// See `/v1/freshness`.
    code: String,
}

#[derive(Deserialize)]
struct PersonRow {
    version: i64,
    scheme: String,
    code: String,
    name: String,
    chamber: String,
    chamber_name: String,
    group_name: Option<String>,
    group_color: Option<String>,
    source: String,
    source_name: String,
    source_publisher: String,
    source_url: String,
    source_license: String,
}

#[derive(Deserialize)]
struct InterestRow {
    version: i64,
    kind: String,
    organization: String,
}

/// The organizations that several members of the chambers declare, and these members.
///
/// It states facts, and never that an interest weighed on a vote.
#[utoipa::path(
    get,
    path = "/v1/network",
    params(NetworkRequest),
    responses(
        (status = 200, body = Network),
        (status = 400, body = crate::ErrorBody, description = "`invalid_parameter`"),
        (status = 401, body = crate::ErrorBody, description = "`unauthenticated`"),
    ),
    security(("bearer" = []))
)]
pub async fn network(
    State(bridge): State<Bridge>,
    ApiQuery(request): ApiQuery<NetworkRequest>,
) -> Result<Json<Network>, ApiError> {
    let at = parsed(&request.at)?;
    let since = at.saturating_sub(RECENT);
    let mut snapshot = bridge.engine().snapshot().await?;
    let people = snapshot
        .fetch(
            "parliament_network_people",
            &[("day", &request.at), ("since", &since.to_string())],
        )
        .await?;
    let interests = snapshot
        .fetch("parliament_network_interests", &[("day", &request.at)])
        .await?;
    Ok(Json(linked(at, since, people, interests)))
}

/// An organization while its declarations are read.
#[derive(Default)]
struct Declared {
    /// How often each spelling comes.
    spellings: BTreeMap<String, usize>,
    /// The version of the declaration, and the kind of the interest.
    links: BTreeSet<(i64, String)>,
}

impl Declared {
    fn versions(&self) -> BTreeSet<i64> {
        self.links.iter().map(|(version, _)| *version).collect()
    }
}

fn linked(at: Date, since: Date, rows: Vec<PersonRow>, interests: Vec<InterestRow>) -> Network {
    let known: BTreeSet<i64> = rows.iter().map(|row| row.version).collect();
    let mut found: BTreeMap<String, Declared> = BTreeMap::new();
    for interest in interests {
        let key = key(&interest.organization);
        if !known.contains(&interest.version)
            || key.chars().count() < 2
            || NOT_NAMES.contains(&&*key)
        {
            continue;
        }
        let one = found.entry(key).or_default();
        *one.spellings.entry(interest.organization).or_default() += 1;
        one.links.insert((interest.version, interest.kind));
    }
    found.retain(|_, one| one.versions().len() > 1);

    let kept: BTreeSet<i64> = found.values().flat_map(Declared::versions).collect();
    let declared = rows.len();
    let mut people = Vec::new();
    let mut ranks = BTreeMap::new();
    let mut sources = BTreeSet::new();
    for row in rows {
        if !kept.contains(&row.version) {
            continue;
        }
        ranks.insert(row.version, people.len());
        sources.insert(NetworkSource {
            publisher: row.source_publisher,
            name: row.source_name,
            url: row.source_url,
            license: row.source_license,
            code: row.source,
        });
        people.push(NetworkPerson {
            scheme: row.scheme,
            code: row.code,
            name: row.name,
            chamber: row.chamber,
            chamber_name: row.chamber_name,
            group_name: row.group_name,
            group_color: row.group_color.filter(|color| !color.is_empty()),
        });
    }

    let mut organizations: Vec<_> = found
        .into_values()
        .map(|one| {
            let count = one.versions().len();
            let mut spellings: Vec<_> = one.spellings.into_iter().collect();
            // The most common one, but `Air Liquide` rather than `AIR LIQUIDE`.
            spellings.sort_by_key(|(name, count)| (!is_mixed(name), std::cmp::Reverse(*count)));
            let mut links: Vec<_> = one
                .links
                .into_iter()
                .map(|(version, kind)| NetworkLink {
                    person: ranks[&version],
                    kind,
                })
                .collect();
            links.sort();
            let name = spellings.swap_remove(0).0;
            (count, NetworkOrganization { name, links })
        })
        .collect();
    organizations.sort_by(|(a, one), (b, other)| b.cmp(a).then_with(|| one.name.cmp(&other.name)));
    Network {
        at,
        since,
        declared,
        people,
        organizations: organizations.into_iter().map(|(_, one)| one).collect(),
        sources: sources.into_iter().collect(),
    }
}

/// What two spellings of a name have in common: the letters and digits, without case, accents or
/// the legal form.
fn key(name: &str) -> String {
    let plain: String = name
        .nfd()
        .filter(|char| !is_combining_mark(*char))
        .flat_map(char::to_uppercase)
        .collect();
    let mut words: Vec<_> = plain
        .split(|char: char| !char.is_alphanumeric())
        .filter(|word| !word.is_empty())
        .collect();
    while words.len() > 1 && words.last().is_some_and(|word| ENDINGS.contains(word)) {
        words.pop();
    }
    words.concat()
}

fn is_mixed(name: &str) -> bool {
    name.chars().any(char::is_lowercase) && name.chars().any(char::is_uppercase)
}

#[cfg(test)]
mod tests {
    use time::macros::date;

    use super::*;

    fn person(version: i64) -> PersonRow {
        PersonRow {
            version,
            scheme: "demo".into(),
            code: version.to_string(),
            name: format!("Person {version}"),
            chamber: "council".into(),
            chamber_name: "Council".into(),
            group_name: None,
            group_color: Some(String::new()),
            source: String::new(),
            source_name: "Register".into(),
            source_publisher: "Authority".into(),
            source_url: String::new(),
            source_license: String::new(),
        }
    }

    fn network_of(interests: &[(i64, &str, &str)]) -> Network {
        let rows = interests.iter().map(|(version, kind, name)| InterestRow {
            version: *version,
            kind: (*kind).into(),
            organization: (*name).into(),
        });
        let day = date!(2020 - 06 - 01);
        linked(
            day,
            day,
            vec![person(1), person(2), person(3)],
            rows.collect(),
        )
    }

    #[test]
    fn spellings_of_the_same_name_are_one_organization() {
        let network = network_of(&[
            (1, "shareholding", "L'OREAL"),
            (2, "shareholding", "L’Oréal"),
            (2, "shareholding", "L OREAL SA"),
            (3, "employment", "Elsewhere"),
        ]);
        let [one] = &*network.organizations else {
            panic!("only one is shared");
        };
        assert_eq!((&*one.name, one.links.len()), ("L’Oréal", 2));
        assert_eq!((network.people.len(), network.declared), (2, 3));
        assert_eq!(network.people[0].group_color, None);
    }

    #[test]
    fn what_is_not_a_name_links_nobody() {
        let network = network_of(&[
            (1, "leadership", "SCI"),
            (2, "leadership", "S.C.I."),
            (1, "employment", "Auto-entrepreneur"),
            (3, "employment", "auto entrepreneur"),
            // Each department has its own.
            (1, "leadership", "SDIS"),
            (2, "leadership", "Sdis"),
        ]);
        assert!(network.organizations.is_empty() && network.people.is_empty());
    }

    #[test]
    fn one_person_with_two_roles_is_not_two_people() {
        let network = network_of(&[
            (1, "leadership", "Demo Water"),
            (1, "shareholding", "Demo Water"),
            // Someone who has not voted lately.
            (9, "shareholding", "Demo Water"),
        ]);
        assert!(network.organizations.is_empty());
    }

    #[test]
    fn the_list_of_what_is_not_a_name_is_written_as_the_names_are_compared() {
        for word in NOT_NAMES {
            assert_eq!(*word, key(word));
        }
    }
}
