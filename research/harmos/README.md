# ScanPair and HARMOS on 17 reconstruction pairs

**30 December 2026** · [Interactive HTML](ScanPair-vs-HARMOS.html) · [Results by pair](summary.csv) · [Per-site errors](errors.csv.gz) · [Original ScanPair study](../README.md)

**HARMOS v2 placed the typical point closer to the local CT match.** On the shared ScanPair volume checks its median error was **0.157 voxel**, compared with **0.323** for the released ScanPair maps. The two methods capture a similar repeating displacement, but they differ in how precisely they place individual points.

To explore the results offline, [download the interactive report](https://github.com/YosanAI/vesuvius-scanpair/raw/refs/heads/main/research/harmos/ScanPair-vs-HARMOS.html) and open it in your browser. If GitHub shows source code, use **Download raw file**. Switch the map, radius and side of the scroll, then choose a reference set and pair. The report includes a ZIP of the measurements and replay scripts.

## What changes at a tighter tolerance?

We mapped the same original XYZ locations to the same alternate reconstructions. Of **3,672 attempts**, 3,598 had an accepted CT match. A missing match counts as a miss for every method. The median and 90th percentile use the 3,598 accepted matches. Distances are Euclidean in target voxels at full resolution.

| Method | Within ½ voxel | Within 1 voxel | Median error | 90th percentile |
| --- | ---: | ---: | ---: | ---: |
| HARMOS v2 | **3,210** | 3,538 | **0.157** | **0.516** |
| ScanPair released defaults | 2,462 | 3,414 | 0.323 | 0.838 |
| ScanPair guarded rule | 2,487 | 3,379 | 0.322 | 0.858 |
| ScanPair full wave, experimental | 2,926 | 3,539 | 0.277 | 0.633 |
| Ordinary affine or spline | 2,197 | 3,301 | 0.374 | 0.953 |

At one voxel the experimental full wave and HARMOS differ by just one hit. They disagree on 71 sites. The full wave alone passed 36, and HARMOS alone passed 35. At half a voxel, HARMOS passed **284 more** sites. HARMOS had lower median error than the full wave on each of the 17 pairs, both here and on the HARMOS block matches.

- **Release** uses the published `--auto` defaults, including the earlier PHerc1447 map and two affine overrides decided after scoring.
- **Guarded** applies the original study rule. A wave must pass calibration checks, and its weight fades near the boundary or far from controls.
- **Full wave** applies the fitted sine and cosine terms everywhere, even where the guard rejected them. This is an experimental result. The released tool does not offer this setting.
- **HARMOS** uses the published v2 point transform with the optional sheet-normal correction off. The comparison runs HARMOS separately from ScanPair.

## Two turns through PHerc1447

![At a radius of 1,200 voxels the two predicted vertical shifts repeat about every 1,050 slices. Peaks on the positive X side line up with troughs on the negative X side.](pherc1447.svg)

Both plots follow vertical lines 1,200 voxels from the axis, on opposite sides of the scroll. Each curve shows how far the predicted height differs from [Ryan Campbell’s affine map](https://github.com/ScrollPrize/villa/issues/3139), inverted to run from the original to the alternate reconstruction. The sign changes between the two sides. These are predicted shifts relative to a baseline. To measure error, use the CT matches in the tables.

Across eight 8.640 µm pairs the full wave gained 237 one-voxel hits over the ordinary fit. Across nine 9.362 µm pairs it gained one. Scanner settings and reconstruction history differ between these groups, so voxel size alone cannot explain the difference.

## How the reference set affects the result

The table compares each project’s released mapping on the same sites within each row. The two right columns count placements within one voxel. The HARMOS reference sets overlap, so adding the rows would count some locations more than once.

| Reference set | Pairs | CT matches / attempts¹ | ScanPair median | HARMOS median | ScanPair hits | HARMOS hits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ScanPair volume | 17 | 3,598 / 3,672 | 0.323 | 0.157 | 3,414 | 3,538 |
| ScanPair traces | 4 | 305 / 316 | 0.183 | 0.127 | 304 | 302 |
| HARMOS block | 17 | 3,083 | 0.210 | 0.113 | 2,982 | 3,058 |
| HARMOS phase | 17 | 3,083 | 0.227 | 0.062 | 2,897 | 3,067 |
| HARMOS sheet patch | 5 | 1,421 | 0.159 | 0.106 | 1,414 | 1,407 |

¹ ScanPair includes all attempts. HARMOS rows use only kept points in `test/points.csv`, with finite sheet matches required for the last row. The [detailed table](summary.csv) also reports the other three fits, paired differences and the 95th percentile.

**Scope.** Each pair consists of two reconstructions of the same exposures. Only exact original and target volume IDs shared by both repositories enter the comparison. This excludes PHerc0306B from ScanPair and PHerc0009B and PHerc0343P from HARMOS. PHerc0490A and PHerc0490B count separately. The [PHerc1447 physical rescan](../../RESCANS.md) is a different experiment.

This retrospective comparison uses existing CT correspondences and different calibration data. Cross-project overlap is unknown. Treat these results as agreement with local image matches. They cannot establish sheet identity, downstream ink accuracy or performance on unseen campaigns.

## Reproduce the comparison

The [per-site CSV](errors.csv.gz) contains 11,575 records. The `csv_line` field points to the input CSV with its header on line 1. Blank errors mark missing CT references. For physical distances, multiply each error by `pitch_um`. The [profiles](profiles.json) contain predicted shifts at 10-slice intervals from Z = 9,000 through 11,100. Keys give the radius and angle in degrees around (4171.5, 4171.5), measured from +X toward +Y.

To recompute the tables, copy [compare.py](compare.py) and [profile.py](profile.py) into a fresh directory and run the following commands there. The scripts use recorded correspondences, so you need neither a GPU nor the raw scans.

```sh
git clone https://github.com/YosanAI/vesuvius-scanpair.git ScanPair
git -C ScanPair checkout 8d84f9a53c20a1bf82965d46ae5ebb614dcde8c5
git clone https://github.com/AndreasHad04/vctomo-align.git HARMOS
git -C HARMOS checkout b9b835f637c2381669dba08d777e846057e110d2
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r ScanPair/requirements.txt
mkdir replay && cd replay
OPENBLAS_NUM_THREADS=1 python ../compare.py ../ScanPair ../HARMOS
OPENBLAS_NUM_THREADS=1 python ../profile.py ../ScanPair ../HARMOS
```

The comparison checks the recorded calibration and selection hashes, refits the full wave with fixed parameters and checks all four ScanPair error series against `research/results/attempts.csv`. HARMOS runs with the published transforms. Compare the generated `summary.csv` with [the 95 published rows](summary.csv). The original numerical run used Python 3.12, NumPy 2.3.5 and SciPy 1.17.0, omitting unused CT and mesh I/O imports. The pinned ScanPair requirements install NumPy 2.5.5 and SciPy 1.18.1. Compare counts and rounded errors across environments.

## Sources and reuse

- [YosanAI · ScanPair 2.0](https://github.com/YosanAI/vesuvius-scanpair/tree/8d84f9a53c20a1bf82965d46ae5ebb614dcde8c5) supplied the calibration, maps and CT references.
- [AndreasHad04 · HARMOS v2](https://github.com/AndreasHad04/vctomo-align/tree/b9b835f637c2381669dba08d777e846057e110d2) supplied the comparison transform, parameters and test points.
- [Ryan Campbell · Villa #3139](https://github.com/ScrollPrize/villa/issues/3139) supplied the affine baseline. The [Vesuvius Challenge and its partners](../../NOTICE.md) supplied the CT data.

Original comparison software is [MIT](../../LICENSE). Derived measurements and plots are [CC BY-NC 4.0](../../LICENSES/CC-BY-NC-4.0.txt). The source projects retain their respective licenses.
