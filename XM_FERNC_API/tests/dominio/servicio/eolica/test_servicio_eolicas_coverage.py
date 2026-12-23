from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd
import polars as pl
import xarray as xr

from XM_FERNC_API.dominio.servicio.eolica import servicio_eolicas as modulo
from XM_FERNC_API.dominio.servicio.eolica.servicio_eolicas import (
    ServicioEolicas,
    convert_xarray,
)


def servicio_sin_inicializar():
    servicio = ServicioEolicas.__new__(ServicioEolicas)
    servicio.sesion_spark = MagicMock()
    servicio.logger_info = MagicMock()
    servicio.manipulador_modelos = MagicMock()
    servicio.manipulador_estructura = MagicMock()
    servicio.manipulador_df = MagicMock()
    servicio.calculo_temp_presion_densidad = MagicMock()
    servicio.correccion_parques = MagicMock()
    servicio.ordenamiento = MagicMock()
    servicio.ajuste_curvas = MagicMock()
    servicio.calculo_pcc = MagicMock()
    servicio.generar_archivo = MagicMock()
    return servicio


def aerogenerador(identificador=1, torre='torre-1'):
    return SimpleNamespace(
        id_aero=identificador,
        id_torre=torre,
        modelo='modelo-1',
        dist_pcc=10,
        df=pd.DataFrame(
            {'VelocidadViento': [5.0, 6.0], 'DireccionViento': [90.0, 100.0], 'DenBuje': [1.1, 1.2]},
            index=pd.date_range('2024-01-01', periods=2),
        ),
    )


def estructura_viento():
    return xr.Dataset(
        {
            'direccion_viento': (['turbina', 'tiempo'], [[90.0, 100.0]]),
            'velocidad_viento': (['turbina', 'tiempo'], [[5.0, 6.0]]),
        },
        coords={'turbina': [1], 'tiempo': pd.date_range('2024-01-01', periods=2)},
    )


def test_convert_xarray_reformatea_variables():
    dataset = xr.Dataset({'velocidad': (['tiempo'], [1.0])}, coords={'tiempo': [0]})
    assert convert_xarray(dataset, 0) == {'velocidad': 1.0}

    nested = MagicMock()
    nested.sel.return_value.to_dict.return_value = {
        'data_vars': {'velocidad': {'valores': {'data': [1.0, 2.0]}, 'unidad': 'm/s'}}
    }
    assert convert_xarray(nested, 0)['velocidad'] == {
        'valores': [1.0, 2.0], 'unidad': 'm/s'
    }


def test_constructor_inicializa_dependencias_y_sesion():
    with patch.object(modulo, 'generar_sesion', return_value='spark'), \
            patch.object(modulo, 'ManipuladorDataframe'), \
            patch.object(modulo, 'ManipuladorModelos'), \
            patch.object(modulo, 'ManipuladorEstructura'), \
            patch.object(modulo, 'CalculoTempPresionDensidad'), \
            patch.object(modulo, 'CorregirCurvas'), \
            patch.object(modulo, 'CalculoPcc'), \
            patch.object(modulo, 'Ordenamiento'), \
            patch.object(modulo, 'CorreccionVelocidadParque'), \
            patch.object(modulo, 'GenerarArchivoExcel'), \
            patch.object(modulo, 'DbLogger'):
        servicio = ServicioEolicas()

    assert servicio.sesion_spark == 'spark'


def test_obtener_sesion_spark_reutiliza_y_crea_sesion():
    servicio = servicio_sin_inicializar()
    sesion = servicio.sesion_spark
    assert servicio.obtener_sesion_spark() is sesion

    servicio.sesion_spark = None
    nueva_sesion = object()
    with patch.object(modulo, 'generar_sesion', return_value=nueva_sesion):
        assert servicio.obtener_sesion_spark() is nueva_sesion


def test_generar_dataframe_reporta_y_propaga_error():
    servicio = servicio_sin_inicializar()
    with patch.dict('os.environ', {'VOLUME': '/volumen/'}), \
            patch.object(modulo.pd, 'read_parquet', side_effect=OSError('archivo invalido')):
        try:
            servicio.generar_dataframe('datos.parquet')
        except OSError as error:
            assert str(error) == 'archivo invalido'
        else:
            raise AssertionError('Se esperaba propagar el error de lectura')


def test_ejecutar_calculos_finaliza_y_limpia_archivo_sin_medicion():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(
        ParametrosTransversales=SimpleNamespace(InformacionMedida=False, NombrePlanta='Planta'),
        ArchivoSeries=SimpleNamespace(Nombre='serie.parquet'),
    )
    with patch.object(servicio, 'generar_dataframe', side_effect=RuntimeError('fallo controlado')), \
            patch.object(modulo, 'remover_archivo_databricks') as remover:
        resultado = servicio.ejecutar_calculos(params)

    assert resultado is not None
    remover.assert_called_once_with('serie.parquet')


def test_ejecutar_calculos_limpia_archivos_de_torres_con_medicion():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(
        ParametrosTransversales=SimpleNamespace(InformacionMedida=True, NombrePlanta='Planta'),
        ParametrosConfiguracion=SimpleNamespace(
            SistemasDeMedicion=[SimpleNamespace(ArchivoSeriesRelacionado='torre.parquet')],
            ParametroConexion=[SimpleNamespace(Resistencia=1.0)],
        ),
        IdConexionWs=None,
    )
    with patch.object(servicio, '_ServicioEolicas__obtener_promedio_resistencia', side_effect=RuntimeError('fallo')), \
            patch.object(modulo, 'remover_archivo_databricks') as remover:
        servicio.ejecutar_calculos(params)

    remover.assert_called_once_with('torre.parquet')


def test_ejecutar_calculos_cubre_preparacion_con_medicion():
    servicio = servicio_sin_inicializar()
    torre = SimpleNamespace(ArchivoSeriesRelacionado='torre.parquet')
    params = SimpleNamespace(
        ParametrosTransversales=SimpleNamespace(InformacionMedida=True, Offshore=False, NombrePlanta='Planta'),
        ParametrosConfiguracion=SimpleNamespace(SistemasDeMedicion=[torre], ParametroConexion=[]),
        IdConexionWs=None,
    )
    torres = {'torre-1': object()}
    aerogeneradores = {'aero-1': object()}
    with patch.object(servicio, '_ServicioEolicas__obtener_promedio_resistencia', return_value=0.0), \
            patch.object(servicio, 'actualizar_aerogenerador_a_torre_cercana', return_value=(params, torres)), \
            patch.object(servicio.manipulador_estructura, 'crear_dict_modelos_aerogeneradores', return_value=({}, aerogeneradores)), \
            patch.object(servicio, 'ejecutar_calculo_temperatura_presion_densidad', return_value=torres), \
            patch.object(servicio.manipulador_df, 'obtener_serie_tiempo_eolica', return_value=pd.date_range('2024-01-01', periods=1)), \
            patch.object(servicio.manipulador_estructura, 'agregar_pcc', return_value=aerogeneradores), \
            patch.object(servicio.calculo_pcc, 'calculo_pcc_aerogenerador', return_value=aerogeneradores), \
            patch.object(servicio, '_ServicioEolicas__asignar_df_aerogeneradores', return_value=aerogeneradores), \
            patch.object(servicio.ordenamiento, 'ordenamiento_vectorizado', side_effect=RuntimeError('fin de preparación')), \
            patch.object(modulo, 'remover_archivo_databricks') as remover:
        servicio.ejecutar_calculos(params)

    remover.assert_called_once_with('torre.parquet')


def test_ejecutar_calculos_maneja_base_excepcion():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(
        ParametrosTransversales=SimpleNamespace(InformacionMedida=False, Offshore=False, NombrePlanta='Planta'),
        ParametrosConfiguracion=SimpleNamespace(ParametroConexion=[]),
        ArchivoSeries=SimpleNamespace(Nombre='serie.parquet'),
        IdConexionWs=None,
    )
    with patch.object(servicio, '_ServicioEolicas__obtener_promedio_resistencia', side_effect=modulo.BaseExcepcion('error', 'tarea', 'mensaje')), \
            patch.object(modulo, 'remover_archivo_databricks'):
        resultado = servicio.ejecutar_calculos(params)

    assert resultado.obtener_error() == 'error'


def test_ejecutar_calculos_completa_flujo_sin_medicion():
    servicio = servicio_sin_inicializar()
    tiempos = pd.date_range('2024-01-01', periods=2)
    params_trans = SimpleNamespace(
        InformacionMedida=False, Offshore=False, NombrePlanta='Planta', Cen=2.0, Ihf=10.0,
    )
    params = SimpleNamespace(
        ParametrosTransversales=params_trans,
        ParametrosConfiguracion=SimpleNamespace(ParametroConexion=[SimpleNamespace(Resistencia=1.0)]),
        ArchivoSeries=SimpleNamespace(Nombre='serie.parquet'),
        IdConexionWs=None,
    )
    curvas = xr.Dataset(
        {'cur_vel': (['turbina', 'curva'], [[1.0]]), 'cur_coef': (['turbina', 'curva'], [[0.5]])}
    )
    estructura = xr.Dataset(
        {'velocidad_viento': (['turbina', 'tiempo'], [[5.0, 6.0]])},
        coords={'turbina': [1], 'tiempo': tiempos},
    )
    estructura_potencia = estructura.copy()
    estructura_potencia['potencia'] = (['turbina', 'tiempo'], [[10.0, 20.0]])
    servicio.manipulador_estructura.crear_dict_modelos_aerogeneradores.return_value = ({}, {})
    servicio.ejecutar_calculo_temperatura_presion_densidad = MagicMock(
        return_value={'dataframe': pd.DataFrame()}
    )
    servicio.manipulador_df.obtener_serie_tiempo_eolica.return_value = tiempos
    servicio.ordenamiento.ordenamiento_vectorizado.return_value = {}
    servicio.manipulador_df.filtrar_por_mes.return_value = pd.DataFrame()
    servicio.manipulador_df.filtrar_por_dia.return_value = pd.DataFrame(
        {'diaria': [10.0]}, index=pd.DatetimeIndex(['2024-01-01'])
    )
    servicio.calcular_enficc = MagicMock(return_value=SimpleNamespace(valor=12.4))
    servicio.manipulador_df.calcular_eda.return_value = {'eda': 1}
    servicio.sesion_spark.createDataFrame.return_value = 'potencia-dataframe'

    with patch.object(servicio, 'generar_dataframe', return_value=pd.DataFrame()), \
            patch.object(servicio, '_ServicioEolicas__ejecutar_calculos_correccion_parques', return_value=(
                curvas, pd.DataFrame(), 1, 'df-data', pd.DataFrame({1: [1.0, 1.0]}, index=tiempos), estructura,
            )), \
            patch.object(modulo.workers, 'wrapper_efecto_estela_vectorizado', return_value=[[1.0], [2.0]]), \
            patch.object(servicio, '_ServicioEolicas__calculo_potencia_vectorizado', return_value=estructura_potencia), \
            patch.object(modulo, 'remover_archivo_databricks'):
        resultado = servicio.ejecutar_calculos(params)

    assert resultado.archivo_resultados == 'serie_resultado.xlsx'


def test_correccion_parques_sin_offshore_crea_dataframe_spark():
    servicio = servicio_sin_inicializar()
    aero = aerogenerador()
    modelos = {'modelo-1': SimpleNamespace(
        altura_buje=80.0, diametro_rotor=100.0, den_nominal=1.2,
        t_min=-10.0, t_max=40.0, p_nominal=2000.0,
    )}
    ordenamiento = {pd.Timestamp('2024-01-01'): pd.DataFrame({'id_turbina': [1]})}
    curvas = xr.Dataset({'cur_vel': (['turbina', 'curva'], [[1.0]]), 'cur_coef': (['turbina', 'curva'], [[0.5]])})
    servicio.sesion_spark.createDataFrame.return_value = 'df-spark'
    with patch.object(servicio, '_ServicioEolicas__estructura_xarray_vectorizado', return_value=estructura_viento()), \
            patch.object(servicio, '_ServicioEolicas__estructura_xarray_curvas', return_value=curvas):
        resultado = servicio._ServicioEolicas__ejecutar_calculos_correccion_parques(
            SimpleNamespace(ParametrosTransversales=SimpleNamespace(NombrePlanta='Planta')),
            {1: aero}, modelos, False, ordenamiento, pd.date_range('2024-01-01', periods=1), 0.1, 0.2,
        )

    assert resultado[2] == 1
    assert resultado[3] == 'df-spark'
    assert 'velocidad_grandes_parques' in resultado[5]


def test_correccion_parques_offshore_procesa_resultados():
    servicio = servicio_sin_inicializar()
    aero = aerogenerador()
    modelos = {'modelo-1': SimpleNamespace(
        altura_buje=80.0, diametro_rotor=100.0, den_nominal=1.2,
        t_min=-10.0, t_max=40.0, p_nominal=2000.0,
    )}
    fecha = pd.Timestamp('2024-01-01')
    ordenamiento = {fecha: pd.DataFrame({'id_turbina': [1]})}
    curvas = xr.Dataset({'cur_vel': (['turbina', 'curva'], [[1.0]]), 'cur_coef': (['turbina', 'curva'], [[0.5]])})
    broadcast = MagicMock()
    servicio.sesion_spark.sparkContext.broadcast.return_value = broadcast
    servicio.sesion_spark.createDataFrame.return_value = 'df-spark'
    servicio.correccion_parques.calcular_h_buje_promedio.return_value = 80.0
    with patch.object(servicio, '_ServicioEolicas__estructura_xarray_vectorizado', return_value=estructura_viento()), \
            patch.object(servicio, '_ServicioEolicas__estructura_xarray_curvas', return_value=curvas), \
            patch.object(servicio, '_ServicioEolicas__crear_lista_argumentos_correcciones', return_value=[]), \
            patch.object(modulo, 'serialize_aerogenerador', return_value={}), \
            patch.object(modulo, 'serialize_modelo', return_value={}), \
            patch.object(modulo.workers, 'new_correcction', return_value=[]):
        resultado = servicio._ServicioEolicas__ejecutar_calculos_correccion_parques(
            SimpleNamespace(ParametrosTransversales=SimpleNamespace(NombrePlanta='Planta')),
            {1: aero}, modelos, True, ordenamiento, pd.date_range('2024-01-01', periods=2), 0.1, 0.2,
        )

    assert resultado[3] == 'df-spark'
    assert servicio.sesion_spark.sparkContext.broadcast.call_count == 2


def test_correccion_parques_offshore_actualiza_aerogenerador():
    servicio = servicio_sin_inicializar()
    aero = aerogenerador()
    modelo = SimpleNamespace(
        altura_buje=80.0, diametro_rotor=100.0, den_nominal=1.2,
        t_min=-10.0, t_max=40.0, p_nominal=2000.0,
    )
    servicio.sesion_spark.sparkContext.broadcast.return_value = MagicMock()
    servicio.sesion_spark.createDataFrame.return_value = 'df-spark'
    servicio.correccion_parques.calcular_h_buje_promedio.return_value = 80.0
    resultado_worker = {'fech': aero.df.index[0], 'aero_id': 1, 'vel_corregida': 8.0}
    with patch.object(servicio, '_ServicioEolicas__estructura_xarray_vectorizado', return_value=estructura_viento()), \
            patch.object(servicio, '_ServicioEolicas__estructura_xarray_curvas', return_value=xr.Dataset()), \
            patch.object(servicio, '_ServicioEolicas__crear_lista_argumentos_correcciones', return_value=[]), \
            patch.object(modulo, 'serialize_aerogenerador', return_value={}), \
            patch.object(modulo, 'serialize_modelo', return_value={}), \
            patch.object(modulo.workers, 'new_correcction', return_value=[{'result': [resultado_worker]}]):
        resultado = servicio._ServicioEolicas__ejecutar_calculos_correccion_parques(
            SimpleNamespace(ParametrosTransversales=SimpleNamespace(NombrePlanta='Planta')),
            {1: aero}, {'modelo-1': modelo}, True,
            {pd.Timestamp('2024-01-01'): pd.DataFrame({'id_turbina': [1]})},
            pd.date_range('2024-01-01', periods=2), 0.1, 0.2,
        )

    assert resultado[3] == 'df-spark'
    assert aero.df.iloc[0]['VelocidadViento'] == 8.0


def test_metodos_delegadores_y_asignaciones():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(ParametrosConfiguracion=SimpleNamespace(SistemasDeMedicion=[]))
    servicio.calculo_temp_presion_densidad.calculo_temperatura_presion_densidad.return_value = {'ok': True}
    assert servicio.ejecutar_calculo_temperatura_presion_densidad() == {'ok': True}
    assert servicio.crear_dict_torres(params) == {}

    aero = aerogenerador()
    dataframe = pd.DataFrame({'VelocidadViento': [3.0]})
    servicio.process_pandas_df(aero, dataframe)
    assert aero.df['VelocidadEstela'].tolist() == [3.0]
    spark_df = MagicMock()
    with patch.object(modulo, 'col', return_value='columna'):
        servicio.process_spark_df(aero, spark_df)
    spark_df.withColumn.assert_called_once()

    aero = aerogenerador()
    torre = SimpleNamespace(dataframe=pd.DataFrame({'VelocidadViento': [7.0]}))
    servicio._ServicioEolicas__asignar_df_aerogeneradores({1: aero}, {'torre-1': torre})
    assert aero.df['VelocidadEstela'].tolist() == [7.0]
    servicio._ServicioEolicas__asignar_df_aerogeneradores({1: aero}, df=dataframe)
    assert aero.df['VelocidadEstela'].tolist() == [3.0]


def test_crear_dict_torres_construye_torre():
    servicio = servicio_sin_inicializar()
    torre = SimpleNamespace(
        IdentificadorTorre='torre-1', Latitud=1.0, Longitud=2.0, Elevacion=3.0,
        RadioRepresentatividad=4.0, ConfiguracionAnemometro=[], ArchivoSeriesRelacionado='torre.csv',
    )
    params = SimpleNamespace(ParametrosConfiguracion=SimpleNamespace(SistemasDeMedicion=[torre]))
    dataframe = pd.DataFrame({'VelocidadViento': [5.0]})
    servicio.generar_dataframe = MagicMock(return_value=dataframe)
    servicio.manipulador_df.ajustar_df_eolica.return_value = dataframe
    resultado = servicio.crear_dict_torres(params)
    assert resultado['torre-1'].dataframe is dataframe


def test_actualizar_torre_cercana_ajusta_modelos():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(ParametrosConfiguracion=SimpleNamespace(SistemasDeMedicion=[]))
    torres = {'torre-1': object()}
    servicio.crear_dict_torres = MagicMock(return_value=torres)
    assert servicio.actualizar_aerogenerador_a_torre_cercana(params) == (params, torres)
    servicio.manipulador_modelos.ajustar_aerogeneradores.assert_called_once_with(params, torres)


def test_listas_promedios_asignacion_y_estructuras():
    servicio = servicio_sin_inicializar()
    fechas = pd.date_range('2024-01-01', periods=2)
    assert servicio._ServicioEolicas__crear_lista_argumentos_correcciones(
        80.0, True, 0.1, 0.2, fechas, [[1], [2]]
    )[0][0].startswith('2024-01-01')

    params = SimpleNamespace(ParametrosConfiguracion=SimpleNamespace(ParametroConexion=[
        SimpleNamespace(Resistencia=2.0), SimpleNamespace(Resistencia=4.0)
    ]))
    assert servicio._ServicioEolicas__obtener_promedio_resistencia(params) == 3.0

    assert servicio._ServicioEolicas__obtener_z_cre_values(True) == (0.0002, 0.03, 0.04)

    aero = aerogenerador()
    resultados = [
        {'fech': aero.df.index[0], 'aero_id': 1, 'vel_corregida': 8.0},
        {'fech': aero.df.index[1], 'aero_id': 1, 'vel_corregida': None},
    ]
    servicio._ServicioEolicas__asignar_valores_aerogeneradores(resultados, {1: aero}, 'VelocidadViento')
    assert aero.df.iloc[0]['VelocidadViento'] == 8.0

    with patch.object(modulo, 'crear_estructura_xarray_vectorizado', return_value='estructura') as vectorizado, \
            patch.object(modulo, 'crear_estructura_curvas_xarray', return_value='curvas') as curvas:
        assert servicio._ServicioEolicas__estructura_xarray_vectorizado({}, []) == 'estructura'
        assert servicio._ServicioEolicas__estructura_xarray_curvas({}) == 'curvas'
    vectorizado.assert_called_once_with({}, [])
    curvas.assert_called_once_with({})


def test_calculo_potencia_y_energia_delegan():
    servicio = servicio_sin_inicializar()
    esperado = xr.Dataset()
    with patch.object(modulo, 'potencia_vectorizado_udf', return_value=esperado) as potencia:
        resultado = servicio._ServicioEolicas__calculo_potencia_vectorizado(
            'df', pd.DataFrame(), xr.Dataset(), xr.Dataset(), SimpleNamespace(), 1.0
        )
    assert resultado is esperado
    potencia.assert_called_once()

    tiempos = pd.date_range('2024-01-01', periods=2)
    energia = servicio._ServicioEolicas__crear_df_energia_planta(
        xr.Dataset({'potencia_parque': ('tiempo', [10.0, 20.0])}), tiempos
    )
    assert energia.name == 'energia_kWh'
    assert list(energia.index) == list(tiempos)


def test_calcular_enficc_con_medicion():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(Cen=2.0, Ihf=10.0, InformacionMedida=True)
    datos = pd.DataFrame({'diaria': [10.0]}, index=pd.DatetimeIndex(['2024-01-01']))
    resultado = servicio.calcular_enficc(params, datos)
    assert resultado.valor == 10.0


def test_calcular_enficc_sin_medicion_aplica_factor():
    servicio = servicio_sin_inicializar()
    params = SimpleNamespace(Cen=2.0, Ihf=10.0, InformacionMedida=False)
    datos = pd.DataFrame({'diaria': [10.0]}, index=pd.DatetimeIndex(['2024-01-01']))
    resultado = servicio.calcular_enficc(params, datos)
    assert resultado.valor == 6.0