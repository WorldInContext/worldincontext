"""Move what django-organizations recorded to OrganizationAtlas, which replaces it.

It keeps the public identifiers, the corrections and what each import recorded, so that the next
imports go on from there. The former tables are only read.
"""

import uuid
from collections import defaultdict

from data_bridge import Changes
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django_data_bridge.models import RecordedFact
from django_organizationatlas.models import (
    OrganizationAtlasOrganization,
    OrganizationAtlasOrganizationMatch,
)
from django_organizationatlas.services.organization_matches import add_organization_code
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.economy.companies.loading import (
    CodeFact,
    LifespanFact,
    OrganizationFact,
    OrganizationLoader,
    SiteFact,
    StatementFact,
)
from worldincontext.economy.companies.pipelines import known_codes

_TABLES = {
    "code": (CodeFact, "codescheme", "scheme", ("code",)),
    "lifespan": (LifespanFact, None, None, ()),
    "statement": (StatementFact, "property", "property", ("value", "label", "number")),
    "site": (
        SiteFact,
        "sitekind",
        "kind",
        ("country", "place", "place_code", "latitude", "longitude", "is_approximate"),
    ),
}


class Command(BaseCommand):
    help = "Move the organizations recorded by django-organizations to OrganizationAtlas, once."

    @transaction.atomic
    def handle(self, **options):
        if "organizations_organization" not in connection.introspection.table_names():
            self.stdout.write("Nothing to move.")
            return
        # Other imports have targets of the same names, such as the places of public works.
        imports = RecordedFact.objects.filter(target__startswith="organization:")
        recorded = RecordedFact.objects.filter(pipeline__in=imports.values("pipeline"))
        recorded = recorded.select_related("pipeline").order_by("pipeline", "pk")
        self.labels, self.roots = {}, {}
        for row in _read("SELECT id, label, same_as_id FROM organizations_organization"):
            self.labels[row["id"]] = row["label"]
            self.roots[row["id"]] = row["same_as_id"] or row["id"]
        if OrganizationAtlasOrganization.objects.filter(uuid__in=self.labels).exists():
            self.stdout.write("Already moved.")
            return
        self.facts, self.versions, self.origins, self.days = {}, {}, {}, {}
        for name, table in _TABLES.items():
            self._read_versions(name, *table)
        self.groups, self.used = defaultdict(list), set()

        by_pipeline = defaultdict(list)
        for fact in recorded:
            by_pipeline[fact.pipeline.code].append(fact)
        for code, facts in by_pipeline.items():
            self._move_import(code, facts)
        self._move_the_rest()
        self._link()
        self._move_wanted()
        self.stdout.write(f"{OrganizationAtlasOrganization.objects.count()} organizations.")

    def _read_versions(self, name, form, vocabulary, about, columns):
        """The current versions of a table, and the one that replaced each former version."""
        join = key = ""
        if vocabulary:
            join = f"JOIN organizations_{vocabulary} AS word ON word.id = item.{about}_id"
            key = f", word.key AS {about}"
        rows = _read(f"SELECT item.*{key} FROM organizations_{name} AS item {join}")  # noqa: S608
        current = {row["record_id"]: row["id"] for row in rows if row["known_to"] is None}
        for row in rows:
            self.versions[name, row["id"]] = (name, current.get(row["record_id"]))
            if row["known_to"] is not None:
                continue
            values = {column: row[column] for column in (*columns, *filter(None, [about]))}
            place = (name, row["id"])
            self.facts[place] = (form, row["organization_id"], {
                **values, "valid": _range(row), "source": row["source"],
            })  # fmt: skip
            self.origins[place] = row["origin"]
            self.days[place] = row["known_from"].date()

    def _move_import(self, code, recorded):
        """Record again the facts of an import, under the same keys."""
        keys, identities, created, days = {}, {}, {}, {}
        for fact in recorded:
            name, pk = _former(fact.target)
            if name == "organization":
                former = keys[uuid.UUID(pk)] = fact.key
                identities[former] = self._identity(uuid.UUID(pk), f"{code}:{former}")
                created[former] = OrganizationFact(label=self.labels[uuid.UUID(pk)])
        for fact in recorded:
            name, pk = _former(fact.target)
            if name == "organization":
                continue
            place = self.versions.get((name, int(pk)))
            if place not in self.facts:  # Withdrawn by hand: the next import must not add it.
                continue
            form, organization, values = self.facts.pop(place)
            created[fact.key] = form(organization=keys[organization], **values)
            days[fact.key] = self.days[place]
        written = self._write(
            OrganizationLoader(code, identities=identities, read_on=days), created
        )
        for fact in recorded:
            fact.target = written.get(fact.key, "atlas-data:0")
        RecordedFact.objects.bulk_update(recorded, ["target"], batch_size=500)
        for organization, key in keys.items():
            pk = int(written[key].partition(":")[2])
            self.groups[self.roots[organization]].append(pk)

    def _move_the_rest(self):
        """Record what no import knows: it was entered by hand."""
        by_origin = defaultdict(dict)
        for place, (form, organization, values) in self.facts.items():
            by_origin[self.origins[place]][place] = form, organization, values
        for origin, facts in by_origin.items():
            created, identities, days, keys = {}, {}, {}, {}
            for (name, pk), (form, organization, values) in facts.items():
                owner = keys.setdefault(organization, f"by-hand-{organization}")
                key = f"{owner}/{name}/{pk}"
                created[key] = form(organization=owner, **values)
                days[key] = self.days[name, pk]
            for organization, key in keys.items():
                created[key] = OrganizationFact(label=self.labels[organization])
                identities[key] = self._identity(organization, f"{origin}:{key}")
            loader = OrganizationLoader(origin, identities=identities, read_on=days)
            written = self._write(loader, created)
            for organization, key in keys.items():
                pk = int(written[key].partition(":")[2])
                self.groups[self.roots[organization]].append(pk)

    def _identity(self, organization, key):
        """The public identifier of the group goes to its first record, which stands for all."""
        for identity in (self.roots[organization], organization):
            if identity not in self.used:
                self.used.add(identity)
                return identity
        return uuid.uuid5(uuid.NAMESPACE_URL, f"moved:{key}")

    def _write(self, loader, created):
        written, failures = loader.apply(Changes(created=created), {})
        if failures:
            details = "; ".join(f"{key}: {reason}" for key, reason in failures.items())
            raise CommandError(f"Nothing was moved. {details[:2000]}")
        return written

    def _link(self):
        """The records that were one organization stay so."""
        for first, *others in map(sorted, self.groups.values()):
            for other in others:
                match, _ = OrganizationAtlasOrganizationMatch.objects.get_or_create(
                    first_id=first, second_id=other, defaults={"source": "move_organizations"}
                )
                if match.status != match.Status.CONFIRMED:
                    match.confirm()

    def _move_wanted(self):
        rows = _read(
            "SELECT scheme.key, wanted.code, wanted.reason "
            "FROM organizations_wantedorganization AS wanted "
            "JOIN organizations_codescheme AS scheme ON scheme.id = wanted.scheme_id"
        )
        for row in rows:
            if row["code"] in known_codes(row["key"]):
                continue
            organization = OrganizationAtlasOrganization.objects.create(
                denomination=(row["reason"] or row["code"])[:255],
                code=f"{row['key']}:{row['code']}",
                source="manual",
                country_code="XX",
            )
            add_organization_code(
                organization, row["key"], row["code"], source="manual", country_code="XX"
            )


def _former(target):
    """The former table and row that a recorded fact points to."""
    name, _, pk = target.partition(":")
    return name, pk


def _read(sql):
    with connection.cursor() as cursor:
        cursor.execute(sql)
        names = [column.name for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _range(row):
    return TemporalRange(
        *(
            PartialDate(
                row[f"valid_{side}_earliest"],
                row[f"valid_{side}_latest"],
                row[f"valid_{side}_precision"],
            )
            for side in ("from", "to")
        )
    )
