@echo off
setlocal
cd /d "%~dp0"
echo Avaliacao local de codigo: oito modelos, um por vez. Deixe RAM e GPU livres.
echo Para interromper, use PARAR-AVALIACAO.bat ou Ctrl+C.
node evaluation\code-run.mjs --all
pause
