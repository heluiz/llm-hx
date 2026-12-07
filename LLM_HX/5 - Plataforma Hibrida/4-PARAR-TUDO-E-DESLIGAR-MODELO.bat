@echo off
title LLM-HX - parada de emergencia + desligar modelo
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\9 - Sistema (nao mexer)\agente\hx-parar.ps1" -DesligarModelo
pause
