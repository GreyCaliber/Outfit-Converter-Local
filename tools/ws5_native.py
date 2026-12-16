"""Isolated BodySlide preview export; never changes the original or installed mods."""
from pathlib import Path, PurePosixPath
import json
import shutil
import xml.etree.ElementTree as ET

import numpy as np


def safe_relative(root, value):
    value = value.replace("\\","/")
    rel = PurePosixPath(value)
    if not value or rel.is_absolute() or ":" in value or ".." in rel.parts:
        raise ValueError("Unsafe BodySlide path: "+value)
    out = root.joinpath(*rel.parts).resolve()
    if not out.is_relative_to(root.resolve()):
        raise ValueError("BodySlide path escapes ShapeData")
    return out


def block_ref(root, sset, data):
    text = (data.text or "").strip().replace("\\","/")
    if "/" not in text:
        return None
    file,name = text.rsplit("/",1)
    if not name:
        raise ValueError("Empty OSD block name")
    return safe_relative(root, sset.findtext("DataFolder","")+"/"+file),name


def plan_patch(bs, capture, io):
    """Resolve the exact target and verify baseline OSD values before patching."""
    root = bs/"ShapeData"
    matches, refs = [], {}
    for osp in sorted((bs/"SliderSets").rglob("*.osp")):
        for sset in ET.parse(osp).getroot().findall("SliderSet"):
            if any(sh.get("target")==capture["target"] and sh.text==capture["shape"]
                   for sh in sset.findall("Shape")):
                matches.append(sset)
            for slider in sset.findall("Slider"):
                for data in slider.findall("Data"):
                    ref = block_ref(root,sset,data)
                    if ref is not None:
                        refs[ref] = refs.get(ref,0)+1
    if len(matches)!=1:
        raise ValueError("Expected exactly one converted SliderSet matching preview target")
    sset = matches[0]
    changed, cache = [], {}
    for name,old,new in zip(capture["names"],capture["legacy"],capture["candidate"]):
        if np.array_equal(old,new):
            continue
        sliders = [sl for sl in sset.findall("Slider") if sl.get("name")==name]
        if len(sliders)!=1 or sliders[0].get("invert","false").lower()=="true":
            raise ValueError("Missing, ambiguous or inverted preview slider: "+name)
        data = [d for d in sliders[0].findall("Data") if d.get("target")==capture["target"]]
        if len(data)!=1:
            raise ValueError("Ambiguous preview Data for "+name)
        ref = block_ref(root,sset,data[0])
        if ref is None or refs.get(ref)!=1:
            raise ValueError("Missing/shared preview OSD block for "+name)
        path,block = ref
        if not path.is_file():
            raise ValueError("Missing converted OSD: "+str(path))
        if path not in cache:
            cache[path] = io.read_osd(str(path))
        version,blocks = cache[path]
        if block not in blocks:
            raise ValueError("Missing converted OSD block: "+block)
        if len(old)>=65535 or old.shape!=new.shape or not np.isfinite(new).all():
            raise ValueError("Invalid candidate geometry")
        before = io.sparse_osd_from_dense(io.apply_xf_deltas(old,capture["xf"],invert=True))
        baseline = blocks[block]
        if not (np.array_equal(before[0],baseline[0]) and np.array_equal(before[1],baseline[1])):
            raise ValueError("Serialized H9b differs from observed anchor: "+name)
        after = io.sparse_osd_from_dense(io.apply_xf_deltas(new,capture["xf"],invert=True))
        if np.array_equal(after[0],baseline[0]) and np.array_equal(after[1],baseline[1]):
            continue
        if not len(after[0]):
            raise ValueError("Candidate would empty an existing OSD block: "+name)
        blocks[block] = after
        changed.append(name)
    if not changed:
        raise ValueError("No serialized candidate changes")
    return cache,changed,sset.get("name")


def export_native(converted, directory, capture, io):
    """Export two mutually exclusive MO2 mod folders from a temporary conversion.

    The diagnostic candidate may have failed quality gates. Require exact
    anchor, unique block ownership and round-trip equality before publishing.
    """
    converted,directory = Path(converted),Path(directory)
    source = converted/"CalienteTools"/"BodySlide"
    if not source.is_dir():
        raise ValueError("Converted BodySlide workspace missing")
    baseline = directory/"WS5_H9b_BASELINE"
    candidate = directory/("WS5_SolverV2_"+(
        "SHADOW_ACCEPTED" if capture and capture["accepted"] else "REJECTED"))
    directory.mkdir(exist_ok=False)
    shutil.copytree(source,baseline/"CalienteTools"/"BodySlide")
    manifest = dict(baseline=str(baseline),candidate=None,accepted=False,
                    note="MO2: enable exactly one preview at a time; do not build into the live game output.")
    if capture:
        cache,changed,sset = plan_patch(source,capture,io)
        # Never expose an incomplete candidate folder.
        stage = directory/"_candidate_staging"
        try:
            dst = stage/"CalienteTools"/"BodySlide"
            shutil.copytree(source,dst)
            for path,(version,blocks) in cache.items():
                output = dst/path.relative_to(source.resolve())
                io.write_osd(str(output),blocks,version=version)
                v,check = io.read_osd(str(output))
                if v!=version or check.keys()!=blocks.keys() or any(
                    not (np.array_equal(check[k][0],blocks[k][0]) and
                         np.array_equal(check[k][1],blocks[k][1])) for k in blocks):
                    raise ValueError("Candidate OSD round-trip verification failed")
            stage.rename(candidate)
        except BaseException:
            shutil.rmtree(stage,ignore_errors=True)
            raise
        manifest.update(candidate=str(candidate),accepted=capture["accepted"],
            trial=capture["key"],sliderset=sset,target=capture["target"],modified_sliders=changed)
    (directory/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    return manifest
