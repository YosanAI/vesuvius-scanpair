# When does a rotating correction help transfer a trace?

**29 December 2026 · ScanPair 2.0**

[Eight-page illustrated report (PDF)](ScanPair-Study.pdf) · [Protocol](PLAN.md) · [Freeze](FREEZE.md) · [Decisions and deviations](LOG.md) · [Reproduce](REPRODUCE.md) · [All 4,300 attempts](results/attempts.csv) · [Try the viewer](https://vesuvius-scanpair.netlify.app/)

The correction helped inside the region covered by calibration. Its ordinary fallback lost enough matches outside that region to reverse the conclusion on traced surfaces. **We found no reliable overall gain in transferable surface over the strongest conventional comparison.** A tracer can still benefit from choosing the right map, keeping the holes visible and checking the target CT directly.

## The test

We reserved new regions of ten previously studied scrolls for a single locked comparison. Each original A and alternate C is a different reconstruction of **the same acquisition**. The unit of evaluation is a proposed location. A hit requires an available prediction within **one target voxel in Euclidean XYZ** of a local CT reference. Every failed or rejected reference and every abstention counts as a miss. The error summaries below use matched sites. No B acquisition entered the fits or scores.

| Check | Attempts | CT refs | Ordinary | Best conventional¹ | Locked rule | Release default² |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Primary volume sites, 10 scrolls | 2,160 | 2,107 | 1,957 | 1,970 | **1,997** | 2,005 |
| Primary trace sites, 2 scrolls | 161 | 150 | 125 | **138** | 130 | 149 |
| Additional volume sites, 8 pairs on 7 scrolls | 1,728 | 1,702 | 1,538 | **1,593** | 1,584 | 1,611 |
| All trace sites, 5 scrolls including the primary two | 412 | 401 | 353 | **384** | 375 | 394 |

¹ Best by hits, then p95, separately for each pair and type of check **in hindsight**. Includes a same-control affine and tuned conventional spline, available public affine maps and, in a secondary analysis, Villa point and deformation fits. The model is fixed across the sites of a pair and check type. No per-point oracle. Including the prior nonlinear PHerc1447 map as well gives 1,975 primary volume and 395 trace hits.

² Includes post-score safety choices. This column describes the actual downloads. It cannot validate the choices that produced it.

![One-voxel results on the ten primary pairs](figures/results.png)

### Did the prespecified comparison pass?

**No.** Compared with the ordinary fit selected during calibration, the locked rule rose from 90.60% to 92.45%, **+1.85 percentage points**. It rescued 41 sites and lost one, improving three scrolls and tying seven. The paired 95% whole-scroll bootstrap interval was **0.00 to 4.17** points. The plan required at least one point of gain, more gaining than losing scrolls and a strictly positive lower bound. The last condition failed.

The strongest conventional comparison without Villa hit 1,969. Including the [Villa fit comparison](vendor/villa/README.md) gives 1,970, so the locked advantage is **27 / 2,160**, +1.25 points (33 rescued, six lost, 95% interval −0.28 to +3.52, two gaining, one losing, seven tied). The prior-inclusive advantage is 22. On the five trace-bearing scrolls the locked rule **lost nine hits** to the conventional comparison, −2.18 points (seven rescued, 16 lost, interval −5.64 to +0.58).

Intervals resample whole scrolls with replacement 10,000 times with seed 20261229, keeping paired numerators and denominators together. PHerc0490A/B count as one scroll. Ten primary scrolls, and especially five with meshes, limit inference. The intervals are conditional on this design and the chosen models. [Per-scroll counts and descriptive regional intervals](results/per-scroll.csv) use whole spatial blocks or segments within a scroll. Single-segment intervals are left blank. The primary equal-scroll and pooled differences coincide. The mesh equal-scroll difference versus ordinary is +6.41 points, compared with +5.34 pooled.

### Volume results by pair

All rows have 216 attempts. `Refs` are accepted matches. The `Best` column includes Villa and selects a conventional method by pair. `Rule` applies only waves that passed calibration, with the frozen continuous fallback. The last three numbers are the rule's matched median, p95 and maximum in µm. The [complete table](results/metrics.csv) also gives target voxel errors, losses, fixed 8 µm scores and worst site IDs.

| PHerc | Controls | Refs | Ordinary | Best | Rule | Default | Median · p95 · worst µm |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 1447 | 759 | 211 | 191 | 204 | 201 | legacy | 3.28 · 8.14 · 10.30 |
| 1218 | 574 | 209 | 177 | 177 | 184 | guarded | 3.43 · 9.93 · 13.56 |
| 0268 | 573 | 215 | 156 | 156 | 179 | guarded | 4.82 · 11.34 · 17.28 |
| 0211 | 608 | 203 | 189 | 189 | 189 | ordinary | 3.33 · 9.81 · 18.55 |
| 0257 | 565 | 216 | 216 | 216 | 216 | ordinary | 2.25 · 5.85 · 7.33 |
| 1203 | 562 | 209 | 209 | 209 | 209 | ordinary | 1.72 · 4.25 · 9.26 |
| 0125 | 533 | 210 | 210 | 210 | 210 | ordinary | 1.67 · 5.86 · 8.38 |
| 0191 | 567 | 213 | 202 | 202 | 202 | ordinary | 2.14 · 9.47 · 21.51 |
| 0358 | 566 | 209 | 195 | 195 | 195 | ordinary | 4.45 · 10.02 · 15.40 |
| 0813 | 566 | 212 | 212 | 212 | 212 | ordinary | 1.30 · 3.58 · 5.68 |

**Additional pairs.** We did not establish that any campaign was unseen. These are exploratory, including the pairs with fewer than six turns of calibration.

| PHerc | Controls | Refs | Ordinary | Best | Rule | Default | Median · p95 · worst µm |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| 0343 | 622 | 216 | 185 | 197 | 199 | guarded | 3.59 · 9.30 · 15.74 |
| 0306B | 612 | 211 | 194 | 194 | 202 | guarded | 3.36 · 8.28 · 13.96 |
| 0175B | 573 | 215 | 192 | 192 | 201 | guarded | 3.69 · 9.18 · 16.14 |
| 0483A | 573 | 216 | 178 | 198 | 193 | affine | 3.44 · 9.91 · 13.49 |
| 0139 | 551 | 207 | 207 | 207 | 207 | ordinary | 2.24 · 5.53 · 9.29 |
| 0814 | 761 | 212 | 212 | 212 | 212 | ordinary | 1.69 · 3.61 · 5.56 |
| 0490A | 537 | 214 | 197 | 197 | 197 | ordinary | 5.20 · 9.44 · 11.88 |
| 0490B | 543 | 211 | 173 | 196 | 173 | affine | 5.19 · 10.53 · 13.42 |

The new PHerc1447 rule gains ten over ordinary but trails Villa's point fit by three and the prior full field by eight. That older field retains the default after the prespecified release check. Its local development history is incomplete. The original PHerc1447 field has a 1,053.445 **C**-slice term. The new search found 1,050 **A** slices independently. PHerc1218 and 0268 gained seven and 23 versus their best conventional fits. The other seven primary gates stayed off. This includes the difficult PHerc0257, where the ordinary fit already passes all 216.

For two additional pairs with no prior public map we made a later product decision. PHerc0483A opens on the same-control affine (197 vs 193 locked hits), as does PHerc0490B (196 vs 173). PHerc0483A's guarded option remains available. Its post hoc Villa linear comparison reaches 198. Neither of the 0490 parts has the required six turns, even though their calibration improvements look large.

### What changes with tolerance?

| Cohort / model | ≤½ voxel | ≤1 voxel | ≤8 µm | Median · p95 · max µm |
| --- | ---: | ---: | ---: | --- |
| Primary · ordinary | 1391 | 1957 | 1893 | 3.01 · 9.53 · 21.51 |
| Primary · best conventional | 1391 | 1970 | 1901 | 2.99 · 9.34 · 21.51 |
| Primary · locked | 1543 | 1997 | 1957 | 2.65 · 9.01 · 21.51 |
| Primary · release | 1595 | 2005 | 1968 | 2.50 · 8.80 · 21.51 |
| Trace · ordinary | 252 | 353 | 345 | 2.99 · 10.75 · 13.44 |
| Trace · best conventional | 252 | 384 | 367 | 2.89 · 8.57 · 13.74 |
| Trace · locked | 304 | 375 | 369 | 2.41 · 9.23 · 13.44 |
| Trace · release | 339 | 394 | 390 | 1.86 · 6.58 · 13.15 |

The one-voxel threshold spans different physical distances across pairs. These columns keep the comparator selected at one voxel. Choosing the best conventional model per pair again specifically at 8 µm raises its primary count from 1,901 to 1,912, versus 1,957 for the rule. At 8 µm the trace comparison narrowly reverses, 369 versus 367, with either selection. One voxel was the primary endpoint before measuring the test. Keep that endpoint when interpreting the result.

* **Only lost primary hit versus ordinary** — [1447-0674](https://vesuvius-scanpair.netlify.app/#sample=1447-0674), 0.951 → 1.038 voxels. The change is close to the limit.
* **Biggest increase** — [1218-0594](https://vesuvius-scanpair.netlify.app/#sample=1218-0594), 0.144 → 0.613 voxels. Still a hit. Across matched primary sites, 286 distances fell and 65 rose versus ordinary. Most did not change.
* **Worst remaining error** — [0191-0611](https://vesuvius-scanpair.netlify.app/#sample=0191-0611), 2.298 voxels or 21.51 µm on both fits. This single primary error over two voxels merits visual review. A poor correspondence, a missed layer or a bad reference are all possible. Neither a residual nor a positive Jacobian diagnoses a sheet jump.

[All tolerance and support summaries](results/tolerances.csv) · [Paired counts and cluster intervals](results/comparisons.json) · [Regional blocks](results/strata.csv)

## The coverage tradeoff

![Matched performance and loss of coverage with hard masking](figures/coverage.png)

| Fixed subset | Attempts | Refs | Ordinary | Best conventional | Locked rule |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primary inside support | 1,200 | 1,188 | 1,131 | 1,138 | 1,171 |
| Primary outside support | 960 | 919 | 826 | 832 | 826 |
| Trace inside support | 274 | 273 | 250 | 265 | 272 |
| Trace outside support | 138 | 128 | 103 | 119 | 103 |

These subsets keep the same pair-level comparison maps. Inside support, primary p95 falls from 8.64 to 6.56 µm versus ordinary. On traces it falls from 9.43 to 5.31 µm. Hard masking would keep only 1,171 / 2,160 and 272 / 412 successes. The locked rule instead uses the ordinary prediction outside support. That fallback recovers 826 and 103 successes. It still loses 16 net trace hits outside support to the stronger comparison, more than the seven gained within.

The primary gain splits into 663 → 690 of 720 height attempts, 653 → 666 of 720 angular attempts and an unchanged 641 of 720 upper attempts. The upper third has no new fitting controls. Even with a strong repeating signal, the guarded map uses the ordinary fallback there.

### Surfaces, including difficult locations

| PHerc | Attempts | Refs | Ordinary | Best conventional | Locked rule | Released |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1447 | 96 | 86 | 61 | 74 | 66 | 85 |
| 0211 | 65 | 64 | 64 | 64 | 64 | 64 |
| 0343 | 59 | 59 | 45 | 58 | 59 | 59 |
| 0306B | 96 | 96 | 87 | 92 | 90 | 90 |
| 0814 | 96 | 96 | 96 | 96 | 96 | 96 |

PHerc1447 illustrates the practical cost. The new rule loses eight trace hits to the affine and 19 to the older full field. For PHerc0306B a public official registration is also available. Its inverted affine passes 92 / 96 versus 90 / 96 for the rule, though its median is worse (4.64 vs 3.79 µm) and it passes 182 vs 202 in the volume test. Compare both before accepting a trace.

**How to read the plates.** The upper row samples real native CT on corresponding UV triangles across a 24 × 24 cell patch. We split each intact quad along the same diagonal, interpolate XYZ barycentrically and sample CT trilinearly. Missing cells or a zero in the required CT neighborhood leave a gap. The lower row shows fixed XY pixels with actual triangle intersections. The area is the source triangle sum. Each error describes the central check only. The plates were selected after scoring. Inspect the unmarked images in the viewer and neighboring sections in the full volume.

![PHerc0343 clear local gain with active correction and views of the same XY section](figures/0343-0892.png)

![PHerc0211 where calibration retained the ordinary fit](figures/0211-0886.png)

![PHerc0306B comparison with official registration](figures/0306B-0890.png)

![PHerc1447 prior map at a difficult, partly masked boundary](figures/1447-1070.png)

At this boundary 13 A and 11 C native tiles are indexed blanks. The guarded prediction is exactly ordinary here. The prior field is closer to the measured reference. The trace cuts across visible structures. Inspect it before carrying labels over. [PHerc1447 interior](figures/1447-1047.png) · [Upper region](figures/1447-1050.png) · [A local loss](figures/1447-1079.png) · [Open the interactive plates](https://vesuvius-scanpair.netlify.app/#sample=1447-1070&fibers=1)

### Look beyond the center

These wider views extend the same centers over nine neighboring UV patches. The area is computed on the intact source quads. The numbered circles locate the three XY cuts below. Each row uses one fixed native C window for all target methods. The outer two locations have no new reference score. [Rebuild and inspect the raw arrays](REPRODUCE.md#6-rebuild-the-two-wider-plates).

**PHerc0343, segment 20261007213123.** The large fiber structures and gaps are visible across 142.5 mm². Compare the middle cut with the outer windows. At the third location the original line approaches a dark gap. Inspect neighboring slices before treating a close center prediction as evidence about the rest of the grid.

[![PHerc0343 wider surface and three XY sections with original, affine, ordinary and guarded contours](figures/0343-0892-wide.png)](figures/0343-0892-wide.png)

**PHerc1447, segment 20250502205333.** This 131.9 mm² example is a warning. In cut 2 the original A contour crosses several visible layers. The same pattern persists with different transformations. The source itself needs inspection. A low registration error or a successful VC3D edit can coexist with a cross-layer trace. These images do not establish where a layer switch occurred.

[![PHerc1447 wider view showing a crossing in the source grid, with three different maps on the same target slices](figures/1447-1047-wide.png)](figures/1447-1047-wide.png)

## What was fitted

The [plan](PLAN.md) was committed locally at [23:45:45 UTC on December 28](https://github.com/YosanAI/vesuvius-scanpair/commit/2deb1b778b95313a289862c37a46a8468fe39c5a). [Predictions and calibration choices](https://github.com/YosanAI/vesuvius-scanpair/commit/b15b55fb33fee8ae55c7a351f1e5c7883a72921b) were locked at 00:05:14 UTC before the first final rows arrived. These are project records, without independent timestamp certification. We improved tuning after seeing calibration tails and removed four conflicting training proposals before final matching. The [log](LOG.md) separates these changes, the later Villa sensitivity analysis and release choices. All final addresses, prediction hashes and failures are preserved.

**Sampling.** A source-only level-6 mask locates nonzero material. The threshold and sampling frame use the whole coarse A image. We sampled heights, radii and angular sectors, including margins. The volume sample represents the chosen design, with no claim of uniformity across tissue, surface area or every possible block. Known prior A footprints were screened, including Campbell's two proposal patterns and the old PHerc1447 study. We skipped the three previously reported PHerc1447 trace checks and w058 for new mesh sampling. Exact private historical coordinates were unavailable, so complete separation from all earlier work cannot be guaranteed.

**Boundaries.** We excluded four height bands and two angular wedges with buffers and held upper sites apart for evaluation. The audit checks the full extents of every native 64³ tile read by scouts and controls against every scored region, including both reconstructions and a further tile gap. Native calibration centers were below 63% of original Z. No upper-third native region was used to fit, tune or activate the new models. Across all 18, the highest calibration tiles end at least 378 A slices and an estimated 370 C slices below the corresponding upper third. The C boundary is projected from the pilot offset with a safety margin. [Tile limits and decisions](results/gates.csv)

**Native CT reference.** Twelve calibration scouts per pair set a linear Z crop offset without a periodic hint. Out of 10,914 calibration attempts, 10,645 survived. Scouts are a subset of the broad sites. The 4,300 distinct scored addresses consist of 3,888 volume and 412 surface sites. On 48³ native windows we use normalized correlation, two band-pass filters, forward and reverse subvoxel refinement and stability checks. The symmetric shifts are averaged. At a vertex we transfer the displacement from the nearest half-integer center. See [exact thresholds](FREEZE.md) and [matcher](matching.py).

Of the 53 primary failures, 25 were masked, 23 ambiguous, one weak, three filter disagreements and one failed cycle. Of 11 trace failures, ten were masked and one ambiguous. The primary median and p95 filter discrepancy were 0.026 and 0.125 voxels. On [36 synthetic translations](data/synthetic.json) all passed with median, p95 and maximum absolute distance of 0.0116, 0.0172 and 0.0210 voxel. Neither agreement test bounds a shared error on real papyrus.

**Models.** The ordinary fit chooses between an affine and a 3D polyharmonic spline with affine tail, eight smoothing values and three Z scales. Each search minimizes a combination of median and p95 errors in buffered height and angular folds. The augmented fit uses the same correspondences and smoothing, with additional sine and cosine columns. We search both hands and periods of 700–1,500 **A** slices, then refine the axis, period and radial or harmonic form. Phase coefficients are pair-specific. This describes the observed pattern without assigning it a physical cause. [Full equations](../MAPS.md#coefficient-definitions)

![The repeating residual before and after correction on the three primary activation pairs](figures/phase.png)

**Gate.** We require 100 accepted controls, 18 heights, six turns and six of eight sectors with at least six controls each. We repeat all tuning inside six outer height and eight outer angle folds. Both layouts must show at least a 10% median gain, exceed the greater of 0.05 voxel and the uncertainty proxy in physical units, lose at most 0.10 voxel at p95 and improve a majority of folds. The proxy is the larger of median filter disagreement and 0.011565 voxel. The gate tests unrestricted predictions on calibration folds. The locked rule uses the approved term with two smooth tapers, 160 voxels in from the hull and 1,100–1,900 voxels from the nearest control.

The primary gates that passed did so in all 14 folds. Their median height / angle reductions were 50.2% / 49.2% for 1447, 46.7% / 45.1% for 1218 and 34.1% / 28.4% for 0268. All three chose the negative hand with periods 1,050, 1,051 and 1,046.5 A slices. A rejected candidate's listed period has no operational meaning. [Calibration folds and reasons](data/selection/) · [Gate summary](results/gates.csv)

### Sensitivity checks

* Fitting the opposite hand gives 1,949 primary hits and a deliberately wrong period 1,955. Ordinary gives 1,957. Forcing the searched wave on every pair everywhere gives **2,055** and 399 / 412 on traces. This diagnostic benefits from extrapolation, including beyond six-turn evidence. It is not the locked rule or a shipped option. Choosing it now would use the final set for selection.
* The ungated hard switch gives 1,999 primary hits and ungated taper 1,997. On 0.002-voxel bracketing steps, the largest displacement change at the hull goes from 1.044 voxels with the hard rule to 0.0000073 with the smooth transition. No sampled Jacobian determinant was nonpositive (range 0.99781–1.01135). Checks at finite locations cannot prove global invertibility. [Continuity probes](results/continuity.csv)
* Halving accepted controls and refitting gives 1,934 ordinary and 2,034 unrestricted wave hits. The corresponding full-density counts are 1,957 and 2,055. At trace sites half density instead gives 370 and 399. More controls do not guarantee a better prediction.
* Removing local calibration and rerunning the gate gives 1,991 primary and 378 trace hits. With local calibration the results are 1,997 and 375. Near edges (two grid cells around holes and margins inside the in-frame screen), broad-only gives 153 / 172 and the full policy 152 / 172. Away from those edges the counts are 225 and 223 / 240. There is no general edge win here.

### External methods and the earlier evidence

Ryan Campbell reported the offset and supplied matrices and measurements in [Villa #3139](https://github.com/ScrollPrize/villa/issues/3139). The [frozen sparse replay](results/campbell.csv) finds 311 returned blocks and 308 accepted from 640 proposed. His published alternating-height affine, run in its original **C → A** direction without refitting, passes 130 / 163 accepted odd-height checks. In the new **A → C** regional comparison, inversion of the all-height matrices yields 1,825 / 2,160. The new same-control affine yields 1,866. Inputs, sampling and test directions differ. The additional sparse spline experiments reported previously cannot be independently reproduced from these files and are excluded from the new scores.

Johannes Rudolph and contributors' [Villa PR #2505](https://github.com/ScrollPrize/villa/pull/2505) provides a stronger external comparison. We ran the pinned point selection in ZYX, then default region-based deformation fitting in XYZ, moving A into fixed C, with the exact same accepted controls. The point stage alone passes 1,872 primary and 381 mesh attempts. After deformation the counts are 1,925 and 373. This is **fit only**. It does not recreate Villa's patch discovery, outlier decisions, octants, human review or complete workflow. We added this comparison after scoring, with no changes to the locked model. [Site predictions](results/villa-attempts.csv) · [Per-pair scores](results/villa.csv)

The only exact official pair found in the pinned set was PHerc0306B. We inverted the official affine and checked it against the catalog. The listed PHerc0125 registration uses a different C. Historical and public transforms can use other controls, full heights or previously exposed regions. Comparisons with them measure available performance and cannot isolate a periodic effect. The separate [PHerc1447 rescan benchmark](../benchmarks/README.md) is independent of this same-acquisition study.

## Exported geometry and VC3D

| PHerc | Grids | Originally valid | In C | Extrapolated among retained | New wave active |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1447 | 18 | 481,143 | 467,811 | 137,352 | 0 |
| 0211 | 1 | 22,420 | 22,420 | 0 | 0 |
| 0343 | 1 | 26,890 | 26,890 | 0 | 26,890 |
| 0306B | 1 | 73,417 | 73,417 | 30,390 | 43,027 |
| 0814 | 12 | 1,353,632 | 1,353,632 | 17,482 | 0 |
| **Total** | **33** | **1,957,502** | **1,944,170** | **185,224** | **69,917** |

The [geometry replay](results/geometry.csv) exports and reads back all 33 public grids plus a Campbell comparison on PHerc0211. Coordinate planes and categorical masks agree between the Python and browser implementations. The chosen defaults keep 99.32% of originally valid vertices in frame. This is geometry coverage. The 185,224 extrapolated vertices require particular attention even when the default uses another field.

Intact source quads cover 63,380.48 mm² summed over grids, potentially with overlap. The same source-area calculation on quads retained in C gives 62,995.56 mm², or 57,403.90 mm² under strict support. No reversed or degenerate triangles occurred among 3,710,518 triangles on 1,855,259 retained quads. No adjacent displacement changed by more than two voxels. Four-neighbor connected-component counts sum to 284 before and after transfer, 265 with strict support. Masking removes some components entirely and can split others, including a rise from 106 to 129 on 0814. None of these measurements identifies a sheet.

[Actual VC3D checks](vc3d/README.md) cover three imports on two target volumes, including one where the correction is active. A saved edit on each of two disposable copies survived restart. The narrow native windows and geometry hashes show interoperability. Full-sheet accuracy, annotation persistence, human time savings, adoption and reading performance remain unmeasured.

## Permitted use and next experiment

The [catalog manifest](data/pairs.json) and [eligibility snapshot reference](https://github.com/ScrollPrize/villa/blob/b9f18a78979dd63dc32fc779b5b2f9decb17f295/scrollprize.org/src/data/prizeEligibility.json) identify the ten primary pairs. Single-volume listings 0800, 0826 and 1545 supply no same-acquisition pair for this test. The other eight pairs are exploratory. For the cited evaluation rules, reserve the highest physical third of the listed original volume across all resolutions and reconstructions. Here upper regions are for evaluation and illustrative inspection only. Keep all-height historical maps, test windows and transferred geometry out of any restricted training workflow without a separate review. We trained no ink model. See [current rules](https://scrollprize.org/prizes), [source terms](../NOTICE.md) and [reproduction instructions](REPRODUCE.md).

A useful next study would freeze a calibration-only choice of **which fallback** to use near and beyond the hull, including an affine, and test it on previously unused mesh regions. Keep the high-region restrictions and all-attempt denominator. Evaluate coherent coverage and possible layer changes independently. The present results do not justify tuning that decision on these 412 sites.
