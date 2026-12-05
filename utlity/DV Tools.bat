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
echo   [5] Find distorted shapes in a converted mod (report only)
echo   [6] Make a no-stress test copy of a mod or .osp (for A/B)
echo   [7] Compare normal vs no-stress copy (report only)
echo.
choice /c 1234567 /n /m "Select mode (1-7): "
set "MODE=%errorlevel%"

set "SCRIPT=Converter.py"
set "MODE_ARGS="
set "ASK_ONLY=0"
set "PROMPT_TXT=Drag/paste mod folder or .osp file"
echo.
echo -------------------------------------------------------
goto :info%MODE%

:info1
echo  MODE 1 - Convert
echo    Converts the whole mod with stress calibration ON.
echo    No options: just drop or paste the mod folder or .osp file.
goto :info_end

:info2
set "SCRIPT=ReconvertKept.py"
set "ASK_ONLY=1"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
echo  MODE 2 - Re-convert kept outfits
echo    Redoes only the outfits still listed in SliderGroups, fresh from
echo    the original mod, with stress calibration ON.
echo.
echo  Option - Only OSP
echo    Only converts .osp files whose path contains the text you type
echo    (not case sensitive). Example: "BWY 3BA" matches BWY 3BA.osp.
echo    Leave empty to convert all of them.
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
goto :info_end

:info4
set "SCRIPT=ReconvertKept.py"
set "ASK_ONLY=1"
set "MODE_ARGS=--resume"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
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

:info5
set "SCRIPT=FindBadShapes.py"
set "ASK_ONLY=1"
echo  MODE 5 - Find distorted shapes
echo    Poses every shape of a converted mod with the HyperBody preset at 100%%
echo    (your winter-weight 1.2) and lists the shapes with stretched, streaky
echo    or crumpled cloth, worst first, using the names shown in Outfit Studio.
echo    Changes nothing. Drop a mod folder or a single .osp; if it is the
echo    original mod, its converted copy is analysed automatically.
echo.
echo  Option - Only OSP
echo    Only checks .osp files whose path contains the text you type
echo    (not case sensitive). Leave empty to check all of them, or when you
echo    drop a single .osp.
goto :info_end

:info6
set "MODE_ARGS=--test-copy"
set "ASK_ONLY=1"
echo  MODE 6 - Make a no-stress test copy (for the A/B test)
echo    Converts the dropped .osp or mod with stress calibration OFF into a
echo    separate folder named [NoDelete] DV NAME NoStress. It is never added
echo    to MO2 and your normal converted mod is not touched.
echo    Then run mode 7 on the same .osp to compare the two.
echo.
echo  Option - Only OSP
echo    Only converts .osp files whose path contains the text you type
echo    (not case sensitive). Leave empty when you dropped a single .osp.
goto :info_end

:info7
set "SCRIPT=FindBadShapes.py"
set "ASK_ONLY=1"
set "MODE_ARGS=--compare-nostress"
echo  MODE 7 - Compare normal vs no-stress copy
echo    Poses the shapes with the HyperBody preset at 100%% in your normal
echo    converted mod (A) and in its no-stress test copy (B), and shows
echo    which one has more smeared or crushed cloth. Drop the same .osp or
echo    mod you used in mode 6. Report only.
echo.
echo  Option - Only OSP
echo    Only checks .osp files whose path contains the text you type
echo    (not case sensitive). Leave empty when you dropped a single .osp.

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
