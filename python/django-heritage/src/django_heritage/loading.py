"""Record sites from an external source, and revise them when the source changes.

``SiteLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django_temporal_core import TemporalError, TemporalRange

from .models import Kind, Site, Source

_REVISED = "Revised by hand since the last import: left as it is."
_ERRORS = (DatabaseError, TemporalError, ValidationError, TypeError, ValueError)


@dataclass(frozen=True, kw_only=True)
class SiteFact:
    kind: str
    name: str
    valid: TemporalRange
    #: See ``Start``: what the start of the period is.
    starts_when: str
    code: str = ""
    nature: str = ""
    location: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    built: str = ""
    #: Name of each protection, and since when in words.
    protections: tuple[tuple[str, str], ...] = ()
    url: str = ""
    # It changes all the time, and only serves to sort: a change is not a revision of the site.
    renown: int = field(default=0, metadata={"fingerprint": False})


class SiteLoader:
    """Writes the sites of the source whose code is ``source``."""

    def __init__(self, source: str):
        self.source = source

    def apply(self, changes, targets):
        """See ``Sink`` in django-data-bridge."""
        source = Source.objects.get(code=self.source)
        kinds = dict(Kind.objects.values_list("code", "pk"))
        facts = {**changes.created, **changes.updated}
        written, failures = {}, {}
        for key in [*facts, *changes.withdrawn]:
            fact = facts.get(key)
            try:
                with transaction.atomic():
                    former = None
                    if key not in changes.created:
                        former = Site.objects.get(pk=targets[key])
                        if former.known_to is not None:
                            failures[key] = _REVISED
                            continue
                        former.retract()
                    if fact is None:
                        continue
                    if fact.kind not in kinds:
                        raise ValueError(f"Unknown kind: {fact.kind}.")
                    site = _site(fact, source.pk, kinds[fact.kind])
                    if former:
                        site.record_id = former.record_id
                    site.save()
            except _ERRORS as error:
                # What was recorded stays true until something can replace it.
                messages = getattr(error, "messages", None) or [str(error).strip()]
                failures[key] = "; ".join(messages)
            else:
                written[key] = str(site.pk)
        return written, failures


def _site(fact, source_id, kind_id):
    values = {name: value for name, value in vars(fact).items() if name != "kind"}
    values["protections"] = [{"name": name, "since": since} for name, since in fact.protections]
    return Site(source_id=source_id, kind_id=kind_id, **values)
