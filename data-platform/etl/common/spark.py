from pyspark.sql import SparkSession
from dotenv import load_dotenv
from pathlib import Path
import os

load_dotenv(Path(__file__).resolve().parents[3] / "compose" / ".env")
class SparkSessionManager:
   
   def __init__(self, app_name: str = "ETL Application"):
       self.app_name = app_name
       self.spark_session = SparkSession.builder\
                            .appName(self.app_name)\
                            .config("spark.master", "local[*]")\
                            .config("spark.jars.packages", "org.postgresql:postgresql:42.7.4,org.apache.hadoop:hadoop-aws:3.5.0")\
                            .config("spark.hadoop.fs.s3a.endpoint", os.environ["S3_ENDPOINT"])\
                            .config("spark.hadoop.fs.s3a.access.key", os.environ["S3_ACCESS_KEY"])\
                            .config("spark.hadoop.fs.s3a.secret.key", os.environ["S3_SECRET_KEY"])\
                            .config("spark.hadoop.fs.s3a.path.style.access", "true")\
                            .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")\
                            .getOrCreate()


if __name__ == "__main__":
    spark_manager = SparkSessionManager()
    spark = spark_manager.spark_session
    print("Spark Session created successfully.")
    spark.range(5).write.mode("overwrite").parquet("s3a://bronze/_smoke_test")
    spark.read.parquet("s3a://bronze/_smoke_test").show()