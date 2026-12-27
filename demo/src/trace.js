// Orthographic rendering of a real transferred tifxyz lattice.
// Each face needs four registered vertices. No hole filling or Z amplification.
import { clamp, locate } from "./data.js";
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const minus = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const norm = (a) => {
  const m = Math.hypot(...a) || 1;
  return a.map((x) => x / m);
};
const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];
const vm = new WeakMap();
function build(grid, ex) {
  const [h, w] = ex.shape,
    [x, y, d, e] = ex.box;
  const n = grid.length / 3;
  const original = Array.from({ length: n }, (_, i) =>
    grid[3 * i] < 0 ? null : Array.from(grid.subarray(3 * i, 3 * i + 3)),
  );
  // Use average column and row directions to choose the initial camera.
  const col = [0, 0, 0],
    row = [0, 0, 0],
    faces = [];
  let low = [Infinity, Infinity, Infinity],
    high = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < n; i++) {
    const v = original[i],
      j = i % w,
      l = Math.floor(i / w);
    if (!v) continue;
    for (let a = 0; a < 3; a++) {
      low[a] = Math.min(low[a], v[a]);
      high[a] = Math.max(high[a], v[a]);
    }
    if (j === w - 1 || l === h - 1 || !original[i + 1] || !original[i + w] || !original[i + w + 1])
      continue;
    for (let a = 0; a < 3; a++) {
      col[a] += original[i + 1][a] - v[a];
      row[a] += original[i + w][a] - v[a];
    }
    const hot =
      j + 0.5 >= x * 0.05 && j + 0.5 < (x + d) * 0.05 && l + 0.5 >= y * 0.05 && l + 0.5 < (y + e) * 0.05;
    faces.push({ i, j, l, hot });
  }
  const origin = low.map((a, i) => (a + high[i]) / 2);
  const axes = [norm(col), null, norm(cross(col, row))];
  axes[1] = norm(cross(axes[2], axes[0]));
  const local = (p) => axes.map((ax) => dot(ax, minus(p, origin)));
  const vertices = original.map((p) => p && local(p));
  let r = 0;
  for (const p of vertices) if (p) r = Math.max(r, Math.hypot(...p));
  return { vertices, faces, local, axes, r, w };
}
function axesOverlay(ctx, project, origin, unit) {
  ctx.lineWidth = 1.5 * unit;
  ctx.font = `bold ${11 * unit}px monospace`;
  const parts = [
    [1, 0, 0],
    [0, 1, 0],
    [0, 0, 1],
  ].map((v, k) => ({ p: project(v), k }));
  parts.sort((a, b) => a.p[2] - b.p[2]);
  for (const { p, k } of parts) {
    ctx.strokeStyle = ctx.fillStyle = ["#ffb771", "#9de5af", "#8fc5ff"][k];
    ctx.beginPath();
    ctx.moveTo(...origin);
    ctx.lineTo(origin[0] + p[0] * 24 * unit, origin[1] + p[1] * 24 * unit);
    ctx.stroke();
    ctx.fillText(
      "XYZ"[k],
      origin[0] + p[0] * 34 * unit - 3 * unit,
      origin[1] + p[1] * 34 * unit + 4 * unit,
    );
  }
}
export function trace(ctx, s, size, ratio) {
  const grid = s.b.xyz;
  if (!vm.has(grid)) vm.set(grid, build(grid, s.ex));
  const { vertices, faces, local, axes, r, w } = vm.get(grid);
  const { yaw, pitch, zoom } = s.camera;
  const cy = Math.cos(yaw),
    sy = Math.sin(yaw),
    ct = Math.cos(pitch),
    st = Math.sin(pitch);
  const turn = ([x, y, z]) => [
    cy * x + sy * z,
    st * sy * x + ct * y - st * cy * z,
    -ct * sy * x + st * y + ct * cy * z,
  ];
  const scale = ((size * 0.435) / r) * zoom;
  const project = (p) => {
    const [x, y, z] = turn(p);
    return [size / 2 + x * scale, size / 2 + y * scale, z];
  };
  const projected = vertices.map((p) => p && project(p));
  for (const f of faces) {
    const i = f.i;
    f.z = projected[i][2] + projected[i + w + 1][2] + projected[i + 1][2] + projected[i + w][2];
  }
  faces.sort((a, b) => a.z - b.z);
  const bg = ctx.createRadialGradient(size * 0.5, size * 0.44, 0, size / 2, size / 2, size * 0.75);
  bg.addColorStop(0, "#203036");
  bg.addColorStop(1, "#0c1013");
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, size, size);
  ctx.strokeStyle = "#ffffff0a";
  ctx.lineWidth = 1;
  for (let j = 0; j <= 20; j++) {
    const x = (j * size) / 20;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, size);
    ctx.moveTo(0, x);
    ctx.lineTo(size, x);
    ctx.stroke();
  }
  const palette = Array.from({ length: 128 }, (_, i) => {
    const v = i / 127;
    return s.color
      ? `rgb(${32 + 94 * v},${85 + 132 * v},${96 + 126 * v})`
      : `hsl(196 4% ${28 + 58 * v}%)`;
  });
  for (const { i, j, l, hot, z } of faces) {
    const p = projected[i],
      a = projected[i + 1],
      b = projected[i + w + 1],
      c = projected[i + w];
    if (p[0] < -50 || p[0] > size + 50 || p[1] < -50 || p[1] > size + 50) continue;
    const normal = norm(cross(minus(a, p), minus(c, p)));
    const light = Math.abs(dot(normal, [-0.35, -0.54, 0.765]));
    const tone = clamp(Math.round(88 * light + 18 + (21 * z) / (4 * r)), 0, 127);
    ctx.fillStyle = hot ? "#ffc575" : palette[tone];
    ctx.strokeStyle = ctx.fillStyle;
    ctx.lineWidth = 1.12;
    ctx.beginPath();
    ctx.moveTo(p[0], p[1]);
    ctx.lineTo(a[0], a[1]);
    ctx.lineTo(b[0], b[1]);
    ctx.lineTo(c[0], c[1]);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    if (!(j % 5) || !(l % 5)) {
      ctx.strokeStyle = hot ? "#5f3e1a90" : "#112c3466";
      ctx.lineWidth = 0.72 * ratio;
      ctx.beginPath();
      ctx.moveTo(p[0], p[1]);
      if (!(j % 5)) ctx.lineTo(c[0], c[1]);
      ctx.moveTo(p[0], p[1]);
      if (!(l % 5)) ctx.lineTo(a[0], a[1]);
      ctx.stroke();
    }
  }
  const [x, y] = s.ex.box;
  const q = locate(grid, s.ex, x + s.x, y + s.y, s.k, 8.139);
  if (q) {
    const p = project(local(q));
    ctx.strokeStyle = "#fff";
    ctx.lineWidth = 1.6 * ratio;
    ctx.beginPath();
    ctx.arc(p[0], p[1], 6 * ratio, 0, Math.PI * 2);
    ctx.stroke();
    ctx.fillStyle = "#231a0b";
    ctx.beginPath();
    ctx.arc(p[0], p[1], 2.3 * ratio, 0, Math.PI * 2);
    ctx.fill();
  }
  const unit = Math.min(ratio, size / 375);
  axesOverlay(ctx, (p) => turn(axes.map((ax) => dot(p, ax))), [51 * unit, size - 52 * unit], unit);
  ctx.font = `600 ${13 * unit}px monospace`;
  ctx.fillStyle = "#93deeb";
  ctx.fillText("B   /   99 keV", 17 * unit, 27 * unit);
  ctx.fillStyle = "#fff";
  ctx.font = `${12 * unit}px monospace`;
  ctx.fillText(faces.length.toLocaleString("en-US") + " faces", 17 * unit, 46 * unit);
  ctx.fillStyle = "#f5bd72";
  ctx.textAlign = "right";
  ctx.fillText("■  Current window", size - 18 * unit, 27 * unit);
  ctx.fillStyle = "#c4cdd1";
  ctx.fillText(q ? "○  Probe" : "Probe outside mesh", size - 18 * unit, 46 * unit);
  ctx.textAlign = "left";
  const wanted = ((size * 0.16) / scale) * 8.139;
  const step =
    [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000].filter((v) => v <= wanted).at(-1) || 1;
  const end = size - 18 * unit,
    yy = size - 22 * unit;
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 1.5 * unit;
  ctx.beginPath();
  ctx.moveTo(end, yy - 5 * unit);
  ctx.lineTo(end, yy);
  ctx.lineTo(end - (step * scale) / 8.139, yy);
  ctx.lineTo(end - (step * scale) / 8.139, yy - 5 * unit);
  ctx.stroke();
  ctx.textAlign = "right";
  ctx.fillText(step >= 1000 ? step / 1000 + " mm" : step + " µm", end, yy - 11 * unit);
  ctx.textAlign = "left";
}
