"""Read-only visual mismatch diagnostic. No solver or judge changes."""
import numpy as np


def vertex_audit(q, oracle, hit_z, eps, overhang_dz):
    """Disjoint raw confirmed categories; oracle then overhang."""
    confirmed = q["confirmed"]
    rest_ok = oracle["vert_ok"]
    overhang = np.abs(hit_z-oracle["rest_body_z"])>overhang_dz
    categories = {"rest_excluded":confirmed & ~rest_ok,
                  "overhang_excluded":confirmed & rest_ok & overhang,
                  "eligible":confirmed & rest_ok & ~overhang}
    out = {"raw_confirmed":int(confirmed.sum()),"raw_suspect":int(q["suspect"].sum()),
           "signed_below_eps":int((q["signed_dist"]<-eps).sum())}
    out.update({k:int(v.sum()) for k,v in categories.items()})
    out["worst_raw_depth"] = float(np.maximum(-q["signed_dist"],0.).max(initial=0.))
    out["worst_excluded_ids"] = np.flatnonzero(
        categories["rest_excluded"] | categories["overhang_excluded"])[
        np.argsort(q["signed_dist"][categories["rest_excluded"] | categories["overhang_excluded"]],kind="stable")[:12]].tolist()
    return out


def shape_audit(sg, legacy, schedule, rest, surfaces, scoring, metrics, stack, judge):
    verts,tris = sg.verts,sg.tris
    eps = float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS))
    dz = float(scoring.get("overhang_dz",metrics.DEFAULT_OVERHANG_DZ))
    oracle = metrics.build_rest_oracle(verts,tris,rest,
        eps_rest=float(scoring.get("eps_rest",metrics.DEFAULT_EPS_REST)))
    all_rows = dict(oracle)
    for k in ("vert_ok","edge_ok","tri_ok"):
        all_rows[k] = np.ones_like(oracle[k],dtype=bool)
    all_rows["rest_body_poke"] = np.zeros_like(oracle["rest_body_poke"],dtype=bool)
    no_overhang = dict(scoring,exclude_overhang=False)
    subset = ("pen_confirmed","pen_tris","body_poke")
    result = dict(reason="visual_audit_only",vertices=len(verts),triangles=len(tris),
                  rest_excluded_vertices=int((~oracle["vert_ok"]).sum()),
                  rest_excluded_triangles=int((~oracle["tri_ok"]).sum()),
                  visual_audit={})
    upper = verts[:,2]>=np.median(verts[:,2])
    for pose in schedule:
        name=pose["pose_key"]
        surf=surfaces[name]
        move=stack(legacy,pose["weights"],verts)
        posed=verts+move
        q=metrics.query_signed_distance(posed,surf,eps=eps)
        raw=vertex_audit(q,oracle,rest.tri_centers[q["nearest_tri"],2],eps,dz)
        baseline=judge(sg,posed,surf,rest,oracle,scoring,name)
        over=judge(sg,posed,surf,rest,oracle,no_overhang,name)
        unfiltered=judge(sg,posed,surf,rest,all_rows,no_overhang,name)
        result["visual_audit"][name] = dict(judge=baseline,
            no_overhang={k:over[k] for k in subset},
            unfiltered={k:unfiltered[k] for k in subset},raw_vertices=raw,
            z_motion=dict(min=float(move[:,2].min()),max=float(move[:,2].max()),
                upper_median=float(np.median(move[upper,2])),
                lower_median=float(np.median(move[~upper,2])) if np.any(~upper) else None))
    return result


def extend_guard_schedule(sweep, stress, plus_only):
    """Retain every original pose; append exact owner-observed preset guards."""
    if len(sweep)!=22 or plus_only["pose_key"]!="PlusXLOnly@1":
        raise ValueError("Expected original 22 sweep poses and PlusXLOnly@1")
    chosen = {p["name"]:p for p in stress}
    extra = [dict(base=name+"Exact",t=1.,pose_key=name+"Exact@1",
                  weights=dict(chosen[name]["weights"]),diagnostic=True,visual_guard=True)
             for name in ("WinterOnBustier","PlusOnBaphomet")]
    extra.append(dict(plus_only,weights=dict(plus_only["weights"]),visual_guard=True))
    schedule = list(sweep)+extra
    if len({p["pose_key"] for p in schedule})!=25:
        raise ValueError("Duplicate visual guard pose key")
    return schedule


def guard_anchors(schedule):
    """Original eight anchors; add the three explicit visual-preset guards."""
    anchors = [float(p["t"]) in (0.,.5,.7,1.) or bool(p.get("visual_guard")) for p in schedule]
    extras = sum(bool(p.get("visual_guard")) for p in schedule)
    if (extras not in (0,3) or len(schedule)!=22+extras or sum(anchors)!=8+extras):
        raise ValueError("Unexpected adaptive guard schedule")
    return anchors



def panel_schedule(sweep, stress):
    """Keep configured stacks separate from the two actual sweep endpoints."""
    chosen = {p["name"]:p["weights"] for p in stress}
    result = [dict(pose_key=n+"Configured",weights=chosen[n])
              for n in ("WinterOnBustier","PlusOnBaphomet")]
    ends = {p["pose_key"]:p for p in sweep}
    return result+[ends["BustierXL@1"],ends["PlusOnBaphomet@1"]]


def panel_audit(sg, fields, legacy, schedule, rest, surfaces, scoring, metrics, stack):
    """Measure the same material points before and after stress calibration."""
    v = np.asarray(sg.verts,dtype=float)
    t = sg.tris
    eps = float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS))
    oracle = metrics.build_rest_oracle(v,t,rest,
        eps_rest=float(scoring.get("eps_rest",metrics.DEFAULT_EPS_REST)))
    a,b = metrics.unique_edges(t)
    lengths = np.linalg.norm(v[a]-v[b],axis=1)
    # Reference-space midline band is a diagnostic proxy, not a mesh label.
    band = np.abs(v[:,0]) <= 4.5
    edge_ids = np.flatnonzero((band[a] | band[b]) & (lengths>1e-6))
    rest_sd = oracle["rest_signed"]
    out = dict(reason="panel_audit_only",vertices=len(v),midline_vertices=int(band.sum()),
               midline_half_width=4.5,stages={})
    for p in schedule:
        w,key=p["weights"],p["pose_key"]
        stages=out["stages"][key]={}
        for label,deltas in (("pre_stress",fields),("h9b",legacy)):
            move=stack(deltas,w,sg.verts)
            posed=v+move
            q=metrics.query_signed_distance(posed,surfaces[key],eps=eps)
            sd=q["signed_dist"]
            extra=np.maximum(0.,np.minimum(rest_sd,0.)-sd)
            hit=q["confirmed"]
            focus=band & hit
            idx=np.flatnonzero(focus)
            worst=idx[np.argsort(-extra[idx],kind="stable")[:3]]
            record=stages[label]=dict(raw_hits=int(hit.sum()),center_hits=len(idx),
                center_rest_excluded=int((focus & ~oracle["vert_ok"]).sum()),
                center_deeper_than_rest=int((focus & (extra>eps)).sum()),
                max_added_depth=round(float(extra[focus].max(initial=0.)),4),
                worst_hits=[dict(id=int(i),rest_sd=round(float(rest_sd[i]),4),
                    posed_sd=round(float(sd[i]),4),rest_xyz=v[i].round(2).tolist()) for i in worst])
            if band.any():
                i=int(np.flatnonzero(band)[np.argmin(move[band,2])])
                contributions=sorted(((name,float(weight)*float(deltas[name][i,2]))
                    for name,weight in w.items() if name in deltas and weight),
                    key=lambda x:-abs(x[1]))
                record.update(lowest_dz=round(float(move[i,2]),4),lowest_dz_id=i,
                    lowest_dz_rest_xyz=v[i].round(2).tolist(),
                    dz_drivers=[[name,round(val,4)] for name,val in contributions[:4]])
            if len(edge_ids):
                diff=np.linalg.norm(posed[a[edge_ids]]-posed[b[edge_ids]],axis=1)-lengths[edge_ids]
                j=edge_ids[np.argmax(diff)]
                record.update(max_edge_growth=round(float(diff.max()),4),
                    edge=[int(a[j]),int(b[j])],p95_edge_growth=round(float(np.percentile(diff,95)),4))
    return out
