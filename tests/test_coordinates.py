"""Coordinate conventions must survive a round trip, even at absent data."""

import numpy as np
import pytest

from scanpair import A, B, C, points
from scanpair.mesh import Mesh
from scanpair.surface import locations
from scanpair.trace import bounds, locate, render, transfer
from scanpair.transforms import HEIGHT, METHODS, calibrated, catalog, direct, forward, inside
from scanpair.volumes import PITCH, SHAPES

P = np.array([[3615.5, 4959.5, 22559.5], [4127.5, 2527.5, 14111.5], [2655.5, 5279.5, 18143.5]])
Q = np.array(
    [
        [5120.82577643, 3903.79730008, 22835.69846637],
        [4590.55517205, 6493.22401972, 13863.97810332],
        [6127.72684887, 3551.78143807, 18144.00670350],
    ]
)
SEG = "20250702235910"


def test_direction_cycle_and_units():
    q, valid = points(P, A, B)
    assert valid.all()
    np.testing.assert_allclose(q, Q, rtol=0, atol=1e-7)
    p, valid = points(q, B, A)
    assert valid.all()
    np.testing.assert_allclose(p, P, rtol=0, atol=2e-8)
    jac = direct().jacobian(P)
    assert np.all(np.linalg.det(jac) > 0)
    np.testing.assert_allclose(
        np.linalg.svd(jac, compute_uv=False), PITCH[A] / PITCH[B], rtol=0.011
    )
    for method in METHODS:
        assert np.max(np.linalg.norm(forward(P, method) - Q, axis=1)) < 25


def test_extrapolation_explicit():
    p = np.array([[4171, 4171, 1300]])
    _, v = points(p)
    assert not v[0]
    z = np.array([HEIGHT[0] - 0.1, *HEIGHT, HEIGHT[1] + 0.1])
    assert calibrated(np.stack([z, z, z], axis=1)).tolist() == [False, True, True, False]
    assert inside(np.array([np.zeros(3), np.array(SHAPES[B]) - 1, SHAPES[B]]), B).tolist() == [
        True,
        True,
        False,
    ]


@pytest.mark.parametrize(
    "source,target,method",
    [(A, A, "direct"), (B, C, "direct"), (C, A, "direct"), (B, A, "spline"), (A, B, "unknown")],
)
def test_bad_routes(source, target, method):
    with pytest.raises(ValueError):
        points(P, source, target, method)


@pytest.mark.parametrize(
    "bad", [[1, 2, 3], [], [[1, 2]], [[1, np.nan, 3]], [[-1, 2, 3]], [SHAPES[A]]]
)
def test_bad_positions(bad):
    with pytest.raises(ValueError):
        points(bad)


def plane():
    j, i = np.mgrid[:7, :7]
    xyz = np.stack((10 + i, 20 + j, 0 * i + 30.5), axis=2).astype("f4")
    return Mesh(xyz, np.ones(i.shape, bool), (1, 1), {})


def test_xyz_zyx_normal_and_invalid_nodes():
    mesh = plane()
    s = locations(mesh, (1, 1), (2.5, 3.25))
    np.testing.assert_allclose(s.positions[0, 0], [13.25, 22.5, 30.5])
    np.testing.assert_allclose(s.normals[0, 0], [0, 0, 1])
    lo, hi = s.bounds(1.25)
    assert lo.tolist() == [13, 22, 29] and hi.tolist() == [15, 24, 33]
    k, j, i = np.mgrid[:4, :2, :2]
    raw = (10 + 8 * k + 2 * j + 4 * i).astype("u1")
    px, ok = render(s, [-1, 0, 1], raw, lo)
    assert ok.all() and px[:, 0, 0].tolist() == [16, 24, 32]
    # Losing even one weighted corner invalidates that depth only.
    raw[0, 0, 0] = 0
    px, ok = render(s, [-1, 0, 1], raw, lo)
    assert ok[:, 0, 0].tolist() == [False, True, True] and px[:, 0, 0].tolist() == [0, 24, 32]
    mesh.valid[1, 2] = False
    assert not locations(mesh, (1, 1), (2.5, 3.25)).valid.any()
    assert not locations(mesh, (1, 1), (0, 0)).valid.any()
    mesh.xyz[:] = 25
    assert not locations(mesh, (1, 1), (3, 4)).valid.any()


def test_real_pixel_half_step_and_normal_distance(example):
    pix = [locate(example.transferred, SEG, 1663, 2139, k) for k in (0, 15, 30)]
    middle = pix[1]
    np.testing.assert_allclose(middle["row_col"], [(2139 + 0.5) / 20, (1663 + 0.5) / 20])
    np.testing.assert_allclose(
        middle["xyz"], [4587.062108535, 6430.008468942, 13030.233392015], rtol=0, atol=1e-7
    )
    steps = (np.array([p["xyz"] for p in pix]) - middle["xyz"]) * PITCH[B]
    np.testing.assert_allclose(steps, np.outer([129.6, 0, -129.6], middle["normal_xyz"]), atol=1e-9)
    np.testing.assert_allclose(np.linalg.norm(steps, axis=1), [129.6, 0, 129.6])
    assert not middle["intensity_checked"]
    with pytest.raises(ValueError):
        locate(example.transferred, SEG, 0, 0, 15)


def test_conservative_transfer(example):
    mesh = example.original
    loose, info = transfer(mesh, SEG, frame_only=True)
    assert info["retained"] == example.transferred.valid.sum() == 14336
    assert np.all(~example.transferred.valid | loose.valid)
    assert np.all(example.transferred.xyz[~example.transferred.valid] == -1)
    assert calibrated(mesh.xyz[example.transferred.valid]).all()
    for method in METHODS:
        target, meta = transfer(mesh, SEG, method)
        assert not (target.valid & ~example.transferred.valid).any()
        assert meta["outside_height"] == 0 and meta["method"] == method
    with pytest.raises(ValueError, match="exact original"):
        transfer(example.transferred, SEG)
    assert len(catalog()["segments"]) == 18
    assert sum(t["kept"] for t in catalog()["segments"].values()) == 389742


@pytest.mark.parametrize(
    "box,ks",
    [
        ((0, 0, 0, 1), (0, 30)),
        ((0, 0, 257, 1), (0, 30)),
        ((-1, 0, 1, 1), (2, 3)),
        ((0.0, 0, 1, 1), (1, 2)),
        ((0, 0, 1, 1), (3, 1)),
        ((0, 0, 1, 1), (0, 31)),
        ((0, 0, 1, 1), (-1, 1)),
    ],
)
def test_invalid_rectangles(box, ks):
    with pytest.raises(ValueError):
        bounds(SEG, box, ks)
