"""Those who vote, speak or lead, and the widely known: each once, by the code that says the most.

The biographies are here too, so that a leader who has one is a single result.
"""

from collections import defaultdict
from datetime import date

from django.db import connection
from django_biographies.models import Person as Biography
from django_geography_core.models import TerritoryName
from django_mandates.models import Term

from worldincontext.biographies import best_told
from worldincontext.search.collect import LANGUAGE, Found

PERSON = "person"
_LEADER, _FORMER_LEADER, _VOTER, _OTHER = 750, 650, 450, 350
#: The best known come before a former leader of another country, never before one of today.
_KNOWN, _BEST_KNOWN = 450, 740
#: The code that the sources of the biographies share.
_WIKIDATA = "wikidata"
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
        UNION ALL
        SELECT %(wikidata)s, known.code, known.name, NULL, NULL
        FROM django_biographies_person AS known
        JOIN django_temporal_core_source AS source
          ON source.id = known.source_id AND source.is_published
        WHERE known.known_to IS NULL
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
    tied AS (SELECT scheme, code, min(root) AS root FROM record GROUP BY scheme, code),
    career AS (
        SELECT DISTINCT coalesce(person.same_as_id, person.id) AS root
        FROM django_organizationatlas_organizationatlaspartyrole AS role
        JOIN django_content_type AS party
          ON party.id = role.party_content_type_id
         AND party.app_label = 'django_organizationatlas'
         AND party.model = 'organizationatlasperson'
        JOIN django_organizationatlas_organizationatlasperson AS person
          ON person.id = role.party_object_id
    )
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
        ) AS chamber,
        identity.participant_id IS NOT NULL AND (
            career.root IS NOT NULL OR EXISTS (
                SELECT 1
                FROM django_parliament_declaration AS declaration
                JOIN django_temporal_core_source AS source
                  ON source.id = declaration.source_id AND source.is_published
                WHERE declaration.participant_id = identity.participant_id
            )
        ) AS is_told
    FROM identity
    LEFT JOIN tied ON tied.scheme = identity.scheme AND tied.code = identity.code
    LEFT JOIN career ON career.root = tied.root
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


def _ties(row):
    scheme, code, _, mandate, career, *_ = row
    ties = [("career", career)] * bool(career) + [("mandate", mandate)] * bool(mandate)
    return [*ties, ("code", (scheme, code))]


def _told(life):
    """What tells someone apart from a namesake: `physicienne · 1867 – 1934`."""
    dates = " – ".join(filter(None, (life.born, life.died)))
    return " · ".join(filter(None, (life.description, dates)))


def _opens(row, offices, lives):
    """Whether the API has something to show for this code: see person.sql."""
    scheme, code, _, mandate, _, chamber, is_told = row
    return bool(chamber or is_told or mandate in offices or (scheme == _WIKIDATA and code in lives))


def collect(reference):
    offices, lives = _offices(), best_told(Biography, PERSON)
    with connection.cursor() as cursor:
        cursor.execute(_IDENTITIES, {"wikidata": _WIKIDATA})
        rows = cursor.fetchall()
    # Two codes are of the same person when a record of a career, or of a mandate, has both. A name
    # is never enough.
    groups, members = {}, defaultdict(list)
    for row in rows:
        ties = _ties(row)
        group = next((groups[tie] for tie in ties if tie in groups), ties[0])
        for other in {groups.get(tie, group) for tie in ties} - {group}:
            moved = members.pop(other)
            members[group] += moved
            groups.update(dict.fromkeys((tie for one in moved for tie in _ties(one)), group))
        groups.update(dict.fromkeys(ties, group))
        members[group].append(row)
    for known in members.values():
        # The code of the votes opens them and the career. Wikidata only knows the career and the
        # life.
        known.sort(key=lambda row: (row[5] is None, row[0] == _WIKIDATA, row[0], row[1]))
        opening = next((row for row in known if _opens(row, offices, lives)), None)
        if opening is None:
            continue
        scheme, code, name, _, _, chamber, _ = opening
        held = max((offices[row[3]] for row in known if row[3] in offices), default=None)
        life = next(
            (lives[row[1]] for row in known if row[0] == _WIKIDATA and row[1] in lives), None
        )
        names = [row[2] for row in known]
        if life and scheme == _WIKIDATA:
            name = life.name  # Several sources can name them: not all write the whole name.
        role = " · ".join(filter(None, (held[1] if held else "", chamber or "")))
        weight = _OTHER
        if held:
            weight = _LEADER if held[0][0] == date.max else _FORMER_LEADER
        elif chamber:
            weight = _VOTER
        if life:
            weight = max(weight, min(_BEST_KNOWN, _KNOWN + life.renown))
        yield Found(
            kind=PERSON,
            key=f"{scheme}/{code}",
            name=name,
            # So that a family name is the start of a name too.
            other_names=(*names, *(_reversed(one) for one in names)),
            detail=role or (_told(life) if life else ""),
            weight=weight,
        )


def _reversed(name):
    given, _, family = name.partition(" ")
    return f"{family} {given}"
