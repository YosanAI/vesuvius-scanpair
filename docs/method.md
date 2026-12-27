# How ScanPair transfers the surface

[Usage](usage.md) · [Evidence and reproduction](../benchmarks/README.md) · [Attribution](../NOTICE.md)

## Establish the frame first

All coordinates are level-zero voxel centres. XYZ vectors index geometry. Native CT arrays use ZYX. The [official catalog](https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com/metadata.json) distinguishes the physical scan from each reconstruction.

| Role | Scan ID | Volume ID | XYZ dimensions | Pitch |
| --- | --- | --- | --- | --- |
| A, published 116 keV layers | `20250509011039` | `20250521151220` | 8343 × 8343 × 24297 | 8.640 µm |
| C, alternate 116 keV reconstruction | `20250509011039` | `20261223155235` | 8343 × 8343 × 24298 | 8.640 µm |
| B, 99 keV repeat | `20261205165557` | `20261223111419` | 8732 × 8732 × 23878 | 8.139 µm |

The desired direction is **A → B**. Reusing native indices or correcting only the spacing would place a trace in the wrong frame. In [Villa #3139](https://github.com/ScrollPrize/villa/issues/3139), Ryan Campbell describes registration between reconstructions of the same acquisition. The row of interest there goes from C to A. B was outside that work’s stated scope.

## Fit and compare four maps

An earlier coarse search retained 528 of 640 positions. Native calibration retained 1,270 of 1,280. [controls.npz](../benchmarks/controls.npz) stores the latter accepted A positions, seed locations in B, local offsets, pose and target positions. If `L` is the linear part of the search pose, a column-vector target is `seed + L × offset`. The fit uses XYZ voxel coordinates directly. Scaling the endpoints to micrometres again would change the fit.

- **Affine** solves a three-output least-squares problem with an intercept.
- **Plain spline** uses an affine tail, the negative Euclidean distance between normalized points and diagonal regularization 0.01.
- **Direct** augments the distance kernel with periodic basis functions in A and uses regularization 0.03.
- **Via C** first numerically inverts the fixed C → A registration, including its smooth residual grid, then evaluates a spline from C to B. The C landmarks are the inverse images of the same A controls. Its extra same-acquisition calibration is held fixed. The [implementation](../src/scanpair/transforms.py) includes the field and inversion order. This route has additional information.

For the direct map, subtract the A control centroid and divide by the largest control radius (about 11,792.69 voxels) to obtain `u`. Let `P` have rows `[1, u]`. Let `H` contain the periodic and radial features defined in [field.py](../src/scanpair/field.py). The axial period is about 1,053.44535 source voxels. The augmented kernel is

```text
K[i,j] = -distance(u[i], u[j]) + 0.02 * dot(H[i], H[j])
```

Solve the following block system against the three B target coordinates at once.

```text
[ K + 0.03 I    P ] [ weights ]   [ targets ]
[     Pᵀ        0 ] [ affine  ] = [    0    ]
```

A query combines its affine prediction, distance terms and periodic terms. These are empirical corrections for this pair of volumes. The public benchmark refits all four endpoint models from the stored measurements. It does not repeat acquisition, control discovery or the independent calibration of C. The [positions](../benchmarks/positions.jsonl) are separate from the endpoint fits. Model choices reflect earlier work on this scroll. The two local tests are within-scroll checks rather than an external replication on new material.

### Direction and scale checks

For 256 native positions, the direct map’s inverse recovered A to within 6.0 × 10⁻⁹ voxel per component in the test run. Finite differences at ±0.25 A voxel gave singular values from 1.0572 to 1.0684, near the pitch ratio 8.64 / 8.139 ≈ 1.06156. The sampled Jacobian determinants were positive (1.1920–1.2058). These diagnostics catch wrong direction, scale and numerical inversion errors. They cannot guarantee global invertibility or anatomical correctness. `points` rejects mismatched volume roles, nonfinite input and out-of-frame input or output. It reports whether the inferred A height lies in [1503.5, 23199.5].

## Keep UV addressing stable

1. Read the original `tifxyz` lattice. Reject a source that differs from its pinned bytes or grid. Use a factor of 0.05 grid nodes per raster pixel on both axes. The full source raster, including invalid regions, defines X and Y.
2. Transport valid A vertices with the direct field and remove out-of-frame results. Across 18 surfaces, 434,096 nodes survived this test. The supplied conservative flags additionally require a positive nearest-voxel observation in both A and direct B and an in-range A height. This leaves 389,742 vertices. `--frame-only` omits these signal and height gates. All invalid nodes are written as (−1, −1, −1).
3. Use the same conservative vertex domain for every comparison route. Drop any further nodes outside the route’s target frame. Reusing the direct mask and selecting geometry on its support can favor the direct map. The study also requires common support across all routes. Results concern this restricted domain.
4. At each pixel centre, evaluate a separable cubic interpolant on a complete 4 × 4 patch. Compute the unit normal by crossing the column tangent with the row tangent. Degenerate patches and holes stay unsupported. No nearest-valid replacement is used.
5. Sample at `position + normal × (15 − K) × 8.64 / 8.139` in B voxels. Each method uses its own transported mesh and normals. Use trilinear interpolation in B, round to nearest uint8, and accept only when at least 0.999999 of the interpolation weight falls on positive voxels. A comes directly from the published surface layers. There is no rerendered A reference in the depth score.

The order matters. Interpolating already transformed vertices and offsetting along the new normal is generally different from applying a nonlinear point map to every previously offset A pixel. The separate axial sections in the viewer use the latter pointwise idea on a flat A plane, with no trace-normal offset.

## What to check before using a result

Inspect the transferred lattice in 3D and look through the paired cuts. Follow structural landmarks on several neighboring layers. Pay particular attention to holes, edges, nearly parallel sheets, bright inclusions and the [w058 caveat](https://github.com/ScrollPrize/villa/issues/3076). A transferred trace inherits mistakes in its source. Similar fibers on adjacent sheets, or a persistent high-contrast feature, can score well at an incorrect position. A one-index depth miss has a nominal step of 8.64 µm. It is not a measured physical sheet separation.

No model here predicts ink, text or material composition. Commercial reuse of data is outside the accompanying [data license](../LICENSES/CC-BY-NC-4.0.txt).
