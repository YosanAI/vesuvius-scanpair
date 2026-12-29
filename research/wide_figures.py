"""Rebuild and verify the wider fiber views and three fixed native XY cuts offline."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np
from figures import BLUE, DIM, GOLD, INK, NAMES, PAPER, TEAL, arrays, gray, make, segments, text
from PIL import Image, ImageDraw
from sections import RADIUS, ROOT, SAMPLES, XY, get_map, load, surface_area, transfer_grid
from wide import CASES, WIDTH, at

PALETTE = [GOLD, BLUE, "#c4b0f8", TEAL]


def check(site, parent):
    tag = site["id"]
    meta = json.loads((parent / (tag + ".json")).read_bytes())
    with np.load(parent / (tag + ".npz"), allow_pickle=False) as data:
        layers = dict(data)
    assert meta["site"] == tag and meta["segment"] == site["segment"]
    assert meta["methods"] == CASES[tag] and len(meta["cuts"]) == 6
    assert len(layers) == 10 and len(meta["blocks"]) == 18
    assert meta["layers"] == {k: sha256(v.tobytes()).hexdigest() for k, v in layers.items()}
    model = get_map(meta["original"], meta["alternate"])
    assert model["sha256"] == meta["map"]
    assert model["pitch_um"] == meta["pitch_um"]
    # Cross-check duplicated tile reads, and the center of every method against the viewer.
    digests = {}
    for block in meta["blocks"]:
        for z, y, x, digest in block["zyx_and_sha256"]:
            key = (block["side"], z, y, x)
            assert digests.setdefault(key, digest) == digest
    narrow = arrays(site)
    for name in CASES[tag]:
        np.testing.assert_array_equal(
            layers[name][WIDTH : 2 * WIDTH, WIDTH : 2 * WIDTH], narrow[name + "_fiber"][:-1, :-1]
        )
    for side in "AC":
        np.testing.assert_array_equal(layers[side + "_xy1"], narrow[side + "_xy"])
    total = sum(
        surface_area(load(at(site, y, x)), model["pitch_um"])
        for y in [-1, 0, 1]
        for x in [-1, 0, 1]
    )
    assert abs(meta["area_mm2"] - total) < 1e-7
    print(
        tag,
        len(digests),
        "unique tiles,",
        round(total, 2),
        "mm². Center and all layer hashes agree.",
    )
    return meta, layers, model


def render(site, parent, out):
    meta, layers, model = check(site, parent)
    tag = site["id"]
    pitch = meta["pitch_um"]
    width = 660
    gap = 24
    im, d = make(width * 4 + gap * 3 + 120, 2420)
    text(d, (62, 38), "SCANPAIR   /   WIDER VIEW     " + tag, 28, TEAL, "mono")
    text(
        d,
        (60, 96),
        f"PHerc{site['key']}    /    One trace across {meta['area_mm2']:.1f} mm²",
        60,
        INK,
        "bold",
    )
    text(
        d,
        (62, 189),
        f"Segment {site['segment']}    ·    72 × 72 cells    ·    Area on intact A quads    ·    Three numbered windows show the corresponding XY sections below.",
        31,
        DIM,
        limit=2700,
    )
    for i, method in enumerate(CASES[tag]):
        x = 60 + i * (width + gap)
        side = "A" if i == 0 else "C"
        color = PALETTE[i]
        text(d, (x, 278), NAMES[method], 37, color, "bold", limit=width)
        surface = gray(layers[method]).resize((width, width), Image.Resampling.LANCZOS)
        im.paste(surface, (x, 348))
        cuts = [c for c in meta["cuts"] if c["side"] == side]
        for index, cut in enumerate(cuts):
            u, v = np.subtract(cut["uv"], site["uv"])
            p, q = np.rint((np.array([u, v]) / (6 * RADIUS) + 0.5) * width).astype(int)
            p += x
            q += 348
            d.ellipse((p - 18, q - 18, p + 18, q + 18), outline=PAPER, width=6)
            d.ellipse((p - 16, q - 16, p + 16, q + 16), outline=color, width=2)
            d.rounded_rectangle((p + 18, q - 42, p + 51, q - 8), radius=7, fill=PAPER)
            text(d, (p + 35, q - 26), index + 1, 24, color, "bold", "mm")
            at_site = dict(site, uv=cut["uv"])
            source = load(at_site)
            grid = source if not i else transfer_grid(source, model, method)[0]
            cx, cy, z = cut["xyz"]
            res = 3 * width
            native = gray(layers[side + "_xy" + str(index)])
            full = native.resize((res, res), Image.Resampling.BICUBIC)
            pen = ImageDraw.Draw(full)
            lines = list(segments(grid.xyz, z))
            assert lines and grid.valid[RADIUS, RADIUS]
            for ink, weight in [(PAPER, 12), (color, 7)]:
                for segment in lines:
                    line = [tuple((a - [cx, cy] + 0.5 + XY / 2) * (res / XY)) for a in segment]
                    pen.line(line, fill=ink, width=weight)
            depth = 314
            top = (res - depth * 3) // 2
            panel = full.crop((0, top, res, top + depth * 3)).resize(
                (width, depth), Image.Resampling.LANCZOS
            )
            y = 1055 + index * 405
            text(
                d,
                (x, y),
                f"{index + 1}    XY    Z {z}    /    {XY * pitch / 1000:.2f} mm wide",
                27,
                color,
                "mono",
                limit=width,
            )
            im.paste(panel, (x, y + 50))
    text(
        d,
        (62, 2286),
        "Contours are true triangle intersections. All C methods share one fixed CT window and contrast per row. Black gaps retain missing samples.",
        30,
        INK,
        limit=2700,
    )
    text(
        d,
        (62, 2346),
        "Illustration selected after scoring. Only the center check has a reported local error. Inspect adjacent slices.     ·     Vesuvius Challenge    /    CC BY-NC 4.0",
        27,
        DIM,
        limit=2700,
    )
    im.save(out / (tag + "-wide.png"), optimize=True)


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--data", type=Path, default=ROOT / "data/wide")
    arg.add_argument("--out", type=Path, required=True)
    arg.add_argument("sites", nargs="*")
    opt = arg.parse_args()
    opt.out.mkdir(exist_ok=True, parents=True)
    for name in opt.sites or CASES:
        render(next(s for s in SAMPLES["sites"] if s["id"] == name), opt.data, opt.out)
