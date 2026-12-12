# -*- coding: utf-8 -*-
"""
HcHub Multi - Exporta los registros de capturas_multi a un archivo Markdown (.md).

Pide la contraseña, descifra en memoria y escribe el archivo en la carpeta
exportes\\ (dentro de la carpeta de HcHub). ATENCIÓN: el .md queda SIN cifrar.
"""

import datetime
import os
import sys

# Python embebido no incluye la carpeta del script en la ruta de módulos
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cifrado  # noqa: E402
import cifrado_multi  # noqa: E402
import config_campos as cfg  # noqa: E402

CARPETA_EXPORTES = os.path.join(cifrado.CARPETA, "exportes")

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass


def celda(texto):
    """Prepara un texto para una celda de tabla Markdown (sin romper columnas)."""
    texto = (texto or "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not texto:
        return "_(vacío)_"
    texto = texto.replace("\\", "\\\\").replace("|", "\\|")
    texto = texto.replace("<", "&lt;").replace(">", "&gt;")
    return texto.replace("\n", "<br>")


def generar_markdown(registros, filtro):
    """Arma el contenido Markdown: metadatos, índice y una sección por registro."""
    ahora = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lineas = [
        "# HcHub Multi - Registros de formulario",
        "",
        "| Dato | Valor |",
        "|---|---|",
        "| Generado | {} |".format(ahora),
        "| Filtro | {} |".format(celda(filtro)),
        "| Total de registros | {} |".format(len(registros)),
        "",
        "> **Aviso:** este archivo NO está cifrado. Guárdalo en un lugar seguro o bórralo al terminar.",
        "",
    ]
    if not registros:
        lineas.append("_No hay registros para el filtro elegido._")
        return "\n".join(lineas) + "\n"

    for r in registros:
        lineas += [
            "## Registro #{} - {}".format(r["id"], r["fecha_hora"]),
            "",
            "- **Origen:** {}".format(r["origen"]),
        ]
        if r["errores"]:
            lineas.append("- **Atención:** {} campo(s) dañado(s) o alterado(s)".format(len(r["errores"])))
        lineas += ["", "| # | Campo | Tipo | Valor |", "|---|---|---|---|"]
        for campo in cfg.CAMPOS:
            lineas.append("| {} | {} | {} | {} |".format(
                campo["id"], celda(campo["nombre"]), campo["tipo"], celda(r["campos"][campo["id"]])))
        lineas.append("")
    return "\n".join(lineas) + "\n"


def pedir_filtro():
    """Devuelve (where_sql, parametros, frase, descripcion) según lo que elija el usuario."""
    print()
    print("¿Qué registros exportar?")
    print("1. Todos")
    print("2. Por fecha (día o mes)")
    print("3. Por texto en cualquier campo")
    opcion = input("Elige una opción [1]: ").strip() or "1"
    if opcion == "2":
        fecha = input("Fecha (AAAA-MM-DD, o AAAA-MM para un mes): ").strip()
        if fecha:
            return "WHERE fecha_hora LIKE ?", (fecha + "%",), None, "Fecha " + fecha
    elif opcion == "3":
        frase = input("Palabra o frase: ").strip()
        if frase:
            return "", (), frase, 'Contiene "{}"'.format(frase)
    elif opcion != "1":
        print("  Opción no válida, se exportarán todos.")
    return "", (), None, "Todos"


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

    try:
        where, parametros, frase, descripcion = pedir_filtro()
        registros = cifrado_multi.leer_registros(conexion, aes, where, parametros, orden="ORDER BY id")
        if frase:
            registros = cifrado_multi.filtrar_por_texto(registros, frase)

        print()
        print("Se exportarán {} registros.".format(len(registros)))
        print("ATENCIÓN: el archivo .md quedará SIN cifrar (legible por cualquiera).")
        if input("¿Continuar? (s/n): ").strip().lower() not in ("s", "si", "sí"):
            print("Exportación cancelada.")
            return 0

        os.makedirs(CARPETA_EXPORTES, exist_ok=True)
        nombre = "capturas_multi_{}.md".format(datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        ruta = os.path.join(CARPETA_EXPORTES, nombre)
        # utf-8-sig: el Bloc de notas y otros editores de Windows detectan bien las tildes
        with open(ruta, "w", encoding="utf-8-sig", newline="\r\n") as archivo:
            archivo.write(generar_markdown(registros, descripcion))
        print("Archivo creado: " + ruta)
    except OSError as error:
        print("[ERROR] No se pudo escribir el archivo: {}".format(error))
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nCancelado.")
        return 1
    finally:
        conexion.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
