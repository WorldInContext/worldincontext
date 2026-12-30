"""Public money, from small files with the form of the real ones: no test uses the network."""

import json
from decimal import Decimal

import pytest
from data_bridge import Rejection
from django.core.management import CommandError, call_command
from django.utils import timezone
from django_data_bridge.models import Issue, PipelineState
from django_data_coverage.ranking import SourceRanking
from django_indicators.models import DimensionValue, IndicatorDisplay, Observation
from test_division_population import add_code, archive  # noqa: F401 - a fixture
from test_population import countries  # noqa: F401 - fixture

from worldincontext.providers import dgfip
from worldincontext.providers.dgfip import DgfipCommunesDebtProvider, DgfipDivisionsCostsProvider
from worldincontext.providers.eurostat import EurostatSpendingProvider, EurostatTaxesProvider
from worldincontext.providers.imf import (
    ImfDebtProvider,
    ImfSpendingHistoryProvider,
    ImfSpendingProvider,
)

HEADER = (
    "DATAFLOW,LAST UPDATE,freq,unit,sector,{},{}geo,TIME_PERIOD,OBS_VALUE,OBS_FLAG,CONF_STATUS\n"
)
ROW = "ESTAT:X(1.0),21/10/26 23:00:00,A,PC_GDP,S13,{},{}{},{},{},{},\n"


def eurostat(column, *rows, other=""):
    """``rows`` are category, area, year, value and flag."""
    text = HEADER.format(column, "na_item," if other else "")
    for category, *rest in rows:
        text += ROW.format(category, f"{other}," if other else "", *rest)
    return text


@pytest.fixture
def answers(tmp_path, settings, monkeypatch):
    settings.MEDIA_ROOT = tmp_path / "media"
    texts, asked = {}, []

    def fake_download(url, path, sha256=""):
        asked.append(url)
        text = next(text for name, text in texts.items() if name in url)
        path.write_text(text)
        return f"{hash(text):x}".strip("-").zfill(64)

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    texts["asked"] = asked
    return texts


def test_the_spending_has_a_total_and_its_functions(answers, countries):  # noqa: F811
    answers["gov_10a_exp"] = eurostat(
        "cofog99",
        ("TOTAL", "FR", 2023, "56.9", "p"),
        ("GF07", "FR", 2023, "8.8", "p"),
        ("GF10", "FR", 2023, "23.3", ""),
        ("GF10", "DE", 2023, "", "m"),
        ("TOTAL", "EU27_2020", 2023, "49.0", ""),
        ("GF07", "FR", 2022, "8.9", "?"),
        ("TOTAL", "XX", 2022, "8.9", ""),
        other="TE",
    )
    call_command("run_pipeline", "eurostat-public-spending")
    found = Observation.objects.order_by("-value").values_list(
        "series__dimensions", "value", "status", "series__subject__key", "series__unit__code"
    )
    france, unit = str(countries["FRA"].pk), "percent-of-gdp"
    assert list(found) == [
        ({}, Decimal("56.9"), "provisional", france, unit),
        (
            {"public-function": "social-protection"},
            Decimal("23.3"),
            "reported",
            france,
            unit,
        ),
        ({"public-function": "health"}, Decimal("8.8"), "provisional", france, unit),
    ]
    # Not a missing figure, nor a group: something that the import does not know.
    assert set(Issue.objects.values_list("key", flat=True)) == {"FR/2022/GF07", "XX/2022/TOTAL"}
    assert IndicatorDisplay.objects.get(indicator__code="public-spending").is_published


def test_the_taxes_are_asked_for_with_their_categories(answers, countries):  # noqa: F811
    total = "D2_D5_D91_D61_M_D995"
    answers["gov_10a_taxag"] = eurostat(
        "na_item", (total, "DE", 2023, "40.3", ""), ("D211", "DE", 2023, "6.9", "b")
    )
    call_command("run_pipeline", "eurostat-taxes")
    values = dict(Observation.objects.values_list("series__dimensions__tax", "value"))
    assert values == {None: Decimal("40.3"), "vat": Decimal("6.9")}
    (url,) = answers["asked"]
    assert f"A.PC_GDP.S13_S212.{total}+D211+" in url


def test_an_answer_that_is_not_a_table_changes_nothing(answers, countries):  # noqa: F811
    answers["gov_10a_exp"] = "<?xml version='1.0'?><status>SUBMITTED</status>"
    with pytest.raises(CommandError):
        call_command("run_pipeline", "eurostat-public-spending")
    assert not Observation.objects.exists()


@pytest.mark.parametrize(
    "provider", [EurostatSpendingProvider, EurostatTaxesProvider, DgfipDivisionsCostsProvider]
)
def test_every_category_has_a_name(provider, db):
    from worldincontext.economy.finances.pipelines import LOCAL_COSTS, SPENDING, TAXES

    for amount in (SPENDING, TAXES, LOCAL_COSTS):
        amount.show()
    named = DimensionValue.objects.filter(dimension__code=provider.dimension)
    given = getattr(provider, "categories", None) or {
        column: code for parts in provider.parts.values() for column, code in parts.items()
    }
    assert set(named.values_list("code", flat=True)) == set(given.values())


def fake_archive(monkeypatch, provider, files):
    def fetch(self, dataset, path, **query):
        archive(path, files)
        return "0" * 64

    monkeypatch.setattr(provider, "fetch", fetch)


def imf(series, source, values):
    return {
        "figures.json": json.dumps({"values": {series: values}}),
        "series.json": json.dumps(
            {"indicators": {series: {"source": source, "last-modified": "2026-10-08 14:43:40"}}}
        ),
        "countries.json": json.dumps(
            {"countries": {code: {"label": code} for code in ("FRA", "DEU", "WBG")}}
        ),
    }


def test_the_last_years_of_the_imf_are_not_final(tmp_path):
    content = imf(
        "GGXWDG_NGDP",
        "World Economic Outlook (October 2026)",
        {
            "FRA": {"2022": "?", "2023": None, "2024": 112.618, "2025": 115.5, "2026": 118},
            "WBG": {"2024": 50.3},
            "EURO": {"2024": 87.1},
        },
    )
    records = list(ImfDebtProvider().read(archive(tmp_path / "x", content)))
    assert isinstance(records.pop(0), Rejection)
    assert [(r.country, str(r.value), r.status) for r in records] == [
        ("FRA", "112.62", "reported"),
        ("FRA", "115.50", "provisional"),
        ("FRA", "118.00", "forecast"),
        ("PSE", "50.30", "reported"),
    ]


def test_eurostat_comes_before_the_imf_and_its_history(
    answers,
    countries,  # noqa: F811
    monkeypatch,
):
    answers["gov_10a_exp"] = eurostat("cofog99", ("TOTAL", "FR", 2023, "56.9", ""), other="TE")
    monitor = imf("G_X_G01_GDP_PT", "Fiscal Monitor (October 2026)", {"FRA": {"2023": 57.1}})
    fake_archive(monkeypatch, ImfSpendingProvider, monitor)
    past = imf(
        "exp", "Public Finances in Modern History Database (Dec 2025)", {"FRA": {"1900": 14}}
    )
    fake_archive(monkeypatch, ImfSpendingHistoryProvider, past)
    codes = ["imf-public-spending-history", "imf-public-spending", "eurostat-public-spending"]
    call_command("run_pipeline", *codes)
    france = str(countries["FRA"].pk)
    ranked = SourceRanking("public-spending", "territory").rank(france, codes)
    assert [source.code for source in ranked] == codes[::-1]


def rows(kind, *lines):
    return "\ufeff" + "\n".join([kind, *lines])


def test_each_account_goes_to_the_authority_that_holds_it(tmp_path):
    costs = "exer;dep;lbudg;ftcf;fchp;face;faid;ffsh;fsub;fchf"
    files = {
        "departements-2017.csv": rows(
            costs,
            "2017;02A;DEP CORSE-DU-SUD;1000.5;200;50;300;0.0;;10",
            "2018;02A;CTU COLLECTIVITE DE CORSE;3000;;;;;;",
            "2020;067;DEP BAS RHIN;900;;;;;;",
            "2021;067;COLLECTIVITE EUROPEENNE D'ALSACE;950;;;;;;",
            "2015;102;DEP GUYANE;1500;;;;;;",
            "2016;102;CTG COLLECTIVITE TERRITORIALE GUYANE;2500;;;;;;",
        ),
        "regions-2008.csv": rows(
            "exer;reg;lbudg;ftcf;fchp;face;fcop;fsub;fchf", "2008;103;REG MARTINIQUE;400;;;;90;x"
        ),
    }
    *records, rejected = DgfipDivisionsCostsProvider().read(archive(tmp_path / "x", files))
    totals = {(r.scheme, r.country): int(r.value) for r in records if not r.dimensions}
    assert totals == {
        ("insee-departement", "2A"): 1000,
        ("insee-region", "94"): 3000,
        ("insee-departement", "67"): 900,
        ("insee-collectivite", "6AE"): 950,
        # Since 2016, one authority is both.
        ("insee-departement", "973"): 2500,
        ("insee-region", "03"): 2500,
        ("insee-region", "02"): 400,
    }
    # Neither what is empty nor what is nil.
    parts = {
        r.dimensions[0][1]: int(r.value) for r in records if r.country == "2A" and r.dimensions
    }
    assert parts == {"staff": 200, "purchases": 50, "social-aid": 300, "interest": 10}
    assert rejected.key == "insee-region/02/2008/interest"


def test_the_debt_of_a_municipality(
    add_code,  # noqa: F811
    monkeypatch,
    settings,
    tmp_path,
):
    settings.MEDIA_ROOT = tmp_path / "media"
    PipelineState.objects.update_or_create(
        code="ign-france-communes", defaults={"name": "x", "published_at": timezone.now()}
    )
    places = [add_code("insee-commune", code, "1943-01-01") for code in ("01001", "2A004", "97411")]
    debts = rows(
        "an;dep;icom;inom;fdette",
        "2024;001;001;ABERGEMENT;1503.32",
        "2024;02A;004;AJACCIO;900",
        "2024;104;411;SAINT-DENIS;800",
        "2024;001;999;NOWHERE;5",
        "2024;001;001;;",
        # Not Ajaccio: a number that only the source knows.
        "2011;12A;004;98741 HIVA OA;7",
    )
    fake_archive(monkeypatch, DgfipCommunesDebtProvider, {"communes-2023.csv": debts})
    call_command("run_pipeline", "dgfip-communes-debt")
    found = dict(Observation.objects.values_list("series__subject__key", "value"))
    assert found == dict(
        zip([str(p.pk) for p in places], map(Decimal, ("1503.32", "900", "800")), strict=True)
    )
    keys = set(Issue.objects.values_list("key", flat=True))
    assert keys == {"insee-commune/01999/0/NOWHERE", "98741 HIVA OA/2011"}
    assert set(Observation.objects.values_list("series__unit__code", flat=True)) == {
        "euro-per-inhabitant"
    }


def test_the_new_accounts_are_found_in_the_catalogue(monkeypatch, tmp_path):
    names = [
        "comptes-individuels-des-communes-fichier-global-2008",
        "comptes-individuels-des-communes-fichier-global-2026",
        "comptes-individuels-des-groupements-a-fiscalite-propre-fichier-global-2026",
        "comptes-individuels-des-collectivites",
    ]
    listed = json.dumps({"results": [{"dataset_id": name} for name in names]})
    monkeypatch.setattr(dgfip, "download_text", lambda url: listed)
    asked = {}
    monkeypatch.setattr(dgfip, "download_all", lambda urls, path, **options: asked.update(urls))
    provider = DgfipCommunesDebtProvider()
    provider.fetch(provider.describe(), tmp_path / "x")
    ((name, url),) = asked.items()
    assert name == "communes-2026.csv"
    assert url.endswith("2026/exports/csv?delimiter=%3B&select=an%2Cdep%2Cicom%2Cinom%2Cfdette")
