-- The indicators that readers see, with the way to show them. An administrator chooses both.
SELECT
    indicator.id,
    indicator.code,
    COALESCE(NULLIF(display.label, ''), indicator.name) AS name,
    indicator.definition,
    display.position,
    display.decimals,
    display.limits,
    display.color,
    display.low_color,
    unit.code AS unit,
    unit.name AS unit_name,
    unit.symbol AS unit_symbol,
    display.keeps_last
FROM django_indicators_indicatordisplay AS display
JOIN django_indicators_indicatordefinition AS indicator ON indicator.id = display.indicator_id
JOIN django_indicators_unit AS unit ON unit.id = display.unit_id
WHERE display.is_published
