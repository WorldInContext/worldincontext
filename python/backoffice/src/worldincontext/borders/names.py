"""Names of the territories in the languages that the sources of borders do not give."""

import re
import unicodedata
from collections import defaultdict
from datetime import timedelta

from data_bridge import Fact, Rejection
from django_data_bridge import Pipeline
from django_geography_core.loading import NameFact, TerritoryLoader
from django_geography_core.models import TerritoryCode, TerritoryName

from worldincontext.providers.wikidata import WikidataProvider

from .coverage import recorded_by
from .facts import merge, subtract

_ITEM = re.compile(r"Q[1-9][0-9]*")
#: The language in which the sources of borders and Wikidata are compared.
_COMMON = "en"
#: What Wikidata adds to tell two items apart, as in "Federal Republic of Germany (1949–1990)".
_PRECISION = re.compile(r"\s*\([^()]*\)$")
_MINOR_WORDS = {"the", "of", "and"}


def names_during(territory_id, periods, pipeline):
    """Facts that name a territory while its outline is known but not its name.

    Each gap gets the name that follows it, or else the one that comes before. ``pipeline`` is
    the code of the one that asks: its own names are not those of another source.
    """
    by_language = {}
    others = TerritoryName.objects.current().filter(territory=territory_id)
    for name in others.exclude(pk__in=recorded_by(pipeline, TerritoryName)).order_by("pk"):
        by_language.setdefault(name.language, []).append(name)
    for language, names in by_language.items():
        starts = {name.valid.start: name for name in reversed(names)}
        ends = {name.valid.end: name for name in reversed(names)}
        for valid, _ in merge([(period, None) for period in periods]):
            for gap in subtract(valid, [name.valid for name in names]):
                name = starts.get(gap.end) or ends.get(gap.start)
                if name is None:
                    continue
                yield Fact(
                    f"name/{territory_id}/{language}/{gap.start}",
                    NameFact(
                        territory=territory_id,
                        language=language,
                        name=name.name,
                        valid=gap,
                        source=name.source,
                    ),
                )


class WikidataNames(Pipeline):
    """The name of each territory over the period for which its Wikidata item is known.

    Cliopatria sometimes points to a related item, such as a king or a war. So a name is only
    used if two sources give this item to the territory, or if Wikidata also knows the item by
    one of the English names of the territory. The others are listed as issues.

    A name from another source always wins, on the days it covers. It runs after the
    borders of the world when they are loaded together, and names what they brought. It does not
    follow them by itself, because Wikidata may refuse to answer.
    """

    code = "wikidata-names"
    name = "Noms français (Wikidata)"
    provider = WikidataProvider()
    languages = ("fr",)
    needs = ("natural-earth", "cliopatria")
    # They extend the names to the days that only they describe.
    followed_by = ("border-corrections", "ign-france", "bkg-germany", "census-united-states")
    refresh_every = timedelta(days=30)
    revision = 2  # Cliopatria gives the items of a state to one territory.
    max_duration = timedelta(hours=1)  # Wikidata makes unidentified clients wait.

    def fetch(self, dataset, path):
        items = {code.code for code in self._codes() if _ITEM.fullmatch(code.code)}
        return self.provider.fetch(dataset, path, items=items, languages=(*self.languages, _COMMON))

    def facts(self, records, dataset):
        items, taken, known = dict(records), self._names_of_others(), self._common_names()
        sources = defaultdict(set)
        for code in self._codes():
            sources[code.territory_id, code.code].add(code.source)
        for code in self._codes():
            confirmed = len(sources[code.territory_id, code.code]) > 1
            for language in self.languages:
                unnamed = subtract(code.valid, taken.get((code.territory_id, language), ()))
                if not unnamed:
                    continue
                key = f"name/{code.territory_id}/{language}/{code.code}/{code.valid.start}"
                item = items.get(code.code) or {"labels": {}, "aliases": {}}
                name = item["labels"].get(language)
                if not name:
                    yield Rejection(key, f"Wikidata has no name for {code.code} in '{language}'.")
                    continue
                label = item["labels"].get(_COMMON, "")
                called = {_words(text) for text in (label, *item["aliases"].get(_COMMON, ()))}
                expected = known.get(code.territory_id, {})
                if not confirmed and not called & expected.keys():
                    yield Rejection(
                        key,
                        f"{code.code} is '{label or name}' in Wikidata, "
                        f"not {' or '.join(map(repr, expected.values()))}.",
                    )
                    continue
                for valid in unnamed:
                    yield Fact(
                        f"name/{code.territory_id}/{language}/{code.code}/{valid.start}",
                        NameFact(
                            territory=code.territory_id,
                            language=language,
                            # Wikidata writes "duché de Bavière": here it stands alone.
                            name=name[0].upper() + name[1:],
                            valid=valid,
                            source=f"{dataset.citation}wiki/{code.code}",
                        ),
                    )

    def get_sink(self):
        return TerritoryLoader(self.code)

    def _codes(self):
        return TerritoryCode.objects.current().filter(scheme__key="wikidata").order_by("pk")

    def _common_names(self):
        """The names of each territory in the common language, by their words."""
        known = {}
        for name in TerritoryName.objects.current().filter(language=_COMMON).order_by("pk"):
            known.setdefault(name.territory_id, {}).setdefault(_words(name.name), name.name)
        return known

    def _names_of_others(self):
        mine = set(recorded_by(self.code, TerritoryName))
        taken = {}
        for name in TerritoryName.objects.current().filter(language__in=self.languages):
            if name.pk not in mine:
                taken.setdefault((name.territory_id, name.language), []).append(name.valid)
        return taken


def _words(text):
    """What identifies a name, whatever its accents, its capitals and the order of its words."""
    plain = (
        unicodedata.normalize("NFKD", _PRECISION.sub("", text))
        .encode("ascii", "ignore")
        .decode()
        .lower()
    )
    return frozenset(re.findall(r"[a-z0-9]+", plain)) - _MINOR_WORDS or text
