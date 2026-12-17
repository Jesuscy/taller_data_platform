
import os 
import psycopg2
from psycopg2.extras import RealDictCursor


def get_conn_uri(conn_id: str) -> str:
    try:
        from airflow.hooks.base import BaseHook
        return BaseHook.get_connection(conn_id).get_uri()
    except Exception:
        return os.environ[f"AIRFLOW_CONN_{conn_id.upper()}"]
    
class ControlRepository:

    def __init__(self, conn_id = "control_db"):
        self.conn_uri = get_conn_uri(conn_id)


    def _query_data(self, sql: str, params: tuple | None = None) -> list[dict]:
        conn = psycopg2.connect(self.conn_uri)
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params)
                return cur.fetchall()
        finally:
            conn.close()

    def _execute_query(self, query: str, params: tuple | None = None):
        conn = psycopg2.connect(self.conn_uri)
        try:
            with conn.cursor() as cursor:
                cursor.execute(query, params)
                conn.commit()
        finally:
            conn.close()

    def start_run(self, entity_id: str, run_id: str):
        # Implement logic to start a run in the control repository
        pass    

    def end_run(self, entity_id: str, run_id: str):
        # Implement logic to end a run in the control repository
        pass

    def log_error(self, entity_id: str, run_id: str, error_message: str):
        # Implement logic to log an error in the control repository
        pass

    def get_entity_by_id(self, entity_id: str):
        try:
            query =  "SELECT * FROM control_entity WHERE entity_id = %s"
            return self._query_data(query, (entity_id,))
        except Exception as e:
            print(f"Error occurred while fetching entity by ID: {e}")
            return None 

    def get_bronze_entities(self):
        try:
            query = "SELECT * FROM control_entity WHERE layer = 'bronze'"
            return self._query_data(query)
        except Exception as e:
            print(f"Error occurred while fetching bronze entities: {e}")
            return None
    
    def get_silver_entities(self):
        try:
            query = "SELECT * FROM control_entity WHERE layer = 'silver'"
            return self._query_data(query)
        except Exception as e:
            print(f"Error occurred while fetching silver entities: {e}")
            return None

    def get_gold_entities(self):
        try:
            query = "SELECT * FROM control_entity WHERE layer = 'gold'"
            return self._query_data(query)
        except Exception as e:
            print(f"Error occurred while fetching gold entities: {e}")
            return None

    def get_entity_watermark(self,  entity_id: str):
        try:
            query = "SELECT watermark_column, watermark_value FROM control_entity WHERE entity_id = %s"
            return self._query_data(query, (entity_id,))
        except Exception as e:
            print(f"Error occurred while fetching entity watermark: {e}")
            return None

    def get_entity_key_columns(self, entity_id: str):
        try:
            query = "SELECT key_columns FROM control_entity WHERE entity_id = %s"
            return self._query_data(query, (entity_id,))
        except Exception as e:
            print(f"Error occurred while fetching entity key columns: {e}")
            return None
