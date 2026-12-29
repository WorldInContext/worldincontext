"""The economy, from a small file with the form of the real one: no test uses the network."""

from datetime import date
from decimal import Decimal

from django.core.management import call_command
from django_data_coverage.models import CoverageRecord
from django_indicators.models import IndicatorDisplay, Observation
from test_population import countries, files, world_bank  # noqa: F401 - fixtures


def test_the_gdp_is_published_in_whole_dollars(files, countries):  # noqa: F811
    files["worldbank"] = world_bank(
        ("FRA", "2020", 2647926055103.29), ("DEU", "2020", None), ("AFE", "2020", 5)
    )
    call_command("run_pipeline", "world-bank-gdp")
    figure = Observation.objects.select_related("series__unit", "series__subject").get()
    assert (figure.value, figure.status) == (Decimal(2647926055103), "reported")
    assert figure.series.unit.code == "current-us-dollar"
    assert figure.series.subject.key == str(countries["FRA"].pk)
    covered = CoverageRecord.objects.get()
    assert (covered.domain, covered.valid_from) == ("gdp", date(2020, 1, 1))

    # What an administrator chose stays.
    display = IndicatorDisplay.objects.get(indicator__code="gdp")
    assert (display.is_published, display.keeps_last) == (True, True)
    display.is_published = False
    display.save()
    call_command("run_pipeline", "world-bank-gdp")
    display.refresh_from_db()
    assert not display.is_published
