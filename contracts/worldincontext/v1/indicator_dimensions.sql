-- The names of what the figures of the published indicators are broken down by, such as the
-- functions of the public spending. "dimensions" in figures.sql only gives their codes.
SELECT
    indicator.code AS indicator,
    dimension.code AS dimension,
    dimension.name AS dimension_name,
    value.code AS value,
    value.name AS value_name
FROM django_indicators_indicatordisplay AS display
JOIN django_indicators_indicatordefinition AS indicator ON indicator.id = display.indicator_id
JOIN django_indicators_indicatordefinition_dimensions AS allowed
  ON allowed.indicatordefinition_id = indicator.id
JOIN django_indicators_dimension AS dimension ON dimension.id = allowed.dimension_id
JOIN django_indicators_dimensionvalue AS value ON value.dimension_id = dimension.id
WHERE display.is_published
