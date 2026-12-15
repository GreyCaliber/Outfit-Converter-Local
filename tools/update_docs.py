r"""
update_docs.py — Rolling Status & Plan Sync (.dv_bench/status.md)
=================================================================
Builds/updates .dv_bench/status.md from latest bench runs, baselines, golden
hashes, WS3 ceiling results, WS4 trace logs, and experiments.jsonl.

Usage:
  py -3 tools\update_docs.py
  py -3 tools\update_docs.py --sync-plan --run-ws4-trace
"""

import argparse
from datetime import datetime, timezone
import json
import os
import subprocess
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
BENCH_PY_DIR = os.path.join(REPO_ROOT, "bench")
for p in (REPO_ROOT, BENCH_PY_DIR, SCRIPT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import Config
import Report

BENCH_DIR = os.path.join(REPO_ROOT, ".dv_bench")
STATUS_MD_PATH = os.path.join(BENCH_DIR, "status.md")
PLAN_MD_PATH = os.path.join(REPO_ROOT, "DV Outfit Converter - Agent Execution Plan.md")
WS4_TRACE_TXT = os.path.join(BENCH_DIR, "ws4_trace_latest.txt")
EXPERIMENTS_PATH = os.path.join(BENCH_DIR, "experiments.jsonl")


def _read_json(path):
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _summarize_records(records):
    grouped = Report.group_identical_records(records or [])
    total = len(grouped)
    clean = sum(
        1 for r, _ in grouped
        if r.get("pen_confirmed", 0) == 0 and r.get("pen_tris", 0) == 0
        and r.get("body_poke", 0) == 0 and r.get("spike_verts", 0) == 0
        and r.get("fold_tris", 0) == 0 and r.get("crush", 0) == 0
    )
    conf = sum(int(r.get("pen_confirmed", 0)) for r, _ in grouped)
    poke = sum(int(r.get("body_poke", 0)) for r, _ in grouped)
    spk = sum(int(r.get("spike_verts", 0)) for r, _ in grouped)
    fld = sum(int(r.get("fold_tris", 0)) for r, _ in grouped)
    crsh = sum(int(r.get("crush", 0)) for r, _ in grouped)
    maxd = max((float(r.get("pen_max", 0.0)) for r, _ in grouped), default=0.0)
    wedg = max((float(r.get("worst_edge_stretch", 0.0)) for r, _ in grouped), default=0.0)
    return {
        "shapes": total, "clean": clean, "conf": conf, "poke": poke,
        "spk": spk, "fld": fld, "crsh": crsh, "maxd": maxd, "wedg": wedg,
    }


def _golden_status():
    gpath = os.path.join(BENCH_DIR, "golden", "default.json")
    g = _read_json(gpath)
    if not g:
        return "not recorded"
    g_fp = g.get("fingerprint") or {}
    cur_fp = Report.build_fingerprint(
        input_osps=[g.get("osp", "")], shape_hashes={}, judge_version="golden", check_mode="l2",
    )
    eng_ok = g_fp.get("engine_hash") == cur_fp.get("engine_hash")
    cfg_ok = g_fp.get("config_hash") == cur_fp.get("config_hash")
    state = "ENGINE+CFG MATCH" if (eng_ok and cfg_ok) else f"DIFF (eng={eng_ok}, cfg={cfg_ok})"
    return f"{state} | recorded={g.get('recorded_utc', '?')} | {g_fp.get('summary', '?')}"


def build_status_md():
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# DV Outfit Converter — Rolling Status",
        f"_Auto-generated: {now_utc}_",
        "",
        "## Config Flags",
        (
            f"- `ENGINE_VERSION={Config.ENGINE_VERSION}` | `PENETRATION_MARGIN={Config.PENETRATION_MARGIN}` | "
            f"`SINGLE_SLIDER_MARGIN={Config.SINGLE_SLIDER_MARGIN}` | `STRETCH_LIMIT_RATIO={Config.STRETCH_LIMIT_RATIO}` | "
            f"`ENABLE_COARSE_STRETCH_FIX={Config.ENABLE_COARSE_STRETCH_FIX}` | "
            f"`ENABLE_CLOSED_CHARM_FIX={Config.ENABLE_CLOSED_CHARM_FIX}` | `DEBUG_SPIKE_DIAG={Config.DEBUG_SPIKE_DIAG}`"
        ),
        f"- **Golden (`default`):** {_golden_status()}",
        "",
        "## Baselines & Latest Bench Run",
    ]

    for label, rel in (
        ("Baseline (`fast`)", os.path.join("baselines", "fast.json")),
        ("Baseline (`sweep`)", os.path.join("baselines", "sweep.json")),
        ("Latest Run (`latest`)", os.path.join("runs", "latest.json")),
    ):
        data = _read_json(os.path.join(BENCH_DIR, rel))
        if not data:
            lines.append(f"- **{label}:** _(missing)_")
            continue
        fp = data.get("fingerprint") or {}
        extra = data.get("extra") or {}
        st = _summarize_records(data.get("records"))
        rid = extra.get("run_id", rel)
        lines.append(
            f"- **{label} (`{rid}`):** {st['clean']}/{st['shapes']} clean | "
            f"Conf={st['conf']} (maxD {st['maxd']:.2f}) | Poke={st['poke']} | "
            f"Spk={st['spk']} | Fld={st['fld']} | Crsh={st['crsh']} | wEdg={st['wedg']:.1f} | `{fp.get('summary', '?')}`"
        )

    ceil = _read_json(os.path.join(BENCH_DIR, "ceiling_latest.json"))
    lines.extend(["", "## WS3 Feasibility Ceiling (`ceiling_latest.json`)"])
    if ceil:
        c = ceil.get("counts") or {}
        p = ceil.get("params") or {}
        lines.append(
            f"- **Counts:** fixable={c.get('fixable', 0)} | mesh-limited={c.get('mesh-limited', 0)} | "
            f"needs-geometry={c.get('needs-geometry', 0)} (runtime={p.get('runtime_s', '?')}s, sweep={p.get('sweep_run') or 'full'})"
        )
        mesh_lim = [
            s for s in ceil.get("shapes", [])
            if s.get("label") == "mesh-limited"
        ]
        if mesh_lim:
            names = [f"`{s.get('sliderset', '').split(' - ')[-1]} / {s.get('shape')}` (wEdg={s.get('worst', {}).get('worst_edge_stretch', 0):.1f})" for s in mesh_lim[:10]]
            lines.append("- **Proposed `mesh-limited`:** " + ", ".join(names))
    else:
        lines.append("- _(not run yet)_")

    exps = Report.load_experiments(EXPERIMENTS_PATH)
    lines.extend(["", f"## Recent Experiments (`experiments.jsonl`, total={len(exps)})"])
    if exps:
        lines.append("| Timestamp | Task | ID | Verdict | Summary |")
        lines.append("|---|---|---|---|---|")
        for e in exps[-10:]:
            sm = json.dumps(e.get("summary") or {}, sort_keys=True)
            if len(sm) > 90:
                sm = sm[:87] + "..."
            lines.append(
                f"| {e.get('timestamp', '?')} | {e.get('task', '')} | `{e.get('id', '?')}` | "
                f"{e.get('verdict', '?')} | `{sm}` |"
            )
    else:
        lines.append("- _(none logged)_")

    if os.path.isfile(WS4_TRACE_TXT):
        with open(WS4_TRACE_TXT, "r", encoding="utf-8", errors="replace") as f:
            tr = f.read().strip()
        if tr:
            lines.extend(["", "## Latest WS4 Trace (`ws4_trace_latest.txt`)", "```text", tr, "```"])

    return "\n".join(lines) + "\n"


def sync_plan_md():
    if not os.path.isfile(PLAN_MD_PATH):
        print(f"[!] Plan file not found: {PLAN_MD_PATH}")
        return False
    with open(PLAN_MD_PATH, "r", encoding="utf-8", newline="") as f:
        raw = f.read()
    eol = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")

    changed = False
    repls = [
        ("### WS3. Feasibility Ceiling (IMMEDIATE NEXT TASK)", "### WS3. Feasibility Ceiling (COMPLETED)"),
        ("### WS4. Phase 4 Completion (`MorphEngine.py`, Gate G6 — one hypothesis per run)",
         "### WS4. Phase 4 Completion (`MorphEngine.py`, Gate G6 — one hypothesis per run) (IN PROGRESS)"),
    ]
    for old_h, new_h in repls:
        if old_h in text and new_h not in text:
            text = text.replace(old_h, new_h, 1)
            changed = True

    if changed:
        tmp = PLAN_MD_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text.replace("\n", eol))
        os.replace(tmp, PLAN_MD_PATH)
        print(f"[+] Updated {PLAN_MD_PATH}")
    else:
        print(f"[=] {PLAN_MD_PATH} already up to date")
    return changed


def run_ws4_trace():
    trace_script = os.path.join(SCRIPT_DIR, "ws4_trace.py")
    if not os.path.isfile(trace_script):
        raise FileNotFoundError(f"Missing {trace_script}")
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    proc = subprocess.run(
        [sys.executable, trace_script],
        cwd=REPO_ROOT, env=env, capture_output=True, text=True, check=False,
    )
    out = (proc.stdout or "") + (("\n[stderr]\n" + proc.stderr) if proc.stderr else "")
    os.makedirs(BENCH_DIR, exist_ok=True)
    with open(WS4_TRACE_TXT, "w", encoding="utf-8") as f:
        f.write(out.strip() + "\n")
    print(out, flush=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ws4_trace.py exited with code {proc.returncode}")
    print(f"[+] Saved WS4 trace -> {WS4_TRACE_TXT}")


def main():
    p = argparse.ArgumentParser(description="Update .dv_bench/status.md and optionally run WS4 trace / sync plan.")
    p.add_argument("--sync-plan", action="store_true", help="Mark WS3 COMPLETED and WS4 IN PROGRESS in Execution Plan")
    p.add_argument("--run-ws4-trace", action="store_true", help="Run tools/ws4_trace.py and save .dv_bench/ws4_trace_latest.txt")
    args = p.parse_args()

    if args.run_ws4_trace:
        run_ws4_trace()
    if args.sync_plan:
        sync_plan_md()

    os.makedirs(BENCH_DIR, exist_ok=True)
    md = build_status_md()
    tmp = STATUS_MD_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(md)
    os.replace(tmp, STATUS_MD_PATH)
    print(f"[✓] Updated {STATUS_MD_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())