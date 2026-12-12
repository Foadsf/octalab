@echo off
setlocal
set "DIR=%~dp0"
if defined OCTALAB_PYTHON (
    "%OCTALAB_PYTHON%" "%DIR%launch_octalab.py" %*
) else if exist "%DIR%.venv\Scripts\python.exe" (
    "%DIR%.venv\Scripts\python.exe" "%DIR%launch_octalab.py" %*
) else (
    python "%DIR%launch_octalab.py" %*
)
endlocal
