"""Who owns the media, from tables and answers with the form of the real ones."""

import hashlib
from datetime import date

import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_links.models import Link
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.culture.press import topics as media_topics
from worldincontext.links import topics as link_topics
from worldincontext.progress.collect import EntryInfo, World
from worldincontext.providers import french_media
from worldincontext.providers.files import write_archive
from worldincontext.providers.wikidata_media import WikidataMediaProvider


@pytest.fixture
def places(world_loaded):
    iso = CodeScheme.objects.create(key="iso-3166-1-alpha-3", name="iso")
    CodeScheme.objects.create(key="wikidata", name="wikidata")
    for label, code in (("France", "FRA"), ("Suisse", "CHE"), ("États-Unis", "USA")):
        TerritoryCode.objects.create(
            territory=Territory.objects.create(label=label),
            scheme=iso,
            code=code,
            valid=TemporalRange(PartialDate.year(1800), PartialDate.open()),
            source="test",
        )


def links(kind):
    found = Link.objects.current().filter(kind__code=kind).select_related("origin", "destination")
    return sorted(
        (link.origin.label, link.destination.label, link.title, str(link.valid)) for link in found
    )


def reasons():
    return " ".join(Issue.objects.values_list("reason", flat=True))


# --- Le Monde diplomatique ------------------------------------------------------------------

SINCE = str(
    TemporalRange(PartialDate.between(date(2024, 12, 1), date(2024, 12, 31)), PartialDate.open())
)
TABLES = {
    "README.md": "*Mise à jour en décembre 2024*\n",
    "medias.tsv": "Nom\tType\tPeriodicite\tEchelle\tPrix\tDisparu\n"
    "Le Matin\tPresse (généraliste  politique)\tQuotidien\tNational\tPayant\t\n"
    "ARC Info\tPresse (généraliste)\t\tSuisse\t\t\n"
    "Radio Une\tRadio\t\tNational\tGratuit\t\n"
    "Le Soir d’hier\tPresse\t\tRégional\t\tchecked\n",
    "personne-media.tsv": "id\torigine\tqualificatif\tvaleur\tcible\n"
    "1\tAnne Demo\tégal à\t24.50%\tLe Matin",
    "personne-organisation.tsv": "id\torigine\tqualificatif\tvaleur\tcible\tcommentaire\n"
    "1\tAnne Demo\tcontrôle\t\tGroupe Demo\t\n"
    "1\tAnne Demo\tcontrôle\t\tGroupe Demo\t\n"
    "2\tPaul Demo\tégal à\t0.00%\tGroupe Demo\t\n",
    "organisation-organisation.tsv": "id\torigine\tqualificatif\tvaleur\tcible\tcommentaire\n"
    "1\tRépublique française\tégal à\t100.00%\tRadios publiques\t\n",
    "organisation-media.tsv": "id\torigine\tqualificatif\tvaleur\tcible\n"
    "1\tGroupe Demo\tsupérieur à\t50.00%\tLe Matin\n"
    "2\tRadios publiques\tégal à\t100.00%\tRadio Une\n",
}


@pytest.fixture
def tables(monkeypatch):
    members = dict(TABLES)

    def download_all(urls, path, **options):
        return write_archive({name: members[name] for name in urls}, path)

    monkeypatch.setattr(french_media, "download_all", download_all)
    return members


def test_the_french_media_have_their_owners(places, tables):
    call_command("run_pipeline", "french-media")
    assert links("publishes-media") == [
        ("France", "Le Matin", "Presse, Quotidien, National", SINCE),
        ("France", "Radio Une", "Radio, National", SINCE),
        ("Suisse", "ARC Info", "Presse, Suisse", SINCE),
    ]
    assert links("owns-media") == [
        ("Anne Demo", "Groupe Demo", "contrôle", SINCE),
        ("Anne Demo", "Le Matin", "24,5 %", SINCE),
        # The State is the country of the map.
        ("France", "Radios publiques", "100 %", SINCE),
        ("Groupe Demo", "Le Matin", "plus de 50 %", SINCE),
        ("Radios publiques", "Radio Une", "100 %", SINCE),
    ]
    kinds = Link.objects.current().values_list("origin__label", "origin__kind")
    assert set(kinds) >= {("Anne Demo", "person"), ("Groupe Demo", "organization")}
    assert "closed, without a date" in reasons()
    assert "a share of 0 %" in reasons()


def test_the_progress_counts_the_media_of_a_country_once(places, tables, monkeypatch):
    call_command("run_pipeline", "french-media")
    monkeypatch.setattr(World, "find", lambda self, key: (key, "country"))
    names = {str(place.pk): place.label for place in Territory.objects.all()}

    def counts(module):
        entries = [item for item in module.collect(World()) if isinstance(item, EntryInfo)]
        return {(item.topic, names[item.territory_key]): item.items for item in entries}

    assert counts(media_topics) == {
        ("media-owners", "France"): 2,
        ("media-owners", "Suisse"): 1,
    }
    assert counts(link_topics) == {}


def test_another_edition_is_not_given_the_date_of_this_one(places, tables):
    call_command("run_pipeline", "french-media")
    tables["README.md"] = "*Mise à jour en mars 2027*\n"
    with pytest.raises(Exception, match="Another edition"):
        call_command("run_pipeline", "french-media", "--force")
    assert len(links("owns-media")) == 5


# --- Wikidata -------------------------------------------------------------------------------

PREFERRED = "http://wikiba.se/ontology#PreferredRank"
NORMAL = "http://wikiba.se/ontology#NormalRank"


def owned(item, owner, *, rank=NORMAL, property_="P127", share=None, start=None, end=None):
    row = {"item": item, "owner": owner, "rank": rank, "property": property_}
    if share:
        row["share"] = share
    if start:
        row |= {"start": f"{start}T00:00:00Z", "startPrecision": "11"}
    if end:
        row |= {"end": f"{end}T00:00:00Z", "endPrecision": "11"}
    return row


OWNED = [
    owned("Q1", "Q10", start="1990-01-01", end="2013-10-01"),
    owned("Q1", "Q20", start="2013-10-02", share="0.75"),
    # The same owner again, as the parent company.
    owned("Q1", "Q20", property_="P749"),
    # Not the preferred one, and without a date: nobody knows when.
    owned("Q2", "Q10"),
    owned("Q2", "Q30", rank=PREFERRED),
    owned("Q10", "Q30", property_="P749"),
]
LABELS = {
    "Q1": "Daily Demo",
    "Q2": "Demo TV",
    "Q10": "Demo Group",
    "Q20": "Ann Demo",
    "Q30": "États-Unis",
    "Q31": "Empire d'exemple",
}
PERSONS, CODES = {"Q20"}, {"Q30": "USA"}


@pytest.fixture
def wikidata(monkeypatch):
    def ask(self, session, query):
        if "sitelinks" in query:
            if "wd:Q11032 " in query:
                return [{"item": "Q1", "country": country} for country in ("Q30", "Q31")]
            return [{"item": "Q2", "country": "Q30"}] if "wd:Q2001305 " in query else []
        if "wikibase:rank" in query:
            return [row for row in OWNED if f"wd:{row['item']} " in query]
        if "wdt:P31 wd:Q5" in query:
            return [{"item": item} for item in PERSONS if f"wd:{item} " in query]
        if "wdt:P298" in query:
            return [{"item": item, "value": code} for item, code in CODES.items()]
        return [
            {"item": "Q1", "property": "P571", "time": "1900-01-01T00:00:00Z", "precision": "9"},
            {"item": "Q2", "property": "P571", "time": "1980-05-01T00:00:00Z", "precision": "11"},
            {"item": "Q2", "property": "P576", "time": "2000-05-01T00:00:00Z", "precision": "11"},
        ]

    monkeypatch.setattr(WikidataMediaProvider, "_ask", ask)
    monkeypatch.setattr(
        WikidataMediaProvider,
        "_labels",
        lambda self, session, items: {item: LABELS[item] for item in items},
    )


def test_the_owners_of_the_world_media_have_their_dates(places, wikidata):
    call_command("run_pipeline", "wikidata-media")
    assert links("publishes-media") == [
        ("États-Unis", "Daily Demo", "Journal", "[1900, ..)"),
        ("États-Unis", "Demo TV", "Chaîne de télévision", "[1980-05-01, 2000-05-02)"),
    ]
    known = {link[:2]: link[2:] for link in links("owns-media")}
    assert known["Demo Group", "Daily Demo"] == ("", "[1990-01-01, 2013-10-02)")
    assert known["Ann Demo", "Daily Demo"] == ("75 %", "[2013-10-02, ..)")
    assert known["États-Unis", "Demo Group"][0] == "société mère"
    # Without a date, the owner had it at some time in the life of the channel.
    assert known["États-Unis", "Demo TV"][1].endswith("2000-05-02)")
    assert ("Demo Group", "Demo TV") not in known
    assert "a former owner, without a date" in reasons()
    assert "Empire d'exemple is not a country with a code" in reasons()


def test_the_file_only_depends_on_the_answers(tmp_path, wikidata):
    provider = WikidataMediaProvider()
    sums = [provider.fetch(None, tmp_path / name) for name in ("one", "two")]
    assert sums == [hashlib.sha256((tmp_path / "one").read_bytes()).hexdigest()] * 2
