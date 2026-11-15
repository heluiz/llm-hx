@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>&1
if errorlevel 1 (
  echo Node.js 22 ou superior nao encontrado.
  pause
  exit /b 1
)
echo Abra http://127.0.0.1:8077 no navegador.
echo Se o painel ja estiver aberto, use esse endereco.
echo Para habilitar os controles Windows, use ABRIR-CONTROLES-WINDOWS.bat.
echo Ctrl+C encerra apenas esta janela do painel.
node server.mjs
if errorlevel 1 pause
