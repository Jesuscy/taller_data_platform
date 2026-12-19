from pyspark.sql import SparkSession
from dotenv import load_dotenv
from pathlib import Path
import os

load_dotenv(Path(__file__).resolve().parents[3] / "compose" / ".env")
class SparkSessionManager:
   
    def __init__(self, app_name: str = "ETL Application"):
        self.app_name = app_name
        self.postgres_jdbc_driver = "org.postgresql:postgresql:42.7.4"
        self.hadoop_aws_package = "org.apache.hadoop:hadoop-aws:3.5.0"
       

    def get_spark_session(self) -> SparkSession:
        self.spark_session = SparkSession.builder\
                                    .appName(self.app_name)\
                                    .config("spark.master", "local[*]")\
                                    .config("spark.jars.packages", f"{self.postgres_jdbc_driver},{self.hadoop_aws_package}")\
                                    .config("spark.hadoop.fs.s3a.endpoint", os.environ["S3_ENDPOINT"])\
                                    .config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])\
                                    .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"])\
                                    .config("spark.hadoop.fs.s3a.path.style.access", "true")\
                                    .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")\
                                    .getOrCreate()
        return self.spark_session
