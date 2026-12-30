@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto fallback
py -3 -m venv .venv
if errorlevel 1 goto failed
goto install
:fallback
python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if errorlevel 1 goto missing
python -m venv .venv
if errorlevel 1 goto failed
:install
if exist ".venv\ready" goto run
".venv\Scripts\python.exe" -m pip install .
if errorlevel 1 goto failed
echo ok>".venv\ready"
:run
echo Apos informar o token, abra http://127.0.0.1:8023 no navegador.
".venv\Scripts\python.exe" iniciar-central.py
if errorlevel 1 goto failed
exit /b 0
:missing
echo Instale Python 3.11 ou superior em https://www.python.org/downloads/windows/
:failed
echo Nao foi possivel iniciar. Confira as mensagens acima.
pause
exit /b 1
