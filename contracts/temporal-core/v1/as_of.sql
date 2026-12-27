-- Temporal core SQL contract, version 1: state of the world on a day, as known at an instant.
-- {table}: any table of a model inheriting VersionedRecord.
-- $1 date: day of validity.
-- $2 timestamp with time zone: instant of knowledge, or NULL for the best knowledge available now.
-- Only standard comparisons, so that it runs on every database.
SELECT
    id,
    (
        valid_from_precision <> 'unknown'
        AND valid_to_precision <> 'unknown'
        AND (valid_from_latest IS NULL OR valid_from_latest <= $1)
        AND (valid_to_earliest IS NULL OR valid_to_earliest > $1)
    ) AS certainly_valid
FROM {table}
WHERE (valid_from_earliest IS NULL OR valid_from_earliest <= $1)
  AND (valid_to_latest IS NULL OR valid_to_latest > $1)
  AND (
    (known_from <= $2 AND (known_to IS NULL OR known_to > $2))
    OR ($2 IS NULL AND known_to IS NULL)
  )
ORDER BY id
