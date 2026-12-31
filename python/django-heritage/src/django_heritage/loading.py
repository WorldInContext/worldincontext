"""Record sites from an external source, and revise them when the source changes.

``SiteLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader

from .models import Kind, Site, Source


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


class SiteLoader(VersionLoader):
    """Writes the sites of the source whose code is ``source``."""

    model = Site

    def prepare(self, facts):
        self.source_id = Source.objects.values_list("pk", flat=True).get(code=self.source)
        self.kinds = dict(Kind.objects.values_list("code", "pk"))

    def version(self, fact):
        if fact.kind not in self.kinds:
            raise ValueError(f"Unknown kind: {fact.kind}.")
        values = {name: value for name, value in vars(fact).items() if name != "kind"}
        values["protections"] = [{"name": name, "since": since} for name, since in fact.protections]
        return Site(source_id=self.source_id, kind_id=self.kinds[fact.kind], **values)
