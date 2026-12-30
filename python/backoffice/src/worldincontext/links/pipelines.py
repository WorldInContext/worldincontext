"""The links between countries, one source at a time.

To add one, write a provider that yields ``LinkRecord``, then a ``LinkPipeline`` with its kinds.
The model, the API and the application do not change.
"""

from dataclasses import dataclass
from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_geography_core.models import Territory
from django_links.loading import End, LinkFact, LinkLoader
from django_links.models import Kind, Source

from worldincontext.links.records import ORGANIZATION
from worldincontext.population.pipelines import KIND, find_country
from worldincontext.providers.wikidata_memberships import (
    MEMBER,
    MILITARY,
    WikidataMembershipsProvider,
)
from worldincontext.providers.world_bank_aid import AID, WorldBankAidProvider


@dataclass(frozen=True)
class LinkKind:
    """See ``django_links.models.Kind``. These words are only a start: an administrator can
    change them."""

    code: str
    theme: str
    name: str
    reverse_name: str
    description: str
    position: int
    unit: str = ""


class LinkPipeline(Pipeline):
    """Links of one source, attached to the territories of the map."""

    kinds: tuple[LinkKind, ...]
    #: What a reader must know to understand this source.
    note = ""
    needs = ("natural-earth",)
    after = ("cliopatria",)  # It knows the countries of the past.

    def facts(self, records, dataset):
        ends = {}
        for record in records:
            if isinstance(record, Rejection):
                yield record
                continue
            for partner in (record.origin, record.destination):
                if partner in ends:
                    continue
                if partner.scheme == ORGANIZATION:
                    ends[partner] = End(ORGANIZATION, partner.code, partner.label)
                    continue
                found = find_country(partner.code, partner.scheme)
                ends[partner] = _territory(found[0]) if len(found) == 1 else None
                if len(found) != 1:
                    yield Rejection(
                        f"country/{partner.code}",
                        f"{len(found)} territories have the code {partner.code} "
                        f"({partner.label}): its links are set aside.",
                    )
            origin, destination = ends[record.origin], ends[record.destination]
            # Two parts of a country of the map can be linked in the source.
            if origin and destination and origin != destination:
                yield Fact(
                    record.key,
                    LinkFact(
                        kind=record.kind,
                        origin=origin,
                        destination=destination,
                        valid=record.valid,
                        value=record.value,
                        code=record.code,
                        title=record.title,
                        evidence=record.evidence,
                        published_on=record.published_on,
                    ),
                )

    def get_sink(self):
        return LinkLoader(self.code)

    def prepare(self):
        for kind in self.kinds:
            values = dict(vars(kind))
            # Never overwritten: an administrator can change these words.
            Kind.objects.get_or_create(code=values.pop("code"), defaults=values)
        Source.objects.update_or_create(
            code=self.code,
            defaults={
                "name": self.provider.citation,
                "publisher": self.provider.publisher,
                "url": self.provider.site_url,
                "license": self.provider.license,
                "note": self.note,
            },
        )


def _territory(key):
    # The label of the source can be the one of a former regime.
    return End(KIND, key, Territory.objects.get(pk=key).label)


class Memberships(LinkPipeline):
    code = "wikidata-memberships"
    name = "Alliances et organisations de pays (Wikidata)"
    provider = WikidataMembershipsProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            MILITARY,
            "Alliances",
            "Alliances militaires",
            "Membres",
            "Des pays qui ont promis de se défendre ensemble.",
            10,
        ),
        LinkKind(
            MEMBER,
            "Alliances",
            "Organisations",
            "Membres",
            "Des pays réunis pour la politique, l'économie ou la culture.",
            11,
        ),
    )
    note = (
        "Une trentaine de grandes alliances et organisations, d'après une encyclopédie écrite par "
        "des bénévoles. La date d'entrée manque parfois. Les accords entre deux pays n'y sont pas."
    )

    def facts(self, records, dataset):
        """A country and its former regime are one territory, that Wikidata lists twice."""
        seen = set()
        for fact in super().facts(records, dataset):
            if isinstance(fact, Fact):
                link = (fact.payload.origin, fact.payload.destination, fact.payload.valid)
                if link in seen:
                    continue
                seen.add(link)
            yield fact


class Aid(LinkPipeline):
    code = "world-bank-aid"
    name = "Aide au développement entre pays (Banque mondiale)"
    provider = WorldBankAidProvider()
    refresh_every = timedelta(days=30)
    keep_files = 1
    kinds = (
        LinkKind(
            AID,
            "Argent",
            "Aide donnée",
            "Aide reçue",
            "Dons et prêts avantageux pour le développement, moins les remboursements de l'année.",
            30,
            "USD",
        ),
    )
    note = (
        "En dollars de l'année. Seuls les pays donateurs du comité d'aide de l'OCDE sont comptés : "
        "ni la Chine, ni la Turquie, ni les pays du Golfe. L'aide versée à la Banque mondiale ou à "
        "l'ONU n'y est pas. Un chiffre négatif veut dire que les remboursements ont dépassé l'aide."
    )
