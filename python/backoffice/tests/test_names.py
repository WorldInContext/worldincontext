import json

import pytest
import requests
from data_bridge import DownloadError
from django.core.management import call_command
from django_data_bridge.models import Issue, Run
from django_geography_core.models import CodeScheme, Territory, TerritoryCode, TerritoryName
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.geography.borders.names import WikidataNames
from worldincontext.providers.wikidata import WikidataProvider


class Wikidata:
    """Answers like the API, without the network."""

    def __init__(self):
        self.names = {"Q1": ("un", "One"), "Q2": ("deux", "Two"), "Q4": ("Roi", "King")}
        self.names["Q5"] = ("cinq", "Five")
        self.refusals = []
        self.asked = []
        self.waits = []

    def get(self, session, url, params, timeout):
        items = params["ids"].split("|")
        self.asked.append(items)
        response = requests.Response()
        if self.refusals:
            response.status_code, response.headers["Retry-After"] = self.refusals.pop(0)
            response._content = b'{"error": {"code": "maxlag", "info": "Waiting"}}'
            return response
        response.status_code = 200
        entities = {}
        for item in items:
            if item not in self.names:
                entities[item] = {"missing": True}
                continue
            french, english = self.names[item]
            entities[item] = {
                "labels": {"fr": {"value": french}, "en": {"value": "Something else"}},
                "aliases": {"en": [{"value": f"The {english} (1900–1950)"}]},
            }
        response._content = json.dumps({"entities": entities}).encode()
        return response


@pytest.fixture
def wikidata(monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    fake = Wikidata()
    monkeypatch.setattr("requests.Session.get", lambda *a, **k: fake.get(*a, **k))
    monkeypatch.setattr("time.sleep", fake.waits.append)
    return fake


def fetch(path, items):
    provider = WikidataProvider()
    provider.fetch(provider.describe(), path, items=items)
    return dict(provider.read(path))


def test_items_are_asked_in_batches_and_as_slowly_as_wanted(wikidata, tmp_path):
    # A server that is late refuses with a status of 200.
    wikidata.refusals = [(429, "37"), (200, "5")]
    names = fetch(tmp_path / "a", [f"Q{n}" for n in range(1, 121)])
    assert [len(items) for items in wikidata.asked] == [50, 50, 50, 50, 20]
    assert wikidata.waits == [37, 5]
    assert len(names) == 120
    assert names["Q1"]["labels"]["fr"] == "un"
    assert names["Q3"] == {"labels": {}, "aliases": {}}


def test_a_lasting_refusal_is_an_error(wikidata, tmp_path):
    wikidata.refusals = [(429, "1")] * 5
    with pytest.raises(DownloadError, match="Rate limit"):
        fetch(tmp_path / "a", ["Q1"])


def named(label, item, first, last):
    territory = Territory.objects.create(label=label)
    coded(territory, item, first, last)
    TerritoryName.objects.create(
        territory=territory,
        language="en",
        name=label,
        valid=TemporalRange(PartialDate.year(first), PartialDate.year(last)),
        source="test",
    )
    return territory


def coded(territory, item, first, last, source="test"):
    scheme, _ = CodeScheme.objects.get_or_create(key="wikidata", defaults={"name": "Wikidata"})
    valid = TemporalRange(PartialDate.year(first), PartialDate.year(last))
    TerritoryCode.objects.create(
        territory=territory, scheme=scheme, code=item, valid=valid, source=source
    )


@pytest.mark.django_db
def test_names_fill_what_other_sources_leave(wikidata, monkeypatch, world_loaded):
    # Half of these few items are wrong on purpose.
    monkeypatch.setattr(WikidataNames, "max_set_aside_share", 1)
    monkeypatch.setattr(WikidataNames, "followed_by", ())
    one = named("One", "Q1", 1900, 1950)
    two = named("Two", "Q2", 1900, 1950)
    named("Three", "Q3", 1900, 1950)
    named("Kingdom", "Q4", 1900, 1950)
    # Two sources agree on the item: its English name does not matter.
    five = named("Fifth Republic", "Q5", 1900, 1950)
    coded(five, "Q5", 1950, 1960, source="another")
    TerritoryName.objects.create(
        territory=two,
        language="fr",
        name="Déjà nommé",
        source="test",
        valid=TemporalRange(PartialDate.year(1940), PartialDate.open()),
    )

    def current():
        names = TerritoryName.objects.current().filter(language="fr")
        rows = [(name.territory_id, name.name, str(name.valid)) for name in names]
        # Not in the database: the order of accents depends on its collation.
        return sorted(rows, key=lambda row: row[1:])

    call_command("run_pipeline", "wikidata-names")
    assert current() == [
        (five.pk, "Cinq", "[1900, 1950)"),
        (five.pk, "Cinq", "[1950, 1960)"),
        (two.pk, "Deux", "[1900, 1940)"),
        (two.pk, "Déjà nommé", str(TemporalRange(PartialDate.year(1940), PartialDate.open()))),
        (one.pk, "Un", "[1900, 1950)"),
    ]
    # The last one is the item of a king, not of his kingdom.
    assert set(Issue.objects.values_list("reason", flat=True)) == {
        "Wikidata has no name for Q3 in 'fr'.",
        "Q4 is 'Something else' in Wikidata, not 'Kingdom'.",
    }

    # Its own names are not those of another source.
    call_command("run_pipeline", "wikidata-names")
    assert Run.objects.filter(is_requested=True).first().unchanged == 4

    wikidata.names["Q1"] = ("premier", "One")
    call_command("run_pipeline", "wikidata-names")
    assert [row[1] for row in current()] == ["Cinq", "Cinq", "Deux", "Déjà nommé", "Premier"]
