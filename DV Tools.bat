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
echo   [8] Rerun last conversion (same mod/.osps and options)
echo   [9] Clean SliderGroups of a mod (remove deleted outfits)
echo   [A] Deploy the built body to standalone followers
echo   [B] List SliderSet names in an .osp (paste-ready for the test pack)
echo   [C] Bench: reconvert the test pack and score it
echo   [D] Bench: compare the latest run with the baseline
echo   [E] Golden: check conversion output is byte-identical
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
echo  MODE 1 - Convert
echo    Converts the whole mod with stress calibration ON.
echo    No options: just drop or paste the mod folder or .osp file.
goto :info_end

:info2
set "SCRIPT=Tools.py reconvert"
set "ASK_ONLY=1"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
echo  MODE 2 - Re-convert kept outfits
echo    Redoes only the outfits still listed in SliderGroups, fresh from
echo    the original mod, with stress calibration ON.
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
set "SCRIPT=Tools.py reconvert"
set "ASK_ONLY=1"
set "MODE_ARGS=--resume"
set "PROMPT_TXT=Drag/paste converted or original mod folder"
echo  MODE 4 - Resume re-convert
echo    Same as mode 2 (kept outfits only, stress calibration ON), but keeps
echo    the _WorkOSPs folder from the earlier run and only finishes the OSPs
echo    still left in it, instead of cloning fresh from the original mod.
echo    Use it after an interrupted run or when some OSPs failed.
goto :info_end

:info5
set "SCRIPT=Debug.py shapes"
set "ASK_ONLY=1"
echo  MODE 5 - Find distorted shapes
echo    Poses every shape of a converted mod with the HyperBody preset at 100%%
echo    (your winter-weight 1.2) and lists the shapes with stretched, streaky
echo    or crumpled cloth, worst first, using the names shown in Outfit Studio.
echo    Changes nothing. Drop a mod folder or a single .osp; if it is the
echo    original mod, its converted copy is analysed automatically.
goto :info_end

:info6
set "MODE_ARGS=--test-copy"
set "ASK_ONLY=1"
echo  MODE 6 - Make a no-stress test copy (for the A/B test)
echo    Converts the dropped .osp or mod with stress calibration OFF into a
echo    separate folder named [NoDelete] DV NAME NoStress. It is never added
echo    to MO2 and your normal converted mod is not touched.
echo    Then run mode 7 on the same .osp to compare the two.
goto :info_end

:info7
set "SCRIPT=Debug.py shapes"
set "ASK_ONLY=1"
set "MODE_ARGS=--compare-nostress"
echo  MODE 7 - Compare normal vs no-stress copy
echo    Poses the shapes with the HyperBody preset at 100%% in your normal
echo    converted mod (A) and in its no-stress test copy (B), and shows
echo    which one has more smeared or crushed cloth. Drop the same .osp or
echo    mod you used in mode 6. Report only.
goto :info_end

:info8
set "MODE_ARGS=--rerun"
echo  MODE 8 - Rerun last conversion
echo    Repeats the last Convert / Re-convert / Test-copy run using the
echo    same mod folder(s), .osp file(s), and options.
goto :info_end

:info9
set "SCRIPT=Tools.py clean-groups"
set "PROMPT_TXT=Drag/paste mod folder"
set "PROMPT_HINT=(ENTER = ask in the tool)"
echo  MODE 9 - Clean SliderGroups
echo    Removes deleted SliderSets from the mod's SliderGroups XML files (dead
echo    members, empty groups, empty files). Nothing else is touched. Use it on
echo    one mod at a time, not on a standalone SliderGroups patch mod.
goto :info_end

:info10
set "SCRIPT=Tools.py deploy-followers"
set "PROMPT_TXT=Drag/paste follower mod folder"
set "PROMPT_HINT=(ENTER = ask in the tool)"
echo  MODE A - Deploy the built body to standalone followers
echo    Copies your built 3BA/Devourment femalebody (plus hands, feet and .tri
echo    morphs) into follower mods that ship their own body. Originals are kept
echo    as .dv_bak. Extra options (--dry-run, --scan-all, --source "<dir>",
echo    --no-backup) work when you start this bat from a command prompt:
echo    DV Tools.bat "<folder>" --dry-run
goto :info_end

:info11
set "SCRIPT=Tools.py slidersets"
set "PROMPT_TXT=Drag/paste .osp file"
set "PROMPT_HINT=(ENTER = ask in the tool)"
echo  MODE B - List SliderSet names
echo    Prints every SliderSet name in the .osp plus its path in the form used by
echo    .dv_bench/test_pack.json, ready to copy.
goto :info_end

:info12
set "SCRIPT=Bench.py run"
echo  MODE C - Bench run
echo    Reconverts the .dv_bench test pack into an isolated run folder and scores
echo    it with the independent judge. Your real converted mods and MO2 are not
echo    touched. Options (--mode full, --preview, ...) work when you start this
echo    bat from a command prompt: DV Tools.bat --mode full
goto :info_end

:info13
set "SCRIPT=Bench.py compare"
echo  MODE D - Bench compare
echo    Compares the latest bench run with the accepted baseline and prints a
echo    short before/after table. Exits with an error code on a regression.
goto :info_end

:info14
set "SCRIPT=Bench.py golden check"
echo  MODE E - Golden check
echo    Reconverts the recorded golden .osp into a throwaway folder and checks
echo    that every output .osp/.osd is byte-identical to the recorded hashes.
echo    Record one first (needs a real terminal and your typed confirmation):
echo    py -3 Bench.py golden record --human-confirm
goto :info_end

:info_end
if "%ASK_ONLY%"=="1" if not "%MODE%"=="3" echo.
if "%ASK_ONLY%"=="1" if not "%MODE%"=="3" echo  Option - Only OSP: only .osp files whose path contains the text you type (not case sensitive) are used. Leave empty for all, or when you dropped a single .osp.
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

:no_path
if not "%~1"=="" goto :run_args
goto :run_default

:run_args
%PY_CMD% %SCRIPT% %* %MODE_ARGS%

:done
echo.
if "%MODE%"=="3" echo Report saved to profile_report.txt - send that file for analysis.
pause