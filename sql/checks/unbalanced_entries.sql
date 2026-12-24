SELECT e.id AS entry_id,
       e.loan_id,
       e.entry_type,
       SUM(l.debit) AS total_debit,
       SUM(l.credit) AS total_credit,
       SUM(l.debit) - SUM(l.credit) AS difference
FROM journal_entries e
JOIN journal_lines l ON l.entry_id = e.id
WHERE e.reverses_entry_id IS NULL
  AND NOT EXISTS (SELECT 1 FROM journal_entries r WHERE r.reverses_entry_id = e.id)
GROUP BY e.id
HAVING SUM(l.debit) <> SUM(l.credit)
