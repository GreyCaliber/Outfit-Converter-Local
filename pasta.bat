@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "DV_NO_PY_PAUSE=1"

echo Running pasted commands in parallel...
py -3 -c "import re,sys,subprocess,concurrent.futures as cf; lines=open(sys.argv[1],encoding='utf-8').read().splitlines(); cmds=[l.strip() for l in lines[lines.index(':: PASTE_BELOW')+1:] if l.strip() and not l.strip().lower().startswith(('rem ','::'))]; skip=('[*] Loading Reference','[+] Using Reference','(skip_negative_small','[+] Stress Pose '); clean=lambda c,t: re.sub(r'\n{3,}','\n\n','\n'.join(x for x in t.splitlines() if not (x.lstrip().startswith(skip) or '] Ref ' in x))).strip() if 'debug.py' in c.lower() else t.strip(); ex=cf.ThreadPoolExecutor(max_workers=4); futs={ex.submit(subprocess.run,c,shell=True,capture_output=True,text=True,encoding='utf-8',errors='replace'): c for c in cmds}; [print(f'\n=== {futs[f]} ===\n{clean(futs[f], r.stdout + r.stderr)}',flush=True) for f in cf.as_completed(futs) for r in [f.result()]]" "%~f0"

echo.
echo All commands finished.
pause
goto :eof

:: PASTE_BELOW
py -3 -m unittest discover -s tests -v
py -3 bench\Bench.py golden check
py -3 bench\Bench.py validate
py -3 bench\Bench.py scan --mode fast --zaps active