"""The elections of Germany, with a few rows in the form of the real files."""

import io
import zipfile
from collections import defaultdict
from datetime import date
from types import SimpleNamespace

import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django.utils import timezone
from django_data_bridge.models import PipelineState
from django_elections.models import Election, Result
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.politics.elections.records import ElectionRecord, ResultRecord
from worldincontext.providers import german_elections, german_state_elections
from worldincontext.providers.german_elections import GermanElectionsProvider, find_file
from worldincontext.providers.german_parties import party
from worldincontext.providers.german_places import LAENDER
from worldincontext.providers.german_state_elections import GermanStateElectionsProvider

NOTHING = "–"


def states(year, rows):
    """The file by Land: ``rows`` has the numbers of the country, of Berlin and of Hessen."""
    places = ["Deutschland", *LAENDER]
    lines = [
        ["# (c)"],
        ["Merkmal/Partei", "Jahr der Wahl", "Bemerkungen", *(p for p in places for _ in "123")],
        ["", "", "", *(v for _ in places for v in ("Erststimmen", "Zweitstimmen", "Zweitstimmen"))],
        ["", "", "", *(v for _ in places for v in ("Anzahl", "Anzahl", "%"))],
    ]
    for name, remark, *numbers in rows:
        given = dict(zip(("Deutschland", "Berlin", "Hessen"), numbers, strict=True))
        cells = [c for p in places for c in ("1", str(given.get(p, NOTHING)), "9,9")]
        lines.append([name, str(year), remark, *cells])
    return "\n".join(";".join(f'"{cell}"' for cell in line) for line in lines).encode("utf-8-sig")


TOTALS = [
    ("Wahlberechtigte", "", "1.000", "400", "600"),
    ("Wählende", "", "800", "300", "500"),
    ("ungültige Stimmen", "", "20", "10", "10"),
    ("gültige Stimmen/Sitze insgesamt", "", "780", "290", "490"),
]
PARTIES = [
    ("SPD", "–", "400", "200", "200"),
    ("HEIMAT", "Parteiname von 1964-2023: NPD", "290", NOTHING, "290"),
    ("Die Linke", "einschl. X; Parteiname 2021: DIE LINKE", "90", "90", "0"),
    ("ADF", "–", NOTHING, NOTHING, NOTHING),
]
PLACE = ["Land", "Regierungsbezirk", "Kreis", "Verbandsgemeinde", "Gemeinde"]
MARKS = ["Kennziffer Urnenwahlbezirke nach § 68 BWO", "Kennziffer Briefwahlzugehörigkeit"]
HEADER = [
    *PLACE, *MARKS, "Bezirksart", "Wahlberechtigte (A)", "Wahlberechtigte mit Sperrvermerk (A2)",
    "Wählende (B)", "Wählende mit Wahlschein (B1)", "E_Ungültige", "E_Gültige", "E_SPD",
    "Z_Ungültige", "Z_Gültige", "Z_SPD", "Z_NPD", "Z_DIE LINKE",
    "Ungekürzte Wahlbezirksbezeichnung",
]  # fmt: skip


def district(place, registered, votes, *, merged="0000", postal="00"):
    land, region, kreis, town = place.split()
    given = sum(votes)
    return [land, region, kreis, "0000", town, merged, postal, "0", registered, 5, given + 1, 1,
            0, 7, 7, 1, given, *votes, "x"]  # fmt: skip


DISTRICTS = [
    district("11 1 01 000", 200, (100, 0, 40)),
    district("11 2 02 000", 200, (100, 0, 50)),
    district("06 4 11 000", 100, (50, 20, 0)),
    district("06 4 11 000", "0", (5, 10, 0)),  # Postal votes.
    district("06 4 31 001", 100, (30, 10, 0)),
    district("06 4 31 002", 100, (10, 40, 0), postal="07"),
    district("06 4 31 003", 100, (10, 40, 0), postal="07"),
    district("06 4 31 907", 0, (40, 40, 0), postal="07"),
    district("06 4 31 004", 10, (0, 0, 0), merged="188a"),
    district("06 4 31 005", 100, (10, 40, 0), merged="188a"),
    district("06 4 31 006", 90, (5, 90, 0)),
    district("06 4 31 008", 100, (40, 0, 0)),
]
NAMES = [
    ("40", "06 4 11 000", "Darmstadt (Wkr. 186)"),
    ("60", "06 4 11 000", "Darmstadt, Stadt"),
    ("60", "06 4 31 001", "Abtsteinach"),
    ("60", "06 4 31 006", "Fürth"),
    ("60", "06 4 31 008", "Grasellenbach einschl. Gemeinde Hisel"),
]


def polling(header=HEADER, encoding="utf-8-sig"):
    def text(rows):
        return "\n".join(";".join(map(str, row)) for row in rows).encode(encoding)

    names = [
        [kind, *(p := place.split())[:3], "0000", p[3], "00", name, "41"]
        for kind, place, name in NAMES
    ]
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr("btw21_wbz_ergebnisse.csv", text([["(c)"], header, *DISTRICTS]))
        titles = ["Satzart", *PLACE, "Kennziffer Briefwahlzugehörigkeit", "Name", "Kind"]
        archive.writestr("Wbz_BTW21_Leitband.csv", text([["(c)"], titles, *names]))
        archive.writestr("btw21_wbz_hinweise.pdf", b"")
    return content.getvalue()


def archive(path, files):
    with zipfile.ZipFile(path, "w") as target:
        for name, content in files.items():
            target.writestr(name, content)
    return path


@pytest.fixture
def file(tmp_path):
    files = {"states.csv": states(2021, [*TOTALS, *PARTIES]), "2021.zip": polling()}
    return archive(tmp_path / "file", files)


def by_place(records):
    found = defaultdict(list)
    for one in records:
        if isinstance(one, ResultRecord):
            found[one.place].append(one)
    assert all(len(results) == 1 for results in found.values())
    return {place: results[0] for place, results in found.items()}


def test_an_election_is_read_by_land_then_added_up_by_kreis_and_municipality(file):
    election, *others = GermanElectionsProvider("btw").read(file)
    assert isinstance(election, ElectionRecord)
    assert (election.code, election.held_on) == ("de-parliament-2021", date(2021, 9, 26))
    # Each party has the name that it had, and one that has no second votes is left out.
    assert {one.code: one.name for one in election.choices} == {
        "die linke": "DIE LINKE", "heimat": "NPD", "spd": "SPD",
    }  # fmt: skip
    assert "11 février 2024" in election.note
    results = by_place(others)
    assert sorted(results) == [
        "06", "06411", "06411000", "06431", "06431001", "11", "11000", "DEU",
    ]  # fmt: skip
    country = results["DEU"]
    assert (country.registered, country.voters, country.expressed) == (1000, 800, 780)
    assert country.votes == {"spd": 400, "heimat": 290, "die linke": 90}
    # Nobody could vote for a party without a list in the Land: that is not 0 votes.
    assert results["11"].votes == {"spd": 200, "die linke": 90}
    assert results["11000"].votes == {"spd": 200, "die linke": 90}
    assert results["11000"].label == "Berlin"
    # The postal votes count, and those of the first votes do not.
    assert results["06411"].votes == {"spd": 55, "heimat": 30, "die linke": 0}
    assert (results["06411"].label, results["06411000"].label) == ("Darmstadt", "Darmstadt, Stadt")
    assert results["06431"].votes == {"spd": 145, "heimat": 260, "die linke": 0}


def test_a_municipality_whose_votes_are_counted_with_others_has_no_result(file):
    records = list(GermanElectionsProvider("btw").read(file))
    # 002 and 003 by post, 004 and 005 at the polls, and 008 whose name says it.
    assert {place for place in by_place(records) if place.startswith("06431")} == {
        "06431", "06431001",
    }  # fmt: skip
    [rejected] = [one for one in records if isinstance(one, Rejection)]
    assert rejected.reason == "More voters than registered in Fürth."


def test_the_first_votes_are_told_apart_in_the_form_of_2025(tmp_path):
    header = [
        title[2:] + (" - Erststimmen" if title[0] == "E" else " - Zweitstimmen")
        if title[1] == "_"
        else title
        for title in HEADER
    ]
    files = {
        "states.csv": states(2021, [*TOTALS, *PARTIES]),
        "2021.zip": polling(header, encoding="cp1252"),
    }
    results = by_place(GermanElectionsProvider("btw").read(archive(tmp_path / "f", files)))
    assert results["06431001"].votes == {"spd": 30, "heimat": 10, "die linke": 0}


def test_an_unknown_party_or_year_is_not_guessed(tmp_path):
    header = [title.replace("Z_NPD", "Z_NEU") for title in HEADER]
    files = {"states.csv": states(2021, [*TOTALS, *PARTIES]), "2021.zip": polling(header)}
    with pytest.raises(ValueError, match="NEU is not in the results by Land"):
        list(GermanElectionsProvider("btw").read(archive(tmp_path / "f", files)))
    files = {"states.csv": states(2090, [*TOTALS, *PARTIES])}
    [rejected] = GermanElectionsProvider("btw").read(archive(tmp_path / "f", files))
    assert (rejected.key, "add it" in rejected.reason) == ("2090", True)


def test_west_germany_voted_until_1990(tmp_path):
    files = {"states.csv": states(1984, [*TOTALS, *PARTIES])}
    election, *_ = GermanElectionsProvider("ew").read(archive(tmp_path / "f", files))
    assert (election.place, election.scheme) == ("Q713750", "wikidata")
    assert "Berlin-Ouest" in election.note


def test_the_files_are_found_on_the_pages(tmp_path, monkeypatch):
    asked = {}
    link = '<a href="../dam/jcr/1-2/{}">'
    names = ["btw_ab49_datenbank_ergebnisse.csv", *(f"btw{y}_wbz.zip" for y in (13, 17, 21, 25))]
    page = "".join(map(link.format, names))
    monkeypatch.setattr(german_elections, "download_text", lambda url: page)
    monkeypatch.setattr(german_elections, "download_all", lambda urls, path: asked.update(urls))
    provider = GermanElectionsProvider("btw")
    provider.fetch(SimpleNamespace(url=provider.dataset_url), tmp_path / "file")
    assert sorted(asked) == ["2013.zip", "2017.zip", "2021.zip", "2025.zip", "states.csv"]
    assert asked["2025.zip"] == "https://www.bundeswahlleiterin.de/dam/jcr/1-2/btw25_wbz.zip"
    with pytest.raises(DownloadError):
        find_file("https://example.org", r"ew24_wbz\.zip")


def table(left, right):
    return [f"{one:<60}{other}" for one, other in zip(left, right, strict=True)]


def lines(names, numbers):
    return [f"{name:<24}{number}" for name, number in zip(names, numbers, strict=True)]


STATE_NAMES = [
    "Wahlberechtigte", "Wählende", "Ungültige Stimmen", "Gültige Stimmen1", "  davon:", "  SPD",
    "  BFD", "  Wgr./Einzelbew.",
]  # fmt: skip


def document(monkeypatch, *pages):
    texts = [
        "\n".join(
            [
                f"3.{n}    Wahlberechtigte, Wählende, Stimmabgabe und Sitzverteilung",
                f"  {land}",
                *body,
            ]
        )
        for n, (land, *body) in enumerate(pages, 1)
    ]
    pages = [SimpleNamespace(extract_text=lambda text=text, **_: text) for text in texts]
    reader = SimpleNamespace(pages=[SimpleNamespace(extract_text=lambda **_: "1  Dates"), *pages])
    monkeypatch.setattr(german_state_elections.pypdf, "PdfReader", lambda path: reader)
    return list(GermanStateElectionsProvider().read("file"))


def of_state(registered, voters, valid, *votes):
    cells = [registered, voters, "9", valid]
    return [f"{cell}      X      X" for cell in cells] + ["", *(f"{v}   9,9   –" for v in votes)]


def test_the_elections_of_a_land_are_read_side_by_side(monkeypatch):
    left = lines(STATE_NAMES, of_state("2.000", "1.500", "1.491", "1.000", "490", "1"))
    right = lines(STATE_NAMES, of_state("1.900", "1.400", "2.700", "2.000", "600", "100"))
    heading = table(["  Wahl in West-Berlin am 02.03.19752"], ["  Wahl am 14.03.1971"])
    glossary = ["Kurz    Volle Bezeichnung des Parteinamens    Bemerkungen",
                "BFD     Bund Freies Deutschland     –"]  # fmt: skip
    records = document(
        monkeypatch,
        ("Berlin", *heading, *table(left, right), "2  Stand nach der Wahl am 25.01.1976."),
        ("Berlin", *glossary),
    )
    first, result, second, other = records
    assert (first.code, first.place) == ("de-regional-11-1975-03-02", "11")
    assert first.name == "Élections régionales de 1975 à Berlin"
    assert {one.code: one.name for one in first.choices} == {
        "bfd": "BFD (Bund Freies Deutschland)",
        "spd": "SPD",
        "wgr./einzelbew.": "Groupes d'électeurs et candidats sans parti",
    }
    assert (result.registered, result.voters, result.expressed) == (2000, 1500, 1491)
    assert result.votes == {"spd": 1000, "bfd": 490, "wgr./einzelbew.": 1}
    # Each voter had several votes.
    assert (other.voters, other.expressed) == (1400, 2700)
    assert (first.note, "plusieurs voix" in second.note) == ("", True)


def test_a_table_that_does_not_add_up_is_set_aside(monkeypatch):
    numbers = lines(STATE_NAMES, of_state("2.000", "1.500", "1.491", "1.000", "490", "2"))
    [rejected] = document(monkeypatch, ("Hessen", "   Wahl am 08.10.2023", *numbers))
    assert rejected == Rejection("Hessen/2023-10-08", "The votes do not add up to 1491.")


def test_the_wrong_heading_of_hamburg_is_only_corrected_while_it_is_there(monkeypatch):
    numbers = lines(STATE_NAMES, of_state("2.000", "1.500", "1.491", "1.000", "490", "1"))
    twice = "  Wahl am 02.06.19911"
    page = ("Hamburg", *table([twice], [twice.strip()]), *table(numbers, numbers))
    days = [one.held_on for one in document(monkeypatch, page) if isinstance(one, ElectionRecord)]
    assert days == [date(1993, 9, 19), date(1991, 6, 2)]
    records = document(monkeypatch, ("Hamburg", twice, *numbers))
    assert records[0].held_on == date(1991, 6, 2)


def test_the_laender_that_were_merged_have_no_place(monkeypatch):
    numbers = lines(STATE_NAMES, of_state("2.000", "1.500", "1.491", "1.000", "490", "1"))
    heading = "   Wahl im ehemaligen Land Baden am 18.05.1947"
    assert document(monkeypatch, ("Baden-Württemberg", heading, *numbers)) == []


def test_the_names_of_a_party_have_the_same_colour():
    assert party("PDS") == party("Die Linke.") == party("DIE  LINKE")
    assert party("GRÜNE/AL").name == "Les Verts"
    assert party("BFD") is None


def test_a_land_votes_before_it_has_its_code(db, tmp_path, monkeypatch):
    """The register starts in 1953, and West Germany only has a code of Wikidata."""
    PipelineState.objects.update_or_create(
        code="bkg-germany-divisions", defaults={"name": "d", "published_at": timezone.now()}
    )
    for label, scheme, code, start in (
        ("West Germany", "wikidata", "Q713750", 1950),
        ("Hessen", "de-ags", "06", 1953),
    ):
        kind = CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})[0]
        TerritoryCode.objects.create(
            territory=Territory.objects.create(label=label),
            scheme=kind,
            code=code,
            valid=TemporalRange(date(start, 1, 1), PartialDate.open()),
            source="test",
        )
    rows = [(name, remark, all_, NOTHING, all_) for name, remark, all_, *_ in [*TOTALS, *PARTIES]]
    source = archive(tmp_path / "f", {"states.csv": states(1949, rows)})
    monkeypatch.setattr(
        GermanElectionsProvider, "fetch", lambda self, dataset, path: _copy(source, path)
    )
    call_command("run_pipeline", "german-parliament-elections")
    places = {str(one.pk): one.label for one in Territory.objects.all()}
    assert places[Election.objects.get().place_key] == "West Germany"
    found = {places[one.place_key] for one in Result.objects.current()}
    assert found == {"West Germany", "Hessen"}


def _copy(source, path):
    path.write_bytes(source.read_bytes())
    return "0" * 64
