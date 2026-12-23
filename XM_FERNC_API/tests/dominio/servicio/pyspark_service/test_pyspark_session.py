import os
import sys
import types
from unittest.mock import MagicMock, patch

from XM_FERNC_API.dominio.servicio.pyspark_service import pyspark_session


def _sin_variable_pytest():
    entorno = os.environ.copy()
    entorno.pop('PYTEST_CURRENT_TEST', None)
    return entorno


def test_es_entorno_databricks_detecta_runtime():
    with patch.dict(os.environ, {'DATABRICKS_RUNTIME': '15.4'}):
        assert pyspark_session.es_entorno_databricks() is True


def test_generar_sesion_local_configura_spark():
    sesion = object()
    builder = MagicMock()
    builder.master.return_value = builder
    builder.appName.return_value = builder
    builder.getOrCreate.return_value = sesion
    with patch.object(pyspark_session, 'es_entorno_databricks', return_value=False), \
            patch.object(pyspark_session.SparkSession, 'builder', builder):
        assert pyspark_session.generar_sesion() is sesion
    builder.master.assert_called_once_with('local[*]')
    builder.appName.assert_called_once_with('XM_FERNC_API')


def test_generar_sesion_databricks_retorna_sesion_activa():
    sesion = object()
    with patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session.SparkSession, 'getActiveSession', return_value=sesion):
        assert pyspark_session.generar_sesion() is sesion


def test_generar_sesion_databricks_crea_sesion_si_no_hay_sesion_activa():
    sesion = object()
    builder = MagicMock()
    builder.getOrCreate.return_value = sesion
    with patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session.SparkSession, 'getActiveSession', return_value=None), \
            patch.object(pyspark_session.SparkSession, 'builder', builder):
        assert pyspark_session.generar_sesion() is sesion


def test_generar_sesion_databricks_usa_sesion_privada_como_ultimo_recurso():
    sesion = object()
    builder = MagicMock()
    builder.getOrCreate.return_value = None
    with patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session.SparkSession, 'getActiveSession', return_value=None), \
            patch.object(pyspark_session.SparkSession, 'builder', builder), \
            patch.object(pyspark_session.SparkSession, '_getActiveSessionOrCreate', return_value=sesion):
        assert pyspark_session.generar_sesion() is sesion


def test_generar_sesion_databricks_usa_builder_si_falla_la_sesion_activa():
    sesion = object()
    builder = MagicMock()
    builder.getOrCreate.return_value = sesion
    with patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session.SparkSession, 'getActiveSession', side_effect=RuntimeError('fallo')), \
            patch.object(pyspark_session.SparkSession, 'builder', builder):
        assert pyspark_session.generar_sesion() is sesion


def test_remover_archivo_databricks_elimina_con_dbutils():
    dbutils = MagicMock()
    dbutils.fs.rm.return_value = True
    with patch.dict(os.environ, _sin_variable_pytest(), clear=True), \
            patch.dict(os.environ, {'VOLUME': '/volumen/'}), \
            patch.object(pyspark_session.os.path, 'exists', return_value=True), \
            patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session, 'dbutils', dbutils, create=True):
        pyspark_session.remover_archivo_databricks('archivo.csv')
    dbutils.fs.rm.assert_called_once_with('/volumen/archivo.csv')


def test_remover_archivo_databricks_usa_workspace_client_si_falla_dbutils():
    workspace_client = MagicMock()
    workspace_client.return_value.dbutils.fs.rm.return_value = True
    databricks = types.ModuleType('databricks')
    sdk = types.ModuleType('databricks.sdk')
    sdk.WorkspaceClient = workspace_client
    dbutils = MagicMock()
    dbutils.fs.rm.side_effect = RuntimeError('fallo')
    with patch.dict(os.environ, _sin_variable_pytest(), clear=True), \
            patch.dict(os.environ, {'VOLUME': '/volumen/'}), \
            patch.object(pyspark_session.os.path, 'exists', return_value=True), \
            patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session, 'dbutils', dbutils, create=True), \
            patch.dict(sys.modules, {'databricks': databricks, 'databricks.sdk': sdk}):
        pyspark_session.remover_archivo_databricks('archivo.csv')
    workspace_client.return_value.dbutils.fs.rm.assert_called_once_with('/volumen/archivo.csv')


def test_remover_archivo_databricks_reporta_resultado_falso(capsys):
    dbutils = MagicMock()
    dbutils.fs.rm.return_value = False
    with patch.dict(os.environ, _sin_variable_pytest(), clear=True), \
            patch.dict(os.environ, {'VOLUME': '/volumen/'}), \
            patch.object(pyspark_session.os.path, 'exists', return_value=True), \
            patch.object(pyspark_session, 'es_entorno_databricks', return_value=True), \
            patch.object(pyspark_session, 'dbutils', dbutils, create=True):
        pyspark_session.remover_archivo_databricks('archivo.csv')
    assert 'No existe o no tiene permisos' in capsys.readouterr().out


def test_remover_archivo_databricks_reporta_error_de_configuracion(capsys):
    with patch.dict(os.environ, _sin_variable_pytest(), clear=True), \
            patch.object(pyspark_session.os.path, 'exists', side_effect=OSError('fallo')):
        pyspark_session.remover_archivo_databricks('archivo.csv')
    assert 'Error al remover archivo: archivo.csv' in capsys.readouterr().out