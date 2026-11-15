@echo off
setlocal
cd /d "%~dp0"
node windows\open.mjs
if errorlevel 1 pause
