SELECT i.loan_id,
       i.number,
       COUNT(*) AS missing_days,
       MIN(d.day)::date AS first_missing_day
FROM installments i
JOIN loans l ON l.id = i.loan_id
CROSS JOIN LATERAL GENERATE_SERIES(
    i.due_date + 1,
    COALESCE(NULLIF(current_setting('app.today', true), '')::date, CURRENT_DATE) - 1,
    INTERVAL '1 day'
) AS d(day)
WHERE l.status IN ('DESEMBOLSADO', 'AL_DIA', 'EN_MORA', 'REESTRUCTURADO')
  AND l.rate_percent >= 1
  AND i.principal - i.principal_paid >= 1000
  AND NOT EXISTS (
        SELECT 1 FROM interest_accruals a
        WHERE a.installment_id = i.id AND a.kind = 'MORA' AND a.accrual_date = d.day::date
    )
GROUP BY i.loan_id, i.number
