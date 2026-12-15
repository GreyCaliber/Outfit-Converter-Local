r"""
ws4_canary.py — Isolated WS4 Canary Converter + Sweep Scorer + Compare v2
==========================================================================
Usage:
  py -3 tools\ws4_canary.py --tag h1_spike_gate --hypothesis "H1: (bad_cnt>=2)|(vert_dev>=3.5) catches coarse spikes like T1-strap v62"
  py -3 tools\ws4_canary.py --tag h1_quick --steps 0.5 --hypothesis "..."
"""

import argparse
import os
import shutil
import subprocess
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
for p in (REPO_ROOT, os.path.join(REPO_ROOT, "bench"), SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import Bench
import Converter
import Report

CANARY_OSP_SUBSTRS = (
    "Bikini Rep-Blades Armor(3BA).osp",
    "Bikini Rep-Steel P Armor(3BA).osp",
    "Wench dress 4",
    "Bikini Rep-Imp Light(3BA).osp",
    "Bikini Rep-Nordic Carved(3BA).osp",
    "Queen Marika",
)


def main():
    p = argparse.ArgumentParser(description="WS4 Canary Benchmark")
    p.add_argument("--tag", required=True, help="Short experiment tag (e.g. h1_spike_gate)")
    p.add_argument("--hypothesis", required=True, help="1-sentence hypothesis for experiments.jsonl")
    p.add_argument("--change", default="MorphEngine.py", help="Files changed")
    p.add_argument("--baseline", default="sweep_20261212_214958_812_p24760", help="Sweep baseline run ID")
    p.add_argument("--bases", default="BustierXL,PlusOnBaphomet", help="Sweep bases")
    p.add_argument("--steps", type=float, default=0.1, help="Sweep step size (default: 0.1)")
    p.add_argument("--keep-converted", action="store_true")
    p.add_argument("--no-log", action="store_true")
    args = p.parse_args()

    pack = Bench.load_test_pack()
    all_entries = Bench.normalize_test_entries(pack)
    entries = [
        e for e in all_entries
        if any(sub.lower() in e["rel_osp"].lower() for sub in CANARY_OSP_SUBSTRS)
    ]
    if not entries:
        raise RuntimeError("No canary OSPs matched in test_pack.json")

    run_id, run_dir = Bench._create_unique_run_dir(prefix=f"ws4_{args.tag}_")
    work_root = os.path.join(run_dir, "converted")
    os.makedirs(work_root, exist_ok=True)
    batches = Bench.group_converter_batches(entries)

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["DV_NO_PY_PAUSE"] = "1"

    t0 = time.perf_counter()
    batch_out_dirs = {}
    print(f"[+] Converting {len(entries)} canary OSP(s) in {len(batches)} batch(es) [{run_id}]...", flush=True)
    for idx, b in enumerate(batches, 1):
        out_sub = os.path.join(work_root, f"{idx:02d}_{b['mod_name']}")
        cmd = [sys.executable, os.path.join(REPO_ROOT, "Converter.py"), *b["osps"], "--out", out_sub, "--no-mo2", "--no-last-run"]
        if b["slidersets"] is not None:
            for sname in sorted(b["slidersets"]):
                cmd.extend(["--only-sliderset", sname])
        print(f"  [{idx}/{len(batches)}] {b['mod_name']}...", flush=True)
        proc = subprocess.run(cmd, cwd=os.path.join(REPO_ROOT, "bench"), env=env, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"Converter.py failed on {b['mod_name']} (exit {proc.returncode})")
        batch_out_dirs[(Converter.norm_path_key(b["orig_mod"]), b["slidersets"] is not None)] = out_sub
    dt_conv = time.perf_counter() - t0

    osp_items = [
        {
            "mod_name": e["mod_name"], "rel_osp": e["rel_osp"],
            "conv_osp": Converter.bs_dir(batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)], "SliderSets", e["rel_osp"]),
            "conv_shapedata": Converter.bs_dir(batch_out_dirs[(Converter.norm_path_key(e["orig_mod"]), e["slidersets"] is not None)], "ShapeData"),
            "orig_osp": e["orig_osp"], "orig_shapedata": Converter.bs_dir(e["orig_mod"], "ShapeData"),
            "slidersets": e["slidersets"],
        }
        for e in entries
    ]

    t1 = time.perf_counter()
    base_defs = Bench._resolve_sweep_bases(args.bases)
    ignored = []
    records, fp = Bench.score_sweep_list(osp_items, pack, base_defs, step=args.steps, ignored_out=ignored)
    dt_score = time.perf_counter() - t1

    rep_txt = Report.format_sweep_report(
        records, fp, title=f"WS4 Canary {run_id} (conv={dt_conv:.1f}s)", runtime_s=dt_score, ignored_shapes=ignored,
    )
    extra = {
        "run_id": run_id, "mode": "sweep", "bases": [b["name"] for b in base_defs],
        "steps": float(args.steps), "conv_s": round(dt_conv, 2), "score_s": round(dt_score, 2),
    }
    Report.save_run_json(os.path.join(run_dir, "scorecard.json"), records, fp, extra=extra)
    with open(os.path.join(run_dir, "report.txt"), "w", encoding="utf-8") as f:
        f.write(rep_txt + "\n")
    print("\n" + rep_txt, flush=True)

    base_data = Report.load_run_json(Bench._resolve_run_file(args.baseline))
    rec_keys = {r["key"] for r in records if "key" in r}
    base_recs = [r for r in base_data["records"] if r.get("key") in rec_keys]
    temp_names, temp_caps = Bench._pack_temp_settings(pack)
    cmp_txt, cmp_sum = Report.format_compare_report(
        base_recs, records, base_data["fingerprint"], fp,
        label_a=args.baseline, label_b=run_id, temp_names=temp_names, temp_caps=temp_caps,
    )
    print("\n" + cmp_txt, flush=True)

    if not args.no_log:
        Report.append_experiment(
            os.path.join(Bench.BENCH_DIR, "experiments.jsonl"),
            exp_id=run_id, hypothesis=args.hypothesis, change=args.change,
            fp_before=base_data["fingerprint"], fp_after=fp,
            compare_summary={
                "conv_s": round(dt_conv, 2), "score_s": round(dt_score, 2),
                "better": cmp_sum["better"], "regressions": cmp_sum["regressions"],
                "totals": cmp_sum["totals"],
            },
            verdict=("keep" if cmp_sum["regressions"] == 0 else "investigate"),
            author="agent", task=f"WS4:{args.tag}",
        )

    if not args.keep_converted and os.path.isdir(work_root):
        shutil.rmtree(work_root, ignore_errors=True)
    print(f"\n[✓] Canary done (conv={dt_conv:.1f}s, score={dt_score:.1f}s) -> {run_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())