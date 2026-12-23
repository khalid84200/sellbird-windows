@echo off
setlocal
cd /d "%~dp0\.."
set "PY_SERVER=%CD%\installer\output\demo-runtime\venv-server\Scripts\python.exe"
if not exist "%PY_SERVER%" set "PY_SERVER=%CD%\services\catalog\.venv\Scripts\python.exe"
if not exist "%PY_SERVER%" (
    for /f "delims=" %%i in ('where python 2^>nul') do (
        set "PY_SERVER=%%i"
        goto :found_py
    )
    echo [ERREUR] Python serveur introuvable pour la demo locale.
    if "%~1"=="" pause
    exit /b 1
)
:found_py
echo Lancement de la demonstration locale Sellbird Prospection Collaborative (2 profils isoles)...
echo Aucun fichier reel, aucun compte externe, aucune modification de votre installation Sellbird.
"%PY_SERVER%" -B "services\catalog\scripts\launch_local_demo.py" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo [ERREUR] Le lanceur s'est termine avec le code %RC%.
    if "%~1"=="" pause
)
exit /b %RC%
