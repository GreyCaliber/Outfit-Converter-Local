@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

set "PY_CMD=python"
where py >nul 2>nul && set "PY_CMD=py -3"

if not "%~1"=="" goto :run_args

set "P="
set /p "P=Drop or paste mod folder: "
if not defined P goto :done
set "P=%P:"=%"
if not defined P goto :done
if "%P:~-1%"=="\" set "P=%P:~0,-1%"
%PY_CMD% CleanSliderGroups.py "%P%"
goto :done

:run_args
%PY_CMD% CleanSliderGroups.py %*

:done
pause