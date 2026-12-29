"""Frame, provenance and export invariants for the forward same-scan workflow."""

import csv
import gzip
import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import tifffile

from scanpair import A, B, C
from scanpair import reconstruction as rec
from scanpair.cli import main
from scanpair.mesh import read
from scanpair.reconstruction_model import smoothstep

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "research/data"
SAMPLE = ROOT / "example/PHerc1447-A.tifxyz"


def load(path):
    return json.loads(gzip.decompress(path.read_bytes()))


def fingerprint(folder):
    return {x.name: hashlib.sha256(x.read_bytes()).hexdigest() for x in folder.iterdir()}


def small(tmp_path, meta=None):
    folder = tmp_path / "a.tifxyz"
    folder.mkdir()
    obj = {
        "format": "tifxyz",
        "type": "seg",
        "scale": [0.05, 0.05],
        "volume_uuid": A,
        "scale_factor": 1,
    }
    obj.update(meta or {})
    (folder / "meta.json").write_text(json.dumps(obj))
    v, u = np.mgrid[:7, :9]
    grid = [2300 + 20 * u, 3100 + v, 1800 + v / 2 + u]
    for name, plane in zip("xyz", grid, strict=True):
        tifffile.imwrite(folder / (name + ".tif"), plane.astype("f4"), metadata=None)
    return folder


def test_index_is_pinned_and_one_to_one(tmp_path, monkeypatch):
    idx = rec.inventory()
    assert len(idx["pairs"]) == 18 and len(idx["meshes"]) == 33
    for k in ("source", "target"):
        assert len({e[k] for e in idx["pairs"].values()}) == 18
    assert all(B not in (e["source"], e["target"]) for e in idx["pairs"].values())
    assert sum(e["study"] == "primary" for e in idx["pairs"].values()) == 10
    shutil.copyfile(rec.MAPS / "index.json", tmp_path / "index.json")
    (tmp_path / "1447.json").write_text("{}")
    monkeypatch.setattr(rec, "MAPS", tmp_path)
    with pytest.raises(ValueError, match="Checksum"):
        rec.get_map(A)
    (tmp_path / "index.json").write_text("{}")
    with pytest.raises(ValueError, match="Checksum"):
        rec.inventory()


def test_released_pair_table_names_the_method_used_by_the_cli():
    with (ROOT / "research/results/per-pair.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({r["source"] for r in rows}) == 18
    for r in rows:
        model = rec.get_map(r["source"], r["target"])
        assert (r["gate"], r["release"]) == (model["decision"], model["selected"])
        method = rec.applied_method(model)
        assert r["applied_method"] == method
        if method == "guarded":
            assert r["gate"] == "periodic" and "periodic" in model["methods"]
        else:
            assert method in model["methods"]


def test_every_pair_and_comparator_against_frozen_predictions():
    requested = 0
    for k, entry in rec.inventory()["pairs"].items():
        model = rec.get_map(entry["source"], entry["target"])
        assert model["key"] == k
        plan = load(DATA / "calibration" / (k + ".json.gz"))["plan"]
        addresses = [p for p in plan["sites"] if p["kind"] not in ("local", "broad")]
        rows = load(DATA / "predictions" / (k + ".json.gz"))["rows"]
        assert [s["id"] for s in addresses] == [r["id"] for r in rows]
        x = [s["xyz"] for s in addresses]
        requested += len(x)
        for choice in rec.METHODS:
            if choice not in ("auto", "guarded") and choice not in model["methods"]:
                with pytest.raises(ValueError):
                    rec.predict(x, model, choice)
                continue
            y = rec.predict(x, model, choice)
            tag = "policy" if y.method == "guarded" else y.method
            expected = [r["predictions"][tag] for r in rows]
            np.testing.assert_array_equal(y.in_frame, [p is not None for p in expected])
            np.testing.assert_allclose(
                y.xyz[y.in_frame], [p for p in expected if p is not None], rtol=0, atol=1e-7
            )
            np.testing.assert_allclose(y.context, [r["weight"] for r in rows], rtol=0, atol=1e-12)
            assert np.isfinite(y.xyz).all()
            active = tag == "policy" and model["decision"] == "periodic"
            np.testing.assert_array_equal(y.wave_weight, y.context if active else np.zeros(len(x)))
            if active:
                outside = y.context == 0
                np.testing.assert_array_equal(
                    y.xyz[outside], rec.predict(x, model, "ordinary").xyz[outside]
                )
    assert requested == 4300


def test_full_inverse_checkpoint_and_rejected_direction():
    x = [2399.5, 3167.5, 1759.5]
    r = rec.point(x, A, C)
    np.testing.assert_allclose(
        r["xyz"], [2399.50673344, 3167.51175333, 1686.92288376], atol=1e-7, rtol=0
    )
    assert r["method"] == "legacy" and r["inside_target"] and r["new_wave_weight"] == 0
    historical = rec._Reconstruction()
    c = np.asarray([r["xyz"]])
    recovered = np.c_[c, np.ones(len(c))] @ historical.params["matrix"].T + historical.residual(c)
    np.testing.assert_allclose(recovered, [x], rtol=0, atol=2e-6)
    for src, dst in [(A, B), (A, A), (B, A), (C, A), (C, None), ("1447", None)]:
        with pytest.raises(ValueError):
            rec.get_map(src, dst)
    for bad in [[1, 2], [-1, 100, 100], [100, 100, np.nan], [1, 2, 1e8], [1, np.inf, 2]]:
        with pytest.raises(ValueError):
            rec.point(bad, A)
    assert not rec.point([1200, 1800, 0], A)["inside_target"]
    with pytest.raises(ValueError):
        rec.point(x, A, method="periodic")


def test_real_mesh_roundtrip_and_source_immutable(tmp_path):
    original = fingerprint(SAMPLE)
    dest = tmp_path / "b.tifxyz"
    receipt = rec.export_mesh(SAMPLE, dest)
    assert original == fingerprint(SAMPLE)
    expected = read(ROOT / "example/PHerc1447-C.tifxyz")
    actual = read(dest)
    assert receipt["counts"]["retained"] == 14377
    assert receipt["counts"]["valid_source"] == 15521
    assert receipt["counts"]["outside_source"] == 1140
    assert receipt["counts"]["outside_target"] == 4
    assert receipt["target_volume"] == C and receipt["source_volume"] == A
    assert receipt["input_sha256"] == original
    assert receipt["frame_evidence"] == "public file hashes"
    assert receipt["segment"] == "20250502185519"
    assert actual.scale == expected.scale
    assert actual.meta["coordinates"] == {"volume_uuid": C, "scale_factor": 1}
    assert actual.meta == expected.meta
    np.testing.assert_array_equal(actual.xyz, expected.xyz)
    np.testing.assert_array_equal(actual.valid, expected.valid)
    assert (actual.xyz[~actual.valid] == -1).all()
    assert np.all(tifffile.imread(dest / "wave_weight.tif") == 0)
    assert (dest / "preview.png").read_bytes().startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        rec.export_mesh(SAMPLE, dest)
    with pytest.raises(ValueError):
        rec.export_mesh(dest, tmp_path / "wrong", source=A)
    with pytest.raises(ValueError):
        rec.export_mesh(SAMPLE, SAMPLE / "child.tifxyz")
    with pytest.raises(ValueError):
        rec.export_mesh(SAMPLE, tmp_path / "strict", support_only=True)
    assert not (tmp_path / "strict").exists()


def test_taper_interpolates_and_has_flat_ends():
    x = np.array([-1, 0, 0.25, 0.5, 0.75, 1, 2.0])
    np.testing.assert_array_equal(smoothstep(x), [0, 0, 0.15625, 0.5, 0.84375, 1, 1])
    model = rec.get_map(A)
    train = np.asarray(model["calibration"]["controls"])
    y = rec.predict(train, model, "guarded")
    assert (y.wave_weight > 0).sum() > 100
    assert np.any((y.context > 0) & (y.context < 1))
    assert np.max(y.wave_weight) == 1
    q = rec.predict(train, model, "ordinary")
    full = rec.evaluate(train, model["methods"]["periodic"])
    np.testing.assert_allclose(
        y.xyz, q.xyz + y.wave_weight[:, None] * (full - q.xyz), rtol=0, atol=1e-8
    )


@pytest.mark.parametrize(
    "changed",
    [
        {"volume_uuid": B},
        {"coordinates": {"volume_uuid": C}},
        {"format": "xyz"},
        {"type": "label"},
        {"axes": "ZYX"},
        {"meta": {"coordinates": {"scale_factor": 2}}},
        {"scale_factor": True},
        {"coordinates": {"orientation": 3}},
        {"level": 2},
        {"crop_origin": [10, 0, 0]},
        {"offset": [10, 10, 3]},
        {"affine": "unknown"},
        {"pitch_um": 12.0},
        {"meta": {"pitch_um": 12}},
        {"scale": [0, 0.1]},
        {"scale": ["1", 1]},
        {"bbox": [[0, 0, 0], [200, 200, 200]]},
        {"volume_id": 123},
    ],
)
def test_declared_frame_conflicts_are_fatal_even_when_confirmed(tmp_path, changed):
    folder = small(tmp_path, changed)
    with pytest.raises(ValueError):
        rec.load_source(folder, source=A, target=C, confirm_level_zero=True)


def test_unlabelled_scale_and_explicit_confirmation(tmp_path):
    folder = small(tmp_path, {"volume_uuid": None, "scale_factor": None})
    with pytest.raises(ValueError):
        rec.load_source(folder, confirm_level_zero=True)
    with pytest.raises(ValueError):
        rec.load_source(folder, source=A)
    mesh, m, prov = rec.load_source(folder, source=A, confirm_level_zero=True)
    assert mesh.valid.all() and m["target"] == C and prov["frame_evidence"] == "user-confirmed"


def test_mask_orientation_shape_and_invalids(tmp_path):
    folder = small(tmp_path)
    mask = np.ones((14, 27), dtype=np.uint16)
    mask[1, 1] = 0
    tifffile.imwrite(folder / "mask.tif", mask, metadata=None)
    f = folder / "x.tif"
    x = tifffile.imread(f)
    x[1, :4] = [np.nan, -1, np.inf, 50000]
    tifffile.imwrite(f, x, metadata=None)
    mesh, m, _ = rec.load_source(folder)
    assert mesh.valid.sum() == 59 and not mesh.valid[0, 0]
    out, regions, w, c, _ = rec.transfer_grid(mesh, m)
    assert out.valid.shape == (7, 9)
    assert c["invalid_input"] == 4 and c["outside_source"] == 1
    assert (regions[1, :4] == [0, 0, 0, 1]).all()
    assert (out.xyz[1, :4] == -1).all()
    assert not w.any()
    tifffile.imwrite(folder / "mask.tif", mask[:-1], metadata=None)
    with pytest.raises(ValueError, match="integer multiples"):
        rec.load_source(folder)
    (folder / "mask.tif").unlink()
    tifffile.imwrite(f, x, extratags=[(274, "H", 1, 3, False)], metadata=None)
    with pytest.raises(ValueError, match="top-left"):
        rec.load_source(folder)
    tifffile.imwrite(f, x[:-1], metadata=None)
    with pytest.raises(ValueError):
        rec.load_source(folder)
    tifffile.imwrite(f, x.astype("f8"), metadata=None)
    with pytest.raises(ValueError, match="float32"):
        rec.load_source(folder)


def test_refuse_mixed_public_inputs_and_links(tmp_path):
    folder = small(tmp_path)
    shutil.copyfile(SAMPLE / "x.tif", folder / "x.tif")
    for axis in "yz":
        tifffile.imwrite(
            folder / (axis + ".tif"), np.ones_like(tifffile.imread(folder / "x.tif")), metadata=None
        )
    with pytest.raises(ValueError, match="Partially"):
        rec.load_source(folder)
    (folder / "x.tif").unlink()
    (folder / "x.tif").symlink_to(SAMPLE / "x.tif")
    with pytest.raises(ValueError, match="regular"):
        rec.load_source(folder)


def test_transfer_cli(tmp_path, capsys):
    main(["transfer", "list"])
    assert len(json.loads(capsys.readouterr().out)) == 18
    main(["transfer", "point", "2399.5", "3167.5", "1759.5", "--source", A, "--target", C])
    assert json.loads(capsys.readouterr().out)["method"] == "legacy"
    main(["transfer", "mesh", str(SAMPLE), str(tmp_path / "new"), "--auto"])
    assert json.loads(capsys.readouterr().out)["counts"]["retained"] == 14377
    with pytest.raises(SystemExit) as err:
        main(["transfer", "mesh", str(SAMPLE), str(tmp_path / "impossible"), "--target", B])
    assert err.value.code == 2 and not (tmp_path / "impossible").exists()


def test_effective_defaults_are_visible():
    defaults = {k: rec.applied_method(m) for k, m in rec.inventory()["pairs"].items()}
    assert {k for k, m in defaults.items() if m == "guarded"} == {
        "1218",
        "0268",
        "0343",
        "0306B",
        "0175B",
    }
    assert {k for k, m in defaults.items() if m == "affine"} == {"0483A", "0490B"}
    assert defaults["1447"] == "legacy"
    assert list(defaults.values()).count("ordinary") == 10
    pred = rec.point([3000, 3000, 3000], "20250821151803")
    assert pred["applied_method"] == "ordinary" and pred["new_wave_weight"] == 0
