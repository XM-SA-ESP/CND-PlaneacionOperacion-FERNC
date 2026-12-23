import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from ctypes import ArgumentError

from XM_FERNC_API.infraestructura.models.respuesta import Respuesta, Resultado
from XM_FERNC_API.utils import manejador_mensajes as modulo


@pytest.mark.parametrize(
    ("tipo_mensaje", "nombre_calculo"),
    [
        (0, "realizar_calculo_solares"),
        (1, "realizar_calculo_eolicas"),
    ],
)
def test_procesar_mensaje_despacha_segun_tipo(tipo_mensaje, nombre_calculo):
    mensaje = SimpleNamespace(TipoMensaje=tipo_mensaje, CuerpoMensaje=object())
    resultado = object()

    with (
        patch.object(modulo.RecibirMensajeAzure, "model_validate_json", return_value=mensaje),
        patch.object(modulo, nombre_calculo, return_value=resultado) as calculo,
        patch.object(modulo, "enviar_resultados") as enviar,
        patch.object(modulo.gc, "collect") as recolectar,
    ):
        modulo.procesar_mensaje("{}")

    calculo.assert_called_once_with(mensaje.CuerpoMensaje)
    enviar.assert_called_once_with(resultado, mensaje.CuerpoMensaje)
    recolectar.assert_called_once_with()


def test_procesar_mensaje_captura_tipo_no_soportado():
    mensaje = SimpleNamespace(TipoMensaje=9, CuerpoMensaje=object())

    with (
        patch.object(modulo.RecibirMensajeAzure, "model_validate_json", return_value=mensaje),
        patch.object(modulo, "enviar_resultados") as enviar,
        patch("builtins.print") as imprimir,
    ):
        modulo.procesar_mensaje("{}")

    enviar.assert_not_called()
    assert imprimir.call_count == 2
    assert "incorrecto:9" in str(imprimir.call_args_list[-1])


def test_procesar_mensaje_captura_error_de_validacion():
    with (
        patch.object(
            modulo.RecibirMensajeAzure,
            "model_validate_json",
            side_effect=ValueError("json invalido"),
        ),
        patch("builtins.print") as imprimir,
    ):
        modulo.procesar_mensaje("no-json")

    assert imprimir.call_count == 2


def test_enviar_resultados_formatea_datos_y_envia():
    resultado = Respuesta(
        archivo_resultados="salida.xlsx",
        datos_enficc=[Resultado(anio=2025, mes=1, valor=10.5)],
        datos_eda=[
            Resultado(anio=2025, mes=1, valor=None),
            Resultado(anio=2025, mes=2, valor=3.5),
        ],
    )
    parametros = SimpleNamespace(
        IdConexionWs="conexion",
        IdTransaccion="transaccion",
        IdAplicacion="aplicacion",
    )
    api_estado = Mock()

    with (
        patch.object(modulo, "ConsumirApiEstado", return_value=api_estado) as crear_api,
        patch.object(modulo, "enviar_mensaje_sb_transversal") as enviar_sb,
    ):
        modulo.enviar_resultados(resultado, parametros)

    crear_api.assert_called_once_with(
        proceso="CalculandoproduccionEnergetica",
        conexion_id="conexion",
        pasos_totales=0,
    )
    api_estado.enviar_resultados.assert_called_once()
    mensaje = api_estado.enviar_resultados.call_args.kwargs["mensaje"]
    api_estado.enviar_resultados.assert_called_once_with(mensaje=mensaje, exitoso=True)
    payload = json.loads(mensaje)
    assert payload["DatosEnficc"] == [{"Anio": 2025, "Mes": 1, "Valor": 10.5}]
    assert payload["DatosEda"] == [
        {"Anio": 2025, "Mes": 1, "Valor": "N/A"},
        {"Anio": 2025, "Mes": 2, "Valor": "3.5"},
    ]
    enviar_sb.assert_called_once_with("aplicacion", mensaje)


def test_enviar_resultados_no_hace_nada_sin_resultado():
    with (
        patch.object(modulo, "ConsumirApiEstado") as crear_api,
        patch.object(modulo, "enviar_mensaje_sb_transversal") as enviar_sb,
    ):
        modulo.enviar_resultados(None, SimpleNamespace())

    crear_api.assert_not_called()
    enviar_sb.assert_not_called()


def test_enviar_mensaje_sb_transversal_envia_si_hay_aplicacion():
    cliente = Mock()

    with patch.object(modulo, "ClienteServiceBusTransversal", return_value=cliente):
        modulo.enviar_mensaje_sb_transversal("aplicacion", "{}")

    cliente.enviar_mensaje_a_servicebus.assert_called_once_with(
        cuerpo_mensaje="{}",
        id_aplicacion="aplicacion",
    )


def test_enviar_mensaje_sb_transversal_no_envia_sin_aplicacion():
    with patch.object(modulo, "ClienteServiceBusTransversal") as crear_cliente:
        modulo.enviar_mensaje_sb_transversal("", "{}")

    crear_cliente.assert_not_called()


def test_enviar_mensaje_sb_transversal_captura_error():
    with (
        patch.object(
            modulo,
            "ClienteServiceBusTransversal",
            side_effect=RuntimeError("service bus no disponible"),
        ),
        patch("builtins.print") as imprimir,
    ):
        modulo.enviar_mensaje_sb_transversal("aplicacion", "{}")

    imprimir.assert_called_once()
    assert "service bus no disponible" in str(imprimir.call_args)


def test_pordefento_lanza_error_con_el_tipo_recibido():
    with pytest.raises(ArgumentError, match="incorrecto:9"):
        modulo.pordefento(9)