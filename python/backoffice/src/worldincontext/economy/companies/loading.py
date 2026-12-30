"""Record what one source says of organizations in OrganizationAtlas, and follow its changes.

Each source has its own record of an organization. Those that share an identifier are linked:
``organization.records()`` gives them all.
"""

import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone
from django_geoaddress.fields import GeoaddressValue
from django_organizationatlas.managers.reference import IDENTIFIER_CATEGORY
from django_organizationatlas.models import (
    OrganizationAtlasAddress,
    OrganizationAtlasData,
    OrganizationAtlasDataType,
    OrganizationAtlasOrganization,
    OrganizationAtlasReferenceCategory,
)
from django_organizationatlas.services.imports import (
    apply_fields,
    imported_metadata,
    imported_values,
)
from django_organizationatlas.services.organization_matches import match_organization
from django_temporal_core import Precision, TemporalRange

from worldincontext.economy.companies.records import CODE_SCHEMES, HEADQUARTERS

#: The data that says when an organization existed: its validity goes from creation to closure.
LIFE = "life"


def _source():
    # A new edition of a source that says the same thing is not a change.
    return field(metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class OrganizationFact:
    """An organization that the source identifies. Other facts refer to it by its key."""

    label: str
    codes: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, kw_only=True)
class CodeFact:
    organization: str
    scheme: str
    code: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class LifespanFact:
    organization: str
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class StatementFact:
    organization: str
    property: str
    value: str
    label: str = ""
    number: Decimal | None = None
    valid: TemporalRange
    source: str = _source()


@dataclass(frozen=True, kw_only=True)
class SiteFact:
    """The headquarters."""

    organization: str
    kind: str = HEADQUARTERS
    country: str = ""
    place: str = ""
    place_code: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    is_approximate: bool = False
    valid: TemporalRange
    source: str = _source()


_ORGANIZATION, _DATA, _ADDRESS = "atlas-organization", "atlas-data", "atlas-address"
_MODELS = {_DATA: OrganizationAtlasData, _ADDRESS: OrganizationAtlasAddress}
#: What a person may have corrected.
_VALUES = ("value", "address", "valid_from", "valid_to")
_REVISED = "Revised by hand since the last import: left as it is."


class OrganizationLoader:
    """Writes the facts of one source. ``origin`` identifies the source for good.

    ``identities`` gives the public identifiers to reuse, and ``read_on`` the day when a fact was
    first read, both by key. Only what was recorded elsewhere before needs them.
    """

    def __init__(self, origin, *, identities=None, read_on=None):
        self.origin = origin
        self.identities = identities or {}
        self.read_on = read_on or {}
        self.namespace = uuid.uuid5(uuid.NAMESPACE_URL, f"django-organizations:{origin}")
        self.data_types = {}

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        known = (f"{_ORGANIZATION}:", f"{_DATA}:", f"{_ADDRESS}:")
        if any(not target.startswith(known) for target in targets.values()):
            raise RuntimeError("First run once: python manage.py move_organizations")
        self.written, self.failures = {}, {}
        self.organizations = {
            key: int(target.partition(":")[2])
            for key, target in targets.items()
            if target.startswith(f"{_ORGANIZATION}:")
        }
        to_match = set()
        for facts, known_targets in ((changes.updated, targets), (changes.created, {})):
            for key, fact in facts.items():
                if isinstance(fact, OrganizationFact):
                    self._try(key, self._save_organization, key, fact, known_targets.get(key))
                    to_match.add(key)
        for key in changes.withdrawn:
            self._try(key, self._withdraw, targets[key])
        # The former headquarters are closed before the new ones are added.
        for facts, known_targets in ((changes.updated, targets), (changes.created, {})):
            for key, fact in facts.items():
                if not isinstance(fact, OrganizationFact):
                    self._try(key, self._save_fact, key, fact, known_targets.get(key))
                    if isinstance(fact, CodeFact):
                        to_match.add(fact.organization)
        found = {self.organizations[key] for key in to_match if key in self.organizations}
        for pk in sorted(found):
            match_organization(OrganizationAtlasOrganization.objects.get(pk=pk))
        return self.written, self.failures

    def _try(self, key, save, *arguments):
        """One fact that cannot be recorded does not prevent the others."""
        try:
            with transaction.atomic():
                if target := save(*arguments):
                    self.written[key] = target
        except ValidationError as error:
            self.failures[key] = " ".join(error.messages)
        except DatabaseError as error:
            self.failures[key] = str(error).strip()

    def _save_organization(self, key, fact, target):
        values = {"denomination": fact.label[:255]}
        if target:
            organization = OrganizationAtlasOrganization.objects.get(pk=self.organizations[key])
            apply_fields(organization, values)
            return target
        identity = self.identities.get(key) or uuid.uuid5(self.namespace, key)
        # An identity that was withdrawn and comes back keeps its identifier.
        organization, _ = OrganizationAtlasOrganization.objects.get_or_create(
            uuid=identity,
            defaults={
                **values,
                # A code is unique in a country, and several sources use the same ones.
                "code": f"{self.origin}:{key}",
                "source": self.origin,
                "metadata": imported_metadata(values),
            },
        )
        self.organizations[key] = organization.pk
        return f"{_ORGANIZATION}:{organization.pk}"

    def _save_fact(self, key, fact, target):
        if fact.organization not in self.organizations:
            raise ValidationError(f"Unknown organization: {fact.organization}")
        values = _period(fact.valid)
        # Known without a date, it is certain from the day when it was read.
        metadata = {
            "read_on": str(self.read_on.get(key) or timezone.localdate()),
            "citation": fact.source,
        }
        if isinstance(fact, SiteFact):
            model, name = OrganizationAtlasAddress, _ADDRESS
            values["address"] = _address(fact)
            metadata |= {
                "place_code": fact.place_code,
                "is_approximate": fact.is_approximate,
                "provider_headquarters": True,
            }
        else:
            model, name = OrganizationAtlasData, _DATA
            kind, values["value"], label, number = self._said(fact)
            metadata |= {"label": label, "number": "" if number is None else str(number)}
            # One source can give several values without saying which one came last.
            metadata["trace"] = key
        if target:
            row = model.objects.filter(pk=target.partition(":")[2]).first()
            if row is None:
                raise ValidationError(_REVISED)
            apply_fields(row, {**values, "metadata": metadata})
            return target
        owner = OrganizationAtlasOrganization(pk=self.organizations[fact.organization])
        row = model(organization=owner, source=self.origin, **values)
        row.metadata = imported_metadata(values, metadata)
        if isinstance(row, OrganizationAtlasAddress):
            current = model.objects.filter(organization=owner, is_headquarters=True, valid_to=None)
            row.is_headquarters = row.valid_to is None and not current.exists()
        else:
            row.data_type = kind
        row.save()
        return f"{name}:{row.pk}"

    def _said(self, fact):
        """The type, value, meaning and quantity of a fact."""
        if isinstance(fact, CodeFact):
            label = CODE_SCHEMES.get(fact.scheme, fact.scheme)
            return self._data_type(fact.scheme, IDENTIFIER_CATEGORY), fact.code, label, None
        if isinstance(fact, LifespanFact):
            return self._data_type(LIFE), "true", "", None
        return self._data_type(fact.property), fact.value, fact.label, fact.number

    def _data_type(self, key, category=""):
        if key not in self.data_types:
            self.data_types[key] = data_type(key, category)
        return self.data_types[key]

    def _withdraw(self, target):
        name, _, pk = target.partition(":")
        if name == _ORGANIZATION:  # An identity outlives its facts.
            return
        row = _MODELS[name].objects.filter(pk=pk).first()
        if row is None:
            return
        given = imported_values(row)
        if any(str(getattr(row, name) or "") != given[name] for name in _VALUES if name in given):
            raise ValidationError(_REVISED)
        row.delete()


def data_type(key, category=""):
    if category:
        category = OrganizationAtlasReferenceCategory.for_name(category, "")
    value_type = "bool" if key == LIFE else "str"
    return OrganizationAtlasDataType.for_key(key, value_type, category=category or None)


def _address(fact):
    address = {"city": fact.place, "country_code": fact.country}
    if fact.latitude is not None:
        address |= {"latitude": float(fact.latitude), "longitude": float(fact.longitude)}
    return GeoaddressValue({name: value for name, value in address.items() if value != ""})


def _period(valid):
    """The validity in the fields of OrganizationAtlas, whose end is the last day included."""
    start, end = valid.start, valid.end
    last = end.latest
    if end.precision == Precision.DAY:
        last -= timedelta(days=1)
    exact = (Precision.DAY, Precision.OPEN, Precision.UNKNOWN)
    return {
        "valid_from": start.earliest,
        "valid_from_precision": str(start.precision),
        "valid_from_latest": None if start.precision in exact else start.latest,
        "valid_to": last,
        "valid_to_precision": str(end.precision),
        "valid_to_earliest": None if end.precision in exact else end.earliest,
    }
