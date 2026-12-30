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

from worldincontext.politics.government.places import Places
from worldincontext.providers.commons_images import CommonsImagesProvider
from worldincontext.providers.wikidata_emblems import EMBLEM_PROPERTIES, WikidataEmblemsProvider

from .publication import publish

_ISO = "iso-3166-1-alpha-3"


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
            schemes=[scheme for scheme in EMBLEM_PROPERTIES if scheme in places.schemes()],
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
        said, known = defaultdict(list), set()
        # The countries first: their images are then the first to be downloaded.
        # Of two statements about the same emblem, the one with dates wins.
        ranks = {"wikidata": 0, _ISO: 1}
        usable.sort(key=lambda record: (ranks.get(record.scheme, 2), record.start is None))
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
            for territory, days in _bearers(places, record, valid):
                if record.scheme == "wikidata":
                    known.add((territory, record.kind))
                elif record.scheme == _ISO and (territory, record.kind) in known:
                    continue  # Only for a country whose item is of something else, as a region.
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

    def finish(self, dataset):
        publish("wikidata-emblems", Emblems.provider)


def _period(record):
    end = PartialDate.unknown() if record.has_ended else PartialDate.open()
    return TemporalRange(record.start or PartialDate.unknown(), record.end or end)


def _bearers(places, record, valid):
    """The territories that bore this emblem, and when."""
    today = timezone.localdate()
    if record.scheme == "wikidata":
        holders = places.found["wikidata", record.code]
        present = {
            territory
            for territory, held in holders
            if held.end.latest is None or held.end.latest > today
        }
        if present:
            # A state of today, which knows its own past. Sources sometimes give its item to
            # another one before it, such as that of China to the Republic of China.
            yield from ((territory, valid) for territory in sorted(present))
            return
        # A former state or regime: what has no date stops with it, like the flag of Zaire.
        for territory, held in holders:
            if days := _during(valid, held):
                yield territory, days
        return
    wanted = valid
    if valid.end == PartialDate.open():
        # A code can have had another holder: this is about the one of today.
        wanted = TemporalRange(today, PartialDate.open())
    found = places.at(record.scheme, record.code, wanted)
    if len(found) == 1:
        yield found.pop(), valid


def _during(valid, held):
    """``valid``, with the bounds of ``held`` instead of those not known. None if they are apart."""
    if not _overlap(valid, held):
        return None
    start = held.start if valid.start.earliest is None else valid.start
    end = held.end if valid.end.latest is None else valid.end
    if start.earliest and end.latest and start.earliest >= end.latest:
        return None
    return TemporalRange(start, end)


def _overlap(one, other):
    def before(first, second):
        return bool(
            first.end.earliest and second.start.latest and first.end.earliest <= second.start.latest
        )

    return not before(one, other) and not before(other, one)
