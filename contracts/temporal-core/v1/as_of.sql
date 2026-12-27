-- Temporal core SQL contract, version 1: state of the world on a day, as known at an instant.
-- {table}: any table of a model inheriting VersionedRecord.
-- $1 date: day of validity.
-- $2 timestamptz: instant of knowledge, or NULL for the best knowledge available now.
SELECT id, valid_certain @> $1::date AS certainly_valid
FROM {table}
WHERE valid_possible @> $1::date
  AND known_range @> coalesce($2::timestamptz, 'infinity'::timestamptz)
ORDER BY id
