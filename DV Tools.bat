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
echo   [2] Re-convert kept outfits (fresh from original)
echo   [3] Profile one outfit (speed report, no changes)
echo   [4] Resume re-convert of kept outfits (_WorkOSPs)
echo   [5] Find distorted shapes in a converted mod
echo   [6] Make a no-stress test copy (for A/B)
echo   [7] Compare normal vs no-stress copy
echo   [8] Rerun last conversion
echo   [9] Clean SliderGroups (remove deleted outfits)
echo   [A] Deploy built body to standalone followers
echo   [B] List SliderSet names in an .osp
echo   [C] Bench: reconvert test pack and score
echo   [D] Bench: compare latest run vs baseline
echo   [E] Golden: verify conversion output is byte-identical
echo.
choice /c 123456789ABCDE /n /m "Select mode (1-9, A-E): "
set "MODE=%errorlevel%"

set "SCRIPT=Converter.py"
set "MODE_ARGS="
set "ASK_ONLY=0"
set "PROMPT_TXT=Drag/paste mod folder or .osp file"
set "PROMPT_HINT=(ENTER = Config.py default)"
echo.
echo -------------------------------------------------------
goto :info%MODE%

:info1
set "SCRIPT=Converter.py"
echo  MODE 1 - Convert mod(s) with stress calibration ON.
goto :info_end

:info2
set "SCRIPT=tools\Tools.py reconvert"
set "ASK_ONLY=1"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
echo  MODE 2 - Re-convert kept SliderSets fresh from the original mod.
goto :info_end

:info3
set "SCRIPT=Converter.py"
set "ASK_ONLY=1"
set "MODE_ARGS=--profile"
if "%PROFILE_NO_STRESS%"=="1" set "MODE_ARGS=--profile --no-stress"
echo  MODE 3 - Profile first matching .osp serially (writes profile_report.txt).
goto :info_end

:info4
set "SCRIPT=tools\Tools.py reconvert"
set "ASK_ONLY=1"
set "MODE_ARGS=--resume"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
echo  MODE 4 - Resume interrupted reconvert from _WorkOSPs.
goto :info_end

:info5
set "SCRIPT=tools\Debug.py shapes"
set "ASK_ONLY=1"
echo  MODE 5 - Rank distorted shapes under HyperBody (report only).
goto :info_end

:info6
set "SCRIPT=Converter.py"
set "MODE_ARGS=--test-copy"
set "ASK_ONLY=1"
echo  MODE 6 - Make no-stress copy "[NoDelete] DV NAME NoStress" (skips MO2).
goto :info_end

:info7
set "SCRIPT=tools\Debug.py shapes"
set "ASK_ONLY=1"
set "MODE_ARGS=--compare-nostress"
echo  MODE 7 - Compare normal converted mod vs NoStress test copy (report only).
goto :info_end

:info8
set "SCRIPT=Converter.py"
set "MODE_ARGS=--rerun"
echo  MODE 8 - Rerun last Convert / Re-convert / Test-copy command.
goto :info_end

:info9
set "SCRIPT=tools\Tools.py clean-groups"
set "PROMPT_TXT=Drag/paste mod folder"
set "PROMPT_HINT=(ENTER = prompt)"
echo  MODE 9 - Prune deleted SliderSets from SliderGroups XMLs.
goto :info_end

:info10
set "SCRIPT=tools\Tools.py deploy-followers"
set "PROMPT_TXT=Drag/paste follower mod folder"
set "PROMPT_HINT=(ENTER = prompt)"
echo  MODE A - Copy built 3BA body/morphs into standalone follower mods.
goto :info_end

:info11
set "SCRIPT=tools\Tools.py slidersets"
set "PROMPT_TXT=Drag/paste .osp file"
set "PROMPT_HINT=(ENTER = prompt)"
echo  MODE B - Print paste-ready SliderSet names for test_pack.json.
goto :info_end

:info12
set "SCRIPT=bench\Bench.py run"
echo  MODE C - Reconvert .dv_bench test pack into isolated run and score.
goto :info_end

:info13
set "SCRIPT=bench\Bench.py compare"
echo  MODE D - Compare latest bench run against accepted baseline.
goto :info_end

:info14
set "SCRIPT=bench\Bench.py golden check"
echo  MODE E - Verify golden .osp/.osd output is byte-identical.
goto :info_end

:info_end
echo -------------------------------------------------------
echo.

if "%MODE%"=="8" goto :run_default
if "%MODE%"=="12" goto :no_path
if "%MODE%"=="13" goto :no_path
if "%MODE%"=="14" goto :no_path
if not "%ASK_ONLY%"=="1" goto :ask_path
set "F="
set /p "F=Only OSP whose path contains (ENTER = none): "
if defined F set "F=%F:"=%"
if defined F set "MODE_ARGS=%MODE_ARGS% --only-osp "%F%""

:ask_path
if not "%~1"=="" goto :run_args

set "P="
set /p "P=%PROMPT_TXT% %PROMPT_HINT%: "
if not defined P goto :run_default
set "P=%P:"=%"
if not defined P goto :run_default
if "%P:~-1%"=="\" set "P=%P:~0,-1%"
%PY_CMD% %SCRIPT% "%P%" %MODE_ARGS%
goto :done

:run_default
%PY_CMD% %SCRIPT% %MODE_ARGS%
goto :done

:no_path
if "%~1"=="" goto :run_default
set "A1=%~1"
if "%A1:~0,1%"=="-" goto :run_args
goto :run_default

:run_args
%PY_CMD% %SCRIPT% %* %MODE_ARGS%

:done
echo.
if "%MODE%"=="3" echo Report saved to profile_report.txt.
pause