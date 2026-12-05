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
py -3 -c "import numpy as np,Debug,MorphEngine as ME; ki,ks='island_id','island_size'; [print('\n===',sset,'===') or [print(f'  {sh.text:<25} verts={len(v):>4} st/kn={sum(len(x[0]) for x in st):>3}/{sum(len(x[5]) for x in st):<2} isl_sizes={sorted(set(int(tp[ks][i]) for x in st for i in x[0]))[:6]} isl_zspan={[round(float(v[m,2].max()-v[m,2].min()),1) for x in st for m in [np.isin(tp[ki],np.unique(tp[ki][x[0]]))]]}') for sh in c.sets['O'][0].findall('Shape') if sh.text in c.smap for v,n,tr,xf in [ME.extract_shape_data(c.smap[sh.text],ref_tree=c.ref.base_tree)] if len(v)<=12000 for tp in [ME.build_mesh_topology(v,n,tr)] for st in [c.engine._build_cleav_straps(v,tp)] if st] for sset in ('Bikini Replacer - Blades Armor (3BA)','Bikini Replacer - Ebony Armor (3BA)','Bikini Replacer - Nordic Carved Armor (3BA)') for _ in [setattr(Debug,'SSET',sset)] for c in [Debug.Ctx()]]"