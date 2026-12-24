# API de créditos de consumo

Prueba técnica de Desarrollador Full Stack IA. API REST en Flask sobre PostgreSQL para simular, desembolsar y recaudar créditos de consumo, con contabilidad por partida doble y reglas colombianas (usura, mora, orden de imputación, PUC).

Los términos propios de Colombia llevan entre paréntesis su significado y la fuente consultada la primera vez que aparecen en cada documento.

## Dónde está cada parte de la prueba

| Parte | Entregable |
| --- | --- |
| 1. Modelo de datos | [`docs/parte-1-modelo-datos.md`](docs/parte-1-modelo-datos.md), [`sql/schema.sql`](sql/schema.sql) |
| 2. API REST | [`app/`](app), [`migrations/`](migrations), [`tests/`](tests), [`docs/api.md`](docs/api.md), [`docs/openapi.yaml`](docs/openapi.yaml) |
| 3. Arquitectura AWS | [`docs/parte-3-arquitectura.md`](docs/parte-3-arquitectura.md), [`infra/main.tf`](infra/main.tf) |
| 4. Contabilidad y finanzas | [`docs/parte-4-finanzas.md`](docs/parte-4-finanzas.md) |
| 5. Debugging | [`docs/parte-5-debugging.md`](docs/parte-5-debugging.md), [`sql/checks/`](sql/checks), [`scripts/fix_data.py`](scripts/fix_data.py) |

## Requisitos

Python 3.12 y PostgreSQL 16 o 17. Con Docker no hace falta instalar ninguno.

## Correr con Docker

```bash
docker compose up --build
```

Aplica las migraciones, carga datos de ejemplo y deja la API en <http://localhost:8000/health>.

## Correr sin Docker (Windows, PowerShell)

1. Crear el usuario y la base (ajusta la versión de PostgreSQL, el servicio debe estar iniciado):

```powershell
$pg = "C:\Program Files\PostgreSQL\17\bin"
& "$pg\psql.exe" -U postgres -c "CREATE ROLE credits LOGIN PASSWORD 'credits' CREATEDB;"
& "$pg\createdb.exe" -U postgres -O credits credits
```

2. Entorno e instalación:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
(Get-Content .env.example) -replace ':5433', ':5432' | Set-Content .env
```

3. Migraciones, datos de ejemplo y servidor:

```powershell
flask db upgrade
flask seed
flask run
```

Si PowerShell bloquea la activación del entorno: `Set-ExecutionPolicy -Scope Process RemoteSigned`.

La API queda en <http://127.0.0.1:5000>. Gunicorn no corre en Windows, se usa en Docker.

En Linux o macOS los pasos son los mismos con `source .venv/bin/activate` y `sed 's/:5433/:5432/' .env.example > .env`.

## Pruebas

```bash
pytest
ruff check .
```

Son 40 pruebas (13 unitarias y 27 de integración) contra PostgreSQL real. Crean solas las bases `credits_test` y `credits_schema_test`, y **borran su esquema** en cada corrida, por eso el nombre debe terminar en `_test`.

## Comandos de operación

| Comando | Para qué |
| --- | --- |
| `flask seed` | Clientes de ejemplo y tasas de usura 2026 |
| `flask usury set --from 2027-01-01 --to 2027-01-31 --rate <EA>` | Registrar la usura certificada de un periodo |
| `flask accrue [--date AAAA-MM-DD]` | Cierre diario: causa intereses y actualiza estados (por defecto hasta ayer) |
| `flask reconcile` | Conciliación contable, termina con código 1 si hay diferencias |
| `flask legal-cost add --loan <id> --amount <valor> --description <texto>` | Cargar costas judiciales |
| `python -m scripts.fix_data --dry-run` | Ver qué corregiría el script de la Parte 5 |

**Importante:** `flask seed` carga la usura hasta el 31 de diciembre de 2026. Para desembolsar desde enero de 2027 hay que registrar la tasa certificada con `flask usury set`.

## Variables de entorno

| Variable | Por defecto | Uso |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+psycopg://credits:credits@localhost:5433/credits` | Base de la aplicación |
| `TEST_DATABASE_URL` | la misma con `credits_test` | Base de pruebas |
| `APP_TIMEZONE` | `America/Bogota` | Fecha de negocio |
| `MIN_CREDIT_SCORE` | `600` | El score debe ser mayor |
| `MAX_DEBT_RATIO` | `0.40` | Parte del ingreso que puede ir a cuotas |
| `LOG_LEVEL` | `INFO` | Logs JSON a stderr |

## Estructura

```
app/
  api/        blueprints, validación de entrada y serialización
  services/   casos de uso: desembolso, pagos, causación, extracto, conciliación, corrección
  domain/     matemática financiera pura, sin base de datos
  models/     modelos SQLAlchemy
migrations/   Alembic
sql/          script de creación y consultas de conciliación
scripts/      corrección de datos
tests/        unit/ e integration/
docs/         respuestas de cada parte y documentación de la API
infra/        Terraform
```

## Decisiones y supuestos

1. Dinero en `Decimal` y `NUMERIC(18,2)`, redondeo `ROUND_HALF_UP`. La última cuota absorbe los centavos.
2. La causación es diaria: el interés de cada cuota se reparte entre los días de su periodo y suma exacto.
3. La mora se liquida por días sobre el **capital** vencido, a 1,5 veces la tasa del crédito y con tope en la usura (búsqueda realizada: tope legal de interés, 1,5 veces el interés bancario corriente, [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/10116342/)) de cada día. No se cobra interés sobre interés.
4. El orden de imputación se aplica por concepto entre todas las cuotas vencidas.
5. Lo que sobra después de la siguiente cuota va a capital y reduce el valor de las cuotas, con el mismo plazo.
6. La usura se valida al desembolsar contra la tasa efectiva anual. El seguro no entra en ese cálculo.
7. No se corren vencimientos que caen en día no hábil.
8. Plan de cuentas PUC (búsqueda realizada: Plan Único de Cuentas para comerciantes, [puc.com.co](https://puc.com.co/5199)). Una entidad vigilada usaría el CUIF (búsqueda realizada: Catálogo Único de Información Financiera con Fines de Supervisión, [Circular Externa 010 de 2026](https://www.cerlatam.com/wp-content//uploads/2026/10/ce010_26.pdf)).
9. La aplicación usa las migraciones. `sql/schema.sql` es el mismo esquema en un solo archivo, verificado por una prueba.

## Limitaciones conocidas

1. **No hay autenticación ni autorización.** Es lo primero antes de cualquier uso real.
2. Los clientes no se crean por la API.
3. Pagar por adelantado cobra el interés completo de la siguiente cuota, no solo los días corridos. Si se adelantan varias cuotas en pagos separados, pasa con cada una.
4. No se suspende la causación a los dos meses de mora ni se calcula provisión (aplica a entidades vigiladas).
5. Reestructuración y castigo existen como estados, sin proceso que los use.
6. No se registran pagos con fecha anterior a movimientos ya contabilizados.
7. El abono extra no permite elegir reducir plazo en lugar de cuota.
8. No se generan PDF de extractos.
9. La calificación A a E usa solo días de mora, no los modelos de referencia de la Superintendencia.
