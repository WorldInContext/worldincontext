-- Written by export_manifest from stock.Supplier.objects.with_totals: do not edit.
SELECT "name" AS "name", "parts" AS "parts", "quantity" AS "quantity"
FROM (
SELECT "stock_supplier"."name" AS "name", COUNT("stock_part"."id") AS "parts", SUM("stock_part"."quantity") AS "quantity" FROM "stock_supplier" LEFT OUTER JOIN "stock_part" ON ("stock_supplier"."id" = "stock_part"."supplier_id") GROUP BY "stock_supplier"."id"
) AS variant
