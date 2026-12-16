# Generador de datos simulados — red de talleres mecánicos (v2)

Simula un **mundo verdadero** (talleres, plantilla, clientes, vehículos, citas,
órdenes de trabajo, stock, compras, facturas, telemetría) que avanza día a día.
En cada ciclo, cada uno de los **8 sistemas origen** publica *su* vista de ese
mundo, con sus propios ids, formatos y errores. Resultado: **31 tablas bronze**
con integridad referencial real entre sistemas, pensadas para alimentar una
plataforma medallion metadata-driven.

La coherencia nace del mundo (un mecánico solo trabaja en su taller y el día que
ficha, una pieza consumida sale del stock, una factura suma sus líneas...). La
suciedad la añade cada origen al publicar, y cada caso provocado queda anotado
en `out/ground_truth.jsonl` con lo que tu pipeline debería hacer.

El catálogo completo (entidades, relaciones, reglas de negocio y casos de
prueba) está en el documento "Catálogo de datos simulados — red de talleres".

## Sistemas origen y dónde escriben

| Sistema | Qué es | source_type | Salida (sink csv) | Sink live |
|---|---|---|---|---|
| `crm` | CRM del taller | DB incremental (`updated_at`) | `out/db/crm/<tabla>/<tabla>_<batch>.csv` | Postgres, esquema `crm` |
| `dms` | Gestión de taller (OTs) | DB incremental (`fecha_modificacion`) | `out/db/dms/...` | Postgres, esquema `dms` |
| `app` | App de citas | Streaming | `out/stream/app/<tabla>/<tabla>_<batch>.jsonl` | Kafka `app.<tabla>` |
| `tel` | Telemática OBD | Streaming (alto volumen) | `out/stream/tel/...` | Kafka `tel.<tabla>` |
| `inv` | Recambios y compras (SaaS) | API con cursor | `out/api/inv/<tabla>/batch=<batch>/page_NNNN.json` | (siempre fichero) |
| `erp` | ERP / facturación | SFTP, `;` y latin-1 | `out/sftp/erp/in/<tabla>_<batch>.csv` | (siempre fichero) |
| `hr` | RRHH y turnos | SFTP | `out/sftp/hr/in/...` | (siempre fichero) |
| `ref` | Maestro corporativo | SFTP, full | `out/sftp/ref/in/...` | (siempre fichero) |

`python simulator.py catalog` exporta `catalog/control_entity_seed.csv`: una fila
por tabla bronze con `source_type`, `load_type`, `watermark_column`,
`key_columns`, `entity_role`, `feeds_entity`, `load_level` y el mapa de FKs. Es
la semilla de `CONTROL_ENTITY`.

## Uso

Todos los comandos se ejecutan desde esta carpeta (`data-sim/`).

```bash
pip install -r requirements.txt

python simulator.py run --cycles 4                     # 4 semanas (≈2-3 s)
python simulator.py run --cycles 1 --outage dms        # el DMS no entrega este ciclo
python simulator.py run --cycles 3 --outage erp:2      # el ERP cae en el 2º ciclo de esta ejecución
python simulator.py reset                              # borra out/ (estado incluido)
python simulator.py run --help                         # todos los parámetros
```

Cada `run` continúa desde `out/state.pkl`. `--seed`, `--scale` y `--talleres`
solo cuentan al crear el mundo. Con la escala por defecto (3 talleres, ~3.000
clientes, ~5.700 vehículos) un ciclo semanal produce ~250 OTs, ~1.100 líneas,
~800 eventos de cita, ~14.000 lecturas de telemetría.

El ciclo 1 publica la **carga inicial** de todos los maestros (lo que ya existía
en los sistemas) y la primera semana de actividad; la actividad tarda un ciclo en
alcanzar su ritmo normal porque las citas se piden con días de antelación.

Contra Postgres + Kafka reales (desde la raíz del repo, `docker compose -f compose/docker-compose.yml up -d`):

```bash
python simulator.py run --cycles 1 --sink live \
    --postgres-dsn "postgresql://sim:sim@localhost:5432/talleres" \
    --kafka-bootstrap localhost:9092
```

## Salidas de control

- `out/ground_truth.jsonl`: un registro por caso provocado (`type`, ids, `expect`).
- `out/validation.jsonl`: comprobaciones de coherencia del mundo por ciclo. Deben
  dar **0 errores**; si no, es un bug del simulador, no un caso de prueba.

## Casos de prueba que provoca

Identidad y SCD (heredados de la v1 y ampliados): altas simultáneas CRM+app,
altas solo en un origen, cliente de la app que se da de alta en el CRM al ir al
taller (debe casar con el mismo `_mk`), corrección de nombre y email (type1),
cambios de estado y abandono (type2), violación type0 de fecha de nacimiento y de
matriculación, cambio de titular de vehículo (type2), subida de precio de pieza
(type2), cambio de taller de un mecánico (type2), borrado lógico en CRM.

Calidad y llegada: caída de cualquier origen (`--outage`), fichero SFTP vacío,
columna nueva en la API (`eco_label` desde el ciclo 4), eventos duplicados y
desordenados, evento de cita que llega un ciclo tarde, VIN mal tecleado (CRM y
dispositivo), matrícula en varios formatos, NIF inválido, total de factura
incoherente, factura con OT inexistente, km de entrada que retroceden, fichaje
sin salida, telemetría con sensores a 0 o fecha futura.

## Estructura del código

```
simulator.py            CLI: run / catalog / reset
generator/reference.py  datos de referencia (talleres, modelos, operaciones con baremo, DTC, piezas, proveedores)
generator/world.py      mundo verdadero + simulación diaria (citas, OTs, stock, facturas, telemetría...)
generator/publish.py    vista de cada sistema: ids de negocio, formatos y suciedad
generator/catalog.py    catálogo de las 31 tablas bronze (semilla de CONTROL_ENTITY)
generator/sinks.py      escritura por tipo de origen (CSV, JSONL, páginas API, Postgres, Kafka)
generator/validate.py   comprobaciones de coherencia del mundo
_legacy_v1/             versión anterior del generador y su salida, por si la necesitas
```
