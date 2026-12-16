# Taller Data Platform

Proyecto didáctico de ingeniería de datos sobre una red de talleres mecánicos:
un generador de datos simulados y una plataforma metadata-driven con
arquitectura medallion (bronze, silver, gold) que los procesa.

| Carpeta | Qué contiene |
|---|---|
| `data-sim/` | Generador: simula el negocio y publica 31 tablas desde 8 sistemas origen |
| `data-platform/airflow/` | Imagen de Airflow (Java, PySpark, Delta, S3) y los DAGs |
| `data-platform/control/` | SQL de la base de datos de control |
| `data-platform/ejemplos/` | Scripts sueltos de prueba |
| `compose/` | Levanta los orígenes y la plataforma |

## Arrancar

Desde la raíz del repositorio:

```bash
cp compose/.env.example compose/.env     # y rellena los valores
docker compose -f compose/docker-compose.yml up -d --build
```

| Servicio | Dirección |
|---|---|
| Airflow | http://localhost:8081 |
| Kafka UI | http://localhost:8080 |
| RustFS (consola) | http://localhost:9001/rustfs/console/ |
| Postgres de los orígenes (`talleres`) | `localhost:5432` |
| Postgres de la plataforma (`control`) | `localhost:5434` |

El generador se lanza desde Airflow con el DAG `generar_datos`. Para usarlo a
mano, ver `data-sim/README.md`.
