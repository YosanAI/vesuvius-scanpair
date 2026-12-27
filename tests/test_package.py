"""Real inputs, a saved pair, and a reader independent of the Zarr writer."""

import json

import numpy as np
import pytest
import tifffile
import zarr

from scanpair import A, B
from scanpair.cli import main
from scanpair.export import check, save
from scanpair.mesh import Mesh, read, write
from scanpair.volumes import array_hash, sha


def test_known_pair(example):
    assert example.images.shape == (2, 31, 64, 64)
    assert example.images.dtype == np.uint8
    p = example.probe(1663, 2139, 15)
    assert p == {
        "x": 1663,
        "y": 2139,
        "layer": 15,
        "A": 132,
        "B": 138,
        "support": 3,
        "source_present": True,
    }
    assert example.metadata["counts"] == [67084, 12400, 0, 47492]
    assert example.common.all(0).sum() == 1532
    assert np.array_equal(example.support, (example.images[0] > 0) + 2 * (example.images[1] > 0))
    assert example.present.all()
    assert (
        array_hash(example.images[0])
        == "fa9da09145bb4b5e8665a64d3cfbb34b2ee11ed049b372028815efca9a5c966e"
    )
    assert (
        array_hash(example.images[1])
        == "d0ecd2a099c54274e3c58ca52c82ceaa1c023a02a62ebe6769b2efc674f57ea7"
    )
    with pytest.raises(ValueError):
        example.probe(0, 0, 0)
    with pytest.raises(ValueError):
        example.probe(1663, 2139, 31)
    with pytest.raises(ValueError):
        example.probe(1663.25, 2139, 15)


def test_roundtrip_ome_and_tifxyz(tmp_path, example):
    out = tmp_path / "pair"
    report = save(example, out)
    assert report["center"] == example.probe(1663, 2139, 15)
    with pytest.raises(FileExistsError):
        save(example, out)
    g = zarr.open_group(out / "pair.ome.zarr", mode="r", zarr_format=2)
    assert g.attrs["scanpair"]["volumes"] == [A, B]
    assert g["labels"].attrs["labels"] == ["support"]
    assert np.array_equal(g["0"][:], example.images)
    assert np.array_equal(g["labels/support/0"][:], example.support)
    assert g["0"].chunks == (1, 1, 64, 64)
    for obj, n in [(g, 0), (g["labels/support"], 1)]:
        m = obj.attrs["multiscales"][0]
        assert m["version"] == "0.4"
        assert [x["name"] for x in m["axes"]] == list("czyx")[n:]
        scale, offset = m["datasets"][0]["coordinateTransformations"]
        assert scale["scale"] == [1, 8.64, 1, 1][n:]
        np.testing.assert_allclose(offset["translation"], [0, -129.6, 2107, 1631][n:])
    target = read(out / "transferred.tifxyz")
    assert np.array_equal(target.xyz, example.transferred.xyz)
    assert np.array_equal(target.valid, example.transferred.valid)
    for i, k in enumerate("xyz"):
        assert np.array_equal(
            tifffile.imread(out / "transferred.tifxyz" / (k + ".tif")), target.xyz[..., i]
        )
    assert check(out)["verified"]


def test_checksum_and_numerical_replay(tmp_path, example):
    out = tmp_path / "pair"
    save(example, out)
    key = "pair.ome.zarr/0/1.15.0.0"
    chunk = out / key
    data = bytearray(chunk.read_bytes())
    data[32 * 64 + 32] += 1
    chunk.write_bytes(data)
    with pytest.raises(ValueError, match="incomplete"):
        check(out)
    # Updating a manifest cannot make a changed Zarr tile agree with the sources.
    manifest = out / "checksums.json"
    files = json.loads(manifest.read_bytes())
    files[key] = sha(data)
    manifest.write_text(json.dumps(files))
    with pytest.raises(ValueError, match="OME-Zarr differs"):
        check(out)
    (out / "alias").symlink_to(chunk)
    with pytest.raises(ValueError, match="Symbolic links"):
        check(out)


def test_mask_reduction_and_no_stale_metadata(tmp_path):
    m = Mesh(
        np.arange(12, dtype="f4").reshape(2, 2, 3),
        np.array([[0, 1], [1, 1]], bool),
        (0.05, 0.05),
        {"area": 200},
    )
    out = tmp_path / "mesh"
    info = write(out, m, {"target_volume": B})
    assert info["target_volume"] == B
    assert "area" not in read(out).meta
    assert np.all(read(out).xyz[0, 0] == -1)
    mask = np.ones((4, 6), "u1") * 255
    mask[3, 2] = 0
    tifffile.imwrite(out / "mask.tif", mask)
    assert read(out).valid.tolist() == [[False, True], [False, True]]
    tifffile.imwrite(out / "mask.tif", mask[:3])
    with pytest.raises(ValueError, match="multiples"):
        read(out)
    with pytest.raises(FileExistsError):
        write(out, m, {})


def test_cli_offline(tmp_path, capsys):
    main(["list"])
    segments = json.loads(capsys.readouterr().out)
    assert len(segments) == 18
    assert [s["segment"] for s in segments if s["warning"]] == ["20260928183143"]
    out = str(tmp_path / "pair")
    main(["demo", out])
    assert json.loads(capsys.readouterr().out)["center"]["B"] == 138
    main(["check", out])
    assert json.loads(capsys.readouterr().out)["verified"]
    main(["point", "3615.5", "4959.5", "22559.5"])
    assert json.loads(capsys.readouterr().out)["target"] == B
    with pytest.raises(SystemExit) as e:
        main(["demo", out])
    assert e.value.code == 2 and "new output" in capsys.readouterr().err
