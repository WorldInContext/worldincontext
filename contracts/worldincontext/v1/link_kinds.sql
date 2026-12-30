-- What the links mean, in the order to show them.
SELECT
    kind.code, kind.name, kind.reverse_name, kind.description, kind.theme, kind.unit, kind.position
FROM django_links_kind AS kind
