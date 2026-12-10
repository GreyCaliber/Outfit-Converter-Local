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
py -3 -c "import os, numpy as np, Config, Converter, MorphEngine, Metrics, Bench; from Common import parse_xml_safe; print('--- PRESETS ---'); poses={p['name']:p for p in Converter.resolve_stress_poses(Config.STRESS_PRESETS)}; roots=Bench._preset_search_roots(); astm=Converter.load_bodyslide_preset_weights(Converter.find_preset_xml('(HXR) WBB ASTM WGXXL1.2.xml', roots))[1]; pxl=Converter.load_bodyslide_preset_weights(Converter.find_preset_xml('(HXR) WBB ASTM WGXXL PLUS XL.xml', roots))[1]; pack=Bench.load_test_pack(); idx=Bench._index_converted_shapes(pack); ref=MorphEngine.ReferenceSliderLibrary(Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH), Config.REF_SLIDERSET_NAME); eng=MorphEngine.MorphConformEngine(ref); oc={};
def probe(ss_q, sh_q, pmap):
    hits=Bench._find_matching_shapes(idx, ss_q, sh_q); sset,sd,sn,shn,tn=hits[0]; nif=MorphEngine.pynifly.NifFile(os.path.join(sd,Converter._slash(sset.findtext('DataFolder')),Converter._slash(sset.findtext('SourceFile')))); sh=next(s for s in nif.shapes if s.name==shn); v,n,t,xf=MorphEngine.extract_shape_data(sh, ref_tree=ref.base_tree); topo=MorphEngine.build_mesh_topology(v,n,t); bm,bc=eng._get_cleav_bridge_components(v,topo); km=eng._get_cleav_knot_mask(v,topo); dl=Bench._read_osp_shape_deltas(sset,sd,Converter._slash(sset.findtext('DataFolder')),tn,len(v),xf,None,oc); print(f'\n=== {sn} / {shn} ({len(v)}v) bridge={int(bm.sum()) if bm is not None else 0} knot={int(km.sum()) if km is not None else 0} X=[{v[:,0].min():.1f},{v[:,0].max():.1f}] Y=[{v[:,1].min():.1f},{v[:,1].max():.1f}] Z=[{v[:,2].min():.1f},{v[:,2].max():.1f}] ===');
    for pn, pw in pmap:
        bv=ref.base_verts+MorphEngine.stack_weighted_deltas(ref.body_eval_deltas,pw,ref.base_verts); bs=Metrics.prepare_body_surface(bv,ref.base_tri_arr); pv=v+MorphEngine.stack_weighted_deltas(dl,pw,v); q=Metrics.query_signed_distance(pv,bs); sd_v=q['signed_dist']; top=sorted(((float((float(w)*dl[k])[:,1].mean()), k, round(float(w),2)) for k,w in pw.items() if k in dl), key=lambda x: -abs(x[0]))[:6]; print(f'  {pn:<16} sdist min={sd_v.min():+.2f} med={np.median(sd_v):+.2f} max={sd_v.max():+.2f} | top dY: {[(k,w,round(dy,2)) for dy,k,w in top]}');
probe('Imperial Light', 'T1-strap', [('astm1.2', astm), ('WinterOnBustier', poses['WinterOnBustier']['weights']), ('plusxl', pxl), ('PlusOnBaphomet', poses['PlusOnBaphomet']['weights'])]); probe('Steel Pauldron', 'T4 main', [('astm1.2', astm), ('plusxl', pxl), ('PlusOnBaphomet', poses['PlusOnBaphomet']['weights'])]); probe('Steel Pauldron', 'B6', [('astm1.2', astm), ('plusxl', pxl), ('PlusOnBaphomet', poses['PlusOnBaphomet']['weights'])])"