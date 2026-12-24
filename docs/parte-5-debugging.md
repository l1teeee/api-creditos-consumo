# Parte 5: Debugging y resolución de problemas

## Diagnóstico

| Síntoma | Causa probable | Cómo queda resuelto |
| --- | --- | --- |
| Pagos duplicados | PSE (búsqueda realizada: Pagos Seguros en Línea, botón de ACH Colombia que debita directo de la cuenta bancaria, [Banco de la República](https://repositorio.banrep.gov.co/bitstreams/3b0d217b-5f95-4b09-b41d-3302b7d9e22e/download)) reintenta el callback y el sistema no es idempotente | Índice único, bloqueo del crédito y respuesta repetible |
| Comprobantes descuadrados | Líneas insertadas fuera de una transacción o sin validación | Todo en una transacción y disparador de cuadre |
| Sin causación en fines de semana y festivos | El cron corre de lunes a viernes | Cierre diario los 7 días que además rellena días faltantes |
| Créditos con más de 30 días siguen al día | Nada actualiza el estado si el cliente no paga | El cierre diario recalcula estado y calificación |

## Consultas de diagnóstico

Están en [`sql/checks/`](../sql/checks) y se pueden correr con `psql` o con `flask reconcile`.

**a) Pagos duplicados por referencia y monto**

```sql
SELECT reference,
       amount,
       COUNT(*) AS copies,
       ARRAY_AGG(id ORDER BY id) AS payment_ids,
       ARRAY_AGG(DISTINCT loan_id) AS loan_ids,
       ARRAY_AGG(DISTINCT method::text) AS methods
FROM payments
WHERE status = 'APLICADO'
GROUP BY reference, amount
HAVING COUNT(*) > 1;
```

**b) Comprobantes descuadrados**

```sql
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
HAVING SUM(l.debit) <> SUM(l.credit);
```

**c) Créditos con más de 30 días de mora que siguen al día**

```sql
SELECT l.id AS loan_id,
       l.status,
       MIN(i.due_date) AS oldest_due_date,
       CURRENT_DATE - MIN(i.due_date) AS days_past_due
FROM loans l
JOIN installments i ON i.loan_id = l.id
WHERE l.status IN ('DESEMBOLSADO', 'AL_DIA')
  AND i.status <> 'PAGADA'
  AND i.due_date < CURRENT_DATE - 30
GROUP BY l.id;
```

La versión del repositorio usa la fecha de negocio de la aplicación (zona `America/Bogota`) cuando la corre `flask reconcile`, para no depender de la zona horaria del servidor de base de datos.

## Evitar pagos duplicados

Defensa en capas, implementada en `app/services/payments.py`:

1. **Bloqueo del crédito** (`SELECT ... FOR UPDATE`): dos callbacks del mismo crédito se procesan uno después del otro.
2. **Búsqueda por referencia** después del bloqueo: si ya existe con el mismo crédito y valor, se responde `200` con el pago original. PSE recibe un éxito y deja de reintentar.
3. **Misma referencia con datos distintos:** `409`, porque no es un reintento sino un error que alguien debe revisar.
4. **Índice único** `(method, reference)` como última barrera: si dos transacciones se cruzan, la segunda falla al insertar, se hace `ROLLBACK` y se responde con el pago que ganó.
5. **Una sola transacción** para pago, aplicaciones, saldos y comprobante.

En AWS además conviene recibir los callbacks en una cola SQS FIFO y guardar el mensaje crudo de la pasarela para auditoría. La deduplicación de SQS solo cubre 5 minutos, así que no reemplaza la idempotencia en la base de datos.

## Script de corrección

```bash
python -m scripts.fix_data --dry-run
python -m scripts.fix_data
```

`--dry-run` hace todo dentro de una transacción, fuerza la validación de los disparadores y deshace. `--as-of AAAA-MM-DD` cambia hasta qué fecha se causa (por defecto, ayer).

Por cada crédito, con la fila bloqueada y en una transacción propia:

1. Anula los pagos duplicados (mismo crédito, método, referencia y valor), conserva el primero y reversa su comprobante.
2. Reconstruye los valores pagados de cada cuota y el saldo de capital desde las aplicaciones de pagos vigentes.
3. Reversa la causación anticipada que haya generado el pago anulado.
4. Reversa los comprobantes descuadrados y los vuelve a generar.
5. Causa los días que faltan, corriente y mora.
6. Actualiza estado del crédito y calificación del cliente.
7. Escribe en `audit_log` cada cambio con valores antes y después.

Nada se borra de la contabilidad: se corrige con reversos, y la bitácora es inmutable. Lo que el script no puede decidir solo (por ejemplo un duplicado que terminó como abono a capital y recalculó el plan) queda en `manual_review`. Un duplicado con la misma referencia pero con otro método o en otro crédito no se anula solo: sigue apareciendo en `pending_after_repair` para que alguien lo revise.

El script se puede correr varias veces sin efectos adicionales. Probado en `tests/integration/test_repair.py`, que provoca el doble cobro real quitando las protecciones.

**Orden de despliegue en un sistema ya dañado:** primero el script, después crear el índice único (con duplicados vigentes la creación falla).

## Causación en fines de semana y festivos

El interés corre todos los días calendario. `flask accrue` se programa a diario (en AWS, EventBridge Scheduler) y:

1. Causa interés corriente y de mora de cada día que falte, no solo de ayer.
2. No duplica: hay un índice único por cuota, fecha y tipo.
3. Actualiza estado (`EN_MORA`) y calificación por días de mora.
4. Si un crédito falla, registra el error, sigue con los demás y termina con código 1.

## Conciliación contable diaria con alertas

`flask reconcile` corre todas las consultas de `sql/checks/` y termina con código 1 si alguna devuelve filas.

| Control | Qué compara |
| --- | --- |
| `duplicate_payments` | Referencia y monto repetidos |
| `unbalanced_entries` | Débitos contra créditos por comprobante |
| `portfolio_vs_ledger` | Saldo de capital de cada crédito contra la cuenta 137010 |
| `interest_vs_ledger` | Interés corriente y de mora por cobrar contra las cuentas 13451001 y 13451002 |
| `principal_vs_allocations` | Saldo de capital contra los pagos aplicados |
| `installments_vs_allocations` | Valores pagados por cuota contra las aplicaciones |
| `missing_accrual_days` | Días sin causar interés corriente |
| `missing_late_interest` | Días vencidos sin causar mora (capital vencido desde $1.000 y tasa desde 1%) |
| `overdue_marked_current` | Mora mayor a 30 días en estado al día |

Flujo en AWS:

1. EventBridge ejecuta `flask accrue` y luego `flask reconcile` cada madrugada.
2. Cada diferencia sale como un log JSON `reconciliation_mismatch` con el control, la cantidad y una muestra.
3. Un filtro de métrica en CloudWatch cuenta esos mensajes y una alarma avisa por SNS (correo o Slack).
4. Otra alarma salta si el proceso no corrió en 24 horas (ausencia de `daily_close_finished`).

Falta una pieza que depende de terceros: cruzar los pagos registrados contra el archivo diario del banco y de PSE (referencia y valor) para encontrar pagos que están en un lado y no en el otro. Sería un control más con la misma salida y las mismas alarmas.
