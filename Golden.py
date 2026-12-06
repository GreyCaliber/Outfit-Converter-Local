"""
Golden.py — Byte-Identity Golden Hash Harness (Spec Level L2 / WP17)
====================================================================
Commands:
  py -3 Golden.py record [--osp <path>] [--sliderset <name> ...] [--name default] --human-confirm
  py -3 Golden.py check [--name default]
  py -3 Golden.py verify-determinism [--osp <path>] [--sliderset <name> ...]
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import subprocess
import sys
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from Common import clean_path_arg
import Config
import Fingerprint

BENCH_DIR = os.path.join(SCRIPT_DIR, ".dv_bench")
GOLDEN_DIR = os.path.join(BENCH_DIR, "golden")
DEFAULT_GOLDEN_OSP = (
    r"D:\Modlists\JOJ\mods\TEWOBA Replacer (3BA)\CalienteTools\BodySlide\SliderSets\Bikini Rep-Imp Light(3BA).osp"
)


def _golden_path(name):
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(name or "default")).strip("._") or "default"
    return os.path.join(GOLDEN_DIR, f"{safe}.json")


def hash_output_tree(out_dir):
    """Hashes every output .osp and .osd under <out_dir>/CalienteTools/BodySlide."""
    bs_root = os.path.join(out_dir, "CalienteTools", "BodySlide")
    if not os.path.isdir(bs_root):
        raise FileNotFoundError(f"Expected BodySlide output folder missing: {bs_root}")

    files = {}
    for dirpath, dirnames, filenames in os.walk(bs_root):
        dirnames[:] = sorted(d for d in dirnames if d != "_WorkOSPs")
        for fn in sorted(filenames):
            low = fn.lower()
            if not (low.endswith(".osp") or low.endswith(".osd")):
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, bs_root).replace("\\", "/")
            h = hashlib.sha256()
            size = 0
            with open(full, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
                    size += len(chunk)
            files[rel] = {"sha256": h.hexdigest(), "size": size}

    if not files:
        raise RuntimeError(f"No .osp or .osd output files found in {bs_root}")
    return dict(sorted(files.items()))


def compare_file_hashes(expected_files, actual_files):
    """Compares two {rel_path: {sha256, size}} maps. Pure function for L1/L2 testing."""
    exp_keys = set(expected_files)
    act_keys = set(actual_files)
    missing = sorted(exp_keys - act_keys)
    extra = sorted(act_keys - exp_keys)
    changed = []
    matched = 0

    for k in sorted(exp_keys & act_keys):
        e = expected_files[k]
        a = actual_files[k]
        if e.get("sha256") != a.get("sha256") or e.get("size") != a.get("size"):
            changed.append({
                "file": k,
                "expected_sha256": e.get("sha256", ""),
                "actual_sha256": a.get("sha256", ""),
                "expected_size": e.get("size", 0),
                "actual_size": a.get("size", 0),
            })
        else:
            matched += 1

    return {
        "match": (not missing and not extra and not changed),
        "matched": matched,
        "missing": missing,
        "extra": extra,
        "changed": changed,
    }


def format_diff_report(diff, label_a="Golden", label_b="Current"):
    lines = [
        f"Golden compare ({label_a} vs {label_b}): "
        f"match={diff['match']} | matched={diff['matched']} | "
        f"changed={len(diff['changed'])} | missing={len(diff['missing'])} | extra={len(diff['extra'])}"
    ]
    for k in diff["missing"][:10]:
        lines.append(f"  MISSING: {k}")
    for k in diff["extra"][:10]:
        lines.append(f"  EXTRA  : {k}")
    for c in diff["changed"][:15]:
        lines.append(
            f"  CHANGED: {c['file']} ({c['expected_sha256'][:12]}[{c['expected_size']}] -> "
            f"{c['actual_sha256'][:12]}[{c['actual_size']}])"
        )
    return "\n".join(lines)


def run_isolated_convert(osp_path, out_dir, slidersets=None):
    osp_abs = os.path.abspath(clean_path_arg(osp_path))
    if not os.path.isfile(osp_abs):
        raise FileNotFoundError(f"Golden OSP not found: {osp_abs}")

    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["DV_NO_PY_PAUSE"] = "1"

    cmd = [
        sys.executable,
        os.path.join(SCRIPT_DIR, "Converter.py"),
        osp_abs,
        "--out", out_dir,
        "--no-mo2",
        "--no-last-run",
    ]
    for s in sorted(s.strip() for s in (slidersets or ()) if s and s.strip()):
        cmd.extend(["--only-sliderset", s])

    proc = subprocess.run(cmd, cwd=SCRIPT_DIR, env=env, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Converter.py failed with exit code {proc.returncode}")
    return hash_output_tree(out_dir)


def _current_code_fingerprint(osp_path):
    return Fingerprint.build_fingerprint(
        input_osps=[osp_path],
        shape_hashes={},
        judge_version="golden",
        check_mode="l2",
    )


def cmd_record(args):
    if not args.human_confirm:
        print("[!] Refused: recording a golden set requires '--human-confirm' and interactive TTY confirmation.")
        return 2
    if not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
        print("[!] Refused: 'record' must be run interactively on a real terminal (TTY).")
        return 2
    if getattr(Config, "ENABLE_COARSE_STRETCH_FIX", False) and not args.allow_coarse_stretch:
        print("[!] Refused: Config.ENABLE_COARSE_STRETCH_FIX is True (Spec D1/G7 requires False for golden, or pass --allow-coarse-stretch).")
        return 2

    osp_path = clean_path_arg(args.osp or DEFAULT_GOLDEN_OSP)
    slidersets = [s.strip() for s in (args.sliderset or []) if s and s.strip()]
    gpath = _golden_path(args.name)

    print(f"[*] Running isolated conversion for golden '{args.name}': {osp_path}")
    with tempfile.TemporaryDirectory(prefix="dv_golden_rec_") as tmpdir:
        out_dir = os.path.join(tmpdir, "out")
        files = run_isolated_convert(osp_path, out_dir, slidersets=slidersets)

    fp = _current_code_fingerprint(osp_path)
    print(f"[?] About to save golden '{args.name}' -> {gpath}")
    print(f"    Files: {len(files)} (.osp/.osd) | {fp['summary']}")
    try:
        reply = input("Type ACCEPT to confirm: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\n[!] Cancelled: golden not updated.")
        return 2
    if reply != "ACCEPT":
        print("[!] Refused: exact confirmation 'ACCEPT' not entered. Golden not updated.")
        return 2

    os.makedirs(os.path.dirname(gpath), exist_ok=True)
    payload = {
        "name": args.name,
        "recorded_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "osp": os.path.abspath(osp_path).replace("\\", "/"),
        "slidersets": slidersets,
        "fingerprint": fp,
        "files": files,
    }
    tmp = gpath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    os.replace(tmp, gpath)
    print(f"[✓] Recorded golden '{args.name}' ({len(files)} file(s)) -> {gpath}")
    return 0


def cmd_check(args):
    gpath = _golden_path(args.name)
    if not os.path.isfile(gpath):
        raise FileNotFoundError(f"Golden file not found: {gpath}. Record one first with 'Golden.py record --human-confirm'.")

    with open(gpath, "r", encoding="utf-8") as f:
        golden = json.load(f)

    osp_path = golden["osp"]
    slidersets = golden.get("slidersets") or []
    print(f"[*] Checking golden '{args.name}' against isolated conversion of: {osp_path}")

    with tempfile.TemporaryDirectory(prefix="dv_golden_chk_") as tmpdir:
        out_dir = os.path.join(tmpdir, "out")
        actual_files = run_isolated_convert(osp_path, out_dir, slidersets=slidersets)

    diff = compare_file_hashes(golden["files"], actual_files)
    print("\n" + format_diff_report(diff, label_a=f"golden({args.name})", label_b="current"))

    if not diff["match"]:
        cur_fp = _current_code_fingerprint(osp_path)
        fp_diffs = Fingerprint.compare_fingerprints(golden.get("fingerprint"), cur_fp)
        if fp_diffs:
            print("    Fingerprint diffs: " + "; ".join(fp_diffs))
        return 1

    print(f"[✓] Golden '{args.name}' matched 100% byte-for-byte ({diff['matched']} file(s)).")
    return 0


def cmd_verify_determinism(args):
    osp_path = clean_path_arg(args.osp or DEFAULT_GOLDEN_OSP)
    slidersets = [s.strip() for s in (args.sliderset or []) if s and s.strip()]
    print(f"[*] Verifying L2 determinism (2 isolated runs): {osp_path}")

    with tempfile.TemporaryDirectory(prefix="dv_golden_det_") as tmpdir:
        files_a = run_isolated_convert(osp_path, os.path.join(tmpdir, "run_a"), slidersets=slidersets)
        files_b = run_isolated_convert(osp_path, os.path.join(tmpdir, "run_b"), slidersets=slidersets)

    diff = compare_file_hashes(files_a, files_b)
    print("\n" + format_diff_report(diff, label_a="Run A", label_b="Run B"))
    if not diff["match"]:
        return 1
    print(f"[✓] Determinism verified: {diff['matched']} file(s) identical across two runs.")
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Golden Hash Harness (Spec Level L2)")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_rec = sub.add_parser("record", help="Convert target OSP into temp folder and save SHA-256 golden set")
    p_rec.add_argument("--osp", default="", help="Path to small .osp (defaults to TEWOBA Imp Light)")
    p_rec.add_argument("--sliderset", action="append", default=[], help="Optional SliderSet filter (repeatable)")
    p_rec.add_argument("--name", default="default", help="Golden profile name")
    p_rec.add_argument("--human-confirm", action="store_true")
    p_rec.add_argument("--allow-coarse-stretch", action="store_true", help="Allow recording with ENABLE_COARSE_STRETCH_FIX=True")

    p_chk = sub.add_parser("check", help="Reconvert golden OSP and assert byte-identical .osp/.osd hashes")
    p_chk.add_argument("--name", default="default", help="Golden profile name")

    p_det = sub.add_parser("verify-determinism", help="Run conversion twice and verify byte-identical outputs")
    p_det.add_argument("--osp", default="", help="Path to small .osp")
    p_det.add_argument("--sliderset", action="append", default=[], help="Optional SliderSet filter (repeatable)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.cmd == "record":
        return cmd_record(args)
    if args.cmd == "check":
        return cmd_check(args)
    if args.cmd == "verify-determinism":
        return cmd_verify_determinism(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())