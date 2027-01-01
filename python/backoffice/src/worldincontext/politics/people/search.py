"""Those who vote, speak or lead: each person once, by the code that says the most."""

from collections import defaultdict
from datetime import date

from django.db import connection
from django_geography_core.models import TerritoryName
from django_mandates.models import Term

from worldincontext.search.collect import LANGUAGE, Found

PERSON = "person"
_LEADER, _FORMER_LEADER, _VOTER, _OTHER = 750, 650, 450, 350
#: Every code of a person, with what ties it to the others: see person_career.sql.
_IDENTITIES = """
    WITH identity AS (
        SELECT scheme, code, name, id AS participant_id, NULL::uuid AS person_id
        FROM django_parliament_participant
        UNION ALL
        SELECT scheme.key, known.code, root.name, NULL, root.id
        FROM django_mandates_personcode AS known
        JOIN django_mandates_identifierscheme AS scheme ON scheme.id = known.scheme_id
        JOIN django_mandates_person AS person ON person.id = known.person_id
        JOIN django_mandates_person AS root ON root.id = coalesce(person.same_as_id, person.id)
    ),
    record AS (
        SELECT person.source AS scheme, person.code, coalesce(person.same_as_id, person.id) AS root
        FROM django_organizationatlas_organizationatlasperson AS person
        UNION
        SELECT type.data_type, item.value, coalesce(person.same_as_id, person.id)
        FROM django_organizationatlas_organizationatlasdata AS item
        JOIN django_organizationatlas_organizationatlasdatatype AS type
          ON type.id = item.data_type_id
        JOIN django_organizationatlas_organizationatlasreferencecategory AS category
          ON category.id = type.category_id AND category.name = 'Identifier'
        JOIN django_content_type AS owner
          ON owner.id = item.content_type_id
         AND owner.app_label = 'django_organizationatlas'
         AND owner.model = 'organizationatlasperson'
        JOIN django_organizationatlas_organizationatlasperson AS person
          ON person.id = item.object_id
    ),
    tied AS (SELECT scheme, code, min(root) AS root FROM record GROUP BY scheme, code)
    SELECT
        identity.scheme, identity.code, identity.name, identity.person_id,
        tied.root,
        (
            -- One vote is enough to know where: there are millions of them.
            SELECT chamber.name
            FROM django_parliament_vote AS vote
            JOIN django_parliament_ballot AS ballot
              ON ballot.id = vote.ballot_id AND ballot.known_to IS NULL
            JOIN django_temporal_core_source AS source
              ON source.id = ballot.source_id AND source.is_published
            JOIN django_parliament_legislature AS legislature
              ON legislature.id = ballot.legislature_id
            JOIN django_parliament_chamber AS chamber ON chamber.id = legislature.chamber_id
            WHERE vote.participant_id = identity.participant_id
            LIMIT 1
        ) AS chamber
    FROM identity
    LEFT JOIN tied ON tied.scheme = identity.scheme AND tied.code = identity.code
"""


def _offices():
    """By person, the last office that a published source gives: its title, and until when."""
    countries = {
        str(key): name
        for key, name in TerritoryName.objects.current()
        .filter(language=LANGUAGE)
        .order_by("valid_from_earliest")
        .values_list("territory_id", "name")
    }
    terms = Term.objects.current().filter(source__is_published=True)
    offices = {}
    rows = terms.values_list(
        "person_id", "person__same_as_id", "title", "office__role__name", "office__role__position",
        "office__subject_key", "valid_to_latest", "valid_from_earliest",
    )  # fmt: skip
    for person, same, title, role, position, place, end, start in rows:
        order = (end or date.max, -position, start or date.min)
        key = same or person
        if key not in offices or order > offices[key][0]:
            offices[key] = (order, ", ".join(filter(None, (title or role, countries.get(place)))))
    return offices


def collect(reference):
    offices = _offices()
    with connection.cursor() as cursor:
        cursor.execute(_IDENTITIES)
        rows = cursor.fetchall()
    # Two codes are of the same person when a record of a career, or of a mandate, has both.
    groups, members = {}, defaultdict(list)
    for row in rows:
        ties = [("career", row[4])] * bool(row[4]) + [("mandate", row[3])] * bool(row[3])
        ties = ties or [("code", row[:2])]
        group = next((groups[tie] for tie in ties if tie in groups), ties[0])
        for other in {groups.get(tie, group) for tie in ties} - {group}:
            members[group] += members.pop(other)
            groups.update({tie: group for tie, known in groups.items() if known == other})
        groups.update(dict.fromkeys(ties, group))
        members[group].append(row)
    for known in members.values():
        # The code of the votes opens them and the career. Wikidata only knows the career.
        known.sort(key=lambda row: (row[5] is None, row[0] == "wikidata", row[0], row[1]))
        scheme, code, name, _, root, chamber = known[0]
        held = max((offices[row[3]] for row in known if row[3] in offices), default=None)
        if chamber is None and held is None and root is None:
            continue  # Nothing would open.
        names = [row[2] for row in known]
        yield Found(
            kind=PERSON,
            key=f"{scheme}/{code}",
            name=name,
            # So that a family name is the start of a name too.
            other_names=(*names, *(_reversed(one) for one in names)),
            detail=" · ".join(filter(None, (held[1] if held else "", chamber or ""))),
            weight=(_LEADER if held[0][0] == date.max else _FORMER_LEADER)
            if held
            else _VOTER
            if chamber
            else _OTHER,
        )


def _reversed(name):
    given, _, family = name.partition(" ")
    return f"{family} {given}"
