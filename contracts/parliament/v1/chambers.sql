-- Parliament SQL contract, version 1: the chambers that represent a place.
-- $1 text: kind of place.
-- $2 text: key of the place.
SELECT code, name, timezone, url
FROM django_parliament_chamber
WHERE place_kind = $1 AND place_key = $2
