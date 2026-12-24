WITH periods AS (
    SELECT i.id,
           i.loan_id,
           i.number,
           i.due_date,
           i.interest,
           COALESCE(LAG(i.due_date) OVER (PARTITION BY i.loan_id ORDER BY i.number),
                    l.disbursement_date) AS period_start
    FROM installments i
    JOIN loans l ON l.id = i.loan_id
    WHERE l.status IN ('DESEMBOLSADO', 'AL_DIA', 'EN_MORA')
)
SELECT p.loan_id,
       p.number,
       COUNT(*) AS missing_days,
       MIN(d.day)::date AS first_missing_day
FROM periods p
CROSS JOIN LATERAL GENERATE_SERIES(
    p.period_start + 1, LEAST(p.due_date, COALESCE(NULLIF(current_setting('app.today', true), '')::date, CURRENT_DATE) - 1), INTERVAL '1 day'
) AS d(day)
WHERE NOT EXISTS (
        SELECT 1 FROM interest_accruals a
        WHERE a.installment_id = p.id AND a.kind = 'CORRIENTE' AND a.accrual_date = d.day::date
    )
  AND (
        SELECT COALESCE(SUM(a.amount), 0) FROM interest_accruals a
        WHERE a.installment_id = p.id AND a.kind <> 'MORA'
    ) < p.interest
GROUP BY p.loan_id, p.number
