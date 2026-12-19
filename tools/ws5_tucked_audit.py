"""Read-only audit decomposing `tucked` locks on P21a confirmed-hit witnesses.

Explains how a vertex can be both `oracle["vert_ok"] == True` (counted as a
pen_confirmed hit by Metrics.build_rest_oracle using native `rest` at the
vertex only) and locked as `tucked` by ws5_feasibility.pose_context (which
tests `rest` AND `ref` across vertex, dense triangle grid, and sample rows).

Never modifies any lock, target, or production file.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT)]
import ws5_cached
import ws5_feasibility as feasibility
import ws5_replay_cache as cache
from ws5_native_endpoint import dense_grid


def _submasks(v, t, rest_surf, ref_surf, samples, metrics, eps=0.05):
    """Split ws5_feasibility's tucked mask into its four exact sources."""
    n = len(v)
    ids, bary = dense_grid(v, t, [v])
    points = np.einsum("ij,ijc->ic", bary, v[ids])
    sample_pts = samples @ v

    out = {}
    depths = {}
    for label, surf in (("rest", rest_surf), ("ref", ref_surf)):
        v_sd = metrics.query_signed_distance(v.astype(float), surf)["signed_dist"]
        p_sd = metrics.query_signed_distance(points, surf)["signed_dist"]
        s_sd = metrics.query_signed_distance(sample_pts, surf)["signed_dist"]

        vert_mask = v_sd < -eps
        tri_mask = np.zeros(n, dtype=bool)
        inside_p = p_sd < -eps
        tri_mask[ids[inside_p][bary[inside_p] > 0]] = True
        inside_s = s_sd < -eps
        tri_mask[samples[inside_s].indices] = True

        # Track deepest adjacent sample touching each vertex.
        adj_min = v_sd.copy()
        if np.any(inside_p):
            row_ids = ids[inside_p]
            row_bary = bary[inside_p]
            row_sd = p_sd[inside_p]
            for c_idx in range(3):
                sel = row_bary[:, c_idx] > 0
                if np.any(sel):
                    np.minimum.at(adj_min, row_ids[sel, c_idx], row_sd[sel])
        if np.any(inside_s):
            coo = samples[inside_s].tocoo()
            np.minimum.at(adj_min, coo.col, s_sd[inside_s][coo.row])

        out[f"{label}_vert"] = vert_mask
        out[f"{label}_tri_bleed"] = tri_mask & ~vert_mask
        depths[f"{label}_vert_sd"] = v_sd
        depths[f"{label}_adj_min_sd"] = adj_min
    return out, depths


def audit_run(cached_run, *, verify_zaps=False):
    probe = ws5_cached.load_probe()
    runs_dir = Path(probe.Bench.BENCH_DIR) / "runs"
    report_path = runs_dir / cached_run / "screening.json"
    if not report_path.exists():
        raise FileNotFoundError(f"Missing screening report: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    source_run = report["source_run"]
    trial_names = [k for k in report["trials"] if k.startswith("P21a-")]
    if not trial_names:
        raise ValueError(f"No P21a trial found in {cached_run}")
    trial_name = trial_names[0]
    trial = report["trials"][trial_name]

    folder = runs_dir / source_run / "replay_cache"
    zap_check = {}

    def validate(identity):
        if identity["run"] != source_run:
            raise ValueError("Cache run identity mismatch")
        current = cache.dependencies(probe, identity["target"])
        if verify_zaps:
            path = probe.Bench.find_build_selection_xml()
            if path:
                path = str(Path(path).resolve())
                prior = identity["inputs"]["assets"].get(path)
                if prior and current["assets"][path] != prior:
                    zap_check.update(path=path, expected=current["assets"][path])
                    current["assets"][path] = prior
        ws5_cached.check_capture_dependencies(identity["inputs"], current, allow_stress_replay=True)

    identity, loaded = cache.read_bundle(folder, validate)
    if zap_check:
        ws5_cached.verify_zaps(probe, identity["target"], loaded, **zap_check)
    state = cache.restore(loaded, probe)

    c, cloth, body = state["capture"], state["cloth"], state["body"]
    m = probe.Metrics
    ref, v, t = c["ref"], cloth["v"], cloth["t_active"]
    u, w = m.unique_edges(t)
    _, samples = feasibility.operators(len(v), t, u, w)
    rest_surf = m.prepare_body_surface(body.base_verts, body.base_tri_arr, body.base_normals)
    ref_surf = m.prepare_body_surface(ref.base_verts, ref.base_tri_arr, ref.base_normals)
    eps_rest = float(state["scoring"].get("eps_rest", m.DEFAULT_EPS_REST))
    oracle = m.build_rest_oracle(v, t, rest_surf, eps_rest=eps_rest)
    sub, depths = _submasks(v, t, rest_surf, ref_surf, samples, m, eps=0.05)

    # Deduplicate witnesses by (pose, vertex) from post_hit_audit.
    rows = []
    counts = Counter()
    unique_verts = set()
    for pose_key, info in trial.get("post_hit_audit", {}).items():
        for w_item in info.get("witnesses", []):
            if "tucked" not in w_item.get("reasons", []):
                continue
            vid = int(w_item["vertex"])
            unique_verts.add(vid)
            tags = [name for name, mask in sub.items() if mask[vid]]
            for tag in tags:
                counts[tag] += 1
            if not tags:
                counts["unclassified"] += 1
            other = [r for r in w_item["reasons"] if r != "tucked"]
            rows.append(dict(
                pose=pose_key,
                vertex=vid,
                hit_depth=w_item["depth"],
                vert_ok=bool(oracle["vert_ok"][vid]),
                sub_causes=tags,
                rest_vert_sd=round(float(depths["rest_vert_sd"][vid]), 4),
                rest_adj_min_sd=round(float(depths["rest_adj_min_sd"][vid]), 4),
                ref_vert_sd=round(float(depths["ref_vert_sd"][vid]), 4),
                ref_adj_min_sd=round(float(depths["ref_adj_min_sd"][vid]), 4),
                other_locks=other,
            ))

    result = dict(
        cached_run=cached_run,
        source_run=source_run,
        target=report["target"],
        trial=trial_name,
        eps_rest=eps_rest,
        total_tucked_hits=len(rows),
        unique_vertices=len(unique_verts),
        sub_cause_counts=dict(counts),
        rows=rows,
    )
    out_path = runs_dir / cached_run / "tucked_audit.json"
    out_path.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")

    # Compact console summary (<=16 lines).
    lines = [
        f"Tucked audit: {report['target']} ({trial_name}) -> {out_path}",
        f"  tucked_hits={len(rows)} unique_verts={len(unique_verts)} eps_rest={eps_rest}",
        "  causes: " + ", ".join(f"{k}={v}" for k, v in counts.items()),
        f"  {'Pose':<22} {'Vert':>6} {'HitD':>7} {'restV':>7} {'restTri':>8} {'refV':>7} {'refTri':>8}  Causes",
    ]
    seen = set()
    shown = 0
    for r in rows:
        if r["vertex"] in seen:
            continue
        seen.add(r["vertex"])
        lines.append(
            f"  {r['pose'][:22]:<22} {r['vertex']:>6} {r['hit_depth']:>7.4f} "
            f"{r['rest_vert_sd']:>7.4f} {r['rest_adj_min_sd']:>8.4f} "
            f"{r['ref_vert_sd']:>7.4f} {r['ref_adj_min_sd']:>8.4f}  {','.join(r['sub_causes'])}"
        )
        shown += 1
        if shown >= 8:
            break
    if len(unique_verts) > shown:
        lines.append(f"  ... ({len(unique_verts) - shown} more unique vertices in tucked_audit.json)")
    print("\n".join(lines), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cached_run", help="ws5_cached_* run folder name containing a P21a trial")
    parser.add_argument("--verify-zaps", action="store_true",
                        help="Allow changed BuildSelection.xml after zap verification")
    args = parser.parse_args()
    if Path(args.cached_run).name != args.cached_run or not args.cached_run.startswith("ws5_cached_"):
        parser.error("Expected a ws5_cached_* run folder name")
    audit_run(args.cached_run, verify_zaps=args.verify_zaps)


if __name__ == "__main__":
    main()
