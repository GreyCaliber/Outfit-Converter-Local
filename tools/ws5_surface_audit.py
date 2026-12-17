"""Read-only front-view visibility audit, independent of collision judge counts.

Orthographic +Y view in reference coordinates (MorphEngine's front convention).
Depth-test the actual posed triangles, not vertices or nearest-triangle witnesses.
This is a geometric proxy for the owner's screenshots, not a textured renderer.
"""
import numpy as np
from scipy.ndimage import label


def raster_depth(verts, tris, x, z):
    """Nearest +Y surface and source face ID at fixed pixel centers.

    No backface culling: BodySlide material/culling state is not available here.
    Each triangle is visited only over its projected pixel bounding box.
    """
    v = np.asarray(verts, dtype=float)[np.asarray(tris, dtype=int)]
    depth = np.full((len(z), len(x)), -np.inf)
    owner = np.full(depth.shape, -1, dtype=np.int32)
    dx, dz = x[1]-x[0], z[1]-z[0]
    # Cull triangles wholly outside the fixed projection before Python iteration.
    projected = v[:,:,[0,2]]
    low,high = projected.min(axis=1),projected.max(axis=1)
    hits = np.flatnonzero(np.all(high >= [x[0],z[0]],axis=1)&
                          np.all(low <= [x[-1],z[-1]],axis=1))
    for face in hits:
        p = v[face]
        a, b, c = p[:, [0, 2]]
        u, w = b-a, c-a
        det = u[0]*w[1]-u[1]*w[0]
        if abs(det) < 1e-12:
            continue
        lo = np.ceil((p[:, [0, 2]].min(axis=0)-[x[0], z[0]])/[dx,dz]-1e-9).astype(int)
        hi = np.floor((p[:, [0, 2]].max(axis=0)-[x[0], z[0]])/[dx,dz]+1e-9).astype(int)+1
        i0,j0 = np.maximum(lo,0)
        i1,j1 = np.minimum(hi,[len(x),len(z)])
        if i1<=i0 or j1<=j0:
            continue
        xx = x[None,i0:i1]-a[0]
        zz = z[j0:j1,None]-a[1]
        s = (xx*w[1]-zz*w[0])/det
        t = (u[0]*zz-u[1]*xx)/det
        inside = (s>=-1e-8)&(t>=-1e-8)&(s+t<=1+1e-8)
        y = p[0,1]+s*(p[1,1]-p[0,1])+t*(p[2,1]-p[0,1])
        dest = depth[j0:j1,i0:i1]
        closer = inside & (y>dest)
        dest[closer] = y[closer]
        owner[j0:j1,i0:i1][closer] = face
    return depth,owner


def grid_for(positions, spacing=.20, max_pixels=250000):
    """Shared pixel grid, aligned to origin; fail rather than silently undersample."""
    lo = np.min([v[:,[0,2]].min(axis=0) for v in positions],axis=0)
    hi = np.max([v[:,[0,2]].max(axis=0) for v in positions],axis=0)
    a = np.floor(lo/spacing).astype(int)-1
    b = np.ceil(hi/spacing).astype(int)+2
    if int(np.prod(b-a))>max_pixels:
        raise ValueError("Visibility audit grid exceeds pixel budget")
    return tuple((np.arange(start,end)+.5)*spacing for start,end in zip(a,b))


def visibility(body,cloth,front_faces,eps):
    bd,_ = body
    cd,face = cloth
    footprint = face>=0
    # Ignore projection of rest-back material (would naturally be hidden by body).
    front = footprint & front_faces[np.maximum(face,0)]
    delta = np.full(bd.shape,-np.inf)
    both = front & np.isfinite(bd)
    delta[both] = bd[both]-cd[both]
    return front, front & (delta>eps), delta


def region_summary(front,hidden,delta,x,z,region,spacing):
    n = int((front&region).sum())
    bad = hidden&region
    count = int(bad.sum())
    components,num = label(bad)  # edge-connected projected pixels
    counts = np.bincount(components.ravel(),minlength=num+1)
    counts[0] = 0
    biggest = int(counts.argmax())
    largest = int(counts[biggest])
    out = dict(cloth_area=round(n*spacing**2,3),hidden_area=round(count*spacing**2,3),
               hidden_pct=round(100*count/max(n,1),2),
               largest_hidden_patch=round(largest*spacing**2,3),
               max_occlusion_depth=round(float(delta[bad].max(initial=0.)),3))
    if largest:
        j,i = np.where(components==biggest)
        out["largest_patch_xz_bounds"] = [round(float(x[i.min()]),2),round(float(z[j.min()]),2),
                                         round(float(x[i.max()]),2),round(float(z[j.max()]),2)]
    return out


def audit(engine,sg,stages,schedule,stack,*,spacing=.20,eps=.06):
    if not len(sg.tris):
        raise ValueError("Visibility audit needs faces")
    ref = engine.ref
    # Same front-chest half-space as MorphEngine. Select source material, not
    # current y, so moving front cloth behind the body cannot evade measurement.
    front_faces = np.asarray(sg.verts)[sg.tris,1].mean(axis=1)>=-.5
    report = {}
    for p in schedule:
        w = p["weights"]
        posed = {k:sg.verts+stack(f,w,sg.verts) for k,f in stages.items()}
        x,z = grid_for(list(posed.values()),spacing)
        body = ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts)
        body_depth = raster_depth(body,ref.base_tri_arr,x,z)
        views = {k:visibility(body_depth,raster_depth(v,sg.tris,x,z),front_faces,eps)
                 for k,v in posed.items()}
        reference,baseline_hidden,_ = views["h9b"]
        center = np.broadcast_to(np.abs(x[None,:])<=4.5,reference.shape)
        full = np.ones_like(reference)
        record = {}
        for k,(front,hidden,depth) in views.items():
            row = dict(front=region_summary(front,hidden,depth,x,z,full,spacing),
                       center=region_summary(front,hidden,depth,x,z,center,spacing))
            # Do not reward just moving a previously covered region away.
            body_present = np.isfinite(body_depth[0])
            baseline_clear = reference & ~baseline_hidden & body_present
            baseline_occluded = reference & baseline_hidden
            row["center_baseline_hidden_now_clear"] = round(float((baseline_occluded&center&front&~hidden).sum())*spacing**2,3)
            row["center_baseline_clear_now_hidden_or_uncovered"] = round(float((baseline_clear&center&(hidden|~front)).sum())*spacing**2,3)
            row["center_baseline_footprint_lost"] = round(float((reference&center&~front).sum())*spacing**2,3)
            record[k] = row
        report[p["pose_key"]] = record
    return dict(reason="front_visibility_audit_only",spacing=spacing,depth_threshold=eps,
                view="+Y orthographic, front source material y>=-0.5, center |x|<=4.5",
                visibility=report)
