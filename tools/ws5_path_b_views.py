"""Matched orthographic views of recorded Path B native arrays. No converter imports."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

if __package__:
    from .ws5_surface_audit import raster_depth
else:
    from ws5_surface_audit import raster_depth


COLUMNS = ("H9b", "pre", "C4b", "L7")
VIEWS = {
    "Steel": ("Breastplate (Bouncy)", "WinterOnBustierExact@1"),
    "Queen": ("QueenMarika_Dress", "PlusOnBaphomet@0.7"),
    "Blades": ("B1", "WinterOnBustierExact@1"),
    "Nordic": ("T3", "BustierXL@0.6"),
}
W, H = 470, 360
LABELS = {
    "Steel": ("13-steel-breastplate-winter-exact", "Steel breastplate"),
    "Queen": ("14-queen-marika-plus-070", "Queen Marika dress"),
    "Blades": ("15-blades-b1-winter-exact", "Blades B1"),
    "Nordic": ("16-nordic-carved-t3-bustierxl-060", "Nordic Carved T3"),
}


def project(v, angle):
    a = np.deg2rad(angle)
    c, s = np.cos(a), np.sin(a)
    return v @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]])


def layer(v, tri, x, z, color):
    depth, owner = raster_depth(v, tri, x, z)
    a, b, c = v[tri].transpose(1, 0, 2)
    n = np.cross(b-a, c-a)
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1.e-10)
    intensity = .38 + .62 * abs(n @ [-.36, .78, .51])
    pixels = (np.array(color) * intensity[:, None]).astype("uint8")[owner]
    pixels[owner < 0] = [20, 28, 40]
    return depth, owner, pixels


def font(size):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def render(name, pose, variants, dest):
    base = variants["pre"]
    for data in variants.values():
        for k in ("rest", "tri", "body", "body_tri", "active"):
            if not np.array_equal(data[k], base[k]):
                raise ValueError(f"{name} unmatched {k}")
    sheet = Image.new("RGB", (4*(W+4)+12, 3*(H+36)+106), "#0c1422")
    draw = ImageDraw.Draw(sheet)
    draw.text((14, 9), f"{LABELS[name][1]}    /    {pose}    /    Native geometry", font=font(26), fill="white")
    draw.text((14, 44), "Teal garment    /    grey reference body    /    same camera and scale within each row",
              font=font(17), fill="#bcc7d8")
    for i, title in enumerate(("H9b", "Pre-ASC", "C4b", "L7")):
        draw.text((14+i*(W+4), 76), title, font=font(21), fill="#77ddd4")
    tri = base["tri"][base["active"][base["tri"]].all(1)]
    for j, (angle, label) in enumerate(((0, "Front (+Y)"), (90, "Side (+X)"),
                                      (0, "Front (+Y)    /    signed gap change from H9b"))):
        top = 105+j*(H+36)
        if name == "Blades" and j == 1:
            angle, label = 55, "Oblique (+55 degrees)    /    garment only"
        show_body = j < 2 and not (name == "Blades" and j == 1)
        pts = [project(variants[k]["garment"], angle) for k in COLUMNS]
        cloud = np.concatenate([v[base["active"]][:, [0, 2]] for v in pts])
        lo, hi = cloud.min(0), cloud.max(0)
        if name == "Queen":
            lo[1], hi[1] = 58, 91
        step = max((hi-lo)/[W-48, H-38])
        mid = (hi+lo)/2
        x = mid[0] + step*(np.arange(W)-(W-1)/2)
        z = mid[1] + step*(np.arange(H)-(H-1)/2)
        if show_body:
            bd, _, bg = layer(project(base["body"], angle), base["body_tri"], x, z, [191, 194, 204])
        elif j == 2:
            label += "    /    orange +1u or more, blue -1u or less, grey unchanged    /    garment only"
        if name == "Queen" and j != 1:
            label += "    /    projected IDs (may be occluded)"
        draw.text((14, top+5), label, font=font(17), fill="#c8d4e4")
        for i, (k, v) in enumerate(zip(COLUMNS, pts)):
            d, face, rgb = layer(v, tri, x, z, [72, 193, 184])
            if show_body:
                rgb[d <= bd] = bg[d <= bd]
            elif j == 2:
                delta = (variants[k]["signed"] - variants["H9b"]["signed"])[tri].mean(1)
                scale = np.minimum(abs(delta), 1)[:, None]
                tint = np.where(delta[:, None] > 0, [255, 130, 45], [50, 140, 255])
                colors = (1-scale)*[146, 157, 173] + scale*tint
                use = face >= 0
                rgb[use] = colors[face[use]].astype("uint8")
            left, y = 8+i*(W+4), top+31
            sheet.paste(Image.fromarray(rgb[::-1]), (left, y))
            if name == "Queen" and j != 1:
                for idx in (131, 1630, 1767):
                    a = left+(v[idx, 0]-x[0])/step
                    b = y+(z[-1]-v[idx, 2])/step
                    draw.ellipse((a-5,b-5,a+5,b+5), outline="#ffed75", width=2)
                    draw.text((a-12,b-26), str(idx), font=font(15), fill="#ffed75",
                              stroke_width=1, stroke_fill="black")
    sheet.save(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--only", nargs="+", choices=VIEWS, default=list(VIEWS))
    args = parser.parse_args()
    report = json.loads((args.run/"screening.json").read_text(encoding="utf8"))
    out = args.out or args.run/"views"
    out.mkdir(exist_ok=True, parents=True)
    for name in args.only:
        shape, pose = VIEWS[name]
        matches = [v[pose] for key, v in report["rechecks"].items()
                   if key.endswith("/"+shape) and pose in v and name in key]
        if len(matches) != 1:
            raise ValueError(f"{name} requires a matched B1 capture")
        variants = {}
        for k in COLUMNS:
            with np.load(args.run/matches[0][k]["file"]) as z:
                variants[k] = dict(z)
        path = out/(LABELS[name][0]+"-native-comparison.png")
        render(name, pose, variants, path)
        print(path, flush=True)


if __name__ == "__main__":
    main()
