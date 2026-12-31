# ScanPair

**[Open the viewer](https://vesuvius-scanpair.netlify.app/)** · [Watch the 87-second walkthrough](https://vesuvius-scanpair.netlify.app/watch/) · [Get the maps](src/scanpair/data/reconstructions/) · [Illustrated report (PDF)](research/ScanPair-Study.pdf) · [Read the study](research/README.md) · [HARMOS comparison](research/harmos/) · [Separate scans](RESCANS.md)

Move an existing papyrus trace into a different reconstruction of the same X-rays. ScanPair maps every valid `tifxyz` vertex in 3D, keeps the grid layout and writes a new surface. Inspect a fiber, see where the map extrapolates and open the result in VC3D. The original stays untouched.

[![Drawing across a PHerc0343 feature in the original and following its 3D prediction in the alternate reconstruction. The right column shows the full grid and coverage.](media/viewer.png)](https://vesuvius-scanpair.netlify.app/#sample=0343-0892)

## Try a real trace

1. Open [PHerc0343](https://vesuvius-scanpair.netlify.app/#sample=0343-0892). Choose **Draw** and follow a feature in A. The line on C shows the mapped XYZ samples projected onto that plane. A dashed mark is more than one voxel off the plane. Check **XZ**, **YZ** and **C trim** for depth.
2. Switch between **Ordinary spline** and **Guarded wave**. The native CT pixels, plane and contrast stay fixed. Use **Blind check** before choosing a location to put your own mark on C, then **Reveal** the prediction and distance in µm.
3. Select **Fibers** to follow the traced surface and its intersection with a fixed XY slice. Rotate the grid or switch to UV. Amber means extrapolation. Toggle **Mask extrapolation** to see how much would disappear. **Export tifxyz** saves a ZIP with the C mesh, mask, diagnostic planes, preview and receipt.
4. To transfer your own grid, choose **Open tifxyz**. Select one complete original folder, verify the source and exact alternate volume IDs and transfer locally. Files stay in your browser. Select a vertex in UV and **Open CT** to load a [local window](MAPS.md#inspect-a-vertex-in-ct) for your own grid. Check your result over the target CT at scale 1 in [VC3D](research/vc3d/README.md).

| What to inspect | Open a sample |
| --- | --- |
| Typical ordinary fit | [PHerc0211](https://vesuvius-scanpair.netlify.app/#sample=0211-0886) |
| An improvement in the primary study | [PHerc0268](https://vesuvius-scanpair.netlify.app/#sample=0268-0602) |
| A stronger earlier map | [PHerc1447 interior](https://vesuvius-scanpair.netlify.app/#sample=1447-1047&fibers=1) |
| A grid entirely outside the new support | [PHerc1447 boundary](https://vesuvius-scanpair.netlify.app/#sample=1447-1070) |
| A hit lost, the biggest increase, the largest remaining error | [PHerc1447](https://vesuvius-scanpair.netlify.app/#sample=1447-0674) · [PHerc1218](https://vesuvius-scanpair.netlify.app/#sample=1218-0594) · [PHerc0191](https://vesuvius-scanpair.netlify.app/#sample=0191-0611) |

### Compare fibers and XY

At this PHerc0343 site the ordinary fit misses the CT reference by 11.67 µm. The guarded fit is 2.38 µm away. The upper row follows the same UV triangles through each volume. Below, the C image stays fixed as the intersection moves. Open the [interactive comparison](https://vesuvius-scanpair.netlify.app/#sample=0343-0892&fibers=1) to hide contours and zoom.

![PHerc0343 curved CT and corresponding XY sections in A and with three C maps](research/figures/0343-0892.png)

Here is a case where the ordinary fit is closer. Look for the separation between the drawn contour and nearby layers. Black gaps have no usable samples. Both examples were chosen after scoring. The numbers measure one point per view. Even a close local CT match cannot establish sheet identity across a surface.

![PHerc1447 surface site where the ordinary fit is closer than the new and previous nonlinear maps](research/figures/1447-1079.png)

**Inspect more of the trace.** Compare three numbered XY cuts across [142.5 mm² of PHerc0343](research/figures/0343-0892-wide.png) and [131.9 mm² of PHerc1447](research/figures/1447-1047-wide.png). In the middle PHerc1447 cut, even the original contour crosses several visible layers. A good transfer can preserve a problem in the source. [Read the wider comparisons](research/README.md#look-beyond-the-center).

## Install and export offline

From a fresh clone on Linux with CPython 3.12, run the following commands. The first installation downloads dependencies. The examples and maps then work offline on a CPU.

```sh
git clone https://github.com/YosanAI/vesuvius-scanpair.git
cd vesuvius-scanpair
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt .
scanpair transfer list
scanpair transfer mesh example/PHerc1447-A.tifxyz output/replay-C.tifxyz --auto
scanpair transfer mesh example/PHerc0343-A.tifxyz output/0343-C.tifxyz --auto
```

Use new destinations. The first export retains **14,377 / 15,521** originally valid vertices. 1,140 lie outside A and four more fall outside C. All retained vertices are outside the new calibration region. The PHerc0343 example retains **26,890 / 26,890** with the new correction active. Compare the [packaged outputs](example/) and [map and input guide](MAPS.md). Use the CLI for grids larger than two million vertices.

## Which map opens?

A is the original and C the alternate reconstruction of one acquisition. Coordinates are absolute, level-zero **XYZ voxel centers**. The source volume ID selects exactly one target. `--auto` looks up a stored map. It does no fitting on a mesh.

| Release method | PHerc IDs | Reason |
| --- | --- | --- |
| Guarded wave | **1218, 0268** · exploratory 0343, 0306B, 0175B | Calibration supported a repeating displacement. It fades to the ordinary fit near the boundary and far from controls. |
| Prior full field | **1447** | Inverting the entire earlier C → A field did better on the reserved checks. The new guarded fit remains available. |
| Ordinary spline | **0211, 0257, 1203, 0125, 0191, 0358, 0813** · exploratory 0139, 0814 | No consistent calibration benefit from adding a wave. |
| Ordinary spline or affine | Exploratory 0490A (spline), 0490B (affine) | Too few observed turns to authorize a wave. |
| Affine | Exploratory 0483A | The measured affine did better. The wave is optional. |

Bold IDs are the ten primary pairs. Defaults include decisions made **after** scoring. Compare the official registration as well on PHerc0306B. It passed 92 of 96 surface checks versus 90 for the guarded fit. [All 18 volume pairs, directions, overrides and formulas](MAPS.md)

## Does the correction help?

On newly reserved regions of ten familiar scrolls the rule made a small gain. On actual traced surfaces it **fell short of the strongest conventional comparison**. Success requires a local CT reference within one target voxel. Every failed match or withheld point counts against the denominator.

| Local CT checks | References | Tuned ordinary | Best conventional per pair¹ | Locked rule | Release defaults² |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ten primary volumes, 2,160 attempts | 2,107 | 1,957 | 1,970 | **1,997** | 2,005 |
| Traces on five scrolls, 412 attempts | 401 | 353 | **384** | 375 | 394 |

¹ Chosen in hindsight for each group of checks, including Villa fitting on identical controls. Including the older PHerc1447 nonlinear field as well raises the comparison to 1,975 and 395.

² Descriptive, since the release retained stronger alternatives after seeing results.

The locked rule gained 27 / 2,160 over the conventional comparison, **+1.25 percentage points**. The whole-scroll 95% bootstrap interval spans −0.28 to +3.52 points. Against the calibration-selected ordinary fit it rescued 41 and lost one. That interval also reaches zero, so the study missed its predeclared success criterion. Masking all extrapolation leaves only 1,171 hits across the same 2,160 attempts.

Across 33 public grids, 1,944,170 of 1,957,502 valid vertices remained in frame. We saw no flipped triangles on intact quads. We also imported three outputs into VC3D and saved and reopened small edits on two copies. Geometry checks do not measure the amount of papyrus on the right sheet. Inspect adjacent sections before using an export.

[Study and figures](research/README.md) · [Per-scroll counts](research/results/per-scroll.csv) · [Every attempt](research/results/attempts.csv) · [Protocol](research/PLAN.md) · [VC3D evidence](research/vc3d/README.md)

## How does ScanPair compare with HARMOS?

On 17 shared reconstruction pairs, [HARMOS v2](https://github.com/AndreasHad04/vctomo-align/tree/b9b835f637c2381669dba08d777e846057e110d2) had a median error of **0.157 voxel** against 3,598 local CT matches, compared with **0.323** for the released ScanPair maps. An experimental full wave nearly tied HARMOS at the one-voxel threshold. It is separate from the maps selected by `--auto`.

[**Read the comparison**](research/harmos/) for both projects’ reference sets, the PHerc1447 displacement plot, a downloadable interactive report and the replay scripts. This retrospective comparison covers reconstructions of the same exposures. The physical rescan of PHerc1447 is [evaluated separately](RESCANS.md).

## Reproduce and test

```sh
python -m pip install -r requirements-viewer.txt
python -m pytest -q
python research/reproduce.py --refit --workers 2
(cd demo && npm ci --no-audit --no-fund && npm test && npm run build)
```

The replay refits from saved measurements, verifies the prediction lock, recomputes the scores and rematches all 11 bundled CT pairs. [Raw public-data reproduction](research/REPRODUCE.md) · [Browser tests, offline HTML and deployment](demo/README.md) · [Video, captions and export evidence](media/README.md)

<a name="try-it-on-a-trace"></a>
<a name="rebuild-a-real-crop"></a>
<a name="need-the-whole-trace"></a>
<a name="what-changed-between-scans"></a>
<a name="results-on-pherc1447"></a>
<a name="what-the-numbers-look-like"></a>
<a name="check-the-same-windows-in-axial-ct"></a>

## Separate physical scans

[Open the original PHerc1447 viewer](https://vesuvius-scanpair.netlify.app/#case=R09.0) · [Rebuild a real crop](RESCANS.md#rebuild-a-real-crop) · [Full trace](RESCANS.md#need-the-whole-trace) · [Results](RESCANS.md#results-on-pherc1447) · [Axial CT](RESCANS.md#check-the-same-windows-in-axial-ct) · [Existing benchmarks](benchmarks/README.md)

The original `scanpair demo`, `mesh`, `crop` and `locate` workflows target **B**, a separate 99 keV acquisition at 8.139 µm. Even **Via C** ends at B. The new `scanpair transfer` workflow ends at **C**. No B image enters the same-acquisition fits or scores.

<a name="prior-work-and-rights"></a>

## Sources and reuse

Ryan Campbell documented the reconstruction discrepancy in [Villa #3139](https://github.com/ScrollPrize/villa/issues/3139) and published [affines and matched blocks](https://github.com/campbelltron1/villa/tree/2c0d964e8919718f4cad0d76d32ce554c2900ac2/transforms-20261223). ScanPair inverts his C → A matrices. Thanks to Johannes Rudolph and contributors for [Villa registration](https://github.com/ScrollPrize/villa/pull/2505), the VC3D team and the tracers credited in [NOTICE](NOTICE.md).

Original software is [MIT](LICENSE). CT data and derived maps, measurements, examples and media are [CC BY-NC 4.0](LICENSES/CC-BY-NC-4.0.txt). Preserve individual credits. Check [current prize rules](https://scrollprize.org/prizes) independently before using any output in training. No map establishes eligibility. This tool does not predict ink or establish a reading.

Independent, AI-assisted work by YosanAI using Vesuvius Challenge open data. [Full attribution, licenses and changes](NOTICE.md)
