SELECT reference,
       amount,
       COUNT(*) AS copies,
       ARRAY_AGG(id ORDER BY id) AS payment_ids,
       ARRAY_AGG(DISTINCT loan_id) AS loan_ids,
       ARRAY_AGG(DISTINCT method::text) AS methods
FROM payments
WHERE status = 'APLICADO'
GROUP BY reference, amount
HAVING COUNT(*) > 1
