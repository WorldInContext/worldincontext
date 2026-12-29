"""Flags and coats of arms, from answers with the form of the real ones."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from data_bridge import DownloadError
from django.core.management import call_command
from django_data_bridge.models import Issue
from django_data_coverage.models import CoverageRecord
from django_geography_core.models import (
    CodeScheme,
    EmblemImage,
    Territory,
    TerritoryCode,
    TerritoryEmblem,
)
from django_temporal_core import PartialDate, TemporalRange

from worldincontext.providers.commons_images import CommonsImagesProvider, _about, _text
from worldincontext.providers.wikidata_emblems import WikidataEmblemsProvider

FILE = "http://commons.wikimedia.org/wiki/Special:FilePath/"
RANK = "http://wikiba.se/ontology#"
OPEN = PartialDate.open()


def said(place, file, start=None, end=None, *, rank="Normal", code=None):
    """One row of the answer. Dates are a day and its precision."""
    row = {
        "place": place,
        "s": f"statement/{place}-{file}-{start}",
        "file": FILE + file.replace(" ", "%20"),
        "rank": f"{RANK}{rank}Rank",
    }
    if start:
        row |= {"start": f"{start[0]}T00:00:00Z", "startPrecision": start[1]}
    if end:
        row |= {"end": f"{end[0]}T00:00:00Z", "endPrecision": end[1], "anyEnd": "x"}
    return row | ({"code": code} if code else {})


FLAGS = [
    said("Q142", "Flag of France.svg", ("2020-07-13", "11"), rank="Preferred"),
    said("Q142", "Flag of France (1976–2020).svg", ("1974-05-27", "11"), ("2020-07-13", "11")),
    said("Q142", "Flag of France.svg", ("1830-07-27", "11"), ("1958-10-04", "11")),
    # Neither dates nor preference: a former one.
    said("Q142", "Some old flag.svg"),
    said("Q142", "Banner.svg", ("1301-01-01", "7")),
    said("Q974", "Flag of Congo.svg"),
    said("Q6500954", "Flag of Zaire.svg"),
]
DEPARTMENTS = [
    said("Q12549", "Drapeau non-officiel Ille-et-Vilaine.svg", code="35"),
    said("Q12820", "Flag of Yvelines.svg", code="78"),
    said("Q99", "Nowhere.svg", code="99"),
]
ARMS = [said("Q12820", "Blason 78.svg", code="78")]
COUNTRIES = [
    said("Q219060", "Flag of Palestine.svg", code="PSE"),
    said("Q142", "Another flag of France.svg", code="FRA"),
]
TOWNS = [said("Q90", "Flag of a town.svg", code="35001")]


@pytest.fixture
def places(world_loaded):
    schemes = {
        key: CodeScheme.objects.create(key=key, name=key)
        for key in ("wikidata", "insee-departement", "insee-commune", "iso-3166-1-alpha-3")
    }

    def add(label, *codes):
        territory = Territory.objects.create(label=label)
        for scheme, code, start, end in codes:
            TerritoryCode.objects.create(
                territory=territory,
                scheme=schemes[scheme],
                code=code,
                valid=TemporalRange(start, end),
                source="test",
            )
        return territory

    change, back = date(1971, 10, 27), date(1997, 5, 17)
    return SimpleNamespace(
        france=add(
            "France",
            ("wikidata", "Q142", date(1000, 1, 1), OPEN),
            ("iso-3166-1-alpha-3", "FRA", date(1974, 1, 1), OPEN),
        ),
        palestine=add(
            "Palestine",
            ("wikidata", "Q23792", date(2025, 1, 1), OPEN),
            ("iso-3166-1-alpha-3", "PSE", date(2025, 1, 1), OPEN),
        ),
        congo=add(
            "Congo",
            ("wikidata", "Q974", date(1960, 6, 30), change),
            ("wikidata", "Q6500954", change, back),
            ("wikidata", "Q974", back, OPEN),
        ),
        ille=add("Ille-et-Vilaine", ("insee-departement", "35", date(1943, 1, 1), OPEN)),
        oise=add("Seine-et-Oise", ("insee-departement", "78", date(1943, 1, 1), date(1968, 1, 1))),
        yvelines=add("Yvelines", ("insee-departement", "78", date(1968, 1, 1), OPEN)),
        town=add("Commune", ("insee-commune", "35001", date(1943, 1, 1), OPEN)),
    )


class Commons:
    """What Wikimedia Commons answers, and what was asked."""

    def __init__(self):
        self.downloads, self.gone, self.licenses, self.version = [], set(), {}, "1"
        self.is_refusing = False

    def describe(self, provider, session, files):
        return {file: {} if file in self.gone else self.about(file) for file in files}

    def about(self, file):
        license_name = self.licenses.get(file, "CC BY-SA 3.0")
        return _about(
            {
                "url": file,
                "thumburl": f"https://thumb/{file}",
                "sha1": f"{file}-{self.version}",
                "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{file}",
                "extmetadata": {
                    "LicenseShortName": {"value": license_name},
                    "License": {"value": license_name.lower().replace(" ", "-")},
                    "Artist": {"value": '<a href="//x">Ann &amp; Bob</a>'},
                    "Restrictions": {"value": "insignia"},
                },
            }
        )

    def download(self, provider, session, url):
        if self.is_refusing:
            raise DownloadError("Rate limit reached.")
        self.downloads.append(url)
        return "image/png", url.encode()


@pytest.fixture
def commons(monkeypatch, tmp_path, settings):
    settings.MEDIA_ROOT = tmp_path

    def ask(self, session, query):
        if "wdt:P374 " in query:
            assert "p:P41 " in query  # Never the arms of the towns.
            return TOWNS
        if "wdt:P298 " in query:
            return COUNTRIES if "p:P41 " in query else []
        is_flag = "p:P41 " in query
        if "wdt:P2586 " in query:
            return DEPARTMENTS if is_flag else ARMS
        return FLAGS if is_flag else []

    monkeypatch.setattr(WikidataEmblemsProvider, "_ask", ask)
    commons = Commons()
    monkeypatch.setattr(CommonsImagesProvider, "_describe", lambda *args: commons.describe(*args))
    monkeypatch.setattr(CommonsImagesProvider, "_download", lambda *args: commons.download(*args))
    return commons


def emblems_of(territory, kind="flag"):
    found = TerritoryEmblem.objects.current().filter(territory=territory, kind=kind)
    return sorted((emblem.image, str(emblem.valid)) for emblem in found)


def test_emblems_have_the_dates_of_their_source(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    assert emblems_of(places.france) == [
        ("Flag of France (1976–2020).svg", "[1974-05-27, 2020-07-13)"),
        ("Flag of France.svg", "[1830-07-27, 1958-10-04)"),
        ("Flag of France.svg", "[2020-07-13, ..)"),
    ]
    issues = Issue.objects.filter(run__pipeline__code="wikidata-emblems")
    assert "too imprecise" in issues.get().reason


def test_the_code_of_a_country_replaces_an_item_without_a_flag(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    assert emblems_of(places.palestine) == [("Flag of Palestine.svg", "[?, ..)")]
    assert "Another flag of France.svg" not in dict(emblems_of(places.france))


def test_a_state_does_not_lend_its_flag_to_the_former_holder_of_its_item(places, commons):
    former = Territory.objects.create(label="Former state")
    TerritoryCode.objects.create(
        territory=former,
        scheme=CodeScheme.objects.get(key="wikidata"),
        code="Q142",
        valid=TemporalRange(date(900, 1, 1), date(1000, 1, 1)),
        source="test",
    )
    call_command("run_pipeline", "wikidata-emblems")
    assert emblems_of(former) == []


def test_the_flag_of_a_regime_stops_with_it(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    assert emblems_of(places.congo) == [
        ("Flag of Congo.svg", "[?, ..)"),
        ("Flag of Zaire.svg", "[1971-10-27, 1997-05-17)"),
    ]


def test_a_code_leads_to_its_present_holder(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    assert emblems_of(places.oise) == []
    assert emblems_of(places.yvelines) == [("Flag of Yvelines.svg", "[?, ..)")]
    assert emblems_of(places.yvelines, "coat-of-arms") == [("Blason 78.svg", "[?, ..)")]
    assert emblems_of(places.town) == [("Flag of a town.svg", "[?, ..)")]
    unofficial = TerritoryEmblem.objects.filter(is_unofficial=True)
    assert [emblem.territory for emblem in unofficial] == [places.ille]


def test_images_come_with_their_credit(places, commons):
    commons.licenses["Flag of Zaire.svg"] = "CC BY-NC 4.0"
    commons.gone.add("Flag of Congo.svg")
    call_command("run_pipeline", "wikidata-emblems")  # The images follow.
    image = EmblemImage.objects.get(key="Flag of France.svg")
    assert (image.author, image.license) == ("Ann & Bob", "CC BY-SA 3.0")
    assert (image.media_type, bytes(image.content)) == (
        "image/png",
        b"https://thumb/Flag of France.svg",
    )
    assert not EmblemImage.objects.filter(key__in=["Flag of Zaire.svg", "Flag of Congo.svg"])
    # Flags first, and the coat of arms last.
    assert commons.downloads[-1] == "https://thumb/Blason 78.svg"


def test_a_flag_with_dates_opens_the_profile(places, commons):
    commons.gone.add("Flag of Zaire.svg")
    call_command("run_pipeline", "wikidata-emblems")
    records = CoverageRecord.objects.filter(domain="emblems")
    days = sorted(
        (record.valid_from, record.valid_to)
        for record in records.filter(subject_key=str(places.france.pk))
    )
    assert days == [(date(1830, 7, 27), date(1958, 10, 4)), (date(1974, 5, 27), None)]
    # Not when it has no image, nor when it has no dates.
    others = [str(places.congo.pk), str(places.yvelines.pk)]
    assert not records.filter(subject_key__in=others).exists()


def test_only_new_images_are_downloaded(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    count = len(commons.downloads)
    call_command("run_pipeline", "commons-emblem-images")
    assert len(commons.downloads) == count == EmblemImage.objects.count()

    commons.version = "2"
    call_command("run_pipeline", "commons-emblem-images")
    assert len(commons.downloads) == 2 * count


def test_an_image_that_loses_its_licence_is_deleted(places, commons):
    call_command("run_pipeline", "wikidata-emblems")
    commons.licenses["Flag of France.svg"] = ""
    call_command("run_pipeline", "commons-emblem-images", "--allow-withdrawals")
    assert not EmblemImage.objects.filter(key="Flag of France.svg").exists()
    assert len(emblems_of(places.france)) == 3


@pytest.mark.parametrize("reason", ["refused", "late"])
def test_an_interrupted_run_keeps_what_is_there(places, commons, monkeypatch, reason):
    call_command("run_pipeline", "wikidata-emblems")
    count = EmblemImage.objects.count()
    EmblemImage.objects.filter(key="Blason 78.svg").delete()
    commons.version = "2"
    if reason == "late":
        monkeypatch.setattr(CommonsImagesProvider, "budget", timedelta(seconds=-1))
    else:
        commons.is_refusing = True
    call_command("run_pipeline", "commons-emblem-images")
    assert EmblemImage.objects.count() == count - 1
    assert "next run" in Issue.objects.filter(key="Flag of France.svg").get().reason


def test_the_text_of_a_credit_is_what_a_reader_sees():
    markup = '<b>Jo</b><div style="display: none;">label QS:x</div>&nbsp;<i>Doe</i>, painter\n'
    assert _text(markup) == "Jo Doe, painter"
