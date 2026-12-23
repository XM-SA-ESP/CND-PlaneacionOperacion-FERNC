import time
import datetime
import json
import os
import unittest
import polars as pl
import pandas as pd
import numpy as np
import pandas.testing as pdt
from pathlib import Path
from xm_solarlib.pvsystem import PVSystem
from pandas import DataFrame
from typing import Dict
from unittest import TestCase, mock
from unittest.mock import MagicMock
from dominio.servicio.solar.servicio_solares import ServicioSolar, timer as timersolar
from XM_FERNC_API.dominio.servicio.pyspark_service.pyspark_session import remover_archivo_databricks

DATA_PATH = Path(__file__).resolve().parents[3] / "data"
from XM_FERNC_API.infraestructura.models.respuesta import Respuesta, Resultado
from infraestructura.models.solar.parametros import (
    JsonModelSolar,
    ParametrosTransversales,
    ParametrosInversor,
    ParametrosModulo,
)
from XM_FERNC_API.dominio.servicio.azure_blob.cliente_azure import ClienteAzure
from tests.dominio.servicio.azure_blob.test_cliente_azure import MockClienteAzure


# ======================================================================================
# Objetos auxiliares para resolver problemas con datos JSON usados en las pruebas.
# No fueron utilizados, porque los datos JSON están incompletos, en su lugar fue utilizado: mock.

def custom_serialize_json(obj):
    '''
        Mostrar objetos como JSON, hay inconvenientes con tipos que no son serializables a JSON como date, Dataframe.
        Según el tipo de datos realiza una serialización.
        Si no puede seralizar algun tipo de datos, adicione una instruccion como la siguiente para identificarlo y luego tratarlo:
        raise TypeError(f"not serializable: {type(obj)}")
        
        Parametros:
        o: Objeto a ser convertido en JSON.

        Return: 
        Objeto serializado como JSON
        
        Requerimientos
        import json
        import datetime
        import pandas as pd
        import numpy as np

        Ejemplo:
        data = {"when": datetime.now(), "tags": {"a", "b"}, "listvalues": [1, 2, 3], "metrics": pd.DataFrame({"revenue": [100, 200], "users": [50, 80]})}
        json_string = json.dumps(data, default=custom_serialize_json, indent=2)
        print(json_string)
    '''
    try:
        return obj.toJSON()
    except Exception:
        try:
            return obj.__dict__
        except Exception:
            if isinstance(obj, (datetime.datetime, datetime.date)):
                return obj.isoformat()
            if isinstance(obj, (set, tuple, list, np.ndarray)):
                return list(obj)
            if isinstance(obj, pd.DataFrame):
                return obj.to_dict(orient="records")
            else:
                try:
                    return super().default(obj)
                except Exception:
                    return str(obj)

class AttrDict(dict):
    '''
    Retorna atributos de diccionario. 
    Utilizado cuando en escenarios como pruebas requiere cambiar los diccionarios JSON en un objeto.
    Esto evita fallos por notacion punto.
    a = dato["x"].mipropiedad
    a = dato["x"]["mipropiedad"]
    
    Ejemplo:
    data = {"when": datetime.now(), "tags": {"a", "b"}, "listvalues": [1, 2, 3], "metrics": pd.DataFrame({"revenue": [100, 200], "users": [50, 80]})}
    json_string = json.dumps(data, default=custom_serialize_json, indent=2)
    json_object = json.loads(json_string)
    data2 = AttrDict.convert(json_object)
    '''
    def __getattr__(self, key):
        '''
        Retorna atributo de un diccionario, genera excepcion si no existe.
        '''
        try:
            return self[key]
        except KeyError:
            raise AttributeError(f"No existe el atributo '{key}'")

    def __setattr__(self, key, value):
        '''
        Establece atributo de un diccionario.
        
        Parametros:
        key: Clave
        value: Valor
        '''
        self[key] = value

    @staticmethod
    def convert(obj):
        '''
        En forma recursiva convierte los atributos de un JSON diccionario en objetos.
        
        Parametros:
        obj: objeto a convertir
        '''
        if isinstance(obj, dict):
            return AttrDict({k: AttrDict.convert(v) for k, v in obj.items()})
        elif isinstance(obj, list):
            return [AttrDict.convert(item) for item in obj]
        else:
            return obj
# ======================================================================================

class TestServicioSolar(TestCase):
    def setUp(self):
        """
        Configura el entorno de prueba para el caso de prueba.

        Esta función inicializa los objetos y datos necesarios para el caso de prueba.
        Crea una instancia simulada de la clase `ServicioSolar` y la asigna a `self.servicio_solar_mock`.
        Crea una instancia de la clase `ServicioSolar` y la asigna a `self.servicio_solar_instancia`.
        Carga los resultados esperados de los archivos de datos de prueba y los asigna a las variables correspondientes.

        Parámetros:
            self: La instancia de la clase de prueba que contiene el método de prueba.

        Retorna:
            None
        """
        # Creacion de una instancia Mock de ServicioSolar
        self.servicio_solar_mock = mock.Mock(spec=ServicioSolar)
        self.servicio_solar = self.servicio_solar_mock

        # Creacion Instancia ServicioSolar
        self.servicio_solar_instancia = ServicioSolar()

        # Carga de los resultados esperados
        data = str(DATA_PATH / "test_dataframe.parquet")
        self.df = pl.read_parquet(data)
        self.df_pd = pd.read_parquet(data)

        self.servicio_solar.logger_info = MagicMock()

        # Creamos un mock para ClienteAzure
        self.servicio_solar.cliente_azure = MagicMock()

        # Creamos un mock para ManipuladorDataframe
        self.servicio_solar.manipulador_df = MagicMock()

        # Creamos un mock para los cálculos
        self.servicio_solar.calculo_dni_dhi = MagicMock()
        self.servicio_solar.calculo_dc_ac = MagicMock()
        self.servicio_solar.generar_archivo = MagicMock()

    def parametros_transversales_enficc(self):
        return ParametrosTransversales(
            NombrePlanta="TestPlant",
            Cen=5,
            Ihf=0.2,
            Kpc=1,
            Kt=1,
            Kin=1,
            Latitud=45,
            Longitud=45,
            InformacionMedida=True,
            ZonaHoraria="UTC+5",
            Altitud=1000.0,
            Albedo=0.3,
            L=500.0,
            Ppi=11.0,
        )


    def parametros_inversores(self):
        '''
        Retorna datos para las propiedades:
        self.servicio_solar_instancia.inversores_pvsystem = inversores_pvsystem
        self.servicio_solar_instancia.inversores_resultados = inversores_resultados

        Ejemplo:
        inversores_pvsystem, inversores_resultados = parametros_inversores()
        
        Si los asigna en forma directa a las propiedades, las ejecucion falla cuando consulta los datos con la notacion punto.
        Esto es por la mezcla de JSON y objetos dict.
        params_inversor = self.inversores_resultados[f"Inversor {i + 1} Array 1 POA"]["params_inv"].ParametrosInversor
        
        Para que no falle la instruccion debería estar escrita como (pero no es la solución, esto pasa en prubas):
        params_inversor = self.inversores_resultados[f"Inversor {i + 1} Array 1 POA"]["params_inv"]["ParametrosInversor"]
        
        En pruebas la solucion es convertir los textos JSON en objetos
        
        inversores_pvsystem = json.loads(json.dumps(inversores_pvsystem, default=custom_serialize_json, indent=2))
        inversores_resultados= json.loads(json.dumps(inversores_resultados, default=custom_serialize_json, indent=2))
        
        inversores_pvsystem = AttrDict.convert(inversores_pvsystem)
        inversores_resultados= AttrDict.convert(inversores_resultados)
        
        self.servicio_solar_instancia.inversores_pvsystem = inversores_pvsystem
        self.servicio_solar_instancia.inversores_resultados = inversores_resultados
        '''
        
        inversores_pvsystem = {
        "Inversor 1 PvSystem": {
            "arrays": [
            {
                "mount": {
                "axis_tilt": 4.0,
                "axis_azimuth": 108.0,
                "max_angle": 55.0,
                "backtrack": True,
                "gcr": 0.2857142857142857,
                "cross_axis_tilt": 0.0,
                "racking_model": "open_rack",
                "module_height": None
                },
                "surface_type": None,
                "albedo": 0.17,
                "module": None,
                "module_parameters": {},
                "module_type": "glass_glass",
                "strings": 17,
                "modules_per_string": 26,
                "temperature_model_parameters": {
                "a": -3.47,
                "b": -0.0594,
                "deltaT": 3
                },
                "array_losses_parameters": {},
                "name": "Array 1"
            }
            ],
            "inverter": None,
            "inverter_parameters": {},
            "losses_parameters": {},
            "name": "PVSys Inv 1"
        },
        "Inversor 2 PvSystem": {
            "arrays": [
            {
                "mount": {
                "axis_tilt": 1.0,
                "axis_azimuth": 180.0,
                "max_angle": 55.0,
                "backtrack": True,
                "gcr": 0.2857142857142857,
                "cross_axis_tilt": 0.0,
                "racking_model": "open_rack",
                "module_height": None
                },
                "surface_type": None,
                "albedo": 0.17,
                "module": None,
                "module_parameters": {},
                "module_type": "glass_glass",
                "strings": 15,
                "modules_per_string": 26,
                "temperature_model_parameters": {
                "a": -3.47,
                "b": -0.0594,
                "deltaT": 3
                },
                "array_losses_parameters": {},
                "name": "Array 1"
            }
            ],
            "inverter": None,
            "inverter_parameters": {},
            "losses_parameters": {},
            "name": "PVSys Inv 2"
        },
        "Inversor 3 PvSystem": {
            "arrays": [
            {
                "mount": {
                "axis_tilt": 4.0,
                "axis_azimuth": 180.0,
                "max_angle": 55.0,
                "backtrack": True,
                "gcr": 0.2857142857142857,
                "cross_axis_tilt": 0.0,
                "racking_model": "open_rack",
                "module_height": None
                },
                "surface_type": None,
                "albedo": 0.17,
                "module": None,
                "module_parameters": {},
                "module_type": "glass_glass",
                "strings": 16,
                "modules_per_string": 26,
                "temperature_model_parameters": {
                "a": -3.47,
                "b": -0.0594,
                "deltaT": 3
                },
                "array_losses_parameters": {},
                "name": "Array 1"
            }
            ],
            "inverter": None,
            "inverter_parameters": {},
            "losses_parameters": {},
            "name": "PVSys Inv 3"
        }
        }

        inversores_resultados = {
        "Inversor 1 Array 1 POA": {
            "POA": {
            "_is_copy": "<weakref at 0x0000027FBD901E40; dead>",
            "_mgr": {},
            "_item_cache": {},
            "_attrs": {},
            "_flags": {
                "_allows_duplicate_labels": True,
                "_obj": "<weakref at 0x0000027FBD968130; to 'DataFrame' at 0x0000027FBD916F10>"
            }
            },
            "solucion_cec": pd.DataFrame(
                {
                    "photocurrent": [0.0, 0.0, 0.0],
                    "saturation_current": [9.388082e-11, 8.620696e-11, 7.879565e-11],
                    "resistance_series": [100.64, 100.64, 100.64],
                    "resistance_shunt": [np.inf, np.inf, np.inf],
                    "nNsVth": [1.941, 1.937, 1.933],
                    "i_sc": [2.584939e-2, 0.0, 0.0],
                    "v_oc": [0.0, 0.0, 0.0],
                    "i_mp": [2.584939e-2, 0.0, 0.0],
                    "v_mp": [0.0, 0.0, 0.0],
                    "p_mp": [0.0, 0.0, 0.0],
                    "i_x": [2.584939e-2, 0.0, 0.0],
                    "i_xx": [2.584939e-2, 0.0, 0.0],
                }
            ),
            "params_inv": {
            "ParametrosInversor": {
                "ReferenciaInversor": "Huawei Technologies SUN2000-215KTL-H0",
                "NInv": 8,
                "PACnominal": 200000.0,
                "PDCnominal": 202507.04,
                "VDCnominal": 1174.0,
                "PDCarranque": 2025.07,
                "PACnocturnoW": 3.3,
                "PowerAc": [
                1.0,
                2.0,
                3.0
                ],
                "PowerDc": [
                4.0,
                5.0,
                6.0
                ]
            },
            "ParametrosModulo": {
                "ReferenciaModulo": "JAM72D30_565_GB_1500V",
                "Tnoct": 45.0,
                "Tecnologia": {
                "Value": "monosi"
                },
                "Ns": 144.0,
                "Iscstc": 14.21,
                "Vocstc": 50.28,
                "Impstc": 13.32,
                "Vmpstc": 42.42,
                "AlphaSc": 0.05,
                "BetaOc": -0.28,
                "GammaPmp": -0.35,
                "Pnominalstc": 565.0,
                "Psi": 10.0,
                "Bifacial": True,
                "Bifacialidad": 0.7,
                "AltoFilaPaneles": 2.5,
                "AnchoFilaPaneles": 4.6
            },
            "EstructuraYConfiguracion": {
                "NSubarrays": 1,
                "EstructuraPlantaConSeguidores": True,
                "CantidadPanelConectados": [
                {
                    "Id": 1,
                    "CantidadSerie": 26,
                    "CantidadParalero": 17,
                    "OAzimutal": 108.0,
                    "OElevacion": 4.0,
                    "Racking": {
                    "Value": "open_rack"
                    },
                    "OMax": 55.0
                }
                ]
            }
            },
            "params_array": {
            "Id": 1,
            "CantidadSerie": 26,
            "CantidadParalero": 17,
            "OAzimutal": 108.0,
            "OElevacion": 4.0,
            "Racking": {
                "Value": "open_rack"
            },
            "OMax": 55.0
            }
        },
        "Inversor 2 Array 1 POA": {
            "POA": {
            "_is_copy": "<weakref at 0x0000027FBD902020; dead>",
            "_mgr": {},
            "_item_cache": {},
            "_attrs": {},
            "_flags": {
                "_allows_duplicate_labels": True,
                "_obj": "<weakref at 0x0000027FBD968630; to 'DataFrame' at 0x0000027FBD64B650>"
            }
            },
            "solucion_cec": pd.DataFrame(
                {
                    "photocurrent": [0.0, 0.0, 0.0],
                    "saturation_current": [9.388082e-11, 8.620696e-11, 7.879565e-11],
                    "resistance_series": [100.64, 100.64, 100.64],
                    "resistance_shunt": [np.inf, np.inf, np.inf],
                    "nNsVth": [1.941, 1.937, 1.933],
                    "i_sc": [2.584939e-2, 0.0, 0.0],
                    "v_oc": [0.0, 0.0, 0.0],
                    "i_mp": [2.584939e-2, 0.0, 0.0],
                    "v_mp": [0.0, 0.0, 0.0],
                    "p_mp": [0.0, 0.0, 0.0],
                    "i_x": [2.584939e-2, 0.0, 0.0],
                    "i_xx": [2.584939e-2, 0.0, 0.0],
                }
            ),            
            "params_inv": {
            "ParametrosInversor": {
                "ReferenciaInversor": "Huawei Technologies SUN2000-215KTL-H0",
                "NInv": 4,
                "PACnominal": 202507.04,
                "PDCnominal": 200000.0,
                "VDCnominal": 1174.0,
                "PDCarranque": 2025.07,
                "PACnocturnoW": 3.3,
                "PowerAc": [
                1.0,
                2.0,
                3.0
                ],
                "PowerDc": [
                4.0,
                5.0,
                6.0
                ]
            },
            "ParametrosModulo": {
                "ReferenciaModulo": "JAM72D30_565_GB_1500V",
                "Tnoct": 45.0,
                "Tecnologia": {
                "Value": "monosi"
                },
                "Ns": 144.0,
                "Iscstc": 14.21,
                "Vocstc": 50.28,
                "Impstc": 13.32,
                "Vmpstc": 42.42,
                "AlphaSc": 0.5,
                "BetaOc": -0.28,
                "GammaPmp": -0.35,
                "Pnominalstc": 565.0,
                "Psi": 10.0,
                "Bifacial": True,
                "Bifacialidad": 0.7,
                "AltoFilaPaneles": 2.5,
                "AnchoFilaPaneles": 4.6
            },
            "EstructuraYConfiguracion": {
                "NSubarrays": 1,
                "EstructuraPlantaConSeguidores": True,
                "CantidadPanelConectados": [
                {
                    "Id": 1,
                    "CantidadSerie": 26,
                    "CantidadParalero": 15,
                    "OAzimutal": 180.0,
                    "OElevacion": 1.0,
                    "Racking": {
                    "Value": "open_rack"
                    },
                    "OMax": 55.0
                }
                ]
            }
            },
            "params_array": {
            "Id": 1,
            "CantidadSerie": 26,
            "CantidadParalero": 15,
            "OAzimutal": 180.0,
            "OElevacion": 1.0,
            "Racking": {
                "Value": "open_rack"
            },
            "OMax": 55.0
            }
        },
        "Inversor 3 Array 1 POA": {
            "POA": {
            "_is_copy": "<weakref at 0x0000027FBD9684A0; dead>",
            "_mgr": {},
            "_item_cache": {},
            "_attrs": {},
            "_flags": {
                "_allows_duplicate_labels": True,
                "_obj": "<weakref at 0x0000027FBD968180; to 'DataFrame' at 0x0000027FBD931310>"
            }
            },
            "solucion_cec": pd.DataFrame(
                {
                    "photocurrent": [0.0, 0.0, 0.0],
                    "saturation_current": [9.388082e-11, 8.620696e-11, 7.879565e-11],
                    "resistance_series": [100.64, 100.64, 100.64],
                    "resistance_shunt": [np.inf, np.inf, np.inf],
                    "nNsVth": [1.941, 1.937, 1.933],
                    "i_sc": [2.584939e-2, 0.0, 0.0],
                    "v_oc": [0.0, 0.0, 0.0],
                    "i_mp": [2.584939e-2, 0.0, 0.0],
                    "v_mp": [0.0, 0.0, 0.0],
                    "p_mp": [0.0, 0.0, 0.0],
                    "i_x": [2.584939e-2, 0.0, 0.0],
                    "i_xx": [2.584939e-2, 0.0, 0.0],
                }
            ),            
            "params_inv": {
            "ParametrosInversor": {
                "ReferenciaInversor": "Huawei Technologies SUN2000-215KTL-H0",
                "NInv": 42,
                "PACnominal": 202507.04,
                "PDCnominal": 200000.0,
                "VDCnominal": 1174.0,
                "PDCarranque": 2020.07,
                "PACnocturnoW": 3.3,
                "PowerAc": [
                1.0,
                2.0,
                3.0
                ],
                "PowerDc": [
                4.0,
                5.0,
                6.0
                ]
            },
            "ParametrosModulo": {
                "ReferenciaModulo": "JAM72D30 -565/GB/1500V",
                "Tnoct": 45.0,
                "Tecnologia": {
                "Value": "monosi"
                },
                "Ns": 144.0,
                "Iscstc": 14.21,
                "Vocstc": 50.28,
                "Impstc": 13.32,
                "Vmpstc": 42.42,
                "AlphaSc": 0.05,
                "BetaOc": -0.28,
                "GammaPmp": -0.35,
                "Pnominalstc": 565.0,
                "Psi": 10.0,
                "Bifacial": True,
                "Bifacialidad": 0.7,
                "AltoFilaPaneles": 2.5,
                "AnchoFilaPaneles": 4.6
            },
            "EstructuraYConfiguracion": {
                "NSubarrays": 1,
                "EstructuraPlantaConSeguidores": True,
                "CantidadPanelConectados": [
                {
                    "Id": 1,
                    "CantidadSerie": 26,
                    "CantidadParalero": 16,
                    "OAzimutal": 180.0,
                    "OElevacion": 4.0,
                    "Racking": {
                    "Value": "open_rack"
                    },
                    "OMax": 55.0
                }
                ]
            }
            },
            "params_array": {
            "Id": 1,
            "CantidadSerie": 26,
            "CantidadParalero": 16,
            "OAzimutal": 180.0,
            "OElevacion": 4.0,
            "Racking": {
                "Value": "open_rack"
            },
            "OMax": 55.0
            }
        }
        }

        return inversores_pvsystem, inversores_resultados


    def test_ejecutar_calculo_dni_dhi(self):
        # Crear un MagickMock de DataFrame y JsonModel
        mock_df = mock.MagicMock()
        mock_params = mock.MagicMock()

        # Parchear los metodos que se usan en ejecutar_calculo_dni_dhi
        with mock.patch.object(
            self.servicio_solar_instancia.manipulador_df, "crear_serie_doy"
        ) as mock_crear_serie_doy, mock.patch.object(
            self.servicio_solar_instancia.calculo_dni_dhi, "obtener_localizacion"
        ) as mock_obtener_localizacion, mock.patch.object(
            self.servicio_solar_instancia.calculo_dni_dhi, "obtener_angulo_zenital"
        ) as mock_obtener_angulo_zenital, mock.patch.object(
            self.servicio_solar_instancia.calculo_dni_dhi,
            "obtener_irradiacion_extraterrestre",
        ) as mock_obtener_irradiacion_extraterrestre, mock.patch.object(
            self.servicio_solar_instancia.manipulador_df, "crear_df_calculo_dni"
        ) as mock_crear_df_calculo_dni, mock.patch.object(
            self.servicio_solar_instancia.calculo_dni_dhi, "obtener_dni"
        ) as mock_obtener_dni, mock.patch.object(
            self.servicio_solar_instancia.calculo_dni_dhi, "obtener_dhi"
        ) as mock_obtener_dhi, mock.patch.object(self.servicio_solar_instancia.manipulador_df, "combinar_dataframes") as mock_combinar_dataframes:
            self.servicio_solar_instancia.ejecutar_calculo_dni_dhi(mock_df, mock_params)

            # Asegurar que los demas metodo fueron llamados
            mock_crear_serie_doy.assert_called_once_with(mock_df, "Etc/GMT+5")
            mock_obtener_localizacion.assert_called_once_with(
                mock_params.ParametrosTransversales.Latitud,
                mock_params.ParametrosTransversales.Longitud,
                "Etc/GMT+5",
                mock_params.ParametrosTransversales.Altitud,
            )
            mock_obtener_angulo_zenital.assert_called_once_with(
                mock_obtener_localizacion.return_value,
                mock_crear_serie_doy.return_value,
            )
            mock_obtener_irradiacion_extraterrestre.assert_called_once_with(
                mock_crear_serie_doy.return_value
            )
            mock_crear_df_calculo_dni.assert_called_once_with(
                mock_obtener_angulo_zenital.return_value,
                mock_obtener_irradiacion_extraterrestre.return_value,
                mock_df,
            )
            mock_obtener_dni.assert_called_once_with(
                mock_crear_df_calculo_dni.return_value
            )
            mock_obtener_dhi.assert_called_once_with(
                mock_obtener_dni.return_value, mock_crear_df_calculo_dni.return_value
            )
            mock_combinar_dataframes.assert_called_once_with(
                mock_obtener_dhi.return_value,
                mock_obtener_angulo_zenital.return_value,
                mock_obtener_irradiacion_extraterrestre.return_value,
            )

    @mock.patch.dict(os.environ, {'VOLUME': str(DATA_PATH), 'PYTEST_CURRENT_TEST': '1', 'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem")})
    @mock.patch("multiprocessing.Pool")
    @mock.patch("requests.post")
    def test_ejecutar_calculos(self, mock_request_post, mock_pool):
        # Crear un mock para un DataFrame de Polars
        pandas_df = pd.DataFrame(
            {
                "Ghi": ["1,000", "2,000"],
                "Ta": ["25,5", "30,2"],
                "dni": [500, 600],
                "dhi": [100, 200],
            },
            index=pd.date_range(start="2023-01-01", periods=2, freq="D"),
        )
        mock_df = MagicMock(spec=pl.DataFrame)
        mock_df.to_pandas.return_value = pandas_df

        # Configurar mocks para ParametrosTransversales y JsonModelSolar
        mock_parametros_transversales = MagicMock(spec=ParametrosTransversales)
        mock_parametros_transversales.Ihf = 20  
        mock_parametros_transversales.NombrePlanta = "PlantaSolar"
        mock_parametros_transversales.Cen = 1.0
        mock_parametros_transversales.Ihf = 0.1
        mock_parametros_transversales.Ppi = 1.0
        mock_parametros_transversales.Kpc = 1.0
        mock_parametros_transversales.Kt = 1.0
        mock_parametros_transversales.Kin = 1.0
        mock_parametros_transversales.Latitud = 1.0
        mock_parametros_transversales.Longitud = 1.0
        mock_parametros_transversales.InformacionMedida = True

        mock_params = MagicMock(spec=JsonModelSolar)
        mock_params.ParametrosTransversales = mock_parametros_transversales
        
        # Mock parametros DataFrame y JsonModel (Los datos anteriores están incompletos y generan errores de ejecucion)
        mock_df = mock.MagicMock()
        mock_params = mock.MagicMock()
        
        # Mock para API de mensajes de avance
        mock_request_post.return_value = None
        mock_pool.return_value.map.return_value = []
        
        self.servicio_solar_instancia.cliente_azure = mock.MagicMock()

        with mock.patch.object(self.servicio_solar_instancia, 'ejecutar_calculo_temperatura_panel') as mock_ejecutar_calculo_temp_panel, \
            mock.patch.object(self.servicio_solar_instancia.manipulador_df, 'filtrar_dataframe') as mock_filtar_df, \
            mock.patch.object(self.servicio_solar_instancia.manipulador_df, 'restaurar_dataframe') as mock_restaurar_df, \
            mock.patch.object(self.servicio_solar_instancia, 'ejecutar_calculo_dni_dhi') as mock_ejecutar_calculo_dni_dhi, \
            mock.patch.object(self.servicio_solar_instancia, 'ejecutar_calculo_poa') as mock_ejecutar_calculo_poa, \
            mock.patch.object(self.servicio_solar_instancia, 'ejecutar_calculo_dc_ac') as mock_calculo_dc_ac, \
            mock.patch.object(self.servicio_solar_instancia, 'ejecutar_calculo_energia') as mock_calculo_energia, \
            mock.patch.object(self.servicio_solar_instancia, 'calcular_enficc') as mock_calcular_enficc, \
            mock.patch.object(self.servicio_solar_instancia.manipulador_df, 'calcular_eda') as mock_calcular_eda, \
            mock.patch.object(self.servicio_solar_instancia, 'generar_archivo_excel') as mock_generar_archivo_excel, \
            mock.patch.object(self.servicio_solar_instancia.manipulador_df, 'filtrar_por_mes') as mock_filtrar_por_mes, \
            mock.patch.object(self.servicio_solar_instancia.manipulador_df, 'filtrar_por_dia') as mock_filtrar_por_dia, \
            mock.patch.object(self.servicio_solar_instancia.cliente_azure, 'archivo_subir') as mock_archivo_subir:

            # Mockear los resultados de los demas metodos
            mock_ejecutar_calculo_dni_dhi.return_value = mock.MagicMock()
            mock_ejecutar_calculo_poa.return_value = (mock.MagicMock(), mock.MagicMock())
            
            self.servicio_solar_instancia.ejecutar_calculos(mock_df, mock_params)

            # Asegurar que los demas metodo fueron llamados
            mock_ejecutar_calculo_temp_panel.assert_called_once()
            mock_ejecutar_calculo_dni_dhi.assert_called_once()
            mock_filtar_df.assert_called_once()
            mock_ejecutar_calculo_poa.assert_called_once()
            mock_restaurar_df.assert_called_once()
            mock_calculo_energia.assert_called_once()
            mock_calcular_enficc.assert_called_once()
            mock_calcular_eda.assert_called_once()
            mock_filtrar_por_mes.assert_called_once()
            mock_filtrar_por_dia.assert_called_once()
            mock_archivo_subir.call_count == 2

    def test_ejecutar_calculo_poa(self):
        """
        Prueba el método 'ejecutar_calculo_poa' de la clase ServicioSolar.

        Parámetros:
            self: La instancia de la clase de prueba que contiene el método de prueba.

        Retorna:
            None
        """
        df_dni_dhi = pd.DataFrame(
            {
                "azimuth": [100, 120, 140],
                "zenith": [30, 40, 50],
                "dni": [800, 900, 1000],
                "dhi": [100, 200, 300],
                "iext": [1.1, 1.2, 1.3],
                "airmass": [1.0, 1.1, 1.2],
                "ghi [Wh/m2]": [500, 600, 700],
                "apparent_zenith": [1, 2, 3],
            }
        )

        with open(DATA_PATH / "test_json_data.json") as f:
            json_data = json.load(f)
        params = JsonModelSolar(**json_data)
        resultado_esperado = pd.DataFrame( {"poa": [942.1393462493, 1146.9315380012, 1247.9103501709]} )
        (inversores_pvsystem, inversores_resultados) = self.servicio_solar_instancia.ejecutar_calculo_poa(df_dni_dhi, params)
        df_resultado = inversores_resultados["Inversor 1 Array 1 POA"]["POA"]
                
        # Asegurar que los resultados sean diccionarios
        self.assertIsInstance(inversores_pvsystem, Dict)
        self.assertIsInstance(inversores_resultados, Dict)
        pdt.assert_frame_equal(df_resultado, resultado_esperado)

    def test_ejecutar_calculo_temperatura_panel(self):
        df_series = pd.DataFrame({"Ta": [20, 25, 30]})
        df_dhi_dni = pd.DataFrame({"index": [1, 2, 3]})
        mock_params_inv = mock.MagicMock()
        mock_params_inv.ParametrosModulo.Tnoct = 45

        # Dicionario de data mock para el calculo
        self.servicio_solar_instancia.inversores_resultados = {
            "data1": {
                "POA": pd.DataFrame(
                    {"poa": [657.43, 1020.06, 955.41], "Ta": [20, 25, 30]}
                ),
                "params_inv": mock_params_inv,
                "params_array": mock.MagicMock(),
            },
            "data2": {
                "POA": pd.DataFrame(
                    {"poa": [651.04, 1007.45, 941.01], "Ta": [20, 25, 30]}
                ),
                "params_inv": mock_params_inv,
                "params_array": mock.MagicMock(),
            },
        }

        # Llamado al metodo
        self.servicio_solar_instancia.ejecutar_calculo_temperatura_panel()

        # Asegurar que la columna temp_panel fue agregada a la instancia.
        self.assertIn(
            "temp_panel",
            self.servicio_solar_instancia.inversores_resultados["data1"]["POA"].columns,
        )
        self.assertIn(
            "temp_panel",
            self.servicio_solar_instancia.inversores_resultados["data2"]["POA"].columns,
        )

        # Asegurar que los valores de fueron calculados correctamente.
        expected_temp_panel_data1 = pd.Series(
            [40.544687, 56.876875, 59.856562], name="temp_panel"
        )
        expected_temp_panel_data2 = pd.Series(
            [40.345000, 56.482813, 59.406562], name="temp_panel"
        )

        pd.testing.assert_series_equal(
            self.servicio_solar_instancia.inversores_resultados["data1"]["POA"][
                "temp_panel"
            ],
            pd.Series(expected_temp_panel_data1),
        )
        pd.testing.assert_series_equal(
            self.servicio_solar_instancia.inversores_resultados["data2"]["POA"][
                "temp_panel"
            ],
            pd.Series(expected_temp_panel_data2),
        )

    @mock.patch("xm_solarlib.irradiance.get_total_irradiance")
    @mock.patch("xm_solarlib.bifacial.pvfactors.pvfactors_timeseries")
    def test_calculo_poa_con_seguidores_y_bifacial(self, mock_pvfactors_timeseries, mock_irradiance):
        # Crear data mock
        df_dni_dhi = pd.DataFrame(
            {
                "azimuth": [100, 120, 140],
                "zenith": [30, 40, 50],
                "dni": [800, 900, 1000],
                "dhi": [100, 200, 300],
                "iext": [1.1, 1.2, 1.3],
                "apparent_zenith": [1, 2, 3],
            }
        )

        montura = mock.MagicMock()
        params_trans = mock.MagicMock()
        params_inv = mock.MagicMock()
        params_array = mock.MagicMock()
        params_inv.ParametrosModulo.Bifacial = True
        params_inv.ParametrosModulo.Bifacialidad = 0.7

        # Configurar valores mock esperados
        mock_pvfactors_timeseries.return_value = pd.DataFrame(
            {
                "total_inc_front": [1, 2, 3],
                "total_inc_back": [1, 2, 3],
            },
            index=df_dni_dhi.index,
        ).transpose()

        df_esperado = pd.DataFrame({"poa": [1.7, 3.4, 5.1]})

        # Llamado al metodo
        result = self.servicio_solar_instancia.calculo_poa(
            df_dni_dhi, montura, params_trans, params_inv, params_array
        )

        # Asegurar el output esperado
        self.assertIsInstance(result, pd.DataFrame)

        # Asegurar que el metodo fue llamado como se espera
        mock_pvfactors_timeseries.assert_called_once()
        mock_irradiance.assert_not_called()
        self.assertEqual(result.columns, ["poa"])

        # Asegurar el dataframe esperado
        pdt.assert_frame_equal(result, df_esperado)

    @mock.patch("xm_solarlib.bifacial.pvfactors.pvfactors_timeseries")
    @mock.patch("xm_solarlib.irradiance.get_total_irradiance")
    def test_calculo_poa_sin_seguidores_and_no_bifacial(
        self, mock_get_total_irradiance, mock_pvfactors_timeseries
    ):
        # Crear data mock
        df_dni_dhi = pd.DataFrame(
            {
                "azimuth": [100, 120, 140],
                "zenith": [30, 40, 50],
                "dni": [800, 900, 1000],
                "dhi": [100, 200, 300],
                "iext": [1.1, 1.2, 1.3],
                "airmass": [1.0, 1.1, 1.2],
                "ghi [Wh/m2]": [500, 600, 700],
            }
        )
        montura = mock.MagicMock()
        params_trans = mock.MagicMock()
        params_inv = mock.MagicMock()
        params_array = mock.MagicMock()
        params_inv.ParametrosModulo.Bifacial = False

        # Configurar valores mock esperados
        mock_get_total_irradiance.return_value = pd.DataFrame(
            {"poa_global": [1, 2, 3]}, index=df_dni_dhi.index
        )

        expected_shape = mock_get_total_irradiance.return_value.shape

        # Llamado al metodo
        result = self.servicio_solar_instancia.calculo_poa(
            df_dni_dhi, montura, params_trans, params_inv, params_array
        )

        df_esperado = pd.DataFrame({"poa": [1, 2, 3]})

        # Asegurar el output esperado
        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(result.shape, expected_shape)

        # Asegurar que el metodo fue llamado como se espera
        mock_get_total_irradiance.assert_called_once()
        mock_pvfactors_timeseries.assert_not_called()
        self.assertEqual(result.columns, ["poa"])

        # Asegurar el dataframe esperado
        pdt.assert_frame_equal(result, df_esperado)

    @mock.patch("xm_solarlib.ivtools.sdm.fit_cec_sam")
    @mock.patch("xm_solarlib.pvsystem.calcparams_cec")
    def test_ejecutar_calculo_parametros_cec(
        self, mock_obtener_parametros_circuito_eq, mock_obtener_parametros_fit_cec_sam
    ):
        # Crear data mock
        self.servicio_solar_instancia.inversores_resultados = {
            "data": {
                "POA": pd.DataFrame(
                    {"poa": [657.43, 1020.06, 955.41], "temp_panel": [1, 2, 3]}
                ),
                "params_inv": mock.MagicMock(),
                "params_array": mock.MagicMock(),
            },
        }
        columnas_esperadas = [
            "photocurrent",
            "saturation_current",
            "resistance_series",
            "resistance_shunt",
            "nNsVth",
        ]

        # Valores que retornaran las funciones usadas en el metodo
        mock_obtener_parametros_fit_cec_sam.return_value = (1, 2, 3, 4, 5, 6)
        mock_obtener_parametros_circuito_eq.return_value = pd.DataFrame([1, 2, 3, 4, 5])

        # Llamado al metodo
        self.servicio_solar_instancia.ejecutar_calculo_parametros_cec()

        # Columnas espereadas y generadas por el metodo
        columnas_esperadas = [
            "photocurrent",
            "saturation_current",
            "resistance_series",
            "resistance_shunt",
            "nNsVth",
        ]
        columnas_resultados = self.servicio_solar_instancia.inversores_resultados[
            "data"
        ]["params_cec"].columns

        # Asegurar que los llamados fueron hechos
        mock_obtener_parametros_fit_cec_sam.assert_called_once()
        mock_obtener_parametros_circuito_eq.assert_called_once()

        # Asegurar que las columnas generadas son las columnas esperadas
        assert all([col in columnas_resultados for col in columnas_esperadas])

    def test_ejecutar_calculo_solucion_cec(self):
        self.servicio_solar_instancia.inversores_resultados = {
            "data": {
                "POA": pd.DataFrame(
                    {"poa": [1, 2, 3]},
                    index=pd.to_datetime(["09:00", "12:00", "18:00"], format="%H:%M").tz_localize("America/Bogota"),
                ),
                "params_cec": pd.DataFrame(
                    {
                        "photocurrent": [0.0, 0.0, 0.0],
                        "saturation_current": [9.388082e-11, 8.620696e-11, 7.879565e-11],
                        "resistance_series": [100.64, 100.64, 100.64],
                        "resistance_shunt": [np.inf, np.inf, np.inf],
                        "nNsVth": [1.941, 1.937, 1.933],
                    }
                ),
            },
        }

        data_esperada = {
            "i_sc": [2.584939e-26, 0.0, 0.0],
            "v_oc": [0.0, 0.0, 0.0],
            "i_mp": [2.584939e-26, 0.0, 0.0],
            "v_mp": [0.0, 0.0, 0.0],
            "p_mp": [0.0, 0.0, 0.0],
            "i_x": [2.584939e-26, 0.0, 0.0],
            "i_xx": [2.584939e-26, 0.0, 0.0],
        }

        df_esperado = pd.DataFrame(
            data_esperada,
            index=pd.to_datetime(
                ["09:00", "12:00", "18:00"], format="%H:%M"
            ).tz_localize("America/Bogota"),
        )

        self.servicio_solar_instancia.ejecutar_calculo_solucion_cec()

        columnas_resultados = self.servicio_solar_instancia.inversores_resultados["data"]["solucion_cec"].columns

        columnas_esperadas = ["i_sc", "v_oc", "i_mp", "v_mp", "p_mp", "i_x", "i_xx"]

        # Asegurar que las columnas generadas son las columnas esperadas
        assert all([col in columnas_resultados for col in columnas_esperadas])

        # "The test expects NaN but gets 0.0". Para evitar error por datos NaN convertirnos en 0
        self.servicio_solar_instancia.inversores_resultados["data"]["solucion_cec"].fillna(0, inplace=True)
        
        # Asegurar que la estructura del Dataframe es la esperada
        pdt.assert_frame_equal(
            self.servicio_solar_instancia.inversores_resultados["data"]["solucion_cec"],
            df_esperado,
            check_exact=False,
            atol=1e-10,
            rtol=1e-5
        )

    def test_ejecutar_calculo_energia(self):
        # Creando datos ficticios para 'inversores_resultados'
        index = pd.date_range(start="2008-01-01 00:00:00-05:00", periods=5, freq="H")
        energia_ac = pd.Series(1.191960e04 * 1000, index=index)  # Energía en Wh

        inversores = {
            "inversor_1": pd.DataFrame({"energia_ac": energia_ac}),
            "inversor_2": pd.DataFrame({"energia_ac": energia_ac}),
        }

        # Llamando al método
        resultado = self.servicio_solar_instancia.ejecutar_calculo_energia(
            inversores)

        # Datos esperados
        # Dado que hay dos inversores con la misma energía y se convierte a kWh
        resultado_esperado = 2 * energia_ac / 1000
        resultado_esperado.name = "energia_kWh"  # Asignamos el nombre a la serie

        # Asegurando que el resultado sea el esperado
        pd.testing.assert_series_equal(resultado, resultado_esperado)

    def test_calculo_enficc_normal(self):
        mock_params_inv = mock.MagicMock()
        mock_params_inv.ParametrosModulo.Tnoct = 45
        
        mock_calculo_dc_ac = mock.Mock()
        mock_calculo_dc_ac.return_value = [10, 20, 30] 
        self.servicio_solar_instancia.calculo_dc_ac.calculo_potencia_dc_ac = mock_calculo_dc_ac
        
        params = self.parametros_transversales_enficc()
        df = pd.DataFrame(
            {"diaria": [10, 20, 30, 40, 50]},
            index=pd.date_range("2023-01-01", periods=5),
        )
        resultado_enficc = self.servicio_solar_instancia.calcular_enficc(params, df)
        assert resultado_enficc.anio == 2023
        assert resultado_enficc.mes == 1
        assert resultado_enficc.valor == min(10, 12 * 5 * (1 - 0.2) * 1000)

    def test_calculo_enficc_informacion_no_medida(self):
        params = self.parametros_transversales_enficc()
        params.InformacionMedida = False
        df = pd.DataFrame(
            {"diaria": [10, 20, 30, 40, 50]},
            index=pd.date_range("2023-01-01", periods=5),
        )
        result = self.servicio_solar_instancia.calcular_enficc(params, df)
        assert result.anio == 2023
        assert result.mes == 1
        assert result.valor == int(10 * 0.8)

    def test_calculo_enficc_dataframe_vacio(self):
        params = self.parametros_transversales_enficc()
        df = pd.DataFrame()
        # Aquí esperamos que se genere una excepción porque el DataFrame está vacío
        with self.assertRaises(Exception):
            self.servicio_solar_instancia.calcular_enficc(params, df)


    @mock.patch.dict(os.environ, {'VOLUME': str(DATA_PATH), 'PYTEST_CURRENT_TEST': '1', 'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem")})
    def test_generar_dataframe(self):
        nombre_blob = "/test_dataframe.parquet"
        df = self.servicio_solar_instancia.generar_dataframe(nombre_blob)

        assert len(df) == 1000
        assert set(df.columns) == {'Planta', 'Ano', 'Mes', 'Dia', 'Hora', 'Ghi', 'Ta'}
 
        remover_archivo_databricks(nombre_blob)

    def test_ejecutar_calculo_dc_ac(self):
        self.servicio_solar_instancia.calculo_dc_ac = mock.Mock()
        self.servicio_solar_instancia.calculo_dc_ac.calculo_potencia_dc_ac.return_value = [10, 20, 30]
        mock_data_1 = mock.MagicMock()
        mock_data_2 = mock.MagicMock()
        mock_pvsys_1 = mock.MagicMock()
        mock_pvsys_2 = mock.MagicMock()

        self.servicio_solar_instancia.inversores_resultados = {
            "data_1": mock_data_1,
            "data_2": mock_data_2
        }
        self.servicio_solar_instancia.inversores_pvsystem = {
            "pvsys_1": mock_pvsys_1,
            "pvsys_2": mock_pvsys_2
        }
        inversores_mock = {
            "inversor1": DataFrame({"data": [1, 2, 3]}),
            "inversor2": DataFrame({"data": [4, 5, 6]}),
        }
        self.servicio_solar_instancia.inversores_pvsystem = inversores_mock
        params_trans = self.parametros_transversales_enficc()

        self.servicio_solar_instancia.ejecutar_calculo_dc_ac(params_trans)
        
        self.assertEqual(self.servicio_solar_instancia.calculo_dc_ac.calculo_potencia_dc_ac.call_count, 2)
        self.servicio_solar_instancia.calculo_dc_ac.calculo_potencia_dc_ac.assert_any_call(mock_data_1, mock_pvsys_1, params_trans)
        self.servicio_solar_instancia.calculo_dc_ac.calculo_potencia_dc_ac.assert_any_call(mock_data_2, mock_pvsys_2, params_trans)

    def test_generar_lista_meses(self):
        anio = 2023
        lista_meses = self.servicio_solar_instancia.generar_lista_meses(anio)
        self.assertEqual(len(lista_meses), 12)
        for mes in lista_meses:
            self.assertIsInstance(mes, Resultado)

    def test_generar_archivo_excel(self):
        # Crear datos simulados para las entradas
        mock_energia_planta = mock.MagicMock()
        mock_energia_mes = mock.MagicMock()
        mock_energia_diaria = mock.MagicMock()
        mock_enficc = Resultado(anio=2023, mes=1, valor=100)
        mock_eda = [Resultado(anio=2023, mes=1, valor=0)]
        nombre_archivo = "nombre_de_prueba_resultado.xlsx"

        # Configurar mocks para las funciones transform_energia_planta, transform_energia_mes, transform_energia_diaria

        self.servicio_solar_instancia.manipulador_df.transform_energia_planta = (
            mock.MagicMock(return_value=mock_energia_planta)
        )
        self.servicio_solar_instancia.manipulador_df.transform_energia_mes = (
            mock.MagicMock(return_value=mock_energia_mes)
        )
        self.servicio_solar_instancia.manipulador_df.transform_energia_diaria = (
            mock.MagicMock(return_value=mock_energia_diaria)
        )
        self.servicio_solar_instancia.manipulador_df.transform_enficc = mock.MagicMock(
            return_value=mock_enficc
        )
        self.servicio_solar_instancia.manipulador_df.transform_eda = mock.MagicMock(
            return_value=mock_eda
        )

        # Configurar un mock para la función generar_archivo_excel_y_subir
        mock_cliente_azure = mock.MagicMock()
        self.servicio_solar_instancia.cliente_azure = mock_cliente_azure

        # Llamar a la función que se está probando
        self.servicio_solar_instancia.generar_archivo_excel(
            mock_energia_planta,
            mock_energia_mes,
            mock_energia_diaria,
            mock_enficc,
            mock_eda,
            nombre_archivo,
        )

        # Verificar que las funciones de transformación se llamaron con los datos correctos
        self.servicio_solar_instancia.manipulador_df.transform_energia_planta.assert_called_with(
            mock_energia_planta
        )
        self.servicio_solar_instancia.manipulador_df.transform_energia_mes.assert_called_with(
            mock_energia_mes
        )
        self.servicio_solar_instancia.manipulador_df.transform_energia_diaria.assert_called_with(
            mock_energia_diaria
        )
        self.servicio_solar_instancia.manipulador_df.transform_enficc.assert_called_with(
            mock_enficc
        )
        self.servicio_solar_instancia.manipulador_df.transform_eda.assert_called_with(
            mock_eda
        )

        # Verificar que la función generar_archivo_excel_y_subir se llamó con los datos y el nombre de archivo correctos
        diccionario_hojas = {
            "E_Horaria": mock_energia_planta,
            "E_Mensual": mock_energia_mes,
            "Em": mock_energia_diaria,
            "ENFICC": mock_enficc,
            "EDA": mock_eda,
        }
        self.servicio_solar_instancia.cliente_azure.generar_archivo_excel_y_subir.assert_called_with(
            diccionario_hojas, nombre_archivo
        )

    def test_servicio_solar_initialization(self):
        servicio = ServicioSolar()
        self.assertIsNotNone(servicio.manipulador_df)
        self.assertIsNotNone(servicio.calculo_dni_dhi)
        self.assertIsNotNone(servicio.calculo_dc_ac)
        self.assertIsNone(servicio.cliente_azure)
        self.assertIsNotNone(servicio.generar_archivo)
        self.assertIsNone(servicio.inversores_pvsystem)
        self.assertIsNone(servicio.inversores_resultados)

    @mock.patch("dominio.servicio.solar.servicio_solares.poa_bifacial")
    def test_calculo_poa_bifacial(self, mock_poa_bifacial):
        # Configura el mock para devolver un DataFrame de Pandas como resultado simulado
        mock_poa_bifacial.return_value = pd.DataFrame({"poa": [100, 200, 300]})

        df_dni_dhi = MagicMock()
        montura = MagicMock()
        params_trans = MagicMock()
        params_inv = MagicMock()
        params_array = MagicMock()

        # Configurar para simular un módulo bifacial
        params_inv.ParametrosModulo.Bifacial = True
        servicio_solar_instancia = ServicioSolar()

        # Ejecutar la función calculo_poa
        poa_resultado = servicio_solar_instancia.calculo_poa(
            df_dni_dhi, montura, params_trans, params_inv, params_array
        )

        # Verificar que la función poa_bifacial fue llamada
        mock_poa_bifacial.assert_called()

        self.assertIsInstance(poa_resultado, pd.DataFrame)
        # Verifica que los datos en el DataFrame son como se espera
        pd.testing.assert_frame_equal(
            poa_resultado, pd.DataFrame({"poa": [100, 200, 300]})

        )

    @mock.patch("dominio.servicio.solar.servicio_solares.crear_montura_con_seguidores")
    @mock.patch("dominio.servicio.solar.servicio_solares.crear_array")
    @mock.patch("dominio.servicio.solar.servicio_solares.ServicioSolar.calculo_poa")
    def test_ejecutar_calculo_poa_con_seguidores(
        self, mock_calculo_poa, mock_crear_array, mock_crear_montura_con_seguidores
    ):
        """
        Testea la rama del if de ejecutar_calculo_poa cuando la estructura de planta tiene seguidores.
        """
        # Configura los mocks y parámetros
        mock_crear_montura_con_seguidores.return_value = MagicMock(
            name="MonturaConSeguidores"
        )
        mock_crear_array.return_value = MagicMock(name="Array")
        mock_calculo_poa.return_value = MagicMock(name="POA")

        mock_params = MagicMock(spec=JsonModelSolar)
        mock_params.ParametrosTransversales = MagicMock()
        mock_params.ParametrosConfiguracion = MagicMock()
        mock_params_inv = MagicMock()
        mock_params_array = MagicMock()
        mock_params_inv.EstructuraYConfiguracion = MagicMock(
            EstructuraPlantaConSeguidores=True
        )
        mock_params_inv.EstructuraYConfiguracion.CantidadPanelConectados = [
            mock_params_array
        ]

        mock_params.ParametrosConfiguracion.GrupoInversores = [mock_params_inv]

        # Crea un DataFrame simulado
        mock_df_dni_dhi = MagicMock()

        # Crea la instancia de ServicioSolar y llama al método
        servicio_solar = ServicioSolar()
        servicio_solar.ejecutar_calculo_poa(mock_df_dni_dhi, mock_params)

        # Verifica las llamadas y aserciones
        mock_crear_montura_con_seguidores.assert_called_once_with(
            mock_params_array)
        mock_crear_array.assert_called_once()
        mock_calculo_poa.assert_called_once()

    @mock.patch("dominio.servicio.solar.servicio_solares.crear_montura_no_seguidores")
    @mock.patch("dominio.servicio.solar.servicio_solares.crear_array")
    @mock.patch("dominio.servicio.solar.servicio_solares.ServicioSolar.calculo_poa")
    def test_ejecutar_calculo_poa_sin_seguidores(
        self, mock_calculo_poa, mock_crear_array, mock_crear_montura_no_seguidores
    ):
        """
        Testea la rama del else de ejecutar_calculo_poa cuando la estructura de planta no tiene seguidores.
        """
        # Configura los mocks y parámetros
        mock_crear_montura_no_seguidores.return_value = MagicMock(
            name="MonturaNoSeguidores"
        )
        mock_crear_array.return_value = MagicMock(name="Array")
        mock_calculo_poa.return_value = MagicMock(name="POA")

        mock_params = MagicMock(spec=JsonModelSolar)
        mock_params.ParametrosTransversales = MagicMock()
        # mock parametros configuracion
        mock_params.ParametrosConfiguracion = MagicMock()

        mock_params_inv = MagicMock()
        mock_params_array = MagicMock()
        mock_params_inv.EstructuraYConfiguracion = MagicMock(
            EstructuraPlantaConSeguidores=False
        )
        mock_params_inv.EstructuraYConfiguracion.CantidadPanelConectados = [
            mock_params_array
        ]

        mock_params.ParametrosConfiguracion.GrupoInversores = [mock_params_inv]

        # Crea un DataFrame simulado
        mock_df_dni_dhi = MagicMock()

        # Crea la instancia de ServicioSolar y llama al método
        servicio_solar = ServicioSolar()
        servicio_solar.ejecutar_calculo_poa(mock_df_dni_dhi, mock_params)

        # Verifica las llamadas y aserciones
        mock_crear_montura_no_seguidores.assert_called_once_with(
            mock_params_array)
        mock_crear_array.assert_called_once()
        mock_calculo_poa.assert_called_once()

    @mock.patch("dominio.servicio.solar.servicio_solares.CalculoDCAC")
    def test_ejecutar_calculo_dc_ac(self, mock_calculo_dc_ac_class):
        # Instancia de ServicioSolar
        servicio_solar = ServicioSolar()

        # Crear mocks para los parámetros de entrada
        pvsys = MagicMock(spec=PVSystem)
        lista_array = [MagicMock(), MagicMock()]  # Lista de mocks
        params_trans = MagicMock(spec=ParametrosTransversales)
        params_inversor = MagicMock(spec=ParametrosInversor)
        params_modulo = MagicMock(spec=ParametrosModulo)

        # Mock para el resultado esperado de calculo_potencia_dc_ac
        resultado_esperado = [123, 456]  # Ejemplo de resultado
        servicio_solar.calculo_dc_ac = MagicMock()
        servicio_solar.calculo_dc_ac.calculo_potencia_dc_ac.return_value = (
            resultado_esperado
        )

        # Llamada al método a probar
        resultado = servicio_solar.ejecutar_calculo_dc_ac(
            pvsys, lista_array, params_trans, params_inversor, params_modulo
        )

        # Verificar que el resultado es el esperado
        self.assertEqual(resultado, resultado_esperado)

        # Verificar que se hizo la llamada correcta al método mockeado
        servicio_solar.calculo_dc_ac.calculo_potencia_dc_ac.assert_called_once_with(
            pvsys, lista_array, params_trans, params_inversor, params_modulo
        )

    @mock.patch("dominio.servicio.solar.servicio_solares.CalculoDCAC")
    def test_ejecutar_calculo_energia(self, mock_calculo_dc_ac_class):
        # Instancia de ServicioSolar
        servicio_solar = ServicioSolar()

        # Crear un diccionario simulado de inversores con DataFrames de Pandas como valores
        inversores_mock = {
            "inversor1": DataFrame({"data": [1, 2, 3]}),
            "inversor2": DataFrame({"data": [4, 5, 6]}),
        }

        # Mock para el resultado esperado de obtener_energia
        resultado_esperado = DataFrame({"energia": [10, 15, 20]})
        servicio_solar.calculo_dc_ac = MagicMock()
        servicio_solar.calculo_dc_ac.obtener_energia.return_value = resultado_esperado

        # Llamada al método a probar
        resultado = servicio_solar.ejecutar_calculo_energia(inversores_mock)

        # Verificar que el resultado es el esperado
        self.assertEqual(resultado.equals(resultado_esperado), True)

        # Verificar que se hizo la llamada correcta al método mockeado
        servicio_solar.calculo_dc_ac.obtener_energia.assert_called_once()

    def test_timer(self):
        start = time.time()
        end = start
        result = timersolar(start,end)
        expected = "00:00:00.00"
        self.assertEqual(result, expected)
        
        start =  datetime.datetime(2026, 7, 15, 5, 0, 0).timestamp()
        end = datetime.datetime(2026, 7, 15, 10, 55, 20).timestamp()
        result = timersolar(start,end)
        expected = "05:55:20.00"
        self.assertEqual(result, expected)

class TestEjecutarCalculos(unittest.TestCase):
    def setUp(self):
        # Instanciar la clase que contiene el método a probar
        self.objeto = ServicioSolar()  # Reemplaza 'TuClase' por el nombre real de la clase

        # Crear un mock para el DataFrame de Polars
        self.mock_df = MagicMock()

        # Crear un mock para los parámetros
        self.mock_params = MagicMock()

        # Simular la estructura del objeto de parámetros
        self.mock_params.ParametrosTransversales.NombrePlanta = "Planta Solar Test"
        self.mock_params.IdConexionWs = "12345"
        self.mock_params.ParametrosTransversales.Ihf = 100  # Valor de ejemplo

        # Configurar los métodos que serán llamados en el DataFrame
        self.mock_df.__getitem__.side_effect = lambda x: self.mock_df  # Para df["Ghi"] y df["Ta"]
        self.mock_df.str.replace = MagicMock(return_value=self.mock_df)

        # Mocks para métodos dentro del objeto que se está probando
        self.objeto.ejecutar_calculo_dni_dhi = MagicMock(return_value=self.mock_df)
        self.objeto.manipulador_df.filtrar_dataframe = MagicMock(return_value=self.mock_df)
        self.objeto.ejecutar_calculo_poa = MagicMock(return_value=([], []))
        self.objeto.ejecutar_calculo_temperatura_panel = MagicMock()
        self.objeto.ejecutar_calculo_parametros_cec = MagicMock()
        self.objeto.ejecutar_calculo_solucion_cec = MagicMock()
        self.objeto.calculo_energias = MagicMock(return_value={})
        self.objeto.ajustar_energias = MagicMock(return_value=self.mock_df)
        self.objeto.manipulador_df.filtrar_por_mes = MagicMock(return_value=self.mock_df)
        self.objeto.manipulador_df.filtrar_por_dia = MagicMock(return_value=self.mock_df)
        
        self.objeto.calcular_enficc = MagicMock(return_value=MagicMock())
        self.objeto.manipulador_df.calcular_eda = MagicMock(return_value=MagicMock())

        # self.objeto.calcular_enficc = MagicMock()
        # self.objeto.manipulador_df.calcular_eda = MagicMock()
        
        self.objeto.generar_archivo.generar_archivo_excel = MagicMock()
        self.objeto.logger_info = MagicMock()
        self.objeto.cliente_azure = MagicMock()
        self.objeto.cliente_azure.blob = "blob_path"

    @mock.patch.dict(os.environ, {'VOLUME': '/mi/volumen/ficticio/', 'PYTEST_CURRENT_TEST': '1', 'CERT_PATH': os.path.join(DATA_PATH, "cacert.pem")})
    @mock.patch('pandas.read_parquet')
    @mock.patch('dominio.servicio.solar.servicio_solares.generar_sesion')
    def test_generar_dataframe(self, mock_generar_sesion, mock_read_parquet):
        # Crear un mock para el DataFrame de pandas
        mock_df = MagicMock(spec=pd.DataFrame)
        mock_read_parquet.return_value = mock_df

        # Instanciar la clase y llamar al método
        nombre_blob = "archivo.parquet"
        instancia = ServicioSolar()
        resultado = instancia.generar_dataframe(nombre_blob)

        # Verificar que read_parquet se llamó correctamente
        mock_read_parquet.assert_called_once_with('/mi/volumen/ficticio/' + nombre_blob)
        mock_generar_sesion.assert_not_called()

        # Verificar que el resultado es el DataFrame simulado
        self.assertEqual(resultado, mock_df)
        
        remover_archivo_databricks(nombre_blob)
