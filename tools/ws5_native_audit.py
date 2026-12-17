"""Check the serialized outfit and render untextured, z-tested comparison panels."""
from pathlib import Path
import struct
import zlib
import xml.etree.ElementTree as ET

import numpy as np
from scipy.ndimage import label

import ws5_native
from ws5_surface_audit import raster_depth, grid_for

COLUMNS = ("rest", "pre_stress", "h9b_reference", "h9b_native", "p7b_native", "p7c_native")
ANGLES = (0., 28.)


def write_png(path, rgb):
    """RGB PNG using the standard library (no Pillow dependency on owner PC)."""
    rgb = np.ascontiguousarray(rgb, dtype=np.uint8)
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("Expected RGB image")
    h,w = rgb.shape[:2]
    def chunk(name,data):
        return struct.pack(">I",len(data))+name+data+struct.pack(">I",zlib.crc32(name+data)&0xffffffff)
    data = b"".join(b"\0"+row.tobytes() for row in rgb)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
                           chunk(b"IDAT",zlib.compress(data,6))+chunk(b"IEND",b""))


def project(v, degrees):
    """Reference +Y view; positive elevation looks down from +Z."""
    v=np.asarray(v,dtype=float)
    a=np.deg2rad(degrees)
    c,s=np.cos(a),np.sin(a)
    return np.column_stack((v[:,0],c*v[:,1]+s*v[:,2],-s*v[:,1]+c*v[:,2]))


def join_meshes(meshes):
    vs,ts,offset=[],[],0
    for v,t in meshes:
        vs.append(v)
        ts.append(t+offset)
        offset+=len(v)
    return (np.concatenate(vs),np.concatenate(ts)) if vs else (np.empty((0,3)),np.empty((0,3),dtype=int))


def shade(v,t,ids,base):
    if not len(t):
        return np.zeros((*ids.shape,3),dtype=np.uint8)
    p=v[t]
    n=np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0])
    n/=np.maximum(np.linalg.norm(n,axis=1)[:,None],1e-12)
    light=np.array([-.26,.86,.44])
    intensity=.40+.60*np.abs(n@light)
    col=np.asarray(base)[None,:]*intensity[:,None]
    return np.clip(col[np.maximum(ids,0)],0,255).astype(np.uint8)


def prepare_render_body(body,grid):
    """Cache the depth/colour buffers for one body on one camera grid."""
    bd,bi=raster_depth(*body,*grid)
    bvalid=bi>=0
    img=np.full((*bi.shape,3),[32,35,40],dtype=np.uint8)
    img[bvalid]=shade(*body,bi,[213,205,192])[bvalid]
    return bd,bi,img


def render(body,cloth,grid,front_faces,spacing,*,prepared_body=None):
    x,z=grid
    bd,bi,body_rgb=prepare_render_body(body,grid) if prepared_body is None else prepared_body
    cd,ci=raster_depth(*cloth,x,z)
    bvalid=bi>=0
    cvalid=ci>=0
    cvis=cvalid & (~bvalid | (cd>=bd))
    img=body_rgb.copy()
    img[cvis]=shade(*cloth,ci,[76,164,170])[cvis]
    front=cvalid&front_faces[np.maximum(ci,0)] if len(front_faces) else np.zeros_like(cvalid)
    # Row span only where source-front cloth occurs on both sides of midline.
    # Count body showing in that span, distinguishing missing front cloth
    # from cloth behind body. A designed slit may contribute; compare rest.
    bracket=np.zeros_like(front)
    for j,row in enumerate(front):
        ids=np.flatnonzero(row)
        if len(ids)>1 and x[ids[0]]<0<x[ids[-1]]:
            bracket[j,ids[0]:ids[-1]+1]=True
    central=bracket&(np.abs(x)[None,:]<=4.5)&bvalid
    exposed=central&~cvis
    buried=exposed&front
    uncovered=exposed&~front
    components,num=label(exposed)
    counts=np.bincount(components.ravel(),minlength=num+1)
    counts[0]=0
    def area(mask): return round(float(np.count_nonzero(mask))*spacing**2,3)
    return img[::-1],dict(central_exposed_area=area(exposed),
        buried_front_cloth_area=area(buried),missing_front_cloth_area=area(uncovered),
        largest_exposed_patch=round(float(counts.max(initial=0))*spacing**2,3),
        projected_cloth_area=area(cvalid),visible_cloth_area=area(cvis))


def prepare_panel_bodies(bodies,angle,grid):
    """One raster per distinct body object, local to this pose and camera.

    Keep the original tuple identity as the cache key; do not share across
    poses or grids. The renderer copies the RGB buffer before drawing cloth.
    """
    prepared={}
    for b in bodies:
        if id(b) not in prepared:
            projected=(project(b[0],angle),b[1])
            prepared[id(b)]=(projected,prepare_render_body(projected,grid))
    return prepared


def atlas(rows,path):
    """Uniform cell sizes, consistent scale; black border separates panels."""
    h=max(im.shape[0] for row in rows for im in row)
    w=max(im.shape[1] for row in rows for im in row)
    gap=6
    canvas=np.full((len(rows)*(h+gap)+gap,len(COLUMNS)*(w+gap)+gap,3),[12,14,18],dtype=np.uint8)
    for j,row in enumerate(rows):
        for i,im in enumerate(row):
            a=gap+j*(h+gap)+(h-im.shape[0])//2
            b=gap+i*(w+gap)+(w-im.shape[1])//2
            canvas[a:a+im.shape[0],b:b+im.shape[1]]=im
    # Integer 2x magnification for easier inspection of fine triangles.
    write_png(path,np.repeat(np.repeat(canvas,2,axis=0),2,axis=1))


def load_outfit(converted,capture,bench,converter,morph):
    """Load exact converted OSP/NIF/OSD target and all recognized body pieces."""
    bs=Path(converted)/"CalienteTools"/"BodySlide"
    matches=[]
    for osp in sorted((bs/"SliderSets").rglob("*.osp")):
        for ss in ET.parse(osp).getroot().findall("SliderSet"):
            if any(sh.get("target")==capture["target"] and sh.text==capture["shape"] for sh in ss.findall("Shape")):
                matches.append(ss)
    if len(matches)!=1:
        raise ValueError("Expected exactly one serialized outfit matching target")
    ss=matches[0]
    ref=capture["ref"]
    folder=converter._slash(ss.findtext("DataFolder"))
    source=converter._slash(ss.findtext("SourceFile"))
    root=bs/"ShapeData"
    nif=morph.pynifly.NifFile(str(root/folder/source))
    shapes={s.name:s for s in nif.shapes}
    cache={}
    body,cloth=[],None
    active_zaps=[]
    choices=bench.load_zap_choices()
    targets={}
    for sh in ss.findall("Shape"):
        target,shape=sh.get("target"),sh.text
        if shape not in shapes:
            continue
        v,_,t,xf=morph.extract_shape_data(shapes[shape],ref_tree=ref.base_tree)
        if not len(v) or not len(t):
            continue
        is_target=target==capture["target"] and shape==capture["shape"]
        is_body=converter.is_body_part_name(target,shape) or morph.is_reference_body_shape(v,ref.base_tree) or (
            len(v)==len(ref.base_verts) and float(np.max(np.linalg.norm(v-ref.base_verts,axis=1)))<.1)
        if not is_target and not is_body:
            continue
        fields=bench._read_osp_shape_deltas(ss,str(root),folder,target,len(v),xf,None,cache)
        # Zaps alter triangle visibility, not vertex displacements.
        for sl in ss.findall("Slider"):
            if sl.get("zap","false").lower()=="true":
                fields.pop(sl.get("name"),None)
        item=dict(name=shape,target=target,v=v,t=t,xf=xf,fields=fields,zap=np.zeros(len(v),dtype=bool))
        targets[target]=item
        if is_target:
            cloth=item
        elif is_body:
            body.append(item)
    if cloth is None:
        raise ValueError("Serialized target not found in NIF")
    # Apply the same default/override zap selection as Bench, to actual body and cloth.
    for sl in ss.findall("Slider"):
        if sl.get("zap","false").lower()!="true":
            continue
        name=sl.get("name","")
        key=(ss.get("name",""),name)
        default=max(float(sl.get("big","0") or 0),float(sl.get("small","0") or 0))>=50
        if not choices.get(key,default):
            continue
        active_zaps.append(name)
        for d in sl.findall("Data"):
            target=d.get("target")
            if target not in targets:
                continue
            item=targets[target]
            refblock=ws5_native.block_ref(root,ss,d)
            if refblock is None:
                continue
            path,block=refblock
            if not path.is_file():
                continue
            _,blocks=morph.read_osd(str(path))
            if block in blocks:
                idx,dlt=blocks[block]
                mags=np.linalg.norm(dlt,axis=1)
                idx=idx[mags>1e-6] if np.any(mags>1e-6) else idx
                item["zap"][idx[idx<len(item["v"])]]=True
    for item in targets.values():
        item["t_active"]=item["t"][~item["zap"][item["t"]].any(axis=1)]
    defaults={sl.get("name"):float(sl.get("big","0") or 0) for sl in ss.findall("Slider")
              if sl.get("name") and sl.get("zap","false").lower()!="true" and float(sl.get("big","0") or 0)!=0}
    return cloth,body,dict(sliderset=ss.get("name"),source_nif=source,active_zaps=active_zaps,
        nonzero_unspecified_defaults=defaults,body_shapes=[dict(shape=b["name"],vertices=len(b["v"]),
        active_triangles=len(b["t_active"]),zapped_vertices=int(b["zap"].sum())) for b in body],
        cloth_zapped_vertices=int(cloth["zap"].sum()))


def run(converted,capture,bench,converter,morph,directory,spacing=.20):
    cloth,parts,info=load_outfit(converted,capture,bench,converter,morph)
    ref,sg,stages,schedule=capture["ref"],capture["sg"],capture["stages"],capture["schedule"]
    stack=morph.stack_weighted_deltas
    if not np.array_equal(cloth["t"],sg.tris) or not np.allclose(cloth["v"],sg.verts,atol=1e-5,rtol=0):
        raise ValueError("Serialized target geometry differs from observer")
    tris=cloth["t_active"]
    if not len(tris):
        raise ValueError("All target triangles zapped")
    front_faces=cloth["v"][tris,1].mean(axis=1)>=-.5
    # Keep serialized baseline fields; quantize only candidate changed fields exactly
    # as native preview does. Unchanged native sliders retain their disk values.
    native_stages={"h9b":cloth["fields"]}
    for k in ("pre_stress","p7b","p7c"):
        f=dict(cloth["fields"])
        for s,new in stages[k].items():
            if s in stages["h9b"] and np.array_equal(stages["h9b"][s],new):
                continue
            idx,d=morph.sparse_osd_from_dense(morph.apply_xf_deltas(new,cloth["xf"],invert=True))
            f[s]=morph.apply_xf_deltas(morph.dense_delta_from_osd_block(len(new),idx,d),cloth["xf"])
        native_stages[k]=f
    fallback=not parts
    rows,records,row_names=[],{},[]
    def body_mesh(w):
        if fallback:
            return ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts),ref.base_tri_arr
        return join_meshes([(b["v"]+stack(b["fields"],w,b["v"]),b["t_active"]) for b in parts])
    rest_body=body_mesh({})
    for p in schedule:
        name,w=p["pose_key"],p["weights"]
        ref_body=(ref.base_verts+stack(ref.body_eval_deltas,w,ref.base_verts),ref.base_tri_arr)
        actual_body=body_mesh(w)
        v={k:cloth["v"]+stack(f,w,cloth["v"]) for k,f in native_stages.items()}
        expected=sg.verts+stack(stages["h9b"],w,sg.verts)
        errors=np.linalg.norm(v["h9b"]-expected,axis=1)
        rec=dict(cloth_serialized_max_error=round(float(errors.max(initial=0)),6),
                 cloth_serialized_rms_error=round(float(np.sqrt(np.mean(errors**2))),6),
                 explicit_pose_sliders=len(w),views={})
        for angle in ANGLES:
            bodies=[rest_body,actual_body,ref_body,actual_body,actual_body,actual_body]
            positions=[cloth["v"],v["pre_stress"],expected,v["h9b"],v["p7b"],v["p7c"]]
            transformed=[project(q,angle) for q in positions]
            grid=grid_for(transformed,spacing)
            row,view=[],{}
            prepared=prepare_panel_bodies(bodies,angle,grid)
            for key,b,q in zip(COLUMNS,bodies,transformed):
                projected,buffer=prepared[id(b)]
                im,metrics=render(projected,(q,tris),grid,front_faces,spacing,prepared_body=buffer)
                row.append(im)
                view[key]=metrics
            # Compare body depth directly in the H9b garment's projected center.
            # Exclude rays where either surface is absent, and report those separately.
            x,z=grid
            rd,ri,_=prepared[id(ref_body)][1]
            ad,ai,_=prepared[id(actual_body)][1]
            _,ci=raster_depth(transformed[3],tris,x,z)
            roi=(ci>=0)&(np.abs(x)[None,:]<=4.5)
            common=roi&(ri>=0)&(ai>=0)
            diff=ad[common]-rd[common]
            view["body_center_depth_comparison"]=dict(
                common_area=round(float(common.sum())*spacing**2,3),
                reference_only_area=round(float((roi&(ri>=0)&(ai<0)).sum())*spacing**2,3),
                native_only_area=round(float((roi&(ri<0)&(ai>=0)).sum())*spacing**2,3),
                native_minus_reference_median=round(float(np.median(diff)),4) if len(diff) else None,
                native_minus_reference_max=round(float(diff.max()),4) if len(diff) else None,
                max_absolute_depth_difference=round(float(np.abs(diff).max()),4) if len(diff) else None)
            rows.append(row)
            row_names.append(f"{name} / +Y elevation {angle:g}")
            rec["views"][str(int(angle))]=view
        records[name]=rec
    target=Path(directory)/"native_visibility_atlas.png"
    atlas(rows,target)
    return dict(reason="native_visibility_audit_only",native=info,reference_body_fallback=fallback,
                columns=list(COLUMNS),rows=row_names,atlas=str(target),spacing=spacing,
                limitation="Explicit resolved pose weights; unspecified non-zap sliders zero; Bench zap choices; geometry only, no textures, material culling, or other clothing shapes.",
                poses_native=records)
