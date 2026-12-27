"""Owner-only isolated native WS5 benchmark. The sole opt-in is --l7."""
import argparse
import contextlib
import gc
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from unittest.mock import patch

import numpy as np
import psutil

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT / "bench"), str(ROOT / "tools")]

from tools import ws5_l7 as stage
from tools.ws5_qp_b1 import require
from tools.ws5_p0 import save, read

H9B = "cdf504a50097ac43b41a02d185904ebbe7388f46"
ARCHIVES = {"H9b": "20261223_041828_910_p33932", "C4b": "20261225_212112_236_p34872"}
LIMIT = 1_500_000_000


def peak():
    mem = psutil.Process().memory_info()
    return getattr(mem, "peak_wset", mem.rss)


def memory_sample():
    m = psutil.Process().memory_info()
    return dict(rss=m.rss, peak_wset=getattr(m, "peak_wset", m.rss))


def technical_pass(gates, missing):
    return (not missing and gates["verified"] == 49 and not gates["fallbacks"]
            and not gates["solver_failed"] and not gates["new_confirmed_vs_pre"]
            and gates["l7_peak_bytes"] < LIMIT and gates["peak_bytes"] < LIMIT)


def digest(x):
    return hashlib.sha256(x.tobytes()).hexdigest()


def inventory(fields):
    return {k: digest(x) for k, x in fields.items()}


def disk_confirmed(metrics, xyz, ref, body, panel, stack, oracle, cfg):
    """Re-query every active vertex from the written garment in Bench's rest context."""
    masks = []
    for pts, pose in zip(xyz, panel):
        base = ref.base_verts
        posed = base + stack(ref.body_eval_deltas, pose["weights"], base)
        surf = metrics.prepare_body_surface(posed, body.tris)
        q = metrics.query_signed_distance(pts, surf, eps=cfg["eps"])
        hit_z = body.tri_centers[q["nearest_tri"], 2]
        over = abs(hit_z - oracle["rest_body_z"]) > cfg["overhang_dz"]
        masks.append(q["confirmed"] & ~over & oracle["vert_ok"])
    return np.stack(masks)


def compare(bench, pack, before, after):
    names, caps = bench._pack_temp_settings(pack)
    a, b = [{r["key"]: r for r in rows} for rows in (before, after)]
    require(len(a) == len(before) == len(after) and a.keys() == b.keys(), "Comparison coverage")
    out = {}
    for key, row in a.items():
        require(row["mesh_hash"] == b[key]["mesh_hash"], "Mesh changed " + key)
        require([p["pose_key"] for p in row["per_pose"]] ==
                [p["pose_key"] for p in b[key]["per_pose"]], "Pose mismatch")
        out[key] = bench.Report.classify_change_detailed(row, b[key], temp_names=names, temp_caps=caps)
    return out


def historical_engine(folder):
    """Materialize only the pinned H9b Python sources in the private run tree."""
    folder.mkdir()
    for name in ("Common.py", "Config.py", "Converter.py", "MorphEngine.py"):
        (folder / name).write_bytes(subprocess.check_output(
            ["git", "show", H9B + ":" + name], cwd=ROOT))


def convert(bench, out, entries, variant):
    conv = bench.Converter
    jobs = bench.group_converter_batches(entries)
    destinations = {}
    for i, job in enumerate(jobs):
        dest = out / variant / f"batch{i}"
        dest.parent.mkdir(exist_ok=True)
        destinations[conv.norm_path_key(job["orig_mod"]), job["slidersets"] is not None] = str(dest)
        args = dict(mods=job["osps"], out_dir_overrides={job["orig_mod"]: str(dest)},
                    force_fresh=True, no_mo2=True, only_sliderset=sorted(job["slidersets"] or []) or None)
        print("Convert", variant, job["mod_name"], flush=True)
        if variant == "H9b":
            # Isolate module names, compiled NIF dependencies and process RSS from C4b/L7.
            worker = out / "H9b_source"
            save(worker / "batch.json", args)
            subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", H9B_WORKER, str(ROOT)],
                           cwd=worker, check=True, stdout=sys.stdout, stderr=subprocess.STDOUT)
        else:
            with patch.multiple(conv, PARALLEL_WORKERS=1, PROFILE_FIRST_OSP=False):
                require(not conv.main(**args), "Conversion failed " + variant)
    items = []
    for e in entries:
        path = destinations[conv.norm_path_key(e["orig_mod"]), e["slidersets"] is not None]
        items.append(dict(e, conv_osp=conv.bs_dir(path, "SliderSets", e["rel_osp"]),
                          conv_shapedata=conv.bs_dir(path, "ShapeData"),
                          orig_shapedata=conv.bs_dir(e["orig_mod"], "ShapeData")))
    return items


H9B_WORKER = """
import json, os, sys, psutil
from pathlib import Path
nif = Path(sys.argv[1]) / "io_scene_nifly"
dirs = [str(nif), str(nif / "pyn")]
sys.path.extend(dirs)
handles = [os.add_dll_directory(p) for p in dirs if os.path.isdir(p)]
import Converter
Converter.PARALLEL_WORKERS = 1
Converter.PROFILE_FIRST_OSP = False
assert Path(Converter.__file__).parent.resolve() == Path.cwd()
failed = Converter.main(**json.loads(Path('batch.json').read_text(encoding='utf8')))
with open('peak.txt','a') as f:
    print(psutil.Process().memory_info().peak_wset,file=f)
if failed: raise RuntimeError('H9b conversion failed')
"""


def unpack(path, prefix):
    return {key[len(prefix):]: path[key] for key in path.files if key.startswith(prefix)}


class Screen:
    def __init__(self, bench, out, panel):
        self.b, self.out, self.panel = bench, out, panel
        self.stack = bench.MorphEngine.stack_weighted_deltas
        self.targets, self.completed, self.verified = {}, set(), set()
        self.trials, self.failures, self.skipped = {}, [], []
        self.current = ""
        self.rechecks = {}

    def event(self, record):
        print(record, flush=True)
        with (self.out / "fallbacks.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(record, default=lambda v: v.item()), file=f)
        self.failures.append(record)

    def paths(self, key):
        return self.out / "shapes" / hashlib.sha256(key.encode()).hexdigest()[:16]

    def observe(self, frame, rest, tris, body, kw):
        """Observe Bench's actual active selection without altering the score."""
        b = self.b
        key, v = frame["base_key"], frame["verts"]
        shape = frame["s_name"]
        folder = self.paths(key)
        folder.mkdir(exist_ok=True)
        args = (len(v), frame["applied_xf"], None, frame["osd_cache"])
        fields = b._read_osp_shape_deltas(frame["sset"], frame["conv_sd"], frame["df"],
                                          frame["t_name"], *args)
        active = np.ones(len(v), bool) if len(rest) == len(v) else frame["keep_v"]
        require(np.array_equal(v[active], rest), "Zap mapping")
        if self.current == "C4b":
            token = frame["sset_name"], shape
            require(token not in self.targets, "Ambiguous SliderSet and shape")
            self.targets[token] = key
            original = {}
            if frame["orig_sset"] is not None and shape in frame["orig_targets"]:
                original = b._read_osp_shape_deltas(frame["orig_sset"], frame["orig_sd"],
                    frame["orig_df"], frame["orig_targets"][shape], *args)
            cfg = {k: kw[k] for k in ("eps", "eps_rest", "exclude_overhang", "overhang_dz")}
            save(folder/"context.json", dict(key=key, shape=shape, cfg=cfg, authored=sorted(original)))
            oracle = b.Metrics.build_rest_oracle(rest.astype(float), tris, body, eps_rest=cfg["eps_rest"],
                                                  outer_cloth_verts=kw["outer_cloth_verts"])
            eligible = np.zeros(len(v), bool)
            eligible[active] = oracle["vert_ok"]
            np.savez(folder/"context.npz", v=v, tri=frame["tris"], body=body.tris, eligible=eligible,
                     active=active, **{"original_"+k: x for k,x in original.items()},
                     **{"slider_"+k: x for k,x in fields.items()})
        xyz = stage.positions(v, fields, self.stack, self.panel)
        if self.current == "H9b":
            np.save(folder/"h9b.npy", xyz)
        elif self.current == "L7" and key in self.completed:
            expected = read(folder/"expected.json")
            require(inventory(fields) == expected["fields"], "OSD readback changed fields " + key)
            require(digest(xyz) == expected["poses"], "OSD pose mismatch " + key)
            oracle = b.Metrics.build_rest_oracle(rest.astype(float), tris, body, eps_rest=kw["eps_rest"],
                                                 outer_cloth_verts=kw["outer_cloth_verts"])
            confirmed = disk_confirmed(b.Metrics, xyz[:, active], frame["ref_lib"], body,
                                       self.panel, self.stack, oracle, kw)
            with np.load(folder/"confirmed.npz") as masks:
                require(np.array_equal(active, masks["active"]), "Active zap changed " + key)
                new = int(np.count_nonzero(confirmed & ~masks["pre"]))
                self.trials[key]["disk_new_confirmed_vs_pre"] = new
                require(new == 0 and np.array_equal(confirmed, masks["final"]),
                        "Disk confirmed vertex mismatch " + key)
            self.verified.add(key)
            self.trials[key]["disk_pose_parity"] = True
        self.recheck(key, shape, v, frame["tris"], body, frame["ref_lib"], xyz, active)

    def recheck(self, key, name, v, tri, body, ref, xyz, active, variant=None):
        variant = variant or self.current
        if name == "B1" and "Blades Armor" not in key:
            return
        selected = {"Breastplate (Bouncy)": ("WinterOnBustierExact@1",),
                    "T3": ("BustierXL@0.6", "WinterOnBustierExact@1"),
                    "QueenMarika_Dress": ("PlusOnBaphomet@0.7",),
                    "B1": ("WinterOnBustierExact@1", "PlusOnBaphometExact@1", "BustierXL@0")}
        for i, pose in enumerate(self.panel):
            pk = pose["pose_key"]
            if pk not in selected.get(name, ()):
                continue
            metrics = self.b.Metrics
            base = ref.base_verts
            posed = base + self.stack(ref.body_eval_deltas, pose["weights"], base)
            surf = metrics.prepare_body_surface(posed, body.tris)
            q = metrics.query_signed_distance(xyz[i], surf, eps=.001)
            ids = np.flatnonzero(active)
            spikes = metrics.compute_spikes(v, xyz[i], tris=tri)["spike_mask"]
            # Export both sides. Viewer left depends on the selected camera.
            file = self.paths(key) / (variant + f"_{i}.npz")
            np.savez(file, rest=v, garment=xyz[i], tri=tri, body=posed, body_tri=body.tris,
                     signed=q["signed_dist"], active=active, spikes=spikes)
            self.rechecks.setdefault(key, {}).setdefault(pk, {})[variant] = dict(
                file=str(file.relative_to(self.out)), spike_ids=np.flatnonzero(spikes & active).tolist(),
                signed_p95=float(np.percentile(q["signed_dist"][ids], 95)))
            if variant != "H9b":
                cases = self.rechecks[key][pk]
                with np.load(self.out/cases["H9b"]["file"]) as h:
                    gap = q["signed_dist"] - h["signed"]
                    inward = abs(h["garment"][:, 0]) - abs(xyz[i, :, 0])
                    for label, delta in (("gap_increase", gap), ("toward_midline", inward)):
                        top = ids[np.argsort(-delta[ids])[:10]]
                        cases[variant][label] = [[int(j), float(delta[j])] for j in top]


    def fast(self, items, pack):
        score = self.b.Metrics.score_shape_across_poses

        def observe(rest, tris, posed, body, surfaces, **kw):
            self.observe(sys._getframe(1).f_locals, rest, tris, body, kw)
            return score(rest, tris, posed, body, surfaces, **kw)

        with patch.object(self.b.Metrics, "score_shape_across_poses", observe):
            return self.b.score_osp_list(items, pack, mode="fast", zaps_mode="active")

    def solve(self, key, engine, sg, fields, editable, stress, stack, **kw):
        from ws5_p1b import Guard
        folder = self.paths(key)
        meta = read(folder/"context.json")
        require(kw["trial"] == "C4b" and kw["max_rounds"] == 2, "Control settings")
        require(key not in self.completed, "Duplicate Stage 5 invocation")
        with np.load(folder/"context.npz") as data:
            require(np.array_equal(sg.verts, data["v"]) and np.array_equal(sg.tris, data["tri"]),
                    "Mesh changed before Stage 5")
            fixed = unpack(data, "slider_")
            authored = unpack(data, "original_")
            active = data["active"]
            judge = Guard(self.b, dict(reference=vars(engine.ref), sg=vars(sg)), data["body"], meta["cfg"])
            judge.oracle["vert_ok"] = data["eligible"]
        # Older controls saved the native poses and OSD fields but no T3 views.
        # Rebuild only those views using this shape's active reference triangles.
        h9b = np.load(folder/"h9b.npy", mmap_mode="r")
        if meta["shape"] == "T3" and key not in self.rechecks:
            for label, xyz in (("H9b", h9b), ("C4b", stage.positions(sg.verts, fixed, stack, self.panel))):
                self.recheck(key, meta["shape"], sg.verts, sg.tris, judge.rest, engine.ref, xyz, active, label)
            del xyz
        candidate, trial, aux = stage.apply(
            engine, sg, fields, set(editable), stress, stack, judge=judge, panel=self.panel,
            fixed=fixed, authored=authored, morph=self.b.MorphEngine)
        pre = stage.positions(sg.verts, aux.pre, stack, self.panel)
        if meta["shape"] in ("T3", "Breastplate (Bouncy)"):
            np.save(folder/"pre_poses.npy", pre)
        self.recheck(key, meta["shape"], sg.verts, sg.tris, judge.rest, engine.ref, pre, active, "pre")
        trial["displacement"] = movement(h9b[:, active], pre[:, active], aux.actual[:, active], self.panel)
        trial["confirmed"] = {p["pose_key"]: dict(
            pre=int(np.sum(aux.initial[i] == "confirmed")), final=int(np.sum(aux.final[i] == "confirmed")))
            for i, p in enumerate(self.panel)}
        trial["peak_bytes_so_far"] = peak()
        self.trials[key] = trial
        np.savez(folder/"confirmed.npz", active=active, pre=aux.initial[:, active] == "confirmed",
                 final=aux.final[:, active] == "confirmed")
        save(folder/"trial.json", trial)
        save(folder/"expected.json", dict(fields=inventory(aux.decoded), poses=digest(aux.actual)))
        return candidate, trial

    def run_l7(self, entries):
        asc = stage.qp.asc
        original = asc.apply_active_set_clear

        def boundary(*args, **kw):
            ctx = sys._getframe(1).f_locals
            target = ctx["t_name"]
            token = ctx["sset_name"], ctx["target_to_shape"][target]
            key = self.targets.get(token)
            if key is None:
                # Helpers and fully zapped shapes have no Judge context.
                self.skipped.append(token)
                print("Outside scored panel, unchanged C4b path", token, flush=True)
                return original(*args, **kw)

            def attempt():
                require(set(args[3]) <= ctx["shape_block_targets"][target].keys(), "Unwritable slider")
                return self.solve(key, *args, **kw)

            samples = self.samples = {"before": memory_sample()}
            result = stage.guarded(attempt, lambda: original(*args, **kw),
                                   lambda event: self.event(dict(event, key=key)))
            samples["after"] = memory_sample()
            gc.collect()
            samples["after_gc"] = memory_sample()
            with (self.out/"memory.jsonl").open("a", encoding="utf8") as stream:
                print(json.dumps(dict(key=key, **samples)), file=stream)
            if result[1] is self.trials.get(key):
                self.completed.add(key)
                result[1]["memory"] = samples
                save(self.paths(key)/"trial.json", result[1])
            return result

        with patch.object(asc, "apply_active_set_clear", boundary):
            return convert(self.b, self.out, entries, "L7")


def movement(h9b, pre, final, panel):
    def pair(a, b, c):
        up, down = stage.displacement(a, b), stage.displacement(b, c)
        return dict(h9b_to_pre=up, pre_to_l7=down, upstream_larger=up["p95"] > down["p95"]
                    and up["max"] > down["max"])
    return dict(overall=pair(h9b, pre, final), poses={
        p["pose_key"]: pair(h9b[i], pre[i], final[i]) for i, p in enumerate(panel)})


def check_control(rows, variant):
    from tools.ws5_p0 import verify
    archive = ROOT / ".dv_bench" / "runs" / ARCHIVES[variant] / "scorecard.json"
    expected = {r["key"]: r for r in read(archive)["records"]}
    require(len(rows) == len(expected) == 49 and {r["key"] for r in rows} == expected.keys(),
            "Control coverage " + variant)
    if variant != "H9b":
        for row in rows:
            verify(row, expected[row["key"]])
        return None
    # H9b (cdf504a) predates the determinism fix and Judge fe7505 -> e1d88c.
    # Enforce geometry/input/pose coverage strictly and record scoring/delta drift.
    delta_diffs, pose_diffs = [], []
    for row in rows:
        ref = expected[row["key"]]
        for k in ("key", "mesh_hash", "zap_state"):
            require(row[k] == ref[k], f"{ref['shape']} failed {k} parity")
        require([p["pose_key"] for p in row["per_pose"]] ==
                [p["pose_key"] for p in ref["per_pose"]],
                f"{ref['shape']} failed pose_key parity")
        if row["delta_hash"] != ref["delta_hash"]:
            delta_diffs.append(dict(key=row["key"], shape=ref["shape"],
                                    archive=ref["delta_hash"], fresh=row["delta_hash"]))
        for cur_p, ref_p in zip(row["per_pose"], ref["per_pose"]):
            # The archived Fast schema predates float_n and grow.
            chg = {k: [ref_p[k], cur_p[k]] for k in ref_p
                   if k in cur_p and cur_p[k] != ref_p[k]}
            miss = sorted(ref_p.keys() - cur_p.keys())
            extra = sorted(cur_p.keys() - ref_p.keys() - {"float_n", "grow"})
            if chg or miss or extra:
                pose_diffs.append(dict(key=row["key"], shape=ref["shape"],
                                       pose_key=ref_p["pose_key"],
                                       chg=chg, miss=miss, extra=extra))
    drift = dict(archive=ARCHIVES[variant], delta_hash_diffs=delta_diffs, per_pose_diffs=pose_diffs)
    print(f"H9b archive drift vs {ARCHIVES[variant]}: "
          f"delta={len(delta_diffs)} per_pose={len(pose_diffs)}", flush=True)
    return drift


def verify_blocks(b, items, rows, screen):
    """Include unscored OSD blocks, absent writes and original sparse index ordering."""
    from tools.ws5_p0 import blocks
    by_osp = {(item["mod_name"], item["rel_osp"].replace("\\", "/")): item for item in items}
    for row in rows:
        key = row["key"]
        folder = screen.paths(key)
        data = blocks(b, by_osp[row["mod"], row["osp"]], row)
        path = folder/"c4b_blocks.json"
        if screen.current == "C4b":
            save(path, sorted([*k, v] for k, v in data.items()))
        elif key in screen.completed:
            control = {(s, f, block): h for s, f, block, h in read(path)}
            permitted = set(screen.trials[key]["sliders"]) | set(screen.trials[key].get("retained_authored", []))
            require(data.keys() == control.keys(), "OSD ownership changed " + key)
            require(all(data[k] == control[k] for k in data if k[0] not in permitted),
                    "Protected OSD bytes changed " + key)
            screen.trials[key]["protected_blocks_verified"] = True


def run_l7_worker(out):
    import Bench as b
    import ws5_strap_check as strap
    pack = b.load_test_pack()
    entries = b.normalize_test_entries(pack)
    panel = strap.guards(b, b.Converter.resolve_stress_poses(b.Config.STRESS_PRESETS))
    bases = b._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
    screen = Screen(b, out, panel)
    screen.current = "L7"
    if (out/"control_rechecks.json").exists():
        merge_rechecks(screen.rechecks, read(out/"control_rechecks.json"))
    c4b_rows = read(out/"C4b"/"scorecard.json")["records"]
    screen.targets = {(r["sliderset"], r["shape"]): r["key"] for r in c4b_rows}
    require(len(screen.targets) == 49, "Control target index")
    def record_peak():
        m = memory_sample()
        samples = screen.samples
        samples["max_live"] = max(samples.get("max_live", 0), m["rss"])
        # The frozen loop samples once per surface, then once per round.
        samples.setdefault("surface_then_round_rss", []).append(m["rss"])
        return m["peak_wset"]

    with patch.object(stage.qp, "peak", record_peak):
        items = screen.run_l7(entries)
    rows, fp = screen.fast(items, pack)
    (out/"L7").mkdir(exist_ok=True)
    save(out/"L7"/"scorecard.json", dict(records=rows, fingerprint=fp, extra=dict(mode="fast")))
    require(len(rows) == 49, "L7 coverage")
    verify_blocks(b, items, rows, screen)
    sweep_rows, fps = [], []
    for item in items:
        gc.collect()
        batch, batch_fp = b.score_sweep_list([item], pack, bases, step=.1, zaps_mode="active")
        sweep_rows.extend(batch)
        fps.append(batch_fp)
    require(len(sweep_rows) == 49 and
            {r["key"] for r in sweep_rows} == {r["key"] for r in rows}
            and all(len(r["per_pose"]) == 22 for r in sweep_rows), "Sweep coverage")
    save(out/"L7"/"sweep.json", dict(records=sweep_rows, fingerprints=fps))
    save(out/"L7_state.json", dict(
        trials=screen.trials, verified=sorted(screen.verified),
        skipped=screen.skipped, failures=screen.failures, rechecks=screen.rechecks,
        peak_bytes=peak(), fingerprint=fp))


def merge_rechecks(base, extra):
    for key, poses in extra.items():
        dst_poses = base.setdefault(key, {})
        for pk, variants in poses.items():
            dst_poses.setdefault(pk, {}).update(variants)


def screen_all(screen, pack, entries, log, reuse_controls=None):
    b, out = screen.b, screen.out
    bases = b._resolve_sweep_bases("BustierXL,PlusOnBaphomet")
    cards, sweeps, fingerprints, h9b_drift = {}, {}, {}, None
    worker_peaks = {}
    if reuse_controls is not None:
        src = Path(reuse_controls)
        require(src.is_dir(), "Missing reuse controls directory")
        prev = read(src/"screening.json")
        h9b_drift = prev.get("h9b_archive_drift")
        merge_rechecks(screen.rechecks, prev.get("rechecks", {}))
        for var in ("H9b", "C4b"):
            (out/var).mkdir(exist_ok=True)
            card = read(src/var/"scorecard.json")
            sw = read(src/var/"sweep.json")
            save(out/var/"scorecard.json", card)
            save(out/var/"sweep.json", sw)
            cards[var], fingerprints[var], sweeps[var] = card["records"], card["fingerprint"], sw["records"]
            if var == "C4b":
                check_control(cards[var], "C4b")
        shutil.copytree(src/"shapes", out/"shapes", dirs_exist_ok=True)
        for pdir in (out/"shapes").iterdir():
            for stale in ("trial.json", "expected.json", "confirmed.npz", "L7_*.npz", "pre_*.npz", "pre_poses.npy"):
                for f in pdir.glob(stale):
                    f.unlink()
        h9b_peak_file = src/"H9b_source"/"peak.txt"
        if h9b_peak_file.exists():
            worker_peaks["H9b"] = max(map(int, h9b_peak_file.read_text().split()))
        screen.targets = {(r["sliderset"], r["shape"]): r["key"] for r in cards["C4b"]}
        require(len(screen.targets) == 49, "Reused C4b target index")
        print("Reused H9b and C4b controls from", src, flush=True)
    else:
        historical_engine(out/"H9b_source")
        for variant in ("H9b", "C4b"):
            screen.current = variant
            items = convert(b, out, entries, variant)
            rows, fp = screen.fast(items, pack)
            cards[variant], fingerprints[variant] = rows, fp
            save(out/variant/"scorecard.json", dict(records=rows, fingerprint=fp, extra=dict(mode="fast")))
            drift = check_control(rows, variant)
            if variant == "H9b":
                h9b_drift = drift
            else:
                verify_blocks(b, items, rows, screen)
            sweeps[variant] = []
            fps = []
            for item in items:
                gc.collect()
                batch, batch_fp = b.score_sweep_list([item], pack, bases, step=.1, zaps_mode="active")
                sweeps[variant].extend(batch)
                fps.append(batch_fp)
            require(len(sweeps[variant]) == 49 and
                    {r["key"] for r in sweeps[variant]} == {r["key"] for r in rows}
                    and all(len(r["per_pose"]) == 22 for r in sweeps[variant]), "Sweep coverage")
            save(out/variant/"sweep.json", dict(records=sweeps[variant], fingerprints=fps))
            gc.collect()
        worker_peaks["H9b"] = max(map(int, (out/"H9b_source"/"peak.txt").read_text().split()))
        worker_peaks["C4b"] = peak()

    # Isolate L7 in a fresh worker process so its peak_wset is measured independently.
    save(out/"control_rechecks.json", screen.rechecks)
    log.flush()
    subprocess.run([sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()),
                    "--l7", "--worker-l7", str(out)],
                   cwd=ROOT, check=True, stdout=sys.stdout, stderr=subprocess.STDOUT)
    l7_state = read(out/"L7_state.json")
    cards["L7"] = read(out/"L7"/"scorecard.json")["records"]
    fingerprints["L7"] = l7_state["fingerprint"]
    sweeps["L7"] = read(out/"L7"/"sweep.json")["records"]
    screen.trials.update(l7_state["trials"])
    screen.verified.update(l7_state["verified"])
    screen.skipped.extend(l7_state["skipped"])
    screen.failures.extend(l7_state["failures"])
    merge_rechecks(screen.rechecks, l7_state["rechecks"])
    worker_peaks["L7"] = l7_state["peak_bytes"]

    for name in ("H9b", "C4b"):
        require(fingerprints[name]["hash"] == fingerprints["L7"]["hash"], "Fast fingerprint mismatch")
    comparisons = {control: {mode: compare(b, pack, results[control], results["L7"])
                              for mode, results in (("fast", cards), ("sweep", sweeps))}
                   for control in ("H9b", "C4b")}
    save(out/"comparisons.json", comparisons)
    regressions = {control: {mode: [k for k, r in rows.items() if r["is_regression"]]
                             for mode, rows in modes.items()} for control, modes in comparisons.items()}
    log.flush()
    with (out/"conversion.log").open(encoding="utf8") as f:
        messages = [line.strip() for line in f if "active-set clear fallback:" in line]
    for line in messages:
        screen.event(dict(fallback=True, converter=line))
    l7_rss = worker_peaks["L7"]
    rss = max(peak(), *worker_peaks.values())
    trials = screen.trials
    missing = sorted(set(screen.targets.values()) - screen.verified)
    gates = dict(peak_bytes=rss, l7_peak_bytes=l7_rss, worker_peak_bytes=worker_peaks,
                 rss_soft_ok=l7_rss < LIMIT, fallbacks=len(screen.failures),
                 verified=len(screen.verified),
                 solver_failed=sum(t["solver_failed"] for t in trials.values()),
                 new_confirmed_vs_pre=sum(t["new_confirmed_vs_pre"] for t in trials.values()))
    passed = technical_pass(gates, missing)
    return dict(gates=gates, technical_pass=passed, missing=missing, regressions=regressions,
                upstream_larger=[k for k,t in trials.items() if t["displacement"]["overall"]["upstream_larger"]],
                fingerprints=fingerprints, h9b_archive_drift=h9b_drift, owner_review_required=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--l7", action="store_true", required=True, help="run isolated Path B screen")
    parser.add_argument("--worker-l7", help=argparse.SUPPRESS)
    parser.add_argument("--review", action="store_true",
                        help="After verified geometry, render B2 and run the two isolated B3 comparisons")
    parser.add_argument("--reuse-controls", help="reuse H9b/C4b outputs from an earlier ws5_path_b_* run dir")
    args = parser.parse_args()
    if args.worker_l7:
        run_l7_worker(Path(args.worker_l7))
        return
    import Bench as b
    import ws5_strap_check as strap
    require(b.Metrics.JUDGE_VERSION == "1.4" and b.Config.ENABLE_ACTIVE_SET_CLEAR
            and b.Config.ACTIVE_SET_TRIAL == "C4b" and b.Config.ACTIVE_SET_CLEAR_MAX_ROUNDS == 2,
            "Expected Judge 1.4 and C4b")
    pack = b.load_test_pack()
    entries = b.normalize_test_entries(pack)
    panel = strap.guards(b, b.Converter.resolve_stress_poses(b.Config.STRESS_PRESETS))
    run_id, folder = b._create_unique_run_dir(prefix="ws5_path_b_")
    out = Path(folder)
    print("Path B results", out, flush=True)
    (out/"shapes").mkdir()
    screen = Screen(b, out, panel)
    start = time.perf_counter()
    report = dict(technical_pass=False, panel=panel, controls=ARCHIVES, h9b_commit=H9B,
                  trials=screen.trials, outside_panel=screen.skipped, fallbacks=screen.failures,
                  rechecks=screen.rechecks, reused_controls=args.reuse_controls)
    try:
        with (out/"conversion.log").open("w", encoding="utf8") as log, \
                contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            report.update(screen_all(screen, pack, entries, log, reuse_controls=args.reuse_controls))
    except Exception as exc:
        report["error"] = repr(exc)
        raise
    finally:
        report["seconds"] = time.perf_counter() - start
        save(out/"screening.json", report)
    fp = report["fingerprints"]
    b.Report.append_experiment(str(ROOT/".dv_bench"/"experiments.jsonl"), run_id,
        "Frozen L7 generalizes beyond cached B1", "Opt-in Stage 5, 49 shapes, both WW ramps",
        fp["C4b"], fp["L7"], report["gates"], "review" if report["technical_pass"] else "failed",
        task="WS5 Path B", notes="See screening.json for both controls and visual rechecks")
    print(report["gates"], flush=True)
    if args.review and report["gates"]["verified"] == 49 and not report["fallbacks"]:
        # Separate processes keep rendering and upstream diagnostics out of B1 RSS.
        # A failed RSS gate still fails this command after the diagnostics finish.
        for script in ("ws5_path_b_views.py", "ws5_path_b_ab.py"):
            subprocess.run([sys.executable, "-B", "-X", "utf8", str(ROOT/"tools"/script),
                            str(out)], cwd=ROOT, check=True)
    require(report["technical_pass"], "Path B failed technical gates. See screening.json")
    print("Technical gates passed. Owner visual review required. No promotion.")


if __name__ == "__main__":
    main()
