"""The sources of borders, and how the map chooses between them.

Each source records its outlines in its own perspective. ``ReferenceBorders`` then keeps, for each
territory and period, those of the best ranked source.

To add a source of the whole world, write a provider that yields ``BorderRecord`` and a
``BorderPipeline``. For the administration of a country, write a provider that yields
``OfficialOutline`` and an ``OfficialBorders``. Every pipeline of this module is declared.
"""

from datetime import date, timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_data_bridge.pipelines import get_pipelines
from django_data_coverage.models import Authority
from django_data_coverage.ranking import SourceRanking
from django_geography_core.loading import RelationFact, ShapeFact, TerritoryLoader
from django_geography_core.models import GeometryVersion
from django_geography_core.succession import find_takeovers
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.bkg import BkgProvider
from worldincontext.providers.bkg_divisions import SINCE as GERMANY_SINCE
from worldincontext.providers.bkg_divisions import BkgDivisionsProvider
from worldincontext.providers.bkg_gemeinden import SINCE as GEMEINDEN_SINCE
from worldincontext.providers.bkg_gemeinden import BkgGemeindenProvider
from worldincontext.providers.census_borders import SINCE as CENSUS_SINCE
from worldincontext.providers.census_borders import CensusBordersProvider
from worldincontext.providers.census_divisions import CensusDivisionsProvider
from worldincontext.providers.census_places_outlines import CensusPlacesProvider
from worldincontext.providers.cliopatria import EARLIER_NAMES, CliopatriaProvider
from worldincontext.providers.ign import IgnProvider
from worldincontext.providers.ign_communes import IgnCommunesProvider
from worldincontext.providers.ign_divisions import SINCE as FRANCE_SINCE
from worldincontext.providers.ign_divisions import IgnDivisionsProvider
from worldincontext.providers.natural_earth import NaturalEarthProvider

from .corrections import CORRECTIONS, OutlineMissing, correct
from .coverage import DOMAIN, SUBJECT, ensure_rule, publish_borders, recorded_territories
from .divisions import find_territory, recognize
from .facts import UnusableShape, border_facts, is_leftover, merge, subtract, unite
from .items import WikidataItems
from .names import WikidataNames, names_during
from .records import KnownTerritory
from .regimes import follow_states
from .setup import (
    BY_PARENT,
    LEVELS,
    REFERENCE,
    TAKES_OVER,
    ensure_source_perspective,
    ensure_vocabulary,
)

__all__ = [
    "BorderCorrections",
    "BorderTakeovers",
    "FranceBorders",
    "FranceCommunes",
    "FranceDivisions",
    "GermanyBorders",
    "GermanyDivisions",
    "GermanyGemeinden",
    "HistoricalBorders",
    "PresentBorders",
    "ReferenceBorders",
    "UnitedStatesBorders",
    "UnitedStatesDivisions",
    "UnitedStatesPlaces",
    "WikidataItems",
    "WikidataNames",
]

#: Cliopatria describes the years up to 2024, Natural Earth the present.
PRESENT = date(2025, 1, 1)
_CORRECTIONS = "border-corrections"
_REFERENCE = "reference-borders"
_TAKEOVERS = "border-takeovers"


class OutlineSource(Pipeline):
    """A source of outlines, recorded in a perspective that has the code of the pipeline."""

    followed_by = (_REFERENCE,)
    authority = Authority.COMMUNITY
    #: The day on which the map starts to rely on this source, if nothing happened that day.
    since: date | None = None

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

    until: date | None = None

    def facts(self, records, dataset):
        return border_facts(
            records,
            source=dataset.citation,
            outlines=self.code,
            since=self.since or date.min,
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
    followed_by = (_CORRECTIONS,)
    revision = 2  # One territory for a state whose regime changes.

    def finish(self, dataset):
        super().finish(dataset)
        states = {name: state for name, (state, _, _) in EARLIER_NAMES.items()}
        follow_states(self.get_sink().namespace, states, recorded_territories(self.code))


class BorderCorrections(OutlineSource):
    """The states that Cliopatria forgets or draws inside another, each with its justification.

    Nothing is drawn by hand: see ``corrections``. They come before Cliopatria for the
    territories they concern, and after the administration of a country.
    """

    code = _CORRECTIONS
    name = "Corrections de WorldInContext (à partir de Cliopatria)"
    # A new edition of Cliopatria can make them useless, or need a review of each.
    max_withdrawn_share = 1
    max_set_aside_share = 1

    def prepare(self):
        ensure_vocabulary()
        ensure_source_perspective(self.code, self.name, "\n".join(c.source() for c in CORRECTIONS))

    def facts(self, records, dataset):
        for correction in CORRECTIONS:
            try:
                outlines = list(correct(correction, HistoricalBorders.code))
            except (OutlineMissing, UnusableShape) as error:
                yield Rejection(f"shape/{correction.wikidata}/{correction.since}", str(error))
                continue
            for outline in outlines:
                yield Fact(
                    f"shape/{outline.territory}/{outline.valid.start}",
                    ShapeFact(
                        territory=outline.territory,
                        perspective=self.code,
                        geometry=outline.geometry,
                        valid=outline.valid,
                        source=correction.source(),
                    ),
                )
                yield from names_during(outline.territory, [outline.valid], self.code)

    def finish(self, dataset):
        credits = HistoricalBorders.provider.describe()
        for territory_id in publish_borders(self.code, self.name, credits):
            ensure_rule(self.code, self.authority, territory_id)
            ensure_rule(HistoricalBorders.code, self.authority, territory_id, position=1)


class OfficialBorders(OutlineSource):
    """The outlines of a country, today and in the past, from its own administration.

    The territories must already be known, from a source of the whole world.
    """

    authority = Authority.OFFICIAL
    needs: tuple[str, ...] = (PresentBorders.code,)
    # A source of the world that comes later would find the names already taken.
    after = (HistoricalBorders.code, WikidataNames.code)

    def facts(self, records, dataset):
        versions = {}
        for record in records:
            of_territory = versions.setdefault(
                find_territory(KnownTerritory(country=record.country, wikidata=record.wikidata)), []
            )
            try:
                of_territory.append((record.valid, unite(record.parts)))
            except UnusableShape as error:
                key = f"shape/{record.country or record.wikidata}/{record.valid.start}"
                yield Rejection(key, str(error))
        for territory_id, outlines in versions.items():
            for valid, geometry in merge(outlines):
                yield Fact(
                    f"shape/{territory_id}/{valid.start}",
                    ShapeFact(
                        territory=territory_id,
                        perspective=self.code,
                        geometry=geometry,
                        valid=valid,
                        source=dataset.citation,
                    ),
                )
            yield from names_during(territory_id, [valid for valid, _ in outlines], self.code)

    def finish(self, dataset):
        for territory_id in publish_borders(self.code, self.name, dataset):
            ensure_rule(self.code, self.authority, territory_id)


class FranceBorders(OfficialBorders):
    code = "ign-france"
    name = "Frontières officielles de la France (IGN)"
    provider = IgnProvider()
    since = PRESENT
    refresh_every = timedelta(days=30)


class GermanyBorders(OfficialBorders):
    """Its first days are those of real events: they are not a change of source."""

    code = "bkg-germany"
    name = "Frontières officielles de l'Allemagne (BKG)"
    provider = BkgProvider()
    needs = (PresentBorders.code, HistoricalBorders.code)  # West and East Germany


class UnitedStatesBorders(OfficialBorders):
    code = "census-united-states"
    name = "Frontières officielles des États-Unis (Census Bureau)"
    provider = CensusBordersProvider()
    since = CENSUS_SINCE


class Divisions(Pipeline):
    """The divisions of a country at every level, today and in the past, from its administration.

    Each level has its own perspective, that the divisions of all the countries share. Only one
    source describes each country, so there is nothing to choose. The countries must already be
    known, from a source of the whole world.
    """

    followed_by: tuple[str, ...] = (_TAKEOVERS,)
    needs: tuple[str, ...] = (PresentBorders.code,)

    def facts(self, records, dataset):
        return border_facts(recognize(records), source=dataset.citation, since=self.since)

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()

    def finish(self, dataset):
        publish_borders(self.code, self.name, dataset)


class FranceDivisions(Divisions):
    code = "ign-france-divisions"
    name = "Régions et départements de France (IGN, Insee)"
    provider = IgnDivisionsProvider()
    since = FRANCE_SINCE
    refresh_every = timedelta(days=30)
    revision = 2  # With the local authorities that are neither a region nor a department.


class GermanyDivisions(Divisions):
    code = "bkg-germany-divisions"
    name = "Länder, Bezirke et Kreise d'Allemagne (BKG)"
    provider = BkgDivisionsProvider()
    since = GERMANY_SINCE
    needs = (PresentBorders.code, HistoricalBorders.code)  # West and East Germany


class UnitedStatesDivisions(Divisions):
    code = "census-united-states-divisions"
    name = "États et comtés des États-Unis (Census Bureau)"
    provider = CensusDivisionsProvider()
    since = CENSUS_SINCE


class Cities(Divisions):
    """The smallest divisions of a country. Those that contain them must already be known."""

    # Their mergers are not computed: there are thousands of them.
    followed_by = ()
    max_duration = timedelta(hours=2)


class FranceCommunes(Cities):
    code = "ign-france-communes"
    name = "Communes de France (IGN, Insee)"
    provider = IgnCommunesProvider()
    since = FRANCE_SINCE
    needs = (PresentBorders.code, FranceDivisions.code)
    refresh_every = timedelta(days=30)


class GermanyGemeinden(Cities):
    code = "bkg-germany-gemeinden"
    name = "Gemeinden d'Allemagne (BKG, Destatis)"
    provider = BkgGemeindenProvider()
    since = GEMEINDEN_SINCE
    needs = (PresentBorders.code, GermanyDivisions.code)
    refresh_every = timedelta(days=90)


class UnitedStatesPlaces(Cities):
    code = "census-united-states-places"
    name = "Villes des États-Unis (Census Bureau)"
    provider = CensusPlacesProvider()
    since = CENSUS_SINCE
    needs = (PresentBorders.code, UnitedStatesDivisions.code)


def _outline_sources():
    return [p for p in get_pipelines().values() if isinstance(p, OutlineSource)]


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
        sources = [source.code for source in _outline_sources()]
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
                        if valid != shape.valid and is_leftover(valid):
                            continue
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
        ignored = {source.since for source in _outline_sources() if source.since}
        for takeover, perspective in self._takeovers(ignored):
            yield Fact(
                f"{takeover.successor}/{takeover.predecessor}",
                RelationFact(
                    subject=takeover.successor,
                    type=TAKES_OVER,
                    object=takeover.predecessor,
                    perspective=perspective,
                    valid=TemporalRange(takeover.on, PartialDate.open()),
                    source="Computed by WorldInContext from the reference outlines: "
                    f"{takeover.share_of_predecessor:.0%} of the former territory, "
                    f"{takeover.share_of_successor:.0%} of the new one.",
                ),
            )

    def _takeovers(self, ignored):
        for perspective in (REFERENCE, *(set(LEVELS.values()) - BY_PARENT)):
            for takeover in find_takeovers(perspective, ignored=ignored):
                yield takeover, perspective

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()
