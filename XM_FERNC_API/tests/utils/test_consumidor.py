import os
import unittest
from unittest.mock import Mock, patch
from utils.consumidor import ConsumirApiEstado
from pathlib import Path

class TestConsumirApiEstado(unittest.TestCase):
    DATA_PATH = Path(__file__).resolve().parents[1] / "data"
    
    @patch.dict(os.environ, {'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem"), 'PYTEST_CURRENT_TEST': '1'})
    @patch("requests.post")
    def test_consumir_api_estado(self, mock_post):
        proceso = "TestProceso"
        conexion_id = "TestConexionID"
        pasos_totales = 5

        consumidor_api = ConsumirApiEstado(proceso, conexion_id, pasos_totales)
        mensaje = "TestMensaje"
        consumidor_api.consumir_api_estado(mensaje, exitoso=True)

        mock_post.assert_called_once_with(
            consumidor_api.url,
            json={
                "proceso": proceso,
                "mensaje": f'{{"nombreTarea": "{mensaje}", "total": {pasos_totales}, "progreso": 1}}',
                "conexionId": conexion_id,
                "exitoso": True,
                "tipoMensaje": 1
            },
            verify = consumidor_api.cert_value
        )

    @patch.dict(os.environ, {'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem"), 'PYTEST_CURRENT_TEST': '1'})
    @patch("requests.post")
    def test_enviar_resultados(self, mock_post):
        proceso = "TestProceso"
        conexion_id = "TestConexionID"
        pasos_totales = 5

        consumidor_api = ConsumirApiEstado(proceso, conexion_id, pasos_totales)
        mensaje = "TestMensajeResultado"
        consumidor_api.enviar_resultados(mensaje, exitoso=True)

        mock_post.assert_called_once_with(
            consumidor_api.url,
            json={
                "proceso": proceso,
                "mensaje": mensaje,
                "conexionId": conexion_id,
                "exitoso": True,
                "tipoMensaje": 1
            },
            verify = consumidor_api.cert_value
        )

    @patch.dict(os.environ, {'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem"), 'PYTEST_CURRENT_TEST': '1'})
    @patch("requests.post")
    def test_enviar_resultados_sin_conexion_id(self, mock_post):
        consumidor_api = ConsumirApiEstado("TestProceso", None, 5)
        consumidor_api.enviar_resultados("TestMensaje", exitoso=True)

        mock_post.assert_not_called()

    @patch(
        "requests.post",
        side_effect=[Exception("certificado invalido"), Mock(status_code=200, ok=True)],
    )
    def test_enviar_resultados_reintenta_sin_validar_certificado(self, mock_post):
        consumidor_api = ConsumirApiEstado("TestProceso", "TestConexionID", 5)
        estado = consumidor_api.enviar_resultados("TestMensaje", exitoso=True)

        self.assertFalse(consumidor_api.cert_value)
        self.assertEqual(mock_post.call_count, 2)
        self.assertFalse(mock_post.call_args_list[0].kwargs["verify"])
        self.assertFalse(mock_post.call_args_list[1].kwargs["verify"])
        self.assertEqual(estado["status_code"], 200)
        self.assertTrue(estado["enviado"])

    @patch("requests.post", side_effect=[Exception("certificado invalido"), None])
    def test_consumir_api_estado_reintenta_sin_validar_certificado(self, mock_post):
        consumidor_api = ConsumirApiEstado("TestProceso", "TestConexionID", 5)
        consumidor_api.consumir_api_estado("TestMensaje", exitoso=True)

        self.assertFalse(consumidor_api.cert_value)
        self.assertEqual(mock_post.call_count, 2)
        self.assertFalse(mock_post.call_args_list[0].kwargs["verify"])
        self.assertFalse(mock_post.call_args_list[1].kwargs["verify"])


    def test_validar_progreso_reset(self):
        proceso = "TestProceso"
        conexion_id = "TestConexionID"
        pasos_totales = 3

        consumidor_api = ConsumirApiEstado(proceso, conexion_id, pasos_totales)

        # Se realiza tres llamadas para alcanzar el número total de pasos
        for _ in range(pasos_totales):
            consumidor_api._validar_progreso()

        # En la cuarta llamada, el progreso debería haberse restablecido a cero
        progreso = consumidor_api._validar_progreso()
        self.assertEqual(progreso, 1)