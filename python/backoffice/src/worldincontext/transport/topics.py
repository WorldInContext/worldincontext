"""What is counted in an airport or a station, for the country where it is.

The indicators are topics already, but only with their figures about territories: see
``worldincontext.progress.topics``.
"""

from datetime import timedelta

from worldincontext.progress.topics import topic_of

_COUNTED = """
    WITH spot AS MATERIALIZED (
        SELECT
            record.domain, dataset.code AS source, item.record_id, item.shape AS point,
            0.1 AS margin, min(record.valid_from) AS first, max(record.valid_to) AS stop
        FROM django_data_coverage_coveragerecord AS record
        JOIN django_data_coverage_dataset AS dataset ON dataset.id = record.dataset_id
        JOIN django_indicators_indicatordefinition AS indicator ON indicator.code = record.domain
        JOIN django_indicators_indicatordisplay AS display
          ON display.indicator_id = indicator.id AND display.is_published
        JOIN django_infrastructures_infrastructure AS item
          ON item.record_id::text = record.subject_key AND item.known_to IS NULL
        WHERE record.subject_kind = 'infrastructure' AND record.stage = 'published'
          AND record.audience = ''
        GROUP BY record.domain, dataset.code, item.record_id, item.shape
    )
    SELECT
        spot.domain, spot.source, country.territory_id, min(spot.first), max(spot.stop), count(*)
    FROM spot
    {nearest}
    GROUP BY spot.domain, spot.source, country.territory_id
"""


def collect(world):
    yield from world.entries(
        (topic_of(domain), source, key, first, stop - timedelta(days=1), count)
        for domain, source, key, first, stop, count in world.query(_COUNTED)
    )
