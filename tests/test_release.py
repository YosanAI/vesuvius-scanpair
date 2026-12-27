"""Cross-check the packaged examples, published tables and full-grid workflow offline."""

import csv
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from scanpair import A, B
from scanpair.inputs import Inputs
from scanpair.pair import make_pair
from scanpair.transforms import METHODS, catalog
from scanpair.volumes import array_hash, sha

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "demo/public/data"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "benchmarks"))
import metrics
import tables
import verify_vertices
import whole_trace as whole
from public import Public


def test_reuse_reader_keeps_each_crops_own_inputs():
    ref = catalog()["example"]
    io = Inputs.example()
    first = make_pair(ref["segment"], ref["box"], inputs=io)
    io.used["foreign"] = io.used["native"]
    io.objects["other"] = None
    io.archive["a_0.16.12"] = np.empty(0, "u1")
    second = make_pair(ref["segment"], ref["box"], inputs=io)
    for pair in (first, second):
        assert "foreign" not in pair.inputs
        assert "other" not in pair.metadata["source_objects"]
    assert first.metadata["source_objects"] == ref["files"]
    assert first.inputs["a_0.16.12"].size
    assert second.metadata["source_objects"]["0.16.12"] is None
    assert not second.inputs["a_0.16.12"].size


def test_cache_accepts_only_single_filenames(tmp_path):
    p = Public(tmp_path, offline=True)
    for key in ("", ".", "..", "../mesh", "/tmp", "sub/mesh", r"sub\mesh", "x:y"):
        with pytest.raises(ValueError, match="Invalid cache key"):
            p.verified(key, "bad", lambda: pytest.fail("offline"))
    (tmp_path / "link").symlink_to(tmp_path / "gone")
    with pytest.raises(ValueError, match="symlink"):
        p.verified("link", "bad", lambda: pytest.fail("offline"))


def test_published_tables(tmp_path):
    out = tmp_path / "new"
    tables.generate(out)
    for name, count in (("windows.csv", 48), ("positions.csv", 256)):
        with (out / name).open() as f, (ROOT / "benchmarks/results" / name).open() as g:
            expected = list(csv.DictReader(g))
            actual = list(csv.DictReader(f))
        assert len(actual) == len(expected) == count
        for src, dst in zip(expected, actual, strict=True):
            assert src.keys() == dst.keys()
            for k, v in src.items():
                if k.endswith(("_r", "_b_voxels")) and v:
                    assert float(dst[k]) == pytest.approx(float(v), abs=1.1e-8, rel=0)
                else:
                    assert dst[k] == v


def test_whole_trace_and_vertex_selection(example):
    spec = whole.plan()
    meta = whole.metadata(spec)
    assert len(spec["tiles"]) == 156
    assert len(meta["absent_A_objects"]) == 232
    assert meta["counts"][3] == 153524039
    assert meta["paired_all_layers"] == 4952069
    assert sum(meta["counts"]) == np.prod(whole.SHAPE)
    tests = verify_vertices.choose()
    assert len(tests) == 18 and sum(map(len, tests.values())) == 122
    box = example.metadata["box_xywh"]

    class Replay:
        def verified(self, key, digest, fallback):
            data = example.inputs["a_" + key.removeprefix(whole.SEG + "-")].tobytes()
            assert sha(data) == digest
            return data

        def block(self, name, volume, bounds, digest):
            assert volume == B and bounds == example.metadata["B_bounds_xyz"]
            assert array_hash(example.inputs["native"]) == digest
            return example.inputs["native"]

    source = Replay()
    row = {
        "box": box,
        "bounds": example.metadata["B_bounds_xyz"],
        **example.metadata["array_sha256"],
    }
    a, present = whole.original(source, spec["objects"], box)
    b = whole.resampled(source, example.transferred, "unit", row)
    assert present.all()
    whole.check_tile(row, a, b, example.support)
    assert not whole.resampled(source, None, "empty", {"box": [0, 0, 64, 64]}).any()
    b[15, 32, 32] ^= 1
    with pytest.raises(ValueError, match="B differs"):
        whole.check_tile(row, a, b, example.support)


def test_viewer_matches_measured_scores_and_edge(example):
    manifest = json.loads((DATA / "cases.json").read_bytes())
    assert manifest["volumes"] == [A, B] and manifest["pitch"] == [8.64, 8.139]
    cases = {e["id"]: e for e in manifest["examples"]}
    assert set(cases) == {"R09.0", "R08.1", "R04.2", "R11.0", "R02.0", "edge"}
    sites = metrics.records("windows")
    with np.load(ROOT / "benchmarks/scores.npz", allow_pickle=False) as z:
        scores, coverage = z["matrices"], z["coverage"]
    for key, case in cases.items():
        path = DATA / key
        w, h = case["box"][2:]
        n = 31 * h * w
        size = 12 * int(np.prod(case["shape"]))
        seen = interior = None
        images = []
        grids = {}
        methods = ("direct",) if key == "edge" else METHODS
        for channel in ("original", *methods):
            info = case["files"][channel]
            raw = (path / info["file"]).read_bytes()
            assert sha(raw) == info["sha256"] and len(raw) == info["bytes"]
            data = gzip.decompress(raw)
            assert sha(data[:n]) == info["pixels"] and sha(data[n : n + size]) == info["grid"]
            images.append(np.frombuffer(data[:n], "u1").reshape(31, h, w))
            grids[channel] = np.frombuffer(data[n : n + size], "<f4").reshape(*case["shape"], 3)
            if channel == "original":
                seen, interior = np.frombuffer(data[n + size :], "u1").reshape(2, h, w).astype(bool)
            else:
                assert len(data) == n + size
        plane = json.loads((path / "axial.json").read_bytes())
        raw = (path / "axial.bin").read_bytes()
        assert plane["channels"] == ["original", *methods]
        assert sha(raw) == plane["sha256"]
        assert sha(gzip.decompress(raw)) == plane["samples"]
        assert len(gzip.decompress(raw)) == 128**2 * len(plane["channels"])
        images = np.stack(images)
        assert int(interior.sum()) == case["analysisPixels"]
        if key == "edge":
            assert np.array_equal(images, example.images) and np.array_equal(seen, example.present)
            assert np.array_equal(grids["original"], example.original.xyz)
            assert np.array_equal(grids["direct"], example.transferred.xyz)
            assert not interior.any()
            continue
        i = next(i for i, s in enumerate(sites) if s["id"] == key)
        assert case["segment"] == sites[i]["segment"] and case["box"] == sites[i]["box"]
        assert np.array_equal(metrics.guard(images, seen)[1], interior)
        m, c, _ = metrics.score(images, seen)
        np.testing.assert_allclose(m, scores[i], rtol=0, atol=3e-10)
        assert np.array_equal(c, coverage[i])
        for j, name in enumerate(methods):
            meta = case["methods"][name]
            result = metrics.evaluate(m[j : j + 1, 0])
            assert meta["texture"] == pytest.approx(result["texture"], abs=3e-10, rel=0)
            assert meta["best"] == m[j, 0].argmax(1).tolist()
            for direction in ("forward", "reverse"):
                assert meta[direction] == result[direction]["exact"]
