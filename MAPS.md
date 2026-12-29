# Using the reconstruction maps

[Viewer](https://vesuvius-scanpair.netlify.app/) · [Install](README.md#install-and-export-offline) · [Study](research/README.md) · [Map inventory with SHA-256](src/scanpair/data/reconstructions/index.json) · [Separate scans](RESCANS.md)

Each link below downloads one JSON document in the repository. In the viewer, **Maps** lists every pair and saves the same bytes. Choose by the complete volume ID. An ID such as PHerc1447 can have multiple acquisitions and incompatible reconstructions. All 18 pairs here run **original A → alternate C**, at level 0, scale factor 1. The pitch is the same in each direction within a pair.

| PHerc map | Acquisition | A | C | µm | Default | New gate |
| --- | --- | --- | --- | ---: | --- | --- |
| [1447](src/scanpair/data/reconstructions/1447.json) | `20250509011039` | `20250521151220` | `20261223155235` | 8.640 | legacy | periodic |
| [1218](src/scanpair/data/reconstructions/1218.json) | `20250510170249` | `20250521120456` | `20261223210333` | 8.640 | guarded | periodic |
| [0268](src/scanpair/data/reconstructions/0268.json) | `20250511054932` | `20251110183117` | `20261223214137` | 8.640 | guarded | periodic |
| [0211](src/scanpair/data/reconstructions/0211.json) | `20250720140115` | `20250821151803` | `20261223201402` | 9.362 | ordinary | ordinary |
| [0257](src/scanpair/data/reconstructions/0257.json) | `20250720113058` | `20250821151750` | `20261223202814` | 9.362 | ordinary | ordinary |
| [1203](src/scanpair/data/reconstructions/1203.json) | `20250720004030` | `20250820131727` | `20261223201356` | 9.362 | ordinary | ordinary |
| [0125](src/scanpair/data/reconstructions/0125.json) | `20250720091415` | `20250821151825` | `20261223220532` | 9.362 | ordinary | ordinary |
| [0191](src/scanpair/data/reconstructions/0191.json) | `20250720024445` | `20250821151635` | `20261223220531` | 9.362 | ordinary | ordinary |
| [0358](src/scanpair/data/reconstructions/0358.json) | `20250719150703` | `20250821151737` | `20261223203033` | 9.362 | ordinary | ordinary |
| [0813](src/scanpair/data/reconstructions/0813.json) | `20250720160015` | `20250821151723` | `20261223203449` | 9.362 | ordinary | ordinary |
| [0343](src/scanpair/data/reconstructions/0343.json) | `20250509220833` | `20250521140437` | `20261223155043` | 8.640 | guarded | periodic |
| [0306B](src/scanpair/data/reconstructions/0306B.json) | `20250510062844` | `20250521133212` | `20261202112005` | 8.640 | guarded | periodic |
| [0175B](src/scanpair/data/reconstructions/0175B.json) | `20250510115222` | `20250521125822` | `20261223152650` | 8.640 | guarded | periodic |
| [0483A](src/scanpair/data/reconstructions/0483A.json) | `20250510022723` | `20250521140913` | `20261223153213` | 8.640 | affine | periodic |
| [0139](src/scanpair/data/reconstructions/0139.json) | `20250720065842` | `20250728140407` | `20261223220525` | 9.362 | ordinary | ordinary |
| [0814](src/scanpair/data/reconstructions/0814.json) | `20250719170512` | `20250804134230` | `20261223201937` | 9.362 | ordinary | ordinary |
| [0490A](src/scanpair/data/reconstructions/0490A.json) | `20250509181146` | `20250521151210` | `20261223153121` | 8.640 | ordinary | insufficient |
| [0490B](src/scanpair/data/reconstructions/0490B.json) | `20250509082300` | `20250521151215` | `20261223160523` | 8.640 | affine | insufficient |

`legacy` is the earlier full PHerc1447 field. `guarded` means the newly selected periodic fit blending into the ordinary spline. `ordinary` means the ordinary fit alone. A stored `selected: guarded` with a nonperiodic decision runs ordinary. The CLI and receipt expose `applied_method`. `affine` is the new same-control affine. The two 0490 records are separate grids from one scroll. PHerc0306B uses its December **2** target. The official PHerc0125 registration for another reconstruction cannot be substituted for the December 23 target.

## Move a grid

```sh
scanpair transfer list
scanpair transfer point 2399.5 3167.5 1759.5 --source 20250521151220 --target 20261223155235
scanpair transfer mesh example/PHerc1447-A.tifxyz output/replay-C.tifxyz --auto
scanpair transfer mesh example/PHerc0343-A.tifxyz output/0343-strict.tifxyz --support-only
scanpair transfer mesh example/PHerc0306B-A.tifxyz output/official.tifxyz --method official
```

The point command should return about `[2399.50673344, 3167.51175333, 1686.92288376]`. It checks direction and inversion only. Add `--method ordinary`, `guarded` or `affine` to compare alternatives. `legacy` is only for PHerc1447, `campbell` for the ten primary pairs and `official` for PHerc0306B. The CLI rejects absent methods, mismatched IDs, reverse direction and the separate B acquisition. A request for `guarded` cannot activate a wave that failed calibration.

Use a fresh output path outside the source directory. The original stays intact. With an untagged private mesh, **first verify** the frame in its originating project. For example, only if it really belongs to the PHerc0343 A volume below, use

```sh
scanpair transfer mesh my-A.tifxyz output/my-C.tifxyz \
  --source 20250521140437 --target 20261223155043 --confirm-level-zero
```

### Input contract

* Supply one `meta.json` with `format` set to `tifxyz`, positive `scale` in row, column order and three equally shaped float32 TIFF planes, `x.tif`, `y.tif` and `z.tif`. Keep the original UV sampling scale. That pair of values describes the raster grid. It does **not** multiply XYZ. Index a vertex as `plane[v, u]`, zero-based row followed by column. Coordinate values are absolute voxel centers. The first is 0 and the last dimension minus one. Native CT memory is often ZYX.
* Supply `mask.tif` when it exists. It must be an integer plane at the grid size or integer multiples of both dimensions. All subpixels in the corresponding block must be nonzero. Nonfinite or negative coordinates are invalid, including the `−1` sentinel. Holes stay holes. The program never fills them.
* Public identity uses the exact SHA-256 of the metadata and XYZ planes of 33 known grids. Do not mix modified and original files. For independent inputs use an explicit catalog volume ID and unit coordinate scale, for example `"coordinates": {"volume_uuid": "20250521140437", "scale_factor": 1}`. Missing declarations need explicit confirmation. Contradictory IDs, nonzero pyramid level or crop origin, known extra transforms and unexpected orientation are rejected. A plausible but wrong private declaration, missing optional mask or mixture of equal-size private planes can be impossible to detect.
* Use top-left, single-page, single-channel grayscale TIFFs. The browser reads strips and tiles, including supported BigTIFF, LZW and Deflate variants. It limits coordinates to 2 million grid points, masks to 64 million samples, TIFFs to 128 MiB each and JSON to 1 MiB. Use the CLI for larger files or additional TIFF codecs. Work on trusted inputs.

## Inspect a vertex in CT

**Open tifxyz** reads the mesh locally. Choose **UV**, select a vertex, then **Open CT**. For an exact bundled surface, a button can open the available public location. For another position, the dialog gives a command for the selected zero-based column and row. The [ready-to-open window at UV (134, 58)](example/PHerc0343-u134-v58.spct) works offline for the unmodified PHerc0343 example. It is away from the public study center. No CT error score is assigned to this vertex. To rebuild it from the repository root, run the following command.

```sh
scanpair transfer window example/PHerc0343-A.tifxyz output/vertex.spct \
  --uv 134 58 --cache cache/ct --public
```

Open `example/PHerc0343-A.tifxyz` in the viewer, then **Open CT → Open .spct file**. Compare XY and **Fiber plane**, try a blind check, draw on A, change the method and export the full grid. The window stays at the specified vertex until you load another. The fiber plane uses the local U and V tangents. At a hole or a degenerate tangent it may be unavailable. **Fibers** on the public examples is a separate, wider resampling of traced triangles.

* By default the command reads only a checked local cache. With `--public`, it fetches native chunks from the public data bucket. That host can see volume IDs and requested byte ranges, hence an approximate area. No mesh or marks are sent. The hosted viewer requests public assets, including the chosen map. Use the standalone viewer and an already populated cache for disconnected work.
* Each file contains a one-line JSON header, two unwarped uint8 96³ cubes in A, C order (each ZYX) and a binary SHA-256 trailer over the preceding bytes. The source center rounds to the nearest half-integer. The C window uses only the rounded pilot Z offset in [windows.json](src/scanpair/data/reconstructions/windows.json), independent of the comparison map. The viewer checks grid, mask, map, volume IDs, vertex and data digests. This detects accidental mismatches. A checksum alone cannot authenticate someone else's window. Keep this file private if the chosen position is sensitive.
* Only vertices with space for both windows are supported. A missing CT tile supplies zeros. No synthetic fill, model-derived CT reference or automatic error score is added to a private window. Use your own mark and inspect the full C stack. A 3D prediction can project onto a displayed plane while lying outside it.

## Understand the output

The full raster keeps its dimensions and UV connectivity. The output folder contains float32 XYZ TIFFs, a new `meta.json` with target UUID, scale factor, pitch and recomputed bounds, and `mask.tif` (255 retained, 0 omitted). An invalid target vertex has all three coordinates −1. Old normals, labels, eligibility, intensity layers and cached area are not copied. **Do not connect across a gap.** Inspect the new surface in the correct [C volume in VC3D](research/vc3d/README.md).

Read `transfer.json` for source hashes, map digest, selection, frame evidence, counts, output grid digest and region legend. `preview.png` is the UV coverage preview. `region.tif` contains these codes.

| Value | Meaning |
| ---: | --- |
| 0 | Missing, masked or invalid input |
| 1 | Otherwise valid input beyond A |
| 2 | Transformed point outside C, including after float32 conversion |
| 3 | Interior of the new calibration region |
| 4 | Supported, within a transition zone |
| 5 | Retained extrapolation, inspect in CT |
| 6 | In frame but withheld by `--support-only` or **Mask extrapolation** |

`wave_weight.tif` holds the applied **new** blend weight in [0,1]. It is zero on masked points and for other methods, including the older nonlinear field. The region overlay describes the **new** calibration coverage for every comparison. It says nothing about the older field's own training footprint or whether native CT has signal there. It is a distance diagnostic, never a probability. A strict mask that removes the entire grid blocks export.

### Offline Python

```python
import numpy as np
from scanpair.mesh import read
from scanpair.reconstruction import get_map, predict

model = get_map("20250521140437", "20261223155043")
mesh = read("example/PHerc0343-A.tifxyz")
xyz = np.array([mesh.xyz[63, 132]], dtype=float)
q = predict(xyz, model)
print(q.xyz, q.in_frame, q.depth, q.gap, q.wave_weight)
```

`predict` expects finite in-frame XYZ rows. Check `in_frame` before using a result. To reproduce an export use `export_mesh` in [reconstruction.py](src/scanpair/reconstruction.py), which applies both frame tests and writes all diagnostics.

## Coefficient definitions

The portable schema is `scanpair.reconstruction.v1`, release 2.0.0. Compare each file's SHA-256 with the [index](src/scanpair/data/reconstructions/index.json). The installed runtime also pins the index. Shapes are XYZ. All distances below are voxels unless explicitly marked µm. [Python equations](src/scanpair/reconstruction_model.py) and [browser evaluator](demo/src/transfer/model.js) are executable specifications.

1. For an absolute matrix transform multiply `[x,y,z,1]` by the transpose of the stored 3 × 4 matrix. The Campbell and official matrices in the maps already run **A → C**. Their published C → A versions were inverted once. Do not invert again.
2. For a fitted displacement model, let `p` be a row vector and `u = (p − origin) / scale` componentwise. Start at `p + linear[0] + u @ linear[1:]`. Subtract the sum over knots of `norm(u − knots[i]) × radial[i]`. Knots are normalized. The recorded smoothing `lam` and Z distance factor `aspect` specify fitting, already reflected in coefficients and scale.
3. When `wave` is present, add `harmonics(p) @ effects`. Write `a,b = (p.xy − axis) / radius`, `r = sqrt(a² + b² + 0.1²)`, `t = 2π(p.z − z0)/period` and `h = hand`. Put `L = a sin(t) + h b cos(t)` and `M = a cos(t) − h b sin(t)`. In order, include `[L,M]` unless mode is `unit`, `[L/r,M/r]` unless `linear`, `[sin(t),cos(t)]` for `offset` or `second`, then `[2LM/r²,(M²−L²)/r²]` only for `second`. Coefficients fit XYZ jointly. The soft radius removes the angular singularity. Periods are in **A slices**.
4. Let `d = −max(planes[:,:3] @ p + planes[:,3])` be the signed minimum distance to the hull planes and `g` the distance to the nearest control. For `S(x) = t²(3−2t)` with `t` clamped to [0,1], the calibration weight is `S(d/160) × S((1900−g)/800)`. Supported means `d ≥ 0` and `g ≤ 1900`. Only if the gate passed and `guarded` is requested, add the weight times the difference between the entire periodic and ordinary predictions. A failed gate or zero weight leaves ordinary.
5. PHerc1447 `legacy` solves `A = L C + b + R(C)` for C. Start with the inverse affine, then iterate `C ← L⁻¹(A − b − R(C))` until the maximum change is below 2 × 10⁻⁷ voxels, at most ten iterations. `R` includes the complete harmonic basis and a trilinearly interpolated residual lattice. Decode the base64 lattice as signed little-endian int16, reshape in C order to `grid_shape` indexed by XYZ and component, multiply interpolated values by `gain`. See [the basis and stopping test](src/scanpair/transforms.py). The supplied NPZ and JSON encode the same historical model. Its period is in **C slices**.

[Matching, selection and limitations](research/README.md) · [Data rights](NOTICE.md) · [Raw and offline reproduction](research/REPRODUCE.md)
