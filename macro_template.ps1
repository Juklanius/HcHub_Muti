<#
===============================================================================
 HcHub Multi - Template de macro PowerShell para copiar los 6 campos
===============================================================================

 QUÉ HACE
   Recorre los 6 campos del formulario en orden y copia cada uno al
   portapapeles para que capturador_multi.py (Capturar_Multi.cmd) los guarde
   cifrados como UN registro en capturas.db.

 PROTOCOLO QUE ESPERA EL CAPTURADOR (importante si adaptas tu propia macro)
   1. "##HCHUB_INICIO##"  -> al comienzo de cada vuelta del bucle (registro nuevo)
   2. "##HCHUB_LIMPIO##"  -> antes de CADA Ctrl+C (separa copias consecutivas,
                             así dos campos con el mismo valor no se pierden)
   3. Ctrl+C del campo    -> el valor real del campo
   4. "##HCHUB_VACIO##"   -> en lugar del valor, si el campo estaba vacío
   5. "##HCHUB_FALLO##"   -> si la macro detecta un error: el capturador
                             descarta la secuencia y espera el siguiente inicio
   Las señales deben coincidir con las de config_campos.py.

 CÓMO INTEGRARLO EN TU MACRO EXISTENTE
   Si ya tienes una macro que recorre los campos, basta con:
     a) Añadir   Set-Clipboard -Value "##HCHUB_INICIO##"   al inicio de cada
        vuelta del bucle, seguido de una pausa (Start-Sleep -Milliseconds 1200).
     b) Antes de cada Ctrl+C:  Set-Clipboard -Value "##HCHUB_LIMPIO##"  + pausa.
     c) Después de cada Ctrl+C: una pausa de al menos 1200 ms (el capturador
        revisa el portapapeles cada 0,5 s; si copias más rápido, se pierden
        copias y la secuencia se descarta por seguridad).
     d) El orden de copia DEBE ser el mismo que el de CAMPOS en config_campos.py.

 USO DE ESTE TEMPLATE
   1. Abre Capturar_Multi.cmd y escribe la contraseña.
   2. Abre el formulario y deja el cursor en el PRIMER campo (o configura
      $TituloVentana para que la macro active la ventana sola).
   3. Ejecuta:
        powershell -ExecutionPolicy Bypass -STA -File .\macro_template.ps1
      Parámetros opcionales:
        -Repeticiones 5           (cantidad de registros a recorrer)
        -TituloVentana "Mi App"   (texto del título de la ventana del formulario)

 NOTAS
   - No ejecutes a la vez el capturador original (Iniciar.cmd): guardaría cada
     señal y cada campo como capturas sueltas en la tabla capturas.
   - No uses el teclado ni el ratón mientras la macro trabaja.
   - Guarda este archivo como UTF-8 con BOM si lo editas (tildes en PowerShell 5.1).
===============================================================================
#>

param(
    # Cantidad de vueltas del bucle (1 vuelta = 1 registro de 6 campos)
    [int]$Repeticiones = 1,
    # Parte del título de la ventana del formulario; vacío = usar la ventana activa
    [string]$TituloVentana = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms

# --- Señales (deben coincidir con config_campos.py) ----------------------------
$SENAL_INICIO = "##HCHUB_INICIO##"
$SENAL_LIMPIO = "##HCHUB_LIMPIO##"
$SENAL_VACIO  = "##HCHUB_VACIO##"
$SENAL_FALLO  = "##HCHUB_FALLO##"

# --- Tiempos (milisegundos) ----------------------------------------------------
$PausaSenal        = 1200   # tras escribir una señal en el portapapeles
$PausaTrasCopia    = 1200   # tras Ctrl+C (>= 2 x INTERVALO_SONDEO del capturador)
$PausaNavegacion   = 250    # tras cada Tab / selección
$PausaEntreRegistros = 2000 # tras terminar un registro, antes del siguiente

# --- Navegación del formulario --------------------------------------------------
# Cuántas veces pulsar Tab para llegar a cada campo DESDE EL CAMPO ANTERIOR.
# Campo 1 = 0 (la macro empieza con el cursor ya en el primer campo).
# Ajusta estos números a TU formulario (p. ej. si hay botones o casillas
# intermedias, suma un Tab por cada control que haya que saltar).
$Campos = @(
    @{ Numero = 1; Nombre = "Nombre";   Tabs = 0 },
    @{ Numero = 2; Nombre = "Apellido"; Tabs = 1 },
    @{ Numero = 3; Nombre = "Email";    Tabs = 1 },
    @{ Numero = 4; Nombre = "Teléfono"; Tabs = 1 },
    @{ Numero = 5; Nombre = "Asunto";   Tabs = 1 },
    @{ Numero = 6; Nombre = "Mensaje";  Tabs = 1 }
)

# Teclas para volver al primer campo del siguiente registro (formato SendKeys).
# Ejemplos: "+{TAB 5}" (Shift+Tab x5), "{PGDN}", "^{HOME}". Vacío = no enviar nada.
$TeclasSiguienteRegistro = "+{TAB 5}"

# --- Funciones -----------------------------------------------------------------
function Escribir-Senal([string]$Senal) {
    Set-Clipboard -Value $Senal
    Start-Sleep -Milliseconds $PausaSenal
}

function Enviar-Teclas([string]$Teclas) {
    [System.Windows.Forms.SendKeys]::SendWait($Teclas)
    Start-Sleep -Milliseconds $PausaNavegacion
}

function Activar-Ventana {
    if ([string]::IsNullOrWhiteSpace($TituloVentana)) { return }
    $shell = New-Object -ComObject WScript.Shell
    if (-not $shell.AppActivate($TituloVentana)) {
        throw "No se encontró una ventana con el título '$TituloVentana'."
    }
    Start-Sleep -Milliseconds 500
}

function Copiar-Campo($Campo) {
    # 1) Navegar hasta el campo
    if ($Campo.Tabs -gt 0) { Enviar-Teclas ("{TAB " + $Campo.Tabs + "}") }

    # 2) Separador: así el capturador distingue esta copia de la anterior
    Escribir-Senal $SENAL_LIMPIO

    # 3) Seleccionar todo el contenido del campo y copiar
    Enviar-Teclas "^a"
    [System.Windows.Forms.SendKeys]::SendWait("^c")
    Start-Sleep -Milliseconds $PausaTrasCopia

    # 4) Si el portapapeles sigue con el separador, Ctrl+C no copió nada:
    #    el campo estaba vacío -> se informa con la señal de vacío
    $actual = Get-Clipboard -Raw
    if ($null -eq $actual -or $actual.Trim() -eq $SENAL_LIMPIO) {
        Escribir-Senal $SENAL_VACIO
        Write-Host ("    Campo {0}/6 ({1}): vacío" -f $Campo.Numero, $Campo.Nombre)
    } else {
        Write-Host ("    Campo {0}/6 ({1}): copiado" -f $Campo.Numero, $Campo.Nombre)
    }
}

# --- Bucle principal -----------------------------------------------------------
Write-Host "HcHub Multi - Macro de copia ($Repeticiones registro(s))."
Write-Host "Tienes 3 segundos para dejar el cursor en el primer campo del formulario..."
Start-Sleep -Seconds 3
Activar-Ventana

for ($vuelta = 1; $vuelta -le $Repeticiones; $vuelta++) {
    Write-Host ("[{0}] Registro {1}/{2}" -f (Get-Date -Format "HH:mm:ss"), $vuelta, $Repeticiones)
    try {
        # Señal centinela: el capturador empieza una secuencia nueva de 6 campos
        Escribir-Senal $SENAL_INICIO

        foreach ($campo in $Campos) {
            Copiar-Campo $campo
        }

        # Volver al primer campo para el siguiente registro
        if ($vuelta -lt $Repeticiones -and $TeclasSiguienteRegistro) {
            Enviar-Teclas $TeclasSiguienteRegistro
        }
        Start-Sleep -Milliseconds $PausaEntreRegistros
    }
    catch {
        # Cualquier error de la macro invalida el registro en curso
        Write-Warning ("Error en el registro {0}: {1}" -f $vuelta, $_.Exception.Message)
        try { Escribir-Senal $SENAL_FALLO } catch { }
        break
    }
}

# Dejar el portapapeles sin datos del formulario al terminar
Set-Clipboard -Value $SENAL_LIMPIO
Write-Host "Macro terminada."
