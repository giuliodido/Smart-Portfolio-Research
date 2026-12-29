@echo off
setlocal
cd /d "%~dp0..\.."
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -m pip install -q -r requirements.txt
if errorlevel 1 (pause & exit /b 1)
%PY% main.py analyze
if errorlevel 1 (pause & exit /b 1)
start "" output\report.html
