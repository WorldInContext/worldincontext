-- What kinds of infrastructures can be shown, and their categories.
SELECT
    kind.code,
    kind.name,
    kind.description,
    kind.is_line,
    kind.unit,
    kind.position,
    (
        SELECT jsonb_agg(
            jsonb_build_object('code', category.code, 'name', category.name)
            ORDER BY category.position, category.code
        )
        FROM django_infrastructures_category AS category
        WHERE category.kind_id = kind.id
    ) AS categories
FROM django_infrastructures_kind AS kind
WHERE EXISTS (
    SELECT 1
    FROM django_infrastructures_infrastructure AS one
    JOIN django_infrastructures_category AS category ON category.id = one.category_id
    JOIN django_infrastructures_source AS source ON source.id = one.source_id
    WHERE category.kind_id = kind.id
      AND source.is_published
      AND one.known_to IS NULL
)
