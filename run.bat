@echo off
cd /d "%~dp0"
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% main.py demo
if errorlevel 1 (pause & exit /b 1)
start "" output\report.html
