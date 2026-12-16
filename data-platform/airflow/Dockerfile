# Imagen de Airflow + Java + PySpark + Delta.
# Partimos de la oficial y añadimos solo lo que falta.
FROM apache/airflow:3.4.1-python3.13

# --- Java (el motor de Spark corre en la JVM) -------------------------------
# Instalar paquetes del sistema requiere ser root.
#   ln -s                   a la imagen le falta el comando "which", que usa el
#                           instalador de los certificados de Java
#   update-ca-certificates  crea esos certificados; sin ellos Java no puede
#                           abrir HTTPS y Spark no descargaría los jars de Delta
#   rm                      borra la lista de paquetes en la misma capa, para
#                           que no ocupe sitio en la imagen
USER root
RUN ln -s which.debianutils /usr/bin/which \
    && apt-get update \
    && apt-get install -y --no-install-recommends openjdk-21-jre-headless \
    && update-ca-certificates --fresh \
    && rm -rf /var/lib/apt/lists/*

# --- PySpark (ya trae Spark dentro) y Delta ---------------------------------
# Volvemos al usuario sin privilegios. Repetir la versión de Airflow evita que
# pip la cambie al resolver dependencias.
USER airflow
RUN pip install --no-cache-dir apache-airflow==3.4.1 pyspark==4.3.0 delta-spark==4.5.0 Faker kafka-python

# Delta son dos piezas: el paquete de Python (arriba) y las librerías Java que
# usa el motor. spark-defaults.conf le dice a Spark cuáles son.
ENV SPARK_CONF_DIR=/opt/spark-conf
COPY spark-defaults.conf /opt/spark-conf/

# Arrancamos Spark una vez al construir para que descargue esas librerías y
# queden dentro de la imagen; así los DAGs no dependen de internet.
RUN python -c "from pyspark.sql import SparkSession; SparkSession.builder.master('local[1]').getOrCreate().stop()"
