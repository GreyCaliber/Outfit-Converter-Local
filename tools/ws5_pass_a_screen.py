"""Shadow-test MorphEngine Pass A changes on cached WS5 captures.

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Replays stress calibration with exact bitwise H9b control parity before
comparing isolated Pass A variants:
  - cap_step: cap Pass A to step_cap (4.0u) instead of max_push (12.0u) on non-final iters
  - off:      disable Pass A completely so only exact surface passes (B/T/C/D) push
"""
import argparse
import copy
import inspect
import io
import json
import textwrap
from contextlib import redirect_stdout
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import ws5_native_context as context
import ws5_quality_review as quality
import ws5_upstream


MEASURES = (
    "pen_confirmed",
    "pen_tris",
    "body_poke",
    "pen_max",
    "spike_verts",
    "fold_tris",
    "smear",
    "crush",
    "float_n",
    "worst_edge_stretch",
)
SUM_KEYS = (
    "spike_verts",
    "body_poke",
    "pen_confirmed",
    "pen_tris",
    "fold_tris",
    "smear",
    "crush",
    "float_n",
)
PATCHES = {
    "cap_step": (
        "step = np.clip(req_clear[idx] - bound_signed[idx], 0.0, step_cap if is_final else max_push)[:, None] * bound_norms[idx]",
        "step = np.clip(req_clear[idx] - bound_signed[idx], 0.0, step_cap)[:, None] * bound_norms[idx]",
    ),
    "off": (
        "buried = v_can_push & (local_disp > 0.05) & (bound_signed < req_clear) & cleav_guard",
        "buried = np.zeros(len(armor_verts), dtype=bool)",
    ),
}


def build_patched_pushout(morph, mode, stats):
    old, new = PATCHES[mode]
    source = textwrap.dedent(inspect.getsource(morph.MorphConformEngine._compute_pushout_vector))
    hits = source.count(old)
    if hits != 1:
        raise ValueError(f"Expected 1 Pass A target line for mode={mode}, found {hits}")
    patched = source.replace(old, new, 1)
    namespace = {}
    exec(compile(patched, f"<ws5_pass_a:{mode}>", "exec"), vars(morph), namespace)
    inner = namespace["_compute_pushout_vector"]

    def counted(self, *args, **kwargs):
        stats["calls"] += 1
        return inner(self, *args, **kwargs)

    return counted


def make_engine(morph, state):
    capture = state["capture"]
    return morph.MorphConformEngine(capture["ref"], **state["engine_options"])


def replay_arm(converter, morph, state, mode=None):
    capture = state["capture"]
    engine = make_engine(morph, state)
    pre_sg = copy.deepcopy(capture["pre_sg"])
    pre_fields = {s: d.copy() for s, d in capture["fields"].items()}
    editable = set(capture["editable"])
    stats = dict(calls=0)

    with redirect_stdout(io.StringIO()):
        if mode is None:
            orig = morph.MorphConformEngine._compute_pushout_vector

            def counted(self, *args, **kwargs):
                stats["calls"] += 1
                return orig(self, *args, **kwargs)

            with patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=counted):
                out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])
        else:
            fn = build_patched_pushout(morph, mode, stats)
            with patch.object(morph.MorphConformEngine, "_compute_pushout_vector", new=fn):
                out = ws5_upstream.replay(converter, engine, pre_sg, pre_fields, editable, capture["stress"])
    if stats["calls"] == 0:
        raise RuntimeError(f"Shadow patch for mode={mode or 'control'} intercepted 0 pushout calls")
    return out, stats


def summarize(poses, label):
    totals = {k: int(sum(row[label][k] for row in poses.values())) for k in SUM_KEYS}
    peak = float(max(row[label]["worst_edge_stretch"] for row in poses.values()))
    pen_max = float(max(row[label]["pen_max"] for row in poses.values()))
    over_4 = int(sum(row[label]["worst_edge_stretch"] > 4.0 for row in poses.values()))
    return dict(totals=totals, peak_stretch=peak, pen_max=pen_max, poses_over_4=over_4)


def run_capture(folder, modes, verify_zaps, archived_selection):
    started = perf_counter()
    probe = quality.ws5_cached.load_probe()
    identity, state, parity, zaps = quality.load_capture(
        folder, probe, verify_zaps, archived_selection
    )
    if not (parity.get("replay_bytes") and parity.get("native_metrics")):
        raise ValueError(f"Capture {folder.name} had no reproducible replay")
    converter, morph, metrics = probe.Converter, probe.MorphEngine, probe.Metrics
    capture, cloth, body, scoring = (state[k] for k in ("capture", "cloth", "body", "scoring"))
    editable = set(capture["editable"])
    blocked = context.tier3_sliders(capture["stress"])
    sg_disk = SimpleNamespace(verts=cloth["v"], tris=cloth["t_active"])

    # Verify unmodified replay matches H9b bitwise before comparing variants.
    control_replayed, control_stats = replay_arm(converter, morph, state, mode=None)
    ws5_upstream.require_parity(control_replayed, capture["legacy"])

    arms = {}
    h9b_summary = None
    for mode in modes:
        arm_started = perf_counter()
        replayed, arm_stats = replay_arm(converter, morph, state, mode=mode)
        final, changes = context.materialize(
            replayed,
            capture["fields"],
            capture["legacy"],
            cloth["fields"],
            editable,
            blocked,
            cloth["xf"],
            morph,
            retained_authored=state["retained_authored"],
        )
        score = ws5_upstream.evaluate(
            SimpleNamespace(ref=body),
            sg_disk,
            cloth["fields"],
            final,
            capture["guards"],
            scoring,
            metrics,
            morph.stack_weighted_deltas,
            probe.judge_snapshot,
            candidate_label=mode,
            measures_to_score=MEASURES,
        )
        if h9b_summary is None:
            h9b_summary = summarize(score["poses"], "h9b")
        arms[mode] = dict(
            summary=summarize(score["poses"], mode),
            pushout_calls=arm_stats["calls"],
            changed_sliders=sorted(changes["changed_sliders"]),
            slider_regressions=len(score["individual_slider_geometry_regressions"]),
            new_raw_confirmed=score["raw_vertex_audit"]["new_raw_vertex_confirmed"],
            tucked_worse=score["raw_vertex_audit"]["tucked_vertex_depth_worsened"],
            seconds=round(perf_counter() - arm_started, 3),
        )

    return dict(
        capture=folder.name,
        shape=identity["target"]["shape"],
        selection="archived" if archived_selection else "verify_zaps",
        zaps=zaps,
        control_parity=True,
        control_pushout_calls=control_stats["calls"],
        h9b=h9b_summary,
        arms=arms,
        seconds=round(perf_counter() - started, 3),
    )


def print_table(result):
    header = (
        f"{'Shape':18} {'Arm':>8} | "
        f"{'Spk':>5} {'Poke':>5} {'PenC':>5} {'PenT':>6} {'Fold':>6} {'Smear':>6} {'Crush':>5} {'Float':>5} | "
        f"{'Peak':>7} {'>4u':>3} {'Chg':>3} {'Call':>4}"
    )
    print(header)
    print("-" * len(header))

    def fmt(label, arm, s, chg, calls):
        t = s["totals"]
        c_s = "-" if chg is None else f"{chg:3d}"
        print(
            f"{label:18} {arm:>8} | "
            f"{t['spike_verts']:5d} {t['body_poke']:5d} {t['pen_confirmed']:5d} {t['pen_tris']:6d} "
            f"{t['fold_tris']:6d} {t['smear']:6d} {t['crush']:5d} {t['float_n']:5d} | "
            f"{s['peak_stretch']:7.3f} {s['poses_over_4']:3d} {c_s:>3} {calls:4d}"
        )

    label = result["shape"][:18]
    base = result["h9b"]
    fmt(label, "h9b", base, None, result["control_pushout_calls"])
    for mode, row in result["arms"].items():
        s = row["summary"]
        fmt("", mode, s, len(row["changed_sliders"]), row["pushout_calls"])
        bt, st = base["totals"], s["totals"]
        print(
            f"{'':18} {'diff':>8} | "
            f"{st['spike_verts'] - bt['spike_verts']:+5d} {st['body_poke'] - bt['body_poke']:+5d} "
            f"{st['pen_confirmed'] - bt['pen_confirmed']:+5d} {st['pen_tris'] - bt['pen_tris']:+6d} "
            f"{st['fold_tris'] - bt['fold_tris']:+6d} {st['smear'] - bt['smear']:+6d} "
            f"{st['crush'] - bt['crush']:+5d} {st['float_n'] - bt['float_n']:+5d} | "
            f"{s['peak_stretch'] - base['peak_stretch']:+7.3f} {s['poses_over_4'] - base['poses_over_4']:+3d} "
            f"{'':>3} {'':>4}"
        )
    print("-" * len(header))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--modes",
        choices=("cap_step", "off"),
        nargs="+",
        default=["cap_step", "off"],
        help="Pass A shadow variants to evaluate (default: cap_step off)",
    )
    parser.add_argument(
        "--archived-selection",
        action="store_true",
        help="Use the capture's archived zap selection instead of verifying BuildSelection.xml",
    )
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Choose a fresh output path; already exists: {args.output}")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    result = run_capture(
        args.capture,
        list(dict.fromkeys(args.modes)),
        verify_zaps=not args.archived_selection,
        archived_selection=args.archived_selection,
    )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print_table(result)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
