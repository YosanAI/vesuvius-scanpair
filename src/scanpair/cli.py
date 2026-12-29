"""Transfer a same-scan surface (transfer) or inspect the separate PHerc1447 scans."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import BadZipFile

import requests

from . import __version__, reconstruction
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
    same = sub.add_parser("transfer", help="same-scan A to C reconstruction tools")
    actions = same.add_subparsers(dest="operation", required=True)
    actions.add_parser("list", help="list exact pairs, variants and selection decisions")
    one = actions.add_parser("point", help="map one level-zero XYZ point and inspect support")
    one.add_argument("xyz", nargs=3, type=float)
    surface = actions.add_parser("mesh", help="move a verified tifxyz into a fresh directory")
    surface.add_argument("input", type=Path)
    surface.add_argument("output", type=Path)
    surface.add_argument(
        "--support-only",
        action="store_true",
        help="mask outside the new calibration hull or farther than 1,900 voxels",
    )
    window = actions.add_parser("window", help="extract a local paired CT window for the viewer")
    window.add_argument("input", type=Path)
    window.add_argument("output", type=Path, help="new .spct file")
    window.add_argument("--uv", required=True, nargs=2, type=int, metavar=("COLUMN", "ROW"))
    window.add_argument("--cache", required=True, type=Path, help="checked local CT range cache")
    window.add_argument(
        "--public",
        action="store_true",
        help="allow public CT range requests for the selected region (default cache only)",
    )
    for command in (surface, window):
        command.add_argument(
            "--confirm-level-zero",
            action="store_true",
            help="confirm absolute level-zero XYZ for an unscaled, untagged private grid",
        )
    for command in (one, surface, window):
        command.add_argument(
            "--source", required=command is one, help="exact catalog ID of the original volume"
        )
        command.add_argument("--target", help="require this exact alternative volume ID")
        if command is window:
            continue
        group = command.add_mutually_exclusive_group()
        group.add_argument(
            "--auto",
            dest="method",
            action="store_const",
            const="auto",
            help="use the stored release choice (default)",
        )
        group.add_argument(
            "--method", choices=reconstruction.METHODS, help="override the release choice"
        )
        command.set_defaults(method="auto")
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
    if a.action == "transfer":
        if a.operation == "list":
            return {
                key: {**entry, "applied_method": reconstruction.applied_method(entry)}
                for key, entry in reconstruction.inventory()["pairs"].items()
            }
        if a.operation == "point":
            return reconstruction.point(a.xyz, a.source, a.target, a.method)
        if a.operation == "window":
            from .window import export_window

            return export_window(
                a.input, a.output, a.uv, a.cache, a.source, a.target, a.confirm_level_zero, a.public
            )
        return reconstruction.export_mesh(
            a.input, a.output, a.source, a.target, a.method, a.support_only, a.confirm_level_zero
        )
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
