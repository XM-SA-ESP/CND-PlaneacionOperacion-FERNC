import os
import unittest
import polars as pl
import pandas as pd

from io import BytesIO
from unittest import mock
from unittest.mock import patch, mock_open
from dominio.servicio.azure_blob.cliente_azure import ClienteAzure, generar_archivo_excel_y_subir_volumen
from azure.storage.blob import BlobServiceClient
from azure.storage.blob._blob_client import BlobClient
from azure.core.exceptions import ResourceNotFoundError
from polars import exceptions
from pandas.core.frame import DataFrame as Pandas_Dataframe
from XM_FERNC_API.dominio.servicio.pyspark_service.pyspark_session import generar_sesion, es_entorno_databricks
from pyspark.sql import SparkSession


class MockClienteAzure(ClienteAzure):
    """Clase que simula el cliente de Azure Storage para Blob."""

    def __init__(self, blob):
        """Inicializa una instancia de MockClienteAzure.

        Args:
            blob: El nombre del blob.
        """
        self.cliente_blob_mock = mock.Mock(spec=BlobClient)
        self.cliente_storage_mock = mock.Mock(spec=BlobServiceClient)
        self.blob = blob
        self.container = mock.Mock(spec="container")
        self.instancia_servicio_cliente = self.cliente_storage_mock(
            self.cliente_blob_mock(b"mock data")
        )
        self.cliente_storage = self.__blob_storage_init()
        self.archivo_blob = self.__archivo_blob_obtener()

    def __blob_storage_init(self):
        """Inicializa el cliente de almacenamiento de blobs.

        Returns:
            El cliente de almacenamiento de blobs simulado.
        """
        return self.instancia_servicio_cliente.blob_client

    def __archivo_blob_obtener(self):
        """Obtiene el archivo de blob.

        Returns:
            El archivo de blob simulado.
        """
        # Devuelve un archivo Parquet válido
        df = pl.DataFrame({"col1": [1, 2, 3], "col2": [4, 5, 6]})
        parquet_file = BytesIO()
        df.write_parquet(parquet_file)
        parquet_file.seek(0)
        return parquet_file


class TestClienteAzure(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_client = MockClienteAzure("blob")

    def test_archivo_leer(self):
        """Prueba la funcionalidad de lectura del archivo."""

        df = self.mock_client.archivo_leer()
        self.mock_client.cliente_blob_mock.assert_called()
        self.mock_client.cliente_storage_mock.assert_called()
        #assert isinstance(df, pl.DataFrame)
        assert len(df) == 3
        assert set(df.columns) == {"col1", "col2"}
        assert df["col1"].sum() == 6

    def test_archivo_subir(self):
        """Prueba la funcionalidad de subida del archivo."""
        with patch.object(
            self.mock_client.instancia_servicio_cliente, "get_blob_client"
        ) as mock_get_client:
            df = Pandas_Dataframe({"col1": [1, 2, 3], "col2": [4, 5, 6]})
            self.mock_client.archivo_subir(df, "nombre_blob")
            self.mock_client.cliente_storage_mock.assert_called()
            mock_get_client.assert_called_once()

    def test_archivo_blob_borrar(self):
        """Prueba la funcionalidad de borrado del archivo."""

        self.mock_client.archivo_blob_borrar()
        self.mock_client.cliente_storage_mock.assert_called()

    def test_archivo_blob_obtener(self):
        with patch.object(
            self.mock_client.cliente_storage, "download_blob"
        ) as mock_download:
            mock_download.return_value = BytesIO()
            self.mock_client._ClienteAzure__archivo_blob_obtener()
            mock_download.assert_called()

    @patch("dominio.servicio.azure_blob.cliente_azure.ExcelWriter")
    @patch("dominio.servicio.azure_blob.cliente_azure.BlobServiceClient")
    def test_generar_archivo_excel_y_subir(
        self, mock_blob_service_client, mock_excel_writer
    ):
        """Prueba la funcionalidad de generación y subida de archivo Excel."""
        # Create a mock blob client
        mock_blob_client = mock.MagicMock()
        mock_blob_service_client.return_value.get_blob_client.return_value = (
            mock_blob_client
        )
        # Create a mock Excel buffer
        mock_excel_buffer = BytesIO()
        mock_excel_writer.return_value.__enter__.return_value = mock_excel_buffer

        # Set up the test data
        diccionario_hojas = {
            "Hoja1": pd.DataFrame({"col1": [1, 2, 3]}),
            "Hoja2": pd.DataFrame({"col2": [4, 5, 6]}),
        }
        nombre_archivo = "test.xlsx"

        # Create an instance of the ClienteAzure class
        cliente_azure = MockClienteAzure("blob")

        # Call the method under test
        cliente_azure.generar_archivo_excel_y_subir(diccionario_hojas, nombre_archivo)

        # Verify that ExcelWriter and BlobServiceClient were called correctly
        mock_excel_writer.assert_called_with(mock.ANY, engine="xlsxwriter")

    def test_generar_sesion(self):
        resultado = generar_sesion()
        assert isinstance(resultado, SparkSession) == True

    def test_es_entorno_databricks(self):        
        esperado = False
        resultado = es_entorno_databricks()
        assert resultado == esperado


class TestClienteAzure2(unittest.TestCase):
    @patch.dict(os.environ, {'VOLUME': '/mi/volumen/ficticio/', 'PYTEST_CURRENT_TEST': '1'})
    @patch("dominio.servicio.azure_blob.cliente_azure.ExcelWriter")
    @patch("dominio.servicio.azure_blob.cliente_azure.generar_archivo_excel_y_subir_volumen")
    def test_generar_archivo_excel_y_subir_volumen(self, mock_generar_archivo_excel_y_subir_volumen, mock_excel_writer):
        # Create a mock Excel buffer
        mock_excel_buffer = BytesIO()
        mock_excel_writer.return_value.__enter__.return_value = mock_excel_buffer
        
        # Create a mock object for the open function
        mock_file_open = mock_open()

        # Set up the test data
        diccionario_hojas = {
            "Hoja1": pd.DataFrame({"col1": [1, 2, 3]}),
            "Hoja2": pd.DataFrame({"col2": [4, 5, 6]}),
        }
        nombre_archivo = "test_generar_archivo_excel_y_subir_volumen.xlsx"
        
        # Call the method under test. Patch the built-in 'open' function with our mock
        with patch('builtins.open', mock_file_open):
            generar_archivo_excel_y_subir_volumen(diccionario_hojas, nombre_archivo)
        
        # generar_archivo_excel_y_subir_volumen.assert_called_once_with(diccionario_hojas, nombre_archivo)

        # Verify that ExcelWriter were called correctly
        mock_excel_writer.assert_called_with(mock.ANY, engine="xlsxwriter")
        
        # Verify the exact text written to the file handle. No para binarios: mock_file_open().write.assert_any_call(data)
        # Verify the file was opened with the correct path and mode
        ruta_archivo = os.path.join('/mi/volumen/ficticio/', nombre_archivo)
        print(ruta_archivo)
        mock_file_open.assert_called_with(ruta_archivo, "wb")


class TestClienteAzureRamas(unittest.TestCase):
    def cliente_sin_constructor(self):
        cliente = ClienteAzure.__new__(ClienteAzure)
        cliente.blob = "entrada.parquet"
        cliente.container = "contenedor"
        cliente.instancia_servicio_cliente = mock.MagicMock()
        cliente.cliente_storage = mock.MagicMock()
        cliente.archivo_blob = BytesIO()
        return cliente

    @patch.dict(os.environ, {
        "ENVIRONMENT": "dev",
        "CONTAINER": "contenedor",
        "CONNECTION_STRING": "DefaultEndpointsProtocol=https",
    }, clear=True)
    @patch("dominio.servicio.azure_blob.cliente_azure.BlobServiceClient")
    def test_constructor_dev_inicializa_clientes(self, mock_service):
        servicio = mock_service.from_connection_string.return_value
        servicio.get_blob_client.return_value.download_blob.return_value.readall.return_value = b"data"

        cliente = ClienteAzure("entrada.parquet")

        mock_service.from_connection_string.assert_called_once_with("DefaultEndpointsProtocol=https")
        servicio.get_blob_client.assert_called_once_with(
            container="contenedor", blob="entrada.parquet", snapshot=None
        )
        self.assertEqual(cliente.archivo_blob.read(), b"data")

    @patch.dict(os.environ, {
        "ENVIRONMENT": "prod",
        "CONTAINER": "contenedor",
        "KEYVAULT_URI": "https://vault.vault.azure.net/",
        "KEYVAULT_STORAGE_ACOUNT": "storage-url",
        "AZURE_TENANT_ID": "tenant",
        "AZURE_CLIENT_ID": "client",
        "AZURE_CLIENT_SECRET": "secret",
    }, clear=True)
    @patch("dominio.servicio.azure_blob.cliente_azure.BlobServiceClient")
    @patch("dominio.servicio.azure_blob.cliente_azure.SecretClient")
    @patch("dominio.servicio.azure_blob.cliente_azure.ClientSecretCredential")
    def test_constructor_keyvault_inicializa_clientes(
        self, mock_credential, mock_secret_client, mock_service
    ):
        mock_secret_client.return_value.get_secret.return_value.value = "https://storage.blob.core.windows.net"
        mock_service.return_value.get_blob_client.return_value.download_blob.return_value.readall.return_value = b"data"

        ClienteAzure("entrada.parquet")

        mock_credential.assert_called_once_with(
            tenant_id="tenant", client_id="client", client_secret="secret"
        )
        mock_secret_client.assert_called_once_with(
            vault_url="https://vault.vault.azure.net/", credential=mock_credential.return_value
        )
        mock_service.assert_called_once_with(
            account_url="https://storage.blob.core.windows.net",
            credential=mock_credential.return_value,
        )

    def test_blob_storage_init_y_descarga_manejan_rutas_principales(self):
        cliente = self.cliente_sin_constructor()
        cliente.instancia_servicio_cliente.get_blob_client.return_value = "blob-client"
        self.assertEqual(cliente._ClienteAzure__blob_storage_init(), "blob-client")

        cliente.cliente_storage.download_blob.return_value.readall.return_value = b"contenido"
        archivo = cliente._ClienteAzure__archivo_blob_obtener()
        self.assertEqual(archivo.read(), b"contenido")

        cliente.cliente_storage.download_blob.side_effect = ResourceNotFoundError("no existe")
        self.assertEqual(cliente._ClienteAzure__archivo_blob_obtener().read(), b"")

        cliente.cliente_storage.download_blob.side_effect = AttributeError("download_blob")
        self.assertEqual(cliente._ClienteAzure__archivo_blob_obtener().read(), b"")

    def test_blob_storage_init_devuelve_none_si_falla(self):
        cliente = self.cliente_sin_constructor()
        cliente.instancia_servicio_cliente.get_blob_client.side_effect = RuntimeError("fallo")
        self.assertIsNone(cliente._ClienteAzure__blob_storage_init())

    @patch("dominio.servicio.azure_blob.cliente_azure.pd.read_parquet")
    def test_archivo_leer_devuelve_datos_y_dataframe_vacio(self, mock_read_parquet):
        cliente = self.cliente_sin_constructor()
        esperado = pd.DataFrame({"valor": [1]})
        mock_read_parquet.return_value = esperado
        self.assertIs(mock_read_parquet.return_value, cliente.archivo_leer())

        mock_read_parquet.side_effect = exceptions.NoDataError("sin datos")
        self.assertIsInstance(cliente.archivo_leer(), pd.DataFrame)

    def test_archivo_subir_reemplaza_o_crea_el_blob(self):
        cliente = self.cliente_sin_constructor()
        blob_resultado = mock.MagicMock()
        cliente.instancia_servicio_cliente.get_blob_client.return_value = blob_resultado
        datos = pd.DataFrame({"valor": [1]})

        blob_resultado.exists.return_value = True
        cliente.archivo_subir(datos, "salida.csv")
        blob_resultado.delete_blob.assert_called_once_with()
        blob_resultado.upload_blob.assert_called_once()

        blob_resultado.reset_mock()
        blob_resultado.exists.return_value = False
        cliente.archivo_subir(datos, "salida.csv")
        blob_resultado.delete_blob.assert_not_called()
        blob_resultado.upload_blob.assert_called_once()

    def test_archivo_subir_ignora_dataframe_sin_datos(self):
        cliente = self.cliente_sin_constructor()
        datos = mock.MagicMock()
        datos.index.astype.side_effect = exceptions.NoDataError("sin datos")
        cliente.archivo_subir(datos, "salida.csv")
        cliente.instancia_servicio_cliente.get_blob_client.assert_not_called()

    def test_generar_excel_sube_reemplazando_o_creando(self):
        cliente = self.cliente_sin_constructor()
        blob_resultado = mock.MagicMock()
        cliente.instancia_servicio_cliente.get_blob_client.return_value = blob_resultado
        hojas = {"datos": pd.DataFrame({"valor": [1]}), "serie": pd.Series([2])}

        blob_resultado.exists.return_value = True
        cliente.generar_archivo_excel_y_subir(hojas, "salida.xlsx")
        blob_resultado.delete_blob.assert_called_once_with()
        blob_resultado.upload_blob.assert_called_once()

        blob_resultado.reset_mock()
        blob_resultado.exists.return_value = False
        cliente.generar_archivo_excel_y_subir(hojas, "salida.xlsx")
        blob_resultado.delete_blob.assert_not_called()
        blob_resultado.upload_blob.assert_called_once()

    def test_borrar_blob_elimina_el_archivo(self):
        cliente = self.cliente_sin_constructor()
        cliente.archivo_blob_borrar()
        cliente.cliente_storage.delete_blob.assert_called_once_with()

    @patch.dict(os.environ, {"VOLUME": "/volumen"}, clear=True)
    @patch("dominio.servicio.azure_blob.cliente_azure.remover_archivo_databricks")
    def test_generar_excel_en_volumen_escribe_dataframe_y_serie(self, remover):
        hojas = {
            "datos": pd.DataFrame({"valor": [1]}),
            "serie": pd.Series([2]),
        }
        archivo = mock_open()

        with patch("builtins.open", archivo):
            resultado = generar_archivo_excel_y_subir_volumen(hojas, "salida.xlsx")

        self.assertIsNone(resultado)
        remover.assert_called_once_with("salida.xlsx")
        archivo.assert_any_call(os.path.join("/volumen", "salida.xlsx"), "wb")
        self.assertTrue(archivo().write.called)