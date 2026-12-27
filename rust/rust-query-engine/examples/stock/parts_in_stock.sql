-- $1 integer: smallest quantity. $2 date: day of arrival, or NULL for any.
-- The rows are written here so that the example needs no table.
SELECT part.*
FROM (
    VALUES
        ('bolt', 500, 0.10, ARRAY['metal', 'small'], DATE '2026-01-05', 'cost 0.02'),
        ('gear', 12, 1234567890123456789.01, ARRAY['metal'], DATE '2026-01-05', 'cost 7'),
        ('belt', 12, NULL, ARRAY[]::text[], DATE '2026-02-01', 'cost 3'),
        ('fan', 0, 25.00, ARRAY['plastic'], DATE '2026-02-01', 'cost 11')
) AS part (code, quantity, price, tags, arrived_on, private_note)
WHERE part.quantity >= $1
  AND (part.arrived_on = $2 OR $2 IS NULL) -- a final comment must not break the query
