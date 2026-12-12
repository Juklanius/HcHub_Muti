# -*- coding: utf-8 -*-
"""
HcHub Multi - Capturador de formularios de 6 campos (Windows 11, 64 bits).

Funciona junto a una macro de PowerShell que recorre el formulario:
  1. La macro escribe la señal "##HCHUB_INICIO##" en el portapapeles.
  2. Copia los 6 campos en orden (Ctrl+C en cada uno).
  3. Este programa valida cada valor y, SOLO si los 6 son válidos, guarda un
     registro cifrado en la tabla capturas_multi de capturas.db.

Máquina de estados:
  ESPERANDO  -> espera la señal de inicio (las demás copias se ignoran)
  CAPTURANDO -> recibe los campos 1..6, validando tipo y tiempo
  GUARDANDO  -> inserta el registro completo y vuelve a ESPERANDO

Cualquier falla (tipo inválido, timeout, señal de fallo, error al leer el
portapapeles, nueva señal de inicio a mitad de secuencia) descarta la
secuencia completa: nunca se guarda un registro parcial.

Por privacidad, la consola NUNCA muestra el contenido de los campos.
"""

import ctypes
import datetime
import os
import re
import sys
import time

# Python embebido no incluye la carpeta del script en la ruta de módulos
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cifrado  # noqa: E402
import cifrado_multi  # noqa: E402
import config_campos as cfg  # noqa: E402

CF_UNICODETEXT = 13  # Formato de texto Unicode del portapapeles

ESPERANDO = "ESPERANDO"
CAPTURANDO = "CAPTURANDO"
GUARDANDO = "GUARDANDO"

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


class ClipboardError(Exception):
    """No se pudo leer el portapapeles (ocupado por otra aplicación o error Win32)."""


class ValidacionError(Exception):
    """El valor copiado no cumple el tipo o las reglas del campo."""


def hora():
    return datetime.datetime.now().strftime("%H:%M:%S")


def avisar(mensaje):
    print("[{}] {}".format(hora(), mensaje), flush=True)


# --- Validación de tipos ----------------------------------------------------------
_PATRON_NUMERO = re.compile(r"^[+-]?[0-9.,]+$")
_FORMATOS_FECHA = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y")
_PATRON_FECHA = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4})$")


def interpretar_numero(valor):
    """
    Convierte un texto numérico a float, aceptando separadores de miles.
    Lanza ValueError si no es un número.
      "1234" "1.234" "1,234" "1.234,56" "1,234.56" "-3,5" "+56 9 1234 5678"
    """
    texto = valor.replace("\u00a0", "").replace(" ", "").replace("\t", "")
    if not _PATRON_NUMERO.match(texto):
        raise ValueError("caracteres no numéricos")
    signo = ""
    if texto[0] in "+-":
        signo, texto = texto[0], texto[1:]
    if not texto or not texto[0].isdigit() or not texto[-1].isdigit():
        raise ValueError("formato numérico inválido")

    puntos, comas = texto.count("."), texto.count(",")
    if puntos and comas:
        # El separador que aparece al final es el decimal
        decimal = "." if texto.rfind(".") > texto.rfind(",") else ","
        miles = "," if decimal == "." else "."
        if texto.count(decimal) > 1:
            raise ValueError("más de un separador decimal")
        entero, fraccion = texto.split(decimal)
        _comprobar_miles(entero, miles)
        texto = entero.replace(miles, "") + "." + fraccion
    elif puntos or comas:
        sep = "." if puntos else ","
        partes = texto.split(sep)
        if len(partes) > 2:
            _comprobar_miles(texto, sep)          # varios: solo pueden ser de miles
            texto = texto.replace(sep, "")
        elif len(partes[1]) == 3 and partes[0] != "0":
            texto = texto.replace(sep, "")        # "1.234" -> miles
        else:
            texto = partes[0] + "." + partes[1]   # "1,5" -> decimal
    return float(signo + texto)


def _comprobar_miles(texto, sep):
    """Verifica grupos de miles bien formados: 1-3 dígitos y luego grupos de 3."""
    grupos = texto.split(sep)
    if len(grupos) > 1 and (not 1 <= len(grupos[0]) <= 3 or any(len(g) != 3 for g in grupos[1:])):
        raise ValueError("separadores de miles mal ubicados")


def interpretar_fecha(valor):
    """Devuelve un datetime.date o lanza ValueError (formatos DD/MM/AAAA, AAAA-MM-DD, DD-MM-AAAA)."""
    texto = valor.strip()
    if _PATRON_FECHA.match(texto):
        for formato in _FORMATOS_FECHA:
            try:
                return datetime.datetime.strptime(texto, formato).date()
            except ValueError:
                continue
    raise ValueError("fecha no reconocida")


def validar_valor(campo, valor):
    """
    Valida un valor según la configuración del campo.
    Devuelve el valor normalizado (sin espacios al inicio/fin) o lanza ValidacionError.
    """
    valor = valor.strip()
    if not valor:
        if campo["requerido"]:
            raise ValidacionError("campo requerido vacío")
        return ""
    largo = campo.get("largo_maximo")
    if largo is not None and len(valor) > largo:
        raise ValidacionError("supera el largo máximo ({} caracteres)".format(largo))
    if campo["tipo"] == "numerico":
        try:
            interpretar_numero(valor)
        except ValueError:
            raise ValidacionError("valor no es numérico") from None
    elif campo["tipo"] == "fecha":
        try:
            interpretar_fecha(valor)
        except ValueError:
            raise ValidacionError("valor no es una fecha válida (DD/MM/AAAA, AAAA-MM-DD o DD-MM-AAAA)") from None
    return valor


# --- Máquina de estados (independiente de Windows, se puede probar aparte) -----
class MaquinaCaptura:
    """
    Recibe los textos leídos del portapapeles y decide qué hacer con ellos.
    `guardar(campos_dict)` se llama solo con los 6 campos válidos y debe
    devolver el id del registro guardado.
    """

    def __init__(self, guardar, reloj=time.monotonic, avisar=avisar):
        self.guardar = guardar
        self.reloj = reloj
        self.avisar = avisar
        self.registros_guardados = 0
        self.secuencias_fallidas = 0
        self._reiniciar()

    def _reiniciar(self):
        self.estado = ESPERANDO
        self.campos = {}
        self.ultimo_evento = None
        self.ultimo_texto = None   # para ignorar duplicados consecutivos

    @property
    def siguiente(self):
        """Índice (1..6) del próximo campo esperado."""
        return len(self.campos) + 1

    def cancelar(self, motivo, indice=None):
        """Descarta la secuencia en curso sin guardar nada."""
        if indice is not None:
            self.avisar("✗ FALLO en campo {} ({}): {}. Secuencia cancelada.".format(
                indice, cfg.nombre_campo(indice), motivo))
        else:
            self.avisar("✗ FALLO: {}. Secuencia cancelada.".format(motivo))
        self.secuencias_fallidas += 1
        self._reiniciar()
        self.avisar("Esperando señal de inicio...")

    def portapapeles_sin_texto(self):
        """El portapapeles quedó vacío o con algo que no es texto."""
        self.ultimo_texto = None

    def revisar_timeout(self):
        """Llamar en cada ciclo: cancela si se superó TIMEOUT_SECUENCIA."""
        if self.estado == CAPTURANDO and self.reloj() - self.ultimo_evento > cfg.TIMEOUT_SECUENCIA:
            self.cancelar("tiempo de espera agotado ({} s sin recibir el campo)".format(
                cfg.TIMEOUT_SECUENCIA), self.siguiente)

    def error_lectura(self, detalle):
        """No se pudo leer una copia: si hay secuencia en curso, se cancela."""
        if self.estado == CAPTURANDO:
            self.cancelar("no se pudo leer el portapapeles ({})".format(detalle), self.siguiente)

    def procesar_texto(self, texto):
        """Procesa un texto nuevo del portapapeles."""
        senal = texto.strip()

        if senal == cfg.SEÑAL_INICIO:
            if self.estado == CAPTURANDO:
                self.cancelar("llegó una nueva señal de inicio con la secuencia incompleta "
                              "({}/{} campos)".format(len(self.campos), cfg.NUM_CAMPOS))
            self.estado = CAPTURANDO
            self.campos = {}
            self.ultimo_evento = self.reloj()
            self.ultimo_texto = texto
            self.avisar("*** INICIO DE SECUENCIA DETECTADO ***")
            return

        if senal == cfg.SEÑAL_LIMPIO:
            # Separador entre copias: permite capturar dos campos iguales seguidos
            self.ultimo_texto = None
            if self.estado == CAPTURANDO:
                self.ultimo_evento = self.reloj()
            return

        if self.estado != CAPTURANDO:
            return  # copias normales del usuario fuera de una secuencia: se ignoran

        if senal == cfg.SEÑAL_FALLO:
            self.cancelar("la macro informó un error", self.siguiente)
            return

        if texto == self.ultimo_texto:
            return  # duplicado consecutivo (misma copia notificada otra vez)
        self.ultimo_texto = texto

        indice = self.siguiente
        campo = cfg.CAMPOS[indice - 1]
        self.avisar("Capturando campo {}/{}: {}".format(indice, cfg.NUM_CAMPOS, campo["nombre"]))
        valor = "" if senal == cfg.SEÑAL_VACIO else texto
        try:
            self.campos[indice] = validar_valor(campo, valor)
        except ValidacionError as error:
            self.cancelar(str(error), indice)
            return
        self.ultimo_evento = self.reloj()

        if len(self.campos) == cfg.NUM_CAMPOS:
            self._guardar()

    def _guardar(self):
        self.estado = GUARDANDO
        campos = dict(self.campos)
        try:
            id_ = self.guardar(campos)
        except Exception as error:  # noqa: BLE001 - cualquier error de BD cancela sin guardar
            self.cancelar("no se pudo guardar el registro ({})".format(type(error).__name__))
            return
        finally:
            campos.clear()
        self.registros_guardados += 1
        self.avisar("✓ Registro #{} guardado ({} campos)".format(id_, cfg.NUM_CAMPOS))
        self._reiniciar()
        self.avisar("Esperando señal de inicio...")


# --- Acceso al portapapeles con la API de Windows ---------------------------------
def preparar_api_windows():
    """Carga user32/kernel32 y declara los tipos (necesario en 64 bits)."""
    import ctypes.wintypes as wt
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.OpenClipboard.argtypes = [wt.HWND]
    user32.OpenClipboard.restype = wt.BOOL
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wt.BOOL
    user32.IsClipboardFormatAvailable.argtypes = [wt.UINT]
    user32.IsClipboardFormatAvailable.restype = wt.BOOL
    user32.GetClipboardData.argtypes = [wt.UINT]
    user32.GetClipboardData.restype = wt.HANDLE
    user32.GetClipboardSequenceNumber.argtypes = []
    user32.GetClipboardSequenceNumber.restype = wt.DWORD

    kernel32.GlobalLock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wt.HGLOBAL]
    kernel32.GlobalUnlock.restype = wt.BOOL
    return user32, kernel32


def leer_portapapeles(user32, kernel32):
    """
    Devuelve el texto del portapapeles, o None si no contiene texto.
    Lanza ClipboardError si no se pudo abrir o leer.
    """
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return None

    # Otra aplicación puede tener el portapapeles abierto: reintentar unas veces
    abierto = False
    for _ in range(5):
        if user32.OpenClipboard(None):
            abierto = True
            break
        time.sleep(0.05)
    if not abierto:
        raise ClipboardError("ocupado por otra aplicación (error Win32 {})".format(ctypes.get_last_error()))

    try:
        manejador = user32.GetClipboardData(CF_UNICODETEXT)
        if not manejador:
            raise ClipboardError("GetClipboardData falló (error Win32 {})".format(ctypes.get_last_error()))
        puntero = kernel32.GlobalLock(manejador)
        if not puntero:
            raise ClipboardError("GlobalLock falló (error Win32 {})".format(ctypes.get_last_error()))
        try:
            return ctypes.wstring_at(puntero)
        finally:
            kernel32.GlobalUnlock(manejador)
    finally:
        user32.CloseClipboard()


# --- Programa principal -------------------------------------------------------
def main():
    if os.name != "nt":
        print("Este capturador solo funciona en Windows.")
        return 1
    try:
        cfg.validar_configuracion()
    except cfg.ConfiguracionInvalida as error:
        print("[ERROR] config_campos.py: {}".format(error))
        return 1

    user32, kernel32 = preparar_api_windows()
    try:
        conexion, aes = cifrado_multi.desbloquear_multi()
    except cifrado.ContrasenaIncorrecta:
        print("Demasiados intentos fallidos. El capturador no se inició.")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.")
        return 1

    def guardar(campos):
        id_, _ = cifrado_multi.cifrar_registro(conexion, aes, campos)
        return id_

    maquina = MaquinaCaptura(guardar)
    # Lo que ya estaba en el portapapeles al arrancar no cuenta como copia nueva
    secuencia_anterior = user32.GetClipboardSequenceNumber()
    reintentos_lectura = 0

    print("HcHub Multi Capturador activo (cifrado AES-256). Presiona Ctrl+C para detener.")
    print("Base de datos: " + cifrado.RUTA_BD + "  (tabla capturas_multi)")
    print("Campos: " + ", ".join("{}. {} ({})".format(c["id"], c["nombre"], c["tipo"]) for c in cfg.CAMPOS))
    print("Señal de inicio: {}   Timeout entre campos: {} s".format(cfg.SEÑAL_INICIO, cfg.TIMEOUT_SECUENCIA))
    print("Por privacidad, no se muestra el contenido copiado.")
    print("-" * 60)
    avisar("Esperando señal de inicio...")

    try:
        while True:
            secuencia = user32.GetClipboardSequenceNumber()
            if secuencia != secuencia_anterior:
                try:
                    texto = leer_portapapeles(user32, kernel32)
                except ClipboardError as error:
                    # Reintentar en el siguiente ciclo; tras 3 fallos seguidos se cancela
                    reintentos_lectura += 1
                    if reintentos_lectura >= 3:
                        maquina.error_lectura(str(error))
                        secuencia_anterior = secuencia
                        reintentos_lectura = 0
                else:
                    reintentos_lectura = 0
                    secuencia_anterior = secuencia
                    if texto is None:
                        maquina.portapapeles_sin_texto()
                    else:
                        maquina.procesar_texto(texto)
                    texto = None
            maquina.revisar_timeout()
            time.sleep(cfg.INTERVALO_SONDEO)
    except KeyboardInterrupt:
        if maquina.estado == CAPTURANDO:
            print("\nSecuencia en curso descartada (no se guardó nada).")
        print("\nCapturador detenido. Registros guardados en esta sesión: {}  ·  "
              "secuencias canceladas: {}".format(maquina.registros_guardados, maquina.secuencias_fallidas))
    finally:
        conexion.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
