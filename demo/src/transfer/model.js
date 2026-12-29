// Offline, forward-only maps from original A to the alternate reconstruction C.
// All arguments and results use native XYZ, even for the historical residual lattice.
export const METHOD_NAMES = {
  legacy: "Prior full map",
  ordinary: "Ordinary spline",
  guarded: "Guarded wave",
  affine: "Fitted affine",
  campbell: "Campbell affine",
  official: "Official affine",
};
export const REGIONS = [
  "invalid_input",
  "outside_source",
  "outside_target",
  "interior",
  "transition",
  "extrapolation",
  "withheld",
];
export const COLORS = [
  "#10191e",
  "#8c4552",
  "#ec7580",
  "#57d7c3",
  "#94acef",
  "#f5bd69",
  "#746a84",
];
export const REGION_NAMES = [
  "Missing input",
  "Outside A",
  "Outside C",
  "Interior",
  "Transition",
  "Extrapolation",
  "Withheld",
];
export const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
export const inside = (p, shape) =>
  p.every((v, i) => Number.isFinite(v) && v >= 0 && v <= shape[i] - 1);
export const distance = (a, b) =>
  Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
const flat = (v) => new Float64Array(v.flat());
const smooth = (v) => {
  const t = clamp(v, 0, 1);
  return t * t * (3 - 2 * t);
};
const mul = (p, m) =>
  m.map((row) => row[0] * p[0] + row[1] * p[1] + row[2] * p[2] + (row[3] ?? 0));

function evaluate(p, model) {
  if (model.matrix) return mul(p, model.matrix);
  const x = (p[0] - model.origin[0]) / model.scale[0],
    y = (p[1] - model.origin[1]) / model.scale[1],
    z = (p[2] - model.origin[2]) / model.scale[2];
  const tail = model.linear;
  const q = p.map(
    (t, j) => t + tail[0][j] + x * tail[1][j] + y * tail[2][j] + z * tail[3][j],
  );
  const k = model.centers,
    w = model.coefficients;
  let dx = 0,
    dy = 0,
    dz = 0;
  for (let i = 0; i < k.length; i += 3) {
    const a = x - k[i],
      b = y - k[i + 1],
      c = z - k[i + 2],
      d = Math.sqrt(a * a + b * b + c * c);
    dx += d * w[i];
    dy += d * w[i + 1];
    dz += d * w[i + 2];
  }
  q[0] -= dx;
  q[1] -= dy;
  q[2] -= dz;
  const wave = model.wave;
  if (wave) {
    const u = (p[0] - wave.axis[0]) / wave.radius,
      v = (p[1] - wave.axis[1]) / wave.radius;
    const r = Math.sqrt(u * u + v * v + 0.01);
    const angle = (p[2] - wave.z0) * ((2 * Math.PI) / wave.period);
    const s = Math.sin(angle),
      c = Math.cos(angle),
      h = wave.hand;
    const a = u * s + h * v * c,
      b = u * c - h * v * s;
    const basis = [];
    if (wave.mode !== "unit") basis.push(a, b);
    if (wave.mode !== "linear") basis.push(a / r, b / r);
    if (["offset", "second"].includes(wave.mode)) basis.push(s, c);
    if (wave.mode === "second")
      basis.push((2 * a * b) / (r * r), (b * b - a * a) / (r * r));
    for (let i = 0; i < basis.length; i++) {
      for (let j = 0; j < 3; j++) q[j] += basis[i] * model.effects[i][j];
    }
  }
  return q;
}

function historicalResidual(p, d) {
  const dims = d.grid_shape;
  const q = p.map((v, i) => clamp(v / d.step, 0, dims[i] - 1));
  const corner = q.map((v, i) => Math.min(Math.floor(v), dims[i] - 2));
  const f = q.map((v, i) => v - corner[i]),
    out = [0, 0, 0];
  for (let i = 0; i < 2; i++)
    for (let j = 0; j < 2; j++)
      for (let k = 0; k < 2; k++) {
        const coeff =
          (i ? f[0] : 1 - f[0]) * (j ? f[1] : 1 - f[1]) * (k ? f[2] : 1 - f[2]);
        const offset =
          (((corner[0] + i) * dims[1] + corner[1] + j) * dims[2] +
            corner[2] +
            k) *
          3;
        for (let ax = 0; ax < 3; ax++) out[ax] += coeff * d.grid[offset + ax];
      }
  const x = (p[0] - d.axis) / (0.5 * d.axis),
    y = (p[1] - d.axis) / (0.5 * d.axis);
  const radius = Math.hypot(x, y);
  const [u, v, z] = p.map((a, i) => (a - d.mean[i]) / d.std[i]);
  const phase = p[2] * ((2 * Math.PI) / d.period),
    s = Math.sin(phase),
    c = Math.cos(phase);
  const r = Math.sqrt(radius ** 2 + (d.soft / (0.5 * d.axis)) ** 2);
  const a = x / r,
    b = y / r;
  const w =
    0.5 * (1 + Math.tanh(((radius - 4 * d.radius) * d.axis) / (4 * d.width)));
  const quad = [x * x, x * y, y * y, x * z, y * z, z * z];
  const basis = [s, u * s, v * s, c, u * c, v * c, ...quad, radius, w];
  for (const t of [x, y, z, ...quad]) basis.push(w * t);
  basis.push(a * c, b * c, a * s, b * s);
  for (const h of [Math.cos(2 * phase), Math.sin(2 * phase)])
    basis.push(2 * a * b * h, (a * a - b * b) * h, h);
  for (let j = 0; j < 3; j++) {
    let t = 0;
    for (let i = 0; i < basis.length; i++) t += basis[i] * d.weights[i][j];
    out[j] = t + d.gain * out[j];
  }
  return out;
}

function inverse(p, d) {
  const affine = mul(p, d.inverse_affine);
  let x = affine;
  for (let i = 0; i < 10; i++) {
    const r = historicalResidual(x, d);
    const next = affine.map((v, j) => {
      const row = d.inverse_affine[j];
      return v - (r[0] * row[0] + r[1] * row[1] + r[2] * row[2]);
    });
    if (Math.max(...next.map((v, j) => Math.abs(v - x[j]))) < 2e-7) return next;
    x = next;
  }
  throw Error("Historical field did not converge.");
}

export function prepare(data, record) {
  if (
    data.schema !== "scanpair.reconstruction.v1" ||
    data.version !== "2.0.0" ||
    data.axis_order !== "XYZ" ||
    data.level !== 0 ||
    data.scale_factor !== 1 ||
    data.direction !== "A-to-C" ||
    [
      "source",
      "target",
      "acquisition",
      "decision",
      "selected",
      "pitch_um",
    ].some((k) => data[k] !== record[k])
  ) {
    throw Error("Unsupported map version or inconsistent volume pair.");
  }
  const legacy = data.methods.legacy;
  if (legacy) {
    const b = Uint8Array.from(atob(legacy.grid_xyz_i16le_base64), (c) =>
      c.charCodeAt(0),
    );
    const v = new DataView(b.buffer);
    legacy.grid = Int16Array.from({ length: b.length / 2 }, (_, i) =>
      v.getInt16(i * 2, true),
    );
    if (legacy.grid.length !== legacy.grid_shape.reduce((a, b) => a * b))
      throw Error("Invalid lattice.");
  }
  for (const method of Object.values(data.methods)) {
    if (method.knots) {
      method.centers = flat(method.knots);
      method.coefficients = flat(method.radial);
    }
  }
  data.sha256 = record.sha256;
  data.ctrl = flat(data.calibration.controls);
  data.hull = flat(data.calibration.planes);
  return data;
}

export function context(p, m) {
  const h = m.hull,
    k = m.ctrl;
  let depth = Infinity,
    sq = Infinity;
  const [x, y, z] = p;
  for (let i = 0; i < h.length; i += 4)
    depth = Math.min(
      depth,
      -(x * h[i] + y * h[i + 1] + z * h[i + 2] + h[i + 3]),
    );
  for (let i = 0; i < k.length; i += 3) {
    const a = x - k[i],
      b = y - k[i + 1],
      c = z - k[i + 2];
    sq = Math.min(sq, a * a + b * b + c * c);
  }
  const gap = Math.sqrt(sq),
    [lo, hi] = m.calibration.gap;
  const weight =
    smooth(depth / m.calibration.width) * smooth((hi - gap) / (hi - lo));
  return {
    depth,
    gap,
    weight,
    region: depth < 0 || gap > hi ? 5 : weight < 1 ? 4 : 3,
  };
}

export function resolveMethod(m, choice) {
  let k = choice === "auto" ? m.selected : choice;
  if (k === "guarded" && m.decision !== "periodic") k = "ordinary";
  if (
    !Object.hasOwn(METHOD_NAMES, k) ||
    !(k in m.methods || (k === "guarded" && m.methods.periodic))
  ) {
    throw Error("No calibrated map for this method.");
  }
  return k;
}

// The browser never fits a private grid. Only the distributed model operates on it.
export function predict(p, m, choice = "auto") {
  if (!inside(p, m.source_shape)) return { q: null, region: 1, used: 0 };
  const method = resolveMethod(m, choice),
    s = context(p, m);
  const used = method === "guarded" ? s.weight : 0;
  const q =
    method === "legacy"
      ? inverse(p, m.methods.legacy)
      : evaluate(p, m.methods[method === "guarded" ? "ordinary" : method]);
  if (used) {
    const full = evaluate(p, m.methods.periodic);
    for (let j = 0; j < 3; j++) q[j] += used * (full[j] - q[j]);
  }
  if (!inside(q, m.target_shape) || !inside(q.map(Math.fround), m.target_shape))
    return { ...s, q: null, region: 2, used: 0 };
  return { ...s, q, used };
}

export async function transfer(
  mesh,
  m,
  choice = "auto",
  progress = () => {},
  cancelled = () => false,
) {
  const { rows, cols, xyz } = mesh;
  const n = rows * cols,
    target = new Float32Array(3 * n).fill(-1);
  const region = new Uint8Array(n),
    weights = new Float32Array(n);
  let timer = performance.now();
  for (let i = 0; i < n; i++) {
    if (i % 256 === 0 && performance.now() - timer > 22) {
      if (cancelled()) throw Error("Superseded");
      progress(i / n);
      await new Promise((resolve) => setTimeout(resolve, 0));
      timer = performance.now();
    }
    const p = [xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]];
    if (p.some((v) => !Number.isFinite(v) || v < 0)) continue;
    const r = predict(p, m, choice);
    region[i] = r.region;
    if (!r.q) continue;
    target.set(r.q, 3 * i);
    weights[i] = r.used;
  }
  if (cancelled()) throw Error("Superseded");
  progress(1);
  return {
    region,
    weights,
    target,
    rows,
    cols,
    choice: resolveMethod(m, choice),
  };
}

export function filterGrid(field, strict) {
  const region = field.region.slice(),
    weights = field.weights.slice(),
    target = field.target.slice();
  const mask = new Uint8Array(region.length);
  const counts = Object.fromEntries(REGIONS.map((r) => [r, 0]));
  counts.new_wave_active = 0;
  for (let i = 0; i < region.length; i++) {
    if (strict && region[i] === 5) {
      region[i] = 6;
      target.fill(-1, 3 * i, 3 * i + 3);
      weights[i] = 0;
    }
    counts[REGIONS[region[i]]]++;
    if (region[i] >= 3 && region[i] <= 5) mask[i] = 255;
    if (weights[i] > 0) counts.new_wave_active++;
  }
  counts.valid_source = region.length - counts.invalid_input;
  counts.in_source = counts.valid_source - counts.outside_source;
  counts.in_target = counts.in_source - counts.outside_target;
  counts.retained = counts.in_target - counts.withheld;
  return { ...field, region, weights, target, mask, counts, strict };
}
