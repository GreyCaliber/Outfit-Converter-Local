"""P9a: complete fixed native slider context, replay legacy stress in shadow only."""
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import ws5_native_audit as native
import ws5_upstream
from ws5_surface_audit import grid_for

TOL=1e-4
COLUMNS=("observer_reference","observer_native","disk_reference","disk_native","fixed_context_native","fixed_context_reference")


def peak_weights(schedule):
    out={}
    for p in schedule:
        for name,w in p["weights"].items():
            out[name]=max(out.get(name,0.),abs(float(w)))
    return out


def reconcile(pre,observed,disk,editable,schedule,verts):
    """Attribute missing pose displacement and complete only read-only fields.

    A discrepancy on an editable output is not silently fixed: it may indicate
    wrong OSD block ownership or write ordering. Refuse that replay.
    """
    peak=peak_weights(schedule)
    zero=np.zeros_like(verts)
    completed={s:d.copy() for s,d in pre.items()}
    changed=[]
    blocked=[]
    for name in sorted(set(observed)|set(disk)|set(editable)):
        a=observed.get(name,zero)
        b=disk.get(name,zero)
        if a.shape!=zero.shape or b.shape!=zero.shape:
            raise ValueError("Wrong native or observer delta shape: "+name)
        err=np.linalg.norm(b-a,axis=1)
        m=float(err.max(initial=0))
        if m<=TOL:
            continue
        if name in editable:
            blocked.append(dict(slider=name,max_error=m))
        weight=peak.get(name,0.)
        if weight<1e-7:
            continue
        status="shared" if name in observed and name in disk else "disk_only" if name in disk else "observer_only"
        changed.append(dict(slider=name,kind=status,editable=name in editable,
                            max_delta_error=round(m,6),weighted_max_error=round(weight*m,6),
                            weighted_rms_error=round(weight*float(np.sqrt(np.mean(err**2))),6),
                            peak_abs_weight=round(weight,5)))
        if name not in editable:
            completed[name]=b.copy()
    changed.sort(key=lambda r:(-r["weighted_rms_error"],r["slider"]))
    return completed,dict(weighted_discrepancies=changed,
                          editable_parity_failures=blocked,
                          fixed_fields_completed=[r["slider"] for r in changed if not r["editable"]])


def tier3_sliders(stress):
    out={"BVoreL","BVoreR","Giant belly (coldsteelj)","SSBBW WGBelly","Vore prey belly"}
    for p in stress:
        if p["name"] not in {"BustierXL","WinterOnBustier","PlusOnBaphomet"}:
            out.update(p["targets"])
    return out


def materialize(replayed,completed,observed,disk,editable,blocked,xf,morph,*,retained_authored=None):
    """Never change fixed or Tier3 fields; apply only existing editable blocks."""
    result={s:d.copy() for s,d in disk.items()}
    touched=[]
    suppressed=[]
    retained=[]
    for name,new in replayed.items():
        if name not in editable:
            if not np.array_equal(new,completed[name]):
                raise ValueError("Replay changed a fixed field: "+name)
            continue
        if name not in observed:
            raise ValueError("Replay introduced editable slider: "+name)
        if np.array_equal(new,observed[name]):
            continue
        if name in blocked:
            suppressed.append(name)
            continue
        if name not in disk:
            raise ValueError("Replay requires a new disk slider: "+name)
        if not np.isfinite(new).all():
            raise ValueError("Nonfinite replayed field: "+name)
        idx,d=morph.sparse_osd_from_dense(morph.apply_xf_deltas(new,xf,invert=True))
        if not len(idx):
            # The converter skips an empty write, leaving the verified authored block in place.
            if retained_authored and name in retained_authored and np.array_equal(disk[name],retained_authored[name]):
                retained.append(name)
                continue
            raise ValueError("Replay would empty an existing disk block: "+name)
        converted=morph.apply_xf_deltas(morph.dense_delta_from_osd_block(len(new),idx,d),xf)
        if not np.isfinite(converted).all():
            raise ValueError("Nonfinite replayed field: "+name)
        if not np.array_equal(result[name],converted):
            touched.append(name)
            result[name]=converted
    report=dict(changed_sliders=sorted(touched),tier3_changes_suppressed=sorted(suppressed))
    if retained:
        report["retained_authored_writes"]=sorted(retained)
    return result,report


def native_ref(parts):
    v,t=native.join_meshes([(b["v"],b["t_active"]) for b in parts])
    if not len(t):
        raise ValueError("Native body has no active triangles")
    names=set().union(*(b["fields"].keys() for b in parts))
    zeros=[np.zeros_like(b["v"]) for b in parts]
    fields={s:np.concatenate([b["fields"].get(s,z) for b,z in zip(parts,zeros)]) for s in sorted(names)}
    return SimpleNamespace(base_verts=v,base_tri_arr=t,base_normals=None,body_eval_deltas=fields)


def visualize(cloth,ref,body,observed,disk,candidate,schedule,stack,directory,spacing=.20):
    tris=cloth["t_active"]
    front=cloth["v"][tris,1].mean(axis=1)>=-.5
    rows,labels,poses=[],[],{}
    for p in schedule:
        name,w=p["pose_key"],p["weights"]
        rb=(ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts),ref.base_tri_arr)
        nb=(body.base_verts+stack(body.body_eval_deltas,w,body.base_verts),body.base_tri_arr)
        obs=cloth["v"]+stack(observed,w,cloth["v"])
        base=cloth["v"]+stack(disk,w,cloth["v"])
        trial=cloth["v"]+stack(candidate,w,cloth["v"])
        record={}
        for a in native.ANGLES:
            v=[native.project(q,a) for q in (obs,obs,base,base,trial,trial)]
            bs=[rb,nb,rb,nb,nb,rb]
            grid=grid_for(v,spacing)
            row=[]
            view={}
            prepared=native.prepare_panel_bodies(bs,a,grid)
            for k,q,b in zip(COLUMNS,v,bs):
                projected,buffer=prepared[id(b)]
                im,m=native.render(projected,(q,tris),grid,front,spacing,prepared_body=buffer)
                row.append(im)
                view[k]=m
            record[str(int(a))]=view
            rows.append(row)
            labels.append(f"{name} / elevation {a:g}")
        poses[name]=record
    path=Path(directory)/"native_context_atlas.png"
    native.atlas(rows,path)
    return dict(atlas=str(path),columns=list(COLUMNS),rows=labels,poses=poses)


def run(converted,capture,bench,converter,morph,directory,metrics,judge,scoring):
    cloth,parts,info=native.load_outfit(converted,capture,bench,converter,morph)
    sg,ref=capture["sg"],capture["ref"]
    if not np.array_equal(cloth["t"],sg.tris) or not np.allclose(cloth["v"],sg.verts,atol=1e-5,rtol=0):
        raise ValueError("Serialized target geometry differs from observer")
    if not parts:
        raise ValueError("No native body pieces; cannot verify this native-context experiment")
    if cloth["zap"].any():
        raise ValueError("Zapped garment not yet supported for fixed-context replay")
    body=native_ref(parts)
    observed,pre,editable=capture["legacy"],capture["fields"],capture["editable"]
    stress,guards=capture["stress"],capture["guards"]
    disk=cloth["fields"]
    completed,attribution=reconcile(pre,observed,disk,editable,stress+guards,sg.verts)
    result=dict(reason="native_context_shadow_only",accepted=False,selected="h9b",
                replay_parity=True,native=info,attribution=attribution)
    if attribution["editable_parity_failures"]:
        result["reason"]="editable_serialization_mismatch"
        candidate=disk
    elif not attribution["fixed_fields_completed"]:
        result["reason"]="no_fixed_context_discrepancy"
        candidate=disk
    else:
        replayed=ws5_upstream.replay(converter,capture["engine"],capture["pre_sg"],completed,
            editable,stress,rounds=capture["rounds"])
        candidate,changes=materialize(replayed,completed,observed,disk,editable,tier3_sliders(stress),cloth["xf"],morph)
        result.update(changes)
    result["visual_comparison"]=visualize(cloth,ref,body,observed,disk,candidate,
        capture["schedule"],morph.stack_weighted_deltas,directory)
    # The native surface is used by the independent judge, never substituted
    # into the legacy engine's reference-indexed collision/transport routines.
    if result.get("changed_sliders"):
        scored=ws5_upstream.evaluate(SimpleNamespace(ref=body),sg,disk,candidate,guards,scoring,metrics,
            morph.stack_weighted_deltas,judge,candidate_label="fixed_context")
        scored["replay_parity"]=True
        result["native_judge"]={k:v for k,v in scored.items() if k!="poses"}
        result["poses"]=scored["poses"]
    result["limitation"]="Shadow replay with reference-body collision surface; independent native-body judge and untextured atlas. No change adopted."
    return result
