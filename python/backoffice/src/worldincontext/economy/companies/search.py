"""The companies and the places of power, under every name that they had."""

from django.db import connection

from worldincontext.search.collect import Found, weigh

from .pipelines import DOMAIN
from .topics import INSTITUTIONS

#: What can be searched, and the domain of its sources.
_KINDS = {"company": DOMAIN, "institution": INSTITUTIONS}
#: Without any known workforce.
_LEAST = 300
#: Only what a published source says. An organization recorded by several of them is one.
_ORGANIZATIONS = """
    WITH published AS (
        SELECT DISTINCT dataset.code
        FROM django_data_coverage_dataset AS dataset
        JOIN django_data_coverage_coveragerecord AS record ON record.dataset_id = dataset.id
        WHERE record.domain = %s AND record.stage = 'published' AND record.audience = ''
    ),
    body AS (
        SELECT id, coalesce(same_as_id, id) AS root_id
        FROM django_organizationatlas_organizationatlasorganization
    ),
    said AS (
        SELECT
            body.root_id,
            -- The name without an end first, then the last one.
            array_agg(item.value ORDER BY item.valid_to DESC NULLS FIRST, item.id)
                FILTER (WHERE type.data_type = 'name') AS names,
            max(nullif(item.metadata ->> 'number', '')::numeric)
                FILTER (WHERE type.data_type = 'workforce') AS workforce
        FROM django_organizationatlas_organizationatlasdata AS item
        JOIN django_organizationatlas_organizationatlasdatatype AS type
          ON type.id = item.data_type_id AND type.data_type IN ('name', 'workforce')
        JOIN django_content_type AS owner
          ON owner.id = item.content_type_id
         AND owner.app_label = 'django_organizationatlas'
         AND owner.model = 'organizationatlasorganization'
        JOIN body ON body.id = item.object_id
        WHERE item.source IN (SELECT code FROM published)
        GROUP BY body.root_id
    ),
    seat AS (
        SELECT DISTINCT ON (body.root_id)
            body.root_id,
            site.address ->> 'city' AS city,
            site.address ->> 'country_code' AS country
        FROM django_organizationatlas_organizationatlasaddress AS site
        JOIN body ON body.id = site.organization_id
        WHERE site.source IN (SELECT code FROM published)
          AND (site.is_headquarters OR (site.metadata ->> 'provider_headquarters')::boolean)
        ORDER BY body.root_id, site.valid_to DESC NULLS FIRST, site.id
    )
    SELECT
        organization.uuid, said.names, said.workforce,
        coalesce(seat.city, ''), coalesce(seat.country, '')
    FROM said
    JOIN django_organizationatlas_organizationatlasorganization AS organization
      ON organization.id = said.root_id
    LEFT JOIN seat ON seat.root_id = said.root_id
    WHERE said.names IS NOT NULL
"""


def collect(reference):
    for kind, domain in _KINDS.items():
        with connection.cursor() as cursor:
            cursor.execute(_ORGANIZATIONS, [domain])
            rows = cursor.fetchall()
        for key, names, workforce, city, country in rows:
            yield Found(
                kind=kind,
                key=str(key),
                name=names[0],
                other_names=tuple(names[1:]),
                detail=", ".join(filter(None, (city, country))),
                weight=weigh(workforce, least=_LEAST),
            )
