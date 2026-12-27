"""The sources of borders, in the order in which the map uses them.

To add a source, write a provider that yields ``BorderRecord`` and a pipeline that says which
period it covers. To go further back, or to replace a source over some years, move the limits.
"""

from datetime import date

from data_bridge import Fact
from django_data_bridge import Pipeline
from django_geography_core.loading import RelationFact, TerritoryLoader
from django_geography_core.succession import find_takeovers
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.cliopatria import CliopatriaProvider
from worldincontext.providers.natural_earth import NaturalEarthProvider

from .coverage import publish_borders
from .facts import border_facts
from .setup import REFERENCE, TAKES_OVER, ensure_vocabulary

#: Cliopatria describes the years up to 2024, Natural Earth the present.
PRESENT = date(2025, 1, 1)
_TAKEOVERS = "border-takeovers"


class BorderPipeline(Pipeline):
    """Borders from one source, over the period for which the map relies on it."""

    followed_by = (_TAKEOVERS,)
    since = date.min
    until = None

    def facts(self, records, dataset):
        return border_facts(records, source=dataset.citation, since=self.since, until=self.until)

    def get_sink(self):
        return TerritoryLoader(self.code)

    def prepare(self):
        ensure_vocabulary()

    def finish(self, dataset):
        publish_borders(self.code, self.name, dataset)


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
