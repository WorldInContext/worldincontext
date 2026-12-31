-- Written by export_manifest from stock.Part.objects.search: do not edit.
SELECT "code" AS "code", "quantity" AS "quantity", "supplier_name" AS "supplier_name"
FROM (
SELECT "stock_part"."code" AS "code", "stock_part"."quantity" AS "quantity", "stock_supplier"."name" AS "supplier_name" FROM "stock_part" INNER JOIN "stock_supplier" ON ("stock_part"."supplier_id" = "stock_supplier"."id") WHERE ("stock_part"."quantity" >= ($1) AND UPPER("stock_part"."code"::text) LIKE '%' || UPPER(REPLACE(REPLACE(REPLACE(($2), E'\\', E'\\\\'), E'%', E'\\%'), E'_', E'\\_')) || '%')
) AS variant
WHERE $2 IS NOT NULL
UNION ALL
SELECT "code" AS "code", "quantity" AS "quantity", "supplier_name" AS "supplier_name"
FROM (
SELECT "stock_part"."code" AS "code", "stock_part"."quantity" AS "quantity", "stock_supplier"."name" AS "supplier_name" FROM "stock_part" INNER JOIN "stock_supplier" ON ("stock_part"."supplier_id" = "stock_supplier"."id") WHERE "stock_part"."quantity" >= ($1)
) AS variant
WHERE $2 IS NULL
