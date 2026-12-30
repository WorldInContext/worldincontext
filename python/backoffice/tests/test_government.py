import csv
import io
import json
import re
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import requests
from data_bridge import Rejection
from django.core.management import CommandError, call_command
from django.utils import timezone
from django_data_bridge.models import Issue, Run
from django_data_coverage.models import CoverageRecord, SourceRule
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_mandates.models import Person, Term
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.politics.government.records import EXECUTIVE, OfficeRecord
from worldincontext.politics.government.timeline import settle

OPEN = PartialDate.open()
TODAY = date(2026, 12, 27)
COLUMNS = [
    "Code du département",
    "Libellé du département",
    "Code de la commune",
    "Libellé de la commune",
    "Nom de l'élu",
    "Prénom de l'élu",
    "Code sexe",
    "Date de naissance",
    "Libellé de la catégorie socio-professionnelle",
    "Date de début du mandat",
    "Date de début de la fonction",
]


def place(label, *codes):
    territory = Territory.objects.create(label=label)
    for scheme, code in codes:
        TerritoryCode.objects.create(
            territory=territory,
            scheme=CodeScheme.objects.get_or_create(key=scheme, defaults={"name": scheme})[0],
            code=code,
            source="test",
            valid=TemporalRange(date(2000, 1, 1), OPEN),
        )
    return str(territory.pk)


@pytest.fixture
def places(world_loaded):
    return {
        "France": place("France", ("iso-3166-1-alpha-3", "FRA"), ("wikidata", "Q142")),
        "Ain": place("Ain", ("insee-departement", "01")),
        "Lyon": place("Lyon", ("insee-commune", "69123"), ("wikidata", "Q456")),
        "Bourg": place("Bourg-en-Bresse", ("insee-commune", "01053")),
        "Bavaria": place("Bavaria", ("de-ags", "09"), ("wikidata", "Q980")),
        "USA": place("United States", ("iso-3166-1-alpha-3", "USA"), ("wikidata", "Q30")),
    }


@pytest.fixture(autouse=True)
def every_problem_at_once(monkeypatch):
    """These tiny files hold more mistakes than a real one may."""
    monkeypatch.setattr("django_data_bridge.pipelines.Pipeline.max_set_aside_share", 1)


def run(code):
    call_command("run_pipeline", code)
    return Run.objects.filter(is_requested=True).first()


def who(territory, day=TODAY, **terms):
    """Role, person and source of those in office."""
    found = Term.objects.as_of(day).filter(office__subject_key=territory, **terms)
    rows = found.select_related("person__same_as", "office__role", "source")
    return sorted(
        (t.office.role.key, (t.person.same_as or t.person).name, t.source.code) for t in rows
    )


# The register of elected officials.


def mayors(*lines):
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";")
    writer.writerow(COLUMNS)
    for code, town, family, given, since in lines:
        writer.writerow(
            [code[:2], "", code, town, family, given, "F", "1970-02-03", "Cadre", since, since]
        )
    return "\ufeff" + text.getvalue()


@pytest.fixture
def register(monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    files = {
        "elus-maires-mai.csv": mayors(("69123", "Lyon", "DE L'ÉTANG-ROUX", "Zoé", "2026-03-20"))
    }

    def download(url, path, **options):
        if url.startswith("https://www.data.gouv.fr/"):
            path.write_text(
                json.dumps({"resources": [{"title": n, "url": f"https://x/{n}"} for n in files]})
            )
        else:
            path.write_text(files[url.rpartition("/")[2]], encoding="utf-8")

    monkeypatch.setattr("worldincontext.providers.rne.download", download)
    return files


def test_mayors_are_loaded_without_private_details(places, register, tmp_path):
    register["elus-maires-mai.csv"] = mayors(
        ("69123", "Lyon", "DE L'ÉTANG-ROUX", "Zoé", "2026-03-20"),
        ("01053", "Bourg-en-Bresse", "MARTIN", "Ali", "soon"),
        ("99999", "Nowhere", "MARTIN", "Ali", "2026-03-20"),
    )
    assert run("france-mayors").status == "succeeded"
    assert who(places["Lyon"]) == [("mayor", "Zoé De L'Étang-Roux", "france-mayors")]
    assert who(places["Lyon"], date(2026, 3, 19)) == []
    reasons = " ".join(Issue.objects.values_list("reason", flat=True))
    assert "Unreadable date for Bourg-en-Bresse" in reasons and "99999 (Nowhere)" in reasons
    (kept,) = (path for path in (tmp_path / "media").rglob("*") if path.is_file())
    content = kept.read_text()
    assert "TANG-ROUX" in content
    assert "1970" not in content and "Cadre" not in content

    rule = SourceRule.objects.get(domain="government")
    assert (rule.authority, rule.subject_key) == ("official", "")
    covered = CoverageRecord.objects.get(domain="government")
    assert (covered.subject_key, covered.valid_from) == (places["Lyon"], date(2026, 3, 20))
    assert covered.valid_to is None


def test_mayors_wait_for_the_borders_of_their_towns(places, register):
    register["elus-maires-mai.csv"] = mayors(("13055", "Marseille", "ROUX", "Zoé", "2026-03-29"))
    last = run("france-mayors")
    assert (last.status, last.created, last.set_aside) == ("succeeded", 0, 1)
    assert "13055 (Marseille)" in Issue.objects.get().reason
    place("Marseille", ("insee-commune", "13055"))
    assert run("france-mayors").created == 1


def test_a_mayor_who_leaves_the_list_stays_in_the_history(places, register):
    register["elus-maires-mai.csv"] = mayors(
        ("69123", "Lyon", "ROUX", "Zoé", "2020-07-04"),
        ("01053", "Bourg-en-Bresse", "MARTIN", "Ali", "2020-07-04"),
    )
    run("france-mayors")
    # An election in Lyon, and a seat left empty in Bourg.
    register["elus-maires-mai.csv"] = mayors(("69123", "Lyon", "BLANC", "Léo", "2026-03-20"))
    for _ in range(2):  # The second time, nothing changes.
        last = run("france-mayors")
        assert last.status == "succeeded", last.error
        assert last.withdrawn == 0
    assert last.updated == last.created == 0
    assert [name for _, name, _ in who(places["Lyon"], date(2026, 3, 19))] == ["Zoé Roux"]
    assert [name for _, name, _ in who(places["Lyon"])] == ["Léo Blanc"]
    left = Term.objects.current().get(person__name="Ali Martin").valid.end
    today = timezone.localdate()
    assert left == PartialDate.day(today)  # Both editions were read today.

    # A broken file does not end every term.
    register["elus-maires-mai.csv"] = mayors()
    with pytest.raises(CommandError, match="TooManyWithdrawals"):
        run("france-mayors")
    assert [name for _, name, _ in who(places["Lyon"])] == ["Léo Blanc"]


def test_authorities_that_are_not_an_ordinary_department(places, register):
    alsace = place("Alsace", ("insee-collectivite", "6AE"))
    lyon = place("Métropole de Lyon", ("insee-collectivite", "69M"))
    special = "Code de la collectivité à statut particulier"
    heads = (
        "Code du département;Libellé du département;Code de la région;Libellé de la région;"
        f"{special};{special.replace('Code', 'Libellé')};Nom de l'élu;Prénom de l'élu;"
        "Libellé de la fonction;Date de début de la fonction\n"
    )
    council, assembly = "Président du conseil départemental", "Président de l'assemblée"
    register |= {
        "elus-conseillers-departementaux-mai.csv": heads
        + f"01;Ain;;;;;PETIT;Lou;{council};2021-07-01\n"
        + f"6AE;Alsace;;;;;ROUX;Zoé;{council};2021-07-01\n",
        "elus-conseillers-regionaux-mai.csv": heads,
        "elus-membres-assemblee-mai.csv": heads
        + f"69;Rhône;84;;69M;Métropole de Lyon;BLANC;Léo;{assembly};2020-07-02\n",
    }
    assert run("france-local-executives").set_aside == 0
    for territory, name in (
        (places["Ain"], "Lou Petit"),
        (alsace, "Zoé Roux"),
        (lyon, "Léo Blanc"),
    ):
        assert who(territory) == [("regional-executive", name, "france-local-executives")]


# Files about one country.


def test_french_governments(places, monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    head = "id;gouvernement;code_fonction;prenom;nom;fonction;date_debut_fonction;date_fin_fonction"
    files = {
        "presidents": "id;prenom;nom;date_debut_mandat;date_fin_mandat\n"
        "51;Charles ;de Gaulle;jeudi 8 janvier 1959;lundi 28 avril 1969\n"
        "514;Emmanuel;Macron;samedi 14 mai 2022;\n",
        "premiers-ministres": "id;prenom;nom;date_debut_fonction;date_fin_fonction;duree\n"
        "51;Michel;Debré;jeudi 8 janvier 1959;samedi 14 avril 1962;1192\n",
        "membres-gouvernements": f"{head}\n"
        "51;D;PM;Michel;Debré;Premier ministre;jeudi 8 janvier 1959;samedi 14 avril 1962\n"
        "51;D;ME;André;Malraux;Ministre d'État;jeudi 8 janvier 1959;mercredi 22 juillet 1959\n"
        "51;D;ME;André;Malraux;Ministre d'État;jeudi 8 janvier 1959;mercredi 22 juillet 1959\n"
        "51;D;ME;X;Y;Ministre;1er brumaire;mercredi 22 juillet 1959\n",
    }

    def download(url, path, **options):
        path.write_text("\ufeff" + files[url.split("liste-")[1].split("-5eme")[0]])

    monkeypatch.setattr("worldincontext.providers.files.download", download)
    assert run("france-governments").status == "succeeded"
    source = "france-governments"
    assert who(places["France"], date(1959, 2, 1)) == [
        ("government-member", "André Malraux", source),
        ("head-of-government", "Michel Debré", source),
        ("head-of-state", "Charles de Gaulle", source),
    ]
    assert who(places["France"]) == []  # The file does not say how the last term ended.
    reasons = " ".join(Issue.objects.values_list("reason", flat=True))
    assert "Emmanuel Macron was in office" in reasons and "1er brumaire" in reasons


def test_presidents_of_the_united_states(places, monkeypatch, settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"
    text = """
- id: {govtrack: 400002, wikidata: Q1}
  name: {first: Ada, last: Stone}
  bio: {birthday: '1950-01-02', gender: F}
  terms:
  - {type: viceprez, start: '2009-01-20', end: '2017-01-20'}
  - {type: prez, start: '2021-01-20', end: '2999-01-20'}
- id: {govtrack: 400001}
  name: {first: Ada, middle: Mary, last: Stone}
  terms:
  - {type: prez, start: '1901-01-20', end: '1905-01-20'}
"""
    monkeypatch.setattr(
        "worldincontext.providers.us_executives.download",
        lambda url, path, **options: path.write_text(text),
    )
    run("united-states-executives")
    source = "united-states-executives"
    assert who(places["USA"], date(2010, 1, 1)) == [("deputy-head-of-state", "Ada Stone", source)]
    assert [role for role, *_ in who(places["USA"])] == ["head-of-government", "head-of-state"]
    assert Term.objects.filter(valid_to_latest__year=2999).count() == 0
    assert sorted(Person.objects.values_list("name", flat=True)) == ["Ada Mary Stone", "Ada Stone"]
    assert "1950" not in next((tmp_path / "media").rglob("*.yaml")).read_text()


# Wikidata.


def said(statement, person, start=None, end=None, **more):
    """One row of an answer of the query service."""
    row = {"s": f"statement/{statement}", "person": person} | more
    for name, value in (("start", start), ("end", end)):
        if value:
            text, precision = value
            row |= {name: f"{text}T00:00:00Z", f"{name}Precision": precision}
            if name == "end":
                row["anyEnd"] = text
    return row


@pytest.fixture
def wikidata(monkeypatch, settings, tmp_path):
    """Answers like the query service of Wikidata, without the network."""
    settings.MEDIA_ROOT = tmp_path / "media"
    fake = SimpleNamespace(heads=[], codes={}, positions=[], ministers=[], failures=[], names={})

    def answer(content, status=200, **headers):
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers)
        response._content = json.dumps(content).encode()
        return response

    def post(session, url, data, timeout):
        if fake.failures:
            return answer({}, fake.failures.pop())
        query = data["query"]
        if "SELECT DISTINCT ?position" in query:
            rows = fake.positions
        elif "ps:P39 ?position" in query:
            rows = fake.ministers
        elif "?place wdt:" in query:
            rows = [r for code, r in fake.codes.items() if f"wdt:{code} " in query]
        else:
            rows = [row for property_, row in fake.heads if f"ps:{property_} " in query]
        rows = [
            row
            | {
                f"{name}Label": fake.names.get(row[name], f"Nom {row[name]}")
                for name in ("person", "position", "place")
                if name in row
            }
            for row in rows
        ]
        cells = [
            {
                name: {
                    "value": f"http://www.wikidata.org/entity/{v}"
                    if re.match(r"Q|statement/", v)
                    else v
                }
                for name, v in row.items()
            }
            for row in rows
        ]
        return answer({"results": {"bindings": cells}})

    monkeypatch.setattr("requests.Session.post", post)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    return fake


def test_wikidata_gives_the_right_office_to_each_kind_of_place(places, wikidata):
    day = ("2020-07-04", "11")
    wikidata.heads = [
        ("P35", said("a", "Q11", day, place="Q142")),
        ("P35", said("b", "Q12", day, place="Q980")),
        ("P6", said("c", "Q13", day, place="Q142")),
        ("P6", said("d", "Q14", day, place="Q980")),
        ("P6", said("e", "Q15", day, place="Q456")),
        ("P6", said("f", ".well-known/genid/1", day, place="Q456")),
    ]
    # Lyon again, by its other code: it is the same statement.
    wikidata.codes = {"P374": said("e", "Q15", day, place="Q456", code="69123")}
    wikidata.failures = [502]
    assert run("wikidata-heads").status == "succeeded"
    source = "wikidata-heads"
    assert who(places["France"]) == [
        ("head-of-government", "Nom Q13", source),
        ("head-of-state", "Nom Q11", source),
    ]
    # Wikidata repeats the head of state for some regions.
    assert who(places["Bavaria"]) == [("regional-executive", "Nom Q14", source)]
    assert who(places["Lyon"]) == [("mayor", "Nom Q15", source)]
    term = Term.objects.get(person__name="Nom Q15")
    assert term.evidence == "https://www.wikidata.org/wiki/Q456#P6"
    assert Person.objects.with_code("wikidata", "Q15").get() == term.person


def test_the_same_mayor_in_both_sources_is_one_person(places, register, wikidata):
    wikidata.heads = [("P6", said("e", "Q15", ("2026-03-20", "11"), place="Q456"))]
    wikidata.names = {"Q15": "Zoé de l'Étang-Roux"}
    run("france-mayors")
    run("wikidata-heads")
    assert len(who(places["Lyon"])) == 2
    assert Person.objects.count() == 1


def test_an_official_successor_ends_a_term_that_wikidata_left_open(places, register, wikidata):
    register["elus-maires-mai.csv"] = mayors(
        ("69123", "Lyon", "ROUX", "Zoé", "2026-03-20"),
        ("01053", "Bourg-en-Bresse", "MARTIN", "Ali", "2026-03-20"),
    )
    wikidata.heads = [("P6", said("e", "Q15", ("2014-03-28", "11"), place="Q456"))]
    # The same mayor, elected again: it is not a successor.
    wikidata.codes = {
        "P374": said("f", "Q16", ("2014-03-28", "11"), place="Q7", code="01053"),
    }
    wikidata.names = {"Q16": "Ali Martin"}
    run("france-mayors")
    run("wikidata-heads")
    assert [name for _, name, _ in who(places["Lyon"])] == ["Zoé Roux"]
    assert [name for _, name, _ in who(places["Lyon"], date(2015, 1, 1))] == ["Nom Q15"]
    first = Term.objects.get(person__name="Nom Q15")
    assert first.valid.end == PartialDate.between(date(2014, 3, 29), date(2026, 3, 20))
    again = Term.objects.get(source__code="wikidata-heads", office__subject_key=places["Bourg"])
    assert again.valid.end == OPEN


def test_a_deputy_gets_the_code_that_leads_to_the_votes_and_the_career(places, wikidata):
    day = ("2020-07-03", "11")
    wikidata.heads = [
        ("P35", said("a", "Q11", day, place="Q142", deputy="1494")),
        ("P6", said("b", "Q12", day, place="Q142", deputy="not a number")),
    ]
    run("wikidata-heads")
    codes = {
        person.name: set(person.codes.values_list("scheme__key", "code"))
        for person in Person.objects.all()
    }
    assert codes == {
        "Nom Q11": {("wikidata", "Q11"), ("assemblee-nationale", "PA1494")},
        "Nom Q12": {("wikidata", "Q12")},
    }


def test_wikidata_ministers(places, wikidata):
    wikidata.positions = [
        {"position": "Q71", "place": "Q142"},
        {"position": "Q71", "place": "Q99999"},
        {"position": "Q72", "place": "Q142"},
    ]
    wikidata.names = {"Q71": "ministre de la Mer", "Q17": "Q17"}
    wikidata.ministers = [
        said("a", "Q11", ("2017-01-01", "9"), position="Q71"),
        said("b", "Q12", ("2020-07-06", "11"), position="Q71"),
        said("c", "Q13", ("1990-07-06", "11"), position="Q72"),
        said("d", "Q14", position="Q72"),
        said("e", "Q16", ("-0050-07-06", "11"), position="Q72"),
        said("f", "Q17", ("1990-07-06", "11"), position="Q72"),
    ]
    run("wikidata-ministers")
    # The first one left when the second one came, at the latest.
    first = Term.objects.get(person__name="Nom Q11")
    assert (first.title, first.office.is_shared) == ("Ministre de la Mer", True)
    assert first.valid.start == PartialDate.year(2017)
    assert first.valid.end == PartialDate.between(date(2017, 1, 2), date(2020, 7, 6))
    assert who(places["France"]) == [("government-member", "Nom Q12", "wikidata-ministers")]
    reasons = " ".join(Issue.objects.values_list("reason", flat=True))
    for reason in (
        "no end to this old term",
        "does not say when",
        "'-0050",
        "Q17 (Nom Q142) has no name",
    ):
        assert reason in reasons


# Dates that the sources leave out.


def record(key, start, end=None, **changes):
    values = {
        "key": key, "scheme": "s", "code": "c", "role": EXECUTIVE, "person": key,
        "start": start and PartialDate.day(start), "end": end and PartialDate.day(end),
    }  # fmt: skip
    return OfficeRecord(**values | changes)


def ends(*records):
    return {
        item.key if isinstance(item, Rejection) else item[0].key: (
            item.reason if isinstance(item, Rejection) else item[1].end
        )
        for item in settle(records, today=TODAY)
    }


def test_a_missing_end_is_bounded_and_never_invented():
    first, second = date(2001, 3, 18), date(2008, 3, 16)
    after = first + timedelta(days=1)
    assert ends(record("a", first), record("b", second)) == {
        "a": PartialDate.between(after, second),
        "b": OPEN,
    }
    # Known to be over, but nothing says when.
    assert ends(record("a", first, has_ended=True)) == {"a": PartialDate.between(after, TODAY)}
    died = date(2005, 6, 1)
    found = ends(record("a", first, ended_by=died), record("b", second))
    assert found["a"] == PartialDate.between(after, died)


def test_the_last_day_in_office_is_not_a_day_without_anyone():
    first, change = date(2001, 1, 1), date(2009, 1, 1)
    found = ends(record("a", first, change - timedelta(days=1)), record("b", change))
    assert found["a"] == PartialDate.day(change)
    found = ends(record("a", first, date(2008, 6, 1)), record("b", change))
    assert found["a"] == PartialDate.day(date(2008, 6, 1))


def test_impossible_dates_are_set_aside():
    found = ends(
        record("none", None),
        record("future", date(2030, 1, 1)),
        record("backwards", date(2001, 1, 1), date(2000, 1, 1)),
    )
    assert "does not say when" in found["none"]
    assert "future" in found["future"]
    assert "empty" in found["backwards"]
