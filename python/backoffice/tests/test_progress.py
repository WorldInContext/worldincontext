"""What is known of each country is added up after every import, from what is recorded."""

from datetime import date
from importlib.util import find_spec

import pytest
from django.core.management import call_command
from django_data_bridge.engine import create_batch, execute, next_run
from django_data_bridge.models import PipelineState, RecordedFact
from django_data_bridge.pipelines import get_pipelines
from django_data_coverage.models import CoverageRecord, Dataset
from django_events.models import Category
from django_geography_core.models import (
    Perspective,
    RelationType,
    Territory,
    TerritoryRelation,
)
from django_indicators.models import IndicatorDefinition, IndicatorDisplay
from django_mandates.models import IdentifierScheme, PersonCode, Term
from django_parliament.models import Declaration, Vote
from django_temporal_core import PartialDate, TemporalRange

from worldincontext import themes
from worldincontext.configured.catalogue import get_descriptions
from worldincontext.culture.heritage.pipelines import WikidataHeritage
from worldincontext.geography.borders.setup import LEVELS, REFERENCE
from worldincontext.progress.collect import World
from worldincontext.progress.models import Entry, Topic, TopicSource
from worldincontext.progress.pipelines import Progress


@pytest.fixture
def world(world_loaded):
    call_command("demo")
    Perspective.objects.filter(key="demo").update(key=REFERENCE)


def run():
    batch = create_batch([Progress.code])
    done = execute(next_run(batch))
    assert done.status == "succeeded", done.error
    return done


def known(label):
    key = str(Territory.objects.get(label=label).pk)
    return {
        (entry.topic.code, entry.level): entry
        for entry in Entry.objects.filter(territory_key=key).select_related("topic", "source")
    }


def test_every_package_says_what_it_has_recorded(world):
    run()
    france = known("France")
    topics = {code for code, _ in france}
    assert {
        "indicator:population", "institutions", "government", "ballots", "laws", "elections",
        "companies", "public-works", "infrastructure:power-plants",
    } <= topics  # fmt: skip
    assert any(topic.startswith("event:") for topic in topics)
    assert any(topic.startswith("links:") for topic in topics)
    # Figures end with their period, and what is built has no end.
    assert france["indicator:population", "country"].last_day.year in (2020, 2021)
    assert france["infrastructure:power-plants", "country"].last_day is None
    # The countries of the past are not followed.
    assert known("Allemagne de l'Est") == {}
    assert Topic.objects.get(code="indicator:population").sector == "Population"


def test_what_no_import_has_filled_yet_is_there_too(world):
    indicators, kinds = IndicatorDefinition.objects.count(), Category.objects.count()
    run()
    topics = {topic.code: topic for topic in Topic.objects.all()}
    for code in ("indicator:temperature", "links:sanctions", "event:earthquake", "careers"):
        assert not topics[code].entries.exists()
    assert topics["indicator:temperature"].sector == themes.CLIMATE
    assert topics["event:earthquake"].sector == themes.HAZARDS
    # Nothing else was created to know it.
    assert IndicatorDefinition.objects.count() == indicators
    assert Category.objects.count() == kinds


def test_the_sectors_are_those_of_the_only_list_and_in_its_order(world):
    run()
    found = Topic.objects.order_by("position").values_list("sector", flat=True)
    sectors = list(dict.fromkeys(found))
    assert sectors == [sector for sector in themes.SECTORS if sector in sectors]
    # The others come with the catalogue, that an administrator adds.
    catalogue = get_descriptions().values()
    added = {source["figures"]["display"]["theme"] for source in catalogue}
    assert added | set(sectors) == set(themes.SECTORS)
    IndicatorDisplay.objects.filter(indicator__code="population").update(theme="Démographie")
    run()
    last = Topic.objects.order_by("position").last()
    assert (last.sector, last.line) == ("Démographie", themes.OTHER_LINE)


def test_every_topic_is_in_the_line_of_its_sector(world):
    codes = [line.code for line in themes.LINES]
    assert len(set(themes.SECTORS)) == len(themes.SECTORS)
    for code in codes:
        assert find_spec(f"worldincontext.{code}"), f"{code} has no package"
    Topic.objects.filter(code="laws").update(line="culture")
    run()
    assert Topic.objects.get(code="laws").line == "politics"
    assert Topic.objects.get(code="links:commerce").line == "economy"
    assert Topic.objects.get(code="links:sanctions").line == "politics"
    assert Topic.objects.get(code="links:migrations").line == "society"
    lines = list(dict.fromkeys(Topic.objects.order_by("position").values_list("line", flat=True)))
    assert lines == codes


def test_a_failed_preparation_hides_no_other_topic(world, monkeypatch):
    def fail(self):
        raise LookupError("no borders")

    monkeypatch.setattr(WikidataHeritage, "prepare", fail)
    run()
    assert Topic.objects.filter(code="indicator:temperature").exists()


def test_a_declaration_counts_for_the_country_of_the_votes(world):
    vote = Vote.objects.filter(ballot__legislature__chamber__place_kind="territory").first()
    Declaration.objects.filter(participant=vote.participant).delete()
    Declaration.objects.create(
        participant=vote.participant,
        source=vote.ballot.source,
        code="1",
        filed_on=date(2020, 5, 1),
    )
    run()
    entry = known("France")["declarations", "country"]
    assert entry.last_day == date(2020, 5, 1)


def test_a_career_counts_for_the_country_that_was_led(world):
    person = Term.objects.filter(office__subject_kind="territory").first().person
    scheme, _ = IdentifierScheme.objects.get_or_create(key="wikidata")
    PersonCode.objects.create(person=person, scheme=scheme, code="Q1")
    runs = create_batch(["missing-data"]).runs
    state = PipelineState.objects.get(code="world-leaders")
    RecordedFact.objects.create(
        pipeline=state, key="Q1", key_digest="1", fingerprint="1", run=runs.first()
    )
    done = Progress().facts((), None)
    entries = [fact.payload for fact in done if fact.key.startswith("entry/careers/")]
    assert [(entry.source, entry.items) for entry in entries] == [("world-leaders", 1)]


def test_nothing_is_written_twice_and_a_withdrawal_is_followed(world):
    run()
    count = Entry.objects.count()
    again = run()
    assert (again.created, again.updated, again.withdrawn) == (0, 0, 0)
    assert Entry.objects.count() == count

    CoverageRecord.objects.filter(domain="population").delete()
    run()
    assert ("indicator:population", "country") not in known("France")
    # The topic stays: it is what is left to do.
    assert Topic.objects.filter(code="indicator:population").exists()


def test_the_choices_of_an_administrator_stay(world):
    Topic.objects.create(code="media", name="Médias", sector="Médias")
    run()
    topic = Topic.objects.get(code="laws")
    assert (topic.is_expected, topic.recent_days) == (True, 365)
    topic.is_expected, topic.recent_days = False, 30
    topic.save()
    Category.objects.all().update(name="Autre nom")
    run()
    topic.refresh_from_db()
    assert (topic.is_expected, topic.recent_days) == (False, 30)
    assert Topic.objects.filter(name="Autre nom").exists()
    # Announced before it has data.
    assert Topic.objects.get(code="media").is_computed is False


def test_the_parts_of_a_country_count_for_it(world):
    france = Territory.objects.get(label="France")
    region, city = (Territory.objects.create(label=label) for label in ("Bretagne", "Brest"))
    part_of = RelationType.objects.create(key="part-of", name="part of")
    for part, whole, level in ((region, france, 1), (city, region, 3)):
        TerritoryRelation.objects.create(
            subject=part,
            object=whole,
            type=part_of,
            perspective=Perspective.objects.get_or_create(key=LEVELS[level])[0],
            valid=TemporalRange(PartialDate.open(), PartialDate.open()),
            source="Test",
        )
    Dataset.objects.create(code="parts", name="Parts").replace_coverage(
        CoverageRecord(
            domain="population",
            subject_kind="territory",
            subject_key=str(place.pk),
            granularity="division",
            valid_from=date(2024, 1, 1),
            valid_to=date(2025, 1, 1),
            stage="published",
        )
        for place in (region, city)
    )
    run()
    for level in ("division", "city"):
        entry = known("France")["indicator:population", level]
        assert (entry.items, entry.last_day) == (1, date(2024, 12, 31))


def test_a_point_belongs_to_the_nearest_country(world):
    sql = """
        WITH spot AS (
            SELECT ST_SetSRID(ST_MakePoint({}, {}), 4326) AS point, 0.1 AS margin
        )
        SELECT country.territory_id FROM spot {{nearest}}
    """
    places = World()
    france = Territory.objects.get(label="France").pk
    assert places.query(sql.format(2.3, 47)) == [(france,)]
    assert places.query(sql.format(-30, 47)) == []


def test_it_runs_at_the_end_of_every_batch(world):
    batch = create_batch(["missing-data"])
    assert list(batch.runs.order_by("pk").values_list("pipeline__code", flat=True)) == [
        "missing-data",
        "progress",
    ]


def test_the_rhythm_of_a_source_is_that_of_its_pipeline(world):
    Dataset.objects.filter(code__startswith="insee").update(code="insee-population")
    PipelineState.objects.filter(code="insee-population").update(refresh_days=12)
    run()
    assert TopicSource.objects.get(code="insee-population").refresh_days == 12


#: Their careers are a topic of the package ``people``.
WITHOUT_TOPIC = {"leaders"}


def test_every_package_with_sources_says_what_it_records(db):
    """If this fails, add a ``topics.py``: see the README of ``worldincontext.progress``."""
    for code, pipeline in get_pipelines().items():
        package = type(pipeline).__module__.rpartition(".")[0]
        if (
            pipeline.provider
            # Every indicator is a topic already.
            and not hasattr(pipeline, "indicator")
            and package.startswith("worldincontext.")
            and package.rpartition(".")[2] not in WITHOUT_TOPIC
        ):
            assert find_spec(f"{package}.topics"), f"{package} has no topics.py for {code}"
