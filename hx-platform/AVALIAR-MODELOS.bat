@echo off
setlocal
cd /d "%~dp0"
echo Avaliacao dos modelos locais, um por vez. Deixe a GPU livre.
echo Para interromper, abra PARAR-AVALIACAO.bat em outra janela.
echo Resultados: C:\LLM\HX-state\evaluations
node evaluation\run.mjs --all
pause
