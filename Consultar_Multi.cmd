@echo off
rem HcHub Multi - Consulta los registros de formularios de 6 campos
rem Todas las rutas son relativas a la carpeta de este archivo
title HcHub Multi Consultas
cd /d "%~dp0"
chcp 65001 >nul

if not exist "python\python.exe" (
    echo [ERROR] No se encontro python\python.exe
    echo Descomprime Python 3.13 embebido dentro de la carpeta "python".
    pause
    exit /b 1
)

"python\python.exe" "consultar_multi.py"
if errorlevel 1 (
    echo.
    echo [ERROR] La consulta termino con un error. Revisa el mensaje anterior.
    pause
)
