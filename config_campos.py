# -*- coding: utf-8 -*-
"""
HcHub Multi - Configuración de los campos del formulario.

ESTE ES EL ÚNICO ARCHIVO QUE NORMALMENTE NECESITAS EDITAR.

- Hay exactamente 6 campos (la tabla capturas_multi tiene 6 columnas fijas).
- El ORDEN de la lista debe coincidir con el orden en que la macro de
  PowerShell copia los campos (campo 1 = primera copia tras la señal de inicio).
- Tipos admitidos:
    "texto"     -> cualquier texto no vacío
    "numerico"  -> número entero o decimal; admite espacios, signo +/- inicial
                   y separadores de miles con punto o coma
                   (ej.: 1234 · 1.234 · 1,234.56 · 1.234,56 · +56 9 1234 5678)
    "fecha"     -> DD/MM/AAAA · AAAA-MM-DD · DD-MM-AAAA (se valida que exista)
- requerido = False permite que el campo llegue vacío (la macro envía
  SEÑAL_VACIO cuando el campo no tiene contenido).
- largo_maximo (opcional) = número máximo de caracteres; None = sin límite.
"""

# --- Campos del formulario (orden = orden de copia de la macro) ---------------
CAMPOS = [
    {"id": 1, "nombre": "Nombre",   "tipo": "texto",    "requerido": True,  "largo_maximo": 200},
    {"id": 2, "nombre": "Apellido", "tipo": "texto",    "requerido": True,  "largo_maximo": 200},
    {"id": 3, "nombre": "Email",    "tipo": "texto",    "requerido": True,  "largo_maximo": 320},
    {"id": 4, "nombre": "Teléfono", "tipo": "numerico", "requerido": True,  "largo_maximo": 30},
    {"id": 5, "nombre": "Asunto",   "tipo": "texto",    "requerido": True,  "largo_maximo": 200},
    {"id": 6, "nombre": "Mensaje",  "tipo": "texto",    "requerido": True,  "largo_maximo": None},
    # Ejemplo de campo de fecha (reemplaza uno de los anteriores si tu formulario lo tiene):
    # {"id": 5, "nombre": "Fecha de ingreso", "tipo": "fecha", "requerido": True, "largo_maximo": 10},
]

# --- Señales que la macro escribe en el portapapeles ---------------------------
# Inicio de una secuencia de 6 campos (nunca se guarda como campo).
SEÑAL_INICIO = "##HCHUB_INICIO##"
# La macro la escribe ANTES de cada Ctrl+C: separa copias consecutivas para que
# dos campos con el mismo valor no se confundan con un duplicado. Se ignora.
SEÑAL_LIMPIO = "##HCHUB_LIMPIO##"
# La macro la escribe cuando el campo estaba vacío (Ctrl+C no copió nada).
SEÑAL_VACIO = "##HCHUB_VACIO##"
# La macro la escribe si detecta un error propio: cancela la secuencia en curso.
SEÑAL_FALLO = "##HCHUB_FALLO##"

# --- Tiempos -----------------------------------------------------------------
# Segundos máximos entre la señal de inicio y el campo 1, o entre dos campos.
TIMEOUT_SECUENCIA = 60
# Segundos entre revisiones del portapapeles. La macro debe esperar al menos
# el doble de este valor entre copias (el template usa 1200 ms).
INTERVALO_SONDEO = 0.5

# --- Constantes internas (no modificar) ----------------------------------------
NUM_CAMPOS = 6
TIPOS_VALIDOS = ("texto", "numerico", "fecha")
SEÑALES = (SEÑAL_INICIO, SEÑAL_LIMPIO, SEÑAL_VACIO, SEÑAL_FALLO)


class ConfiguracionInvalida(Exception):
    """La lista CAMPOS no cumple el formato esperado."""


def validar_configuracion():
    """Comprueba la lista CAMPOS. Lanza ConfiguracionInvalida con el motivo."""
    if len(CAMPOS) != NUM_CAMPOS:
        raise ConfiguracionInvalida(
            "Debe haber exactamente {} campos en CAMPOS (hay {}).".format(NUM_CAMPOS, len(CAMPOS)))
    for posicion, campo in enumerate(CAMPOS, start=1):
        for clave in ("id", "nombre", "tipo", "requerido"):
            if clave not in campo:
                raise ConfiguracionInvalida("Al campo {} le falta la clave '{}'.".format(posicion, clave))
        if campo["id"] != posicion:
            raise ConfiguracionInvalida(
                "El campo en la posición {} tiene id {} (debe ser {}).".format(posicion, campo["id"], posicion))
        if campo["tipo"] not in TIPOS_VALIDOS:
            raise ConfiguracionInvalida("Tipo '{}' no válido en el campo {} ({}). Usa: {}.".format(
                campo["tipo"], posicion, campo["nombre"], ", ".join(TIPOS_VALIDOS)))
        if not str(campo["nombre"]).strip():
            raise ConfiguracionInvalida("El campo {} no tiene nombre.".format(posicion))
        largo = campo.get("largo_maximo")
        if largo is not None and (not isinstance(largo, int) or largo <= 0):
            raise ConfiguracionInvalida("largo_maximo del campo {} debe ser un entero positivo o None.".format(posicion))
    if len(set(SEÑALES)) != len(SEÑALES):
        raise ConfiguracionInvalida("Las señales deben ser distintas entre sí.")
    if TIMEOUT_SECUENCIA <= 0 or INTERVALO_SONDEO <= 0:
        raise ConfiguracionInvalida("TIMEOUT_SECUENCIA e INTERVALO_SONDEO deben ser mayores que 0.")


def nombre_campo(indice):
    """Nombre del campo 1..6."""
    return CAMPOS[indice - 1]["nombre"]
