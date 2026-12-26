# Parte 3: Arquitectura AWS

## 3.1 Diagrama

```mermaid
flowchart TB
    channels["Canales y pasarela PSE"]
    waf["AWS WAF"]
    scheduler["EventBridge Scheduler"]

    subgraph vpc["VPC, dos zonas de disponibilidad"]
        subgraph public["Subredes públicas (AZ a y AZ b)"]
            alb["Application Load Balancer\nTLS con certificado de ACM"]
            nat["NAT Gateway por zona"]
        end
        subgraph app["Subredes privadas de aplicación (AZ a y AZ b)"]
            api["ECS Fargate\nFlask con Gunicorn, mínimo 2 tareas"]
            jobs["Tareas programadas\naccrue y reconcile"]
        end
        subgraph data["Subredes privadas de datos (AZ a y AZ b)"]
            primary[("RDS PostgreSQL primaria")]
            standby[("RDS standby Multi-AZ")]
        end
    end

    s3[("S3\nextractos y reportes PDF")]
    secrets["Secrets Manager"]
    logs["CloudWatch\nlogs, métricas y alarmas"]
    sns["SNS\ncorreo o chat del equipo"]

    channels -->|HTTPS| waf --> alb
    alb -->|8000| api
    api -->|5432 con TLS| primary
    primary -. "replicación síncrona" .-> standby
    scheduler --> jobs
    jobs --> primary
    api --> secrets
    api --> s3
    api --> logs
    jobs --> logs
    logs --> sns
```

| Componente | Decisión | Motivo |
| --- | --- | --- |
| ECS Fargate | Sin servidores que parchar, escala por tarea | El equipo opera la aplicación, no máquinas |
| Gunicorn | 2 workers y 4 hilos por tarea de 0,5 vCPU | La API espera sobre todo a la base de datos |
| ALB | HTTPS 443 con política TLS 1.2 y 1.3, `/health` como verificación | `/health` consulta la base, así no recibe tráfico una tarea sin conexión |
| RDS Multi-AZ | Primaria y standby en zonas distintas, sin acceso público | Conmutación automática sin cambiar la cadena de conexión |
| S3 | Privado, cifrado con KMS, versionado, descargas con URL prefirmada | Los PDF no pasan por la base ni quedan públicos |
| Secrets Manager | La cadena de conexión se inyecta al arrancar la tarea | No hay credenciales en la imagen ni en el repositorio |
| CloudWatch | Logs JSON, filtros de métrica y alarmas | Un mismo formato para API y tareas programadas |
| EventBridge Scheduler | Causación 00:30 y conciliación 01:30, hora de Colombia | Corre los siete días, incluidos festivos |

La API de hoy devuelve el extracto como JSON. La generación de PDF y su carga a S3 no está implementada.

Alarmas mínimas: errores 5xx del ALB, latencia p95, CPU, conexiones y espacio de RDS, `unhandled_error`, `daily_close_failed`, `reconciliation_mismatch` y ausencia de `daily_close_finished` en 24 horas.

## 3.2 Infraestructura como código

Está en [`infra/main.tf`](../infra/main.tf): task definition con variables y secretos, RDS con cifrado y respaldos automáticos, grupos de seguridad ALB → ECS → RDS, ALB con HTTPS y las tareas programadas. La VPC, las subredes, el certificado y la imagen entran como variables.

`terraform validate` pasa (Terraform 1.17.3, proveedor aws 6.75.0), igual que un plan simulado con `terraform test` y proveedores falsos. No se ha corrido `plan` ni `apply` contra una cuenta real de AWS. La contraseña de la base la genera Terraform y queda en el estado, así que el estado debe vivir en un backend S3 cifrado y con acceso restringido.

## 3.3 Preguntas

### Pipeline CI/CD

| Etapa | Qué hace | Si falla |
| --- | --- | --- |
| 1. Lint | `ruff check` | No avanza |
| 2. Tests | `pytest` contra PostgreSQL 16, incluye la comparación del script SQL con las migraciones | No avanza |
| 3. Seguridad | Auditoría de dependencias, escaneo de la imagen y de secretos | No avanza |
| 4. Build | Imagen Docker etiquetada con el SHA del commit, a ECR con etiquetas inmutables | No avanza |
| 5. Deploy a staging | `terraform apply`, tarea única `flask db upgrade`, actualización del servicio y pruebas de humo | Circuit breaker devuelve la versión anterior |
| 6. Promoción a producción | Aprobación manual y la misma imagen (mismo digest), sin reconstruir | Rollback a la task definition anterior |

GitHub se autentica en AWS con OIDC, sin llaves de larga vida. Las migraciones deben ser compatibles hacia atrás (primero agregar, después quitar) porque durante el despliegue conviven las dos versiones.

El flujo incluido en `.github/workflows/ci.yml` cubre lint, tests y build. Seguridad, publicación y despliegue quedan descritos aquí.

### Respaldos con RPO menor a 1 hora y RTO menor a 4 horas

1. **Respaldos automáticos con recuperación a un punto en el tiempo**, retención de 35 días. RDS sube los logs de transacciones cada 5 minutos, así el RPO queda en minutos.
2. **Multi-AZ** para la falla de una instancia o zona: conmuta en uno o dos minutos y sin pérdida de datos confirmados.
3. **Réplica de los respaldos a otra región** para la caída de una región completa.
4. **AWS Backup con Vault Lock** para copias que nadie pueda borrar, ni un administrador comprometido.
5. **RTO:** la infraestructura se recrea con Terraform, se restaura a un punto en el tiempo (crea una instancia nueva), se actualiza el secreto y se redespliega.
6. **Simulacro trimestral** de restauración midiendo tiempos. Sin esa medición el RTO es una suposición.

Un error lógico (un despliegue que escribe datos malos) no lo resuelve Multi-AZ porque el standby replica el error. Ahí se restaura en una instancia paralela, se compara y se corrige producción con reversos y bitácora.

### Escalar 10x en cierre de mes

1. **Aplicación:** auto scaling por solicitudes por destino y CPU, más escalado programado antes del cierre, porque el pico se conoce de antemano.
2. **Callbacks de pago:** recibirlos en una cola SQS FIFO agrupada por crédito. Absorbe el pico, reintenta sin perder mensajes y mantiene el orden por crédito. La deduplicación de la cola solo cubre 5 minutos, así que la garantía sigue siendo el índice único.
3. **Concurrencia:** el bloqueo es por crédito, entonces pagos de créditos distintos no se esperan entre sí.
4. **Conexiones:** hoy cada tarea usa hasta 8 (2 workers por 4 hilos). Con muchas tareas conviene RDS Proxy, validando que no fije sesiones.
5. **Base de datos:** subir la instancia antes del cierre y mandar extractos y reportes a una réplica de lectura. Los pagos siempre van a la primaria por el retraso de replicación.
6. **Cierre diario:** repartir los créditos por rangos en varias tareas y particionar `interest_accruals`.
7. **Prueba de carga** con k6 o Locust antes del primer cierre real.

### Seguridad para datos financieros

**Cifrado**

1. TLS en el ALB y entre la aplicación y RDS (`rds.force_ssl` y `sslmode=require`; en producción `verify-full` con la CA de RDS).
2. KMS con rotación para RDS, sus respaldos, S3 y secretos.

**Acceso**

1. La API no tiene autenticación todavía. Antes de salir a producción: OAuth2 o JWT con roles para canales y usuarios, y firma verificada en los callbacks de PSE (búsqueda realizada: Pagos Seguros en Línea, botón de ACH Colombia que debita directo de la cuenta bancaria, [Banco de la República](https://repositorio.banrep.gov.co/bitstreams/3b0d217b-5f95-4b09-b41d-3302b7d9e22e/download)).
2. WAF con límite de solicitudes.
3. Usuario de aplicación sin permisos de DDL, distinto del usuario de migraciones. El snippet usa el usuario maestro y eso hay que cambiarlo.

**Auditoría**

1. Contabilidad y bitácora inmutables en la base.
2. CloudTrail, logs de PostgreSQL con pgaudit y VPC Flow Logs.
3. Logs sin nombres ni documentos, solo identificadores y valores.

**Cumplimiento**

1. Ley 1581 de 2012 (datos personales) y Ley 1266 de 2008 (habeas data financiero; búsqueda realizada: regula la información crediticia en bases de datos, [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=34488)).
2. Si la entidad es vigilada: Circular Externa 007 de 2018 (ciberseguridad) y 005 de 2019 (computación en la nube) de la Superintendencia Financiera.
3. Conservación de libros y soportes por 10 años (régimen general del comerciante, artículo 28 de la Ley 962 de 2005; búsqueda realizada: [DIAN](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_20796_2006.htm)). Las entidades financieras tienen además una regla propia ([Superfinanciera](https://www.superfinanciera.gov.co/publicaciones/15849/normativanormativa-generalboletin-juridico-superintendencia-financieraboletin-juridico-no-conservacion-de-archivos-entidades-financieras-15849/)).
