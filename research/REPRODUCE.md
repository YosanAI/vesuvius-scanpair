# Reproduce the same-acquisition study

Use a fresh checkout of [ScanPair](https://github.com/YosanAI/vesuvius-scanpair) and run the commands at its root. Keep the `data` and `results` directories unchanged. Use a separate output directory for each new run. The [protocol](PLAN.md), [implementation freeze](FREEZE.md) and [log](LOG.md) separate calibration decisions, held-out measurements and later diagnostics.

## 1. Check the score without a scientific software stack

```sh
python3.12 -S research/check.py
```

The independent checker uses Python's standard library. It verifies the prediction lock and per-pair hashes. It reconstructs each successful C reference from the two native crop origins, the A address and the mean of two measured shifts. It calculates Euclidean distances from the saved XYZ predictions, including the external Villa fits, and keeps unsuccessful attempts in the denominator. It also recomputes the per-pair best conventional hit count separately for volume sites and trace sites.

| Group | Attempted | Accepted references | Ordinary | Best conventional including Villa | Locked rule |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ten primary volumes | 2,160 | 2,107 | 1,957 | 1,970 | 1,997 |
| Eight additional pairs | 1,728 | 1,702 | 1,538 | 1,593 | 1,584 |
| Five trace-bearing scrolls | 412 | 401 | 353 | 384 | 375 |

The primary unit is one **target** voxel at native scale. `extended_8um` evaluates the same conventional methods at 8 µm. `best_8um` selects by that tolerance again. A missing reference has no numerical error and contributes zero hits.

## 2. Install and run the offline replay

The reference run used CPython 3.12.14 on Linux x86-64, one thread per BLAS process, NumPy 2.5.5 and SciPy 1.18.1. Use the pinned [runtime](../requirements.txt), [test](../requirements-test.txt) and [browser](../requirements-viewer.txt) dependencies. Install DejaVu Sans, Bold and Mono for figures. Node.js 24 runs the browser code tests. No GPU or cloud account is required.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m pip install -r requirements-viewer.txt .
python -m pytest -q
python research/audit_lock.py
python research/reproduce.py --refit --workers 2 --out output/replay
python research/maps.py --out output/maps
diff -qr src/scanpair/data/reconstructions output/maps
python research/figures.py --out output/figures
python research/wide_figures.py --out output/figures
diff -qr research/figures output/figures
(cd demo && npm ci --no-audit --no-fund && npm test && npm run build)
```

Use normal Python with assertions enabled. Leave out `--refit` for a faster replay with the stored predictions. The full run reselects models on all buffered calibration folds, regenerates locked predictions, fits the pinned [Villa modules](vendor/villa/README.md) to the same controls, rescales errors to µm and traverses the primary, additional and surface comparisons. It rebuilds the tables, paired bootstrap, rejection counts, sparse Campbell check, synthetic shifts and continuity probes. It verifies second-pass digests, **remeasures** the central native patches in the 11 bundled CT examples and checks the recorded VC3D edits. It never fetches raw volumes.

The lock file has SHA-256 `d282c8d2c664a8d592b9d7dc9bf6f2e7725e3da4c8d81bc805452956ca0eecc4`. It pins uncompressed JSON for calibration and predictions. On the reference system all 36 reselected and predicted records matched byte for byte after decompression. Different math libraries can alter low-order digits. The numerical comparisons in [reproduce.py](reproduce.py) allow 10⁻⁷ absolute and 2 × 10⁻¹⁰ relative error. Raw byte digests, classifications and addresses must agree. Font and compression library changes can affect file hashes. Investigate any difference before using the results.

See the [browser tests and offline HTML build](../demo/README.md), [walkthrough checks](../media/README.md) and [separate-physical-scan regression](../benchmarks/README.md) for those paths.

## 3. Optional verification from public CT

These commands contact the [public bucket](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/metadata.json). Review the [license and credits](../NOTICE.md). Start small. The reader checks pinned headers, byte ranges, shard index CRC32C, local cache checksums, decoded crop hashes and missing tiles. XYZ voxel boxes have an inclusive lower bound and exclusive upper bound. CT bytes are ZYX. No identity or credentials are needed.

```sh
python research/raw_replay.py --cache cache/ct --out output/check4 \
  --sites 0343-0892 1447-1047 0306B-0890 0211-0886
python research/raw_replay.py --cache cache/ct --offline --out output/offline4 \
  --sites 0343-0892 1447-1047 0306B-0890 0211-0886
```

For a complete pair use `--pairs 1447` instead of `--sites …`. To remeasure the full study from all stored boxes, run the following optional command.

```sh
python research/raw_replay.py --cache cache/ct --out output/raw --all --workers 4
```

A clean second pass on all 18 pairs used **56,089 requests and 7,214,064,643 response bytes** for native measurements, excluding the separate illustration work, source-only frame and catalog. Allow extra disk space for caches, metadata and temporary files. Avoid concurrent writers to a shared cache. On a network failure rerun with the same paths to resume verified receipts. For a fresh check use a new `--out`. With `--offline` a missing cache entry stops the run. An absent public chunk is handled separately by the measurement code. Do not count transport errors as failed tissue matches.

The [second-pass record](results/raw-verification.json) contains 18 calibration and 18 test digests from an independent retrieval on another machine. `sorted_json` hashes the entire parsed object serialized as compact UTF-8 JSON with keys sorted recursively. `raw` hashes the ordered list of `[id, hashes, status]` for pilots followed by rows. Both passes used the same matching code. A repeatable image match can still be on the wrong layer.

## 4. Rebuild the design and fit from the beginning

This route also redoes site selection. The public catalog changes. [catalogue.py](catalogue.py) requires the decoded snapshot SHA-256 `0a354596fb522753a1099151794b5b86b0090317c6813d78ebc1846549238876` and contacts the public bucket and the pinned Campbell repository. If the catalog has advanced, retain the published [pairs.json](data/pairs.json). Use the geometry fetch in section 5 to retrieve the exact mesh pins. The remaining steps use the published manifest and do not need the live catalog. Do not silently substitute a newer reconstruction.

```sh
python research/catalogue.py --cache cache/public --out output/pairs.json
cmp research/data/pairs.json output/pairs.json
python research/frame.py --cache cache/ct --out output/frames
cmp research/data/frame.json output/frames/frame.json
python research/design.py --frames output/frames --meshes cache/public/meshes --out output/design
python research/measure.py calibrate --design output/design --out output/measure --cache cache/ct
python research/select_models.py --input output/measure --out output/selection --workers 2
python research/lock.py --input output/measure --selection output/selection --out output/locked
cp research/data/pairs.json output/locked/
python research/audit_lock.py --data output/locked
cmp research/data/lock.json output/locked/lock.json
python research/measure.py test --design output/measure --out output/measure --cache cache/ct
python research/score.py --data output/locked --import-from output/measure --out output/rescore
cmp research/results/attempts.csv output/rescore/attempts.csv
```

Only use `--import-from` with a new `--data` directory. It writes observations there. The complete calibration stage includes the 12 scouts per pair and writes the final address plans. The test stage reads those plans. Measurement journals resume only when the signed-off address list still agrees. Relative to the source-only design, four overlapping **training** proposals were removed before fine matching. The [audit](audit_lock.py) checks both grids and known earlier boxes. The upper evaluation region must remain excluded from new fitting, tuning and gate decisions. Neither the transfer tool nor this audit establishes data eligibility for another task.

## 5. Round-trip all public grids and rebuild the viewer data

```sh
python research/geometry.py --fetch --cache cache/public --outputs output/grids --out output/geometry.csv
cmp research/results/geometry.csv output/geometry.csv
node demo/verify-grids.mjs cache/public/meshes output/grids/auto
```

The script verifies each source hash and reads every exported grid back. It includes a second PHerc0211 export for the Campbell comparison. Count each segment once using `variant=auto`. The JavaScript pass checks the same 33 sources, 1,944,170 retained points and categorical region masks. For VC3D imports, the sparse native windows and saved-edit checks, follow the [VC3D guide](vc3d/README.md).

The 11 small native CT pairs and seven fiber plates are post-score illustrations. The following commands use the published crop addresses, original mesh files, pinned maps and recorded UV centers. The section renderer samples public CT again and checks shared pixels against the shipped center windows. Arbitrary new sites need new visual and hash records.

```sh
python research/raw_replay.py --plans-only --out output/plans
ids=$(python -c 'import json; print(*[s["id"] for s in json.load(open("research/data/captures.json"))])')
python research/capture.py --plans output/plans --cache cache/ct --out output/cubes $ids
python research/sections.py --cache cache/ct --out output/sections
python research/viewer_data.py --cubes output/cubes --meshes cache/public/meshes \
  --sections output/sections --out output/transfer
diff -qr demo/public/transfer output/transfer
```

## 6. Rebuild the two wider plates

Section 2 regenerates the wide figures from shipped arrays without network access. For another raw read, the following commands sample the same 72 × 72 cells across nine neighboring tiles of each UV grid. The two 1,441² surface sets retain the center of each narrower comparison. Their metadata pin the ordered native chunk coordinates, digests, methods, UV and three slice positions per volume. On the reference machine the two illustrations together used 3,189 requests and 421,031,178 response bytes with an empty native cache.

```sh
python research/wide.py --cache cache/ct --out output/wide --workers 3
python research/wide_figures.py --data output/wide --out output/wide-figures
for id in 0343-0892 1447-1047
do
    cmp "research/data/wide/$id.json" "output/wide/$id.json"
    cmp "research/figures/$id-wide.png" "output/wide-figures/$id-wide.png"
done
```

Each block is sampled on both triangles of every intact quad. A half-open block convention assigns shared edges once. The renderer verifies the center surface pixels, shared XY pixels, duplicated tile hashes and source area. Outer C slices use the same integer displacement between inspection windows as the center. No fit chooses the C pixels for a comparison. The three cuts are for inspection, with no new test addresses or labels.

## 7. Rebuild the illustrated PDF

The [eight-page PDF](ScanPair-Study.pdf) contains the main comparisons, map choices, two native plates and a VC3D screenshot. The renderer reads the published tables and images and uses the same bundled fonts as the viewer. Its small set of extra dependencies is optional. Run from the repository root with CPython 3.12.

```sh
python -m pip install -r research/requirements-brief.txt
python research/brief.py --out output/ScanPair-Study.pdf
cmp research/ScanPair-Study.pdf output/ScanPair-Study.pdf
```

The report uses a fixed timestamp and embedded fonts. Its SHA-256 on the tested Linux system is `7500777295991ecf71030b0931d02d1b17905b5608141c38f29c8d72942d9c75`. Compression can vary across systems. Read the [underlying report](README.md) and use the numerical replay above to check the scientific results.

## Where to look

* [All attempts](results/attempts.csv) and [Villa predictions](results/villa-attempts.csv) join on `id`. The `kind` field distinguishes `height`, `angle`, `high` and `mesh`. A blank error means unavailable. Read `status` and the method's availability flag before interpreting it.
* [Pair decisions](results/per-pair.csv) give both the release rule and the actual method. Use `applied_method` for the default name seen in a receipt. A `release` of `guarded` applies an ordinary spline whenever `gate` is `ordinary` or `insufficient`. The `best_conventional_hits` column uses the original conventional set.
* [Per-scroll counts](results/per-scroll.csv) add the external fit-only comparison. `standard` excludes Villa, `extended` includes it, `prior` also considers the earlier PHerc1447 full field and `default` is the released selection. The two PHerc0490 parts share one bootstrap cluster.
* [Gates](results/gates.csv), [error distributions](results/tolerances.csv), [region counts](results/strata.csv), [continuity](results/continuity.csv) and [geometry](results/geometry.csv) expose uncertainty, losses, gaps and omissions. A vertex in frame is a file and geometry result. A local CT hit is a separate measurement. Neither establishes sheet identity.
* [Calibration records](data/calibration/), [frozen choices](data/selection/), [predictions](data/predictions/) and [measurements](data/observations/) preserve rejected and accepted rows. Fields and [formula definitions](../MAPS.md#coefficient-definitions) are versioned with the code.
