"""The Bundestag, with invented members and votes."""

import io
import zipfile
from datetime import date

import openpyxl
import pytest
from data_bridge import DownloadError
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_parliament.models import Ballot, Chamber, Group, Participant, Sitting, Speech, Vote

from worldincontext.providers import bundestag, files

HEADER = [
    "Wahlperiode", "Sitzungnr", "Abstimmnr", "Fraktion/Gruppe", "Name", "Vorname", "Titel",
    "ja", "nein", "Enthaltung", "ungültig", "nichtabgegeben", "Bezeichnung", "Bemerkung",
]  # fmt: skip
#: Name in the file of the members, then in the lists.
MEMBERS = """<DOCUMENT>
<MDB><ID>1</ID><NAMEN><NAME><NACHNAME>Früher</NACHNAME><VORNAME>Anna</VORNAME></NAME>
<NAME><NACHNAME>Beispiel</NACHNAME><VORNAME>Anna Maria</VORNAME><PRAEFIX>von</PRAEFIX></NAME>
</NAMEN><BIOGRAFISCHE_ANGABEN><RELIGION>Geheim</RELIGION></BIOGRAFISCHE_ANGABEN>
<WAHLPERIODEN><WAHLPERIODE><WP>21</WP></WAHLPERIODE></WAHLPERIODEN></MDB>
<MDB><ID>2</ID><NAMEN><NAME><NACHNAME>Muster</NACHNAME><VORNAME>Bernd</VORNAME></NAME></NAMEN>
<WAHLPERIODEN><WAHLPERIODE><WP>21</WP></WAHLPERIODE></WAHLPERIODEN></MDB>
<MDB><ID>3</ID><NAMEN><NAME><NACHNAME>Muster</NACHNAME><VORNAME>Clara</VORNAME></NAME></NAMEN>
<WAHLPERIODEN><WAHLPERIODE><WP>20</WP></WAHLPERIODE></WAHLPERIODEN></MDB>
</DOCUMENT>"""
VOTES = [
    ["CDU/CSU", "von Beispiel", "Anna", "Dr.", 1, 0, 0, 0, 0, "", ""],
    ["BÜNDNIS`90/DIE GRÜNEN", "Muster (Ulm)", "Bernd", None, 0, 0, 0, 0, 1, "", "Geheim krank"],
    ["BÜ90/GR", "Muster", "Clara", None, 0, 1, 0, 0, 0, "", ""],
]


def sheet(number, votes=VOTES):
    book = openpyxl.Workbook()
    for row in (HEADER, *([21, 7, number, *vote] for vote in votes)):
        book.active.append(row)
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def cover(number, title, votes=(2, 1, 0)):
    """The text of the first page, in the order in which the library gives it."""
    in_favour, against, abstentions = votes
    return (
        f"Ja-Stimmen: {in_favour}\nNein-Stimmen: {against}\nEnthaltungen: {abstentions}\n"
        f"Ungültige: 0\nAbgegebene Stimmen insgesamt: 3\n{title}\nNicht abgegebene Stimmen: 0\n"
        f"7. Sitzung des Deutschen Bundestages\nam Donnerstag, 5.Juni 2025\n"
        f"Endgültiges Ergebnis der Namentlichen Abstimmung Nr. {number}\n"
    )


def entry(day, *names):
    links = "".join(
        f'<a href="https://www.bundestag.de/resource/blob/{name}">x</a>' for name in names
    )
    return f"<tr><td>\n{day} </td><td>{links}</td></tr>"


REPORT = """<dbtplenarprotokoll sitzung-nr="{number}"><sitzungsverlauf>
<sitzungsbeginn><name>Präsidentin Eva Vorsitz:</name>
<p klasse="J">Guten Morgen!</p></sitzungsbeginn>
<tagesordnungspunkt top-id="Tagesordnungspunkt 3"><p klasse="J">Ich rufe auf:</p>
<p klasse="T_NaS">	3	a)	Beratung des Antrags</p>
<rede id="ID1"><p klasse="redner"><a id="r1"/><redner id="2"><name><titel>Dr.</titel>
<vorname>Bernd</vorname><nachname>Muster</nachname></name></redner>Dr. Bernd Muster (Grüne):</p>
<p klasse="J_1">Ich bin <a href="x">dafür</a>.<fussnote><p>Anlage 4</p></fussnote></p>
<kommentar>(Beifall)</kommentar><name>Präsidentin Eva Vorsitz:</name><p klasse="J">Danke.</p>
<p klasse="redner"><redner id="9999"><name><vorname>Gast</vorname><nachname>Ministerin</nachname>
</name></redner>Gast Ministerin, Bundesministerin:</p><p klasse="J">Ich auch.</p></rede>
<p klasse="AL_Namen">Geheim</p><p klasse="p">Geheim entschuldigt</p></tagesordnungspunkt>
</sitzungsverlauf><anlagen>Geheim</anlagen></dbtplenarprotokoll>"""


def reports(*items):
    return "".join(
        f'<a href="https://www.bundestag.de/resource/blob/{blob}/210{number:02}.xml">'
        f"Plenarprotokoll der {number}.\nSitzung von Freitag, dem {day}</a>" * 2
        for blob, number, day in items
    )


@pytest.fixture
def site(monkeypatch, tmp_path):
    members = io.BytesIO()
    with zipfile.ZipFile(members, "w") as archive:
        archive.writestr("MDB_STAMMDATEN.XML", MEMBERS)
        archive.writestr("__MACOSX/._MDB_STAMMDATEN.XML", "")
    pages = {
        "10&noFilterSet=true&offset=0": reports((70, 8, "6. Juni 2025"), (71, 7, "5. Juni 2025")),
        "10&noFilterSet=true&offset=10": reports((72, 6, "4 . Juni2025")),
        "10&noFilterSet=true&offset=20": "<p>Keine Ergebnisse</p>",
        "21008.xml": REPORT.format(number=8),
        "21007.xml": REPORT.format(number=7),
        "21006.xml": "<dbtplenarprotokoll",
        "30&noFilterSet=true&offset=0": entry("5. Juni 2025", "1/a.pdf", "2/a.xlsx")
        + entry("5. Juni 2025", "3/b.pdf", "4/b.xlsx"),
        "30&noFilterSet=true&offset=30": entry("5. Juni 2025", "5/c.xlsx")
        + entry("5. Juni 2025", "6/d.pdf", "7/d.xlsx")
        + entry("1. März 2025", "9/old.xlsx"),
        "MdB-Stammdaten.zip": members.getvalue(),
        "a.pdf": cover(1, "Antrag der Fraktion X\nzur Probe"),
        "a.xlsx": sheet(1),
        "b.pdf": cover(2, "Beschlussempfehlung des Ausschusses", (2, 1, 1)),
        "b.xlsx": sheet(2),
        "c.xlsx": sheet(3),
        "d.pdf": cover(4, "Antrag"),
        "d.xlsx": sheet(4, [["Neue Gruppe", "Muster", "Bernd", None, 1, 0, 0, 0, 0, "", ""]]),
    }

    pages["asked"] = asked = []

    def download(url, path, **options):
        asked.append(url.rpartition("/")[2])
        [content] = [content for name, content in pages.items() if url.endswith(name)]
        path.write_bytes(content.encode() if isinstance(content, str) else content)

    class Reader:
        def __init__(self, file):
            self.pages = [self]
            self.extract_text = file.read().decode

    monkeypatch.setattr(files, "download", download)
    monkeypatch.setattr(files.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(bundestag.pypdf, "PdfReader", Reader)
    return pages


@pytest.mark.django_db
def test_from_the_lists_to_the_votes_of_each_member(site, world_loaded):
    call_command("run_pipeline", "bundestag")
    assert Chamber.objects.get().name == "Bundestag"
    assert set(Issue.objects.values_list("reason", flat=True)) == {
        "No page gives its subject.",
        "Unreadable: KeyError('neuegruppe')",
    }

    first, second = Ballot.objects.order_by("number")
    assert (first.title, first.outcome) == ("Antrag der Fraktion X zur Probe", "adopted")
    assert (first.votes_for, first.votes_against, first.abstentions) == (2, 1, 0)
    assert (first.kind, second.kind) == ("", "Avis de commission")
    assert first.url == "https://www.bundestag.de/resource/blob/1/a.pdf"
    assert first.valid_from_earliest == date(2025, 6, 5) and first.sitting.code == "21-7"
    assert not first.sitting.time_known
    # Also those without any recorded vote.
    assert set(Sitting.objects.values_list("code", flat=True)) == {"21-6", "21-7", "21-8"}

    fields = ("participant__name", "position", "group__short_name", "reason")
    assert set(Vote.objects.filter(ballot=first).values_list(*fields)) == {
        ("Anna Maria von Beispiel", "for", "CDU/CSU", ""),
        ("Bernd Muster", "not_voting", "Grüne", ""),
    }
    # Someone who is not a member of this term is counted, but not taken for another.
    results = first.group_results.values_list("group__short_name", "position", "members")
    assert set(results) == {("CDU/CSU", "for", 1), ("Grüne", "against", 2)}
    assert Participant.objects.count() == 2 and Group.objects.count() == 2


@pytest.mark.django_db
def test_only_the_latest_votes_are_asked_again(site, world_loaded, monkeypatch):
    monkeypatch.setattr(bundestag, "_LATEST", 1)
    call_command("run_pipeline", "bundestag")
    assert "b.xlsx" in site["asked"]
    site["asked"].clear()
    call_command("run_pipeline", "bundestag")
    files_asked = {name for name in site["asked"] if "offset" not in name}
    assert files_asked == {"MdB-Stammdaten.zip", "a.pdf", "a.xlsx"}
    assert Ballot.objects.count() == 2


@pytest.mark.django_db
def test_the_debates(site, world_loaded):
    call_command("run_pipeline", "bundestag", "bundestag-reports")
    speeches = Speech.objects.filter(sitting__code="21-7")
    fields = ("speaker", "participant__code", "heading", "content")
    subject = "Tagesordnungspunkt 3 · Beratung des Antrags"
    assert list(speeches.values_list(*fields)) == [
        ("Präsidentin Eva Vorsitz", None, "", "Guten Morgen!"),
        ("Präsidentin Eva Vorsitz", None, subject, "Ich rufe auf:\n3 a) Beratung des Antrags"),
        ("Dr. Bernd Muster (Grüne)", "2", subject, "Ich bin dafür.\n(Beifall)"),
        ("Präsidentin Eva Vorsitz", None, subject, "Danke."),
        ("Gast Ministerin, Bundesministerin", "9999", subject, "Ich auch."),
    ]
    assert Speech.objects.filter(sitting__code="21-8").count() == 5
    assert Participant.objects.get(code="9999").name == "Gast Ministerin"
    assert Issue.objects.filter(key="report/72/21006.xml").exists()


def test_a_change_of_the_constitution_needs_two_thirds():
    title = "Gesetz zur Änderung des Grundgesetzes"
    outcome = bundestag._outcome
    assert outcome({"title": title, "for": 66, "against": 34}, 100) == "unknown"
    assert outcome({"title": title, "for": 67, "against": 33}, 100) == "adopted"
    assert outcome({"title": title, "for": 40, "against": 60}, 100) == "rejected"
    assert outcome({"title": "Vertrauensfrage", "for": 50, "against": 30}, 100) == "unknown"
    assert outcome({"title": "Antrag", "for": 20, "against": 10}, 100) == "adopted"


def test_an_empty_answer_is_not_a_file(site, tmp_path):
    site["a.xlsx"] = ""
    provider = bundestag.BundestagProvider(21)
    with pytest.raises(DownloadError, match="empty"):
        provider.fetch(provider.describe(), tmp_path / "data")
    assert site["asked"].count("a.xlsx") == 5


def test_a_refusal_after_too_many_requests_does_not_last(site, tmp_path, monkeypatch):
    refusals = [DownloadError("400"), DownloadError("400")]
    answer = files.download

    def download(url, path):
        if url.endswith("a.xlsx") and refusals:
            raise refusals.pop()
        answer(url, path)

    monkeypatch.setattr(files, "download", download)
    provider = bundestag.BundestagProvider(21)
    assert provider.fetch(provider.describe(), tmp_path / "data")
    assert not refusals
