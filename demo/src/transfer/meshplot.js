// Orthographic 3D display, with actual triangles of the UV grid. An invalid vertex
// in a decimation cell removes that whole cell. Nothing spans a masked hole.
import { COLORS, clamp } from "./model.js";
import { canvasContext } from "./planes.js";
const sub = (p, q) => p.map((v, i) => v - q[i]);
const cross = ([x, y, z], [a, b, c]) => [
  y * c - z * b,
  z * a - x * c,
  x * b - y * a,
];
const dot = (p, q) => p[0] * q[0] + p[1] * q[1] + p[2] * q[2];
const unit = (p) => p.map((v) => v / (Math.hypot(...p) || 1));
const tint = COLORS.map((c) =>
  c
    .slice(1)
    .match(/../g)
    .map((v) => parseInt(v, 16)),
);
export const home = () => ({ yaw: -0.37, pitch: 0.34, zoom: 1 });

function frame(vertices) {
  if (!vertices.length) return null;
  const center = [0, 0, 0];
  for (const p of vertices)
    for (let j = 0; j < 3; j++) center[j] += p.xyz[j] / vertices.length;
  const c = [
    [0, 0, 0],
    [0, 0, 0],
    [0, 0, 0],
  ];
  for (const p of vertices) {
    p.v = sub(p.xyz, center);
    for (let i = 0; i < 3; i++)
      for (let j = 0; j < 3; j++) c[i][j] += p.v[i] * p.v[j];
  }
  function first(p, exclude) {
    for (let i = 0; i < 20; i++) {
      let q = c.map((row) => dot(row, p));
      if (exclude)
        q = sub(
          q,
          exclude.map((v) => v * dot(q, exclude)),
        );
      if (Math.hypot(...q) < 1e-8)
        return exclude
          ? unit(
              cross(
                exclude,
                Math.abs(exclude[0]) < 0.85 ? [1, 0, 0] : [0, 1, 0],
              ),
            )
          : [1, 0, 0];
      p = unit(q);
    }
    return p;
  }
  const u = first([1, 0.5, 0.7]),
    v = first([0.3, 0.4, 1], u),
    n = unit(cross(u, v));
  const coords = (p) => [dot(p, u), dot(p, v), dot(p, n)];
  let rx = 0,
    ry = 0,
    rz = 0;
  for (const pt of vertices) {
    pt.v = coords(pt.v);
    rx = Math.max(Math.abs(pt.v[0]), rx);
    ry = Math.max(Math.abs(pt.v[1]), ry);
    rz = Math.max(Math.abs(pt.v[2]), rz);
  }
  return { map: (p) => coords(sub(p, center)), rx, ry, rz };
}

export function geometry(grid, m, uv = false) {
  const vertices = [],
    faces = [];
  if (!grid) {
    m.calibration.controls.forEach((xyz, index) =>
      vertices.push({ xyz, index, region: 3 }),
    );
    return { vertices, faces, points: true, frame: frame(vertices) };
  }
  const { rows, cols, target, mask, region } = grid;
  const stride = Math.max(1, Math.ceil(Math.sqrt((rows * cols) / 6000)));
  const w = cols + 1,
    integral = new Uint32Array(w * (rows + 1));
  for (let j = 0; j < rows; j++) {
    let count = 0;
    for (let i = 0; i < cols; i++) {
      if (!mask[j * cols + i]) count++;
      integral[(j + 1) * w + i + 1] = integral[j * w + i + 1] + count;
    }
  }
  const indices = new Map();
  function add(index) {
    if (!mask[index] || indices.has(index)) return;
    const vertex = {
      index,
      xyz: uv
        ? [index % cols, Math.floor(index / cols), 0]
        : Array.from(target.subarray(index * 3, index * 3 + 3)),
      region: region[index],
    };
    vertices.push(vertex);
    indices.set(index, vertex);
  }
  for (let r = 0; r < rows; r += stride)
    for (let c = 0; c < cols; c += stride) add(r * cols + c);
  for (let r = 0; r + stride < rows; r += stride)
    for (let c = 0; c + stride < cols; c += stride) {
      const right = c + stride + 1,
        bottom = r + stride + 1;
      const holes =
        integral[bottom * w + right] +
        integral[r * w + c] -
        integral[bottom * w + c] -
        integral[r * w + right];
      if (holes) continue;
      const a = r * cols + c,
        b = a + stride,
        d = a + stride * cols,
        e = d + stride;
      faces.push(
        [indices.get(a), indices.get(b), indices.get(e)],
        [indices.get(a), indices.get(e), indices.get(d)],
      );
    }
  if (!vertices.length)
    for (let i = 0; i < mask.length && vertices.length < 6000; i++)
      if (mask[i]) add(i);
  let axes = frame(vertices);
  if (uv) {
    const map = (p) => [p[0] - (cols - 1) * 0.5, p[1] - (rows - 1) * 0.5, 0];
    for (const pt of vertices) pt.v = map(pt.xyz);
    axes = { map, rx: cols * 0.5, ry: rows * 0.5, rz: 0 };
  }
  return { vertices, faces, frame: axes, points: false };
}

export function paintMesh(canvas, geom, camera, selected, uv = false) {
  const { ctx, w, h } = canvasContext(canvas);
  if (!w || !h) return;
  ctx.clearRect(0, 0, w, h);
  const midX = w / 2,
    midY = h / 2;
  ctx.fillStyle = "#263239";
  for (let x = midX % 18; x < w; x += 18)
    for (let y = midY % 18; y < h; y += 18) ctx.fillRect(x, y, 1.2, 1.2);
  if (!geom?.frame || !geom.vertices.length) {
    ctx.font = "13px Inter,sans-serif";
    ctx.fillStyle = "#afbabd";
    ctx.textAlign = "center";
    ctx.fillText("No surface under this mask", midX, midY);
    return;
  }
  const { rx, ry, rz } = geom.frame;
  const scale =
    (uv ? 1 : camera.zoom) *
    0.88 *
    Math.min(
      midX / Math.max(1, rx + rz * 0.16),
      midY / Math.max(1, ry + rz * 0.22),
    );
  const a = uv ? 0 : camera.yaw,
    b = uv ? 0 : camera.pitch;
  const ca = Math.cos(a),
    sa = Math.sin(a),
    cb = Math.cos(b),
    sb = Math.sin(b);
  function project([x, y, z]) {
    const d = z * ca - x * sa;
    return [
      midX + scale * (x * ca + z * sa),
      midY + scale * (y * cb - d * sb),
      scale * (y * sb + d * cb),
    ];
  }
  for (const p of geom.vertices) p.screen = project(p.v);
  for (const tri of geom.faces)
    tri.z = tri[0].screen[2] + tri[1].screen[2] + tri[2].screen[2];
  geom.faces.sort((a, b) => a.z - b.z);
  let cached = "";
  const light = unit([-0.36, -0.47, 0.88]);
  for (const face of geom.faces) {
    const [a, b, c] = face.map((p) => p.screen);
    const n = unit(cross(sub(b, a), sub(c, a)));
    const shade = uv ? 1 : 0.45 + 0.55 * Math.abs(dot(n, light));
    const region = Math.max(...face.map((p) => p.region));
    const fill = tint[region].map((x) => Math.round(x * shade)).join(",");
    if (fill !== cached) {
      ctx.fillStyle = "rgb(" + fill + ")";
      ctx.strokeStyle = ctx.fillStyle;
      cached = fill;
    }
    ctx.lineWidth = 0.65;
    ctx.beginPath();
    ctx.moveTo(a[0], a[1]);
    ctx.lineTo(b[0], b[1]);
    ctx.lineTo(c[0], c[1]);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }
  for (const p of geom.vertices) {
    const [x, y] = p.screen;
    if (!geom.points && geom.faces.length) {
      ctx.fillStyle = uv ? COLORS[p.region] : "rgba(4,19,26,.33)";
      ctx.fillRect(x - 0.55, y - 0.55, 1.15, 1.15);
    } else {
      ctx.fillStyle = COLORS[p.region];
      ctx.globalAlpha = clamp(
        0.65 + (0.5 * p.screen[2]) / Math.max(w, h),
        0.25,
        1,
      );
      ctx.beginPath();
      ctx.arc(x, y, geom.points ? 1.55 : 2, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  ctx.globalAlpha = 1;
  if (selected) {
    const [x, y] = project(geom.frame.map(selected));
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = "white";
    ctx.shadowBlur = 3;
    ctx.shadowColor = "#000";
    ctx.beginPath();
    ctx.arc(x, y, 5, 0, 2 * Math.PI);
    ctx.stroke();
    ctx.fillStyle = "#202b2e";
    ctx.fill();
    ctx.shadowBlur = 0;
  }
}

export function nearest(geom, x, y) {
  let selected = null,
    d = 14 ** 2;
  for (const p of geom?.vertices || []) {
    if (!p.screen) continue;
    const [u, v, z] = p.screen;
    const e = (x - u) ** 2 + (y - v) ** 2;
    if (e < d || (e === d && z > selected?.screen[2])) {
      selected = p;
      d = e;
    }
  }
  return selected?.index ?? null;
}
