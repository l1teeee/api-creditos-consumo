# Documentación de la API

Base local: `http://localhost:8000` con Docker, `http://127.0.0.1:5000` con `flask run`. El contrato completo está en [`openapi.yaml`](openapi.yaml), se puede abrir en <https://editor.swagger.io>.

## Convenciones

1. Cuerpos en JSON. Un campo que no existe en el contrato se rechaza.
2. Los montos se envían como número o texto, máximo 2 decimales. Se responden como texto.
3. Fechas en formato `AAAA-MM-DD`. Sin fecha, se usa hoy en hora de Colombia.
4. Tasas en porcentaje anual: `24` con `rate_type` `NMV` (búsqueda realizada: nominal mes vencido, [simulador de tasas de la Superfinanciera](https://www.superfinanciera.gov.co/61554)) o `EA` (efectiva anual).
5. Cada respuesta trae `X-Request-ID` (se puede enviar uno propio) y aparece en los logs.

## Datos de ejemplo (`flask seed`)

| client_id | Nombre | Score | Ingresos | Para probar |
| --- | --- | --- | --- | --- |
| 1 | Laura Gómez | 780 | 9.000.000 | Crédito aprobado |
| 2 | Andrés Ríos | 560 | 4.000.000 | Rechazo por score |
| 3 | María Pérez | 700 | 2.500.000 | Rechazo por capacidad con montos altos |

## EP-1 `POST /api/v1/loans/simulate`

Calcula la tabla sin guardar nada. `amortization_type` es `CUOTA_FIJA` o `ABONO_CONSTANTE`. Opcionales: `start_date` e `insurance_rate_percent` (mensual sobre saldo).

```bash
curl -X POST http://localhost:8000/api/v1/loans/simulate \
  -H "Content-Type: application/json" \
  -d '{"amount":"20000000","rate_percent":"24","rate_type":"NMV","term_months":12,"amortization_type":"CUOTA_FIJA","start_date":"2026-03-01"}'
```

Respuesta `200` (tabla recortada):

```json
{
  "amount": "20000000.00",
  "rate_type": "NMV",
  "rate_percent": "24.000000",
  "monthly_rate_percent": "2.000000",
  "effective_annual_percent": "26.824179",
  "term_months": 12,
  "amortization_type": "CUOTA_FIJA",
  "totals": {"principal": "20000000.00", "interest": "2694303.21", "insurance": "0.00", "total_to_pay": "22694303.21"},
  "schedule": [
    {"number": 1, "due_date": "2026-04-01", "principal": "1491191.93", "interest": "400000.00", "insurance": "0.00", "total": "1891191.93", "balance": "18508808.07"}
  ]
}
```

## EP-2 `POST /api/v1/loans`

Mismos campos de la simulación más `client_id` y, opcional, `disbursement_date` (no futura).

Reglas de elegibilidad:

1. Score mayor a 600.
2. Sin créditos en mora.
3. Obligaciones declaradas, más la próxima cuota de sus créditos, más la cuota nueva, hasta el 40% de los ingresos.
4. Tasa efectiva anual no mayor a la usura (búsqueda realizada: tope legal de interés, 1,5 veces el interés bancario corriente, [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/10116342/)) vigente en la fecha de desembolso.

Respuesta `201` con `Location` y el crédito con su plan de pagos. Rechazo `422` con todos los motivos:

```json
{
  "error": {
    "code": "loan_rejected",
    "message": "Loan application rejected",
    "details": [
      {"code": "credit_score_too_low", "message": "Credit score must be greater than 600"},
      {"code": "debt_capacity_exceeded", "message": "Monthly debt of 1891191.93 exceeds the allowed capacity of 1600000.00"}
    ]
  }
}
```

## EP-3 `POST /api/v1/loans/{loan_id}/payments`

```bash
curl -X POST http://localhost:8000/api/v1/loans/1/payments \
  -H "Content-Type: application/json" \
  -d '{"amount":"1891191.93","reference":"PSE-000123","method":"PSE","payment_date":"2026-04-01"}'
```

`method`: `PSE` (búsqueda realizada: Pagos Seguros en Línea, botón de ACH Colombia que debita directo de la cuenta bancaria, [Banco de la República](https://repositorio.banrep.gov.co/bitstreams/3b0d217b-5f95-4b09-b41d-3302b7d9e22e/download)), `CONSIGNACION`, `DEBITO_AUTOMATICO` o `CORRESPONSAL` (búsqueda realizada: comercio que recauda y atiende por cuenta de un banco, [Superfinanciera](https://www.superfinanciera.gov.co/11265)).

Respuesta `201`:

```json
{
  "payment": {"id": 1, "loan_id": 1, "amount": "1891191.93", "payment_date": "2026-04-01", "method": "PSE", "reference": "PSE-000123", "status": "APLICADO"},
  "replayed": false,
  "applied_by_concept": {"CORRIENTE": "400000.00", "CAPITAL": "1491191.93"},
  "allocations": [
    {"concept": "CORRIENTE", "amount": "400000.00", "installment_number": 1, "legal_cost_id": null},
    {"concept": "CAPITAL", "amount": "1491191.93", "installment_number": 1, "legal_cost_id": null}
  ],
  "loan": {"status": "EN_MORA", "outstanding_principal": "18508808.07"}
}
```

El estado es el de hoy, no el de la fecha del pago: en este ejemplo quedan cuotas vencidas sin pagar.

Cómo se aplica:

1. Costas judiciales.
2. Cuotas vencidas: primero seguros de todas, luego otros conceptos, mora, intereses corrientes y capital.
3. La siguiente cuota por vencer.
4. El excedente va a capital, con el mismo plazo y cuotas menores.

Idempotencia:

| Caso | Respuesta |
| --- | --- |
| Misma `method` y `reference`, mismo crédito y valor | `200`, `replayed: true`, no se aplica de nuevo |
| Misma referencia con otro valor o crédito | `409 reference_conflict` |

## EP-4 `GET /api/v1/loans/{loan_id}/statement?as_of=AAAA-MM-DD`

```bash
curl "http://localhost:8000/api/v1/loans/1/statement?as_of=2026-05-16"
```

Respuesta `200` (resumen; `paid_installments` y `pending_installments` traen el detalle por cuota):

```json
{
  "as_of": "2026-05-16",
  "summary": {
    "principal_balance": "18508808.07",
    "accrued_unpaid_interest": "534574.15",
    "days_past_due": 15,
    "late_interest_due": "15614.63",
    "legal_costs_due": "0.00",
    "amount_to_get_current": "1906806.56"
  }
}
```

`as_of` no puede ser anterior al último pago. Con una fecha futura se proyecta la mora.

## Errores

Formato único: `{"error": {"code": "...", "message": "...", "details": ...}}`.

| HTTP | code | Cuándo |
| --- | --- | --- |
| 400 | `validation_error` | Cuerpo o parámetros inválidos |
| 404 | `client_not_found`, `loan_not_found`, `not_found` | No existe |
| 405 | `method_not_allowed` | Método no soportado |
| 409 | `reference_conflict`, `integrity_error` | Choca con datos existentes |
| 422 | `loan_rejected` | Elegibilidad o usura |
| 422 | `usury_rate_unavailable` | No hay usura registrada para la fecha |
| 422 | `invalid_date`, `backdated_payment` | Fecha futura, anterior al desembolso o a movimientos ya registrados |
| 422 | `closed_loan` | El crédito está pagado o castigado |
| 422 | `overpayment` | Supera la deuda, `details.maximum_amount` dice el máximo |
| 500 | `internal_error` | Error no esperado, el detalle queda en el log |

## PowerShell

En Windows es más cómodo `Invoke-RestMethod`:

```powershell
$body = @{
  client_id = 3; amount = "3000000"; rate_percent = "24"; rate_type = "NMV"
  term_months = 12; amortization_type = "CUOTA_FIJA"; disbursement_date = "2026-12-01"
} | ConvertTo-Json

Invoke-RestMethod -Method Post -Uri http://127.0.0.1:5000/api/v1/loans -ContentType "application/json" -Body $body
```
