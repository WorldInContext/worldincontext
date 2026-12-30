"""One topic: the careers of those who lead a country, or sit in its parliament.

The roles do not say of which country they are, so this counts what each import has recorded. The
registers here are those of France; Wikidata gives the leaders of the others.
"""

from django.db.models import Count
from django_data_bridge.models import RecordedFact
from django_data_bridge.pipelines import get_pipelines

from worldincontext.politics.leaders.pipelines import LeadersPipeline
from worldincontext.progress.collect import SourceInfo, TopicInfo
from worldincontext.society.population.pipelines import find_country
from worldincontext.themes import POLITICS

CAREERS = "careers"
_FRANCE = "FRA"
#: The countries that someone described by Wikidata has led.
_LED = """
    SELECT state.code, office.subject_key, count(DISTINCT known.code)
    FROM django_data_bridge_recordedfact AS fact
    JOIN django_data_bridge_pipelinestate AS state ON state.id = fact.pipeline_id
    JOIN django_mandates_personcode AS known ON known.code = fact.key
    JOIN django_mandates_identifierscheme AS scheme
      ON scheme.id = known.scheme_id AND scheme.key = 'wikidata'
    JOIN django_mandates_person AS person ON person.id = known.person_id
    JOIN django_mandates_person AS alias
      ON coalesce(alias.same_as_id, alias.id) = coalesce(person.same_as_id, person.id)
    JOIN django_mandates_term AS term ON term.person_id = alias.id AND term.known_to IS NULL
    JOIN django_mandates_office AS office
      ON office.id = term.office_id AND office.subject_kind = 'territory'
    WHERE state.code IN ('world-leaders', 'world-leaders-past')
    GROUP BY state.code, office.subject_key
"""


def collect(world):
    yield TopicInfo(
        code=CAREERS, name="Parcours des dirigeants et des élus", sector=POLITICS, position=102
    )
    registers = []
    for code, pipeline in get_pipelines().items():
        package = type(pipeline).__module__.rpartition(".")[0]
        if package == __package__:
            registers.append(code)
        elif not isinstance(pipeline, LeadersPipeline):
            continue
        yield SourceInfo(
            code=code,
            name=pipeline.name,
            publisher=pipeline.provider.publisher,
            url=pipeline.provider.site_url,
            license=pipeline.provider.license,
        )
    recorded = (
        RecordedFact.objects.filter(pipeline__code__in=registers)
        .order_by()
        .values_list("pipeline__code")
        .annotate(Count("pk"))
    )
    yield from world.entries(
        (CAREERS, code, country, None, None, count)
        for code, count in recorded
        for country in find_country(_FRANCE)
    )
    yield from world.entries(
        # A mayor is not a leader of the country, but can have become one.
        (CAREERS, code, key, None, None, count)
        for code, key, count in world.query(_LED)
        if str(key) in world.countries
    )
