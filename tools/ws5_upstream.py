"""Shadow replay of the existing stress pipeline at alternate training weights."""
import copy
from contextlib import contextmanager
from unittest.mock import patch
import numpy as np

FULL_POSES = {"WinterOnBustier":"BustierXL@1", "PlusOnBaphomet":"PlusOnBaphomet@1"}
MEASURES = ("pen_confirmed","pen_tris","body_poke","pen_max","spike_verts",
            "fold_tris","crush","smear","stretch_edges","worst_edge_stretch","mid_cross")
GEOMETRY = ("spike_verts","fold_tris","crush","smear","stretch_edges","worst_edge_stretch")


def full_training(stress,sweep):
    """Replace only the two training weight dictionaries, keeping target sets/order."""
    ends = {p["pose_key"]:p["weights"] for p in sweep}
    alternative, audit = [], {}
    for p in stress:
        new = copy.deepcopy(p)
        name = p["name"]
        if name in FULL_POSES:
            w = ends[FULL_POSES[name]]
            old = p["weights"]
            new["weights"] = dict(w)
            changed = set(old)|set(w)
            audit[name] = dict(endpoint=FULL_POSES[name],changed_weights=sum(
                abs(float(old.get(s,0))-float(w.get(s,0)))>1e-6 for s in changed),
                targets=len(p["targets"]))
        alternative.append(new)
    if set(audit)!=set(FULL_POSES) or not all(x["changed_weights"] for x in audit.values()):
        raise ValueError("Missing or unchanged full stress training poses")
    return alternative,audit


class PreStressCapture:
    """Capture exact pre-stress binding state in the normal serial conversion."""
    def __init__(self,converter):
        self.converter=converter
        self.rounds=converter.run_stress_rounds
        self.current=None

    @contextmanager
    def installed(self):
        def wrapped(engine,sg,fields,editable,stress,ver,seen):
            if self.current is None:
                self.current=(fields,copy.deepcopy(sg))
            elif self.current[0] is not fields:
                raise ValueError("Unconsumed pre-stress binding")
            return self.rounds(engine,sg,fields,editable,stress,ver,seen)
        with patch.object(self.converter,"run_stress_rounds",new=wrapped):
            yield

    def consume(self,sg):
        state=self.current
        self.current=None
        if state is None or not np.array_equal(state[1].verts,sg.verts) or not np.array_equal(state[1].tris,sg.tris):
            raise ValueError("Missing or mismatched pre-stress binding")
        return state[1]


def replay(converter, engine, sg, fields, editable, stress, *, rounds=None):
    """Reproduce Converter's stress-round/pose-limiter/recalibration orchestration.

    Create independent engine caches and shape bindings. Caller must first verify
    bitwise equality of the normal training replay with the observed H9b fields.
    """
    local = converter.MorphConformEngine(engine.ref,margin=engine.margin,
                         single_margin=engine.single_margin,
                         normal_threshold=engine.normal_threshold)
    sg = copy.deepcopy(sg)
    out = {s:d.copy() for s,d in fields.items()}
    ver,seen = {},{}
    coarse = converter.ENABLE_COARSE_STRETCH_FIX
    ratio = converter.STRETCH_LIMIT_RATIO
    if coarse and ratio>0:
        pose_ratio = min(2.6,max(2.,1.5*ratio))
        kwargs = dict(iters=16,min_len=4.5,min_dev=2.5,max_edge_add=6.)
    else:
        pose_ratio = max(4.5,2.5*ratio) if ratio>0 else 0.
        kwargs = {}
    rounds = rounds or converter.run_stress_rounds
    rounds(local,sg,out,editable,stress,ver,seen)
    if pose_ratio>0 and sg.topo is not None:
        touched = set()
        for p in stress:
            mods = converter.limit_pose_stretch(sg.verts,sg.topo,out,editable,
                p["weights"],pose_ratio,binding=sg.binding,
                target_sliders=None if coarse else p["targets"],**kwargs)
            for s in mods:
                ver[s] = ver.get(s,0)+1
                touched.add(s)
        if touched:
            rounds(local,sg,out,editable,stress,ver,seen)
    return out


def require_parity(control,legacy):
    if control.keys()!=legacy.keys():
        raise ValueError("Upstream replay slider set differs from observed H9b")
    different = [s for s in legacy if not np.array_equal(control[s],legacy[s])]
    if different:
        error = max(float(np.abs(control[s]-legacy[s]).max(initial=0.)) for s in different)
        raise ValueError("Upstream replay parity failed for %d sliders (max abs %.8g): %s"%
                         (len(different),error,", ".join(different[:5])))


def evaluate(engine,sg,legacy,candidate,schedule,scoring,metrics,stack,judge):
    """Independent all-pose diagnostics; deliberately no production acceptance."""
    ref=engine.ref
    rest=metrics.prepare_body_surface(ref.base_verts,ref.base_tri_arr,ref.base_normals)
    oracle=metrics.build_rest_oracle(sg.verts,sg.tris,rest,
        eps_rest=float(scoring.get("eps_rest",metrics.DEFAULT_EPS_REST)))
    eps=float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS))
    v=np.asarray(sg.verts,dtype=float)
    a,b=metrics.unique_edges(sg.tris)
    lengths=np.linalg.norm(v[a]-v[b],axis=1)
    center=np.abs(v[:,0])<=4.5
    edges=np.flatnonzero((center[a]|center[b])&(lengths>1e-6))
    tucked=oracle["rest_signed"]<-.05
    totals={k:{m:0 for m in MEASURES} for k in ("h9b","full_training")}
    regressions={m:[] for m in MEASURES}
    raw_totals=dict(new_raw_vertex_confirmed=0,tucked_vertex_depth_worsened=0)
    poses,ends={},{}
    for p in schedule:
        name,w=p["pose_key"],p["weights"]
        body=ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts)
        surface=metrics.prepare_body_surface(body,ref.base_tri_arr)
        info={}
        raw={}
        for label,fields in (("h9b",legacy),("full_training",candidate)):
            posed=sg.verts+stack(fields,w,sg.verts)
            measures=judge(sg,posed,surface,rest,oracle,scoring,name)
            info[label]={m:measures[m] for m in MEASURES}
            for m in MEASURES:
                totals[label][m]+=measures[m]
            q=metrics.query_signed_distance(posed,surface,eps=eps)
            raw[label]=q
            info[label]["center_raw_hits"]=int((center&q["confirmed"]).sum())
            extra=np.maximum(0.,np.minimum(oracle["rest_signed"],0.)-q["signed_dist"])
            info[label]["center_max_added_depth"]=float(extra[center&q["confirmed"]].max(initial=0.))
            if len(edges):
                growth=np.linalg.norm(posed[a[edges]]-posed[b[edges]],axis=1)-lengths[edges]
                info[label]["center_max_edge_growth"]=float(growth.max(initial=0.))
        for m in MEASURES:
            if info["full_training"][m]>info["h9b"][m]+1e-6:
                regressions[m].append(name)
        old,new=raw["h9b"],raw["full_training"]
        audit=dict(new_raw_vertex_confirmed=int((new["confirmed"]&~old["confirmed"]).sum()),
                  tucked_vertex_depth_worsened=int((tucked & (new["signed_dist"]<old["signed_dist"]-1e-5)).sum()))
        for k,n in audit.items():
            raw_totals[k]+=n
        info["vertex_audit"]=audit
        poses[name]=info
        if name.endswith("@1"):
            ends[name]=info
    sliders={}
    for name in legacy:
        if np.array_equal(legacy[name],candidate[name]):
            continue
        old=metrics.compute_distortion(sg.verts,sg.verts+legacy[name],sg.tris)
        new=metrics.compute_distortion(sg.verts,sg.verts+candidate[name],sg.tris)
        bad=[k for k in GEOMETRY if new[k]>old[k]+1e-6]
        if bad:
            sliders[name]=bad
    return dict(reason="upstream_shadow_only",selected="h9b",replay_parity=True,
                h9b_totals=totals["h9b"],candidate_totals=totals["full_training"],
                judge_regressions=regressions,raw_vertex_audit=raw_totals,
                individual_slider_geometry_regressions=sliders,
                individual_slider_clearance="not_tested",dense_sample_protections="not_tested",
                endpoint_results=ends,poses=poses,accepted=False)
