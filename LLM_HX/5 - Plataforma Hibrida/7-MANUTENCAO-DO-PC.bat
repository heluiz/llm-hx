@echo off
title LLM-HX - manutencao do PC (HX System Manager)
echo Tira a foto do computador (so leitura, leva alguns minutos) e abre o painel.
python C:\HX-System-Audit\scripts\hx_manager.py
if errorlevel 1 goto fim
python C:\HX-System-Audit\scripts\gerar_dashboard.py
if errorlevel 1 goto fim
start "" "C:\HX-System-Audit\relatorios\dashboard.html"
:fim
pause
