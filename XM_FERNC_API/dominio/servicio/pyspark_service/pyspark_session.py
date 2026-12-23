import os
import sys
from pyspark.sql import SparkSession

def es_entorno_databricks() -> bool:
    return any(
        os.environ.get(key)
        for key in (
            'DATABRICKS_RUNTIME_VERSION',
            'DATABRICKS_HOST',
            'DATABRICKS_RUNTIME',
        )
    ) or 'databricks' in sys.modules

def generar_sesion() -> SparkSession:
    os.environ['PYSPARK_PYTHON'] = sys.executable
    os.environ['PYSPARK_DRIVER_PYTHON'] = sys.executable
    
    if es_entorno_databricks():
        # En Databricks usualmente es utilizado: SparkSession.builder.getOrCreate(), pero no cumple regla Sonarquebe.
        try:
            s = SparkSession.getActiveSession()

            if s is None:
                builder = SparkSession.builder
                s = builder.getOrCreate()

            if s is None:
                s = SparkSession._getActiveSessionOrCreate()
        except Exception as ex:
            print(f"generar_sesion-error: {ex}")
            builder = SparkSession.builder
            s = builder.getOrCreate()
    else:
        s = SparkSession.builder.master("local[*]").appName("XM_FERNC_API").getOrCreate()
    return s


def remover_archivo_databricks(nombre_archivo: str):
    """
    Remueve archivo de un volumen Databricks usando el nombre del blob.
    Args: nombre_archivo (str): Nombre del blob.
    path_file = os.path.join(os.environ['VOLUME'], nombre_archivo)

    Esta parte fue modificada, parece que presenta errores, porque DBUtils esta depreciada y presenta problemas con la sesion spark.
        if 'PYTEST_CURRENT_TEST' not in os.environ:
            spark = generar_sesion()
            from pyspark.dbutils import DBUtils
            dbutils = DBUtils(spark)
            result = dbutils.fs.rm(path_file)

    """
    path_file = os.path.join(os.environ.get('VOLUME', ''), nombre_archivo)
    try:
        if os.path.exists(path_file) and 'PYTEST_CURRENT_TEST' not in os.environ and es_entorno_databricks():
            try:                    
                result = dbutils.fs.rm(path_file)
            except Exception as ex:
                from databricks.sdk import WorkspaceClient
                w = WorkspaceClient()
                result = w.dbutils.fs.rm(path_file)
            
            if not result:
                print(f"No existe o no tiene permisos para borrar el archivo: {path_file}")
    except Exception as ex:
        print(f"Error al remover archivo: {path_file}. Mensaje error: {ex}")
