-- The sources that give an indicator, to credit them.
-- $1 text: indicator code.
SELECT source.code, source.name, source.publisher, source.url, source.license
FROM django_temporal_core_source AS source
WHERE source.is_published AND EXISTS (
    SELECT FROM django_indicators_series AS series
    JOIN django_indicators_indicatordefinition AS indicator ON indicator.id = series.indicator_id
    WHERE series.source_id = source.id AND indicator.code = $1
)
