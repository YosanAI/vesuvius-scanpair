"""Plot registered CT arrays and depth retrieval from the checked-in measurements."""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from scanpair import A
from scanpair.mesh import Mesh
from scanpair.trace import geometry
from scanpair.transforms import METHODS
from scanpair.volumes import array_hash, sha

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from metrics import QUERY, depth_hits, evaluate, records

PUBLIC = ROOT / "demo/public/data"
CASES = {e["id"]: e for e in json.loads((PUBLIC / "cases.json").read_bytes())["examples"]}
KEYS = ["R09.0", "R08.1", "R04.2", "R11.0"]
COLUMNS = ["original", "spline", "direct", "composed"]
SITES = [r["id"] for r in records("windows")]
W = 1172
X = (32, 316, 600, 884)
BW = 256
INK = "#f2f5f4"
GRAY = "#b1bdc6"
HIT = "#65dfc1"
MISS = "#ffad73"
A_COLOR = "#ffc675"
B_COLOR = "#7ce0ef"
BG = "#101517"
LINE = "#334047"


@lru_cache
def font(size, bold=False):
    # Linux distribution fonts-dejavu-core matches the figures in the README.
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def text(d, x, y, t, size=20, color=INK, bold=False, align="la"):
    d.text((x, y), t, font=font(size, bold), fill=color, anchor=align)


def grid(n, height):
    img = Image.new("RGB", (W, 140 + n * height + 58), BG)
    return img, ImageDraw.Draw(img)


def fill(img, xy, data):
    # Same linear intensity window in every panel. Neither histogram matching nor sharpening.
    luminance = np.rint(np.clip((data.astype(float) - 27) * 1.68, 0, 255)).astype("u1")
    panel = Image.fromarray(luminance).resize((BW, BW), Image.Resampling.NEAREST)
    img.paste(panel, xy)


def source(key, name):
    ex = CASES[key]
    item = ex["files"][name]
    value = (PUBLIC / key / item["file"]).read_bytes()
    if sha(value) != item["sha256"]:
        raise ValueError("Viewer payload changed")
    buf = gzip.decompress(value)
    size = 31 * 128**2
    data = np.frombuffer(buf, "u1", size).reshape(31, 128, 128)
    xyz = np.frombuffer(buf, "<f4", int(np.prod(ex["shape"])) * 3, size).reshape(*ex["shape"], 3)
    if array_hash(xyz) != item["grid"] or array_hash(data) != item["pixels"]:
        raise ValueError("Incorrect pixels or geometry")
    return data, xyz


def header(d, title, subtitle):
    text(d, 32, 22, title, 31, INK, True)
    text(d, 32, 66, subtitle, 20, GRAY)
    for pos, label in zip(
        X, ["A   Reference", "B   Plain spline", "B   Direct map", "B   Via C"], strict=True
    ):
        text(d, pos, 109, label, 21, A_COLOR if pos == X[0] else B_COLOR, True)


def end(d, y):
    d.line((32, y, 1140, y), fill=LINE, width=2)
    text(d, 32, y + 15, "PHerc1447    /    Vesuvius Challenge    /    CC BY-NC 4.0", 17, GRAY)
    text(d, 1140, y + 15, "A   116 keV      B   99 keV", 17, GRAY, True, "ra")


def surfaces(path):
    height = 346
    img, d = grid(len(KEYS), height)
    header(
        d,
        "Surface layer 16",
        "Each strip shows the 28 query layers in order. Teal marks an exact match in B. Orange marks a miss.",
    )
    with np.load(ROOT / "benchmarks/scores.npz", allow_pickle=False) as z:
        all_m = z["matrices"][:, :, 0]
    for i, key in enumerate(KEYS):
        ex = CASES[key]
        y = 140 + height * i
        for x, name in zip(X, COLUMNS, strict=True):
            arr, _ = source(key, name)
            fill(img, (x, y), arr[16])
            if name == "original":
                text(d, x, y + 265, ex["title"], 21, INK, True)
                text(d, x, y + 294, key + "    /    128 x 128 px", 18, GRAY)
            else:
                m = all_m[SITES.index(key), METHODS.index(name)][None]
                hits = depth_hits(m)[0][0]
                score = evaluate(m)
                r = score["texture"]
                if (
                    int(hits.sum()) != ex["methods"][name]["forward"]
                    or abs(r - ex["methods"][name]["texture"]) > 1e-10
                ):
                    raise ValueError("Score mismatch")
                text(d, x, y + 265, f"r  {r:.4f}", 20)
                text(d, x + BW, y + 265, f"{hits.sum()} / 28", 20, INK, True, "ra")
                for q, hit in enumerate(hits):
                    lo = x + round(q * BW / len(QUERY))
                    hi = x + round((q + 1) * BW / len(QUERY)) - 3
                    d.rectangle((lo, y + 300, hi, y + 311), fill=HIT if hit else MISS)
        if i + 1 < len(KEYS):
            d.line((32, y + 327, 1140, y + 327), fill=LINE)
    end(d, 140 + height * len(KEYS) - 8)
    img.save(path, optimize=True)


def contour(key, corner):
    """Intersect the A trace patch with the integer Z plane on its native XYZ grid.

    March over a triangular split of the valid pixel-centre quads. Return 2D
    segments in the A scanner coordinates used by all four axial panels.
    """
    ex = CASES[key]
    _, xyz = source(key, "original")
    m = Mesh(xyz, (xyz >= 0).all(-1), (0.05, 0.05), {})
    g = geometry(m, ex["box"], [15], A)[0]
    p = g.positions - np.array(corner)
    v = g.valid
    points = np.stack([p[:-1, :-1], p[1:, :-1], p[1:, 1:], p[:-1, 1:]], axis=2)
    points = points[v[:-1, :-1] & v[1:, :-1] & v[1:, 1:] & v[:-1, 1:]]
    for ids in ([0, 1, 2], [0, 2, 3]):
        tri = points[:, ids]
        use = (tri[:, :, 2].min(1) <= 0) & (tri[:, :, 2].max(1) > 0)
        for t in tri[use]:
            segment = []
            for a, b in zip(t, np.roll(t, 1, axis=0), strict=True):
                if (a[2] > 0) != (b[2] > 0):
                    xy = a[:2] + (b[:2] - a[:2]) * (a[2] / (a[2] - b[2]))
                    segment.append((xy + 0.5) * 2.0)
            if len(segment) == 2:
                yield segment


def axial(path):
    height = 318
    img, d = grid(len(KEYS), height)
    header(
        d,
        "Axial CT in A coordinates",
        "The amber line marks the same original trace in each panel. B is resampled by the indicated map.",
    )
    for i, key in enumerate(KEYS):
        y = 140 + i * height
        meta = json.loads((PUBLIC / key / "axial.json").read_bytes())
        start = meta["A"]["bounds"][0]
        data = gzip.decompress((PUBLIC / key / "axial.bin").read_bytes())
        if sha(data) != meta["samples"]:
            raise ValueError("Axial data mismatch")
        planes = np.frombuffer(data, "u1").reshape(-1, 128, 128)
        lines = list(contour(key, start))
        if not lines:
            raise ValueError("No intersection")
        for x, name in zip(X, COLUMNS, strict=True):
            fill(img, (x, y), planes[meta["channels"].index(name)])
            # Clip to this tile. A one-pixel line leaves the adjacent layers visible.
            tile = img.crop((x, y, x + BW, y + BW))
            ink = ImageDraw.Draw(tile)
            for a, b in lines:
                ink.line((tuple(a), tuple(b)), fill=A_COLOR, width=2)
            img.paste(tile, (x, y))
        text(d, X[0], y + 265, key + "   /   " + CASES[key]["title"], 18, INK, True)
        text(d, X[1], y + 265, f"Z  {start[2]}  voxels", 19, GRAY)
        text(d, X[2], y + 265, f"X  {start[0]} - {start[0] + 127}", 19, GRAY)
        text(d, X[3], y + 265, f"Y  {start[1]} - {start[1] + 127}", 19, GRAY)
    end(d, 140 + height * len(KEYS) - 8)
    img.save(path, optimize=True)


def whole_surface(path, store):
    """Draw the whole centre layer with two unscaled excerpts and a measured edge."""
    import whole_trace as whole

    spec = whole.plan()
    whole.verify(store, spec)
    group = whole.zarr.open_group(store, mode="r", zarr_format=2)
    data = group["0"][:, 15]
    mask = group["labels/support/0"][15]
    if not np.array_equal(mask, (data[0] > 0) + 2 * (data[1] > 0)):
        raise ValueError("Inconsistent centre-layer labels")
    if data[:, 2139, 1663].tolist() != [132, 138] or mask[2139, 1663] != 3:
        raise ValueError("Checkpoint changed")
    n = int((mask == 3).sum())
    img = Image.new("RGB", (W, 1260), BG)
    d = ImageDraw.Draw(img)
    text(d, 32, 22, "One trace across two acquisitions", 31, INK, True)
    text(d, 1140, 31, whole.SEG, 19, GRAY, False, "ra")
    text(
        d,
        32,
        66,
        f"Layer 15    /    3,240 × 2,980 surface pixels    /    {n:,} supported in both scans",
        20,
        GRAY,
    )
    text(d, 32, 107, "A    116 keV     ·     Original layers", 22, A_COLOR, True)
    text(d, 600, 107, "B    99 keV     ·     Direct transfer", 22, B_COLOR, True)
    # The full panels are reduced by six. The detail panels are shown at 1:1.
    details = [(1932, 300, 693, "1", HIT), (1393, 2043, 982, "2", MISS)]
    for col, pos in enumerate((32, 600)):
        plane = Image.fromarray(
            np.rint(np.clip((data[col].astype(float) - 27) * 1.68, 0, 255)).astype("u1")
        )
        img.paste(plane.resize((540, 497), Image.Resampling.BOX), (pos, 146))
        for x, y, top, label, color in details:
            crop = plane.crop((x, y, x + 540, y + 192))
            img.paste(crop, (pos, top + 5))
            left, up = pos + round(x / 6), 146 + round(y * 497 / 2980)
            box = (left, up, left + 90, up + 32)
            d.rectangle((left - 1, up - 1, left + 91, up + 33), outline=BG, width=4)
            d.rectangle(box, outline=color, width=2)
            d.rectangle((left - 26, up, left - 2, up + 25), fill=color)
            text(d, left - 14, up + 2, label, 17, BG, True, "ma")
        # Leave the central pixel visible inside the marker.
        px, py = pos + 1663 - details[1][0], details[1][2] + 5 + 2139 - details[1][1]
        for r, color, width in [(10, BG, 4), (9, MISS, 2)]:
            d.ellipse((px - r, py - r, px + r, py + r), outline=color, width=width)
    text(d, 32, 659, "1    Fiber detail", 21, HIT, True)
    text(d, 1140, 660, "X 1932     Y 300      ·      540 × 192 px", 18, GRAY, False, "ra")
    text(d, 32, 901, "Both panels use the same surface coordinates and grayscale window.", 18, GRAY)
    d.line((32, 937, 1140, 937), fill=LINE)
    text(d, 32, 951, "2    Mask edge", 21, MISS, True)
    text(d, 1140, 953, "X 1393     Y 2043      ·      540 × 192 px", 18, GRAY, False, "ra")
    text(d, 32, 1184, "Circle    /    X 1663    Y 2139", 18, MISS, True)
    text(d, 432, 1184, "A   132", 18, A_COLOR, True)
    text(d, 600, 1184, "B   138", 18, B_COLOR, True)
    text(d, 1140, 1184, "Zero fill marks missing support.", 18, GRAY, False, "ra")
    end(d, 1214)
    img.save(path, optimize=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True, help="New directory")
    p.add_argument("--whole", type=Path, help="Also illustrate the complete checked OME-Zarr pair")
    args = p.parse_args()
    target = args.out
    target.mkdir(parents=True, exist_ok=False)
    surfaces(target / "surface.png")
    axial(target / "axial.png")
    if args.whole:
        whole_surface(target / "trace.png", args.whole)
