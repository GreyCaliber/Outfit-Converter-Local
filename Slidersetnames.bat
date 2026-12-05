@echo off
setlocal
cd /d "%~dp0"
set "DV_NO_PY_PAUSE=1"

py -3 Debug.py list nordic
py -3 Debug.py list ebony
py -3 Debug.py list steel
pause
