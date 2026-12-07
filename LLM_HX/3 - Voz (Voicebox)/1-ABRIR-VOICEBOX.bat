@echo off
REM Reserva a GPU compartilhada antes de abrir a instalacao existente.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\9 - Sistema (nao mexer)\run-gpu-app.ps1" -Application voice
if errorlevel 1 pause
