@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"

set "PY_CMD=python"
where py >nul 2>nul && set "PY_CMD=py -3"

set "PY_CODE=import os,sys; from Common import clean_path_arg, parse_xml_safe; q=chr(34); [print('\n=== ' + os.path.basename(p) + ' ===\nJSON path: ' + q + p.replace(chr(92), '/') + q) or [print('  ' + q + (s.get('name') or '') + q + ',') for s in parse_xml_safe(p).getroot().findall('SliderSet')] for a in sys.argv[1:] for p in [clean_path_arg(a)] if os.path.isfile(p)]"

if not "%~1"=="" goto :run_args

set "P="
set /p "P=Drop or paste .osp file: "
if not defined P goto :done
set "P=%P:"=%"
if not defined P goto :done
%PY_CMD% -c "%PY_CODE%" "%P%"
goto :done

:run_args
%PY_CMD% -c "%PY_CODE%" %*

:done
echo.
pause