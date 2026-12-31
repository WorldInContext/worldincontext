"""Record works from an external source, and revise them when the source changes.

``WorkLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from datetime import date

from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader
from django_temporal_core.places import PlaceRef, find_or_add

from . import contractors
from .amounts import Amount, as_json, problem
from .contractors import Contractor
from .models import AmountKind, Nature, Work


@dataclass(frozen=True, kw_only=True)
class WorkFact:
    title: str
    valid: TemporalRange
    place: PlaceRef | None = None
    reference: str = ""
    owner_name: str = ""
    owner_scheme: str = ""
    owner_code: str = ""
    program: str = ""
    category_scheme: str = ""
    category_code: str = ""
    #: Leave out what the source does not give.
    amounts: tuple[Amount, ...] = ()
    # Not part of what the source says: a change here is not a revision of the works.
    published_on: date | None = field(default=None, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class AwardedWorkFact(WorkFact):
    """Works whose source says who does them.

    Apart from ``WorkFact``, so that the works recorded without it are not all revised.
    """

    contractors: tuple[Contractor, ...] = ()


class WorkLoader(VersionLoader):
    """Writes the works of the source whose code is ``source``. They are all of one ``nature``."""

    model = Work

    def __init__(self, source, nature=Nature.WORKS):
        super().__init__(source)
        self.nature = nature

    def prepare(self, facts):
        self.kinds = set(AmountKind.objects.values_list("code", flat=True))
        self.places = find_or_add(fact.place for fact in facts.values() if fact.place)

    def version(self, fact):
        amounts = as_json(fact.amounts)
        chosen = contractors.as_json(getattr(fact, "contractors", ()))
        if reason := problem(amounts, self.kinds) or contractors.problem(chosen):
            raise ValueError(reason)
        apart = ("place", "amounts", "contractors")
        values = {name: value for name, value in vars(fact).items() if name not in apart}
        place = fact.place and self.places[fact.place.scheme, fact.place.code]
        return Work(
            source_id=self.source_id,
            nature=self.nature,
            place_id=place,
            amounts=amounts,
            contractors=chosen,
            **values,
        )
