"""The sources of borders, and how the map chooses between them.

Each source records its outlines in its own perspective. ``ReferenceBorders`` then keeps, for each
territory and period, those of the best ranked source.

To add a source of the whole world, write a provider that yields ``BorderRecord`` and a
``BorderPipeline``. For the administration of a country, write a provider that yields
``OfficialOutline`` and an ``OfficialBorders``. Every pipeline of this module is declared.
"""

from datetime import date

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_bridge.pipelines import get_pipelines
from django_data_coverage.models import Authority
from django_data_coverage.ranking import SourceRanking
from django_geography_core.loading import RelationFact, ShapeFact, TerritoryLoader
from django_geography_core.models import GeometryVersion, TerritoryCode
from django_geography_core.succession import find_takeovers
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.cliopatria import CliopatriaProvider
from worldincontext.providers.ign import IgnProvider
from worldincontext.providers.natural_earth import NaturalEarthProvider

from .coverage import DOMAIN, SUBJECT, ensure_rule, publish_borders
from .facts import UnusableShape, border_facts, merge, subtract, unite
from .names import WikidataNames
from .setup import REFERENCE, TAKES_OVER, ensure_source_perspective, ensure_vocabulary

__all__ = [
    "BorderTakeovers",
    "FranceBorders",
    "HistoricalBorders",
    "PresentBorders",
    "ReferenceBorders",
    "WikidataNames",
]

#: Cliopatria describes the years up to 2024, Natural Earth the present.
PRESENT = date(2025, 1, 1)
_REFERENCE = "reference-borders"
_TAKEOVERS = "border-takeovers"


class OutlineSource(Pipeline):
    """A source of outlines, recorded in a perspective that has the code of the pipeline."""

    followed_by = (_REFERENCE,)
    authority = Authority.COMMUNITY

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()
        ensure_source_perspective(self.code, self.name, self.provider.citation)

    def finish(self, dataset):
        publish_borders(self.code, self.name, dataset)
        ensure_rule(self.code, self.authority)


class BorderPipeline(OutlineSource):
    """Borders of the world from one source, over the period for which the map relies on it."""

    since = date.min
    until = None

    def facts(self, records, dataset):
        return border_facts(
            records,
            source=dataset.citation,
            outlines=self.code,
            since=self.since,
            until=self.until,
        )


class PresentBorders(BorderPipeline):
    code = "natural-earth"
    name = "Frontières actuelles (Natural Earth)"
    provider = NaturalEarthProvider()
    since = PRESENT


class HistoricalBorders(BorderPipeline):
    code = "cliopatria"
    name = "Frontières historiques (Cliopatria)"
    provider = CliopatriaProvider()
    until = PRESENT


class OfficialBorders(OutlineSource):
    """The outline of one country, from its own administration.

    The country must already be known, from a source of the whole world.
    """

    authority = Authority.OFFICIAL
    #: ISO 3166-1 alpha-3 code.
    country: str

    def facts(self, records, dataset):
        territory_id = self._territory_id()
        versions = []
        for record in records:
            try:
                versions.append((record.valid, unite(record.parts)))
            except UnusableShape as error:
                yield Rejection(f"shape/{record.valid.start}", str(error))
        for valid, geometry in merge(versions):
            yield Fact(
                f"shape/{valid.start}",
                ShapeFact(
                    territory=territory_id,
                    perspective=self.code,
                    geometry=geometry,
                    valid=valid,
                    source=dataset.citation,
                ),
            )

    def finish(self, dataset):
        publish_borders(self.code, self.name, dataset)
        ensure_rule(self.code, self.authority, self._territory_id())

    def _territory_id(self):
        codes = TerritoryCode.objects.current().filter(
            scheme__key="iso-3166-1-alpha-3", code=self.country, valid_to_latest=None
        )
        found = codes.values_list("territory_id", flat=True).first()
        if found is None:
            raise LookupError(
                f"No territory has the code {self.country}: import the borders of the world first."
            )
        return found


class FranceBorders(OfficialBorders):
    code = "ign-france"
    name = "Frontières officielles de la France (IGN)"
    provider = IgnProvider()
    country = "FRA"


class ReferenceBorders(Pipeline):
    """For each territory and period, the outline of the best ranked source that has one.

    The ranking is the one of the source rules, in the administration. Run this pipeline again
    after changing them.
    """

    code = _REFERENCE
    name = "Frontières de référence (choix de la meilleure source)"
    followed_by = (_TAKEOVERS,)
    # A new edition of a source, or a new ranking, can change many of them.
    max_withdrawn_share = 1

    def facts(self, records, dataset):
        sources = [p.code for p in get_pipelines().values() if isinstance(p, OutlineSource)]
        outlines = {}
        shapes = GeometryVersion.objects.current().filter(perspective__key__in=sources)
        for shape in shapes.select_related("perspective").order_by("pk"):
            of_territory = outlines.setdefault(shape.territory_id, {})
            of_territory.setdefault(shape.perspective.key, []).append(shape)
        ranking = SourceRanking(DOMAIN, SUBJECT)
        for territory_id, by_source in outlines.items():
            taken = []
            for ranked in ranking.rank(str(territory_id), by_source):
                chosen = by_source[ranked.code]
                for shape in chosen:
                    for valid in subtract(shape.valid, taken):
                        yield Fact(
                            f"shape/{territory_id}/{valid.start}",
                            ShapeFact(
                                territory=territory_id,
                                perspective=REFERENCE,
                                geometry=bytes(shape.geometry.wkb),
                                valid=valid,
                                source=shape.source,
                            ),
                        )
                taken += [shape.valid for shape in chosen]

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()


class BorderTakeovers(Pipeline):
    """Mergers, splits and absorptions, computed from the borders of all the sources."""

    code = _TAKEOVERS
    name = "Fusions, scissions et absorptions (calculées)"
    # A new edition of the borders can change many of them.
    max_withdrawn_share = 1

    def facts(self, records, dataset):
        # On the day the map changes source, outlines change but the world does not.
        ignored = {border.since for border in (PresentBorders, HistoricalBorders)}
        for takeover in find_takeovers(REFERENCE, ignored=ignored):
            yield Fact(
                f"{takeover.successor}/{takeover.predecessor}",
                RelationFact(
                    subject=takeover.successor,
                    type=TAKES_OVER,
                    object=takeover.predecessor,
                    perspective=REFERENCE,
                    valid=TemporalRange(takeover.on, PartialDate.open()),
                    source="Computed by WorldInContext from the reference outlines: "
                    f"{takeover.share_of_predecessor:.0%} of the former territory, "
                    f"{takeover.share_of_successor:.0%} of the new one.",
                ),
            )

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()
