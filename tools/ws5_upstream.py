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
                self.current=(fields,copy.deepcopy(sg),sg.verts)
            elif self.current[0] is not fields:
                raise ValueError("Unconsumed pre-stress binding")
            return self.rounds(engine,sg,fields,editable,stress,ver,seen)
        with patch.object(self.converter,"run_stress_rounds",new=wrapped):
            yield

    def consume(self,sg,*,include_source=False):
        state=self.current
        self.current=None
        if state is None or not np.array_equal(state[1].verts,sg.verts) or not np.array_equal(state[1].tris,sg.tris):
            raise ValueError("Missing or mismatched pre-stress binding")
        return (state[1],state[2]) if include_source else state[1]


def replay_clearance(converter, state, stack, solve):
    """Replay only the Stage 5 boundary from a freshly decoded P0 bundle."""
    from types import SimpleNamespace
    from scipy.spatial import cKDTree
    ref = SimpleNamespace(**state["reference"])
    ref.base_tree = cKDTree(ref.base_verts)
    ref.base_tri_tree = cKDTree(ref.base_tri_centers, balanced_tree=False)
    engine = converter.MorphConformEngine(ref, **state["options"])
    return solve(engine, converter.ShapeGeom(**state["sg"]), state["fields"],
                 state["editable"], state["stress"], stack, surf_cache={},
                 trial=state["trial"], max_rounds=state["rounds"])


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


def first_calibration(converter,engine,sg,fields,editable,stress):
    """Replay only the first normal stress calibration from the captured state."""
    local = converter.MorphConformEngine(engine.ref,margin=engine.margin,
                         single_margin=engine.single_margin,
                         normal_threshold=engine.normal_threshold)
    sg = copy.deepcopy(sg)
    out = {s:d.copy() for s,d in fields.items()}
    p = stress[0]
    local.calibrate_stacked_stress_pose(
        sg.verts,sg.normals,sg.tris,sg.topo,sg.binding,out,
        p["name"],p["weights"],sorted(p["targets"]&editable),
        min_weight=p.get("min_weight",converter.STRESS_TARGET_MIN_WEIGHT))
    return p["name"],out


def require_parity(control,legacy):
    if control.keys()!=legacy.keys():
        raise ValueError("Upstream replay slider set differs from observed H9b")
    different = [s for s in legacy if not np.array_equal(control[s],legacy[s])]
    if different:
        error = max(float(np.abs(control[s]-legacy[s]).max(initial=0.)) for s in different)
        raise ValueError("Upstream replay parity failed for %d sliders (max abs %.8g): %s"%
                         (len(different),error,", ".join(different[:5])))


def first_bustier_push_trial(converter, engine, sg, fields, editable, stress, adjust):
    """Shadow replay with one adjustment to the first BustierXL residual."""
    original_rounds = converter.run_stress_rounds
    first_call = True
    applied = False

    def rounds(local, *round_args):
        calibrate = local.calibrate_stacked_stress_pose

        def calibrate_once(*args, **kwargs):
            nonlocal first_call, applied
            if not first_call:
                return calibrate(*args, **kwargs)
            first_call = False
            if args[6] != "BustierXL":
                raise ValueError("Expected BustierXL as the first calibration")
            push = local._compute_pushout_vector

            def adjust_push(*push_args, **push_kwargs):
                nonlocal applied
                vector, moved = push(*push_args, **push_kwargs)
                if not applied and push_kwargs.get("num_iters") == 4 and push_kwargs.get("smooth_outliers"):
                    applied = True
                    return adjust(local, vector, *push_args), moved
                return vector, moved

            with patch.object(local, "_compute_pushout_vector", new=adjust_push):
                return calibrate(*args, **kwargs)

        with patch.object(local, "calibrate_stacked_stress_pose", new=calibrate_once):
            return original_rounds(local, *round_args)

    result = replay(converter, engine, sg, fields, editable, stress, rounds=rounds)
    if not applied:
        raise ValueError("First BustierXL residual was not observed")
    return result


def half_first_bustier_push(converter, engine, sg, fields, editable, stress):
    return first_bustier_push_trial(
        converter, engine, sg, fields, editable, stress, lambda _, vector, *args: vector * 0.5,
    )


def evaluate(engine,sg,legacy,candidate,schedule,scoring,metrics,stack,judge,*,candidate_label="full_training",measures_to_score=MEASURES):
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
    totals={k:{m:0 for m in measures_to_score} for k in ("h9b",candidate_label)}
    regressions={m:[] for m in measures_to_score}
    raw_totals=dict(new_raw_vertex_confirmed=0,tucked_vertex_depth_worsened=0)
    poses,ends={},{}
    for p in schedule:
        name,w=p["pose_key"],p["weights"]
        body=ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts)
        surface=metrics.prepare_body_surface(body,ref.base_tri_arr)
        info={}
        raw={}
        for label,fields in (("h9b",legacy),(candidate_label,candidate)):
            posed=sg.verts+stack(fields,w,sg.verts)
            measures=judge(sg,posed,surface,rest,oracle,scoring,name)
            info[label]={m:measures[m] for m in measures_to_score}
            for m in measures_to_score:
                totals[label][m]+=measures[m]
            q=metrics.query_signed_distance(posed,surface,eps=eps)
            raw[label]=q
            info[label]["center_raw_hits"]=int((center&q["confirmed"]).sum())
            extra=np.maximum(0.,np.minimum(oracle["rest_signed"],0.)-q["signed_dist"])
            info[label]["center_max_added_depth"]=float(extra[center&q["confirmed"]].max(initial=0.))
            if len(edges):
                growth=np.linalg.norm(posed[a[edges]]-posed[b[edges]],axis=1)-lengths[edges]
                info[label]["center_max_edge_growth"]=float(growth.max(initial=0.))
        for m in measures_to_score:
            if info[candidate_label][m]>info["h9b"][m]+1e-6:
                regressions[m].append(name)
        old,new=raw["h9b"],raw[candidate_label]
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
                h9b_totals=totals["h9b"],candidate_totals=totals[candidate_label],
                judge_regressions=regressions,raw_vertex_audit=raw_totals,
                individual_slider_geometry_regressions=sliders,
                individual_slider_clearance="not_tested",dense_sample_protections="not_tested",
                endpoint_results=ends,poses=poses,accepted=False)



def endpoint_projection(weights, desired, group, caps, guard_weights, midline):
    """Joint least-norm endpoint fit with exact zero base increments.

    Common scalar attenuation per seam/tube group enforces every cap and
    midline interval without breaking base cancellation or group coupling.
    Desired has rows [base A, base B, endpoint A, endpoint B].
    """
    weights=np.asarray(weights,dtype=float)
    desired=np.asarray(desired,dtype=float)
    group=np.asarray(group,dtype=int)
    caps=np.asarray(caps,dtype=float)
    n=len(group)
    if desired.shape!=(4,n,3) or weights.shape[0]!=4 or np.any(desired[:2]):
        raise ValueError("Expected two zero base targets and two endpoint increments")
    sv=np.linalg.svd(weights,compute_uv=False)
    rank=int(np.linalg.matrix_rank(weights)) if weights.shape[1] else 0
    if rank!=4:
        return None,dict(status="rank_deficient",rank=rank,singular_values=sv.tolist())
    x=np.einsum("sk,kvc->svc",np.linalg.pinv(weights),desired)
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite endpoint fit")
    # Average shared corrections before applying common group caps.
    root_sum=np.zeros_like(x)
    for s in range(len(x)):
        np.add.at(root_sum[s],group,x[s])
    counts=np.bincount(group,minlength=n)
    x=root_sum[:,group,:]/counts[group][None,:,None]
    maxima=np.linalg.norm(x,axis=2).max(axis=0)
    alpha=np.minimum(1.,caps/np.maximum(maxima,1e-30))
    alpha[caps<=0]=0.
    def interval_limit(dx,lo,hi):
        if np.any(lo>1e-10) or np.any(hi< -1e-10):
            raise ValueError("Anchor not in midline interval")
        limit=np.ones_like(dx)
        over=dx>hi
        under=dx<lo
        limit[over]=hi[over]/dx[over]
        limit[under]=lo[under]/dx[under]
        return np.clip(limit,0.,1.).min(axis=0)
    alpha=np.minimum(alpha,interval_limit(x[:,:,0],*midline["slider"]))
    pose_dx=guard_weights@x[:,:,0]
    alpha=np.minimum(alpha,interval_limit(pose_dx,*midline["pose"]))
    root_alpha=np.ones(n)
    np.minimum.at(root_alpha,group,alpha)
    x*=root_alpha[group][None,:,None]
    got=np.einsum("ks,svc->kvc",weights,x)
    base_error=float(np.abs(got[:2]).max(initial=0.))
    max_cap=float(np.maximum(np.linalg.norm(x,axis=2)-caps[None,:],0.).max(initial=0.))
    if base_error>1e-7 or max_cap>1e-7:
        raise ValueError("Endpoint correction violates base or vector cap")
    for value,(lo,hi) in ((x[:,:,0],midline["slider"]),(guard_weights@x[:,:,0],midline["pose"])):
        if np.any(value<lo-1e-7) or np.any(value>hi+1e-7):
            raise ValueError("Endpoint correction violates midline")
    return x,dict(status="projected",rank=rank,singular_values=sv.tolist(),
        base_linear_max_abs=base_error,max_cap_violation=max_cap,
        moved_vertices=int(np.any(x!=0.,axis=(0,2)).sum()),
        max_slider_increment=float(np.linalg.norm(x,axis=2).max(initial=0.)),
        endpoint_fit=[dict(target_norm=float(np.linalg.norm(d)),
                actual_norm=float(np.linalg.norm(g)),residual_norm=float(np.linalg.norm(d-g)),
                relative_error=float(np.linalg.norm(d-g)/max(np.linalg.norm(d),1e-12)))
            for d,g in zip(desired[2:],got[2:])])

