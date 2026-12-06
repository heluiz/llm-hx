@echo off
title Qwen4-35B-A3B (oficial) - texto, imagens e video
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\9 - Sistema (nao mexer)\run-model.ps1" -Dir qwen4-35b-a3b -Preset qwen4 -Ctx 32768 -Vision
pause
