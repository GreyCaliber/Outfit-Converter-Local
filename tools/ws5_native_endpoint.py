"""P9b: full-endpoint native-context replay and protected minimal-change transfer.

Shadow only. The unconstrained replay explains achievable clearance; the
protected candidate preserves rest-tucked material, locks, group offsets,
base poses and per-slider caps before independent native-body re-evaluation.
"""
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import ws5_native_audit as native
import ws5_native_context as context
import ws5_upstream
from ws5_surface_audit import grid_for

COLUMNS=("h9b_native","full_native","protected_native","protected_half_native","full_reference","protected_reference")
FIT=("BustierXL@0","PlusOnBaphomet@0","BustierXL@1","PlusOnBaphomet@1")
BASE_DRIFT_LIMIT=2e-5


def dense_grid(verts,tris,positions,spacing=.75,budget=650000,*,edge_growth=0.):
    """One conservative material grid sized by longest edge over guard poses."""
    counts=np.full(len(tris),2,dtype=int)
    for v in positions:
        p=v[tris]
        longest=np.linalg.norm(p-np.roll(p,1,axis=1),axis=2).max(axis=1)
        counts=np.maximum(counts,np.ceil((longest+edge_growth)/spacing).astype(int))
    estimate=len(verts)+int(np.sum((counts+1)*(counts+2)//2+1))
    if counts.max(initial=0)>96 or estimate>budget:
        raise ValueError(f"Native endpoint protection grid exceeds budget ({estimate} rows)")
    ids=[np.repeat(np.arange(len(verts),dtype=np.int32)[:,None],3,axis=1)]
    bary=[np.tile([1.,0.,0.],(len(verts),1))]
    for k in np.unique(counts):
        faces=tris[counts==k]
        points=[(i/k,j/k,(k-i-j)/k) for i in range(k+1) for j in range(k-i+1)
                if max(i,j,k-i-j)<k]
        if k%3:
            points.append((1/3,)*3)
        ids.append(np.repeat(faces,len(points),axis=0))
        bary.append(np.tile(points,(len(faces),1)))
    return np.concatenate(ids),np.concatenate(bary)


def protect_support(verts,tris,positions,group,reference,body,metrics,budget):
    ids,bary=dense_grid(verts,tris,positions,budget=budget)
    p=np.einsum("ij,ijc->ic",bary,verts[ids])
    def tucked(ref):
        rest=metrics.prepare_body_surface(ref.base_verts,ref.base_tri_arr,ref.base_normals)
        return metrics.query_signed_distance(p,rest)["signed_dist"]<-.05
    r,n=tucked(reference),tucked(body)
    support=ids[r|n][bary[r|n]>0.]
    roots=np.zeros(len(verts),dtype=bool)
    roots[group[support]]=True
    return roots[group],dict(sample_rows=len(ids),reference_tucked_rows=int(r.sum()),
                            native_tucked_rows=int(n.sum()),frozen_vertices=int(roots[group].sum()))


def project_corrections(raw,W,desired,group,cap,edges,guard_w,midline,*,smooth_steps=2,factor=.30):
    """Retain replay null-space components, rather than fitting from zero.

    Exact four-pose targets before spatial projection: zero at both bases,
    desired raw endpoint displacements. Group sharing, smoothing and scalar
    attenuation use the same operations on all sliders/components, preserving
    base cancellation and locked supports.
    """
    raw=np.asarray(raw,dtype=float)
    W=np.asarray(W,dtype=float)
    n=len(group)
    if W.shape!=(4,len(raw)) or desired.shape!=(4,n,3) or np.any(desired[:2]):
        raise ValueError("Invalid base-preserving endpoint targets")
    rank=int(np.linalg.matrix_rank(W))
    singular=np.linalg.svd(W,compute_uv=False)
    if rank<4:
        return None,dict(status="rank_deficient",rank=rank,singular_values=singular.tolist())
    x=raw+np.einsum("sk,kvc->svc",np.linalg.pinv(W),desired-np.einsum("ks,svc->kvc",W,raw))
    if not np.isfinite(x).all():
        raise ValueError("Nonfinite endpoint coefficients")
    initial_fit=np.einsum("ks,svc->kvc",W,x)
    counts=np.bincount(group,minlength=n)
    roots=np.flatnonzero(counts)
    group_cap=np.full(n,np.inf)
    np.minimum.at(group_cap,group,cap)
    fixed=(group_cap<=0)
    g=np.zeros_like(x)
    for s in range(len(x)):
        np.add.at(g[s],group,x[s])
    g[:,roots]/=counts[roots][None,:,None]
    g[:,fixed]=0.
    # Smooth only in the shared group graph. Fixed groups stay zero.
    e=np.unique(np.sort(group[np.asarray(edges,dtype=int)],axis=1),axis=0)
    e=e[e[:,0]!=e[:,1]]
    a,b=e.T
    degree=np.bincount(a,minlength=n)+np.bincount(b,minlength=n)
    active=(degree>0)&~fixed
    for _ in range(smooth_steps):
        neighbor=np.zeros_like(g)
        for s in range(len(g)):
            np.add.at(neighbor[s],a,g[s,b])
            np.add.at(neighbor[s],b,g[s,a])
        g[:,active]=(1-factor)*g[:,active]+factor*neighbor[:,active]/degree[active][None,:,None]
        g[:,fixed]=0.
    x=g[:,group]
    pose_dx=guard_w@x[:,:,0]
    alpha=np.minimum(1.,cap/np.maximum(np.linalg.norm(x,axis=2).max(axis=0),1e-30))
    alpha[cap<=0]=0.
    def limit(value,lo,hi):
        if np.any(lo>1e-8) or np.any(hi< -1e-8):
            raise ValueError("Midline anchor outside its own interval")
        scale=np.ones_like(value)
        over=value>hi
        under=value<lo
        scale[over]=hi[over]/value[over]
        scale[under]=lo[under]/value[under]
        return np.clip(scale,0.,1.).min(axis=0)
    alpha=np.minimum(alpha,limit(x[:,:,0],*midline["slider"]))
    alpha=np.minimum(alpha,limit(pose_dx,*midline["pose"]))
    root_alpha=np.ones(n)
    np.minimum.at(root_alpha,group,alpha)
    x*=root_alpha[group][None,:,None]
    got=np.einsum("ks,svc->kvc",W,x)
    base_error=float(np.abs(got[:2]).max(initial=0))
    cap_error=float(np.maximum(np.linalg.norm(x,axis=2)-cap[None,:],0.).max(initial=0))
    if base_error>1e-7 or cap_error>1e-7 or np.any(x[:,cap<=0]):
        raise ValueError("Endpoint correction violates fixed support, base or cap")
    for value,(lo,hi) in ((x[:,:,0],midline["slider"]),(guard_w@x[:,:,0],midline["pose"])):
        if np.any(value<lo-1e-7) or np.any(value>hi+1e-7):
            raise ValueError("Endpoint correction violates midline")
    return x,dict(status="projected",rank=rank,singular_values=singular.tolist(),
        initial_fit_error=float(np.linalg.norm(initial_fit-desired)),
        base_max_error=base_error,max_cap_violation=cap_error,
        moved_vertices=int(np.any(x!=0.,axis=(0,2)).sum()),
        max_slider_increment=float(np.linalg.norm(x,axis=2).max(initial=0)),
        endpoint_fit=[dict(target_norm=float(np.linalg.norm(d)),
                           actual_norm=float(np.linalg.norm(v)),
                           residual_fraction=float(np.linalg.norm(d-v)/max(np.linalg.norm(d),1e-12)))
                      for d,v in zip(desired[2:],got[2:])])


def serialized_trial(disk,names,x,scale,xf,morph):
    candidate={s:d.copy() for s,d in disk.items()}
    for name,inc in zip(names,x):
        if not np.any(inc):
            continue
        value=(disk[name].astype(float)+scale*inc).astype(disk[name].dtype)
        idx,d=morph.sparse_osd_from_dense(morph.apply_xf_deltas(value,xf,invert=True))
        if not len(idx):
            raise ValueError("Protected replay would empty an existing field")
        candidate[name]=morph.apply_xf_deltas(morph.dense_delta_from_osd_block(len(value),idx,d),xf)
    return candidate


def repair_serialized_drift(disk,trial,names,x,scale,xf,morph,group,base_weights,verts):
    """P9b1: roll back whole coupled groups once, independently per scale."""
    stack=morph.stack_weighted_deltas
    drift=np.stack([np.linalg.norm(stack(trial,w,verts)-stack(disk,w,verts),axis=1)
                    for w in base_weights])
    offending=np.any(drift>BASE_DRIFT_LIMIT,axis=0)
    roots=np.unique(group[offending])
    revert=np.isin(group,roots)
    if roots.size:
        # Start from unquantized corrections, avoiding a second rounding on
        # retained groups. The caller checks the rebuilt fields as usual.
        retained=x.copy()
        retained[:,revert]=0.
        trial=serialized_trial(disk,names,retained,scale,xf,morph)
    return trial,dict(before_base_drift=drift.max(axis=1,initial=0).tolist(),
                      offending_vertices=int(offending.sum()),reverted_groups=int(roots.size),
                      reverted_vertices=int(revert.sum()))


def outcome(score):
    fields=("h9b_totals","candidate_totals","raw_vertex_audit","individual_slider_geometry_regressions")
    endpoints=("BustierXL@1","PlusOnBaphomet@1","WinterOnBustierExact@1","PlusOnBaphometExact@1")
    return dict(strict_shadow_pass=(not any(score["judge_regressions"].values()) and
                    not any(score["raw_vertex_audit"].values()) and
                    not score["individual_slider_geometry_regressions"]),
                regressions={k:len(v) for k,v in score["judge_regressions"].items()},
                endpoint_results={k:score["endpoint_results"][k] for k in endpoints if k in score["endpoint_results"]},
                **{k:score[k] for k in fields})


def visualize(cloth,ref,body,disk,raw,full,half,schedule,stack,directory,spacing=.20):
    tris=cloth["t_active"]
    front=cloth["v"][tris,1].mean(axis=1)>=-.5
    rows,labels,poses=[],[],{}
    for p in schedule:
        name,w=p["pose_key"],p["weights"]
        rb=(ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts),ref.base_tri_arr)
        nb=(body.base_verts+stack(body.body_eval_deltas,w,body.base_verts),body.base_tri_arr)
        positions=[cloth["v"]+stack(f,w,cloth["v"]) for f in (disk,raw,full,half,raw,full)]
        record={}
        for a in native.ANGLES:
            v=[native.project(q,a) for q in positions]
            grid=grid_for(v,spacing)
            row=[]
            view={}
            bodies=[nb,nb,nb,nb,rb,rb]
            prepared=native.prepare_panel_bodies(bodies,a,grid)
            for k,q,b in zip(COLUMNS,v,bodies):
                projected,buffer=prepared[id(b)]
                im,m=native.render(projected,(q,tris),grid,front,spacing,prepared_body=buffer)
                row.append(im)
                view[k]=m
            record[str(int(a))]=view
            rows.append(row)
            labels.append(f"{name} / elevation {a:g}")
        poses[name]=record
    path=Path(directory)/"native_endpoint_atlas.png"
    native.atlas(rows,path)
    return dict(atlas=str(path),columns=list(COLUMNS),rows=labels,poses=poses)


def run(converted,capture,bench,converter,morph,directory,metrics,judge,scoring,
        lock_masks,movement_groups,build_midline_model,row_budget,*,serialization_repair=False):
    cloth,parts,info=native.load_outfit(converted,capture,bench,converter,morph)
    sg,ref,engine=capture["sg"],capture["ref"],capture["engine"]
    if not np.array_equal(cloth["t"],sg.tris) or not np.allclose(cloth["v"],sg.verts,atol=1e-5,rtol=0):
        raise ValueError("Serialized target geometry differs from observer")
    if not parts or cloth["zap"].any():
        raise ValueError("Native body required; zapped garment not yet supported")
    body=context.native_ref(parts)
    observed,pre,editable=capture["legacy"],capture["fields"],capture["editable"]
    stress,guards=capture["stress"],capture["guards"]
    disk=cloth["fields"]
    completed,attribution=context.reconcile(pre,observed,disk,editable,stress+guards,sg.verts)
    result=dict(reason="native_endpoint_shadow_only",accepted=False,selected="h9b",
                replay_parity=True,native=info,attribution=attribution)
    if attribution["editable_parity_failures"]:
        result["reason"]="editable_serialization_mismatch"
        raw=full=half=disk
    else:
        alternative,training=ws5_upstream.full_training(stress,guards)
        replayed=ws5_upstream.replay(converter,engine,capture["pre_sg"],completed,
            editable,alternative,rounds=capture["rounds"])
        blocked=context.tier3_sliders(stress)
        raw,changes=context.materialize(replayed,completed,observed,disk,editable,blocked,cloth["xf"],morph)
        result.update(changes,training=training)
        # Include all active existing editable non-Tier3 fields; preserve raw
        # slider structure, only using inactive-in-replay fields for joint fit.
        peak=context.peak_weights(guards)
        names=sorted(s for s in set(disk)&set(editable)-blocked if peak.get(s,0.)>=.05)
        fit={p["pose_key"]:p for p in guards}
        W=np.array([[fit[k]["weights"].get(s,0.) for s in names] for k in FIT],dtype=float)
        desired=np.zeros((4,len(sg.verts),3),dtype=float)
        stack=morph.stack_weighted_deltas
        for i,k in enumerate(FIT[2:],2):
            w=fit[k]["weights"]
            desired[i]=(stack(raw,w,sg.verts)-stack(disk,w,sg.verts)).astype(float)
        if not names or np.linalg.matrix_rank(W)<4:
            result["projection"]=dict(status="rank_deficient",active=names)
            full=half=disk
        else:
            masks=lock_masks(engine,sg)
            group,cap,_=movement_groups(engine,sg,masks)
            positions=(sg.verts+stack(f,p["weights"],sg.verts) for f in (disk,raw) for p in guards)
            frozen,audit=protect_support(sg.verts,sg.tris,positions,group,ref,body,metrics,row_budget)
            cap=np.where(frozen,0.,cap)
            midline=build_midline_model(sg,masks["front_chest"],group,disk,names,guards)
            guard_w=np.array([[p["weights"].get(s,0.) for s in names] for p in guards],dtype=float)
            x,projection=project_corrections(np.stack([raw[s]-disk[s] for s in names]),W,desired,group,cap,
                np.column_stack(metrics.unique_edges(sg.tris)),guard_w,midline)
            projection.update(audit,active=names,movable_vertices=int((cap>0).sum()))
            result["projection"]=projection
            full=serialized_trial(disk,names,x,1.,cloth["xf"],morph)
            half=serialized_trial(disk,names,x,.5,cloth["xf"],morph)
            for label,trial,scale in (("full",full,1.),("half",half,.5)):
                if serialization_repair:
                    trial,repair=repair_serialized_drift(disk,trial,names,x,scale,cloth["xf"],morph,
                        group,[fit[k]["weights"] for k in FIT[:2]],sg.verts)
                    projection[label+"_serialization_repair"]=repair
                displacement=[]
                for k in FIT[:2]:
                    w=fit[k]["weights"]
                    displacement.append(float(np.linalg.norm(stack(trial,w,sg.verts)-stack(disk,w,sg.verts),axis=1).max(initial=0)))
                protected_error=max(float(np.linalg.norm(trial[s][cap<=0]-disk[s][cap<=0],axis=1).max(initial=0)) for s in names)
                projection[label+"_serialized_base_drift"]=displacement
                projection[label+"_serialized_fixed_error"]=protected_error
                actual=np.stack([(trial[s]-disk[s]).astype(float) for s in names])
                group_error=float(np.linalg.norm(actual-actual[:,group],axis=2).max(initial=0))
                cap_error=float(np.maximum(np.linalg.norm(actual,axis=2)-cap[None,:],0.).max(initial=0))
                crossing_error=0.
                for a,(lo,hi) in ((actual[:,:,0],midline["slider"]),(guard_w@actual[:,:,0],midline["pose"])):
                    crossing_error=max(crossing_error,float(np.maximum(np.maximum(a-hi,lo-a),0.).max(initial=0)))
                projection[label+"_serialized_group_error"]=group_error
                projection[label+"_serialized_cap_error"]=cap_error
                projection[label+"_serialized_midline_error"]=crossing_error
                valid=max(protected_error,group_error,cap_error,crossing_error)<=1e-5 and max(displacement)<=BASE_DRIFT_LIMIT
                if serialization_repair:
                    repair["after_base_drift"]=displacement
                    repair["retained_vertices"]=int(np.any(actual!=0.,axis=(0,2)).sum())
                projection[label+"_serialized_valid"]=valid
                if label=="full":
                    full=trial if valid else disk
                else:
                    half=trial if valid else disk
    result["visual_comparison"]=visualize(cloth,ref,body,disk,raw,full,half,
        capture["schedule"],morph.stack_weighted_deltas,directory)
    if raw is not disk:
        result["native_judge"]={}
        result["poses"]={}
        for name,trial in (("raw_full",raw),("protected",full),("protected_half",half)):
            if trial is disk:
                continue
            score=ws5_upstream.evaluate(SimpleNamespace(ref=body),sg,disk,trial,guards,scoring,metrics,
                morph.stack_weighted_deltas,judge,candidate_label=name)
            result["native_judge"][name]=outcome(score)
            result["poses"][name]=score["poses"]
    result["limitation"]="Full-weight replay uses reference collision surface; native body independently scores all guards. Dense rest-tucked supports frozen in both body references; other exterior dense/individual clearance checks pending. No adoption."
    return result
