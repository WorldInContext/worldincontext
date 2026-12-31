"""The news of a month, from a small page with the form of the real ones."""

import json
import zipfile
from datetime import date

import pytest
from data_bridge import DownloadError, Fact, Rejection
from django.core.management import call_command
from django_events.models import Event
from django_temporal_core import TemporalRange
from django_temporal_core.models import Place

from worldincontext.providers import wikipedia_news
from worldincontext.providers.wikidata_places import WikidataPlacesProvider
from worldincontext.providers.wikipedia_news import WikipediaNewsProvider, _located, _news

NOTE = '<sup id="cite_ref-{0}" class="reference"><a href="#cite_note-{0}">[{0}]</a></sup>'
PAGE = f"""
<div class="toc"><h2>Sommaire</h2><ul><li><a href="#x">1 Événements</a></li></ul></div>
<table><tbody><tr><td><ul><li>3 janvier : dans un cadre</li></ul></td></tr></tbody></table>
<div class="mw-heading"><h2 id="x">Événements</h2></div>
<ul><li><a href="/wiki/1er_janvier" title="1er janvier"><abbr>1<sup>er</sup></abbr>&#160;janvier</a>
&#160;: <ul><li>la <a href="/wiki/Croatie" title="Croatie">Croatie</a> change de monnaie
{NOTE.format(1)}&#160;;</li><li>à <a href="/wiki/Lima" title="Lima">Lima</a>, au
<a href="/wiki/P" title="Pérou">Pérou</a>, un <i>pont</i> ouvre.</li></ul></li>
<li><time datetime="01-28">28 janvier</time> - <time>2 février 2020</time>&#160;: une grève.</li>
<li>30 décembre - 2 janvier : un sommet.</li>
<li>31 février : rien.</li>
<li>Des incendies continuent.</li></ul>
<div><h2>Décès</h2></div><ul><li>4 janvier : quelqu'un.</li></ul>
<div><h2>Notes et références</h2></div>
<ol class="references"><li id="cite_note-1"><a href="#cite_ref-1">↑</a> <a class="external text"
href="https://www.lemonde.fr/a">Titre</a>, <a class="external" href="https://archive.org">copie</a>
</li></ol>
"""
PLACES = {
    "Croatie": {"item": "Q224", "countries": ["Q224"]},
    "Lima": {"item": "Q2868", "countries": ["Q419"]},
    "Pérou": {"item": "Q419", "countries": ["Q419"]},
}


def test_each_event_has_its_day_its_places_and_its_sources():
    found = list(_news(PAGE, 2020, 1, PLACES))
    events = [item.payload for item in found if isinstance(item, Fact)]
    page = "https://fr.wikipedia.org/wiki/Janvier_2020"
    assert [(event.title, event.valid, event.citation) for event in events] == [
        (
            "La Croatie change de monnaie",
            TemporalRange(date(2020, 1, 1), date(2020, 1, 2)),
            f"{page}, lemonde.fr",
        ),
        (
            "À Lima, au Pérou, un pont ouvre",
            TemporalRange(date(2020, 1, 1), date(2020, 1, 2)),
            page,
        ),
        ("Une grève", TemporalRange(date(2020, 1, 28), date(2020, 2, 3)), page),
        ("Un sommet", TemporalRange(date(2019, 12, 30), date(2020, 1, 3)), page),
    ]
    # The town says enough: its country would be marked in its middle.
    assert [event.places for event in events[:2]] == [
        (("wikidata", "Q224"),),
        (("wikidata", "Q2868"),),
    ]
    assert [item.reason for item in found if isinstance(item, Rejection)] == [
        "rien: « 31 février : » is not a day.",
        "Des incendies continuent: no day.",
    ]


def test_a_long_event_is_cut_after_a_word_and_kept_whole():
    text = "mot " * 100
    [fact] = _news(f"<h2>Événements</h2><ul><li>3 mai : {text}</li></ul>", 2021, 5, {})
    assert len(fact.payload.title) <= 300 and fact.payload.title.endswith("mot…")
    assert fact.payload.note == "Mot " + ("mot " * 99).strip()


@pytest.mark.parametrize(
    ("dates", "start", "end"),
    [
        ("À partir du 8 juillet", date(2021, 7, 8), date(2021, 7, 9)),
        ("16 aux 31 juillet", date(2021, 7, 16), date(2021, 8, 1)),
    ],
)
def test_other_ways_to_write_the_days(dates, start, end):
    [fact] = _news(f"<h2>Événements</h2><ul><li>{dates} : un fait.</li></ul>", 2021, 7, {})
    assert fact.payload.valid == TemporalRange(start, end)


def test_a_country_alone_is_kept():
    assert _located(["Pérou"], PLACES) == ["Q419"]
    assert _located(["Inconnu"], PLACES) == []


@pytest.fixture
def wikipedia(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    asked = []

    class Today(date):
        @classmethod
        def today(cls):
            return cls(2020, 4, 2)

    def page(self, session, url, title):
        asked.append(title)
        if title in page.missing:
            raise DownloadError("429")
        return PAGE.replace("janvier", title.split()[0].lower()) if title != "Avril 2020" else None

    page.missing = {"Janvier 2020"}
    monkeypatch.setattr(wikipedia_news, "date", Today)
    monkeypatch.setattr(WikipediaNewsProvider, "_page", page)
    monkeypatch.setattr(WikipediaNewsProvider, "_places", lambda *_: PLACES)
    monkeypatch.setattr(
        WikidataPlacesProvider,
        "_labels",
        lambda self, session, items: {item: f"Lieu {item}" for item in items},
    )
    monkeypatch.setattr(
        WikidataPlacesProvider,
        "_ask",
        lambda self, session, query: [{"item": "Q2868", "point": "Point(-77 -12)"}],
    )
    return page, asked


@pytest.mark.django_db
def test_a_run_goes_on_where_the_last_one_stopped(wikipedia):
    page, asked = wikipedia
    call_command("run_pipeline", "wikipedia-news")
    assert asked == ["Avril 2020", "Mars 2020", "Février 2020", "Janvier 2020"]
    before = Event.objects.current().filter(category__code="news").count()
    assert before
    assert Place.objects.get(code="Q2868").name == "Lieu Q2868"

    # The last two months can still change. The others are not asked again.
    asked.clear()
    page.missing = set()
    call_command("run_pipeline", "wikipedia-news")
    assert asked == ["Avril 2020", "Mars 2020", "Janvier 2020"]
    assert Event.objects.current().filter(category__code="news").count() > before


def test_nothing_at_all_is_a_failure(wikipedia, tmp_path):
    page, _ = wikipedia
    page.missing = {"Avril 2020"}
    provider = WikipediaNewsProvider()
    with pytest.raises(DownloadError):
        provider.fetch(provider.describe(), tmp_path / "file")


def test_the_places_are_beside_the_pages(wikipedia, tmp_path):
    provider = WikipediaNewsProvider()
    provider.fetch(provider.describe(), tmp_path / "file")
    with zipfile.ZipFile(tmp_path / "file") as archive:
        assert archive.namelist() == ["2020-02.html", "2020-03.html", "places.json"]
        assert json.loads(archive.read("places.json")) == PLACES
