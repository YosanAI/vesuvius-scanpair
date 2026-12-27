# Reproduce the measurements

[Overview](../README.md) · [Map and sampling equations](../docs/method.md) · [Window CSV](results/windows.csv) · [Position CSV](results/positions.csv)

Run commands from the repository root after [installing ScanPair](../README.md#rebuild-a-real-crop). The numerical code uses a CPU. For reproducible timing, start with `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`. Use new names for output files.

## Offline replay

```sh
python benchmarks/run.py --json results.json
python benchmarks/tables.py --out output/tables
```

The first command refits the endpoint maps, checks directions and scale, derives each error from a measured local offset, checks spatial overlap and recomputes the summary from 369,024 saved correlation coefficients. It keeps the auxiliary C → A calibration fixed. The second writes the two CSV files. The unit tests also independently check the row and column ranks by strict diagonal comparisons.

The supplied offsets and score matrices are measurements. An offline pass tests their consequences. It cannot show that a remote volume still serves the same bytes.

## Fresh public inputs

Start small. These commands verify the original mesh, native CT blocks, published layers and resulting scores at one position and one window.

```sh
python benchmarks/run.py --public positions --position 0
python benchmarks/run.py --public windows --window R09.0
```

Use a new cache to require fresh retrieval. The script uses anonymous HTTPS byte ranges against the official bucket. It validates Zarr metadata, shard index CRC32C, byte ranges, decoded block hashes, individual surface objects and rebuilt stack hashes. On interruption, use the same cache path. Verified objects are reusable. A changed or corrupt object raises an error.

```sh
python benchmarks/run.py --public all --cache cache/study --json public.json
python benchmarks/run.py --cached all --cache cache/study --json cached.json
python benchmarks/select_windows.py --offline --cache cache/study
python benchmarks/verify_vertices.py --cache cache/study
```

`--public all` uses many small requests. The B blocks for the 48-window study alone occupy 138,889,880 bytes decoded. Allow at least 1 GB of free space for this benchmark. `--workers 1` limits parallel native tile reads. `--cached` never falls back to the network. The top-level results always cover the full offline study. Read `verified_inputs` or `local_inputs` in the JSON for the subset actually regenerated. For example, `--public positions --position 58` replays a rejection.

- `--public grids` verifies the 18 original mesh downloads, transfer hashes, height flags and the complete conservative mask against saved signal observations. It does not reread 434,096 pairs of native voxels.
- `verify_vertices.py` separately requests real A and B observations at a stratified sample. By default it checks the middle vertex in raster order of every nonempty joint signal, tile presence and height class on each trace. This is a deterministic spot check, not a random estimate of alignment error.
- `select_windows.py` reconstructs the window selection and both native boxes from geometry, the conservative flags and earlier footprints. It never reads candidate images or scores. Omit `--offline` to fetch missing grids.
- `--public positions` rematches the 256 held-out locations. `--public windows` rebuilds the complete CT and support arrays for all 48 windows and recalculates each correlation, coverage and lateral control. Both checks reject changed inputs or results. No data are uploaded.

## Native matching

[positions.jsonl](positions.jsonl) supplies the fixed boxes, A coordinates, B seeds, input digests and recorded offsets. The 256 sites are two ordered blocks of 128. For each, take a 64³ A cube and resample B onto its grid around the seed using the stored linear pose. The same search centre is used for every candidate model.

[match.py](match.py) implements an independent local matcher. It requires at least 97% positive values in each cube, subtracts Gaussian responses at σ 0.86 and 4 voxels and searches a 32³ central template within ±12 voxels by normalized cross-correlation. It rejects a boundary peak, a peak below 0.44, insufficient texture or separation below 0.035 outside the three-sample neighborhood. A symmetric gradient solve refines the displacement in both directions. Inconsistent or unstable shifts are rejected. Average the signed estimates, transform the offset through the linear part of the search pose and add the B seed. [metrics.py](metrics.py) measures the Euclidean distance from each map prediction to this common local target in B voxels. A reported discrepancy must be **strictly greater than 1**, or 8.139 µm.

Position 58 hit the search boundary and 199 had a competing peak. Each block contributed 127 retained positions. The two measurements are image-based estimates from this scroll. They are not manual landmarks.

| Map | > 1 in first 127 | > 1 in second 127 | Median | 95th percentile | Maximum |
| --- | ---: | ---: | ---: | ---: | ---: |
| Affine | 124 | 122 | 6.0636 | 16.7469 | 23.2704 |
| Spline | 34 | 27 | 0.7260 | 1.4095 | 2.4511 |
| Direct | 8 | 9 | 0.4452 | 1.0685 | 1.6717 |
| Via C | 5 | 8 | 0.4517 | 1.0010 | 1.5888 |

Direct has smaller distance at 204 positions and larger distance at 50 against the plain spline. Against via C the split is 135 and 119. Even the affine baseline has one smaller distance. A different error threshold can change the ordering. The [position table](results/positions.csv) includes both rejections with blank distances.

## Sampling protocol and exclusions

The checkpoint trace `20250702235910` is excluded. The 17 other traces have 89,357 possible 128 × 128 squares on a 64-pixel raster lattice. Process segments in identifier order. Within a segment, sort candidates by SHA-256 of the UTF-8 text `E131/1/SEGMENT/Y/X` using unpadded decimal coordinates. Stop at three accepted squares per segment. [selection.json](selection.json) records the examined prefix and exclusions.

Require at least 64 raster pixels of separation in one dimension from the earlier named comparison rectangles and at least 320 pixels between new centres on the same trace in maximum norm. Require 98% conservative geometric support, matching geometry masks, valid scan bounds and an A box at least 64 A voxels in maximum norm from the accepted native controls. A boxes must remain disjoint. Cap a combined B box at 256 voxels per side and 16,777,216 voxels in total.

Of 2,788 examined proposals, 2,356 had empty local geometry, 168 had no supported patch, 152 had too little geometry, 38 were near earlier views, 19 failed same-trace spacing and 7 overlapped a previous native A box. The first trace (`20250502180708`) had no eligible square in 2,160 candidates. The remaining 16 supplied three each. **All 48 fixed windows were retained** out of a capacity of 51. There was no replacement after scoring.

### How independent are the sites?

The half-open boxes of validation positions, of windows and between those two sets are disjoint in both native frames. Neither set intersects a native calibration box. The minimum A window-to-control distance was 84.5 voxels. Earlier surface views on the same trace were at least 80 raster pixels away. These are spatial checks, not proof of statistical independence.

The native test positions are also separate from the coarse searches. Two **surface windows** touch earlier coarse-search boxes. R11.2 intersects a rejected search and R12.1 intersects accepted searches. Omitting both leaves 46 windows, with 1,172 exact forward matches for direct, 1,046 for spline and 1,132 via C out of 1,288. These totals weight windows equally because the exclusion unbalances groups. The JSON also reports omissions of the three w058 windows and the combined exclusion. See [Villa #3076](https://github.com/ScrollPrize/villa/issues/3076).

## Layer matching

[windows.jsonl](windows.jsonl) pins every source object, grid, block, mask and intensity stack. A comes from the public 116 keV layers. B uses the same native block for all maps, the same UV positions, the same physical depth steps and a common support rule. The geometry and normals differ by method. The direct field’s conservative vertex mask was used to define the starting domain. Via C adds a separately calibrated field. Interpret the results conditional on those choices.

1. Keep only pixels with a present A object and positive values on **all 155 planes** (five stacks × 31 layers). Keep an interior pixel only if its entire 29 × 29 neighborhood also qualifies. This removes a 14-pixel halo, including at image edges. The 785,855 common pixels reduce to 464,656 interior pixels. Every window has at least 4,096.
2. Apply a difference of Gaussian filters in XY only. The standard deviations are 0.7 and 3.5 pixels with respective radii of 3 and 14. Pearson correlation uses the shared interior. No layer smoothing or per-method cropping is allowed.
3. Use the 28 A query layers other than 11, 15 and 19. Compare each with **all 31** B candidates, including the omitted query indices. A hit requires a unique maximum at the same index. Reverse the lookup by transposing the same matrix. Texture r averages the intended diagonal, never the best candidate score. Average the three windows per segment, then give each segment equal weight.
4. Compare each intended response with the best adjacent layer and the reversed-depth candidate. Also compare against a 20-column lateral shift where both endpoints pass the guard. Keep unfiltered scores and the three reserved queries as diagnostics. [scores.npz](scores.npz) has dimensions window × method × filter × query × candidate. Method order is direct, affine, spline, composed. Filter order is band-pass, unfiltered.

### Gains and losses

| Direct compared with | Mean gain in texture r | Window wins / losses | Segment wins / losses | Forward exact gains / losses / unchanged |
| --- | ---: | --- | --- | --- |
| Affine | +0.85878 | 48 / 0 | 16 / 0 | 1,160 / 3 / 181 |
| Spline | +0.01786 | 40 / 8 | 14 / 2 | 126 / 0 / 1,218 |
| Via C | +0.00193 | 24 / 24 | 12 / 4 | 49 / 9 / 1,286 |

For direct, 1,228 forward and 1,232 reverse hits out of 1,344 are exact. All queries are within one in both directions, without ties. The average adjacent margins are +0.05877 and +0.05754. The reversed-depth margin is +0.80023 in each direction. The average lateral margin is +0.83906. The unfiltered primary queries give 1,287 direct forward hits. The three reserved filtered queries give 130 of 144. These are diagnostics and are excluded from the headline counts.

Using the stored protocol, the minimum scope was 32 windows, 13 traces and 80% of the fixed proposals, with successful retrieval. The direct depth thresholds were 75% exact, 95% within one and margins of 0.02 adjacent and 0.10 reversed in both directions. All 16 segment means reached 90% within one in both directions, against a requirement of 80% of segments. All 48 windows had at least 1,024 lateral comparison points and exceeded the 0.20 margin, passing both a mean and a 24-window minimum reading of that condition.

The intended texture gains were 0.15 over affine, 0.012 over spline and 0.005 over via C, with agreement in at least 60% of segments for the spline and via-C comparisons. **The stronger via-C texture claim failed.** The whole-segment bootstrap uses 20,000 resamples with replacement and seed 131. The descriptive 2.5–97.5 percentiles for the direct gain are [0.00951, 0.02808] against spline and [0.00030, 0.00368] against via C. Leave-one-segment-out gains range from 0.01406 to 0.01926 and from 0.00145 to 0.00229 respectively. These summarize this group of segments. They cannot support population inference across scrolls.

### What was checked for this release

- The saved control observations and fixed C calibration reproduced all four endpoint routes to within 10⁻⁶ voxel per component. The packaged example and two additional pairs matched independently read images, support arrays, transferred grids and OME-Zarr scale and translation metadata.
- A fresh anonymous read of all 256 position pairs produced the same two rejections and the same above-one decisions. The largest change in distance from the stored local estimates was less than 1.5 × 10⁻⁷ B voxel.
- Fresh public inputs for all 48 windows reproduced the intensity, mesh and mask digests. Coverage was identical. Recomputed correlations differed from the stored scores by less than 1.1 × 10⁻¹⁵ in the verification run. The public replay uses a 3 × 10⁻¹⁰ tolerance to allow floating-point differences. The masks, intensities and bounds must still match exactly.
- The separate [whole-trace build](../docs/usage.md#rebuild-an-entire-trace) sampled B again from 113 native regions. The four support counts and all 156 tile checksums matched the reference. Fresh reads also confirmed 232 absent A objects and three independent 64 × 64 × 31 checks of the B samples and masks on that trace.
- All 18 original grids were read and checked. The full vertex support classification was recomputed from saved observations. A separate public spot check agreed at 122 vertices, including absent tiles. This does not remeasure every stored vertex independently.
- Geometry-only selection reproduced all 48 sites, their order, the prefix digests, skip counts and both sets of native bounds. Re-reading the six viewer windows and axial sections yielded the same data bytes. Reported continuous centre coordinates can differ in their last floating-point digits between processors.

The protocol, [software](../LICENSE), [data terms](../NOTICE.md) and [limitations](../docs/method.md#what-to-check-before-using-a-result) should accompany any comparison. This release tests a method for finding paired CT samples. No human sheet labels, text transcriptions or ink ground truth enter these measurements.
