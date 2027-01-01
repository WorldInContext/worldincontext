"""The works of the museums, from small answers of each one and of Wikidata."""

import io
import json
import tarfile

import pytest
import requests
from data_bridge import DownloadError
from django.core.management import call_command
from django_biographies.models import Creation
from django_data_coverage.models import SourceRule

from worldincontext.providers import museum_works
from worldincontext.providers.joconde import _made
from worldincontext.providers.museum_works import MuseumWorksProvider, answer, years

MET = {
    "title": "Madame X", "objectName": "Painting", "culture": "American", "country": "",
    "medium": "Oil on canvas", "objectDate": "1883–84", "objectBeginDate": 1883,
    "objectEndDate": 1884, "department": "The American Wing", "GalleryNumber": "771",
    "objectURL": "https://www.metmuseum.org/art/collection/search/1",
    "constituents": [
        {"role": "Artist", "name": "John Singer Sargent",
         "constituentWikidata_URL": "https://www.wikidata.org/wiki/Q155626"},
        {"role": "Publisher", "name": "Nobody", "constituentWikidata_URL": ""},
    ],
}  # fmt: skip
BOWL = MET | {
    "title": "Bowl", "culture": "Iran", "medium": "Earthenware", "objectDate": "ca. 1400 BCE",
    "objectBeginDate": -1410, "objectEndDate": -1390, "department": "The Cloisters",
    "GalleryNumber": "", "constituents": [
        {"role": "Maker", "name": "Smith &amp; Co.", "constituentWikidata_URL": ""},
        {"role": "Artist", "name": "Unidentified artist", "constituentWikidata_URL": ""},
    ],
}  # fmt: skip
CHICAGO = {
    "title": "Nighthawks", "artist_ids": [34996], "artist_titles": ["Edward Hopper"],
    "date_start": 1942, "date_end": 1942, "date_display": "1942",
    "place_of_origin": "United States", "medium_display": "Oil\non canvas",
    "gallery_title": "Gallery 262",
}  # fmt: skip
HEADER = (
    "Reference|Auteur|Titre|Denomination|Epoque|Materiaux_techniques|Millesime_de_creation"
    "|Periode_de_creation|Code_Museofile\n"
)
JOCONDE = (
    HEADER + "000PE1|Anonyme|LE PRINTEMPS|tableau||toile|1863 vers|3e quart 19e siècle|M1\n"
    "000PE2|Anonyme|L'AUTRE|tableau||toile|1863|3e quart 19e siècle|M1\n"
    "000PE9|Anonyme|INCONNU|tableau||toile|1863|3e quart 19e siècle|M1\n"
)
MUSEUMS = "Identifiant|Nom_officiel|Ville|Coordonnees\nM1|musée Condé|Chantilly|49.194, 2.485\n"

ITEMS = {"1": "Q1", "111628": "Q2", "000PE1": "Q3", "000PE2": "Q3", "34996": "Q203401"}
LABELS = {
    "Q1": "portrait de Madame X", "Q2": "Nighthawks", "Q3": "Le Printemps",
    "Q155626": "John Singer Sargent", "Q203401": "Edward Hopper", "Q40415": "impressionnisme",
}  # fmt: skip


def _archive():
    """The file of Chicago, with a work that it does not put forward."""
    other = {"artist_ids": [7], "artist_titles": ["Aj Maxam"], "gallery_title": None}
    files = {
        "agents/7": {"id": 7},
        "artworks/111628": CHICAGO | {"id": 111628, "is_boosted": True},
        "artworks/5": CHICAGO | other | {"id": 5, "is_boosted": True},
        "artworks/6": CHICAGO | {"id": 6, "is_boosted": False},
    }
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode="w:bz2") as archive:
        for name, one in files.items():
            text = json.dumps(one).encode()
            member = tarfile.TarInfo(f"artic-api-data/json/{name}.json")
            member.size = len(text)
            archive.addfile(member, io.BytesIO(text))
    return content.getvalue()


class Session(requests.Session):
    """The Met refuses the first time, and has lost a work."""

    refused = False

    def get(self, url, params=None, stream=False, timeout=None):
        response = requests.Response()
        response.status_code = 200
        if url.endswith("/search") and "metmuseum" in url:
            return self._json(response, {"total": 3, "objectIDs": [1, 2, 3]})
        if "metmuseum" in url:
            if not Session.refused:
                Session.refused, response.status_code = True, 403
                return response
            if url.endswith("/3"):
                response.status_code = 404
                return response
            return self._json(response, MET if url.endswith("/1") else BOWL)
        if "artic" in url:
            response.raw = _Raw(_archive())
            return response
        response.raw = _Raw((MUSEUMS if "museofile" in url else JOCONDE).encode("utf-8-sig"))
        return response

    def _json(self, response, content):
        response.json = lambda: content
        return response


class _Raw(io.BytesIO):
    auto_close = True

    def release_conn(self):
        pass


@pytest.fixture
def load(db, monkeypatch):
    def ask(self, session, query):
        if "FILTER(?pages" in query:
            return [{"number": "000PE1"}, {"number": "000PE2"}]
        if "VALUES ?number" in query:
            return [{"item": i, "number": n} for n, i in ITEMS.items() if f'"{n}"' in query]
        if "sitelinks" in query:
            return [{"item": i, "pages": "12"} for i in ("Q1", "Q2", "Q3") if f"wd:{i} " in query]
        if "schema:description" in query:
            return [{"item": "Q3", "text": "tableau"}] if "wd:Q3 " in query else []
        if "wd:Q1 " not in query:
            return []
        return [
            {"item": "Q1", "property": "P135", "value": "Q40415"},
            # An unknown author.
            {"item": "Q1", "property": "P170", "value": "http://www.wikidata.org/.well-known/1"},
        ]

    Session.refused = False
    monkeypatch.setattr(museum_works.requests, "Session", Session)
    monkeypatch.setattr(MuseumWorksProvider, "_open", lambda self: Session())
    monkeypatch.setattr(MuseumWorksProvider, "_ask", ask)
    monkeypatch.setattr(
        MuseumWorksProvider,
        "_labels",
        lambda self, session, items: {one: LABELS[one] for one in items if one in LABELS},
    )
    return lambda code: call_command("run_pipeline", code)


def test_a_work_of_the_met_has_its_french_title_and_its_room(load):
    load("met-highlights")
    work = Creation.objects.get(code="Q1")
    assert (work.name, work.made, work.renown) == ("Portrait de Madame X", "1883–84", 12)
    assert work.authors == [{"code": "Q155626", "name": "John Singer Sargent"}]
    assert work.movement == "impressionnisme"
    assert work.location == "salle 771, Metropolitan Museum of Art, New York"
    assert Creation.objects.count() == 2
    rule = SourceRule.objects.get(dataset__code="met-highlights")
    assert (rule.subject_kind, rule.authority) == ("creation", "official")


def test_a_work_without_item_is_told_in_the_words_of_the_museum(load):
    load("met-highlights")
    bowl = Creation.objects.get(code="met-2")
    assert (bowl.name, bowl.authors, bowl.renown) == ("Bowl", [], 0)
    assert bowl.description == "Smith & Co. Earthenware. Iran"
    assert bowl.made == "vers 1410–1390 av. J.-C."
    assert bowl.location == "The Met Cloisters, New York"


def test_the_works_of_chicago_are_linked_to_their_artists(load):
    load("artic-essentials")
    work = Creation.objects.get(code="Q2")
    assert work.authors == [{"code": "Q203401", "name": "Edward Hopper"}]
    assert work.description == "Oil on canvas. United States"
    assert work.location == "salle 262, Art Institute of Chicago, Chicago"
    assert Creation.objects.count() == 2
    other = Creation.objects.get(code="artic-5")
    assert (other.authors, other.location) == ([], "Art Institute of Chicago, Chicago")
    assert other.description.startswith("Aj Maxam. ")


def test_the_museums_of_france_keep_the_best_known_works_at_the_right_place(load):
    load("joconde-works")
    # Two numbers have the same item, and nobody writes about the last work.
    work = Creation.objects.get()
    assert (work.code, work.name, work.made) == ("Q3", "Le Printemps", "vers 1863")
    assert work.location == "musée Condé, Chantilly"
    assert (float(work.latitude), float(work.longitude)) == (49.194, 2.485)


@pytest.mark.parametrize(
    ("given", "words"),
    [
        ((1375, 1425, "ca. 1400"), "vers 1400"),
        ((1640, 1680, "1640–80"), "1640–80"),
        ((650, 699, "second half of the 7th century"), "650–699"),
        ((-50, 50, "1st century"), "50 av. J.-C.–50"),
        ((1900, 1800, "1900"), ""),
        ((0, 0, ""), ""),
    ],
)
def test_the_dates_are_written_in_french(given, words):
    assert years(*given)[0] == words


@pytest.mark.parametrize(
    ("year", "period", "words", "start"),
    [
        ("1740 entre,1749 et", "", "1740–1749", "1740-01-01"),
        ("1784 avant", "", "avant 1784", "1784-01-01"),
        ("", "2e quart 17e siècle", "2e quart 17e siècle", "1626-01-01"),
        (
            "",
            "1ère moitié 19e siècle;20e siècle",
            "1ère moitié 19e siècle, 20e siècle",
            "1801-01-01",
        ),
        ("", "2e siècle av JC", "2e siècle av JC", None),
        ("", "", "Renaissance", None),
    ],
)
def test_a_period_gives_years(year, period, words, start):
    made, valid = _made(
        {"Millesime_de_creation": year, "Periode_de_creation": period, "Epoque": "Renaissance"}
    )
    assert made == words
    assert (str(valid.start.earliest) if valid.start.earliest else None) == start


def test_a_page_that_checks_the_browser_is_not_a_limit():
    class Guarded(requests.Session):
        asked = 0

        def get(self, url, params=None, timeout=None):
            self.asked += 1
            response = requests.Response()
            response.status_code = 403
            response.headers["cf-mitigated"] = "challenge"
            return response

    session = Guarded()
    with pytest.raises(DownloadError, match="only answers to browsers"):
        answer(session, "https://museum.test/1")
    assert session.asked == 1
