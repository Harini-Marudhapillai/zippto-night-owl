@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist data.zip (echo data.zip is missing. Keep it next to this file. & goto :fail)
if exist .venv\Scripts\python.exe goto :install
py -3.12 -m venv .venv
if errorlevel 1 (echo Python 3.12 not found. Install it from python.org, then run this again. & goto :fail)
:install
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :fail
if exist data\processed\zippto.duckdb goto :start
.venv\Scripts\python.exe -m src.pipeline data.zip
if errorlevel 1 goto :fail
:start
.venv\Scripts\python.exe -m streamlit run app.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo Setup stopped. Copy the error above and send it for help.
pause
exit /b 1
