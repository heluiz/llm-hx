@echo off
setlocal
title LLM-HX - BENCHMARK SO LOCAL (nao gasta Claude nem Codex)
set "AG=%~dp0..\9 - Sistema (nao mexer)\agente"
echo.
echo Mede o modelo local sozinho (cenario C). Nao usa o Claude nem o Codex.
echo.
echo Antes de comecar, deixe abertos:
echo   1. 4 - Agente (tarefas longas)\1-LIGAR-SERVIDOR.bat  (Enter = Qwen4), ate aparecer LIGADO e pronto
echo   2. 5 - Plataforma Hibrida\1-ABRIR-LLM-HX.bat
echo.
echo   1 = 3 tarefas pequenas (comece por esta)
echo   2 = 3 tarefas grandes (pode passar de 2 horas)
echo.
choice /c 12 /n /m "Escolha 1 ou 2: "
if errorlevel 2 (set "OPC=-Tarefas grandes -TimeoutMin 60") else (set "OPC=-Tarefas pequenas")
curl.exe -s -f -m 5 -o nul http://127.0.0.1:8090/health
if errorlevel 1 (
  echo.
  echo O modelo local nao respondeu. Abra o 1-LIGAR-SERVIDOR, espere LIGADO e pronto e rode de novo.
  goto fim
)
echo.
echo Nao clique dentro desta janela: o clique congela o teste. Se congelar, aperte Esc.
powershell -NoProfile -ExecutionPolicy Bypass -File "%AG%\hx-bench.ps1" -Cenarios C %OPC%
if errorlevel 1 goto fim
for /f "delims=" %%F in ('dir /b /a-d /o-d "%LOCALAPPDATA%\LLM-HX\bench\relatorio-*.md" 2^>nul') do (
  copy /y "%LOCALAPPDATA%\LLM-HX\bench\%%F" "%AG%\logs\benchmark-local.md" >nul
  goto fim
)
:fim
echo.
pause
