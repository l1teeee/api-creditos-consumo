WITH accrued AS (
    SELECT i.loan_id,
           SUM(a.amount) FILTER (WHERE a.kind <> 'MORA') AS current_interest,
           SUM(a.amount) FILTER (WHERE a.kind = 'MORA') AS late_interest
    FROM interest_accruals a
    JOIN installments i ON i.id = a.installment_id
    GROUP BY i.loan_id
),
collected AS (
    SELECT p.loan_id,
           SUM(a.amount) FILTER (WHERE a.concept = 'CORRIENTE') AS current_interest,
           SUM(a.amount) FILTER (WHERE a.concept = 'MORA') AS late_interest
    FROM payment_allocations a
    JOIN payments p ON p.id = a.payment_id
    WHERE p.status = 'APLICADO'
    GROUP BY p.loan_id
),
ledger AS (
    SELECT e.loan_id,
           SUM(j.debit - j.credit) FILTER (WHERE j.account_code = '13451001') AS current_interest,
           SUM(j.debit - j.credit) FILTER (WHERE j.account_code = '13451002') AS late_interest
    FROM journal_entries e
    JOIN journal_lines j ON j.entry_id = e.id
    GROUP BY e.loan_id
),
balances AS (
    SELECT l.id AS loan_id,
           COALESCE(a.current_interest, 0) - COALESCE(c.current_interest, 0) AS expected_current,
           COALESCE(g.current_interest, 0) AS ledger_current,
           COALESCE(a.late_interest, 0) - COALESCE(c.late_interest, 0) AS expected_late,
           COALESCE(g.late_interest, 0) AS ledger_late
    FROM loans l
    LEFT JOIN accrued a ON a.loan_id = l.id
    LEFT JOIN collected c ON c.loan_id = l.id
    LEFT JOIN ledger g ON g.loan_id = l.id
)
SELECT *
FROM balances
WHERE expected_current <> ledger_current OR expected_late <> ledger_late
