"""Replay real VC3D edit deltas against the packaged grids. Optional read-only store extraction.

The optional extraction is specific to the November 2026 build, a fresh import and one save.
It never attaches to VC3D. Close the disposable project before reading its store.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
from catalogue import ROOT
from vc3d_roi import SITES

from scanpair.mesh import Mesh
from scanpair.reconstruction import get_map, inventory, transfer_grid

PROOF = ROOT / "vc3d"
PUBLIC = ROOT.parent / "demo/public/transfer"


def sha(grid):
    return hashlib.sha256(grid.astype("<f4").tobytes()).hexdigest()


def grids(key):
    examples = json.loads((PUBLIC / "samples.json").read_bytes())
    index = inventory()
    model = get_map(index["pairs"][key]["source"])
    for tag in SITES[key]:
        site = next(r for r in examples["sites"] if r["id"] == tag)
        seg = site["segment"]
        info = examples["surfaces"][seg]
        xyz = np.frombuffer(gzip.decompress((PUBLIC / info["file"]).read_bytes()), "<f4").reshape(
            info["rows"], info["cols"], 3
        )
        source = Mesh(xyz, (xyz >= 0).all(axis=-1), tuple(info["scale"]), {})
        result = transfer_grid(source, model)[0]
        yield seg, result, model["target"]


def extract(key, store, out):
    changes = {}
    with closing(sqlite3.connect(store.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for sid, source, target in grids(key):
            ident, meta = db.execute(
                "SELECT uuid,meta FROM objects WHERE name=? AND kind='surface'", (sid,)
            ).fetchone()
            assert json.loads(meta)["coordinates"] == {"volume_uuid": target, "scale_factor": 1}
            revisions = db.execute(
                """SELECT uuid,parent_uuid FROM geometry_revisions
                WHERE object_uuid=? ORDER BY created_at""",
                (ident,),
            ).fetchall()
            head = db.execute(
                "SELECT revision_uuid FROM geometry_heads WHERE object_uuid=?", (ident,)
            ).fetchone()[0]
            assert 1 <= len(revisions) <= 2 and revisions[-1][0] == head
            assert revisions[0][0] == (revisions[-1][1] or head)
            h, w = source.valid.shape

            def decode(chunks, source=source, h=h, w=w):
                pts = np.empty_like(source.xyz)
                assert len(chunks) == ((h + 127) // 128) * ((w + 127) // 128)
                for i in range(len(chunks)):
                    y, x = divmod(i, (w + 127) // 128)
                    view = pts[y * 128 : (y + 1) * 128, x * 128 : (x + 1) * 128]
                    view[:] = np.frombuffer(chunks[i], "<f4").reshape(view.shape)
                return pts

            chunks = dict(
                db.execute(
                    """SELECT a.chunk_index,c.data FROM geometry_revision_chunks a
                JOIN geometry_chunks c ON c.hash=a.hash WHERE a.revision_uuid=? AND a.array_name='points'""",
                    (revisions[0][0],),
                ).fetchall()
            )
            np.testing.assert_array_equal(decode(chunks), source.xyz)
            current = dict(
                db.execute(
                    """SELECT chunk_index,data FROM geometry_current_chunks
                       WHERE object_uuid=? AND array_name='points'""",
                    (ident,),
                ).fetchall()
            )
            now = decode(chunks | current)
            np.testing.assert_array_equal((now >= 0).all(axis=-1), source.valid)
            changed = np.argwhere((source.xyz != now).any(axis=-1))
            changes[sid] = [[int(i), int(j), *now[i, j].tolist()] for i, j in changed]
            print(sid, len(changed), sha(now))
    with out.open("x") as f:
        json.dump(changes, f, separators=(",", ":"))
        f.write("\n")


def verify():
    for key in SITES:

        def load(name, key=key):
            return json.loads((PROOF / f"{name}{key}.json").read_bytes())

        default = load("initial")
        saved = load("post-save")
        assert saved == load("reopened")
        delta = load("changes")
        job = json.loads(
            (PROOF / ("save-job.json" if key == "1447" else "save-job0343.json")).read_text()
        )
        assert job["kind"] == "segmentation.save" and job["state"] == "succeeded"
        for sid, result, target in grids(key):
            orig = default[sid + "-0"]
            assert orig == saved[sid + "-0"]
            assert sha(result.xyz) == orig["stored_sha256"] == orig["original_sha256"]
            assert orig["coordinates"] == {"volume_uuid": target, "scale_factor": 1}
            assert orig["valid_unchanged"] and orig["changed"] == 0
            final = saved.get(sid + "-1", orig)
            now = result.xyz.copy()
            for i, j, x, y, z in delta[sid]:
                assert result.valid[i, j]
                now[i, j] = [x, y, z]
            np.testing.assert_array_equal((now >= 0).all(axis=-1), result.valid)
            diff = np.linalg.norm(now - result.xyz, axis=-1)
            assert len(delta[sid]) == final["changed"] == np.count_nonzero(diff)
            assert np.isclose(diff.max(), final["max_vox"], rtol=0, atol=1e-6)
            assert sha(now) == final["stored_sha256"]
            print(
                "VC3D import and stored geometry replay",
                sid,
                "changed",
                len(delta[sid]),
                "max delta",
                diff.max(),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extract", choices=SITES)
    p.add_argument("--store", type=Path)
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    if args.extract:
        if not args.store or not args.out:
            p.error("Extraction needs a closed --store and new --out")
        extract(args.extract, args.store, args.out)
    else:
        verify()
