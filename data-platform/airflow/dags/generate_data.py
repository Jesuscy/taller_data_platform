from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

with DAG(
    dag_id="generar_datos",
    schedule="@weekly",                  # una vez a la semana
    start_date=datetime(2026, 12, 15),   # desde cuándo cuenta
    catchup=False,                       # no recupera todos los días perdidos
    max_active_runs=1,                   # nunca dos ciclos a la vez
):
    BashOperator(                        # una tarea que ejecuta un comando
        task_id="generar_ciclo",
        bash_command="python simulator.py run --cycles 1 --sink live",
        cwd="/opt/data-sim",             # carpeta desde la que se ejecuta
    )