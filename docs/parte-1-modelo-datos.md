# Parte 1: Diseño de base de datos

El script completo está en [`sql/schema.sql`](../sql/schema.sql). La aplicación crea el mismo esquema con Alembic (`migrations/`) y hay una prueba que compara los dos (`tests/integration/test_schema.py`).

## Diagrama entidad relación

```mermaid
erDiagram
    clients ||--o{ loans : solicita
    loans ||--|{ installments : "plan de pagos"
    loans ||--o{ payments : recibe
    loans ||--o{ legal_costs : genera
    loans ||--o{ journal_entries : contabiliza
    payments ||--|{ payment_allocations : "se aplica en"
    installments ||--o{ payment_allocations : recibe
    legal_costs ||--o{ payment_allocations : recibe
    installments ||--o{ interest_accruals : causa
    journal_entries ||--o{ interest_accruals : respalda
    payments ||--o{ journal_entries : origina
    journal_entries ||--|{ journal_lines : tiene
    journal_entries ||--o| journal_entries : reversa
    accounts ||--o{ journal_lines : clasifica

    clients {
        bigint id PK
        document_type document_type UK
        varchar document_number UK
        smallint credit_score
        risk_category risk_category
        numeric monthly_income
        numeric monthly_obligations
    }
    loans {
        bigint id PK
        bigint client_id FK
        numeric approved_amount
        rate_type rate_type
        numeric rate_percent
        amortization_type amortization_type
        loan_status status
        numeric outstanding_principal
    }
    installments {
        bigint id PK
        bigint loan_id FK
        smallint number
        date due_date
        numeric principal
        numeric interest
        numeric insurance
        numeric other_charges
        numeric closing_balance
        installment_status status
    }
    payments {
        bigint id PK
        bigint loan_id FK
        numeric amount
        varchar reference UK
        payment_method method UK
        payment_status status
    }
    payment_allocations {
        bigint id PK
        bigint payment_id FK
        bigint installment_id FK
        bigint legal_cost_id FK
        allocation_concept concept
        numeric amount
    }
    legal_costs {
        bigint id PK
        bigint loan_id FK
        numeric amount
        numeric amount_paid
    }
    interest_accruals {
        bigint id PK
        bigint installment_id FK
        date accrual_date
        accrual_kind kind
        numeric amount
        bigint journal_entry_id FK
    }
    accounts {
        varchar code PK
        varchar name
        account_nature nature
    }
    journal_entries {
        bigint id PK
        bigint loan_id FK
        bigint payment_id FK
        entry_type entry_type
        date entry_date
        bigint reverses_entry_id FK
    }
    journal_lines {
        bigint id PK
        bigint entry_id FK
        varchar account_code FK
        numeric debit
        numeric credit
    }
    usury_rates {
        bigint id PK
        date valid_from
        date valid_to
        numeric rate_percent
    }
    audit_log {
        bigint id PK
        varchar action
        varchar entity
        bigint entity_id
        jsonb before
        jsonb after
    }
```

`usury_rates` y `audit_log` no tienen llaves foráneas a propósito: la primera es un parámetro regulatorio por vigencia y la segunda debe sobrevivir aunque cambie lo que audita.

## Justificación

### Normalización

El modelo está en tercera forma normal en lo transaccional:

1. El pago no guarda cuánto fue a capital o interés. Eso vive en `payment_allocations`, una fila por concepto y cuota, así un pago parcial se explica solo.
2. La contabilidad separa cabecera (`journal_entries`) y movimientos (`journal_lines`), con las cuentas PUC (búsqueda realizada: Plan Único de Cuentas para comerciantes, [puc.com.co](https://puc.com.co/5199)) en su propio catálogo.
3. La tasa de usura (búsqueda realizada: tope legal de interés, 1,5 veces el interés bancario corriente, [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/10116342/)) es un dato por vigencia, no una columna repetida en cada crédito.

Hay desnormalización controlada: `loans.outstanding_principal` y las columnas `*_paid` de `installments` se pueden recalcular desde las aplicaciones. Se guardan para no sumar todo el historial en cada consulta, se actualizan en la misma transacción del pago y la conciliación diaria las compara contra el origen.

### Tipos de datos para pesos colombianos

| Dato | Tipo | Razón |
| --- | --- | --- |
| Dinero | `NUMERIC(18,2)` | Aritmética decimal exacta. Aguanta hasta 9.999.999.999.999.999,99 |
| Tasas | `NUMERIC(9,6)` en porcentaje | La usura se certifica con 2 decimales, 6 dejan margen para tasas convertidas |
| Fechas de negocio | `DATE` | Vencimientos y causación son días calendario en Colombia |
| Marcas de tiempo | `TIMESTAMPTZ` | Auditoría sin ambigüedad de zona horaria |
| Estados y catálogos cerrados | `ENUM` | La base rechaza valores inválidos |

En Python todo el dinero es `Decimal` y se redondea a 2 decimales con `ROUND_HALF_UP`.

### Integridad en la base, no solo en la aplicación

1. `uq_payments_method_reference`: índice único parcial sobre `(method, reference)` para pagos aplicados.
2. Disparador diferido que rechaza comprobantes descuadrados al hacer `COMMIT`.
3. Disparadores que impiden `UPDATE` y `DELETE` sobre comprobantes, movimientos y bitácora. Se corrige con reversos.
4. `CHECK` para que ninguna cuota quede pagada por encima de lo programado.
5. Restricción de exclusión para que dos vigencias de usura no se crucen.

### Particionamiento

No está implementado porque con pocos miles de créditos no aporta y complica las llaves únicas. El plan cuando el volumen lo pida:

| Tabla | Estrategia | Cuándo |
| --- | --- | --- |
| `interest_accruals` | `RANGE` mensual por `accrual_date` | Es la que más crece: una fila por crédito por día |
| `journal_entries`, `journal_lines` | `RANGE` mensual por fecha del comprobante | Permite archivar ejercicios cerrados |
| `audit_log` | `RANGE` anual | Retención larga con poca consulta |

`payments` no se particionaría por fecha: PostgreSQL exige que un índice único incluya la llave de partición, y eso rompería la unicidad global de la referencia.

## Preguntas conceptuales

### a) Por qué `NUMERIC(18,2)` y no `FLOAT`

`FLOAT` guarda números en binario y la mayoría de decimales (0,1 por ejemplo) no tienen representación exacta. Resultados obtenidos en PostgreSQL 16:

| Expresión | Con `float8` o `real` | Con `numeric` |
| --- | --- | --- |
| `0.1 + 0.2` | `0.30000000000000004` | `0.3` |
| Sumar 0,10 un millón de veces | `100000.00000133288` | `100000.00` |
| Guardar `20000000.01` en `real` | `2e+07` (se pierde el centavo) | `20000000.01` |
| Redondear 1,005 a centavos (`round(x*100)/100`) | `1.00` | `1.01` |

El último caso es el peligroso: 1,005 se almacena como 1,00499999999999989..., entonces redondea hacia abajo. En una cartera eso se vuelve un descuadre entre el plan de pagos, el recaudo y la contabilidad que nadie puede explicar.

### b) Concurrencia: pago simultáneo por PSE y corresponsal

PSE (búsqueda realizada: Pagos Seguros en Línea, botón de ACH Colombia que debita directo de la cuenta bancaria, [Banco de la República](https://repositorio.banrep.gov.co/bitstreams/3b0d217b-5f95-4b09-b41d-3302b7d9e22e/download)) y el corresponsal (búsqueda realizada: comercio que recauda y atiende por cuenta de un banco, [Superfinanciera](https://www.superfinanciera.gov.co/11265)) pueden avisar el pago al mismo tiempo. Se combinan cuatro cosas:

1. **Bloqueo pesimista del crédito.** `SELECT ... FOR UPDATE` sobre la fila de `loans` antes de leer saldos. El segundo pago espera a que el primero haga `COMMIT` y lee los saldos ya actualizados.
2. **Una sola transacción** para pago, aplicaciones, saldos, causación y comprobante. O queda todo o nada.
3. **Idempotencia en la base.** El índice único `(method, reference)` protege incluso si dos procesos llegan con la misma referencia a créditos distintos.
4. **Respuesta idempotente.** Un reintento con la misma referencia y el mismo valor devuelve el pago original con `200`, no crea otro.

Si PSE y el corresponsal envían dos pagos reales (referencias distintas) para la misma cuota, ambos se registran, pero en orden: el primero cubre la cuota y el segundo se aplica a la siguiente o a capital. La cuota nunca se abona dos veces.

Alternativas descartadas: bloqueo optimista con columna de versión (obliga a reintentar justo en el pico de recaudo) y aislamiento `SERIALIZABLE` (mismo problema, errores de serialización). Como el conflicto es por crédito, el bloqueo de una fila es barato.

La prueba `test_concurrent_callbacks_apply_the_payment_once` lanza cuatro hilos con la misma referencia: un `201` y tres `200`.

### c) Partida doble

Todo hecho económico afecta al menos dos cuentas y la suma de débitos es igual a la suma de créditos. En el modelo:

1. `journal_entries` es el comprobante (tipo, fecha, crédito, pago que lo origina).
2. `journal_lines` son los movimientos, cada uno con débito o crédito, nunca ambos.
3. Un disparador diferido valida `SUM(debit) = SUM(credit)` por comprobante.

Cuentas PUC usadas (PUC comercial, Decreto 2650 de 1993):

| Código | Cuenta | Naturaleza |
| --- | --- | --- |
| 111005 | Bancos, moneda nacional | Débito |
| 137010 | Préstamos a particulares con garantía personal | Débito |
| 13451001 | Intereses corrientes por cobrar (auxiliar de 134510) | Débito |
| 13451002 | Intereses de mora por cobrar (auxiliar de 134510) | Débito |
| 138095 | Costas judiciales por cobrar | Débito |
| 281505 | Seguros recaudados para terceros | Crédito |
| 41502001 | Ingresos por intereses corrientes (auxiliar de 415020) | Crédito |
| 41502002 | Ingresos por intereses de mora (auxiliar de 415020) | Crédito |
| 429505 | Aprovechamientos y otros cobros | Crédito |

Si la entidad fuera vigilada por la Superintendencia Financiera, el catálogo sería el CUIF (búsqueda realizada: Catálogo Único de Información Financiera con Fines de Supervisión, [Circular Externa 010 de 2026](https://www.cerlatam.com/wp-content//uploads/2026/10/ce010_26.pdf)) y no el PUC comercial. El diseño lo soporta cambiando la tabla `accounts` y el mapa de cuentas en `app/services/accounting.py`.
