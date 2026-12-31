"""Crime and unemployment, from small files with the form of the real ones: no test uses the network."""  # noqa: E501

import json
import zipfile
from datetime import date

import pytest
from data_bridge import DownloadError, Rejection
from django_indicators.models import IndicatorDefinition, IndicatorDisplay

from worldincontext.providers.bls_unemployment import _STATES, StateUnemploymentProvider
from worldincontext.providers.cdc_homicides import HomicidesProvider
from worldincontext.providers.eurostat_regions import EurostatCrimeProvider
from worldincontext.providers.insee_unemployment import InseeUnemploymentProvider
from worldincontext.providers.ssmsi import RecordedCrimeProvider
from worldincontext.society.safety import pipelines


def summary(records):
    """The figures by place and period, and the keys of what was set aside."""
    records = list(records)
    kept = [record for record in records if not isinstance(record, Rejection)]
    figures = {
        (record.scheme, record.country, record.valid.start.earliest.isoformat()): (
            None if record.value is None else str(record.value),
            record.status,
        )
        for record in kept
    }
    assert len(figures) == len(kept)
    return figures, [record.key for record in records if isinstance(record, Rejection)]


@pytest.fixture
def crimes(tmp_path):
    rows = [
        # region, department, year, kind, number, residents
        ("94", "2A", 2024, "Vols avec armes", 1, 100_000),
        ("94", "2A", 2024, "Vols violents sans arme", 4, 100_000),
        ("94", "2B", 2024, "Vols avec armes", 0, 300_000),
        ("94", "2B", 2024, "Vols violents sans arme", 5, 300_000),
        ("94", "2B", 2024, "Homicides", 9, 300_000),
        ("01", "971", 2024, "Vols avec armes", 3, 400_000),
        ("01", "971", 2024, "Vols violents sans arme", 0, 400_000),
    ]
    path = tmp_path / "crimes.csv"
    text = '"Code_departement";"Code_region";"annee";"indicateur";"nombre";"insee_pop"\n'
    for region, department, year, kind, number, residents in rows:
        text += f'"{department}";"{region}";"{year}";"{kind}";"{number}";"{residents}"\n'
    path.write_text(text, encoding="utf-8-sig")
    return path


ROBBERIES = ("Vols avec armes", "Vols violents sans arme")


def test_a_region_is_the_sum_of_its_departments_not_the_mean_of_their_rates(crimes):
    records = list(RecordedCrimeProvider(*ROBBERIES, counted="Faits").read(crimes))
    assert summary(records) == (
        {
            ("insee-departement", "2A", "2024-01-01"): ("5.00", "reported"),
            ("insee-departement", "2B", "2024-01-01"): ("1.67", "reported"),
            ("insee-region", "94", "2024-01-01"): ("2.50", "reported"),
            ("insee-departement", "971", "2024-01-01"): ("0.75", "reported"),
            ("insee-region", "01", "2024-01-01"): ("0.75", "reported"),
        },
        [],
    )
    counted = {record.country: record.population for record in records}
    assert counted["94"] == "Faits, somme des départements"
    assert counted["01"] == "Faits"


def test_the_whole_country_is_counted_too(crimes):
    provider = RecordedCrimeProvider(*ROBBERIES, counted="Faits", whole_country=True)
    figures, _ = summary(provider.read(crimes))
    assert figures == {("iso-3166-1-alpha-3", "FRA", "2024-01-01"): ("1.62", "reported")}


def test_a_kind_that_left_the_file_never_gives_a_smaller_figure(crimes):
    provider = RecordedCrimeProvider("Homicides", "Vols de bétail", counted="Faits")
    assert summary(provider.read(crimes)) == ({}, ["kinds"])


@pytest.fixture
def europe(tmp_path):
    path = tmp_path / "crime.csv"
    text = "DATAFLOW,LAST UPDATE,freq,unit,iccs,geo,TIME_PERIOD,OBS_VALUE,OBS_FLAG,CONF_STATUS\n"
    for area, year, value, flag in (
        ("FR", 2023, "91.96", "b"),
        ("DE", 2023, "53.97", "bp"),
        ("DE1", 2023, "33.84", ""),
        ("DE11", 2023, "36.33", ""),
        ("DE111", 2023, "108.16", ""),
        # The same district before and after the change of its European code.
        ("DEG04", 2023, "20", ""),
        ("DEG0S", 2024, "21", ""),
        ("DEZZZ", 2023, "1", ""),
        ("DE999", 2023, "1", ""),
        ("FR1", 2023, "200", ""),
        ("AT", 2023, "", "m"),
        ("BE", 2023, "1", "?"),
        ("ZZ", 2023, "1", ""),
    ):
        text += f"ESTAT:X(1.0),29/06/26 23:00:00,A,P_HTHAB,X,{area},{year},{value},{flag},\n"
    path.write_text(text)
    return path


def test_the_countries_and_the_parts_of_germany_are_read_apart(europe):
    provider = EurostatCrimeProvider("ICCS0401", counted="Faits")
    assert "crim_gen_reg/A.P_HTHAB.ICCS0401.?" in provider.describe().url
    assert summary(provider.read(europe)) == (
        {
            ("iso-3166-1-alpha-3", "FRA", "2023-01-01"): ("91.96", "reported"),
            ("iso-3166-1-alpha-3", "DEU", "2023-01-01"): ("53.97", "provisional"),
        },
        ["BE/2023", "ZZ/2023"],
    )
    germany = EurostatCrimeProvider("ICCS0401", counted="Faits", in_germany=True)
    assert summary(germany.read(europe)) == (
        {
            ("de-ags", "08", "2023-01-01"): ("33.84", "reported"),
            ("de-ags", "08111", "2023-01-01"): ("108.16", "reported"),
            ("de-ags", "16054", "2023-01-01"): ("20", "reported"),
            ("de-ags", "16054", "2024-01-01"): ("21", "reported"),
        },
        ["DE999/2023"],
    )


def test_an_answer_that_is_not_a_table_is_refused(tmp_path):
    path = tmp_path / "answer.xml"
    path.write_text("<Fault>Ask again later</Fault>")
    with pytest.raises(ValueError, match="not a table"):
        list(EurostatCrimeProvider("ICCS0401", counted="Faits").read(path))


def test_the_unemployment_is_given_by_quarter(tmp_path):
    def series(area, figures, unit="POURCENT"):
        observations = "".join(
            f'<Obs TIME_PERIOD="{period}" OBS_VALUE="{value}" OBS_STATUS="{status}"/>'
            for period, value, status in figures
        )
        return (
            f'<Series REF_AREA="{area}" INDICATEUR="TAUX_CHOMAGE_LOCALISE" UNIT_MEASURE="{unit}" '
            f'UNIT_MULT="0" FREQ="T" LAST_UPDATE="2026-12-18" '
            f'TITLE_FR="Taux de chômage localisé par département - Lieu">{observations}</Series>'
        )

    path = tmp_path / "unemployment.xml"
    path.write_text(
        "<Data>"
        + series("D2A", [("2026-Q3", "6.1", "SD"), ("2025-Q4", "6.0", "A"), ("2025-Q3", "", "O")])
        + series("D971", [("2026-Q1", "18.2", "A"), ("2026", "18", "A")])
        + series("R11", [("2026-Q1", "7.0", "A")])
        + series("R24", [("2026-Q1", "7000", "A")], unit="INDIVIDUS")
        # The mainland, then the country without Mayotte, whose code looks like a department.
        + series("FM", [("2026-Q1", "7.7", "A")])
        + series("FR-D976", [("2026-Q1", "7.9", "A")])
        + "</Data>"
    )
    records = list(InseeUnemploymentProvider().read(path))
    assert summary(records) == (
        {
            ("insee-departement", "2A", "2026-07-01"): ("6.1", "provisional"),
            ("insee-departement", "2A", "2025-10-01"): ("6.0", "reported"),
            ("insee-departement", "971", "2026-01-01"): ("18.2", "reported"),
            ("insee-region", "01", "2026-01-01"): ("18.2", "reported"),
            ("insee-region", "11", "2026-01-01"): ("7.0", "reported"),
        },
        ["insee-departement/971/2026", "insee-region/01/2026", "R24"],
    )
    assert [record.valid.end.latest for record in records[:2]] == [
        date(2026, 10, 1),
        date(2026, 1, 1),
    ]


def test_a_protected_number_of_homicides_is_said_not_shown(tmp_path):
    path = tmp_path / "homicides.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "states.csv",
            "geoid,name,period,rate,data_as_of\n"
            "02,Alaska,2023,8.300000000000001,2026-06-22T00:00:00.000\n",
        )
        archive.writestr(
            "counties.csv",
            "geoid,name,period,rate,rate_m,data_as_of\n"
            "24037,St. Mary's County,2023,5.5,1.000000,2026-05-14T00:00:00.000\n"
            "24031,Montgomery County,2023,3.2,0.000000,2026-05-14T00:00:00.000\n"
            "20023,Cheyenne County,2023,-999.0,1.000000,2026-05-14T00:00:00.000\n"
            "20025,Clark County,2023,-1,1.000000,2026-05-14T00:00:00.000\n",
        )
    assert summary(HomicidesProvider().read(path)) == (
        {
            ("us-fips", "02", "2023-01-01"): ("8.3", "reported"),
            ("us-fips", "24037", "2023-01-01"): ("5.5", "estimated"),
            ("us-fips", "24031", "2023-01-01"): ("3.2", "reported"),
            ("us-fips", "20023", "2023-01-01"): (None, "suppressed"),
        },
        ["20025/2023"],
    )


def test_an_import_completes_the_indicator_of_the_catalogue(db):
    pipelines.HOMICIDES.show()
    pipelines.ROBBERIES.show()
    pipelines.ROBBERIES.show()
    homicides = IndicatorDisplay.objects.get(indicator__code="homicide-rate")
    assert (homicides.unit.code, homicides.theme) == ("deaths-per-100000", "Sécurité")
    assert IndicatorDefinition.objects.filter(code="robberies").count() == 1


def bls(series, *figures):
    data = [
        {"year": year, "period": period, "value": value, "footnotes": [{"code": note}]}
        for year, period, value, note in figures
    ]
    return {"seriesID": f"LASST{series}0000000000003", "data": data}


def test_the_american_unemployment_is_given_by_month(tmp_path):
    path = tmp_path / "answers.json"
    alaska = bls(
        "02",
        ("2026", "M11", "4.7", "P"),
        ("2025", "M12", "5.1", None),
        ("2025", "M10", "-", "X"),
        ("2025", "M13", "5.0", None),
    )
    others = [bls(state, ("2025", "M01", "4.0", None)) for state in _STATES if state != "02"]
    path.write_text(json.dumps([alaska, *others[:-1], bls("72")]))
    records = list(StateUnemploymentProvider().read(path))
    figures, rejected = summary(records)
    assert figures["us-fips", "02", "2026-11-01"] == ("4.7", "provisional")
    assert figures["us-fips", "02", "2025-12-01"] == ("5.1", "reported")
    assert len(figures) == 2 + 50
    assert rejected == ["02/2025-M13", "LASST720000000000003"]
    assert records[1].valid.end.latest == date(2026, 1, 1)


def test_the_daily_limit_of_the_american_service_is_an_error(tmp_path, monkeypatch):
    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return {"status": "REQUEST_NOT_PROCESSED", "message": ["The daily limit."]}

    monkeypatch.setattr("requests.post", lambda *args, **options: Answer())
    provider = StateUnemploymentProvider()
    with pytest.raises(DownloadError, match="The daily limit"):
        provider.fetch(provider.describe(), tmp_path / "answers.json")
