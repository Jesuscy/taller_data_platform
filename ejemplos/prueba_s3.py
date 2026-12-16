from pyspark.sql import SparkSession

spark = SparkSession.builder.master("local[*]").getOrCreate()
datos = spark.createDataFrame([(1, "Ana"), (2, "Luis")], ["id", "nombre"])
datos.write.format("delta").mode("overwrite").save("s3a://bronze/prueba")
spark.read.format("delta").load("s3a://bronze/prueba").show()