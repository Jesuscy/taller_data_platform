from pyspark.sql import SparkSession
from pyspark.sql import DataFrame
from pyspark.sql.functions import col
from pyspark.sql.types import StructType, StructField, StringType, IntegerType, FloatType, DoubleType, BooleanType, DateType, TimestampType
from pyspark.sql.utils import AnalysisException
from pyspark.sql import functions as F

from etl.common.control_repositrory import ControlRepository
from etl.common.spark import SparkSessionManager

import os
from dotenv import load_dotenv
from pathlib import Path

load_dotenv(Path(__file__).resolve().parents[3] / "compose" / ".env")

class Extractor:

    TALLERES_POSTGRESQL_URL = f"jdbc:postgresql://{os.environ['TALLERES_POSTGRES_HOST']}:{os.environ['TALLERES_POSTGRES_PORT']}/{os.environ['TALLERES_POSTGRES_DB']}"
    
    def __init__(self, control_repo: ControlRepository = None, spark: SparkSession = None):
        self.control_repo = control_repo
        self.spark = spark
    

    def get_read_config(self, connection_id: str):
        if connection_id in ("crm_postgres", "dms_postgres"):
            jdbc_url = self.TALLERES_POSTGRESQL_URL
            properties = {
                            "url": jdbc_url,
                            "user": os.environ["TALLERES_POSTGRES_USER"],
                            "password": os.environ["TALLERES_POSTGRES_PASSWORD"],
                            "driver": "org.postgresql.Driver"
                        }
            return properties

    def get_write_config(self, target_system: str, layer: str, target_table: str):
        if target_system == "rustfs":
            properties = {
                            "driver": "org.apache.hadoop:hadoop-aws:3.5.0",
                            "path": f"s3a://{layer}/{target_table}",
                            "format": "parquet"
                        }
            return properties

    def read_from_source(self, connection_id: str, table: str, load_type: str, watermark_column: str = None, watermark_value: str = None) -> DataFrame:
        spark = self.spark
        if connection_id in ("crm_postgres", "dms_postgres"):
            read_config = self.get_read_config(connection_id)
            
            if load_type == "full" or watermark_value is None:
                df = spark.read.jdbc(url=read_config["url"], table=table, properties=read_config)

            elif load_type == "incremental" and watermark_column and watermark_value:
                query = f"(SELECT * FROM {table} WHERE {watermark_column} > '{watermark_value}') AS subquery"
                df = spark.read.jdbc(url=read_config["url"], table=query, properties=read_config)
            else:
                raise ValueError("For incremental load, both watermark_column and watermark_value must be provided.")
            return df

    def write_on_target(self, target_system: str, target_table: str, layer: str, write_mode: str, df: DataFrame):
        if target_system == "rustfs":
            write_config = self.get_write_config("rustfs", layer=layer, target_table=target_table)
            try:
                df.write.mode(write_mode).format(write_config["format"]).save(write_config["path"])
                return write_config["path"]
            except Exception as e:
                raise ValueError (f"Error ocurred while writing: {e}") from e
