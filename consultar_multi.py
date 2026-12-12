# -*- coding: utf-8 -*-
"""
HcHub Multi - Consultas sobre los registros de 6 campos (tabla capturas_multi).
Pide la contraseña de HcHub, descifra en memoria y muestra un menú en consola.
"""

import os
import sys

# Python embebido no incluye la carpeta del script en la ruta de módulos
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cifrado  # noqa: E402
import cifrado_multi  # noqa: E402
import config_campos as cfg  # noqa: E402

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

CAMPOS_EN_LISTADO = 3  # cuántos campos se resumen en cada línea de los listados


def texto_corto(texto, largo=24):
    """Resumen de una línea para los listados."""
    linea = " ".join((texto or "").split())
    return linea if len(linea) <= largo else linea[: largo - 3] + "..."


def mostrar_registros(registros):
    """Imprime una lista de registros en formato tabla simple."""
    if not registros:
        print("  (sin resultados)")
        return
    titulos = " | ".join(cfg.nombre_campo(i) for i in range(1, CAMPOS_EN_LISTADO + 1))
    print("  {:<7} {:<19}  {}".format("Id", "Fecha/hora", titulos))
    for r in registros:
        resumen = " | ".join(texto_corto(r["campos"][i]) for i in range(1, CAMPOS_EN_LISTADO + 1))
        aviso = "  [!] {} campo(s) dañado(s)".format(len(r["errores"])) if r["errores"] else ""
        print("  #{:<6} {}  {}{}".format(r["id"], r["fecha_hora"], resumen, aviso))
    print("  Total: {}".format(len(registros)))


def pedir_entero(mensaje, por_defecto=None):
    """Pide un número entero positivo; devuelve None si no es válido."""
    valor = input(mensaje).strip()
    if not valor and por_defecto is not None:
        return por_defecto
    if valor.isdigit() and int(valor) > 0:
        return int(valor)
    print("  Número no válido.")
    return None


def listar_ultimas(conexion, aes):
    n = pedir_entero("¿Cuántos registros mostrar? [10]: ", por_defecto=10)
    if n is None:
        return
    mostrar_registros(cifrado_multi.leer_registros(conexion, aes, limite=n))


def buscar_fecha(conexion, aes):
    fecha = input("Fecha (AAAA-MM-DD, o AAAA-MM para un mes): ").strip()
    if not fecha:
        print("  Fecha vacía.")
        return
    # La fecha no está cifrada, así que SQLite sí puede filtrarla
    mostrar_registros(cifrado_multi.leer_registros(
        conexion, aes, "WHERE fecha_hora LIKE ?", (fecha + "%",)))


def buscar_texto(conexion, aes):
    frase = input("Palabra o frase a buscar (en cualquier campo): ").strip()
    if not frase:
        print("  Búsqueda vacía.")
        return
    # Los campos están cifrados: se descifra todo y se filtra en memoria
    todos = cifrado_multi.leer_registros(conexion, aes)
    mostrar_registros(cifrado_multi.filtrar_por_texto(todos, frase))


def ver_detalle(conexion, aes):
    id_ = pedir_entero("Id del registro: ")
    if id_ is None:
        return
    registros = cifrado_multi.leer_registros(conexion, aes, "WHERE id = ?", (id_,))
    if not registros:
        print("  No existe un registro con id {}.".format(id_))
        return
    r = registros[0]
    print("-" * 60)
    print("Id:         {}".format(r["id"]))
    print("Fecha/hora: {}".format(r["fecha_hora"]))
    print("Origen:     {}".format(r["origen"]))
    if r["errores"]:
        print("ATENCIÓN:   {} campo(s) no se pudieron descifrar (dañados o alterados).".format(len(r["errores"])))
    for campo in cfg.CAMPOS:
        valor = r["campos"][campo["id"]]
        print()
        print("[{}] {} ({}):".format(campo["id"], campo["nombre"], campo["tipo"]))
        print(valor if valor else "  (vacío)")
    print("-" * 60)


def main():
    try:
        conexion, aes = cifrado_multi.desbloquear_multi()
    except cfg.ConfiguracionInvalida as error:
        print("[ERROR] config_campos.py: {}".format(error))
        return 1
    except cifrado.ContrasenaIncorrecta:
        print("Demasiados intentos fallidos.")
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.")
        return 1

    opciones = {"1": listar_ultimas, "2": buscar_fecha, "3": buscar_texto, "4": ver_detalle}
    try:
        while True:
            print()
            print("===== HcHub Multi - Consultas (cifrado) =====")
            print("1. Listar los últimos N registros")
            print("2. Buscar por fecha")
            print("3. Buscar por texto en cualquier campo")
            print("4. Ver detalle por id")
            print("5. Salir")
            opcion = input("Elige una opción: ").strip()
            if opcion == "5":
                break
            accion = opciones.get(opcion)
            if accion:
                accion(conexion, aes)
            else:
                print("  Opción no válida.")
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        conexion.close()
    print("¡Hasta luego!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
