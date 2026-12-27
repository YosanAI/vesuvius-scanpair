"""Regression and independent spot checks of the numerical evidence."""

import sys
from pathlib import Path

import numpy as np
import pytest

from scanpair.transforms import METHODS, resource

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import match
import metrics
import run
from public import Public


def test_positions_and_split():
    rows = metrics.records("positions")
    sites = metrics.records("windows")
    with np.load(metrics.ROOT / "controls.npz", allow_pickle=False) as c:
        summary = run.refit(c, rows)
        d, keep = metrics.positions(rows, c["pose"])
        regions = metrics.spacing(rows, sites, c["xyz"])
    assert summary["controls"] == 1270
    assert max(summary["refit_max_abs_component"].values()) < 1e-6
    assert summary["max_cycle_component"] < 1e-6
    assert len(rows) == 256 and int(keep.sum()) == 254
    assert [rows[i]["id"] for i in np.flatnonzero(~keep)] == [58, 199]
    assert dict(zip(METHODS, (d > 1).sum(axis=1), strict=True)) == {
        "direct": 17,
        "spline": 61,
        "composed": 13,
        "affine": 246,
    }
    for key in ("A", "B"):
        scan = regions[key]
        for label in (
            "position_pairs",
            "window_pairs",
            "windows_vs_positions",
            "positions_vs_native",
            "windows_vs_native",
            "positions_vs_coarse",
        ):
            assert scan[label]["pairs"] == 0
        assert scan["windows_vs_coarse"]["sites"] == 2
        assert scan["windows_vs_coarse_accepted"]["sites"] == 1
    assert regions["min_window_to_control_xyz"] == 84.5
    assert regions["min_window_to_previous_uv"] == 80


def test_window_counts_in_both_directions():
    sites = metrics.records("windows")
    with np.load(metrics.ROOT / "scores.npz", allow_pickle=False) as data:
        m = data["matrices"]
        result = metrics.summarize_windows(sites, m, data["coverage"], data["lateral"])
    assert (result["windows"], result["segments"], result["queries"]) == (48, 16, 1344)
    assert result["all_layers"] == 785855 and result["guarded"] == 464656
    for j, key in enumerate(METHODS):
        w = result["methods"][key]
        # Rank all 31 candidates with a strict diagonal test, independent of argmax.
        for field, a in (("forward", m[:, j, 0]), ("reverse", m[:, j, 0].transpose(0, 2, 1))):
            count = 0
            for k in set(range(31)) - {11, 15, 19}:
                count += int((a[:, k, k] > np.delete(a[:, k], k, axis=1).max(axis=-1)).sum())
            assert w[field]["exact"] == count
    assert [result["methods"][k]["forward"]["exact"] for k in METHODS] == [1228, 71, 1102, 1188]
    assert [result["methods"][k]["reverse"]["exact"] for k in METHODS] == [1232, 58, 1098, 1195]
    assert result["methods"]["direct"]["forward"]["within_one"] == 1344
    assert run.prespecified(result)["texture"] == {
        "affine": True,
        "spline": True,
        "composed": False,
    }
    assert result["direct_vs"]["composed"]["windows"] == {"win": 24, "loss": 24, "tie": 0}
    reduced = run.sensitivity(sites, m)["coarse"]
    assert reduced["omitted"] == ["R11.2", "R12.1"] and reduced["queries"] == 1288
    assert [
        reduced["methods"][k]["forward"]["exact"] for k in ("direct", "spline", "composed")
    ] == [1172, 1046, 1132]


def test_support_rebuilt_from_saved_vertex_observations():
    frames = paired = 0
    with (
        np.load(metrics.ROOT / "vertex_samples.npz", allow_pickle=False) as z,
        np.load(resource("support.npz"), allow_pickle=False) as support,
    ):
        for segment in z.files:
            a, b, pa, pb, off = z[segment]
            assert not np.any((a > 0) & (pa == 0) | (b > 0) & (pb == 0))
            valid = (a > 0) & (b > 0) & (off == 0)
            assert np.array_equal(valid, support[segment])
            frames += len(a)
            paired += int(valid.sum())
    assert (frames, paired) == (434096, 389742)


def test_no_credit_for_ties_and_reserved_layers_are_candidates():
    m = np.eye(31)[None]
    m[0, 2, 4] = 1
    m[0, 10, 11] = 2
    exact, near, tie = metrics.depth_hits(m)
    assert (exact.sum(), near.sum(), tie.sum()) == (26, 27, 1)
    assert not exact[0, 2] and not exact[0, 10]


def test_common_support_covers_full_neighborhood():
    stacks = np.ones((5, 31, 128, 128), "u1")
    seen = np.ones((128, 128), bool)
    stacks[4, 30, 50, 80] = 0
    seen[71, 35] = False
    common, valid = metrics.guard(stacks, seen)
    assert common.sum() == 128**2 - 2
    assert valid.sum() == 100**2 - 2 * 29**2
    assert valid[14, 14] and not valid[13, 14]
    assert valid[35, 80] and not valid[36, 80]
    assert not valid[71, 49]
    with pytest.raises(ValueError, match="flat layer"):
        metrics.score(stacks, seen)


def test_native_match_direction_and_rejections():
    raw = np.random.default_rng(4).integers(30, 250, size=(64, 64, 64), dtype=np.uint8)
    shifted = np.roll(raw, (2, -3, 4), axis=(0, 1, 2))
    state, delta = match.offset(raw, shifted)
    assert state == "ok"
    np.testing.assert_allclose(delta, [4, -3, 2], atol=0.05)
    assert match.offset(raw, np.zeros_like(raw)) == ("masked", None)
    assert match.offset(np.ones_like(raw), raw) == ("low texture", None)
    assert match.offset(raw, np.roll(raw, 12, axis=2)) == ("boundary", None)


def test_cached_does_not_download(tmp_path):
    p = Public(tmp_path, offline=True)
    with pytest.raises(FileNotFoundError):
        p.verified("absent", "none", lambda: pytest.fail("offline"))
    (tmp_path / "bad").write_bytes(b"bad")
    with pytest.raises(ValueError, match="input changed"):
        p.verified("bad", "none", lambda: pytest.fail("offline"))
