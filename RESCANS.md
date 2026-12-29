# ScanPair · Separate scans of PHerc1447

[Same scan · New reconstruction](README.md) maps **A → C**. The commands on this page map **A → B**, including the route via C.

**[Compare the two CT scans in your browser](https://vesuvius-scanpair.netlify.app/#case=R09.0)** · [Rebuild a crop](#rebuild-a-real-crop) · [See a full trace](#need-the-whole-trace) · [Check the evidence](benchmarks/README.md) · [Data and credit](NOTICE.md)

A researcher who has traced a piece of PHerc1447 at 116 keV can inspect it in the separate 99 keV acquisition without tracing the surface a second time. ScanPair moves the vertices of an existing `tifxyz` surface, keeps its row and column indices, and samples the new CT at the same physical depth increments. It exports both images together with masks that say which samples have support.

Use it to compare fibers, inspect a suspicious change of depth or prepare paired inputs for a downstream experiment. Check the local alignment before transferring a label. **The evidence measures image correspondence. It cannot confirm physical sheet identity, detect ink or establish a reading.**

## Try it on a trace

[Open the typical window](https://vesuvius-scanpair.netlify.app/#case=R09.0). Drag the divider, then click or tap the bright spot. Move the layer slider and switch between the direct map, plain spline and two-step route via C. The crosshair, zoom, pixel coordinates and depth stay synchronized. Turn off tint to see both images with the same grayscale mapping.

| Look here | What to inspect |
| --- | --- |
| [Depth gain](https://vesuvius-scanpair.netlify.app/#case=R08.1&method=spline) | The spline retrieves the intended depth 1 time in 28. Direct and via C each retrieve it 28 times. |
| [Depth miss](https://vesuvius-scanpair.netlify.app/#case=R04.2) | Direct retrieves 2 of 28 exactly. Its other 26 matches are one layer away. |
| [Texture loss](https://vesuvius-scanpair.netlify.app/#case=R11.0) | The spline and via C both score higher on texture. All three recover 28 depths. |
| [Mixed result](https://vesuvius-scanpair.netlify.app/#case=R02.0) | The largest texture gain over the spline still leaves only 1 exact direct match. |
| [Mask edge](https://vesuvius-scanpair.netlify.app/#case=edge&mask=1) | Inspect partial coverage. At X 1663, Y 2139 and layer 15, A is **132** and B is **138**. This trace is outside the 48-window study. |

**Sections** shows two curved depth cuts and [a fixed axial CT slice](https://vesuvius-scanpair.netlify.app/#case=R04.2&view=sections&cut=axial). **[3D trace](https://vesuvius-scanpair.netlify.app/#case=R09.0&view=trace)** shows the transferred mesh and the current window. **Export pair** downloads an NPZ with one or all 31 layers, both grids, masks and provenance. See the [viewer guide and build instructions](demo/README.md).

## Rebuild a real crop

From a clone of this repository, use a fresh virtual environment. The tested setup uses Linux, CPython 3.12 and CPU-only packages.

```sh
git clone https://github.com/YosanAI/vesuvius-scanpair.git
cd vesuvius-scanpair
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt .
```

Once installed, the one-command example works offline.

```sh
scanpair demo output/example
```

This command recomputes the transferred mesh and B intensities from packaged public inputs. Expect **47,492** jointly supported samples and **1,532** pixels supported at every depth in the 64 × 64 crop. Each command that writes data needs a new directory.

```sh
# Check every saved file, then regenerate the arrays from the captured inputs.
scanpair check output/example

# Repeat against the public bucket, with pinned source and output hashes.
scanpair demo output/downloaded --public

# List all 18 traces. Transfer a full grid or sample a custom window.
scanpair list
scanpair mesh 20250502185519 output/target.tifxyz
scanpair crop 20250502185519 output/typical --box 448 448 128 128 --layers 0 30
scanpair locate 20250702235910 1663 2139 --layer 15
```

The last three commands read public data. No account or full-volume download is needed. `--method spline`, `--method composed` and `--method affine` select comparison maps. `--source PATH` accepts a local copy of the matching original four-file trace. See [formats and coordinates](docs/usage.md) and [a Python example](examples/paired_crop.py).

| Output | Use |
| --- | --- |
| `transferred.tifxyz/` | B coordinates on the original grid, new bounds and UUID, valid-vertex mask and provenance |
| `pair.ome.zarr/` | NGFF 0.4, Zarr v2. `0` holds uint8 images in channel, layer, Y, X order. `labels/support/0` holds the support classes. |
| `pair.npz` and `pair.json` | Images, support, A object presence, layer offsets, coordinates, hashes and credits |
| `inputs.npz` and `checksums.json` | Exact replay inputs and a manifest for `scanpair check` |

Support is a bit field. **0** means neither sample, **1** A only, **2** B only and **3** both. A zero or absent source tile supplies no negative label. Use `support == 3` for paired measurements.

### Need the whole trace?

[Rebuild all 2 × 31 × 2980 × 3240 samples](docs/usage.md#rebuild-an-entire-trace) for the separate checkpoint trace as one tiled OME-Zarr image. A fresh public build reproduced **153,524,039** jointly supported samples and the masks across all 156 tiles. The repository contains the generator and digests. Plan for about 2 GB of local disk space.

The upper panels show the full raster at layer 15. The numbers locate two unscaled details below. Both scans support 4,952,397 pixels on this layer and 4,952,069 pixels through all 31 layers. The [circled checkpoint](https://vesuvius-scanpair.netlify.app/#case=edge&mask=1) sits close to a gap. Use the support mask to distinguish missing samples from dark papyrus.

![The same PHerc1447 trace at 116 and 99 keV, with fiber detail and the X 1663, Y 2139 checkpoint next to missing coverage.](docs/figures/trace.png)

## What changed between scans?

| Label | Level-zero volume | Energy | Isotropic pitch | Role |
| --- | --- | --- | --- | --- |
| A | `20250521151220` | 116 keV | 8.640 µm | Original trace and published surface layers |
| B | `20261223111419` | 99 keV | 8.139 µm | Independent CT acquisition to sample |
| C | `20261223155235` | 116 keV | 8.640 µm | Another reconstruction of the A acquisition, used for comparison |

The direct A → B map fits a smooth deformation and a periodic correction to 1,270 paired observations. The spline omits the periodic terms. The route via C inverts a separate C → A calibration and then applies a C → B spline. All three and an affine baseline use the same A/B endpoint observations. The [method notes](docs/method.md) explain direction, spacing, interpolation, calibration and the limits of this comparison.

## Results on PHerc1447

| Map | Discrepancy > 1 B voxel ↓ | Median in B voxels ↓ | Exact A → B ↑ | Exact B → A ↑ | Mean texture r ↑ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Affine | 246 / 254 | 6.0636 | 71 | 58 | −0.00131 |
| Plain spline | 61 / 254 | 0.7260 | 1,102 | 1,098 | 0.83960 |
| Direct | 17 / 254 | **0.4452** | **1,228** | **1,232** | **0.85746** |
| Via C | **13 / 254** | 0.4517 | 1,188 | 1,195 | 0.85553 |

**Local positions.** Of 256 held-out locations, 254 passed a two-way CT matching check. The distances are to these image-based estimates. Direct has fewer discrepancies above one voxel than the spline, but it loses on distance at 50 individual positions. Via C has the fewest discrepancies above one voxel.

**Paired layers.** Each direction has 1,344 queries across 48 fixed windows on 16 traces. A hit requires the intended index to be the unique best match among all 31 depths. The direct map gains 126 exact forward hits over the spline. All 116 direct misses are adjacent. Two windows intersect earlier coarse searches. Removing both leaves 1,172 direct, 1,046 spline and 1,132 via-C hits in 1,288 queries.

**Texture.** Direct beats the spline in 40 windows and loses in 8. The comparison with via C splits 24–24. Its mean gain of 0.00193 falls short of the planned 0.005 threshold. There is no clear texture winner between these two routes. Layers are dependent and all examples come from one scroll.

[All 48 windows](benchmarks/results/windows.csv) · [All 256 attempts](benchmarks/results/positions.csv) · [Reproduce the counts, uncertainty and exclusions](benchmarks/README.md)

### What the numbers look like

The panels use the same display contrast at layer 16. The strips and scores below each B panel summarize all 28 primary queries in that window. These examples were chosen to illustrate the range of outcomes after scoring.

![Four surface windows at layer 16. The second gains 27 exact matches against the spline. The third has only two direct hits. The fourth loses texture agreement.](docs/figures/surface.png)

### Check the same windows in axial CT

Each row spans 128 × 128 A voxels, about 1.106 mm across. Z is fixed in A. We mapped every point in that plane to sample B. The amber line is the intersection of the original trace patch with the A plane, repeated as a reference. It is not an independent annotation in B. Examine adjacent sheets and the [unmarked images](https://vesuvius-scanpair.netlify.app/#case=R08.1&view=sections&cut=axial) before using the result.

![Corresponding native A planes with B resliced by three registration methods. The common amber contour locates the original trace.](docs/figures/axial.png)

## Reproduce and test

```sh
python -m pip install -r requirements-test.txt
python -m pytest -q
python benchmarks/run.py --json results.json
```

The default benchmark refits the endpoint models, computes distances from saved local offsets and rescores saved correlation matrices. The [public-input checks](benchmarks/README.md#fresh-public-inputs) independently reload CT blocks and surface tiles, rerun local matching and rebuild every matrix. The [browser suite](demo/README.md#test-the-viewer) checks the probes and exported values against the arrays.

## Prior work and rights

Ryan Campbell documented the reconstruction discrepancy and transforms in [Villa #3139](https://github.com/ScrollPrize/villa/issues/3139). He explicitly excluded the separate 8.139 µm PHerc1447 scan. This part of ScanPair addresses that acquisition. The route through C credits his same-acquisition work. This project makes no claim of priority over unpublished or later work.

Sebastien Chicoineau and Chris Thomas’s [tifxyz-canvas-map](https://github.com/slchicoineau-creator/tifxyz-canvas-map/tree/21083f2de92c0bedf3081e7843ce84dd48c48e82) maps pixels between fine and coarse renders of one segment. Here the original raster stays fixed while the 3D mesh moves into the other acquisition. See also the community discussion of [pixel centres](https://github.com/ScrollPrize/villa/issues/2243), [sampling](https://github.com/ScrollPrize/villa/issues/2246) and the [w058 trace caveat](https://github.com/ScrollPrize/villa/issues/3076).

Original code is [MIT](LICENSE). [Villa’s MIT notice](LICENSES/Villa-MIT.txt) is retained. PHerc1447 data, examples, measurements, maps, masks and figures are provided for noncommercial reuse with attribution under [CC BY-NC 4.0](LICENSES/CC-BY-NC-4.0.txt). See [full credits, sources and changes](NOTICE.md).

Data from the Vesuvius Challenge, ESRF Grenoble and the Biblioteca Nazionale di Napoli, Officina dei Papiri Ercolanesi. Independent, AI-assisted work by YosanAI.
