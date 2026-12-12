# -*- coding: utf-8 -*-
"""
HcHub Multi - Cifrado y almacenamiento de registros de 6 campos.

- Usa la MISMA base de datos capturas.db, la misma contraseña y la misma clave
  AES-256 que HcHub (reutiliza cifrado.desbloquear()).
- Crea la tabla capturas_multi (si no existe) con 6 columnas cifradas.
- Cada campo se cifra por separado con AES-256-GCM y un nonce propio.
- Datos asociados (AAD) por campo: "HcHub-Multi|v1|{fecha_hora}|campo_{i}|{origen}".
  Ligan cada valor a su fecha, a su POSICIÓN y a su origen: si alguien cambia
  la fecha, el origen o intercambia columnas, el campo no se descifra.
- Un registro se inserta completo (los 6 campos) o no se inserta.
"""

import datetime
import os
import sys

# Python embebido no incluye la carpeta del script en la ruta de módulos
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cifrado  # noqa: E402  (también agrega lib\ a la ruta de módulos)
import config_campos as cfg  # noqa: E402

ORIGEN = "HcHub-Multi"
MENSAJE_DANADO = "[ERROR: campo dañado o alterado, no se puede descifrar]"
COLUMNAS = ["campo_{}".format(i) for i in range(1, cfg.NUM_CAMPOS + 1)]
SQL_SELECT = "SELECT id, fecha_hora, {}, origen FROM capturas_multi".format(", ".join(COLUMNAS))


class DecryptionError(Exception):
    """Un campo no se pudo descifrar (clave distinta, dato dañado o alterado)."""


class RegistroIncompleto(Exception):
    """Se intentó guardar un registro sin los 6 campos."""


# --- Esquema -----------------------------------------------------------------
def crear_tabla(conexion):
    """Crea la tabla capturas_multi si no existe (no toca la tabla capturas)."""
    conexion.execute(
        """CREATE TABLE IF NOT EXISTS capturas_multi (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               fecha_hora TEXT,
               campo_1 BLOB,
               campo_2 BLOB,
               campo_3 BLOB,
               campo_4 BLOB,
               campo_5 BLOB,
               campo_6 BLOB,
               origen TEXT
           )"""
    )
    conexion.execute(
        "CREATE INDEX IF NOT EXISTS idx_capturas_multi_fecha ON capturas_multi (fecha_hora)")
    conexion.commit()


def desbloquear_multi(contrasena=None):
    """
    Pide la contraseña (igual que HcHub), crea la tabla si hace falta y
    devuelve (conexion, aes). Propaga cifrado.ContrasenaIncorrecta.
    """
    cfg.validar_configuracion()
    conexion, aes = cifrado.desbloquear(contrasena)
    try:
        crear_tabla(conexion)
    except Exception:
        conexion.close()
        raise
    return conexion, aes


# --- Cifrado por campo ----------------------------------------------------------
def _datos_asociados(fecha_hora, indice, origen):
    return "HcHub-Multi|v1|{}|campo_{}|{}".format(fecha_hora, indice, origen).encode("utf-8")


def cifrar_campo(aes, valor, fecha_hora, indice, origen=ORIGEN):
    nonce = os.urandom(cifrado.LARGO_NONCE)
    return nonce + aes.encrypt(nonce, valor.encode("utf-8"), _datos_asociados(fecha_hora, indice, origen))


def descifrar_campo(aes, blob, fecha_hora, indice, origen):
    """Devuelve el texto del campo o lanza DecryptionError."""
    if blob is None:
        raise DecryptionError("campo_{} sin datos".format(indice))
    if not isinstance(blob, (bytes, bytearray, memoryview)):
        raise DecryptionError("campo_{} no es un BLOB cifrado".format(indice))
    blob = bytes(blob)
    if len(blob) < cifrado.LARGO_NONCE + 16:
        raise DecryptionError("campo_{} demasiado corto".format(indice))
    try:
        datos = aes.decrypt(blob[:cifrado.LARGO_NONCE], blob[cifrado.LARGO_NONCE:],
                            _datos_asociados(fecha_hora, indice, origen))
        return datos.decode("utf-8")
    except (cifrado.InvalidTag, ValueError, UnicodeDecodeError) as error:
        raise DecryptionError("campo_{} dañado o alterado".format(indice)) from error


# --- Registros completos -------------------------------------------------------
def cifrar_registro(conexion, aes, campos_dict, fecha_hora=None):
    """
    Cifra los 6 campos y los inserta en UNA sola transacción.
    campos_dict: {1: "valor", ..., 6: "valor"} (claves int 1..6).
    Devuelve (id, fecha_hora). Si algo falla, no se guarda nada.
    """
    faltan = [i for i in range(1, cfg.NUM_CAMPOS + 1)
              if not isinstance(campos_dict.get(i), str)]
    if faltan:
        raise RegistroIncompleto("Faltan campos: {}".format(", ".join(map(str, faltan))))
    if fecha_hora is None:
        fecha_hora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Se cifra todo ANTES de tocar la base de datos
    blobs = [cifrar_campo(aes, campos_dict[i], fecha_hora, i) for i in range(1, cfg.NUM_CAMPOS + 1)]
    sql = "INSERT INTO capturas_multi (fecha_hora, {}, origen) VALUES (?, {}, ?)".format(
        ", ".join(COLUMNAS), ", ".join("?" * cfg.NUM_CAMPOS))
    with conexion:  # commit si todo va bien, rollback si hay error
        cursor = conexion.execute(sql, [fecha_hora] + blobs + [ORIGEN])
    return cursor.lastrowid, fecha_hora


def descifrar_registro(row, aes):
    """
    row: (id, fecha_hora, campo_1..campo_6, origen) tal como lo devuelve SQL_SELECT.
    Devuelve un dict:
      {"id", "fecha_hora", "origen",
       "campos": {1: texto, ...}   (MENSAJE_DANADO en los campos con error),
       "errores": [índices de campos que no se pudieron descifrar]}
    """
    id_, fecha_hora = row[0], row[1]
    blobs = row[2:2 + cfg.NUM_CAMPOS]
    origen = row[2 + cfg.NUM_CAMPOS]
    campos, errores = {}, []
    for indice, blob in enumerate(blobs, start=1):
        try:
            campos[indice] = descifrar_campo(aes, blob, fecha_hora, indice, origen)
        except DecryptionError:
            campos[indice] = MENSAJE_DANADO
            errores.append(indice)
    return {"id": id_, "fecha_hora": fecha_hora, "origen": origen, "campos": campos, "errores": errores}


def leer_registros(conexion, aes, where="", parametros=(), orden="ORDER BY id DESC", limite=None):
    """
    Lee y descifra registros. `where` y `orden` son fragmentos FIJOS del código
    (nunca entrada del usuario); los valores van siempre en `parametros` (?).
    """
    sql = "{} {} {}".format(SQL_SELECT, where, orden)
    parametros = list(parametros)
    if limite is not None:
        sql += " LIMIT ?"
        parametros.append(limite)
    return [descifrar_registro(fila, aes) for fila in conexion.execute(sql, parametros)]


def filtrar_por_texto(registros, frase):
    """Filtra en memoria los registros que contienen la frase en cualquier campo."""
    buscada = frase.casefold()
    return [r for r in registros
            if any(buscada in valor.casefold()
                   for i, valor in r["campos"].items() if i not in r["errores"])]
