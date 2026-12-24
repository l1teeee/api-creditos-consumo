SELECT l.id AS loan_id,
       l.status,
       MIN(i.due_date) AS oldest_due_date,
       COALESCE(NULLIF(current_setting('app.today', true), '')::date, CURRENT_DATE) - MIN(i.due_date) AS days_past_due
FROM loans l
JOIN installments i ON i.loan_id = l.id
WHERE l.status IN ('DESEMBOLSADO', 'AL_DIA')
  AND i.status <> 'PAGADA'
  AND i.due_date < COALESCE(NULLIF(current_setting('app.today', true), '')::date, CURRENT_DATE) - 30
GROUP BY l.id
