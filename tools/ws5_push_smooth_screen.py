"""Shadow-test MorphEngine pushout smoothing changes on cached WS5 captures.

Never modifies MorphEngine.py, Converter.py, Config.py, Metrics.py, or H9b.
Preserves tools/ws5_pass_a_screen.py untouched. Verifies exact bitwise H9b
control parity before comparing isolated pushout-smoothing variants:
  - no_restore:   do not revert smoothed pushed vertices back to pinned vectors
  - feather_incl: include adjusted_mask in the final feather smoothing ring
  - both:         apply both no_restore and feather_incl together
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

import ws5_native_context as context
import ws5_pass_a_screen as base
import ws5_quality_review as quality
import ws5_upstream


OLD_RESTORE = "restore = new_proj < old_mag"
NEW_RESTORE = "restore = np.zeros_like(new_proj, dtype=bool)"
OLD_FEATHER = "feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0) & (~adjusted_mask)"
NEW_FEATHER = "feather_ring = adjusted_ring(adjusted_mask, topo, hops=STRESS_FEATHER_HOPS, verts=armor_verts, max_edge_len=3.0)"

PATCHES = {
    "no_restore": ((OLD_RESTORE, NEW_RESTORE),),
    "feather_incl": ((OLD_FEATHER, NEW_FEATHER),),
    "both": ((OLD_RESTORE, NEW_RESTORE), (OLD_FEATHER, NEW_FEATHER)),
}


def build_patched_pushout(morph, mode, stats):
    source = textwrap.dedent(inspect.getsource(morph.MorphConformEngine._compute_pushout_vector))
    for old, new in PATCHES[mode]:
        hits = source.count(old)
        if hits != 1:
            raise ValueError(f"Expected 1 target line for mode={mode}, found {hits}: {old}")
        source = source.replace(old, new, 1)
    namespace = {}
    exec(compile(source, f"<ws5_push_smooth:{mode}>", "exec"), vars(morph), namespace)
    inner = namespace["_compute_pushout_vector"]

    def counted(self, *args, **kwargs):
        stats["calls"] += 1
        return inner(self, *args, **kwargs)

    return counted


def replay_arm(converter, morph, state, mode=None):
    capture = state["capture"]
    engine = base.make_engine(morph, state)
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
            measures_to_score=base.MEASURES,
        )
        if h9b_summary is None:
            h9b_summary = base.summarize(score["poses"], "h9b")
        arms[mode] = dict(
            summary=base.summarize(score["poses"], mode),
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Native ws5_probe capture directory")
    parser.add_argument("--output", type=Path, required=True, help="Output JSON report path")
    parser.add_argument(
        "--modes",
        choices=("no_restore", "feather_incl", "both"),
        nargs="+",
        default=["no_restore", "feather_incl", "both"],
        help="Pushout smoothing shadow variants (default: no_restore feather_incl both)",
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
    base.print_table(result)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
