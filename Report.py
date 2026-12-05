"""
Report.py — Stable Finding IDs, Short Reports (<=60 lines), Compare Tables & Experiment Log
==========================================================================================
Pure stdlib. Guarantees compact default reports so output stays easy to read and diff cleanly.
"""

from datetime import datetime, timezone
import json
import os

from Fingerprint import compare_fingerprints

DEFAULT_MAX_LINES = 60


def _clean_seg(text):
    return str(text or "").strip().replace("\\", "/").strip("/")


def make_finding_id(mod_name, osp_rel, sliderset, shape, pose_key="", cluster_label=""):
    parts = [_clean_seg(mod_name), _clean_seg(osp_rel), _clean_seg(sliderset), _clean_seg(shape)]
    if pose_key:
        parts.append(_clean_seg(pose_key))
    if cluster_label:
        parts.append(_clean_seg(cluster_label))
    return "/".join(p for p in parts if p)


def _short_label(rec):
    sset = rec.get("sliderset") or ""
    shape = rec.get("shape") or ""
    pose = rec.get("pose_key") or ""
    if sset and shape:
        base = f"{sset} / {shape}"
    else:
        base = rec.get("key") or shape or sset or "?"
    if pose:
        base = f"{base} [{pose}]"
    return base


def _fit_lines(header_lines, row_lines, footer_lines, max_lines=DEFAULT_MAX_LINES):
    avail = max(1, max_lines - len(header_lines) - len(footer_lines))
    if len(row_lines) <= avail:
        return "\n".join(header_lines + row_lines + footer_lines)
    keep = max(0, avail - 1)
    truncated = len(row_lines) - keep
    note = f"... and {truncated} more (see JSON report for full list)"
    return "\n".join(header_lines + row_lines[:keep] + [note] + footer_lines)


def _sort_key_worst(rec):
    return (
        -int(rec.get("pen_confirmed", 0)),
        -float(rec.get("pen_max", 0.0)),
        -int(rec.get("crush", 0)),
        -int(rec.get("stretch_edges", 0)),
        -int(rec.get("body_poke", 0)),
        str(rec.get("key", "")),
    )


def format_summary_report(records, fingerprint, title="DV Clipping Check", max_lines=DEFAULT_MAX_LINES, top_n=25):
    """Formats a deterministic <=60-line summary report from worst-pose shape scorecards."""
    fp_line = fingerprint.get("summary", str(fingerprint)) if isinstance(fingerprint, dict) else str(fingerprint)
    ordered = sorted(records, key=_sort_key_worst)

    total_shapes = len(ordered)
    clean_shapes = sum(
        1 for r in ordered
        if r.get("pen_confirmed", 0) == 0 and r.get("pen_tris", 0) == 0
        and r.get("crush", 0) == 0 and r.get("stretch_edges", 0) == 0 and r.get("body_poke", 0) == 0
    )
    clip_shapes = sum(1 for r in ordered if r.get("pen_confirmed", 0) > 0 or r.get("pen_tris", 0) > 0)
    tot_conf = sum(int(r.get("pen_confirmed", 0)) for r in ordered)
    tot_susp = sum(int(r.get("pen_suspect", 0)) for r in ordered)
    tot_poke = sum(int(r.get("body_poke", 0)) for r in ordered)
    tot_crush = sum(int(r.get("crush", 0)) for r in ordered)
    tot_edges = sum(int(r.get("stretch_edges", 0)) for r in ordered)
    worst_depth = max((float(r.get("pen_max", 0.0)) for r in ordered), default=0.0)

    header = [
        f"# {title}",
        f"Fingerprint: {fp_line}",
        (
            f"Shapes: {total_shapes} ({clean_shapes} clean, {clip_shapes} clipping) | "
            f"Confirmed verts: {tot_conf} (max depth {worst_depth:.3f}) | Suspect: {tot_susp} | "
            f"BodyPoke: {tot_poke} | Crush: {tot_crush} | BadEdges: {tot_edges}"
        ),
        "",
        "Worst shapes:",
        f"{'Shape / Pose':<44} {'Conf':>5} {'Susp':>5} {'Tris':>5} {'MaxD':>6} {'Poke':>5} {'Crsh':>5} {'Edge':>5} {'Grow':>5}  Clusters",
        "-" * 114,
    ]

    offenders = [
        r for r in ordered
        if (
            r.get("pen_confirmed", 0) > 0 or r.get("pen_tris", 0) > 0
            or r.get("pen_suspect", 0) > 0 or r.get("crush", 0) > 0
            or r.get("stretch_edges", 0) > 0 or r.get("body_poke", 0) > 0
        )
    ]

    rows = []
    for r in offenders[:top_n]:
        label = _short_label(r)
        if len(label) > 43:
            label = label[:40] + "..."
        clusters = r.get("clusters") or []
        cl_str = ", ".join(f"{c.get('label', '?')}({c.get('size', 0)}v@{c.get('max_depth', 0.0):.2f})" for c in clusters[:2])
        if len(clusters) > 2:
            cl_str += f" +{len(clusters) - 2}"
        rows.append(
            f"{label:<44} {int(r.get('pen_confirmed', 0)):>5} {int(r.get('pen_suspect', 0)):>5} "
            f"{int(r.get('pen_tris', 0)):>5} {float(r.get('pen_max', 0.0)):>6.2f} "
            f"{int(r.get('body_poke', 0)):>5} {int(r.get('crush', 0)):>5} "
            f"{int(r.get('stretch_edges', 0)):>5} {float(r.get('grow', 0.0)):>5.2f}  {cl_str}"
        )

    if not rows:
        rows.append("(all shapes clean)")

    return _fit_lines(header, rows, [], max_lines=max_lines)


def _score_tuple(rec):
    return (
        int(rec.get("pen_confirmed", 0)),
        int(rec.get("pen_tris", 0)),
        round(float(rec.get("pen_max", 0.0)), 3),
        int(rec.get("crush", 0)),
        int(rec.get("stretch_edges", 0)),
        int(rec.get("body_poke", 0)),
    )


def classify_change(rec_a, rec_b, depth_tol=0.001):
    """Compares before (A) vs after (B). Returns ('better' | 'same' | 'worse', is_regression)."""
    ca, cb = int(rec_a.get("pen_confirmed", 0)), int(rec_b.get("pen_confirmed", 0))
    ta, tb = int(rec_a.get("pen_tris", 0)), int(rec_b.get("pen_tris", 0))
    da, db = float(rec_a.get("pen_max", 0.0)), float(rec_b.get("pen_max", 0.0))
    cra, crb = int(rec_a.get("crush", 0)), int(rec_b.get("crush", 0))
    ea, eb = int(rec_a.get("stretch_edges", 0)), int(rec_b.get("stretch_edges", 0))
    pa, pb = int(rec_a.get("body_poke", 0)), int(rec_b.get("body_poke", 0))

    worse = (
        cb > ca
        or tb > ta
        or (db - da) > depth_tol
        or crb > cra
        or eb > ea
        or pb > pa
    )
    better = (
        cb < ca
        or tb < ta
        or (da - db) > depth_tol
        or crb < cra
        or eb < ea
        or pb < pa
    )
    if worse and not better:
        status = "worse"
    elif better and not worse:
        status = "better"
    elif worse and better:
        # Mixed change: treat increased confirmed clipping or crush as worse
        status = "worse" if (cb > ca or crb > cra or (db - da) > depth_tol) else "better"
    else:
        status = "same"

    was_clean = (ca == 0 and ta == 0 and cra == 0 and ea == 0 and pa == 0)
    is_regression = (status == "worse") or (was_clean and (cb > 0 or tb > 0 or crb > 0 or eb > 0 or pb > 0))
    return status, is_regression


def format_compare_report(records_a, records_b, fp_a, fp_b, label_a="Before", label_b="After", max_lines=DEFAULT_MAX_LINES):
    """Formats a <=60-line before/after comparison table and returns (text, summary_dict)."""
    map_a = {r["key"]: r for r in records_a if "key" in r}
    map_b = {r["key"]: r for r in records_b if "key" in r}
    common_keys = sorted(set(map_a) & set(map_b))

    fp_diffs = compare_fingerprints(fp_a, fp_b)
    non_comparable = [d for d in fp_diffs if d.startswith(("judge_version", "check_mode", "inputs"))]

    better_list, same_list, worse_list = [], [], []
    regressions = 0
    for k in common_keys:
        a, b = map_a[k], map_b[k]
        status, is_reg = classify_change(a, b)
        if status == "better":
            better_list.append((k, a, b, status))
        elif status == "worse":
            worse_list.append((k, a, b, status))
            if is_reg:
                regressions += 1
        else:
            same_list.append((k, a, b, status))

    # Show regressions/worse first, then biggest improvements
    worse_list.sort(key=lambda item: (
        -(int(item[2].get("pen_confirmed", 0)) - int(item[1].get("pen_confirmed", 0))),
        -(float(item[2].get("pen_max", 0.0)) - float(item[1].get("pen_max", 0.0))),
        item[0],
    ))
    better_list.sort(key=lambda item: (
        -(int(item[1].get("pen_confirmed", 0)) - int(item[2].get("pen_confirmed", 0))),
        -(float(item[1].get("pen_max", 0.0)) - float(item[2].get("pen_max", 0.0))),
        item[0],
    ))

    header = [
        f"# Compare: {label_a} vs {label_b}",
        f"{label_a}: {fp_a.get('summary', '?') if isinstance(fp_a, dict) else fp_a}",
        f"{label_b}: {fp_b.get('summary', '?') if isinstance(fp_b, dict) else fp_b}",
    ]
    if non_comparable:
        header.append("WARNING (runs differ in judge/mode/inputs): " + "; ".join(non_comparable))
    header.extend([
        (
            f"Matched: {len(common_keys)} | Better: {len(better_list)} | "
            f"Same: {len(same_list)} | Worse: {len(worse_list)} (regressions: {regressions})"
        ),
        "",
        f"{'Shape':<40} {'Status':<7} {'Conf':>11} {'MaxD':>13} {'Crush':>9} {'Edges':>9} {'Grow':>6}",
        "-" * 102,
    ])

    rows = []
    for k, a, b, status in worse_list + better_list:
        lbl = _short_label(b)
        if len(lbl) > 39:
            lbl = lbl[:36] + "..."
        ca, cb = int(a.get("pen_confirmed", 0)), int(b.get("pen_confirmed", 0))
        da, db = float(a.get("pen_max", 0.0)), float(b.get("pen_max", 0.0))
        cra, crb = int(a.get("crush", 0)), int(b.get("crush", 0))
        ea, eb = int(a.get("stretch_edges", 0)), int(b.get("stretch_edges", 0))
        gb = float(b.get("grow", 0.0))
        rows.append(
            f"{lbl:<40} {status.upper():<7} {f'{ca}->{cb}':>11} {f'{da:.2f}->{db:.2f}':>13} "
            f"{f'{cra}->{crb}':>9} {f'{ea}->{eb}':>9} {gb:>6.2f}"
        )

    if not rows:
        rows.append("(no differences)")

    summary = {
        "matched": len(common_keys),
        "only_a": len(set(map_a) - set(map_b)),
        "only_b": len(set(map_b) - set(map_a)),
        "better": len(better_list),
        "same": len(same_list),
        "worse": len(worse_list),
        "regressions": regressions,
        "non_comparable": non_comparable,
    }
    return _fit_lines(header, rows, [], max_lines=max_lines), summary


def save_run_json(filepath, records, fingerprint, extra=None):
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    payload = {
        "fingerprint": fingerprint,
        "records": sorted(records, key=lambda r: str(r.get("key", ""))),
    }
    if extra:
        payload["extra"] = extra
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)


def load_run_json(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def append_experiment(
    log_path,
    exp_id,
    hypothesis,
    change,
    fp_before,
    fp_after,
    compare_summary,
    verdict,
    author="human",
    task="",
    notes="",
):
    """Appends one JSON line to .dv_bench/experiments.jsonl."""
    os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    entry = {
        "id": exp_id,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": author,
        "task": task,
        "hypothesis": hypothesis,
        "change": change,
        "fp_before": fp_before.get("hash") if isinstance(fp_before, dict) else fp_before,
        "fp_after": fp_after.get("hash") if isinstance(fp_after, dict) else fp_after,
        "summary": compare_summary,
        "verdict": verdict,
        "notes": notes,
    }
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def load_experiments(log_path):
    if not os.path.isfile(log_path):
        return []
    out = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out