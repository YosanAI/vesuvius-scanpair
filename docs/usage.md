# Working with a pair

[Back to ScanPair](../README.md) · [Viewer](https://vesuvius-scanpair.netlify.app/) · [Method](method.md)

## Choose a trace and a rectangle

`scanpair list` returns 18 supported PHerc1447 segment IDs, raster dimensions and counts of retained vertices. Select an ID as a string. The two example commands below exercise the two layouts in the public A surface store. They read the necessary public tiles and the small volume in B surrounding all requested samples.

```sh
scanpair crop 20250502180748 output/raw --box 384 1152 128 128
scanpair crop 20250703025628 output/compressed --box 1472 384 128 128
scanpair check output/raw
scanpair check output/compressed
```

| A surface store | Middle pixel X, Y | Layer | A, B | Samples positive on both sides |
| --- | --- | ---: | --- | ---: |
| Uncompressed, slash-separated | 448, 1216 | 15 | 128, 129 | 507,904 |
| Blosc LZ4, dot-separated | 1536, 448 | 15 | 137, 133 | 507,904 |

`--box X Y WIDTH HEIGHT` starts at the upper left. Use integer pixel indices from zero. A rectangle covers `[X,X+WIDTH) × [Y,Y+HEIGHT)`. Each side must be 1–256 pixels. `--layers FIRST LAST` includes both ends in 0–30 and defaults to all 31 planes. The maximum native read is 512 tiles and 64 Mi voxels. Large, folded, or disconnected regions can exceed this limit even for a small raster crop. Reduce the rectangle or request fewer layers. `--workers 1` runs the native tile reads sequentially.

### Which coordinates am I looking at?

- A **surface pixel** has X increasing with column and Y with row. The grid scale is 0.05 nodes per pixel. Sample the continuous grid at row `(Y + 0.5) × 0.05` and column `(X + 0.5) × 0.05`.
- A **native position** is an XYZ vector in level-zero voxel centres of the named volume. Arrays holding those voxels use ZYX order. XYZ bounds are lower-inclusive and upper-exclusive.
- **Layer K** follows the published surface convention. K = 15 lies on the interpolated trace. K = 0 is +129.6 µm along its oriented normal and K = 30 is −129.6 µm. The sign depends on UV orientation. It has no implied recto or verso meaning.

```sh
scanpair locate 20250702235910 1663 2139 --layer 15
scanpair point 3615.5 4959.5 22559.5
scanpair point 5120.82577643 3903.79730008 22835.69846637 --from-volume 20261223111419
```

`locate` interpolates the transferred B mesh and reports the sample position, normal and offset. At the reference pixel B XYZ is approximately (4587.062109, 6430.008469, 13030.233392). This command does not fetch intensities. `point` maps arbitrary native coordinates in either direction with the direct field. A false `inside_fitted_height` flags extrapolation. A true flag only checks height. Neither command establishes tissue support.

### Use a local trace

Supply `--source path/to/original.tifxyz` to `mesh`, `locate` or `crop`. Use the four unmodified files `meta.json`, `x.tif`, `y.tif` and `z.tif` named by the [catalog](../src/scanpair/data/catalog.json). Original object hashes and the decoded grid must match. Other grids, a different reconstruction or an already transferred mesh need their own validation. An offline `mesh` or `locate` run needs only these four files and the installed package. `crop` still needs the public images.

```sh
scanpair mesh 20250502185519 output/spline.tifxyz --method spline
scanpair mesh 20250502185519 output/inspect.tifxyz --frame-only
```

The first command uses the conservative domain of the direct transfer. The second checks only frame membership, retaining vertices that may be outside the calibrated height range or lack signal. Use this mode only for geometry inspection. Outputs always go into new directories. Keep them separate from the originals.

## Read the results

```python
import json
from pathlib import Path

import numpy as np

root = Path("output/example")
meta = json.loads((root / "pair.json").read_text())
with np.load(root / "pair.npz", allow_pickle=False) as pair:
    a, b = pair["images"]               # each K, Y, X
    paired = pair["support"] == 3      # K, Y, X
    tile_present = pair["present"]     # Y, X
    i = 15 - meta["layers"][0]         # for crops that include layer 15
    print(a[i, 32, 32], b[i, 32, 32], paired[i, 32, 32])
    print(paired.all(axis=0).sum())
```

The source is the published A layer stack. B is interpolated and rounded to uint8. Values are display intensities, not calibrated attenuation coefficients. Direct subtraction cannot establish composition. Bit 0 in `support` requires a present A object and positive A value. Bit 1 requires a valid B surface patch and at least 0.999999 interpolation weight on positive B voxels. The values 0, 1, 2 and 3 encode neither, A only, B only and both. `present` distinguishes a missing A object from a returned zero in that object.

### OME-Zarr and tifxyz

The output uses NGFF 0.4 metadata in a Zarr v2 store. The intensity array has one uncompressed chunk per channel and layer. Each label chunk spans one layer. The first array axis of the intensities is A then B. Use `pip install -r requirements-test.txt` for the independent Zarr reader.

```python
import zarr
g = zarr.open_group("output/example/pair.ome.zarr", mode="r", zarr_format=2)
print(g["0"].shape, g["labels/support/0"].shape)
print(g["0"][:, 15, 32, 32])
```

The NGFF z axis increases with the file index. Its scale is **+8.64 µm** and its translation is `(FIRST − 15) × 8.64`. Its value is the **negative** of `signed_normal_um` in `pair.json`. NGFF Y and X are surface pixels with unit step and the saved crop translation. A curved surface has no single global native-XYZ affine.

`transferred.tifxyz/` contains three float32 planes with X, Y and Z in B voxels, an 8-bit mask (0 or 255), `meta.json` and `transfer.json`. Invalid nodes are (−1, −1, −1). The new UUID is derived from the target grid, scale and volume. Input area, normal maps and labels are not inherited. The grid spans the original trace, even if the texture crop covers only part of it.

### Read a browser download

```python
import json
import numpy as np
with np.load("PHerc1447-R09.0-direct-0-30.npz", allow_pickle=False) as pair:
    print(json.loads(pair["metadata"].tobytes()))
    print(pair["layers"], pair["images"].shape, pair["support"].shape)
    print(pair["source_xyz"].shape, pair["target_xyz"].shape)
```

The viewer’s `layers` are the actual indices included. `guarded` is the 2D common comparison mask on benchmark windows only. It is stricter than positive sample support. Each export preserves the entire loaded square and full trace grids. The split and pan affect display only.

## Integrity and troubleshooting

- `scanpair check PATH` verifies the manifest and recomputes from `inputs.npz` without network access. A local manifest detects changes to a saved pair. It cannot authenticate an untrusted producer. For independent checks use `demo --public` or the [benchmark pins](../benchmarks/README.md).
- Missing public objects with fill value zero are recorded. A transport error, unexpected byte range, changed metadata, failed checksum or unsupported codec stops the read. Retry a failed transfer later. Use the offline demo while offline.
- If the valid 4 × 4 neighborhood is incomplete, that part of the B layer stays blank. A crop with no common pixels fails. Try one of the published rectangles before moving the window.
- A grid mismatch can reflect a changed mesh, wrong volume or platform-dependent rounding. Use the pinned environment first. Do not override the hash check to make an unverified transfer appear valid.

Keep [source credit and data terms](../NOTICE.md) with exports.

## Rebuild an entire trace

The complete direct transfer of trace `20250702235910` is available as a reproducible tiled build. You need the repository checkout, [test dependencies](../requirements-test.txt) including Zarr, about 2 GB of free disk and a reliable connection. The finished store is about 250 MiB. For a small first example, `scanpair demo output/example` works offline.

```sh
python -m pip install -r requirements-test.txt .
python scripts/whole_trace.py --out output/PHerc1447.ome.zarr --cache cache/whole
python scripts/whole_trace.py --check output/PHerc1447.ome.zarr
```

The build uses [whole.json](../benchmarks/whole.json) to pin the source objects, B bounds, native crops and three output arrays in each of 156 tiles. A contains 392 objects plus its descriptor and 232 known missing tiles in this snapshot. These recorded absences are represented by zero fill. A newly failed download cannot be treated as a known absence. B needs 113 native reads covering about 1.09 GB of decoded data. The other tiles have no supported B patch. The writer measures each 256 × 256 region independently, trims at the raster edge, validates the hashes and reads the completed store back before installing it.

If interrupted, repeat the same build command with the same cache. It reuses verified raw inputs. Use `--offline` to prohibit all network requests, or `--check` to validate an existing output without a cache. Input hashes, present and absent source tiles, array order, offsets and support are preserved. The final output contains a single NGFF image with support labels. Its chunks are compressed with zlib and hold all 31 layers, in contrast to the one-layer chunks of the small export.

```python
import zarr
g = zarr.open_group("output/PHerc1447.ome.zarr", mode="r", zarr_format=2)
print(g["0"].shape)                      # (2, 31, 2980, 3240)
print(g["0"][:, 15, 2139, 1663])         # [132, 138]
print(g["labels/support/0"][15, 2139, 1663])  # 3
```

The 299,311,200 layer samples partition into 142,054,401 with neither side positive, 3,732,399 with A alone, 361 with B alone and 153,524,039 with both. Exactly 4,952,069 raster pixels have support in both channels at every depth. These counts describe coverage of a single trace. It is deliberately separate from the [48-window evaluation](../benchmarks/README.md).

### Reproduce the full-trace figure

After the build above, install the [figure dependencies](../requirements-viewer.txt). The plotting command checks all 156 tiles before it uses them. It writes the [whole-trace comparison](figures/trace.png) and the two window comparisons. The layer-15 overviews use box averaging, and the two details retain the original pixels. The coordinates above each detail give its top left. Use the support labels when interpreting a dark area. Display values at or below 27 also map to black.

```sh
python -m pip install -r requirements-viewer.txt
python scripts/figures.py --out output/figures --whole output/PHerc1447.ome.zarr
```
