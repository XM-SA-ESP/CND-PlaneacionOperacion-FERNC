import os
import requests
import certifi

class ConsumirApiEstado():
    """
    Clase usada para hacer una request y enviar informacion de un determinado proceso y su progreso
    En los metodos de peticiones URL, el parámetro: verify=self.cert_value, puede tener los siguiente valores
    - False: funciona, pero genera error en las metricas de Sonarquebe
    - True, genera error: SSLError(SSLCertVerificationError(1, '[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed
        - self.cert_value: Ruta de archivo de cerficado. Esta archivo es creado por el paquete: certifi
            El cual genera certificados como el siguiente: \\CND.ModelosFERNC.SOLARWIND.LIB\\.venv\\Lib\\site-packages\\certifi\\cacert.pem
    """
    def __init__(self, proceso: str, conexion_id: str, pasos_totales: int) -> None:
        """
        Contructor de la clase ConsumirApiEstado
        Parametros:
            proceso (str): nombre del proceso del cual se enviara informacion en la request
            conexion_id (str): id de la conexion enviada en el json de la request
            pasos_totales (int): numero de pasos que tiene el proceso del cual se hara notificaion
            url (str): url a la cual se hara la peticion o request/post
            progreso (int): paso actual en el que se encuentra el proceso, se inicia en cero (0)
        """
        self.proceso = proceso
        self.conexion_id = conexion_id
        self.pasos_totales = pasos_totales
        url_net = os.environ.get("URL_NET")        
        self.url = f"{url_net}/api/Communication/EnviarMensajePersonalizado"
        self._progreso = 0
        self.cert_value = False


    def _validar_progreso(self) -> str:
        """
        Esta funcion se encarga de aumentar en 1 el progreso por cada peticion que se valla hacer.
        en caso de que se alcance el el numero de pasos totales se reestablece en cero _progreso en caso
        de que se siga usando la misma intancia.

        Retorna:
            paso (int): Valor del paso o numero del progreso actual
        """
        self._progreso += 1
        paso = self._progreso
        if self._progreso >= self.pasos_totales:
            self._progreso = 0
        return paso
        
    def enviar_resultados(self, mensaje: str, exitoso: bool = False) -> dict:
        """
        Esta funcion envia el resultado el FE.
        Retorna un dict de diagnostico: enviado (bool), url, status_code, error.
        """
        estado = {"enviado": False, "url": self.url, "status_code": None, "error": None}
        if self.conexion_id is None or self.conexion_id == "":
            estado["error"] = "conexion_id vacio: no se envio la peticion"
            print(f"ConsumirApiEstado - {estado['error']}")
            return estado

        data={"proceso": self.proceso, "mensaje": mensaje, "conexionId": self.conexion_id, "exitoso": exitoso, "tipoMensaje": 1}
        try:
            respuesta = requests.post(self.url, json=data, verify=self.cert_value)
        except Exception as ex:
            print('=======================================')
            print(f"ConsumirApiEstado-Error de conoexion al sevicio. Mensaje: {ex}")
            print("Cambio el valor del certificado por False, para no validar y reintentar ejecución...")
            print()
            self.cert_value=False
            try:
                respuesta = requests.post(self.url, json=data, verify=self.cert_value)
            except Exception as ex_reintento:
                estado["error"] = f"{type(ex_reintento).__name__}: {ex_reintento}"
                print(f"ConsumirApiEstado - fallo el reintento: {estado['error']}")
                return estado

        estado["status_code"] = respuesta.status_code
        estado["enviado"] = bool(respuesta.ok)
        return estado

    def consumir_api_estado(self, mensaje: str, exitoso: bool = False) -> None:
        """
        Esta funcion se encarga de hacer una peticion post para enviar informacion del proceso.
        Si self.conexion_id tiene información se consume el endpoint para notificar al FE, que el proceso avanzo.
        """
        if self.conexion_id is not None and self.conexion_id != "":
            progreso = self._validar_progreso()
            try:
                data={"proceso": self.proceso, "mensaje": f'{{"nombreTarea": "{mensaje}", "total": {self.pasos_totales}, "progreso": {progreso}}}',
                      "conexionId": self.conexion_id, "exitoso": exitoso, "tipoMensaje": 1}
                requests.post(self.url, json=data, verify=self.cert_value)
            except Exception as ex:
                print('=======================================')
                print(f"ConsumirApiEstado-Error de conoexion al sevicio. Mensaje: {ex}")
                print("Cambio el valor del certificado por False, para no validar y reintentar ejecución...")
                print()
                self.cert_value=False
                requests.post(self.url, json=data, verify=self.cert_value)
