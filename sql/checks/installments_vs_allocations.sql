WITH applied AS (
    SELECT a.installment_id,
           COALESCE(SUM(a.amount) FILTER (WHERE a.concept = 'CAPITAL'), 0) AS principal,
           COALESCE(SUM(a.amount) FILTER (WHERE a.concept = 'CORRIENTE'), 0) AS interest,
           COALESCE(SUM(a.amount) FILTER (WHERE a.concept = 'MORA'), 0) AS late_interest,
           COALESCE(SUM(a.amount) FILTER (WHERE a.concept = 'SEGURO'), 0) AS insurance,
           COALESCE(SUM(a.amount) FILTER (WHERE a.concept = 'OTROS'), 0) AS other
    FROM payment_allocations a
    JOIN payments p ON p.id = a.payment_id
    WHERE p.status = 'APLICADO' AND a.installment_id IS NOT NULL
    GROUP BY a.installment_id
)
SELECT i.loan_id,
       i.number,
       i.principal_paid,
       COALESCE(x.principal, 0) AS expected_principal_paid,
       i.interest_paid,
       COALESCE(x.interest, 0) AS expected_interest_paid,
       i.late_interest_paid,
       COALESCE(x.late_interest, 0) AS expected_late_interest_paid,
       i.insurance_paid,
       COALESCE(x.insurance, 0) AS expected_insurance_paid,
       i.other_paid,
       COALESCE(x.other, 0) AS expected_other_paid
FROM installments i
LEFT JOIN applied x ON x.installment_id = i.id
WHERE i.principal_paid <> COALESCE(x.principal, 0)
   OR i.interest_paid <> COALESCE(x.interest, 0)
   OR i.late_interest_paid <> COALESCE(x.late_interest, 0)
   OR i.insurance_paid <> COALESCE(x.insurance, 0)
   OR i.other_paid <> COALESCE(x.other, 0)
