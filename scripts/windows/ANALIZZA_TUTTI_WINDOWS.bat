@echo off
setlocal
cd /d "%~dp0..\.."
where py >nul 2>nul && (set "PY=py -3") || (set "PY=python")
%PY% -m pip install -q -r requirements.txt
if errorlevel 1 (pause & exit /b 1)
%PY% main.py discover --live
if errorlevel 1 echo WARNING: discovery failed, using the saved catalog.
%PY% main.py history --live
if errorlevel 1 (echo FAILED: check output\history_audit.json & pause & exit /b 1)
%PY% main.py analyze
if errorlevel 1 (pause & exit /b 1)
start "" output\report.html
