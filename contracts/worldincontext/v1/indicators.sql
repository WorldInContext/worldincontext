-- The indicators that readers see, with the way to show them. An administrator chooses both.
-- One without any figure yet is left out: it would only show an empty map.
SELECT
    indicator.id,
    indicator.code,
    COALESCE(NULLIF(display.label, ''), indicator.name) AS name,
    indicator.definition,
    display.position,
    display.theme,
    display.decimals,
    display.limits,
    display.color,
    display.low_color,
    unit.code AS unit,
    unit.name AS unit_name,
    unit.symbol AS unit_symbol,
    display.keeps_last,
    EXISTS (
        SELECT FROM django_data_coverage_coveragerecord AS record
        WHERE record.domain = indicator.code AND record.subject_kind = 'territory'
    ) AS has_territories
FROM django_indicators_indicatordisplay AS display
JOIN django_indicators_indicatordefinition AS indicator ON indicator.id = display.indicator_id
JOIN django_indicators_unit AS unit ON unit.id = display.unit_id
WHERE display.is_published
  AND EXISTS (
    SELECT FROM django_data_coverage_coveragerecord AS record
    WHERE record.domain = indicator.code
)
