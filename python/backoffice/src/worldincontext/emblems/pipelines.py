"""The flags and coats of arms of the territories, on the days when they were in use."""

from collections import defaultdict
from datetime import timedelta

from data_bridge import Fact, Rejection
from django.db.models import Min
from django.utils import timezone
from django_data_bridge import Pipeline
from django_geography_core.loading import (
    EmblemFact,
    EmblemImageLoader,
    TerritoryLoader,
)
from django_geography_core.models import EmblemImage, TerritoryEmblem
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.borders.facts import merge
from worldincontext.government.places import Places
from worldincontext.providers.commons_images import CommonsImagesProvider
from worldincontext.providers.wikidata_emblems import WikidataEmblemsProvider
from worldincontext.providers.wikidata_government import PLACE_PROPERTIES


class Emblems(Pipeline):
    """What Wikidata says, with its gaps: many flags have no dates, and few are said official.

    An emblem without dates stays possible on every day of its territory, and is marked as such.
    """

    code = "wikidata-emblems"
    name = "Drapeaux et blasons (Wikidata)"
    provider = WikidataEmblemsProvider()
    needs = ("natural-earth",)
    after = (
        "cliopatria",
        "ign-france-divisions",
        "bkg-germany-divisions",
        "census-united-states-divisions",
        "ign-france-communes",
        "bkg-germany-gemeinden",
        "census-united-states-places",
    )
    followed_by = ("commons-emblem-images",)
    refresh_every = timedelta(days=30)
    keep_files = 1

    def fetch(self, dataset, path):
        places = Places()
        return self.provider.fetch(
            dataset,
            path,
            items=places.codes("wikidata"),
            schemes=[scheme for scheme in PLACE_PROPERTIES if scheme in places.schemes()],
        )

    def facts(self, records, dataset):
        places, usable = Places(), []
        for record in records:
            if isinstance(record, Rejection):
                yield record
            else:
                usable.append(record)
        # Without dates, the emblem to use today says that the others are former ones.
        preferred = {(r.scheme, r.code, r.kind) for r in usable if r.is_preferred}
        states = _states(places)
        said = defaultdict(list)
        # The countries first: their images are then the first to be downloaded.
        # Of two statements about the same emblem, the one with dates wins.
        usable.sort(key=lambda record: (record.scheme != "wikidata", record.start is None))
        for record in usable:
            has_dates = record.start or record.end
            if (
                (record.scheme, record.code, record.kind) in preferred
                and not record.is_preferred
                and not has_dates
            ):
                continue
            try:
                valid = _period(record)
            except ValueError:
                yield Rejection(record.key, f"{record.file}: it ends before it starts.")
                continue
            for territory, days in _bearers(places, states, record, valid):
                # Two codes can lead to one place, and two items give it the same emblem.
                twins = said[territory, record.kind, record.file]
                if any(_overlap(days, other) for other in twins):
                    continue
                twins.append(days)
                yield Fact(
                    f"{territory}/{record.key}/{days.start}",
                    EmblemFact(
                        territory=territory,
                        kind=record.kind,
                        image=record.file,
                        is_unofficial=record.is_unofficial,
                        valid=days,
                        source=record.evidence,
                    ),
                )

    def get_sink(self):
        return TerritoryLoader(self.code)


class EmblemImages(Pipeline):
    """The images of the emblems. It takes several runs, one a day, to have them all."""

    code = "commons-emblem-images"
    name = "Images des drapeaux et des blasons (Wikimedia Commons)"
    provider = CommonsImagesProvider()
    needs = ("wikidata-emblems",)
    refresh_every = timedelta(days=1)
    keep_files = 1
    max_duration = timedelta(hours=2)
    # Those still to download are set aside.
    max_set_aside_share = 1

    def fetch(self, dataset, path):
        emblems = TerritoryEmblem.objects.current().values("image").annotate(first=Min("pk"))
        known = EmblemImage.objects.values_list("key", "checksum", "media_type", "content")
        return self.provider.fetch(
            dataset,
            path,
            # Flags first, then in the order of the import: the countries come first.
            files=[
                *emblems.filter(kind="flag").order_by("first").values_list("image", flat=True),
                *emblems.exclude(kind="flag").order_by("first").values_list("image", flat=True),
            ],
            known={
                key: (checksum, media_type, bytes(content))
                for key, checksum, media_type, content in known
            },
        )

    def get_sink(self):
        return EmblemImageLoader()


def _period(record):
    end = PartialDate.unknown() if record.has_ended else PartialDate.open()
    return TemporalRange(record.start or PartialDate.unknown(), record.end or end)


def _states(places):
    """When each territory was the state of each item, for those that had several.

    A country keeps one territory when its regime changes: the flag of Zaire must stop with it.
    """
    items, periods = defaultdict(set), defaultdict(list)
    for item in places.codes("wikidata"):
        for territory, valid in places.found["wikidata", item]:
            items[territory].add(item)
            periods[territory, item].append((valid, None))
    return {
        key: [valid for valid, _ in merge(found)]
        for key, found in periods.items()
        if len(items[key[0]]) > 1
    }


def _bearers(places, states, record, valid):
    """The territories that bore this emblem, and when."""
    if record.scheme == "wikidata":
        for territory in sorted(places.having(record.scheme, record.code)):
            for state in states.get((territory, record.code), [None]):
                if days := _during(valid, state):
                    yield territory, days
        return
    wanted = valid
    if valid.end == PartialDate.open():
        # A code can have had another holder: this is about the one of today.
        wanted = TemporalRange(timezone.localdate(), PartialDate.open())
    found = places.at(record.scheme, record.code, wanted)
    if len(found) == 1:
        yield found.pop(), valid


def _during(valid, state):
    """``valid`` limited to a regime, or None if they have no day in common."""
    if state is None:
        return valid
    start, end = valid.start, valid.end
    if state.start.earliest and (start.earliest is None or start.earliest < state.start.earliest):
        start = state.start
    if state.end.latest and (end.latest is None or end.latest > state.end.latest):
        end = state.end
    if start.earliest and end.latest and start.earliest >= end.latest:
        return None
    return TemporalRange(start, end)


def _overlap(one, other):
    def before(first, second):
        return bool(
            first.end.earliest and second.start.latest and first.end.earliest <= second.start.latest
        )

    return not before(one, other) and not before(other, one)
