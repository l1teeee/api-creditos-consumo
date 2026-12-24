# Parte 4: Conocimiento contable y matemática financiera

## 4.1 Preguntas teóricas

### a) Tasa nominal y efectiva

La tasa **nominal** es una referencia anual que no incluye capitalización. "24% NMV" (búsqueda realizada: nominal mes vencido, [simulador de tasas de la Superfinanciera](https://www.superfinanciera.gov.co/61554)) significa 24% dividido en 12 periodos de un mes, con interés que se liquida al final de cada mes. La tasa **efectiva anual** (EA) es lo que realmente se paga en el año cuando cada periodo capitaliza.

Conversión de 24% NMV a EA:

1. Tasa periódica: `i = 0,24 / 12 = 0,02` (2% mensual vencido).
2. Capitalizar 12 meses: `(1 + 0,02)^12 = 1,268241794562545`.
3. Restar el capital: `EA = 1,268241794562545 - 1 = 26,824179%`.

El camino inverso: `i = (1 + EA)^(1/12) - 1`.

### b) Interés simple y compuesto

| | Simple | Compuesto |
| --- | --- | --- |
| Base de cálculo | Siempre el capital inicial | Capital más intereses acumulados |
| Fórmula | `I = P * i * n` | `M = P * (1 + i)^n` |
| Crecimiento | Lineal | Exponencial |

En crédito de consumo en Colombia se usa **interés compuesto** para definir la tasa y la cuota: las entidades deben informar tasas efectivas anuales y la cuota fija sale de la fórmula de anualidad. Como cada mes se paga el interés causado, en un crédito al día no se acumula interés sobre interés: se liquida sobre el saldo de capital.

La mora, en cambio, se liquida de forma simple por días sobre el capital vencido. No se cobra interés sobre intereses atrasados, porque el artículo 886 del Código de Comercio (anatocismo; búsqueda realizada: [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/19016)) solo lo permite en condiciones especiales.

### c) Partida doble y asientos

Los códigos son del PUC (búsqueda realizada: Plan Único de Cuentas para comerciantes, [puc.com.co](https://puc.com.co/5199)).

Partida doble: cada operación se registra con débitos y créditos por el mismo valor, de modo que la ecuación Activo = Pasivo + Patrimonio se mantiene.

Ejemplo con un desembolso de $10.000.000 (24% NMV, 12 meses, cuota fija de $945.595,97).

**(a) Desembolso**

| Código | Cuenta | Débito | Crédito |
| --- | --- | --- | --- |
| 137010 | Préstamos a particulares, garantía personal | 10.000.000,00 | |
| 111005 | Bancos | | 10.000.000,00 |

**(b) Causación del primer mes**

| Código | Cuenta | Débito | Crédito |
| --- | --- | --- | --- |
| 13451001 | Intereses corrientes por cobrar | 200.000,00 | |
| 41502001 | Ingresos por intereses corrientes | | 200.000,00 |

**(c) Recaudo de la primera cuota**

| Código | Cuenta | Débito | Crédito |
| --- | --- | --- | --- |
| 111005 | Bancos | 945.595,97 | |
| 13451001 | Intereses corrientes por cobrar | | 200.000,00 |
| 137010 | Préstamos a particulares, garantía personal | | 745.595,97 |

El recaudo no vuelve a tocar el ingreso: el ingreso ya se reconoció al causar.

En la API la causación es diaria (no un solo asiento mensual), así el corte de cualquier día es correcto y un pago a mitad de mes no necesita ajustes.

### d) Provisión de cartera

La provisión (deterioro) reconoce la pérdida que se espera de la cartera antes de que ocurra. Se registra como gasto y como menor valor del activo.

Para entidades vigiladas por la Superintendencia Financiera (Capítulo XXXI, SIAR, de la Circular Básica Contable y Financiera; búsqueda realizada: [Circular Externa 026 de 2022](https://ambitojuridico.com/sites/default/files/2022-12/CircularExterna-026-22-Superfinanciera.pdf)):

1. Se califica cada crédito. Las categorías de reporte son A a E y los modelos de referencia usan AA, A, BB, B, CC e incumplimiento.
2. En consumo se calcula la pérdida esperada: `PE = PI * Exposición * PDI` (probabilidad de incumplimiento, saldo expuesto y pérdida dado el incumplimiento), con el ajuste por plazo del modelo vigente.
3. La causación de intereses de consumo se suspende cuando la mora supera dos meses. Lo causado y no recaudado se provisiona y lo nuevo va a cuentas de orden.

Para una empresa no vigilada se aplica el deterioro por pérdidas esperadas de NIIF 9 (tres etapas según el deterioro del riesgo).

Cómo modelarlo en el sistema:

1. Tabla `loan_provisions`: crédito, periodo, calificación, exposición, PI, PDI, valor de la provisión y comprobante. Una fila por crédito y mes, sin sobrescribir.
2. Proceso de cierre mensual que calcula la provisión requerida y registra solo la diferencia contra la anterior.
3. Parámetros PI y PDI en tabla con vigencias, igual que la usura.

| Movimiento | Débito | Crédito |
| --- | --- | --- |
| Aumenta la provisión | 519910 Gasto provisión deudores | 139965 Provisión préstamos a particulares |
| Se libera provisión de periodos anteriores | 139965 | 425035 Reintegro de provisiones |

Esta tabla y el proceso no están implementados: la prueba los pide como explicación.

### e) Contabilidad de causación y de caja

| | Causación | Caja |
| --- | --- | --- |
| Ingreso | Cuando se gana | Cuando entra el dinero |
| Gasto | Cuando se incurre | Cuando sale el dinero |

En Colombia la contabilidad oficial es de causación (devengo). Los intereses se causan aunque no se hayan pagado porque el derecho a cobrarlos ya nació con el paso del tiempo: si solo se registraran al recaudo, el estado de resultados mostraría menos ingreso en meses de mora, el balance ocultaría una cuenta por cobrar y los periodos no serían comparables. El riesgo de no cobrarlos se refleja con la provisión y con la suspensión de causación, no dejando de registrarlos.

### f) Tasa de usura

1. La certifica la **Superintendencia Financiera** a partir del interés bancario corriente: usura = 1,5 veces el IBC (búsqueda realizada: [certificación de la Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/10116342/)) (artículo 884 del Código de Comercio y artículo 305 del Código Penal).
2. Para consumo y ordinario se certifica **cada mes**. La nota del enunciado dice trimestral, hoy no es así. Por ejemplo, diciembre de 2026 es 29,27% EA y noviembre fue 28,34% EA.
3. Consecuencias de superarla: el acreedor pierde los intereses cobrados en exceso y además una suma igual (artículo 72 de la Ley 45 de 1990; búsqueda realizada: [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/19130)), puede perder todos los intereses (artículo 884 del Código de Comercio; búsqueda realizada: [Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/18757)) y la usura es delito con prisión de 32 a 90 meses y multa (artículo 305 del Código Penal).

En el sistema la usura es una tabla con vigencias. El originador valida la tasa EA contra la vigencia del día del desembolso y la mora se topa con la usura de cada día.

## 4.2 Ejercicio de amortización

Crédito de $20.000.000, 24% NMV, 12 meses, cuota fija, desembolso el 1 de marzo de 2026.

Cuota: `C = P * [i(1+i)^n] / [(1+i)^n - 1]` con `P = 20.000.000`, `i = 0,02`, `n = 12`, entonces `C = 1.891.191,93`.

| N | Vencimiento | Cuota | Interés | Capital | Saldo |
| ---: | --- | ---: | ---: | ---: | ---: |
| 0 | 2026-03-01 | | | | 20.000.000,00 |
| 1 | 2026-04-01 | 1.891.191,93 | 400.000,00 | 1.491.191,93 | 18.508.808,07 |
| 2 | 2026-05-01 | 1.891.191,93 | 370.176,16 | 1.521.015,77 | 16.987.792,30 |
| 3 | 2026-06-01 | 1.891.191,93 | 339.755,85 | 1.551.436,08 | 15.436.356,22 |
| 4 | 2026-07-01 | 1.891.191,93 | 308.727,12 | 1.582.464,81 | 13.853.891,41 |
| 5 | 2026-08-01 | 1.891.191,93 | 277.077,83 | 1.614.114,10 | 12.239.777,31 |
| 6 | 2026-09-01 | 1.891.191,93 | 244.795,55 | 1.646.396,38 | 10.593.380,93 |
| 7 | 2026-10-01 | 1.891.191,93 | 211.867,62 | 1.679.324,31 | 8.914.056,62 |
| 8 | 2026-11-01 | 1.891.191,93 | 178.281,13 | 1.712.910,80 | 7.201.145,82 |
| 9 | 2026-12-01 | 1.891.191,93 | 144.022,92 | 1.747.169,01 | 5.453.976,81 |
| 10 | 2027-01-01 | 1.891.191,93 | 109.079,54 | 1.782.112,39 | 3.671.864,42 |
| 11 | 2027-02-01 | 1.891.191,93 | 73.437,29 | 1.817.754,64 | 1.854.109,78 |
| 12 | 2027-03-01 | 1.891.191,98 | 37.082,20 | 1.854.109,78 | 0,00 |

La última cuota absorbe 5 centavos de redondeo para que el saldo cierre en cero.

**Total de intereses:** $2.694.303,21.

**Tasa EA y usura:** `(1,02)^12 - 1 = 26,824179% EA`. Está por debajo de la usura supuesta de 27,62% EA, así que el crédito se puede otorgar.

**Mora de la cuota 6 pagada 15 días tarde**

1. Tasa de mora pactada: `26,824179% * 1,5 = 40,236269% EA`.
2. Supera la usura, entonces se cobra el tope: `27,62% EA`.
3. Equivalente mensual: `(1,2762)^(1/12) - 1 = 2,053185%`. Diario: `2,053185% / 30 = 0,06843949%`.
4. Base: capital vencido de la cuota, `1.646.396,38`.
5. Interés de mora: `1.646.396,38 * 0,0006843949 * 15 = 16.901,78`.

El pago del 16 de septiembre es de $1.908.093,71: mora 16.901,78, interés corriente 244.795,55 y capital 1.646.396,38. Está probado en `test_sixth_installment_paid_fifteen_days_late`.

Dos lecturas distintas del enunciado darían otro valor, y conviene saber por qué no se usan:

| Lectura | Valor | Problema |
| --- | ---: | --- |
| Mora sobre la cuota completa | 19.414,83 | Cobra mora sobre interés atrasado (interés sobre interés) |
| Multiplicar la tasa mensual por 1,5 (3% mensual) | 24.695,95 | 3% mensual es 42,58% EA, supera la usura |

**Asientos del desembolso**

| Código | Cuenta | Débito | Crédito |
| --- | --- | ---: | ---: |
| 137010 | Préstamos a particulares, garantía personal | 20.000.000,00 | |
| 111005 | Bancos | | 20.000.000,00 |

**Asientos del primer recaudo** (1 de abril, con la causación del mes ya registrada: débito 13451001 y crédito 41502001 por 400.000,00)

| Código | Cuenta | Débito | Crédito |
| --- | --- | ---: | ---: |
| 111005 | Bancos | 1.891.191,93 | |
| 13451001 | Intereses corrientes por cobrar | | 400.000,00 |
| 137010 | Préstamos a particulares, garantía personal | | 1.491.191,93 |
