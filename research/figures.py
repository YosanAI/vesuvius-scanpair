"""Render the paper figures offline from the saved rows, mesh planes and calibration pins.

Requires Pillow and the DejaVu Sans family. No screenshots or retouching of the CT.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
from hashlib import sha256
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT.parent / "demo/public/transfer"
EXAMPLES = json.loads((PUBLIC / "samples.json").read_bytes())
NAMES = {
    "source": "A · Original",
    "ordinary": "C · Ordinary spline",
    "guarded": "C · Guarded wave",
    "campbell": "C · Campbell affine",
    "legacy": "C · Prior full map",
    "affine": "C · Fitted affine",
    "official": "C · Official affine",
}
FONT = "DejaVuSans"
PAPER = "#101619"
PANEL = "#1b2428"
INK = "#edf5f4"
DIM = "#afbec4"
MUTED = "#81969d"
RULE = "#344349"
TEAL = "#74e3ce"
GOLD = "#f9be72"
BLUE = "#9fb5fa"
ROSE = "#ff999d"


def read(folder):
    with (ROOT / "results" / folder).open(newline="") as f:
        return list(csv.DictReader(f))


def make(w, h):
    image = Image.new("RGB", (w, h), PAPER)
    return image, ImageDraw.Draw(image)


def text(d, pos, s, size, color=INK, weight="normal", anchor="la", limit=None):
    name = FONT + {"mono": "Mono", "bold": "-Bold", "normal": ""}[weight] + ".ttf"
    font = ImageFont.truetype(name, size)
    content = str(s)
    if limit is not None:
        assert d.textlength(content, font=font) <= limit, (content, limit)
    d.text(pos, content, fill=color, font=font, anchor=anchor)


def title(d, label, heading, subtitle):
    text(d, (56, 38), "SCANPAIR   /   " + label, 19, TEAL, "mono")
    text(d, (54, 77), heading, 44, INK, "bold")
    text(d, (56, 147), subtitle, 24, DIM)


def overview(out):
    report = json.loads((ROOT / "results/comparisons.json").read_text())
    im, d = make(1600, 1044)
    title(
        d,
        "SAME ACQUISITION     01",
        "Does the correction beat a conventional fit?",
        "Hits within one target voxel. All attempts count, including missing references and masked predictions.",
    )
    rows = [
        r for r in read("per-scroll.csv") if r["cohort"] == "primary" and r["subset"] == "volume"
    ]
    xs = [62, 418, 650, 872, 1076, 1277]
    for x, s in zip(
        xs, ["Scroll", "CT matches", "Ordinary", "Best fit*", "Locked", "Net vs best"], strict=True
    ):
        text(d, (x, 215), s, 22, DIM, "bold", "lm" if x in (62, 1277) else "rm")
    d.line((56, 242, 1544, 242), RULE, 2)
    for i, r in enumerate(rows):
        y = 271 + i * 49
        if i % 2 == 0:
            d.rectangle((50, y - 23, 1550, y + 23), PANEL)
        vals = [r["scroll"], r["refs"] + " / 216", r["ordinary"], r["extended"], r["policy"]]
        for x, s in zip(xs, vals):
            text(d, (x, y), s, 23, TEAL if x == 1076 else INK, "mono", "lm" if x == 62 else "rm")
        net = int(r["policy"]) - int(r["extended"])
        col = TEAL if net > 0 else ROSE if net < 0 else MUTED
        zero = 1290
        d.line((zero, y - 16, zero, y + 16), MUTED, 1)
        if net:
            d.rectangle((min(zero, zero + net * 7), y - 6, max(zero, zero + net * 7), y + 6), col)
        else:
            d.ellipse((zero - 3, y - 3, zero + 3, y + 3), col)
        text(d, (1526, y), f"{net:+}" if net else "0", 22, col, "mono", "rm")
    d.line((56, 742, 1544, 742), RULE, 2)
    for y, name, label in [(774, "primary_volume", "Volume"), (826, "all_mesh", "Mesh")]:
        t = report[name]
        delta = t["policy"] - t["extended"]
        vals = [
            label,
            f"{t['references']:,} / {t['attempts']:,}",
            f"{t['ordinary']:,}",
            f"{t['extended']:,}",
            f"{t['policy']:,}",
        ]
        for x, s in zip(xs, vals):
            text(d, (x, y), s, 25, INK, "bold", "lm" if x == 62 else "rm")
        txt = f"{delta:+}   ({100 * delta / t['attempts']:+.2f} pp)"
        text(d, (1526, y), txt, 24, TEAL if delta > 0 else ROSE, "bold", "rm")
    text(
        d,
        (56, 877),
        "* Best conventional fit per pair and subset in hindsight, including Villa’s fitting routines. Excludes the prior nonlinear map.",
        21,
        DIM,
        limit=1490,
    )
    text(
        d,
        (56, 919),
        "Volume totals cover ten scrolls. The separate mesh total covers five, including three exploratory pairs.",
        21,
        DIM,
    )
    text(
        d,
        (56, 961),
        "The 95% scroll intervals vs best include zero in both sets. One hit measures local CT agreement only.",
        22,
        GOLD,
    )
    im.save(out / "results.png", optimize=True)


def coverage(out):
    report = json.loads((ROOT / "results/comparisons.json").read_text())["all_mesh"]
    im, d = make(1500, 819)
    title(
        d,
        "COVERAGE     02",
        "The result changes at the calibration boundary",
        "412 mesh sites on five scrolls. Each bar includes points without a reliable reference.",
    )
    for x, k, name in [(57, "supported", "Within support"), (780, "outside", "Outside support")]:
        t = report["common"][k]
        total = t["attempts"]
        text(d, (x, 224), name, 31, INK, "bold")
        text(d, (x, 273), f"{t['refs']} CT matches in {total} attempts", 22, DIM)
        for i, (label, key, color) in enumerate(
            [
                ("Ordinary", "ordinary", MUTED),
                ("Best fit*", "extended", BLUE),
                ("Locked", "policy", TEAL),
            ]
        ):
            y = 347 + 78 * i
            text(d, (x, y), label, 22, INK, "normal", "lm")
            lo = x + 147
            d.rounded_rectangle((lo, y - 11, lo + 350, y + 11), radius=6, fill=RULE)
            d.rounded_rectangle(
                (lo, y - 11, lo + 350 * t[key] / total, y + 11), radius=6, fill=color
            )
            text(d, (x + 647, y), f"{t[key]} / {total}", 22, color, "mono", "rm")
        net = t["policy"] - t["extended"]
        text(d, (x, 567), f"{net:+} hits vs best", 26, TEAL if net > 0 else ROSE, "bold")
    d.line((745, 217, 745, 616), RULE, 2)
    d.line((56, 641, 1444, 641), RULE, 2)
    text(
        d,
        (57, 669),
        "* The conventional comparator is chosen over all mesh sites in each pair, then split by support.",
        21,
        DIM,
    )
    text(
        d,
        (57, 710),
        "The locked wave fades to ordinary outside support. Masking every outside point leaves 272 hits in 412 attempts.",
        21,
        DIM,
    )
    text(
        d,
        (57, 752),
        "Using the older PHerc1447 field brings the release defaults to 394 hits in 412 attempts.",
        21,
        GOLD,
    )
    im.save(out / "coverage.png", optimize=True)


def rotation(out):
    im, d = make(1600, 790)
    title(
        d,
        "CALIBRATION PHASE     03",
        "A rotating residual on the three activated scrolls",
        "Measured C depth minus predicted depth, on matched primary CT blocks within calibration support.",
    )
    for j, key in enumerate(("1447", "1218", "0268")):
        root = ROOT / "data"
        choice = json.loads((root / "selection" / (key + ".json")).read_text())
        wave = choice["wave"]
        plan = json.loads(
            gzip.decompress((root / "calibration" / (key + ".json.gz")).read_bytes())
        )["plan"]
        pred = json.loads(
            gzip.decompress((root / "predictions" / (key + ".json.gz")).read_bytes())
        )["rows"]
        points = {r["id"]: r for r in plan["sites"]}
        obs = {r["id"]: r for r in read("attempts.csv")}
        values = []
        for r in pred:
            site = points[r["id"]]
            measurement = obs[r["id"]]
            if not r["inside"] or site["kind"] == "mesh" or measurement["status"] != "ok":
                continue
            x, y, z = site["xyz"]
            phase = (
                (z - wave["z0"]) / wave["period"]
                + wave["hand"]
                * math.atan2(y - wave["axis"][1], x - wave["axis"][0])
                / (2 * math.pi)
            ) % 1
            vals = [
                float(measurement["ref_z"]) - r["predictions"][k][2] for k in ("ordinary", "policy")
            ]
            values.append((phase, *vals))
        x = 72 + 517 * j
        text(d, (x, 227), "PHerc" + key, 27, INK, "bold")
        text(d, (x, 273), f"{wave['period']:g} A slices per cycle · n = {len(values)}", 21, DIM)
        width = 428
        lo, hi = 320, 614
        mid = (lo + hi) / 2
        limit = 2.4
        assert np.abs(np.array(values)[:, 1:]).max() < limit
        for val in (-2, -1, 0, 1, 2):
            y = mid - val * (hi - lo) / 2 / limit
            d.line((x, y, x + width, y), MUTED if not val else RULE, 2 if not val else 1)
            text(d, (x - 9, y), f"{val}", 17, DIM, "mono", "rm")
        for k, col in ((1, GOLD), (2, TEAL)):
            for v in values:
                xx = x + width * v[0]
                yy = mid - v[k] * (hi - lo) / 2 / limit
                d.ellipse((xx - 3.6, yy - 3.6, xx + 3.6, yy + 3.6), col)
        for a in [0, 0.25, 0.5, 0.75, 1]:
            text(d, (x + width * a, 636), str(a), 18, DIM, "mono", "mm")
    text(d, (58, 704), "●  Ordinary", 23, GOLD, "bold")
    text(d, (270, 704), "●  Locked", 23, TEAL, "bold")
    text(d, (474, 704), "X    Phase in turns", 22, INK)
    text(d, (810, 704), "Y    Signed Z residual in target voxels", 22, INK)
    text(
        d,
        (58, 747),
        "Periods, axes and signs were estimated from calibration controls. Phase alone cannot identify a physical cause.",
        19,
        DIM,
    )
    im.save(out / "phase.png", optimize=True)


def arrays(site):
    meta = site["section"]
    file = meta["pixels"]
    payload = (PUBLIC / file["file"]).read_bytes()
    assert sha256(payload).hexdigest() == file["sha256"]
    data = gzip.decompress(payload)
    assert sha256(data).hexdigest() == file["raw_sha256"]
    pin = json.loads((ROOT / "data/sections" / (site["id"] + ".json")).read_bytes())
    offset = 0
    values = {}

    def take(name, shape, kind="u1"):
        nonlocal offset
        a = np.frombuffer(data, kind, int(np.prod(shape)), offset).reshape(shape)
        offset += a.nbytes
        assert sha256(a.tobytes()).hexdigest() == pin["arrays"][name]
        values[name] = a

    n = 2 * meta["radius"] + 1
    N = 2 * meta["radius"] * meta["step"] + 1
    for key in "AC":
        take(key + "_xy", (meta["side"],) * 2)
    for method in meta["methods"]:
        take(method + "_vertices", (n, n, 3), "<f4")
    for method in meta["methods"]:
        take(method + "_fiber", (N, N))
    assert offset == len(data)
    return values


def segments(grid, z):
    """Actual plane crossings. Preserve every hole and the NW to SE diagonal."""
    for v in range(grid.shape[0] - 1):
        for u in range(grid.shape[1] - 1):
            q = grid[v : v + 2, u : u + 2].astype(float)
            if (q < 0).any():
                continue
            a, b, c, d = q[0, 0], q[0, 1], q[1, 1], q[1, 0]
            for p, r, s in ((a, b, c), (a, c, d)):
                points = []
                for start, stop in ((p, r), (r, s), (s, p)):
                    if (start[2] < z) != (stop[2] < z):
                        t = (z - start[2]) / (stop[2] - start[2])
                        points.append((start + t * (stop - start))[:2])
                if len(points) == 2:
                    yield np.array(points)


def gray(values):
    a = np.where(
        values > 0, np.clip(np.floor((values.astype(float) - 98) * 1.39 + 124.5), 0, 255), 0
    )
    return Image.fromarray(a.astype(np.uint8)).convert("RGB")


def surface(site, out):
    meta = site["section"]
    key = site["key"]
    values = arrays(site)
    sequence = {
        "1447": ["source", "ordinary", "guarded", "legacy"],
        "0211": ["source", "campbell", "affine", "ordinary"],
        "0306B": ["source", "official", "ordinary", "guarded"],
        "0343": ["source", "affine", "ordinary", "guarded"],
    }[key]
    pitch = json.loads((ROOT / "data/pairs.json").read_text())[key]["pitch"]
    im, d = make(1800, 1115)
    title(
        d,
        "CURVED SURFACE AND XY     " + site["id"],
        "PHerc" + key + "   /   " + site["title"],
        f"Trace {site['segment']}     ·     UV {tuple(site['uv'])}     ·     {meta['area_mm2']:.2f} mm² in A     ·     {pitch:g} µm per voxel",
    )
    width = 412
    delta = 16
    for i, name in enumerate(sequence):
        x = 52 + i * (width + delta)
        side = "A" if i == 0 else "C"
        color = [GOLD, BLUE, TEAL, TEAL][i]
        text(d, (x, 208), NAMES[name], 25, color, "bold", limit=width)
        img = gray(values[name + "_fiber"])
        im.paste(img.resize((width, width), Image.Resampling.LANCZOS), (x, 254))
        center = meta["xy"][side]
        cx, cy, z = center
        text(
            d,
            (x, 691),
            f"XY    Z {z}    ·    {meta['side'] * pitch / 1000:.2f} mm wide",
            18,
            DIM,
            "mono",
            limit=width,
        )
        k = meta["side"]
        scale = width * 3 / k
        crop = gray(values[side + "_xy"]).resize((width * 3, width * 3), Image.Resampling.BICUBIC)
        draw = ImageDraw.Draw(crop)
        count = 0
        for segment in segments(values[name + "_vertices"], z):
            points = [tuple((p - [cx, cy] + 0.5 + k / 2) * scale) for p in segment]
            draw.line(points, fill="#101618", width=10)
            draw.line(points, fill=color, width=6)
            count += 1
        assert count
        top = width * 3 // 2 - 327
        crop = crop.crop((0, top, width * 3, top + 654))
        im.paste(crop.resize((width, 218), Image.Resampling.LANCZOS), (x, 731))
        label = "Source grid"
        if i:
            e = site["error_vox"]["policy" if name == "guarded" else name]
            label = f"{e:.3f} vx    /    {e * pitch:.2f} µm"
        text(d, (x, 976), label, 23, color, "mono", limit=width)
    text(
        d,
        (53, 1033),
        "One center error per method. Top images sample native CT on matched UV triangles. Below, the contours cross fixed XY slices.",
        21,
        DIM,
        limit=1690,
    )
    text(
        d,
        (53, 1070),
        "Images chosen after scoring. Holes stay black. These views cannot verify a complete sheet.   ·   Vesuvius Challenge   /   CC BY-NC 4.0",
        19,
        DIM,
        limit=1690,
    )
    im.save(out / (site["id"] + ".png"), optimize=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--font", help="path stem of DejaVuSans excluding .ttf")
    a = p.parse_args()
    if a.font:
        FONT = a.font
    a.out.mkdir(exist_ok=True, parents=True)
    for func in (overview, coverage, rotation):
        func(a.out)
    for site in EXAMPLES["sites"]:
        if "section" in site:
            surface(site, a.out)
            print("Verified and rendered", site["id"])
