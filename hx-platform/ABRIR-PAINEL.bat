@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>&1
if errorlevel 1 (
  echo Node.js 22 ou superior nao encontrado.
  pause
  exit /b 1
)
echo O painel sera iniciado se necessario e aberto com acesso privado.
echo Se esta janela iniciar o servidor, mantenha-a aberta durante o uso.
node windows\start.mjs
if errorlevel 1 pause
