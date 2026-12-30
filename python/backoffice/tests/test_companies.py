import json
from datetime import date
from decimal import Decimal

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from data_bridge import DownloadError, Rejection
from django.core.management import call_command
from django_data_coverage.models import CoverageRecord, SourceRule
from django_organizationatlas.models import (
    OrganizationAtlasAddress,
    OrganizationAtlasData,
    OrganizationAtlasOrganization,
)
from django_organizationatlas.services.organization_matches import add_organization_code

from worldincontext.providers import gleif, remote, sirene, wikidata_companies
from worldincontext.providers.gleif import GleifProvider
from worldincontext.providers.sirene import SireneProvider
from worldincontext.providers.wikidata_companies import WikidataCompaniesProvider

LARGE, SMALL, PERSON, HIDDEN, TOWN = "111111111", "222222222", "333333333", "444444444", "555555555"
LEI = "9695000000000000TEST"


def unit(siren, form, bracket, status="O"):
    return {
        "siren": siren,
        "trancheEffectifsUniteLegale": bracket,
        "anneeEffectifsUniteLegale": 2023,
        "dateCreationUniteLegale": date(1955, 1, 1),
        "statutDiffusionUniteLegale": status,
        "categorieJuridiqueUniteLegale": form,
        "nomUniteLegale": "DUPONT",
    }


def period(siren, start, name, nic="00001", state="A", form=5710, activity="10.61A"):
    return {
        "siren": siren,
        "dateDebut": start,
        "etatAdministratifUniteLegale": state,
        "denominationUniteLegale": name,
        "categorieJuridiqueUniteLegale": form,
        "activitePrincipaleUniteLegale": activity,
        "nomenclatureActivitePrincipaleUniteLegale": "NAFRev2",
        "nicSiegeUniteLegale": nic,
    }


def site(siret, town, code, x="652469.02", y="6862035.26"):
    return {
        "siret": siret,
        "statutDiffusionEtablissement": "O",
        "libelleCommuneEtablissement": town,
        "libelleCommuneEtrangerEtablissement": None,
        "codeCommuneEtablissement": code,
        "codePaysEtrangerEtablissement": None,
        "coordonneeLambertAbscisseEtablissement": x,
        "coordonneeLambertOrdonneeEtablissement": y,
        "libelleVoieEtablissement": "DE LA PAIX",
    }


@pytest.fixture
def register(tmp_path, settings, monkeypatch):
    """A register of five entries, in files with the form of the real ones."""
    settings.MEDIA_ROOT = tmp_path / "media"
    tables = {
        "StockUniteLegale": [
            unit(LARGE, 5710, "32"),
            unit(SMALL, 5710, "01"),
            unit(PERSON, 1000, "32"),
            unit(HIDDEN, 5710, "32", status="P"),
            unit(TOWN, 7210, "53"),
        ],
        "StockUniteLegaleHistorique": [
            # Not in order, as in the source.
            period(LARGE, date(2004, 9, 1), "DURAND ALIMENTATION", nic="00002"),
            period(LARGE, date(1900, 1, 1), "MOULINS DURAND"),
            period(SMALL, date(1955, 1, 1), "PETIT"),
            period(SMALL, date(2010, 5, 1), "PETIT", state="C"),
            period(PERSON, date(1955, 1, 1), None, form=1000),
        ],
        "StockEtablissement": [
            site(LARGE + "00001", "PARIS", "75056"),
            site(LARGE + "00002", "LYON", "69123", "842666.66", "6519924.37"),
            site(SMALL + "00001", "PARIS", "75056"),
            site(PERSON + "00001", "PARIS", "75056"),
        ],
    }
    for name, rows in tables.items():
        pq.write_table(pa.Table.from_pylist(rows), tmp_path / name, row_group_size=2)
    monkeypatch.setattr(sirene, "_file_urls", lambda url: {n: str(tmp_path / n) for n in tables})
    halls = [["75056", "Paris", ["2.352222", "48.856700"]], ["69123", "Lyon", ["4.8", "45.7"]]]
    monkeypatch.setattr(sirene, "features_of", lambda url, layer, with_point: halls)
    monkeypatch.setattr(remote, "RemoteFile", lambda path, block: open(path, "rb"))
    return tmp_path


def read_register(folder, sirens=()):
    path = folder / "found.json"
    provider = SireneProvider()
    provider.fetch(provider.describe(), path, sirens=sirens)
    return {record.key: record for record in provider.read(path)}, path.read_text()


def test_only_large_companies_are_kept_and_no_person(register):
    records, content = read_register(register, sirens=[PERSON, HIDDEN])
    assert set(records) == {LARGE}
    for private in ("DUPONT", "PAIX", PERSON, HIDDEN):
        assert private not in content


def test_the_history_of_a_company_is_read(register):
    company = read_register(register)[0][LARGE]
    assert company.label == "DURAND ALIMENTATION"
    assert company.life.start.earliest == date(1955, 1, 1)
    assert company.life.end.precision == "open"
    names = [said for said in company.said if said.property == "name"]
    assert [(said.value, str(said.valid.start.precision)) for said in names] == [
        ("MOULINS DURAND", "unknown"),  # 1900-01-01 means that the source does not know.
        ("DURAND ALIMENTATION", "day"),
    ]
    # The same activity over two periods is one fact.
    (activity,) = (said for said in company.said if said.property == "activity")
    assert (activity.value, activity.label) == ("NAFRev2 10.61A", "Meunerie")
    (workforce,) = (said for said in company.said if said.property == "workforce")
    assert (workforce.value, workforce.number) == ("250 à 499", 250)
    paris, lyon = company.headquarters
    assert (paris.place, lyon.place, lyon.place_code) == ("PARIS", "LYON", "69123")
    assert (round(paris.longitude, 1), round(paris.latitude, 1)) == (
        Decimal("2.4"),
        Decimal("48.9"),
    )
    assert (round(lyon.longitude, 1), round(lyon.latitude, 1)) == (Decimal("4.8"), Decimal("45.8"))


def test_a_small_company_that_was_asked_for_has_a_rounded_position(register):
    company = read_register(register, sirens=[SMALL])[0][SMALL]
    assert company.life.end.earliest == date(2010, 5, 1)
    (seat,) = company.headquarters
    assert seat.is_approximate
    assert seat.latitude.as_tuple().exponent == -2


def test_a_missing_position_is_that_of_the_town(register):
    rows = pq.read_table(register / "StockEtablissement").to_pylist()
    rows[0] |= {
        "codeCommuneEtablissement": "75114",
        "coordonneeLambertAbscisseEtablissement": "[ND]",
        "coordonneeLambertOrdonneeEtablissement": "[ND]",
    }
    pq.write_table(pa.Table.from_pylist(rows), register / "StockEtablissement")
    records, content = read_register(register)
    paris, lyon = records[LARGE].headquarters
    assert (paris.longitude, paris.latitude) == (Decimal("2.352222"), Decimal("48.856700"))
    assert (paris.is_approximate, lyon.is_approximate) == (True, False)
    assert set(json.loads(content)["towns"]) == {"75114"}


def claim(value, rank="normal", **qualifiers):
    def snak(value):
        return {"datavalue": {"value": value}}

    found = {"mainsnak": snak(value), "rank": rank}
    if qualifiers:
        found["qualifiers"] = {name: [snak(value)] for name, value in qualifiers.items()}
    return found


def day(text, precision=11):
    model = "http://www.wikidata.org/entity/Q1985727"
    return {"time": f"+{text}T00:00:00Z", "precision": precision, "calendarmodel": model}


ENTITIES = {
    "Q1": {
        "labels": {"fr": {"value": "Durand"}},
        "claims": {
            "P1616": [claim(LARGE)],
            "P1278": [claim(LEI)],
            "P571": [claim(day("1954-00-00", 9))],
            "P17": [claim({"id": "Q142"})],
            "P159": [claim({"id": "Q90"}, P625={"latitude": 48.85, "longitude": 2.35})],
            "P452": [claim({"id": "Q7"})],
            "P1128": [claim({"amount": "+260"}, P585=day("2015-00-00", 9))],
            "P169": [claim({"id": "Q666"})],  # Its director: a person.
        },
    },
    "Q2": {
        "labels": {"en": {"value": "Old Works"}},
        "claims": {
            "P571": [claim(day("1900-00-00", 9))],
            "P576": [claim(day("1985-06-30"))],
            "P17": [claim({"id": "Q183"})],
            "P159": [claim({"id": "Q90"})],
        },
    },
    "Q3": {"labels": {"fr": {"value": "Impossible"}},
           "claims": {"P571": [claim(day("1990-01-01"))], "P576": [claim(day("1980-01-01"))]}},
    "Q90": {
        "labels": {"fr": {"value": "Paris"}},
        "claims": {"P625": [claim({"latitude": 48.8567, "longitude": 2.3522})]},
    },
    "Q7": {"labels": {"fr": {"value": "industrie agroalimentaire"}}, "claims": {}},
}  # fmt: skip


@pytest.fixture
def wikidata(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"

    def ask(session, **query):
        if query["action"] == "query":
            found = ["Q1", "Q2", "Q3"] if "P17=Q142" in query["srsearch"] else []
            return {"query": {"search": [{"title": item} for item in found]}}
        items = query["ids"].split("|")
        return {"entities": {i: ENTITIES.get(i, {"missing": ""}) for i in items}}

    monkeypatch.setattr(wikidata_companies, "ask", ask)


def test_wikidata_gives_the_companies_that_no_register_has(wikidata, tmp_path):
    provider, path = WikidataCompaniesProvider(), tmp_path / "found.json"
    provider.fetch(provider.describe(), path)
    assert "Q666" not in path.read_text()
    durand, works, impossible = provider.read(path)
    assert durand.codes == (("siren", LARGE), ("lei", LEI), ("wikidata", "Q1"))
    assert not durand.headquarters[0].is_approximate
    assert (works.life.start.precision, works.life.end.earliest) == ("year", date(1985, 6, 30))
    assert (works.headquarters[0].country, works.headquarters[0].is_approximate) == ("DE", True)
    assert isinstance(impossible, Rejection)


LEI_RECORD = {
    "id": LEI,
    "attributes": {
        "entity": {
            "legalName": {"name": "DURAND ALIMENTATION", "language": "fr"},
            "headquartersAddress": {
                "addressLines": ["1 RUE DE LA PAIX"],
                "city": "LYON",
                "country": "FR",
            },
            "registeredAt": {"id": "RA000189"},
            "registeredAs": "111 111 111",
            "category": "GENERAL",
            "status": "ACTIVE",
            "creationDate": "1954-12-31T23:00:00Z",
            "expiration": {"date": None, "reason": None},
        }
    },
}


@pytest.fixture
def world_index(monkeypatch):
    person = json.loads(json.dumps(LEI_RECORD))
    person["id"] = "PERSON"
    person["attributes"]["entity"]["category"] = "SOLE_PROPRIETOR"
    monkeypatch.setattr(gleif, "_ask", lambda *args: {"data": [LEI_RECORD, person]})


def test_gleif_links_the_codes_of_a_company(world_index, tmp_path):
    provider, path = GleifProvider(), tmp_path / "found.json"
    provider.fetch(provider.describe(), path, leis=[LEI])
    assert "PAIX" not in path.read_text()
    (company,) = provider.read(path)
    assert company.codes == (("siren", LARGE), ("lei", LEI))
    assert company.life.end.precision == "open"
    # Midnight in Paris, or in New York.
    assert company.life.start.earliest == date(1955, 1, 1)
    assert gleif._day("1955-01-01T05:00:00Z").earliest == date(1955, 1, 1)


def test_nothing_is_asked_when_no_lei_is_known(monkeypatch, tmp_path):
    monkeypatch.setattr(gleif, "_ask", None)
    provider, path = GleifProvider(), tmp_path / "found.json"
    provider.fetch(provider.describe(), path)
    assert list(provider.read(path)) == []


@pytest.mark.django_db
def test_the_sources_are_crossed_on_the_same_company(register, wikidata, world_index):
    call_command("run_pipeline", "wikidata-companies", "gleif-companies", "sirene-companies")
    # Each source has its own record of the company, and the shared codes link them.
    assert OrganizationAtlasOrganization.objects.count() == 4
    company = OrganizationAtlasOrganization.objects.with_code("wikidata", "Q1").get()
    records = company.records()
    assert records.count() == 3
    said = OrganizationAtlasData.objects.filter(object_id__in=records.values("pk"))
    codes = said.filter(data_type__data_type__in=["siren", "lei", "wikidata"])
    assert set(codes.values_list("data_type__data_type", "value")) == {
        ("siren", LARGE),
        ("lei", LEI),
        ("wikidata", "Q1"),
    }
    lives = said.filter(data_type__data_type="life")
    assert {life.source: life.valid_from_precision for life in lives} == {
        "wikidata-companies": "year",
        "gleif-companies": "day",
        "sirene-companies": "day",
    }
    assert set(CoverageRecord.objects.filter(domain="companies").values_list("stage")) == {
        ("published",)
    }
    rules = SourceRule.objects.filter(domain="companies")
    assert set(rules.values_list("dataset__code", "authority")) == {
        ("wikidata-companies", "community"),
        ("gleif-companies", "international"),
        ("sirene-companies", "official"),
    }


@pytest.mark.django_db
def test_a_company_entered_by_hand_is_loaded_and_a_change_is_kept(register):
    call_command("run_pipeline", "sirene-companies")
    organizations = OrganizationAtlasOrganization.objects
    assert not organizations.with_code("siren", SMALL).exists()
    wanted = organizations.create(denomination="Petit", code="petit", source="1", country_code="XX")
    add_organization_code(wanted, "siren", "222 222 222", source="1", country_code="XX")
    call_command("run_pipeline", "sirene-companies")
    assert wanted.records().count() == 2

    rows = pq.read_table(register / "StockUniteLegaleHistorique").to_pylist()
    rows[0]["denominationUniteLegale"] = "DURAND"
    pq.write_table(pa.Table.from_pylist(rows), register / "StockUniteLegaleHistorique")
    call_command("run_pipeline", "sirene-companies")
    name = OrganizationAtlasData.objects.get(
        data_type__data_type="name", valid_from=date(2004, 9, 1)
    )
    # What was believed before stays in the history.
    assert [former.value for former in name.history.order_by("history_id")] == [
        "DURAND ALIMENTATION",
        "DURAND",
    ]
    seats = OrganizationAtlasAddress.objects.headquarters()
    assert [seat.address["city"] for seat in seats].count("LYON") == 1


@pytest.mark.django_db
def test_a_correction_stays_until_the_source_says_something_new(register):
    call_command("run_pipeline", "sirene-companies")
    name = OrganizationAtlasData.objects.get(value="DURAND ALIMENTATION")
    name.value = "Durand"
    name.save()
    rows = pq.read_table(register / "StockUniteLegaleHistorique").to_pylist()

    def publish(changes):
        rows[0].update(changes)
        pq.write_table(pa.Table.from_pylist(rows), register / "StockUniteLegaleHistorique")
        call_command("run_pipeline", "sirene-companies")
        name.refresh_from_db()
        return name.value

    assert publish({"activitePrincipaleUniteLegale": "10.61B"}) == "Durand"
    assert publish({"denominationUniteLegale": "DURAND GROUPE"}) == "DURAND GROUPE"


def test_a_missing_file_is_explained(monkeypatch):
    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"resources": [{"format": "parquet", "title": "Autre", "url": "x"}]}

    monkeypatch.setattr(sirene.requests, "get", lambda *args, **kwargs: Answer())
    with pytest.raises(DownloadError, match="StockEtablissement"):
        sirene._file_urls("https://example.org")
