@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "DV_NO_PY_PAUSE=1"

set "PY_CMD=python"
where py >nul 2>nul && set "PY_CMD=py -3"

echo =======================================================
echo        Test-Pack Ablation Runner (.dv_bench)
echo =======================================================
echo   [1] Normal (current Config + MorphEngine)
echo   [2] No-Stress (--no-stress, single-slider only)
echo   [3] HyperBody-Only (no other 8 stacked presets)
echo   [4] No-Cleavage-Bridge (bypass cleavage corridor box)
echo   [5] Run ALL 4 and compare against Normal
echo.
choice /c 12345 /n /m "Select ablation (1-5): "
set "MODE=%errorlevel%"

set "PREV=0"
if "%MODE%"=="5" goto :run
echo.
choice /c YN /n /m "Update [NoDelete] DV Bench Preview in BodySlide? (Y/N): "
if not errorlevel 2 set "PREV=1"

:run
echo.
%PY_CMD% -c "import sys; s=open(sys.argv[1],encoding='utf-8').read(); exec(s.split(':: PY_'+'BELOW',1)[1])" "%~f0" %MODE% %PREV%
echo.
pause
goto :eof

:: PY_BELOW
import contextlib, io, os, shutil, sys, time, traceback

for p in (os.getcwd(), os.path.join(os.getcwd(), "bench"), os.path.join(os.getcwd(), "tools")):
    if p not in sys.path: sys.path.insert(0, p)
import Bench, Config, Converter, MorphEngine, Report


def _row_stats(records):
    grouped = [r for r, _ in Report.group_identical_records(records)]
    clean = sum(
        1 for r in grouped
        if r.get("pen_confirmed", 0) == 0 and r.get("pen_tris", 0) == 0
        and r.get("spike_verts", 0) == 0 and r.get("crush", 0) == 0
    )
    conf = sum(int(r.get("pen_confirmed", 0)) for r in grouped)
    maxd = max((float(r.get("pen_max", 0.0)) for r in grouped), default=0.0)
    spk = sum(int(r.get("spike_verts", 0)) for r in grouped)
    crsh = sum(int(r.get("crush", 0)) for r in grouped)
    wedge = max((float(r.get("worst_edge_stretch", 0.0)) for r in grouped), default=0.0)
    return len(grouped), clean, conf, maxd, spk, crsh, wedge


try:
    mode_num = sys.argv[2]
    do_preview = (len(sys.argv) > 3 and sys.argv[3] == "1")

    MODES = {
        "1": ("normal", "Normal"),
        "2": ("nostress", "No-Stress"),
        "3": ("hyperbody", "HyperBody-Only"),
        "4": ("nobridge", "No-Cleavage-Bridge"),
    }
    run_keys = ["1", "2", "3", "4"] if mode_num == "5" else [mode_num]

    pack = Bench.load_test_pack()
    entries = Bench.normalize_test_entries(pack)
    if not entries:
        raise ValueError("No .osp entries in .dv_bench/test_pack.json")
    batches = Bench.group_converter_batches(entries)

    print("[*] Loading reference body & stress presets...", flush=True)
    with contextlib.redirect_stdout(io.StringIO()):
        ref_lib = MorphEngine.ReferenceSliderLibrary(
            Converter.resolve_existing_osp(Config.REF_BODY_OSP_PATH),
            Config.REF_SLIDERSET_NAME,
        )
        full_poses = Converter.resolve_stress_poses(Config.STRESS_PRESETS)

    bpath = Bench._baseline_path("fast")
    base_data = Report.load_run_json(bpath) if os.path.isfile(bpath) else None
    temp_names, temp_caps = Bench._pack_temp_settings(pack)

    results = {}
    report_blocks = []

    for k in run_keys:
        tag, label = MODES[k]
        run_id, run_dir = Bench._create_unique_run_dir(prefix=f"ablate_{tag}_")
        work_root = os.path.join(run_dir, "converted")
        log_path = os.path.join(run_dir, "convert.log")
        os.makedirs(work_root, exist_ok=True)
        print(f"\n=== [{label}] ({len(batches)} batch(es)) ===", flush=True)

        orig_presets = Converter.STRESS_PRESETS
        orig_workers = Converter.PARALLEL_WORKERS
        orig_bridge = MorphEngine.MorphConformEngine.apply_cleavage_corridor_bridge
        batch_out_dirs = {}
        try:
            if tag == "hyperbody":
                Converter.STRESS_PRESETS = orig_presets[:1]
            elif tag == "nobridge":
                Converter.PARALLEL_WORKERS = 1
                MorphEngine.MorphConformEngine.apply_cleavage_corridor_bridge = (
                    lambda self, armor_verts, deltas, *a, **kw: deltas
                )

            with open(log_path, "w", encoding="utf-8") as log_f:
                for idx, b in enumerate(batches, 1):
                    out_sub = os.path.join(work_root, f"{idx:02d}_{b['mod_name']}")
                    print(f"  [{idx}/{len(batches)}] {b['mod_name']} ({len(b['osps'])} .osp)...", end=" ", flush=True)
                    t0 = time.perf_counter()
                    with contextlib.redirect_stdout(log_f), contextlib.redirect_stderr(log_f):
                        had_err = Converter.main(
                            mods=b["osps"],
                            no_stress=(tag == "nostress"),
                            explicit_out_arg=out_sub,
                            no_mo2=True,
                            only_sliderset=(sorted(b["slidersets"]) if b["slidersets"] is not None else None),
                        )
                    dt = time.perf_counter() - t0
                    if had_err:
                        print(f"FAILED ({dt:.1f}s)", flush=True)
                        with open(log_path, "r", encoding="utf-8", errors="replace") as rf:
                            tail = rf.read().splitlines()[-30:]
                        print("\n".join(tail), flush=True)
                        raise RuntimeError(f"Converter failed on {b['mod_name']} ({label}); full log: {log_path}")
                    print(f"ok ({dt:.1f}s)", flush=True)
                    batch_out_dirs[(Converter.norm_path_key(b["orig_mod"]), b["slidersets"] is not None)] = out_sub
        finally:
            Converter.STRESS_PRESETS = orig_presets
            Converter.PARALLEL_WORKERS = orig_workers
            MorphEngine.MorphConformEngine.apply_cleavage_corridor_bridge = orig_bridge

        osp_items = []
        for e in entries:
            out_sub = batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)]
            osp_items.append({
                "mod_name": e["mod_name"],
                "rel_osp": e["rel_osp"],
                "conv_osp": Converter.bs_dir(out_sub, "SliderSets", e["rel_osp"]),
                "conv_shapedata": Converter.bs_dir(out_sub, "ShapeData"),
                "orig_osp": e["orig_osp"],
                "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
                "slidersets": e["slidersets"],
            })

        ignored = []
        with contextlib.redirect_stdout(io.StringIO()):
            records, fp = Bench.score_osp_list(
                osp_items, pack, mode="fast", ref_lib=ref_lib, stress_poses=full_poses, ignored_out=ignored,
            )
        temp_sum = Bench.summarize_temp_presets(records)
        rep_txt = Report.format_summary_report(
            records, fp, title=f"Ablation: {label}", temp_summary=temp_sum, ignored_shapes=ignored,
        )
        Report.save_run_json(
            os.path.join(run_dir, "scorecard.json"), records, fp,
            extra={"run_id": run_id, "mode": "fast", "ablation": tag},
        )
        with open(os.path.join(run_dir, "report.txt"), "w", encoding="utf-8") as f:
            f.write(rep_txt + "\n")
        report_blocks.append(rep_txt)

        if do_preview and len(run_keys) == 1:
            Bench.refresh_preview_mod(pack, osp_items, enable_mo2=False)

        shutil.rmtree(work_root, ignore_errors=True)
        results[tag] = (label, records, fp, run_dir)

    overview = [
        "# Ablation Overview (Permanent Presets)",
        f"{'Mode':<22} {'Shapes':>6} {'Clean':>6} {'Conf':>7} {'MaxD':>6} {'Spikes':>7} {'Crush':>6} {'MaxEdge':>8}",
        "-" * 74,
    ]
    for k in run_keys:
        tag = MODES[k][0]
        lbl, recs, _, _ = results[tag]
        sh, cl, cf, md, sp, cr, we = _row_stats(recs)
        overview.append(f"{lbl:<22} {sh:>6} {cl:>6} {cf:>7} {md:>6.2f} {sp:>7} {cr:>6} {we:>8.1f}")
    overview_txt = "\n".join(overview)

    compare_blocks = []
    if "normal" in results and len(results) > 1:
        _, norm_recs, norm_fp, _ = results["normal"]
        for tag in ("nostress", "hyperbody", "nobridge"):
            if tag in results:
                lbl, recs, fp, _ = results[tag]
                cmp_txt, _ = Report.format_compare_report(
                    norm_recs, recs, norm_fp, fp, label_a="Normal", label_b=lbl,
                    temp_names=temp_names, temp_caps=temp_caps,
                )
                compare_blocks.append(cmp_txt)
    elif base_data is not None and len(results) == 1:
        lbl, recs, fp, _ = next(iter(results.values()))
        cmp_txt, _ = Report.format_compare_report(
            base_data["records"], recs, base_data["fingerprint"], fp, label_a="Baseline", label_b=lbl,
            temp_names=temp_names, temp_caps=temp_caps,
        )
        compare_blocks.append(cmp_txt)

    final_out = "\n\n".join([overview_txt] + report_blocks + compare_blocks)
    out_file = os.path.join(Bench.BENCH_DIR, "ablate_latest.txt")
    with open(out_file, "w", encoding="utf-8") as f:
        f.write(final_out + "\n")

    print("\n" + final_out, flush=True)
    print(f"\n[✓] Saved compact report -> {out_file}", flush=True)
except Exception:
    traceback.print_exc()
    sys.exit(1)