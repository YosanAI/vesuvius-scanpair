// All static inputs are fixed-size unsigned CT bytes and little-endian float32 grids.
export const id = (name) => document.getElementById(name);
export const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
export const format = (x, digits = 2) => Number(x).toFixed(digits);
export const label = {
  direct: "Direct map",
  spline: "Plain spline",
  composed: "Via C",
  affine: "Affine only",
};
export const paired = (a, b) => (a > 0 ? 1 : 0) + (b > 0 ? 2 : 0);
const cache = new Map();

export async function get(path, kind = "json") {
  if (globalThis.scanpairOffline) {
    const raw = Uint8Array.from(atob(globalThis.scanpairOffline["data/" + path]), c => c.charCodeAt(0));
    return kind === "json" ? JSON.parse(new TextDecoder().decode(raw)) : raw.buffer;
  }
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), 23000);
  try {
    const res = await fetch("data/" + path, { signal: ac.signal, credentials: "same-origin" });
    if (!res.ok) throw new Error(`Public example returned HTTP ${res.status}.`);
    return await res[kind]();
  } finally {
    clearTimeout(timer);
  }
}
export async function indexData() {
  const info = await get("cases.json");
  if (
    info.schema !== 1 ||
    info.examples?.length !== 6 ||
    info.pitch[0] !== 8.64 ||
    info.pitch[1] !== 8.139
  )
    throw new Error("Unexpected dataset version.");
  return info;
}

async function unpack(path, hash, length) {
  const raw = await get(path, "arrayBuffer");
  if (!globalThis.DecompressionStream)
    throw new Error("A modern browser with gzip support is required.");
  if (!globalThis.crypto?.subtle) throw new Error("Use HTTPS or localhost to verify the CT files.");
  const check = await crypto.subtle.digest("SHA-256", raw);
  const actual = Array.from(new Uint8Array(check), (x) => x.toString(16).padStart(2, "0")).join("");
  if (actual !== hash) throw new Error("Scan checksum failed. The data may be incomplete.");
  const reader = new Blob([raw]).stream().pipeThrough(new DecompressionStream("gzip")).getReader();
  const result = new Uint8Array(length);
  let offset = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (offset + value.length > length) {
      await reader.cancel();
      throw new Error("Invalid scan length.");
    }
    result.set(value, offset);
    offset += value.length;
  }
  if (offset !== length) throw new Error("Incomplete scan data.");
  return result.buffer;
}

function cached(key, load) {
  if (!cache.has(key)) {
    if (cache.size >= 10) cache.delete(cache.keys().next().value);
    const job = load().catch((e) => {
      cache.delete(key);
      throw e;
    });
    cache.set(key, job);
  }
  return cache.get(key);
}
export function channel(example, method) {
  const {
    id: tag,
    shape: [h, w],
    box: [, , width, height],
  } = example;
  const meta = example.files[method],
    isA = method === "original";
  const size = width * height,
    n = 31 * size,
    gridSize = h * w * 3;
  const path = tag + "/" + meta.file;
  return cached(path, async () => {
    const raw = await unpack(path, meta.sha256, n + 4 * gridSize + (isA ? size * 2 : 0));
    const result = { values: new Uint8Array(raw, 0, n), xyz: new Float32Array(raw, n, gridSize) };
    if (isA) {
      result.present = new Uint8Array(raw, n + 4 * gridSize, size);
      result.guarded = new Uint8Array(raw, n + 4 * gridSize + size, size);
    }
    return result;
  });
}
export function axial(example) {
  const dir = example.id + "/axial.";
  return cached(dir, async () => {
    const meta = await get(dir + "json");
    const n = 128 * 128;
    const bytes = await unpack(dir + "bin", meta.sha256, n * meta.channels.length);
    const images = Object.fromEntries(
      meta.channels.map((ch, i) => [ch, new Uint8Array(bytes, i * n, n)]),
    );
    return { meta, images };
  });
}

// Bicubic Catmull–Rom interpolation. All 16 vertices must exist.
function axis(x) {
  const i = Math.floor(x),
    t = x - i,
    t2 = t * t,
    t3 = t * t2;
  return {
    i: i - 1,
    b: [
      -0.5 * t * (1 - t) ** 2,
      1 - 2.5 * t2 + 1.5 * t3,
      0.5 * t + 2 * t2 - 1.5 * t3,
      -0.5 * t2 * (1 - t),
    ],
    d: [-0.5 + 2 * t - 1.5 * t2, -5 * t + 4.5 * t2, 0.5 + 4 * t - 4.5 * t2, -t + 1.5 * t2],
  };
}
export function locate(grid, ex, x, y, k, pitch) {
  const [h, w] = ex.shape;
  const u = axis((x + 0.5) * ex.scale),
    v = axis((y + 0.5) * ex.scale);
  if (u.i < 0 || v.i < 0 || u.i + 3 >= w || v.i + 3 >= h) return null;
  const p = [0, 0, 0],
    col = [0, 0, 0],
    row = [0, 0, 0];
  for (let i = 0; i < 4; i++)
    for (let j = 0; j < 4; j++) {
      const z = ((v.i + i) * w + u.i + j) * 3;
      for (let a = 0; a < 3; a++) {
        const t = grid[z + a];
        if (!Number.isFinite(t) || t < 0) return null;
        p[a] += v.b[i] * u.b[j] * t;
        col[a] += v.b[i] * u.d[j] * t;
        row[a] += v.d[i] * u.b[j] * t;
      }
    }
  const cross = col.map(
    (_, i) => col[(i + 1) % 3] * row[(i + 2) % 3] - col[(i + 2) % 3] * row[(i + 1) % 3],
  );
  const mag = Math.hypot(...cross);
  if (mag < 1e-8) return null;
  return p.map((value, i) => value + ((((15 - k) * 8.64) / pitch) * cross[i]) / mag);
}
