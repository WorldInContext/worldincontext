"""The nights and the spending of the visitors, from small files with the form of the real ones."""

import io
import json
import zipfile

import pytest
from data_bridge import Rejection
from django_indicators.models import IndicatorDisplay

from worldincontext.economy.tourism import pipelines
from worldincontext.providers.eurostat_regions import EurostatNightsProvider
from worldincontext.providers.insee_tourism import CAMPSITES, HOTELS, InseeNightsProvider
from worldincontext.providers.world_bank import WorldBankTravelProvider
from worldincontext.themes import TOURISM


def summary(records):
    """The figures by place and year, and the keys of what was set aside."""
    records = list(records)
    figures = {
        (record.scheme, record.country, record.valid.start.earliest.year): str(record.value)
        for record in records
        if not isinstance(record, Rejection)
    }
    return figures, [record.key for record in records if isinstance(record, Rejection)]


def archive_of(path, files):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def insee_file(name, rows):
    columns = list(rows[0])
    lines = [";".join(columns), *(";".join(row[column] for column in columns) for row in rows)]
    content = io.BytesIO()
    archive_of(content, {f"{name}_data.csv": "\n".join(lines), f"{name}_metadata.csv": ""})
    return content.getvalue()


def nights(level, code, value, year="2024", activity="I551", status="A", guests="_T"):
    return {
        "GEO_OBJECT": level, "GEO": code, "TIME_PERIOD": year, "OBS_VALUE": value,
        "ACTIVITY": activity, "OBS_STATUS": status, "TOUR_RESID": guests, "UNIT_MULT": "3",
        "SEASONALITY": "FULL_YEAR" if activity == "I551" else "HIGH_SEASON",
        "TOUR_MEASURE": "NIGHT_SPENT", "FREQ": "A", "HOTEL_STA": "_T",
        "UNIT_LOC_RANKING": "_T", "EQUIP": "_Z",
    }  # fmt: skip


def residents(level, code, value, age="_T"):
    return {
        "GEO_OBJECT": level, "GEO": code, "TIME_PERIOD": "2024", "OBS_VALUE": value,
        "EP_MEASURE": "POP_JAN_1ST", "AGE": age, "SEX": "_T",
    }  # fmt: skip


@pytest.fixture
def france(tmp_path):
    frequentation = [
        nights("DEP", "69", "6220"),
        nights("DEP", "69", "1800", guests="1_X_250"),
        nights("DEP", "69", "314", activity="I553"),
        nights("DEP", "971", "1000", status="P"),
        nights("DEP", "48", "", status="Q"),
        nights("DEP", "2A", "500", year="2031"),
        nights("REG", "84", "24000"),
        nights("FRANCE", "F", "214462"),
        nights("FRANCE", "FM", "209841"),
    ]
    people = [
        residents("DEP", "69", "1922269"),
        residents("DEP", "69", "600000", age="Y_LE24"),
        residents("DEP", "971", "400000"),
        residents("REG", "84", "8200000"),
        residents("FRANCE", "F", "68500000"),
    ]
    return archive_of(
        tmp_path / "insee.zip",
        {
            "DS_TOUR_FREQ": insee_file("DS_TOUR_FREQ", frequentation),
            "DS_ESTIMATION_POPULATION": insee_file("DS_ESTIMATION_POPULATION", people),
        },
    )


def test_the_nights_of_a_department_are_divided_by_its_residents(france):
    records = list(InseeNightsProvider(HOTELS, counted="Hôtels").read(france))
    assert summary(records) == (
        {
            ("insee-departement", "69", 2024): "3.24",
            # Overseas, the region is the same land.
            ("insee-departement", "971", 2024): "2.50",
            ("insee-region", "01", 2024): "2.50",
            ("insee-region", "84", 2024): "2.93",
        },
        ["DEP/2A/2031"],  # Without a known population.
    )
    assert [record.status for record in records[:2]] == ["reported", "provisional"]


def test_the_campsites_and_the_whole_country_are_read_apart(france):
    campsites = InseeNightsProvider(CAMPSITES, counted="Campings")
    assert summary(campsites.read(france)) == ({("insee-departement", "69", 2024): "0.16"}, [])
    country = InseeNightsProvider(HOTELS, counted="Hôtels", whole_country=True)
    assert summary(country.read(france)) == ({("iso-3166-1-alpha-3", "FRA", 2024): "3.13"}, [])


def test_nights_that_left_the_file_are_reported(france):
    provider = InseeNightsProvider(CAMPSITES, counted="Campings", whole_country=True)
    assert summary(provider.read(france)) == ({}, ["nights"])


@pytest.fixture
def europe(tmp_path):
    header = "LAST UPDATE,geo,TIME_PERIOD,OBS_VALUE,OBS_FLAG\n"
    day = "20/10/26 23:00:00"
    return archive_of(
        tmp_path / "eurostat.zip",
        {
            "nights": header
            + f"{day},EL,2024,116878400,\n{day},EL,1990,5,\n{day},EU27_2020,2024,9,\n"
            + f"{day},DE,2024,299948569,e\n{day},DE3,2024,25000000,\n{day},DE30,2024,25000000,\n",
            "demo_r_pjanaggr3": header
            + f"{day},EL,2024,10400000,\n{day},DE,2024,83456045,\n{day},DE3,2024,3662381,\n"
            + f"{day},DE30,2024,3662381,\n{day},EU27_2020,2024,449000000,\n",
        },
    )


def test_eurostat_gives_the_countries_or_the_laender(europe):
    countries = EurostatNightsProvider(HOTELS, counted="Hôtels")
    assert summary(countries.read(europe)) == (
        {
            # Nothing for 1990: its population is not in the file.
            ("iso-3166-1-alpha-3", "GRC", 2024): "11.24",
            ("iso-3166-1-alpha-3", "DEU", 2024): "3.59",
        },
        [],
    )
    states = EurostatNightsProvider(HOTELS, counted="Hôtels", in_germany=True)
    assert summary(states.read(europe)) == ({("de-ags", "11", 2024): "6.83"}, [])


def series(**values):
    rows = [
        {"countryiso3code": code, "country": {"value": code}, "date": "2024", "value": value}
        for code, value in values.items()
    ]
    return json.dumps([{"pages": 1, "lastupdated": "2026-12-16"}, rows])


def test_the_spending_is_a_part_of_the_services_sold(tmp_path):
    path = archive_of(
        tmp_path / "world.zip",
        {
            "BX.GSR.TRVL.ZS": series(FRA=18.9, MDV=90, XXX=319.5, AAA=50, BBB=None),
            "BX.GSR.NFSV.CD": series(FRA=400_000_000_000, MDV=5_000_000_000, XXX=100),
            "NY.GDP.MKTP.CD": series(FRA=3_160_000_000_000),
        },
    )
    dollars = WorldBankTravelProvider(counted="Services")
    # Neither a share above 100 %, nor one without the services.
    assert summary(dollars.read(path))[0] == {
        ("iso-3166-1-alpha-3", "FRA", 2024): "75600000000",
        ("iso-3166-1-alpha-3", "MDV", 2024): "4500000000",
    }
    in_gdp = WorldBankTravelProvider(counted="Services", in_gdp=True)
    assert summary(in_gdp.read(path)) == ({("iso-3166-1-alpha-3", "FRA", 2024): "2.39"}, [])


def test_the_indicators_are_in_the_sector_of_tourism(db):
    for statistic in (
        pipelines.SPENDING,
        pipelines.SHARE_OF_GDP,
        pipelines.HOTEL_NIGHTS,
        pipelines.CAMPSITE_NIGHTS,
    ):
        statistic.show()
    assert IndicatorDisplay.objects.filter(theme=TOURISM, is_published=True).count() == 4
