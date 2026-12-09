@echo off
title Qwen4-35B-A3B Heretic (sem censura) - texto, imagens e video
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\9 - Sistema (nao mexer)\run-model.ps1" -Dir qwen4-35b-a3b-heretic -Preset qwen4h -Ctx 32768 -Vision
pause
