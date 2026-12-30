"""Traffic and punctuality, from small files with the form of the real ones: no test uses the network."""  # noqa: E501

import zipfile
from datetime import date

import pytest
from data_bridge import Rejection
from django.core.management import call_command
from django_indicators.models import DimensionValue, IndicatorDisplay, Observation
from django_infrastructures.models import Infrastructure

from worldincontext.networks.transport import pipelines, topics
from worldincontext.progress.collect import World
from worldincontext.providers import eurostat_transport as eurostat
from worldincontext.providers import sncf


def summary(records):
    """The figures by place and first day, and the keys of what was set aside."""
    records = list(records)
    kept = [record for record in records if not isinstance(record, Rejection)]
    figures = {
        (record.country, record.valid.start.earliest.isoformat(), *record.dimensions): str(
            record.value
        )
        for record in kept
    }
    assert len(figures) == len(kept)
    return figures, [record.key for record in records if isinstance(record, Rejection)]


def eurostat_file(path, *rows, column="geo"):
    text = f"DATAFLOW,LAST UPDATE,{column},TIME_PERIOD,OBS_VALUE,OBS_FLAG\n"
    for area, year, value, flag in rows:
        text += f"ESTAT:X(1.0),29/06/26 23:00:00,{area},{year},{value},{flag}\n"
    path.write_text(text)
    return path


def test_the_first_incomplete_years_of_a_country_are_left_out(tmp_path):
    path = eurostat_file(
        tmp_path / "file",
        ("FR", 1996, "1", ""),
        ("FR", 1997, "90", "u"),
        ("FR", 2003, "100", ""),
        ("FR", 2024, "167", "p"),
        ("BE", 2024, "0", ""),
        ("EU27_2020", 2024, "999", ""),
        ("ZZ", 2024, "1", ""),
        ("FR1", 2024, "1", ""),
    )
    records = list(eurostat.AIR_PASSENGERS.read(path))
    assert summary(records) == (
        {("FRA", "1997-01-01"): "90", ("FRA", "2003-01-01"): "100", ("FRA", "2024-01-01"): "167"},
        ["ZZ/2024"],
    )
    assert [one.status for one in records[:3]] == ["estimated", "estimated", "provisional"]


def test_a_region_of_france_is_the_one_of_its_year(tmp_path):
    path = eurostat_file(
        tmp_path / "file",
        ("FRF1", 2015, "1.5", ""),
        ("FRF", 2015, "3", ""),
        ("FRF1", 2016, "1.5", ""),
        ("FRF", 2017, "3", ""),
        ("FRY4", 2017, "2", ""),
        ("DE1", 2017, "7", ""),
        ("ES3", 2017, "9", ""),
        ("FRL", 2016, "9", ""),
    )
    figures, aside = summary(eurostat.REGION_SEA_FREIGHT.read(path))
    assert aside == []
    assert figures == {
        ("42", "2015-01-01"): "1500",
        ("44", "2017-01-01"): "3000",
        ("04", "2017-01-01"): "2000",
        ("08", "2017-01-01"): "7000",
    }


def test_an_airport_is_known_by_its_icao_code(tmp_path):
    rows = ("FR_LFPG", 2024, "70257116", ""), ("FR_OTH", 2024, "3", "")
    path = eurostat_file(tmp_path / "file", *rows, column="rep_airp")
    figures, _ = summary(eurostat.AIRPORT_PASSENGERS.read(path))
    assert figures == {("LFPG", "2024-01-01"): "70257116"}


def table(path, header, *rows):
    text = "\n".join([header, *rows])
    path.write_text(text, encoding="utf-8-sig")
    return path


TER = (
    "date;region;nombre_de_trains_programmes;nombre_de_trains_ayant_circule;"
    "nombre_de_trains_annules;nombre_de_trains_en_retard_a_l_arrivee;taux_de_regularite"
)


def test_the_former_names_of_sncf_become_the_regions_of_the_month(tmp_path):
    path = table(
        tmp_path / "file",
        TER,
        "2015-12;Aquitaine;100;100;0;8;92.04",
        # In 2016 and 2017, a region is the sum of the former ones, if they are all there.
        "2016-01;Aquitaine;100;100;0;10;90",
        "2016-01;Limousin;100;100;0;0;100",
        "2016-01;Poitou Charentes;200;200;0;30;85",
        "2016-01;Alsace;100;100;0;0;100",
        # Then the name of one of them is that of the whole.
        "2018-01;Aquitaine;400;400;0;40;90",
        # A lot run by a subsidiary is no longer with the others.
        "2025-06;Provence Alpes Côte d'Azur;300;300;0;30;90",
        "2025-06;Sud Azur;100;100;0;0;100",
        "2015-01;Lorraine;;;;;",
        "2015-01;Grand Est;1;1;0;0;100",
        "2024-01;Corse;1;1;0;0;100",
    )
    records = list(sncf.SncfTerProvider().read(path))
    assert summary(records) == (
        {
            ("72", "2015-12-01"): "92.0",
            ("75", "2016-01-01"): "90.0",
            ("75", "2018-01-01"): "90.0",
            ("93", "2025-06-01"): "92.5",
        },
        ["Corse/2024-01", "Grand Est/2015-01"],
    )
    december = next(one for one in records if getattr(one, "country", "") == "72")
    assert december.valid.end.latest == date(2016, 1, 1)


TGV = "date;service;gare_depart;gare_arrivee;nb_train_prevu;nb_annulation;nb_train_retard_arrivee"


def test_the_trains_between_two_stations_are_added_up(tmp_path):
    path = table(
        tmp_path / "file",
        TGV,
        "2024-05;National;PARIS LYON;MARSEILLE ST CHARLES;110;10;20",
        "2024-05;International;PARIS LYON;MARSEILLE ST CHARLES;100;0;0",
        # Two halls of the same station.
        "2024-05;National;PARIS MONTPARNASSE;RENNES;50;0;0",
        "2024-05;National;PARIS VAUGIRARD;RENNES;50;0;25",
        "2020-04;National;PARIS LYON;NICE VILLE;10;10;0",
        "2020-04;National;PARIS LYON;TOULON;10;12;0",
        "2024-05;National;LILLE;PARIS NORD;10;0;0",
        "2024-05;National;PARIS NORD;LILLE;10;0;1",
        "2024-05;National;PARIS NORD;ATLANTIS;10;0;1",
    )
    figures, aside = summary(sncf.SncfTgvProvider().read(path))
    to = sncf.TGV_DESTINATION
    assert figures == {
        ("87686006", "2024-05-01", (to, "marseille")): "90.0",
        ("87391003", "2024-05-01", (to, "rennes")): "75.0",
        ("87271007", "2024-05-01", (to, "lille")): "90.0",
    }
    assert aside == ["ATLANTIS", "paris-gare-de-lyon/toulon/2020-04", "departures/Lille"]
    assert {"marseille", "rennes", "lille"} <= set(sncf.TGV_DESTINATIONS)


STATIONS = (
    "nom;libellecourt;segment_drg;position_geographique;codeinsee;codes_uic;id",
    "Lyon Part Dieu;LPD;A;45.76, 4.859;69383;87723197;a",
    'Paris Gare de Lyon;PLY;A;48.84, 2.373;75112;"87686030;87686006";b',
    "Nulle part;NUL;C;;75112;1;c",
)
TRAVELLERS = (
    "nom_gare;code_uic_complet;code_postal;total_voyageurs_2024;"
    "total_voyageurs_non_voyageurs_2024;totalvoyageurs2017;total_voyageurs_2015",
    "Lyon Part Dieu;87723197;69003;42;50;35;32",
    "Paris Gare de Lyon;87686006;75012;100;150;90;",
    # Closed since: only its postal code says where it was.
    "Laon;87296012;2000;0;0;7;8",
    "Monaco;87756403;98000;9;9;9;9",
)


@pytest.fixture
def travellers(tmp_path):
    path = tmp_path / "file.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("stations.csv", "\n".join(STATIONS).encode("utf-8-sig"))
        archive.writestr("travellers.csv", "\n".join(TRAVELLERS).encode("utf-8-sig"))
    return path


def test_the_travellers_are_added_up_by_department_and_region(travellers):
    figures, aside = summary(sncf.TRAVELLERS_BY_DIVISION.read(travellers))
    of_2015 = {key: value for key, value in figures.items() if key[1] == "2015-01-01"}
    # Rhône-Alpes and Picardie, then the regions that replaced them.
    assert of_2015 == {
        ("69", "2015-01-01"): "32", ("82", "2015-01-01"): "32",
        ("02", "2015-01-01"): "8", ("22", "2015-01-01"): "8",
    }  # fmt: skip
    assert figures["84", "2017-01-01"] == "35"
    assert figures["32", "2017-01-01"] == "7"
    assert figures["11", "2024-01-01"] == "100"
    assert aside == ["87756403"]


def test_a_station_without_travellers_has_no_figure(travellers):
    figures, _ = summary(sncf.TRAVELLERS_BY_STATION.read(travellers))
    assert figures["87723197", "2024-01-01"] == "42"
    assert ("87296012", "2024-01-01") not in figures


@pytest.mark.django_db
def test_the_figures_of_a_station_follow_it(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    answers = {
        "gares-de-voyageurs/exports/csv": STATIONS,
        "frequentation-gares-archive/exports/csv": TRAVELLERS,
        "regularite-mensuelle-tgv-aqst/exports/csv": (
            TGV,
            "2024-05;National;PARIS LYON;MARSEILLE ST CHARLES;100;0;20",
        ),
    }

    def fake_download(url, path, sha256=""):
        (rows,) = (rows for name, rows in answers.items() if url.endswith(name))
        path.write_text("\n".join(rows), encoding="utf-8-sig")
        return sha256 or "0" * 64

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    monkeypatch.setattr("worldincontext.providers.files.download", fake_download)
    call_command("run_pipeline", "sncf-stations")
    call_command("run_pipeline", "sncf-station-passengers-each", "sncf-tgv-punctuality")

    paris = Infrastructure.objects.get(name="Paris Gare de Lyon")
    assert (paris.code, paris.category.code) == ("87686030 87686006", "large")
    found = Observation.objects.filter(series__subject__key=str(paris.record_id))
    assert {
        (one.series.indicator.code, one.valid_from_earliest.isoformat(), str(one.value.normalize()))
        for one in found
    } == {
        ("station-passengers", "2024-01-01", "1E+2"),
        ("station-passengers", "2017-01-01", "9E+1"),
        ("tgv-punctuality", "2024-05-01", "8E+1"),
    }
    assert DimensionValue.objects.get(code="marseille").name == "Marseille"

    # The progress of France has them too, even without any figure about its regions.
    call_command("demo")
    found = topics.collect(World("demo", today=date(2024, 6, 1)))
    entries = {(one.topic, one.source): one for one in found}
    tgv = entries["indicator:tgv-punctuality", "sncf-tgv-punctuality"]
    assert (tgv.level, tgv.items) == ("country", 1)
    assert (tgv.first_day, tgv.last_day) == (date(2024, 5, 1), date(2024, 5, 31))


@pytest.mark.django_db
def test_the_choices_of_an_administrator_are_kept():
    pipelines.TER_PUNCTUALITY.show()
    display = IndicatorDisplay.objects.get(indicator__code="ter-punctuality")
    assert (display.unit.code, display.keeps_last) == ("percent", False)
    IndicatorDisplay.objects.update(limits="50")
    pipelines.TER_PUNCTUALITY.show()
    assert IndicatorDisplay.objects.get(indicator__code="ter-punctuality").limits == "50"
