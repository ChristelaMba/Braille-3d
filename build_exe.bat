@echo off
REM Fabrique dist\Braille3D\Braille3D.exe (voir docs\INSTALLATION_EXE.md).
REM A lancer depuis n'importe quel dossier : le script se place dans celui du projet.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creation de l'environnement Python 3.12 ...
    py -3.12 -m venv .venv || goto erreur
)
set PY=.venv\Scripts\python.exe

echo [1/3] Installation des dependances ...
"%PY%" -m pip install --quiet -r backend\requirements-build.txt || goto erreur

echo [2/3] Tests ...
"%PY%" -m pytest -q --no-header || goto erreur

echo [3/3] Fabrication de l'application ...
"%PY%" -m PyInstaller build_exe.spec --noconfirm --clean || goto erreur

echo.
echo Termine : dist\Braille3D\Braille3D.exe
echo Pour l'installer sur un autre PC, copiez tout le dossier dist\Braille3D.
exit /b 0

:erreur
echo.
echo ECHEC : voir les messages ci-dessus.
exit /b 1
