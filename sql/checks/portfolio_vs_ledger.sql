SELECT l.id AS loan_id,
       l.outstanding_principal,
       COALESCE(SUM(j.debit - j.credit), 0) AS ledger_balance
FROM loans l
LEFT JOIN journal_entries e ON e.loan_id = l.id
LEFT JOIN journal_lines j ON j.entry_id = e.id AND j.account_code = '137010'
GROUP BY l.id
HAVING l.outstanding_principal <> COALESCE(SUM(j.debit - j.credit), 0)
