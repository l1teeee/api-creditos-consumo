SELECT l.id AS loan_id,
       l.outstanding_principal,
       l.approved_amount - COALESCE(SUM(a.amount), 0) AS expected_principal
FROM loans l
LEFT JOIN payments p ON p.loan_id = l.id AND p.status = 'APLICADO'
LEFT JOIN payment_allocations a ON a.payment_id = p.id AND a.concept IN ('CAPITAL', 'ABONO_CAPITAL')
GROUP BY l.id
HAVING l.outstanding_principal <> l.approved_amount - COALESCE(SUM(a.amount), 0)
