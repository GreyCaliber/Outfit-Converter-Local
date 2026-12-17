"""WS5 P5a shadow-only local linear program. No production writes.

Use an exact reduced pose-span parameterization, hard linearized guards and
bounded clearance gains, then let the probe's nonlinear judge decide rollback.
A failed LP/trial does NOT establish nonlinear or global infeasibility.
"""
import time

import numpy as np
from scipy import sparse
from scipy.optimize import linprog


def collect_body_poke_witnesses(body, posed, tris, rest_body, rest, oracle, scoring):
    """Recover the interior body-to-cloth witnesses used by judge 1.4.

    Keep all qualifying pairs for parity; selection of patch objective rows
    happens separately. No change to the independent judge or its thresholds.
    """
    from bench import Metrics
    from scipy.spatial import cKDTree
    posed = np.asarray(posed, dtype=np.float64)
    tris = np.asarray(tris, dtype=np.int32)[oracle["tri_ok"]]
    max_dist = Metrics.DEFAULT_POKE_MAX_DIST
    eps = float(scoring.get("eps", Metrics.DEFAULT_VISIBILITY_EPS))
    overhang = bool(scoring.get("exclude_overhang", True)) and (
        len(rest_body.tri_centers) == len(body.tri_centers))
    parts = [[], [], [], [], []]
    if len(tris) and len(posed):
        used = posed[np.unique(tris)]
        ids = np.flatnonzero(np.all((body.verts >= used.min(axis=0)-max_dist) &
            (body.verts <= used.max(axis=0)+max_dist),axis=1) & ~oracle["rest_body_poke"])
        centers = (posed[tris[:,0]]+posed[tris[:,1]]+posed[tris[:,2]])/3.
        normals = Metrics.compute_face_normals(posed,tris)
        tree = cKDTree(centers,balanced_tree=False)
        k = min(8,len(tris))
        step = Metrics.DEFAULT_QUERY_CHUNK_SIZE
        for start in range(0,len(ids),step):
            bid = ids[start:start+step]
            pts = body.verts[bid]
            _, cand = tree.query(pts,k=k)
            if k == 1:
                cand = cand[:,None]
            ct = tris[cand]
            cp, u,v,w = Metrics.closest_points_on_triangles(
                pts,posed[ct[:,:,0]],posed[ct[:,:,1]],posed[ct[:,:,2]])
            bary = np.stack((u,v,w),axis=-1)
            diff = pts[:,None,:]-cp
            cn = normals[cand]
            sd = np.einsum("bkj,bkj->bk",diff,cn)
            align = np.einsum("bj,bkj->bk",body.vert_normals[bid],cn)
            valid = np.all(bary>.02,axis=2) & (align>.25) & (sd>eps) & (
                np.linalg.norm(diff,axis=2)<max_dist)
            if overhang:
                z = rest[ct[:,:,0],2]*u+rest[ct[:,:,1],2]*v+rest[ct[:,:,2],2]*w
                valid &= np.abs(rest_body.verts[bid,2,None]-z)<=float(
                    scoring.get("overhang_dz",Metrics.DEFAULT_OVERHANG_DZ))
            r,c = np.where(valid)
            for part,values in zip(parts,(ct[r,c],bary[r,c],cn[r,c],sd[r,c]-eps,bid[r])):
                part.append(values)
    shapes = ((0,3),(0,3),(0,3),(0,),(0,))
    return tuple(np.concatenate(part) if part else np.empty(shape,dtype=np.int32 if i in (0,4) else float)
                 for i,(part,shape) in enumerate(zip(parts,shapes)))


def reverse_gain_selection(witnesses, group, core, moving, limit=32):
    """Choose one deepest eligible witness per body vertex, then shallow-first."""
    ids,bary,normal,depth,body_ids = witnesses
    eligible = np.flatnonzero(np.any(np.isin(group[ids],core) &
        moving[ids] & (bary>0.),axis=1))
    order = eligible[np.argsort(-depth[eligible],kind="stable")]
    _, first = np.unique(body_ids[order],return_index=True)
    unique = order[np.sort(first)]
    return unique[np.argsort(depth[unique],kind="stable")[:limit]]


def mesh_edges(tris):
    tri = np.asarray(tris)
    return np.unique(np.sort(np.concatenate((tri[:,[0,1]],tri[:,[1,2]],
        tri[:,[2,0]])),axis=1),axis=0)


def edge_excess(edge, base):
    """Stress-added length, not pre-existing morph stretch."""
    posed, pre = base["posed"], base["pre_stress"]
    return np.linalg.norm(posed[edge[:,1]]-posed[edge[:,0]],axis=1) - np.linalg.norm(
        pre[edge[:,1]]-pre[edge[:,0]],axis=1)


def distortion_energy(tris, baseline, model, pose_weights):
    group, cap, _ = model
    edge = mesh_edges(tris)
    energy = np.zeros(len(group))
    for base, importance in zip(baseline,pose_weights):
        excess = edge_excess(edge,base)
        ok = (excess > .25) & (group[edge[:,0]] != group[edge[:,1]])
        np.maximum.at(energy,group[edge[ok]].ravel(),np.repeat(excess[ok]*importance,2))
    energy[cap<=0] = 0.
    return energy


def distortion_seeds(tris, rows, kept, tucked, baseline, model, pose_weights, count=3):
    energy = distortion_energy(tris,baseline,model,pose_weights)
    ranked = sorted(np.flatnonzero(energy),key=lambda k:(-energy[k],int(k)))
    seeds, choices, blocked = [], [], set()
    for root in ranked:
        if root in blocked:
            continue
        scope = regional_scope(tris,rows,kept,tucked,baseline,model,pose_weights,
                               seed_group=int(root),edge_repair=True)
        seeds.append(int(root))
        blocked.update(scope[0].tolist())
        choices.append(dict(seed_group=int(root),score=float(energy[root]),
                            moving_groups=len(scope[0])))
        if len(seeds)==count:
            break
    return seeds,dict(choices=choices,requested=count,ranked_edge_groups=len(ranked))


def regional_scope(tris, rows, kept, tucked, baseline, model, pose_weights, *, seed_group=None, edge_repair=False):
    """Choose one deterministic residual core and a 2-ring zone + 1-ring collar.

    Work on the seam/tube quotient graph. Include every member of any selected
    group; group caps already include all inherited protections. A large
    connected residual component is deliberately not repaired all at once.
    """
    group, cap, _ = model
    n = len(group)
    energy = np.zeros(n)
    for (idx, bary, _, _), keep, tuck, base, weight in zip(
            rows, kept, tucked, baseline, pose_weights):
        ok = keep & ~tuck & base["confirmed"]
        if not np.any(ok):
            continue
        # Average per-pose contribution; endpoint weights favor clean @100%.
        depth = np.maximum(-base["sd"][ok], 0.)
        mass = bary[ok] * depth[:, None] * weight / max(1, int(ok.sum()))
        np.add.at(energy, group[idx[ok]].ravel(), mass.ravel())
    if edge_repair:
        energy = distortion_energy(tris,baseline,model,pose_weights)
    energy[cap <= 0.] = 0.
    if not np.any(energy > 0.):
        return None
    seed = int(np.argmax(energy) if seed_group is None else seed_group)
    if seed < 0 or seed >= n or energy[seed] <= 0. or group[seed] != seed:
        raise ValueError("invalid residual seed")
    adj = [set() for _ in range(n)]
    for a, b, c in group[np.asarray(tris)]:
        for u, v in ((a,b),(a,c),(b,c)):
            if u != v:
                adj[u].add(int(v))
                adj[v].add(int(u))
    def expand(nodes):
        return nodes | {v for u in nodes for v in adj[u] if cap[v] > 0.}
    core = {seed} | {v for v in adj[seed] if energy[v] > 0. and
                     (not edge_repair or energy[v] >= .5*energy[seed])}
    zone = expand(expand(core))
    patch = expand(zone)
    roots = np.array(sorted(patch), dtype=np.int32)
    active = np.isin(group, roots)
    patch_cap = cap.copy()
    patch_cap[~active] = 0.
    collar = np.isin(group, list(patch-zone))
    patch_cap[collar] *= .5
    return roots, np.array(sorted(core)), active, patch_cap, dict(
        seed_group=seed, core_groups=len(core), active_zone_groups=len(zone),
        collar_groups=len(patch-zone), moving_groups=len(roots),
        moving_vertices=int(active.sum()), residual_groups=int((energy > 0.).sum()),
        total_movable_groups=int(np.sum((cap > 0.) & (group == np.arange(n)))))


def repair_seeds(tris, rows, kept, tucked, baseline, model, pose_weights, *, count=3, include_original=False):
    """Rank alternative seed regions by accessible, shallow vertex residuals.

    Do not choose the deepest raw-sample patch again. Prefer endpoint
    occurrences and shallow depths; no acceptability is inferred from
    this heuristic. Choose seeds outside previously selected patch roots
    first, then permit overlapping collars if necessary. All candidates
    are still solved and measured independently from H9b.
    """
    group, cap, _ = model
    n = len(group)
    score = np.zeros(n)
    hits = np.zeros(n,dtype=int)
    endpoints = np.zeros(n,dtype=int)
    for (idx,bary,_,_),keep,tuck,base,importance in zip(
            rows,kept,tucked,baseline,pose_weights):
        if len(idx)<n or not np.array_equal(idx[:n,0],np.arange(n)) or not np.all(bary[:n]==[1.,0.,0.]):
            raise ValueError("vertex-first probe grid required")
        ok = keep[:n] & ~tuck[:n] & base["confirmed"][:n] & (cap>0)
        roots = group[ok]
        depth = np.maximum(-base["sd"][:n][ok],.001)
        # Equal credit for shallow (<.25u) hits instead of rewarding depth.
        # Posed trust bound is .75 per component; deep hits are deweighted.
        mass = min(4.,importance**2)*np.minimum(1.,.25/depth)
        np.add.at(score,roots,mass)
        np.add.at(hits,roots,1)
        if importance>1.:
            np.add.at(endpoints,roots,1)
    original = regional_scope(tris,rows,kept,tucked,baseline,model,pose_weights)
    if original is None:
        return [],dict(original_seed=None,ranked_vertex_groups=0,choices=[])
    old_roots,old_core,_,_,old_audit = original
    ranked = sorted(np.flatnonzero(score>0.),key=lambda k:(-score[k],-endpoints[k],int(k)))
    selected,choices = [],[]
    if include_original:
        k = old_audit["seed_group"]
        selected.append(k)
        choices.append(dict(seed_group=k,score=float(score[k]),vertex_pose_hits=int(hits[k]),
            endpoint_hits=int(endpoints[k]),moving_groups=old_audit["moving_groups"],
            max_patch_jaccard=0.,outside_previous_patches=True,original=True))
    blocked = set(old_roots.tolist())
    cores = [set(old_core.tolist())]
    patches = [set(old_roots.tolist())]
    # First prefer distinct locations; allow overlap only as a second pass.
    for disjoint in (True,False):
        for k in ranked:
            k = int(k)
            if len(selected)>=count:
                break
            if k in selected or any(k in c for c in cores) or (disjoint and k in blocked):
                continue
            scope = regional_scope(tris,rows,kept,tucked,baseline,model,pose_weights,seed_group=k)
            roots,core,_,_,audit = scope
            patch = set(roots.tolist())
            overlap = max(len(patch & p)/max(1,len(patch | p)) for p in patches)
            if overlap>.75:
                continue
            selected.append(k)
            choices.append(dict(seed_group=k,score=float(score[k]),vertex_pose_hits=int(hits[k]),
                endpoint_hits=int(endpoints[k]),moving_groups=audit["moving_groups"],
                max_patch_jaccard=float(overlap),outside_previous_patches=bool(k not in blocked)))
            blocked.update(patch)
            cores.append(set(core.tolist()))
            patches.append(patch)
        if len(selected)>=count:
            break
    return selected,dict(original_seed=old_audit["seed_group"],ranked_vertex_groups=len(ranked),
                         choices=choices,requested=count,include_original=bool(include_original))


def normal_dot_gradient(verts, tris, direction):
    """Derivative of dot(unit triangle normal, fixed direction) by corner."""
    e1 = verts[tris[:,1]]-verts[tris[:,0]]
    e2 = verts[tris[:,2]]-verts[tris[:,0]]
    cross = np.cross(e1,e2)
    length = np.linalg.norm(cross,axis=1)
    normal = cross/np.maximum(length[:,None],1e-12)
    dot = np.einsum("ij,ij->i",normal,direction)
    q = (direction-dot[:,None]*normal)/np.maximum(length[:,None],1e-12)
    a,b = np.cross(e2,q),np.cross(q,e1)
    return dot,np.stack((-a-b,a,b),axis=1)


def fold_guard_rows(rest, posed, tris, moving, lap):
    """Tangent bands on the actual angular/local-deviation fold triggers.

    Baseline already violates many conditions. Use no-worse bounds there,
    and retain a small guard margin when it is available. This does not
    guarantee nonlinear fold preservation; full Metrics still decides.
    """
    from bench import Metrics
    flip_dot = -.1736
    cushion = .015
    n0 = Metrics.compute_face_normals(rest,tris)
    n1 = Metrics.compute_face_normals(posed,tris)
    d = np.einsum("ij,ij->i",n0,n1)
    valid = (Metrics.tri_areas(rest,tris)>Metrics.TRI_MIN_AREA) & (
             Metrics.tri_areas(posed,tris)>1e-4)
    touched = np.any(moving[tris],axis=1)
    sel = np.flatnonzero(valid & touched)
    dot, grad = normal_dot_gradient(posed,tris[sel],n0[sel])
    yield tris[sel],grad,np.minimum(0.,flip_dot+cushion-dot), "fold_rest_normal"

    a,b = Metrics._shared_tri_edge_pairs(tris)
    ok = valid[a] & valid[b]
    a,b = a[ok],b[ok]
    smooth = np.einsum("ij,ij->i",n0[a],n0[b])>.35
    pair_dot = np.einsum("ij,ij->i",n1[a],n1[b])
    kink_risk = (d[a] < flip_dot+cushion) | (d[b] < flip_dot+cushion)
    use = (smooth | kink_risk) & (touched[a] | touched[b])
    aa,bb = a[use],b[use]
    dot,grad_a = normal_dot_gradient(posed,tris[aa],n1[bb])
    _,grad_b = normal_dot_gradient(posed,tris[bb],n1[aa])
    floor = np.where(kink_risk[use],cushion,flip_dot+cushion)
    yield (np.concatenate((tris[aa],tris[bb]),axis=1),
           np.concatenate((grad_a,grad_b),axis=1),np.minimum(0.,floor-dot),
           "fold_dihedral")

    # A pre-existing bad angle can become a newly counted fold solely when
    # its local vertex deviation crosses .75. Preserve this third trigger.
    hazardous = np.zeros(len(tris),dtype=bool)
    crease = smooth & (pair_dot < flip_dot+cushion)
    hazardous[a[crease]] = True
    hazardous[b[crease]] = True
    kink = pair_dot < cushion
    hazardous[a[kink & (d[a] < flip_dot+cushion)]] = True
    hazardous[b[kink & (d[b] < flip_dot+cushion)]] = True
    vec = lap@(posed-rest)
    dev = np.linalg.norm(vec,axis=1)
    # Face is currently below the local-dev gate. Only these can become
    # newly counted folds solely due to changing local deviation.
    at_risk = hazardous & valid & (dev[tris].max(axis=1)<.75)
    vv = np.unique(tris[at_risk])
    vv = vv[dev[vv]>1e-8]
    # Restrict caller's Laplacian row (all neighbors, including fixed).
    for v in vv:
        r = lap.getrow(v)
        if not np.any(moving[r.indices]):
            continue
        ids = r.indices[None,:]
        grad = r.data[None,:,None]*(vec[v]/dev[v])[None,None,:]
        # Upper bound represented as a lower bound with negated gradient.
        yield ids,-grad,np.array([min(0.,dev[v]-.735)]),"fold_local_dev"


def spike_guard_rows(rest, posed, edge, moving, lap):
    """Tangent guards for both judge spike branches, not a nonlinear proof.

    The existing edge length bound covers ordinary stretched edges but
    misses the corner rule (2.5u, six times rest). Also prevent growth of
    local displacement deviation near its lower 2.5u trigger.
    """
    from bench import Metrics
    e = posed[edge[:,1]]-posed[edge[:,0]]
    l1 = np.linalg.norm(e,axis=1)
    l0 = np.linalg.norm(rest[edge[:,1]]-rest[edge[:,0]],axis=1)
    # Positive slack retains a small cushion; already hazardous edges
    # cannot grow in the tangent model. Zero remains feasible.
    good = (l1>1e-8) & np.any(moving[edge],axis=1)
    u = e[good]/l1[good,None]
    threshold = np.maximum(2.5,6.*np.maximum(l0[good],Metrics.SPIKE_REST_FLOOR))
    yield edge[good],np.stack((-u,u),axis=1),np.maximum(0.,threshold-.01-l1[good]),"spike_corner_edge"
    vec = lap@(posed-rest)
    dev = np.linalg.norm(vec,axis=1)
    # Existing componentwise Laplacian bounds imply ||delta dev|| <= .15*sqrt(3).
    # Below this band no new local-dev trigger is possible.
    for v in np.flatnonzero(dev >= 2.5-.15*np.sqrt(3.)-.01):
        r = lap.getrow(v)
        if not np.any(moving[r.indices]):
            continue
        grad = r.data[None,:,None]*(vec[v]/dev[v])[None,None,:]
        yield r.indices[None,:],grad,np.array([max(0.,2.5-.01-dev[v])]),"spike_local_dev"


def solve_guarded_lp(objective, matrix, rhs, bounds, initial, seconds):
    """Generate violated constraints against the complete original LP.

    Full objective and variable bounds are always present. No partial
    candidate is returned on timeout or an incomplete full-matrix audit.
    """
    active = np.asarray(initial,dtype=bool).copy()
    if active.shape != rhs.shape:
        raise ValueError("incorrect initial LP guard mask")
    deadline = time.perf_counter()+seconds
    rounds = []
    result = None
    dual = np.zeros(len(rhs))
    for _ in range(8):
        left = deadline-time.perf_counter()
        if left<=0.:
            break
        result = linprog(objective,A_ub=matrix[active],b_ub=rhs[active],
            bounds=bounds,method="highs-ipm",options={"time_limit":left})
        info = dict(rows=int(active.sum()),status=int(result.status),
                    elapsed_s=round(seconds-(deadline-time.perf_counter()),3))
        rounds.append(info)
        if not result.success or result.x is None:
            break
        violation = matrix@result.x-rhs
        if not np.isfinite(violation).all():
            raise ValueError("nonfinite regional LP residual")
        missing = (~active) & (violation>1e-7)
        info.update(added=int(missing.sum()),worst=float(violation.max(initial=0.)))
        if not np.any(missing):
            dual[active] = result.ineqlin.marginals
            return result,dual,rounds,True
        active |= missing
    return result,dual,rounds,False


def local_trial(verts, tris, rows, weights, model, kept, tucked, baseline, midline,
                *, pose_weights, max_seconds=45., fold_guard=False, seed_group=None, vertex_objective=False, anchors=None, reverse_witnesses=False, spike_guard=False, edge_repair=False):
    """Hard tangent LP in one patch. Return candidate and auditable status.

    For touched exterior samples preserve their H9b deficit or target floor.
    Excluded exterior samples retain the no-new-negative-distance floor.
    Tucked groups are already fixed by the caller. Rank reduction excludes
    nullspace drift. Per-slider component boxes imply the original vector caps.
    """
    start = time.perf_counter()
    group, cap, _ = model
    n = len(verts)
    zero = np.zeros((weights.shape[1], n, 3))
    scope = regional_scope(tris, rows, kept, tucked, baseline, model, pose_weights,seed_group=seed_group,edge_repair=edge_repair)
    if scope is None:
        return zero, dict(status="no_movable_residual", seconds=0.)
    roots, core, moving, limits, audit = scope
    _, _, vt = np.linalg.svd(weights, full_matrices=False)
    rank = int(np.linalg.matrix_rank(weights))
    if rank == 0:
        return zero, dict(audit, status="zero_pose_rank", seconds=0.)
    basis = vt[:rank].T
    coefficients = weights @ basis
    g = len(roots)
    dim = 3*g*rank
    lookup = np.full(n, -1, dtype=np.int32)
    lookup[roots] = np.arange(g)
    lookup = lookup[group]
    blocks, bounds, gains, gain_caps, gain_weights = [], [], [], [], []
    categories = {}
    category_blocks = []
    initial_blocks = []
    anchor = True
    if anchors is not None and (len(anchors)!=len(rows) or not any(anchors)):
        raise ValueError("invalid anchor schedule")
    touched_count = screened_count = vertex_gain_count = reverse_gain_count = 0
    reverse_gain_indices = []
    edge_gain_count = 0

    def spatial(ids, gradient):
        """Sparse dot-product of vertex vectors, merging shared group columns."""
        ix = lookup[np.asarray(ids)]
        grad = np.asarray(gradient, dtype=float)
        m = len(ix)
        valid = np.broadcast_to(ix[:,:,None] >= 0, grad.shape) & (grad != 0.)
        rr = np.broadcast_to(np.arange(m)[:,None,None], grad.shape)[valid]
        cc = np.broadcast_to(3*ix[:,:,None]+np.arange(3), grad.shape)[valid]
        return sparse.coo_matrix((grad[valid], (rr, cc)), shape=(m,3*g)).tocsr()

    def lift(mat, coeff):
        return sparse.hstack([mat*value for value in coeff], format="csr")

    def band(mat, lo, hi, key):
        lo = np.broadcast_to(lo, (mat.shape[0],))
        hi = np.broadcast_to(hi, (mat.shape[0],))
        for sign, v in ((1.,hi),(-1.,-lo)):
            valid = np.isfinite(v)
            if np.any(valid):
                blocks.append(sign*mat[valid])
                bounds.append(v[valid])
                if anchors is not None:
                    # Slider guards, all pose movement bounds and all gain
                    # rows remain. Start clearance with near-active anchors.
                    use = anchor or key in ("pose_midline","pose_trust_box")
                    initial_blocks.append((v[valid] <= .25) & use if key=="clearance_floor"
                                          else np.full(int(valid.sum()),use,dtype=bool))
                category_blocks.append((key,int(valid.sum())))
                categories[key] = categories.get(key,0)+int(valid.sum())

    # One row per component; box halfwidth cap/sqrt(3) is conservative.
    eye = sparse.eye(3*g, format="csr")
    for s, coeff in enumerate(basis):
        mat = lift(eye, coeff)
        box = np.repeat(limits[roots]/np.sqrt(3.),3)
        band(mat, -box, box, "slider_cap")
        lo, hi = midline["slider"]
        band(mat[::3], lo[s,roots], hi[s,roots], "slider_midline")

    tris = np.asarray(tris, dtype=np.int32)
    tri = tris
    edge = np.unique(np.sort(np.concatenate((tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]])),axis=1),axis=0)
    edge = edge[np.any(moving[edge],axis=1)]
    tri = tri[np.any(moving[tri],axis=1)]
    rest_len = np.linalg.norm(verts[edge[:,1]]-verts[edge[:,0]],axis=1)
    # First-order Laplacian bounds on correction, including stationary neighbors.
    all_edges = np.unique(np.sort(np.concatenate((tris[:,[0,1]],tris[:,[1,2]],tris[:,[2,0]])),axis=1),axis=0)
    adj = sparse.coo_matrix((np.ones(2*len(all_edges)),
        (np.concatenate((all_edges[:,0],all_edges[:,1])),np.concatenate((all_edges[:,1],all_edges[:,0])))),
        shape=(n,n)).tocsr()
    degree = np.asarray(adj.sum(axis=1)).ravel()
    lap = sparse.diags((degree>0).astype(float))-sparse.diags(1./np.maximum(degree,1.))@adj
    member = sparse.coo_matrix((np.ones(int(moving.sum())),
        (np.flatnonzero(moving),lookup[moving])),shape=(n,g)).tocsr()
    affected = moving | (np.asarray(adj@moving.astype(float)).ravel()>0.)
    lap_xyz = sparse.kron((lap@member)[affected],sparse.eye(3),format="csr")

    for i, ((idx, bary, normal, gap), coeff, base, keep, tuck, importance) in enumerate(
            zip(rows, coefficients, baseline, kept, tucked, pose_weights)):
        anchor = anchors is None or bool(anchors[i])
        touched = np.any(moving[idx] & (bary > 0.),axis=1)
        if np.any(touched & tuck):
            raise ValueError("tucked support not frozen")
        sel = np.flatnonzero(touched)
        if len(sel):
            mat = lift(spatial(idx[sel],bary[sel,:,None]*normal[sel,None,:]),coeff)
            sd = base["sd"][sel]
            floor = np.where(keep[sel], np.minimum(gap[sel],0.), np.minimum(-sd,0.))
            # Omit only provably redundant far-clear rows under the hard
            # posed component trust box. This is not a heuristic subsample.
            support = (bary[sel]*moving[idx[sel]]).sum(axis=1)
            worst_inward = .75*np.abs(normal[sel]).sum(axis=1)*support
            relevant = floor > -worst_inward-1e-9
            touched_count += len(sel)
            screened_count += int((~relevant).sum())
            band(mat[relevant],floor[relevant],np.inf,"clearance_floor")
            # Limited deterministic set of deep, confirmed core samples.
            # Progress auxiliaries are capped at reaching the skin, not
            # rewarded for unlimited outward movement.
            target = keep[sel] & base["confirmed"][sel] & np.any(
                np.isin(group[idx[sel]],core) & (bary[sel]>0.),axis=1)
            pick = np.flatnonzero(target & (sd < -1e-3) & (not edge_repair))
            if vertex_objective:
                # Optimize normalized progress on actual shallow vertex hits;
                # use a smaller secondary set of shallow face/edge samples.
                # All touched rows still retain the same hard floors.
                vpick = pick[sel[pick]<n]
                fpick = pick[sel[pick]>=n]
                for pp,share,is_vertex in ((vpick,.8,True),(fpick,.2,False)):
                    pp = pp[np.argsort(-sd[pp],kind="stable")[:32 if is_vertex else 16]]
                    if len(pp):
                        goal = -sd[pp]+.001
                        gains.append(mat[pp])
                        gain_caps.extend(goal.tolist())
                        gain_weights.extend((importance*share/len(pp)/np.maximum(goal,.05)).tolist())
                        if is_vertex:
                            vertex_gain_count += len(pp)
            else:
                pick = pick[np.argsort(sd[pick],kind="stable")[:32]]
                if len(pick):
                    gains.append(mat[pick])
                    gain_caps.extend((-sd[pick]+.001).tolist())
                    gain_weights.extend([importance/len(pick)]*len(pick))
        if reverse_witnesses and not edge_repair:
            witnesses = base["reverse_witnesses"]
            rid,rb,rn,depth,_ = witnesses
            pick = reverse_gain_selection(witnesses,group,core,moving)
            if len(pick):
                # For an interior closest point the signed plane distance
                # derivative is -normal dot barycentric cloth displacement.
                goal = depth[pick]+.001
                reverse_gain_indices.extend(range(len(gain_caps),len(gain_caps)+len(pick)))
                gains.append(lift(spatial(rid[pick],rb[pick,:,None]*rn[pick,None,:]),coeff))
                gain_caps.extend(goal.tolist())
                gain_weights.extend((importance*.5/len(pick)/np.maximum(goal,.05)).tolist())
                reverse_gain_count += len(pick)
        mat = lift(eye,coeff)
        # Keep one tangent step local (not a new per-slider cap).
        band(mat,-.75,.75,"pose_trust_box")
        lo, hi = midline["pose"]
        band(mat[::3],lo[i,roots],hi[i,roots],"pose_midline")
        band(lift(lap_xyz,coeff),-.15,.15,"laplacian_box")
        posed = base["posed"]
        e = posed[edge[:,1]]-posed[edge[:,0]]
        length = np.linalg.norm(e,axis=1)
        good = length > 1e-6
        u = e[good]/length[good,None]
        mat = lift(spatial(edge[good],np.stack((-u,u),axis=1)),coeff)
        # No increase of already overstretched edges; permit short edges up
        # to the judge threshold. First-order length only, not vector change.
        threshold = np.maximum(4.,3.*np.maximum(rest_len[good],.25))
        upper = np.maximum(0.,threshold-length[good])
        upper = np.minimum(upper,.2*length[good])
        band(mat,-.2*length[good],upper,"edge_length")
        if edge_repair:
            # Contract the most stress-amplified edges touching the core.
            # All existing clearance and distortion floors remain active.
            ee = edge[good]
            extra = edge_excess(ee,base)
            eligible = (extra > .25) & np.any(np.isin(group[ee],core),axis=1) & (
                group[ee[:,0]] != group[ee[:,1]])
            pick = np.flatnonzero(eligible)
            pick = pick[np.argsort(-extra[pick],kind="stable")[:16]]
            if len(pick):
                goal = np.minimum(extra[pick],.2*length[good][pick])
                gains.append(-mat[pick])
                gain_caps.extend(goal.tolist())
                # Absolute contraction, weighted toward full-weight poses.
                gain_weights.extend([importance/len(pick)]*len(pick))
                edge_gain_count += len(pick)
        e1 = posed[tri[:,1]]-posed[tri[:,0]]
        e2 = posed[tri[:,2]]-posed[tri[:,0]]
        cross = np.cross(e1,e2)
        area = np.linalg.norm(cross,axis=1)
        good = area > 1e-6
        norm = cross[good]/area[good,None]
        a = np.cross(e2[good],norm)
        b = np.cross(norm,e1[good])
        mat = lift(spatial(tri[good],np.stack((-a-b,a,b),axis=1)),coeff)
        band(mat,-.25*area[good],np.inf,"signed_area")
        if fold_guard:
            for ids,grad,lower,key in fold_guard_rows(verts,posed,tris,moving,lap):
                if len(ids):
                    band(lift(spatial(ids,grad),coeff),lower,np.inf,key)

        if spike_guard:
            for ids,grad,upper,key in spike_guard_rows(verts,posed,edge,moving,lap):
                if len(ids):
                    band(lift(spatial(ids,grad),coeff),-np.inf,upper,key)

    if not gains:
        return zero, dict(audit,status="no_target_rows",seconds=time.perf_counter()-start)
    # Maximize bounded progress on selected core samples. Add small L1 cost
    # on reduced coordinates as a deterministic preference for smaller edits.
    a = sparse.vstack(blocks,format="csr")
    rhs = np.concatenate(bounds)
    gain = sparse.vstack(gains,format="csr")
    k = len(gain_caps)
    z = sparse.csr_matrix
    ident = sparse.eye(dim,format="csr")
    aub = sparse.vstack((
        sparse.hstack((a,z((a.shape[0],k+dim)))),
        sparse.hstack((-gain,sparse.eye(k),z((k,dim)))),
        sparse.hstack(( ident,z((dim,k)),-ident)),
        sparse.hstack((-ident,z((dim,k)),-ident))),format="csr")
    bub = np.concatenate((rhs,np.zeros(k+2*dim)))
    objective = np.concatenate((np.zeros(dim),-np.asarray(gain_weights),np.full(dim,.002)))
    if not np.isfinite(aub.data).all() or not np.isfinite(bub).all():
        raise ValueError("nonfinite regional constraint")
    variable_bounds = [(None,None)]*dim+[(0.,float(v)) for v in gain_caps]+[(0.,None)]*dim
    complete = True
    if anchors is None:
        result = linprog(objective,A_ub=aub,b_ub=bub,bounds=variable_bounds,
                         method="highs",options={"time_limit":max_seconds})
        if result.success:
            marginals = result.ineqlin.marginals
    else:
        initial = np.concatenate(initial_blocks+[np.ones(k+2*dim,dtype=bool)])
        result,marginals,rounds,complete = solve_guarded_lp(
            objective,aub,bub,variable_bounds,initial,max_seconds)
        audit.update(method="highs-ipm",constraint_rounds=rounds,
                     all_guards_checked=complete,initial_rows=int(initial.sum()))
        if result is None:
            return zero,dict(audit,status="lp_no_time",seconds=time.perf_counter()-start)
    audit.update(rank=rank,variables=dim,gain_rows=k,inequalities=aub.shape[0],
                 nonzeros=aub.nnz,constraints=categories,touched_rows=touched_count,
                 redundant_clearance_rows=screened_count,lp_status=int(result.status),
                 message=str(result.message),seconds=time.perf_counter()-start,fold_guard=bool(fold_guard),
                 vertex_objective=bool(vertex_objective),vertex_gain_rows=vertex_gain_count,reverse_gain_rows=reverse_gain_count,
                 edge_gain_rows=edge_gain_count)
    if not result.success or result.x is None:
        return zero, dict(audit,status="lp_not_solved")
    if not complete:
        return zero,dict(audit,status="constraint_generation_incomplete")
    residual = bub-aub@result.x
    err = float(np.maximum(-residual,0.).max(initial=0.))
    # Dual magnitudes use different units across categories and can be
    # non-unique: diagnostic indications of active limits, not certificates.
    diagnostics = {}
    offset = 0
    for key,count in category_blocks:
        sl = residual[offset:offset+count]
        dual = np.abs(marginals[offset:offset+count])
        info = diagnostics.setdefault(key,dict(rows=0,tight=0,nonzero_duals=0,abs_dual_sum=0.))
        info["rows"] += count
        info["tight"] += int((sl<=1e-6).sum())
        info["nonzero_duals"] += int((dual>1e-7).sum())
        info["abs_dual_sum"] += float(dual.sum())
        offset += count
    audit["binding_diagnostics"] = diagnostics
    audit["fold_guard"] = bool(fold_guard)
    audit["spike_guard"] = bool(spike_guard)
    audit["weighted_gain_cap"] = float(np.dot(gain_weights,gain_caps))
    if reverse_gain_indices:
        ri = np.asarray(reverse_gain_indices)
        audit["reverse_weighted_gain_cap"] = float(np.dot(np.asarray(gain_weights)[ri],np.asarray(gain_caps)[ri]))
        audit["reverse_weighted_gain"] = float(np.dot(np.asarray(gain_weights)[ri],result.x[dim+ri]))
    x = result.x[:dim].reshape(rank,g,3)
    candidate = zero.copy()
    candidate[:,roots,:] = np.einsum("sr,rgc->sgc",basis,x)
    candidate = candidate[:,group,:]
    max_cap = float(np.maximum(np.linalg.norm(candidate,axis=2)-limits[None,:],0.).max(initial=0.))
    audit.update(max_linear_violation=err,cap_violation=max_cap,
        progress=float(np.dot(gain_weights,result.x[dim:dim+k])),
        max_delta=float(np.linalg.norm(candidate,axis=2).max(initial=0.)))
    if err > 1e-6 or max_cap > 1e-6 or not np.isfinite(candidate).all():
        return zero,dict(audit,status="linear_audit_failed")
    return candidate,dict(audit,status="candidate" if audit["max_delta"]>1e-7 else "no_progress")

