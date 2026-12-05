@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "DV_NO_PY_PAUSE=1"

rem ---- Setting: 1 = mode 3 profiles with stress calibration OFF, 0 = ON ----
set "PROFILE_NO_STRESS=1"

set "PY_CMD=python"
where py >nul 2>nul && set "PY_CMD=py -3"

echo =======================================================
echo         Devourment BodySlide Outfit Tools
echo =======================================================
echo   [1] Convert mod(s)
echo   [2] Re-convert kept outfits (fresh from the original mod)
echo   [3] Profile one outfit (speed report, no changes)
echo   [4] Resume re-convert of kept outfits (finish an interrupted run)
echo.
choice /c 1234 /n /m "Select mode (1-4): "
set "MODE=%errorlevel%"

set "SCRIPT=Converter.py"
set "MODE_ARGS="
set "ASK_ONLY=0"
echo.
echo -------------------------------------------------------
if "%MODE%"=="1" goto :info1
if "%MODE%"=="2" goto :info2
if "%MODE%"=="4" goto :info4
goto :info3

:info1
echo  MODE 1 - Convert
echo    Converts the whole mod with stress calibration ON.
echo    No options: just drop or paste the mod folder or .osp file.
goto :info_end

:info2
set "SCRIPT=ReconvertKept.py"
set "ASK_ONLY=1"
echo  MODE 2 - Re-convert kept outfits
echo    Redoes only the outfits still listed in SliderGroups, fresh from
echo    the original mod, with stress calibration ON.
echo.
echo  Option - Only OSP
echo    Only converts .osp files whose path contains the text you type
echo    (not case sensitive). Example: "BWY 3BA" matches BWY 3BA.osp.
echo    Leave empty to convert all of them.
goto :info_end

:info4
set "SCRIPT=ReconvertKept.py"
set "ASK_ONLY=1"
set "MODE_ARGS=--resume"
echo  MODE 4 - Resume re-convert
echo    Same as mode 2 (kept outfits only, stress calibration ON), but keeps
echo    the _WorkOSPs folder from the earlier run and only finishes the OSPs
echo    still left in it, instead of cloning fresh from the original mod.
echo    Use it after an interrupted run or when some OSPs failed.
echo.
echo  Option - Only OSP
echo    Only converts .osp files whose path contains the text you type
echo    (not case sensitive). Leave empty to finish all remaining ones.
goto :info_end

:info3
set "ASK_ONLY=1"
set "MODE_ARGS=--profile"
if "%PROFILE_NO_STRESS%"=="1" set "MODE_ARGS=--profile --no-stress"
echo  MODE 3 - Profile one outfit
echo    Converts ONE .osp serially into a throwaway folder, skips MO2,
echo    changes nothing, and saves profile_report.txt for analysis.
if "%PROFILE_NO_STRESS%"=="1" echo    Runs with stress calibration OFF, so only the fast single-slider pass is timed.
if not "%PROFILE_NO_STRESS%"=="1" echo    Runs with stress calibration ON.
echo.
echo  Option - Only OSP
echo    Profiles the .osp whose path contains the text you type
echo    (not case sensitive). Leave empty to use the first queued OSP.

:info_end
echo -------------------------------------------------------
echo.

if not "%ASK_ONLY%"=="1" goto :ask_path
set "F="
set /p "F=Only OSP whose path contains (ENTER = none): "
if defined F set "F=%F:"=%"
if defined F set "MODE_ARGS=%MODE_ARGS% --only-osp "%F%""

:ask_path
if not "%~1"=="" goto :run_args

set "PROMPT_TXT=Drag/paste mod folder or .osp file"
if "%MODE%"=="2" set "PROMPT_TXT=Drag/paste converted or original mod folder"
if "%MODE%"=="4" set "PROMPT_TXT=Drag/paste converted or original mod folder"
set "P="
set /p "P=%PROMPT_TXT% (ENTER = Config.py default): "
if not defined P goto :run_prompted
set "P=%P:"=%"
if not defined P goto :run_prompted
if "%P:~-1%"=="\" set "P=%P:~0,-1%"

:run_prompted
if not defined P goto :run_default
%PY_CMD% %SCRIPT% "%P%" %MODE_ARGS%
goto :done

:run_default
%PY_CMD% %SCRIPT% %MODE_ARGS%
goto :done

:run_args
%PY_CMD% %SCRIPT% %* %MODE_ARGS%

:done
echo.
if "%MODE%"=="3" echo Report saved to profile_report.txt - send that file for analysis.
pause
