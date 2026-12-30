"""Public money, from small files with the form of the real ones: no test uses the network."""

from decimal import Decimal

import pytest
from django.core.management import CommandError, call_command
from django_data_bridge.models import Issue
from django_indicators.models import DimensionValue, IndicatorDisplay, Observation
from test_population import countries  # noqa: F401 - fixture

from worldincontext.providers.eurostat import EurostatSpendingProvider, EurostatTaxesProvider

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


@pytest.mark.parametrize("provider", [EurostatSpendingProvider, EurostatTaxesProvider])
def test_every_category_has_a_name(provider, db):
    from worldincontext.finances.pipelines import SPENDING, TAXES

    for breakdown in (SPENDING, TAXES):
        breakdown.show()
    named = DimensionValue.objects.filter(dimension__code=provider.dimension)
    assert set(named.values_list("code", flat=True)) == set(provider.categories.values())
