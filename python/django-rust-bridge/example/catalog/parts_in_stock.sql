-- $1 integer: smallest quantity.
SELECT part.code, part.quantity, supplier.name AS supplier
FROM stock_part AS part
JOIN stock_supplier AS supplier ON supplier.id = part.supplier_id
WHERE part.quantity >= $1
