"""Links between countries, from answers with the form of the real ones."""

import hashlib
import json
import zipfile
from datetime import date

import openpyxl
import pytest
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_geography_core.models import CodeScheme, Territory, TerritoryCode
from django_links.models import Kind, Link
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers import cepii, unhcr, world_bank_aid
from worldincontext.providers.eu_sanctions import EuSanctionsProvider
from worldincontext.providers.eurostat_visitors import EurostatVisitorsProvider
from worldincontext.providers.files import write_archive
from worldincontext.providers.un_migrants import UnitedNationsMigrantsProvider
from worldincontext.providers.wikidata_memberships import WikidataMembershipsProvider


@pytest.fixture
def places(world_loaded):
    schemes = {
        key: CodeScheme.objects.create(key=key, name=key)
        for key in ("wikidata", "iso-3166-1-alpha-3")
    }

    def add(label, scheme, code):
        territory = Territory.objects.create(label=label)
        TerritoryCode.objects.create(
            territory=territory,
            scheme=schemes[scheme],
            code=code,
            valid=TemporalRange(date(1900, 1, 1), PartialDate.open()),
            source="test",
        )

    add("France", "iso-3166-1-alpha-3", "FRA")
    add("Mali", "iso-3166-1-alpha-3", "MLI")
    add("Allemagne", "iso-3166-1-alpha-3", "DEU")
    add("RDA", "wikidata", "Q16957")


def links():
    """Every current link: its ends, its period and its value."""
    found = Link.objects.current().select_related("origin", "destination")
    return sorted(
        (link.origin.label, link.destination.label, str(link.valid), link.value) for link in found
    )


def reasons():
    return " ".join(Issue.objects.values_list("reason", flat=True))


# --- Alliances and organizations -----------------------------------------------------------


def member(item, country, start=None, end=None):
    row = {"item": item, "country": country, "statement": f"{item}-{country}-{start}"}
    if start:
        row |= {"start": f"{start}T00:00:00Z", "startPrecision": "11"}
    if end:
        row |= {"end": f"{end}T00:00:00Z", "endPrecision": "11"}
    return row


MEMBERS = [
    member("Q7184", "Q142", "1949-04-04"),
    # The same one again, without its date.
    member("Q7184", "Q142"),
    member("Q7184", "Q183", "1955-05-06"),
    member("Q41644", "Q16957", "1955-05-14", "1990-09-24"),
    member("Q1065", "Q142"),
    member("Q1065", "Q99", "1960-01-01"),
]
LIVES = [
    {"item": item, "property": property_, "time": f"{day}T00:00:00Z", "precision": "11"}
    for item, property_, day in (
        ("Q7184", "P571", "1949-04-04"),
        ("Q41644", "P571", "1955-05-14"),
        ("Q41644", "P576", "1991-07-01"),
        ("Q1065", "P571", "1945-10-24"),
    )
]
CODES = {"Q142": "FRA", "Q183": "DEU", "Q16957": "DDR", "Q99": "ZZZ"}
LABELS = {"Q7184": "OTAN", "Q41644": "Pacte de Varsovie", "Q1065": "ONU"}


@pytest.fixture
def wikidata(monkeypatch):
    def ask(self, session, query):
        if "wdt:P298" in query:
            return [{"item": item, "code": code} for item, code in CODES.items()]
        return MEMBERS if "P463" in query else LIVES

    monkeypatch.setattr(WikidataMembershipsProvider, "_ask", ask)
    monkeypatch.setattr(
        WikidataMembershipsProvider,
        "_labels",
        lambda self, session, items: {item: LABELS.get(item, item) for item in items},
    )


def test_the_members_of_an_alliance_have_their_dates(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    known = links()
    assert ("Allemagne", "OTAN", "[1955-05-06, ..)", None) in known
    # The ISO code of a former country is no longer used: it is known by its item.
    assert [link[:2] for link in known if link[0] == "RDA"] == [("RDA", "Pacte de Varsovie")]
    # Once, with its date.
    assert [link[2] for link in known if link[:2] == ("France", "OTAN")] == ["[1949-04-04, ..)"]
    assert "ZZZ" in reasons()


def test_a_member_without_a_date_is_not_certain(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    link = Link.objects.current().get(destination__label="ONU", origin__label="France")
    assert link.valid.start.earliest == date(1945, 10, 24)
    assert link.valid.start.latest > date(2025, 1, 1)


def test_the_words_of_an_administrator_stay(places, wikidata):
    call_command("run_pipeline", "wikidata-memberships")
    Kind.objects.filter(code="military-alliance").update(name="Pactes")
    call_command("run_pipeline", "wikidata-memberships")
    assert Kind.objects.get(code="military-alliance").name == "Pactes"


# --- Aid -----------------------------------------------------------------------------------


def page(rows, **more):
    return json.dumps([{"pages": 1, "lastupdated": "2026-12-16", **more}, rows])


def given(code, year, value):
    return {"countryiso3code": code, "date": str(year), "value": value, "country": {"value": code}}


@pytest.fixture
def world_bank(monkeypatch):
    regions = {"MLI": "Sub-Saharan Africa", "DEU": "Europe", "SSF": "Aggregates"}
    answers = {
        "FRA": [
            given("MLI", 2023, 20055526.7333984),
            given("MLI", 2022, -4000000),
            given("MLI", 2021, None),
            given("SSF", 2023, 5000000000),
            given("", 2023, 7000000000),
        ],
        "CEC": [given("MLI", 2023, 90000000)],
    }

    def download_all(urls, path, **options):
        contents = {name: page(answers.get(name.removesuffix(".json"), [])) for name in urls}
        contents["countries.json"] = page(
            [{"id": code, "region": {"value": region}} for code, region in regions.items()]
        )
        write_archive(contents, path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    monkeypatch.setattr(world_bank_aid, "download_all", download_all)
    return answers


def test_aid_goes_from_a_donor_to_a_country(places, world_bank):
    call_command("run_pipeline", "world-bank-aid")
    assert links() == [
        # More was paid back than given.
        ("France", "Mali", "[2022-01-01, 2023-01-01)", -4000000),
        ("France", "Mali", "[2023-01-01, 2024-01-01)", 20055527),
        ("Union européenne", "Mali", "[2023-01-01, 2024-01-01)", 90000000),
    ]
    # Groups of countries are not an error.
    assert not Issue.objects.exists()


def test_an_aid_that_is_corrected_keeps_its_former_value(places, world_bank):
    call_command("run_pipeline", "world-bank-aid")
    world_bank["CEC"][0]["value"] = 95000000
    call_command("run_pipeline", "world-bank-aid")
    values = Link.objects.filter(origin__label="Union européenne").order_by("known_from")
    assert list(values.values_list("value", flat=True)) == [90000000, 95000000]
    assert values.current().get().value == 95000000


# --- Sanctions -----------------------------------------------------------------------------


def regime(number, country, *acts, by="EU", measures=("Arms export",), amendment=None):
    return {
        "id": number,
        "specification": f"Restrictive measures {number}",
        "amendment": amendment,
        "adopted_by": {"data": {"title": by}},
        "country": {"data": {"code": country, "title": country} if country else []},
        "legal_acts": {"data": [{"number": act} for act in acts]},
        "measures": {
            "data": [{"suspend": False, "type": {"data": {"title": title}}} for title in measures]
        },
    }


@pytest.fixture
def sanctions(tmp_path):
    def read(*regimes):
        path = tmp_path / "regimes.json"
        path.write_text(json.dumps({"data": regimes}))
        return list(EuSanctionsProvider().read(path))

    return read


def test_a_regime_of_two_authorities_makes_two_sanctions(sanctions):
    acts = ("24.09.2025 consolidated basic legal act - (EU) No 377/2012", "S/RES/2048 (2010)")
    found = sanctions(regime(900, "ML", *acts, by="UN and EU", measures=("Asset freeze", "Gold")))
    assert [(link.origin.code, link.valid.start.earliest.year) for link in found] == [
        ("Q1065", 2010),
        ("Q458", 2012),
    ]
    # Without a translation, the words of the source are better than nothing.
    assert found[0].title == (
        "Restrictive measures 900 : avoirs gelés, restrictions de commerce ou de services"
    )


def test_sanctions_about_the_war_in_ukraine_are_those_of_russia(sanctions):
    (link,) = sanctions(regime(36, "UA", "16.11.2026 act - 2014/145/CFSP"))
    assert link.destination.code == "RUS"


def test_what_is_not_a_sanction_against_a_country_is_left_out(sanctions):
    assert not sanctions(
        regime(901, None, "2001/931/CFSP"),
        regime(902, "RS", "94/366/CFSP", measures=("Prohibition to satisfy claims",)),
    )


@pytest.mark.parametrize(
    ("act", "year"),
    [
        ("30.05.1994 consolidated basic legal act - 94/315/CFSP", 1994),
        ("11.07.1994 consolidated basic legal act - (EC) No 1733/94", 1994),
        ("27.02.2026 consolidated basic legal act - (EC) 2580/2001", 2001),
        ("16.06.2026 consolidated basic legal act - (EU) 2016/44", 2016),
        ("S/RES/2339(2017)", 2017),
        ("amendments not yet included", 1989),
    ],
)
def test_the_year_of_a_sanction_is_the_one_of_its_act(sanctions, act, year):
    (link,) = sanctions(regime(903, "CN", act, amendment=614901600))
    assert link.valid.start == PartialDate.between(date(year, 1, 1), date(year, 12, 31))


def test_a_sanction_without_a_known_country_is_set_aside(sanctions):
    (issue,) = sanctions(regime(904, "ZZ", "2016/44"))
    assert "unknown country ZZ" in issue.reason


# --- Refugees ------------------------------------------------------------------------------


def people(origin, asylum, year, **values):
    row = {"year": year, "refugees": "0", "asylum_seekers": "0", "oip": "-", "idps": 5}
    for side, code in (("coo", origin), ("coa", asylum)):
        row |= {side: code, f"{side}_iso": code, f"{side}_name": code}
    return row | values


def test_refugees_go_from_a_country_to_another(places, monkeypatch):
    rows = [
        people("MLI", "FRA", 2023, refugees=500, asylum_seekers="70", oip=9),
        # Displaced in their own country.
        people("MLI", "MLI", 2023, refugees=300),
        people("UNK", "FRA", 2023, refugees=40),
    ]

    def download_all(urls, path, **options):
        assert "yearFrom=1951&yearTo=1951" in urls["1951.json"]
        # The figures of the last year are only those of its middle.
        assert f"{date.today().year}.json" not in urls
        write_archive({"2023.json": json.dumps({"maxPages": 1, "items": rows})}, path)
        return hashlib.sha256(path.read_bytes()).hexdigest()

    monkeypatch.setattr(unhcr, "download_all", download_all)
    call_command("run_pipeline", "unhcr-refugees")
    day = "[2023-12-31, 2024-01-01)"
    assert links() == [("Mali", "France", day, value) for value in (9, 70, 500)]
    assert "UNK" in reasons()


# --- Trade ---------------------------------------------------------------------------------


def test_trade_is_the_sum_of_its_products(places, monkeypatch, tmp_path):
    source = tmp_path / "source.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr(
            "country_codes_V1.csv",
            "country_code,country_name,country_iso2,country_iso3\n"
            "251,France,FR,FRA\n466,Mali,ML,MLI\n58,Belgium-Luxembourg,BE,BEL\n",
        )
        archive.writestr(
            "BACI_HS92_Y2023_V1.csv",
            "t,i,j,k,v,q\n"
            "2023,251,466,010111,100.5,1\n"
            "2023,251,466,930100,20.25,\n"
            "2023,251,466,871000,10,1\n"
            # Vessels, and a flow that is too small.
            "2023,251,466,890600,1000,1\n"
            "2023,466,251,010111,9.5,1\n"
            "2023,58,251,010111,500,1\n",
        )
    monkeypatch.setattr(cepii, "RemoteFile", lambda url, block: source.open("rb", buffering=0))
    call_command("run_pipeline", "cepii-trade")
    year = "[2023-01-01, 2024-01-01)"
    assert links() == [("France", "Mali", year, 30250), ("France", "Mali", year, 1130750)]
    assert "Luxembourg" in reasons()


# --- Migrants ------------------------------------------------------------------------------


def test_migrants_are_counted_on_the_first_of_july(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Table 1"
    sheet.append(["International Migrant Stock"])
    group = "Region, development group, country or area of"
    sheet.append(
        [
            f"{group} destination",
            "Location code of destination",
            f"{group} origin",
            "Location code of origin",
            *(2020, 2024),
            *(2020, 2024),
        ]
    )
    sheet.append(["World", 900, "World", 900, 1000, 1000, 500, 500])
    sheet.append(["France*", 250, "Mali", 466, 0, 80, 0, 50])
    sheet.append(["France*", 250, "Channel Islands", 830, 3, 3, 1, 1])
    path = tmp_path / "book"
    book.save(path)
    link, issue = UnitedNationsMigrantsProvider().read(path)
    assert (link.origin.code, link.destination.code, link.value) == ("MLI", "FRA", 80)
    assert str(link.valid) == "[2024-07-01, 2024-07-02)"
    assert "830" in issue.reason


# --- Visitors ------------------------------------------------------------------------------


def test_visitors_go_from_their_country_to_the_one_they_visit(tmp_path):
    path = tmp_path / "visitors.csv"
    day = "12/10/26 23:00:00"
    path.write_text(
        "LAST UPDATE,c_resid,geo,TIME_PERIOD,OBS_VALUE,OBS_FLAG\n"
        f"{day},DE,FR,2024,7672061,\n"
        f"{day},CH_LI,EL,2024,500000,e\n"
        # Residents in their own country, then groups.
        f"{day},FR,FR,2024,126508114,\n"
        f"{day},CH_LI,CH,2024,9000000,\n"
        f"{day},ASI_OTH,FR,2024,1500000,\n"
        f"{day},US,EU27_2020,2024,30000000,\n"
        f"{day},UA,FR,2024,0,\n"
        f"{day},US,FR,2023,,u\n"
        f"{day},US,ZZ,2024,5,\n"
    )
    german, swiss, unknown = EurostatVisitorsProvider().read(path)
    assert (german.origin.code, german.destination.code, german.value) == ("DEU", "FRA", 7672061)
    assert str(german.valid) == "[2024-01-01, 2025-01-01)"
    assert (swiss.origin.code, swiss.destination.code) == ("CHE", "GRC")
    assert unknown.key == "ZZ"


def test_an_answer_of_eurostat_that_is_not_a_table_is_an_error(tmp_path):
    path = tmp_path / "visitors.csv"
    path.write_text("<syncResponse><status>SUBMITTED</status></syncResponse>")
    with pytest.raises(ValueError, match="ask again later"):
        list(EurostatVisitorsProvider().read(path))
