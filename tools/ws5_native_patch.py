"""P10 shadow probe. Solve for full Plus directly on the native outfit body."""
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

import numpy as np
from scipy.ndimage import label
from scipy.optimize import linprog
from scipy.sparse import coo_matrix

import ws5_native_audit as native
import ws5_native_context as context
import ws5_native_endpoint as endpoint
import ws5_upstream
from ws5_surface_audit import grid_for, raster_depth


ANGLE=28.
SPACING=.20
EXISTING_STRAIN_EPS=1e-6


def witnesses(projected,tris,front,grid,body_raster):
    """Same central opening and source-front test as native.render, before image flip."""
    x,z=grid
    bd,bi=body_raster
    cd,ci=raster_depth(projected,tris,x,z)
    cloth=(ci>=0)&front[np.maximum(ci,0)]
    bracket=np.zeros_like(cloth)
    for j,row in enumerate(cloth):
        ix=np.flatnonzero(row)
        if len(ix)>1 and x[ix[0]]<0<x[ix[-1]]:
            bracket[j,ix[0]:ix[-1]+1]=True
    buried=bracket&(np.abs(x)[None,:]<=4.5)&(bi>=0)&cloth&(bd>cd)
    patches,n=label(buried)
    counts=np.bincount(patches[buried],minlength=n+1)
    j,i=np.nonzero(buried)
    face_ids=ci[j,i]
    ids=tris[face_ids]
    abc=projected[ids][:,:,[0,2]]
    uv=np.linalg.solve((abc[:,1:]-abc[:,:1]).transpose(0,2,1),
                       (np.column_stack((x[i],z[j]))-abc[:,0])[:,:,None])[:,:,0]
    bary=np.maximum(np.column_stack((1.-uv.sum(axis=1),uv)),0.)
    bary/=bary.sum(axis=1,keepdims=True)
    pixel=SPACING**2
    report=dict(area=float(pixel*len(j)),components=n,largest=float(pixel*counts.max()))
    return SimpleNamespace(mask=buried,visible=cloth&(cd>=bd),ids=ids,bary=bary,face_ids=face_ids,
        depth=bd[buried]-cd[buried],areas=pixel*counts[patches[buried]],report=report)


def witness_surface_directions(points,nearest,active,surface,metrics):
    """Reconstruct the nearest triangle's smooth outward normal."""
    directions=np.zeros_like(points,dtype=float)
    indices=np.flatnonzero(active&(nearest>=0)&(nearest<len(surface.tris)))
    if not len(indices):
        return directions
    triangles=nearest[indices]
    ids=surface.tris[triangles]
    corners=surface.verts[ids]
    _,*weights=metrics.closest_points_on_triangles(
        points[indices],corners[:,0:1],corners[:,1:2],corners[:,2:3])
    bary=np.column_stack(weights)
    normals=np.einsum("ij,ijc->ic",bary,surface.vert_normals[ids])
    small=np.linalg.norm(normals,axis=1)<=1e-8
    normals[small]=surface.face_normals[triangles[small]]
    length=np.linalg.norm(normals,axis=1)
    valid=np.isfinite(length)&(length>1e-8)
    directions[indices[valid]]=normals[valid]/length[valid,None]
    return directions


def patch_step(rows,posed,cap,surface,metrics,*,surface_direction=False):
    """Mass-lumped barycentric update. Larger coherent patches carry more weight."""
    ids,b=rows.ids,rows.bary
    step=np.zeros_like(posed,dtype=float)
    if not len(ids):
        return step
    points=np.einsum("ij,ijc->ic",b,posed[ids])
    query=metrics.query_signed_distance(points,surface)
    # Occlusion alone is insufficient evidence for pushing a garment out.
    active=query["signed_dist"]<0.
    fixed=cap[ids]<=0.
    support=np.unique(ids[b>0.])
    rows.report.update(locked_support_fraction=float(np.mean(cap[support]<=0.)),
        locked_barycentric_fraction=float((fixed*b).sum()/len(ids)),
        immovable_area=float(np.sum(np.all(fixed|(b==0.),axis=1))*SPACING**2),
        penetrating_area=float(np.sum(active)*SPACING**2))
    a=np.deg2rad(ANGLE)
    ray=np.array([0.,np.cos(a),np.sin(a)])
    if surface_direction:
        directions=witness_surface_directions(points,query["nearest_tri"],active,surface,metrics)
        valid=np.any(directions!=0.,axis=1)
        cosines=np.clip(directions[valid]@ray,-1.,1.)
        rows.report["surface_direction"]=dict(
            samples=int(valid.sum()),skipped=int((active&~valid).sum()),
            mean_angle_deg=float(np.rad2deg(np.arccos(cosines)).mean()) if len(cosines) else None)
        active=valid
    weights=SPACING**2*rows.areas/rows.areas.max()*active
    # Unit trust region per linearization, plus existing per-slider caps.
    target=np.minimum(rows.depth+.01,1.)
    mass=(weights[:,None]*b).ravel()
    total=np.bincount(ids.ravel(),weights=mass,minlength=len(step))
    if surface_direction:
        proposed=target[:,None]*directions
        rhs=np.column_stack([
            np.bincount(ids.ravel(),weights=mass*np.repeat(axis,3),minlength=len(step))
            for axis in proposed.T])
        step[cap>0]=rhs[cap>0]/(total[cap>0,None]+SPACING**2)
        return step
    rhs=np.bincount(ids.ravel(),weights=mass*np.repeat(target,3),minlength=len(step))
    # One pixel of zero displacement regularizes isolated / low-area support.
    amount=rhs/(total+SPACING**2)
    step[cap>0]=amount[cap>0,None]*ray
    return step


def serialized(x,disk,names,cloth,morph,weights,group,cap,midline,guard_w,report):
    trial=endpoint.serialized_trial(disk,names,x,1.,cloth["xf"],morph)
    trial,repair=endpoint.repair_serialized_drift(disk,trial,names,x,1.,cloth["xf"],
        morph,group,weights,cloth["v"])
    stack=morph.stack_weighted_deltas
    v=cloth["v"]
    drift=[float(np.linalg.norm(stack(trial,w,v)-stack(disk,w,v),axis=1).max()) for w in weights]
    actual=np.stack([(trial[s]-disk[s]).astype(float) for s in names])
    norms=np.linalg.norm(actual,axis=2)
    errors=dict(fixed=float(norms[:,cap<=0].max(initial=0.)),
                coupled=float(np.linalg.norm(actual-actual[:,group],axis=2).max()),
                cap=float((norms-cap).max(initial=0.)))
    for k,d in (("slider",actual[:,:,0]),("pose",guard_w@actual[:,:,0])):
        lo,hi=midline[k]
        errors[k+"_midline"]=float(np.maximum(d-hi,lo-d).max(initial=0.))
    valid=bool(np.isfinite(actual).all() and max(errors.values())<=1e-5 and
               all(d<=endpoint.BASE_DRIFT_LIMIT for d in drift))
    report.update(serialization_repair=repair,anchor_drift=drift,errors=errors,
                  retained_vertices=int((norms>0).any(axis=0).sum()),serialized_valid=valid)
    return trial if valid else None


def strain_threshold(v,edges,metrics):
    a,b=edges
    rest=np.asarray(v,dtype=float)
    length=np.linalg.norm(rest[a]-rest[b],axis=1)
    return np.maximum(metrics.SPIKE_MIN_LEN,
        metrics.SPIKE_MIN_RATIO*np.maximum(length,metrics.SPIKE_REST_FLOOR))


def zero_feasible_cut_rhs(limits,projection,report):
    """Correct roundoff in a bound that is nonnegative by construction."""
    rhs=limits-projection
    finite=np.isfinite(rhs)
    if finite.any():
        lowest=float(rhs[finite].min())
        previous=report["minimum_cut_rhs"]
        report["minimum_cut_rhs"]=lowest if previous is None else min(previous,lowest)
    # The plane normal has unit length and the working limit is at least
    # the baseline norm. Cauchy–Schwarz gives a nonnegative RHS at zero.
    rounding=8*np.finfo(np.float64).eps*np.maximum(np.abs(limits),np.abs(projection))
    if not finite.all() or np.any(rhs < -rounding):
        return None
    report["roundoff_cut_count"]+=int((rhs<0.).sum())
    return np.maximum(rhs,0.)


def retain_under_strain(x,group,guard_w,baseline_poses,edges,threshold,target_w,
                        *,guard_existing=False,guard_cut_roundoff=False,
                        max_solves=16,max_cuts=20000):
    """Maximize retention of the patch under joint edge constraints.

    Each group scales every slider increment together. A supporting plane
    of a violated norm adds a necessary linear constraint, and each solve
    is checked against every exact norm again before it can be used.
    """
    a,b=edges
    _,group_index=np.unique(group,return_inverse=True)
    active=np.unique(group_index[np.any(x!=0.,axis=(0,2))])
    active_index=np.full(int(group_index.max(initial=-1))+1,len(active),dtype=int)
    active_index[active]=np.arange(len(active))
    ids=active_index[group_index]
    touched=(ids[a]<len(active))|(ids[b]<len(active))
    baseline_lengths=np.linalg.norm(baseline_poses[:,a]-baseline_poses[:,b],axis=2)
    passing=baseline_lengths<=threshold
    poses,edge_ids=np.nonzero(touched[None,:]&(passing|guard_existing))
    u,v=a[edge_ids],b[edge_ids]
    baseline=baseline_poses[poses,u]-baseline_poses[poses,v]
    displacement=np.einsum("ps,svc->pvc",guard_w,x)
    du,dv=displacement[poses,u],displacement[poses,v]
    ia,ib=ids[u],ids[v]
    was_passing=passing[poses,edge_ids]
    limits=np.where(was_passing,threshold[edge_ids],baseline_lengths[poses,edge_ids])
    # Existing rows have no slack at zero retention. Allow only numerical
    # solver noise here, then recheck the actual serialized geometry.
    solve_eps=np.where(was_passing,0.,1e-9)
    # Reserve room for OSD/float32 rounding where H9b has slack. Zero
    # retention is still feasible even for a baseline edge at the threshold.
    margin=1e-5
    working=np.maximum(limits-margin,np.linalg.norm(baseline,axis=1))
    retention=np.r_[np.ones(len(active)),0.]
    target=np.einsum("s,svc->vc",target_w,x)
    priority=np.bincount(ids,weights=np.sum(target**2,axis=1),minlength=len(active)+1)[:-1]
    priority=priority/max(float(priority.max(initial=0.)),1e-20)+1e-4
    cut_values,cut_columns,cut_bounds=[],[],[]
    report=dict(affected_passing_edge_poses=int(was_passing.sum()),active_groups=int(len(active)),
                maximum_working_margin=margin)
    if guard_cut_roundoff:
        report.update(minimum_cut_rhs=None,roundoff_cut_count=0,presolve_retries=0)
    def record(key,length):
        report[key]=strain_hits(length[was_passing],limits[was_passing],edge_ids[was_passing])
        if guard_existing:
            existing=~was_passing
            report.setdefault("existing_strain",{})[key]=existing_strain_hits(
                length[existing],limits[existing],edge_ids[existing])

    if guard_existing:
        report["affected_existing_edge_poses"]=int((~was_passing).sum())
        report["existing_solver_epsilon"]=1e-9
    solver_options={"time_limit":5.}
    if guard_existing:
        solver_options["primal_feasibility_tolerance"]=1e-10
    status="feasible"
    for attempt in range(max_solves+1):
        difference=baseline+retention[ia,None]*du-retention[ib,None]*dv
        length=np.linalg.norm(difference,axis=1)
        if attempt==0:
            record("before",length)
        bad=np.flatnonzero(length>working+solve_eps)
        if not len(bad) or (attempt and not np.any(length>limits+solve_eps)):
            break
        if attempt==max_solves:
            status="iteration_limit"
            break
        if sum(len(bounds) for bounds in cut_bounds)+len(bad)>max_cuts:
            status="cut_limit"
            break
        normal=difference[bad]/length[bad,None]
        dot=lambda vectors: np.einsum("ij,ij->i",normal,vectors[bad])
        projection=dot(baseline)
        bounds=working[bad]-projection
        if guard_cut_roundoff:
            bounds=zero_feasible_cut_rhs(working[bad],projection,report)
            if bounds is None:
                status="invalid_cut_rhs"
                break
        cut_values.append(np.column_stack((dot(du),-dot(dv))).ravel())
        cut_columns.append(np.column_stack((ia[bad],ib[bad])).ravel())
        cut_bounds.append(bounds)
        rhs=np.concatenate(cut_bounds)
        matrix=coo_matrix((np.concatenate(cut_values),
            (np.repeat(np.arange(len(rhs)),2),np.concatenate(cut_columns))),
            shape=(len(rhs),len(retention))).tocsr()[:,:-1]
        solve_started=perf_counter() if guard_cut_roundoff else None
        solution=linprog(-priority,A_ub=matrix,b_ub=rhs,bounds=(0.,1.),
                         method="highs",options=solver_options)
        if (guard_cut_roundoff and solution.status==2 and np.isfinite(matrix.data).all()
                and np.isfinite(rhs).all() and np.all(rhs>=0.)):
            # Zero satisfies these exact LP rows. Retry the same LP within
            # its budget to rule out a presolve classification error.
            remaining=solver_options["time_limit"]-(perf_counter()-solve_started)
            if remaining>0.:
                report["presolve_retries"]+=1
                report["presolve_failure"]=dict(status=int(solution.status),message=str(solution.message))
                solution=linprog(-priority,A_ub=matrix,b_ub=rhs,bounds=(0.,1.),
                                 method="highs",
                                 options=dict(solver_options,presolve=False,time_limit=remaining))
        if not solution.success:
            status="linear_solver_failure"
            report["solver_status"]=int(solution.status)
            if guard_cut_roundoff:
                report["solver_message"]=str(solution.message)
            break
        retention[:-1]=np.clip(solution.x,0.,1.)
    record("attempt_after",length)
    if status!="feasible":
        retention.fill(0.)
        length=np.linalg.norm(baseline,axis=1)
    record("after",length)
    report.update(status=status,solves=len(cut_bounds),cuts=sum(map(len,cut_bounds)),
                  attenuated_groups=int(np.count_nonzero(retention[:-1]<1.)),
                  mean_retention=float(retention[:-1].mean()) if len(active) else 1.,
                  retained_fraction=float(priority@retention[:-1]/priority.sum()) if len(active) else 1.)
    return x*retention[ids][None,:,None],report


def strain_hits(length,limits,edge_ids):
    bad=length>limits
    return dict(distinct_edges=int(np.unique(edge_ids[bad]).size),
                edge_pose_occurrences=int(bad.sum()),
                max_excess=float((length-limits).max(initial=0.)))


def existing_strain_hits(length,baseline,edge_ids):
    growth=length-baseline
    bad=growth>EXISTING_STRAIN_EPS
    return dict(distinct_edges=int(np.unique(edge_ids[bad]).size),
                edge_pose_occurrences=int(bad.sum()),
                max_growth=float(growth.max(initial=0.)),
                exact_positive_occurrences=int((growth>0.).sum()))


def serialized_existing_strain(edges,threshold,baseline,candidate,pose_keys):
    a,b=edges
    old,new=(np.linalg.norm(q[:,a]-q[:,b],axis=2) for q in (baseline,candidate))
    poses,edge_ids=np.nonzero(old>threshold)
    summary=existing_strain_hits(new[poses,edge_ids],old[poses,edge_ids],edge_ids)
    growing=new[poses,edge_ids]-old[poses,edge_ids]>EXISTING_STRAIN_EPS
    summary["epsilon"]=EXISTING_STRAIN_EPS
    summary["poses"]={}
    for i in np.unique(poses[growing]):
        ids=edge_ids[poses==i]
        summary["poses"][pose_keys[i]]=existing_strain_hits(new[i,ids],old[i,ids],ids)
    return summary


def violations(v,edges,body,guards,disk,trial,metrics,stack,eps,tucked,group):
    """Identify every new confirmed vertex, worsened tuck and new bad edge."""
    a,b=edges
    def lengths(p):
        q=p.astype(float)
        return np.linalg.norm(q[a]-q[b],axis=1)
    threshold=strain_threshold(v,edges,metrics)
    hits=dict(confirmed=np.zeros(len(v),bool),tucked=np.zeros(len(v),bool),
              strain=np.zeros(len(a),bool))
    poses={}
    for p in guards:
        w=p["weights"]
        old,new=(v+stack(f,w,v) for f in (disk,trial))
        moved=np.any(old!=new,axis=1)
        if not moved.any():
            continue
        surface=metrics.prepare_body_surface(body.base_verts+stack(body.body_eval_deltas,w,body.base_verts),
                                             body.base_tri_arr)
        before,after=(metrics.query_signed_distance(q[moved],surface,eps=eps) for q in (old,new))
        confirm=after["confirmed"]&~before["confirmed"]
        worse=tucked[moved]&(after["signed_dist"]<before["signed_dist"]-1e-5)
        strain=(lengths(old)<=threshold)&(lengths(new)>threshold)
        hits["confirmed"][moved]|=confirm
        hits["tucked"][moved]|=worse
        hits["strain"]|=strain
        if confirm.any() or worse.any() or strain.any():
            poses[p["pose_key"]]=dict(confirmed=int(confirm.sum()),tucked=int(worse.sum()),
                                      strain=int(strain.sum()))
    affected=hits["confirmed"]|hits["tucked"]
    affected[a[hits["strain"]]]=True
    affected[b[hits["strain"]]]=True
    roots=np.unique(group[affected])
    return np.isin(group,roots),dict(distinct={k:int(m.sum()) for k,m in hits.items()},
                                    poses=poses,groups=int(roots.size))


def visualize(cloth,body,trial,schedule,stack,directory):
    columns=["h9b_native","patch_native"]
    tris=cloth["t_active"]
    front=cloth["v"][tris,1].mean(axis=1)>=-.5
    images=[]
    labels=[]
    poses={}
    for p in schedule:
        key,w=p["pose_key"],p["weights"]
        posed=body.base_verts+stack(body.body_eval_deltas,w,body.base_verts)
        poses[key]={}
        for angle in native.ANGLES:
            views=[native.project(cloth["v"]+stack(f,w,cloth["v"]),angle)
                   for f in (cloth["fields"],trial)]
            grid=grid_for(views,SPACING)
            mesh=(native.project(posed,angle),body.base_tri_arr)
            buffer=native.prepare_render_body(mesh,grid)
            row=[]
            result={}
            for name,q in zip(columns,views):
                im,result[name]=native.render(mesh,(q,tris),grid,front,SPACING,prepared_body=buffer)
                row.append(im)
            poses[key][str(int(angle))]=result
            images.append(row)
            labels.append(f"{key} / elevation {angle:g}")
    h=max(row[0].shape[0] for row in images)+6
    width=max(row[0].shape[1] for row in images)+6
    canvas=np.full((len(images)*h,2*width,3),[12,14,18],dtype=np.uint8)
    for j,row in enumerate(images):
        for i,im in enumerate(row):
            a=j*h+(h-im.shape[0])//2
            b=i*width+(width-im.shape[1])//2
            canvas[a:a+im.shape[0],b:b+im.shape[1]]=im
    path=Path(directory)/"native_patch_atlas.png"
    native.write_png(path,np.repeat(np.repeat(canvas,2,axis=0),2,axis=1))
    return dict(atlas=str(path),columns=columns,rows=labels,poses=poses)


def run(converted,capture,bench,converter,morph,directory,metrics,judge,scoring,
        lock_masks,movement_groups,build_midline_model,row_budget,*,strain_guard=False,
        geometry_audit=False,existing_strain_guard=False,surface_direction=False):
    cloth,parts,info=native.load_outfit(converted,capture,bench,converter,morph)
    sg,ref,engine=capture["sg"],capture["ref"],capture["engine"]
    v,faces=cloth["v"],cloth["t_active"]
    if not np.array_equal(cloth["t"],sg.tris) or not np.allclose(v,sg.verts,atol=1e-5,rtol=0):
        raise ValueError("Serialized target geometry differs from observer")
    if not parts or cloth["zap"].any():
        raise ValueError("Native body and unzapped garment required")
    body=context.native_ref(parts)
    disk,stack=cloth["fields"],morph.stack_weighted_deltas
    guards,stress,editable=capture["guards"],capture["stress"],capture["editable"]
    _,attr=context.reconcile(capture["fields"],capture["legacy"],disk,editable,stress+guards,v)
    result=dict(reason="native_patch_shadow_only",selected="h9b",accepted=False,
        attribution=attr,native=info,replay_parity=True,iterations=[],native_judge={},poses={},
        limitation="Geometry-only visibility. Adaptive checks cover native vertices and edges. "
                   "Dense exterior and individual slider clearance remain untested. No adoption.")
    if strain_guard:
        result["strain_guard"]=True
    if existing_strain_guard:
        result["existing_strain_guard"]=True
    if surface_direction:
        result["surface_direction"]=True

    def finish(candidate,reason=None):
        if reason:
            result["reason"]=reason
        if candidate is not disk:
            score=ws5_upstream.evaluate(SimpleNamespace(ref=body),sg,disk,candidate,guards,
                scoring,metrics,stack,judge,candidate_label="patch")
            outcome=endpoint.outcome(score)
            outcome["aggregate_judge_pass"]=outcome["strict_shadow_pass"]
            outcome["strict_shadow_pass"] &= result["final_guard"]["groups"]==0
            if geometry_audit or existing_strain_guard:
                judge_poses = [
                    np.asarray([sg.verts + stack(fields,p["weights"],sg.verts) for p in guards],dtype=float)
                    for fields in (disk,candidate)
                ]
                judge_edges = metrics.unique_edges(sg.tris)
                judge_threshold=strain_threshold(sg.verts,judge_edges,metrics)
                pose_keys=[p["pose_key"] for p in guards]
            if existing_strain_guard:
                growth=serialized_existing_strain(judge_edges,judge_threshold,*judge_poses,pose_keys)
                result["final_guard"]["existing_strain"]=growth
                outcome["strict_shadow_pass"] &= growth["edge_pose_occurrences"]==0
            result["native_judge"]["patch"]=outcome
            result["poses"]["patch"]=score["poses"]
            if geometry_audit:
                import ws5_patch_geometry

                result["geometry_audit"]=ws5_patch_geometry.audit(
                    sg.verts,sg.tris,judge_edges,judge_threshold,*judge_poses,pose_keys,original,metrics)
        elif geometry_audit:
            result["geometry_audit"]=dict(status="no_serialized_candidate")
        result["visual_comparison"]=visualize(cloth,body,candidate,capture["schedule"],stack,directory)
        result["visual_comparison"]["fallback"]=candidate is disk
        return result

    if attr["editable_parity_failures"]:
        return finish(disk,"editable_serialization_mismatch")
    peak=context.peak_weights(guards)
    allowed=(set(disk)&set(editable))-context.tier3_sliders(stress)
    names=sorted(s for s in allowed if peak.get(s,0.)>=.05)
    fit={p["pose_key"]:p["weights"] for p in guards}
    anchors=[fit[k] for k in endpoint.FIT]
    W=np.array([[w.get(s,0.) for s in names] for w in anchors],float)
    if not names or np.linalg.matrix_rank(W)<4:
        return finish(disk,"rank_deficient")
    masks=lock_masks(engine,sg)
    group,cap,_=movement_groups(engine,sg,masks)
    midline=build_midline_model(sg,masks["front_chest"],group,disk,names,guards)
    guard_w=np.array([[p["weights"].get(s,0.) for s in names] for p in guards],float)
    edges=metrics.unique_edges(sg.tris)
    if strain_guard:
        baseline_poses=np.stack([v+stack(disk,p["weights"],v) for p in guards]).astype(float)
        threshold=strain_threshold(v,edges,metrics)
    rest=[metrics.prepare_body_surface(r.base_verts,r.base_tri_arr,r.base_normals) for r in (ref,body)]
    tucked=metrics.query_signed_distance(v,rest[1])["signed_dist"]<-.05
    w=anchors[-1]
    target=body.base_verts+stack(body.body_eval_deltas,w,body.base_verts)
    surface=metrics.prepare_body_surface(target,body.base_tri_arr)
    baseline=v+stack(disk,w,v)
    grid=grid_for([native.project(baseline,ANGLE)],SPACING)
    raster=raster_depth(native.project(target,ANGLE),body.base_tri_arr,*grid)
    front=v[faces,1].mean(axis=1)>=-.5
    def observe(posed):
        return witnesses(native.project(posed,ANGLE),faces,front,grid,raster)
    original=observe(baseline)
    def measure(posed):
        rows=observe(posed)
        rows.report["original_area_recovered"]=float((rows.visible&original.mask).sum()*SPACING**2)
        return rows.report
    result.update(target=endpoint.FIT[-1],angle=ANGLE,guard_count=len(guards),
                  anchor_order=list(endpoint.FIT[:3]),active=names)
    trial=disk
    for _ in range(2):
        posed=v+stack(trial,w,v)
        rows=observe(posed)
        if not len(rows.ids):
            break
        positions=(v+stack(f,p["weights"],v) for f in (disk,trial) for p in guards)
        frozen,audit=endpoint.protect_support(v,faces,positions,group,ref,body,metrics,row_budget)
        # The irregular raster samples can fall between regular material rows.
        material=np.einsum("ij,ijc->ic",rows.bary,v[rows.ids])
        hidden=np.logical_or.reduce([metrics.query_signed_distance(material,r)["signed_dist"]<-.05
                                     for r in rest])
        support=rows.ids[hidden][rows.bary[hidden]>0.]
        cap=np.where(frozen|np.isin(group,group[support]),0.,cap)
        desired=np.zeros((4,len(v),3))
        desired[-1]=posed.astype(float)-baseline+patch_step(
            rows,posed,cap,surface,metrics,surface_direction=surface_direction)
        x,report=endpoint.project_corrections(np.zeros((len(names),len(v),3)),W,desired,
            group,cap,np.column_stack(edges),guard_w,midline)
        entry=dict(before=rows.report,grid=audit,tucked_pixels=int(hidden.sum()),projection=report)
        result["iterations"].append(entry)
        result["projection"]=report
        if strain_guard:
            unbounded=x
            entry["before_strain_guard"]=measure(baseline+np.einsum("s,svc->vc",W[-1],x))
            x,entry["strain_guard"]=retain_under_strain(
                x,group,guard_w,baseline_poses,edges,threshold,W[-1],
                guard_existing=existing_strain_guard,guard_cut_roundoff=surface_direction)
            if entry["strain_guard"]["status"]!="feasible":
                return finish(disk,"strain_projection_failed")
        trial=serialized(x,disk,names,cloth,morph,anchors[:3],group,cap,midline,guard_w,report)
        if trial is None:
            return finish(disk,"invalid_serialization")
        entry["before_guard"]=measure(v+stack(trial,w,v))
        freeze,entry["guard"]=violations(v,edges,body,guards,disk,trial,metrics,stack,
            float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS)),tucked,group)
        if freeze.any():
            cap=np.where(freeze,0.,cap)
            if strain_guard:
                x=unbounded.copy()
            x[:,freeze]=0.
            if strain_guard:
                x,entry["post_freeze_strain_guard"]=retain_under_strain(
                    x,group,guard_w,baseline_poses,edges,threshold,W[-1],
                    guard_existing=existing_strain_guard,guard_cut_roundoff=surface_direction)
                if entry["post_freeze_strain_guard"]["status"]!="feasible":
                    return finish(disk,"post_freeze_strain_projection_failed")
            report={}
            entry["post_guard_serialization"]=report
            result["projection"]=report
            trial=serialized(x,disk,names,cloth,morph,anchors[:3],group,cap,midline,guard_w,report)
            if trial is None:
                return finish(disk,"invalid_guard_serialization")
        entry["after_guard"]=measure(v+stack(trial,w,v))
    if trial is disk or not result["projection"]["retained_vertices"]:
        return finish(disk,"no_retained_patch")
    # Rechecking edge identities catches new strain at rollback boundaries,
    # even if aggregate bad-edge counts handed to the judge are unchanged.
    _,result["final_guard"]=violations(v,edges,body,guards,disk,trial,metrics,stack,
        float(scoring.get("eps",metrics.DEFAULT_VISIBILITY_EPS)),tucked,group)
    return finish(trial)
