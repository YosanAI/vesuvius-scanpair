"""Move a verified PHerc1447 trace between acquisitions and inspect paired pixels."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

import requests

from . import __version__
from .export import check, save
from .inputs import Inputs
from .mesh import write
from .pair import demo, make_pair
from .trace import locate, transfer
from .transforms import METHODS, catalog, points
from .volumes import A, B


def parser():
    p = argparse.ArgumentParser(prog="scanpair", description=__doc__)
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="list pinned traces with raster dimensions")
    example = sub.add_parser("demo", help="rebuild and export a checked 64×64×31 pair")
    example.add_argument("output", type=Path)
    example.add_argument(
        "--public", action="store_true", help="re-fetch public inputs instead of the packaged bytes"
    )
    verify = sub.add_parser("check", help="regenerate an exported pair offline")
    verify.add_argument("output", type=Path)
    pt = sub.add_parser("point", help="map one native XYZ voxel centre offline")
    pt.add_argument("xyz", nargs=3, type=float)
    pt.add_argument("--from-volume", choices=(A, B), default=A)
    for name, help_ in [
        ("mesh", "transfer a public tifxyz mesh"),
        ("locate", "locate a raster pixel in native B"),
        ("crop", "download public source layers and native B voxels for a rectangle"),
    ]:
        cmd = sub.add_parser(name, help=help_)
        cmd.add_argument("segment", help="original PHerc1447 trace ID")
        cmd.add_argument("--source", type=Path, help="local copy of the pinned four-file A mesh")
        cmd.add_argument("--method", choices=METHODS, default="direct")
        if name == "locate":
            cmd.add_argument("x", type=int)
            cmd.add_argument("y", type=int)
            cmd.add_argument("--layer", default=15, type=int)
        else:
            cmd.add_argument("output", type=Path)
        if name == "mesh":
            cmd.add_argument(
                "--frame-only",
                action="store_true",
                help="skip paired signal and height checks for geometry inspection",
            )
        if name == "crop":
            cmd.add_argument(
                "--box", metavar=("X", "Y", "W", "H"), nargs=4, type=int, required=True
            )
            cmd.add_argument(
                "--layers", metavar=("FIRST", "LAST"), nargs=2, type=int, default=[0, 30]
            )
            cmd.add_argument("--workers", type=int, choices=range(1, 7), default=4)
    return p


def run(a):
    if a.action == "list":
        return [
            {
                "segment": k,
                "width": v["cols"],
                "height": v["rows"],
                "retained": v["kept"],
                "warning": "See Villa #3076" if k == "20260928183143" else None,
            }
            for k, v in catalog()["segments"].items()
        ]
    if a.action == "point":
        src = a.from_volume
        dst = A if src == B else B
        q, ok = points([a.xyz], src, dst)
        return {
            "source": src,
            "target": dst,
            "xyz": q[0].tolist(),
            "inside_fitted_height": bool(ok[0]),
            "caution": "Geometric prediction only. Check both scans for support.",
        }
    if a.action == "check":
        return check(a.output)
    if hasattr(a, "output"):
        if a.output.is_symlink() or a.output.exists():
            raise ValueError("Use a new output directory")
        if getattr(a, "source", None) and a.source.resolve() in a.output.resolve().parents:
            raise ValueError("Place the output outside the original mesh")
    if a.action == "demo":
        return save(demo(public=a.public), a.output)
    if a.action == "crop":
        return save(
            make_pair(
                a.segment,
                a.box,
                a.layers,
                a.method,
                inputs=Inputs(workers=a.workers),
                source=a.source,
            ),
            a.output,
        )
    source = Inputs().original(a.segment, a.source)
    transferred, info = transfer(
        source, a.segment, a.method, frame_only=getattr(a, "frame_only", False)
    )
    if a.action == "mesh":
        return write(a.output, transferred, info)
    return locate(transferred, a.segment, a.x, a.y, a.layer)


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    try:
        print(json.dumps(run(args), allow_nan=False, indent=2))
    except (
        ValueError,
        OSError,
        KeyError,
        TypeError,
        ArithmeticError,
        BadZipFile,
        requests.RequestException,
    ) as exc:
        p.exit(2, f"scanpair: {exc}\n")
