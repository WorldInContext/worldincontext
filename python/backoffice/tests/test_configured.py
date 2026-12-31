"""Sources described in the admin give the same figures as those written in code."""

import json
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.urls import reverse
from django_data_bridge import get_pipelines
from django_data_bridge.engine import create_run, execute
from django_data_bridge.models import Issue, PipelineState, Snapshot
from django_data_coverage.models import CoverageRecord, SourceRule
from django_data_coverage.ranking import SourceRanking
from django_indicators.models import IndicatorDefinition, IndicatorDisplay, Observation
from django_providerkit.sources import ApiSource
from providerkit.api import ApiError, UnreachableApi
from providerkit.api.client import Answer, Client
from test_population import countries, insee, world_bank  # noqa: F401 - a fixture

from worldincontext import configured
from worldincontext.configured.catalogue import get_descriptions
from worldincontext.configured.models import FigureSource
from worldincontext.gaps.pipelines import _expected

EXAMPLES = Path(configured.__file__).parent / "examples"
CHANGE = "admin:django_providerkit_apisource_change"


@pytest.fixture
def answers(tmp_path, settings, monkeypatch):
    """The same small answers for the coded and the configured sources."""
    settings.MEDIA_ROOT = tmp_path / "media"
    texts = {
        "insee": insee([(2020, 67441850, "A"), (2026, 69081996, "P"), (1981, "NaN", "O")]),
        "worldbank": world_bank(
            ("FRA", "2020", 67601110), ("DEU", "2020", 83160871), ("DEU", "2021", None),
            ("AFE", "2020", 5), ("", "2020", 7),
        ),
    }  # fmt: skip

    def text(url):
        return texts["insee" if "insee" in url else "worldbank"]

    def fake_download(url, path, sha256=""):
        path.write_text(text(url))
        return f"{hash(text(url)):x}".strip("-").zfill(64)

    def fake_get(client, url, params=None):
        # The real answer of Insee has one more level, which the coded source does not look at.
        content = text(url).replace("<m:Data xmlns:m='x'>", "<Whole><DataSet>")
        content = content.replace("</m:Data>", "</DataSet></Whole>")
        return Answer(200, content.encode(), url)

    monkeypatch.setattr("data_bridge.provider.download", fake_download)
    monkeypatch.setattr(Client, "get", fake_get)
    return texts


def description(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text())


def run(code):
    done = execute(create_run(code))
    assert done.status == "succeeded", done.error
    return done


def figures(code):
    return set(
        Observation.objects.current()
        .filter(series__source__code=code)
        .values_list(
            "series__subject__key", "series__indicator__code", "series__unit__code",
            "series__population", "valid_from_earliest", "valid_to_latest", "value", "status",
            "published_on",
        )
    )  # fmt: skip


@pytest.mark.parametrize("name", ["insee-population", "world-bank-population"])
def test_a_description_replaces_the_code(answers, countries, name):  # noqa: F811
    FigureSource.load(description(name), activate=True)
    coded, described = run(name), run(f"{name}-configured")
    assert figures(name) == figures(f"{name}-configured") != set()
    counted = ("created", "set_aside")
    assert [getattr(coded, n) for n in counted] == [getattr(described, n) for n in counted]
    assert run(f"{name}-configured").unchanged == described.created


def test_it_is_ranked_and_published_like_the_others(answers, countries):  # noqa: F811
    for name in ("insee-population", "world-bank-population"):
        FigureSource.load(description(name), activate=True)
        run(f"{name}-configured")
    both = ["world-bank-population-configured", "insee-population-configured"]
    ranked = SourceRanking("population", "territory").rank(str(countries["FRA"].pk), both)
    assert [(s.code, s.role, s.is_official) for s in ranked] == [
        (both[1], "reference", True),
        (both[0], "validation", False),
    ]
    assert CoverageRecord.objects.filter(dataset__code=both[0]).count() == 2
    assert SourceRule.objects.get(dataset__code=both[1]).subject_key == str(countries["FRA"].pk)
    kept = Snapshot.objects.get(provider=both[1])
    assert kept.license.startswith("Réutilisation libre")


def test_another_mapping_revises_the_figures(answers, countries):  # noqa: F811
    code = "world-bank-population-configured"
    source = FigureSource.load(description("world-bank-population"), activate=True)
    first = get_pipelines()[code].provider.describe().version
    run(code)
    source.api.fields.filter(name="value").update(multiplier="1000")
    assert get_pipelines()[code].provider.describe().version != first
    assert run(code).updated == 2


def test_records_that_cannot_be_used_say_why(answers, countries):  # noqa: F811
    data = description("world-bank-population")
    data["config"]["rules"] = [{"path": "countryiso3code", "test": "filled"}]
    FigureSource.load(data, activate=True)
    run(data["name"])
    reasons = dict(Issue.objects.values_list("key", "reason"))
    people = data["config"]["fields"]["population"]["constant"]
    assert reasons.pop(f"DEU/2021/{people}") == "value: no value at 'value'."
    assert list(reasons) == ["country/AFE"]
    data["config"]["fields"]["value"]["multiplier"] = "1.0000000000001"
    FigureSource.load(data, activate=True)
    assert "round the field" in execute(create_run(data["name"])).error
    data["config"]["fields"]["value"]["decimals"] = 0
    FigureSource.load(data, activate=True)
    run(data["name"])
    data["config"]["fields"]["period"] = {"path": "country.value"}
    FigureSource.load(data, activate=True)
    wrong = execute(create_run(data["name"]))
    assert wrong.status == "failed"
    assert "TooManyWithdrawals" in wrong.error
    # The last good figures stay.
    assert len(figures(data["name"])) == 2


def test_only_active_sources_are_imports(answers, countries):  # noqa: F811
    source = FigureSource.load(description("insee-population"))
    code = source.api.code
    assert code not in get_pipelines()
    assert not PipelineState.objects.filter(code=code).exists()
    source.is_active = True
    source.save()
    assert code in get_pipelines()
    assert PipelineState.objects.filter(code=code).exists()


def test_a_source_cannot_take_the_place_of_the_code(answers, countries):  # noqa: F811
    data = description("insee-population") | {"name": "insee-population"}
    with pytest.raises(ValidationError, match="already called insee-population"):
        FigureSource.load(data)
    assert not ApiSource.objects.exists()


def test_an_api_that_does_not_answer_is_replaced_by_the_last_copy(
    answers,
    countries,  # noqa: F811
    monkeypatch,
):
    code = "world-bank-population-configured"
    source = FigureSource.load(description("world-bank-population"), activate=True)
    first = run(code)
    # Something else changed, so that the source is asked again.
    PipelineState.objects.filter(code=code).update(published_at=None)
    monkeypatch.setattr(Client, "get", _refuse(UnreachableApi("HTTP 503")))
    replaced = run(code)
    assert (replaced.snapshot, replaced.source_error) == (first.snapshot, "HTTP 503")
    monkeypatch.setattr(Client, "get", _refuse(ApiError("HTTP 401")))
    PipelineState.objects.filter(code=code).update(published_at=None)
    assert "401" in execute(create_run(source.api.code)).error


def _refuse(error):
    def get(client, url, params=None):
        raise error

    return get


def test_the_site_works_without_the_table(db, monkeypatch):
    monkeypatch.setattr(FigureSource._meta, "db_table", "missing")
    assert "insee-population" in get_pipelines()


def test_one_page_describes_tries_and_exports(client, answers, countries):  # noqa: F811
    client.force_login(get_user_model().objects.create_superuser("root"))
    data = description("world-bank-population")
    load = reverse("admin:django_providerkit_apisource_load_view")
    assert client.post(load, {"description": json.dumps(data)}).status_code == 302
    api = ApiSource.objects.get()
    page = client.get(reverse(CHANGE, args=[api.pk])).text
    assert "countryiso3code" in page and "Population résidente" in page

    trial = client.get(reverse("admin:django_providerkit_apisource_try_view", args=[api.pk]))
    assert "[2020-01-01, 2021-01-01)" in trial.text
    assert "0 territories have the code AFE" in trial.text
    assert not Observation.objects.exists()

    exported = client.get(
        reverse("admin:django_providerkit_apisource_export_view", args=[api.pk])
    ).json()
    assert exported["figures"].pop("display")["is_published"]
    assert exported["figures"] == data["figures"] | {"is_expected_everywhere": True}


def test_another_indicator_has_its_own_days_and_gaps(answers, countries):  # noqa: F811
    data = description("world-bank-population") | {"name": "life"}
    data["figures"] |= {
        "indicator": {"code": "life-expectancy", "name": "Espérance de vie"},
        "unit": {"code": "year", "name": "ans"},
    }
    FigureSource.load(description("insee-population"), activate=True)
    FigureSource.load(data, activate=True)
    run("insee-population-configured")
    run("life")

    records = CoverageRecord.objects.filter(dataset__code="life")
    assert set(records.values_list("domain", flat=True)) == {"life-expectancy"}
    assert SourceRule.objects.get(dataset__code="life").domain == "life-expectancy"
    assert {domain for domain, *_ in _expected()} == {"life-expectancy", "population"}

    # An administrator publishes it. Population already is.
    display = IndicatorDisplay.objects.get(indicator__code="life-expectancy")
    assert (display.is_published, display.unit.name) == (False, "ans")
    assert display.limits == "83000000"
    assert IndicatorDisplay.objects.get(is_published=True).indicator.code == "population"


def test_a_description_chooses_how_an_indicator_is_first_shown(answers, countries):  # noqa: F811
    data = description("world-bank-population") | {"name": "life"}
    data["figures"] |= {
        "indicator": {"code": "life", "name": "Espérance de vie", "definition": "En années."},
        "unit": {"code": "year", "name": "années", "symbol": "ans"},
        "display": {"is_published": True, "theme": "Santé", "position": 3, "limits": "50 60.5"},
        "is_expected_everywhere": False,
    }
    source = FigureSource.load(data, activate=True)
    display = IndicatorDisplay.objects.get(indicator__code="life")
    assert (display.is_published, display.theme, display.position) == (True, "Santé", 3)
    assert (display.scale, display.limits, display.unit.symbol) == ("manual", "50 60.5", "ans")
    assert display.indicator.definition == "En années."
    exported = source.export()
    assert exported["indicator"] == data["figures"]["indicator"]
    assert exported["display"].items() >= data["figures"]["display"].items()

    # What an administrator chose stays, and countries without a figure are not a gap.
    display.theme = "Autre"
    display.save()
    FigureSource.load(data, activate=True)
    run("life")
    display.refresh_from_db()
    assert (display.theme, display.limits) == ("Autre", "50 60.5")
    assert "life" not in {domain for domain, *_ in _expected()}

    for wrong in ({"colour": "#000000"}, "red", {"limits": "3 2"}):
        data["figures"]["indicator"] = {"code": "other", "name": "Other"}
        data["figures"]["display"] = wrong
        with pytest.raises(ValidationError):
            FigureSource.load(data)
    assert not IndicatorDefinition.objects.filter(code="other").exists()


def test_the_groups_of_the_oecd_are_not_countries(answers, countries):  # noqa: F811
    rows = [("FRA", "61.9"), ("DEU", ""), ("OECD_REP", "64.7"), ("EU27", "63.6"), ("EU28", "63")]
    answers["worldbank"] = "REF_AREA,TIME_PERIOD,OBS_VALUE\n" + "".join(
        f"{area},2024,{value}\n" for area, value in rows
    )
    data = get_descriptions()["oecd-labour-market-exit-age-men"]
    assert data["config"]["url"].endswith("/.A.ELMEA.Y.M.._Z")
    FigureSource.load(data, activate=True)
    done = run(data["name"])
    assert (done.created, done.set_aside) == (1, 0)
    assert {(str(figure[6].normalize()), figure[7]) for figure in figures(data["name"])} == {
        ("61.9", "estimated")
    }


def test_the_catalogue_is_added_once(db, capsys):
    descriptions = get_descriptions()
    call_command("add_catalogue")
    assert FigureSource.objects.filter(is_active=True).count() == len(descriptions)
    displays = IndicatorDisplay.objects.exclude(indicator__code="population")
    # Every indicator is its own, explained and with a theme.
    assert displays.count() == len(descriptions)
    assert not displays.filter(theme="").exists()
    assert not displays.filter(indicator__definition="").exists()
    assert {data["name"] for data in descriptions.values()} <= set(get_pipelines())

    source = ApiSource.objects.get(code="world-bank-literacy")
    source.url = "https://example.org/moved"
    source.save()
    call_command("add_catalogue")
    source.refresh_from_db()
    assert source.url == "https://example.org/moved"
    assert f"0 sources added, {len(descriptions)} kept." in capsys.readouterr().out
    call_command("add_catalogue", replace=["world-bank-literacy"])
    source.refresh_from_db()
    assert source.url.endswith("SE.ADT.LITR.ZS")
    with pytest.raises(CommandError, match="Not in the catalogue: x"):
        call_command("add_catalogue", replace=["x"])
