@echo off
title LLM-HX - BENCHMARKS (A Codex, B Claude Code, C local, D nuvem-local)
echo.
echo Mede os 4 cenarios com as mesmas tarefas e os mesmos testes ocultos:
echo   A = Codex sozinho   B = Claude Code sozinho   C = so modelos locais   D = nuvem orquestra, local executa
echo Os cenarios A, B e D usam a sua assinatura do Codex e do Claude Code (consomem do seu limite).
echo O LLM-HX precisa estar aberto (1-ABRIR-LLM-HX) e o modelo local ligado (cenarios C e D).
echo.
echo Por padrao: as 3 tarefas pequenas. As 3 grandes (o trabalho local pesa mais):
echo   5-BENCHMARK-A-B-C-D.bat -Tarefas grandes -TimeoutMin 60
echo Para rodar so alguns: 5-BENCHMARK-A-B-C-D.bat -Cenarios B,D -Tarefas t1-texto
echo.
echo Pressione uma tecla para comecar, ou feche esta janela para cancelar.
pause >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\9 - Sistema (nao mexer)\agente\hx-bench.ps1" %*
pause
