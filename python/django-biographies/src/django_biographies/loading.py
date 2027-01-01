"""Record people and the steps of their lives, and revise them when the source changes.

``BiographyLoader`` is a sink for django-data-bridge, but it only relies on the shape of what it
receives, so this package does not depend on it.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django_temporal_core import TemporalRange
from django_temporal_core.loading import VersionLoader

from .models import Domain, Person, Step


@dataclass(frozen=True, kw_only=True)
class PersonFact:
    code: str
    name: str
    domains: tuple[str, ...]
    #: From the birth to the death.
    valid: TemporalRange
    description: str = ""
    born: str = ""
    died: str = ""
    url: str = ""
    # It changes all the time, and only serves to sort: a change is not a revision.
    renown: int = field(default=0, metadata={"fingerprint": False})


@dataclass(frozen=True, kw_only=True)
class StepFact:
    #: The code of the person.
    person: str
    #: See ``StepKind``.
    kind: str
    valid: TemporalRange
    title: str = ""
    detail: str = ""
    location: str = ""
    latitude: Decimal | None = None
    longitude: Decimal | None = None
    url: str = ""


class BiographyLoader(VersionLoader):
    """Writes the people and the steps of the source whose code is ``source``."""

    #: By the word that starts a target.
    models = {"person": Person, "step": Step}

    def prepare(self, facts):
        self.domains = set(Domain.objects.values_list("code", flat=True))

    def version(self, fact):
        if isinstance(fact, StepFact):
            return Step(source_id=self.source_id, **vars(fact))
        if not fact.domains or set(fact.domains) - self.domains:
            raise ValueError(f"Unknown domains: {', '.join(fact.domains) or 'none'}.")
        return Person(source_id=self.source_id, **vars(fact) | {"domains": list(fact.domains)})

    def target(self, version):
        return f"{version._meta.model_name}:{version.pk}"

    def close_targets(self, targets):
        for name, model in self.models.items():
            keys = {
                int(target.removeprefix(f"{name}:")): key
                for key, target in targets.items()
                if target.startswith(f"{name}:")
            }
            self.close(model.objects.all(), keys)

    def insert(self, rows):
        for model in self.models.values():
            super().insert([row for row in rows if isinstance(row[1], model)])
