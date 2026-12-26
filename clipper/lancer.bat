@echo off
rem Panther Clip : installe ce qu'il faut au premier lancement, puis ouvre l'outil.
cd /d "%~dp0"
set PY=py -3
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 set PY=python
%PY% -c "import sys; sys.exit(sys.version_info < (3, 11))" >nul 2>&1
if errorlevel 1 (
  echo Python 3.11 ou plus recent est necessaire : https://www.python.org/downloads/
  echo Cochez "Add python.exe to PATH" pendant l'installation.
  pause
  exit /b 1
)
if not exist .venv %PY% -m venv .venv
fc /b requirements.txt .venv\installe.txt >nul 2>&1
if errorlevel 1 (
  echo Installation, quelques minutes, une seule fois...
  .venv\Scripts\python -m pip install -q --upgrade pip
  .venv\Scripts\python -m pip install -q -r requirements.txt
  if errorlevel 1 (
    echo L'installation a echoue. Verifiez votre connexion internet puis relancez.
    pause
    exit /b 1
  )
  copy /y requirements.txt .venv\installe.txt >nul
)
.venv\Scripts\python -m pantherclip %*
pause
