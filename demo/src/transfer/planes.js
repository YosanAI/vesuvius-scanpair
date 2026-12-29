// A point on any canvas is a physical 3D point. The C frame never depends on the selected map.
import { clamp, distance, predict } from "./model.js";
const plus = (a, b, t = 1) => a.map((v, i) => v + t * b[i]);
const sub = (a, b) => plus(a, b, -1);
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const unit = (a) => a.map((v) => v / Math.hypot(...a));
const cross = ([a, b, c], [x, y, z]) => [
  b * z - c * y,
  c * x - a * z,
  a * y - b * x,
];
const ex = [1, 0, 0],
  ey = [0, 1, 0],
  ez = [0, 0, 1];
const axes = { xy: [ex, ey, ez], xz: [ex, ez, ey], yz: [ey, ez, ex] };
export const planeLabels = {
  xy: ["X", "Y", "Z"],
  xz: ["X", "Z", "Y"],
  yz: ["Y", "Z", "X"],
  fiber: ["U", "V", "N"],
};

export function tangent(mesh, uv) {
  if (!mesh || !uv) return null;
  const { cols, rows, xyz } = mesh;
  function at(u, v) {
    if (u < 0 || v < 0 || u >= cols || v >= rows) return null;
    const pos = 3 * (u + v * cols);
    return xyz[pos] < 0 ? null : Array.from(xyz.subarray(pos, pos + 3));
  }
  const [u, v] = uv,
    center = at(u, v);
  if (!center) return null;
  const a = sub(at(u + 1, v) || center, at(u - 1, v) || center);
  const b = sub(at(u, v + 1) || center, at(u, v - 1) || center);
  const n = cross(a, b);
  if (Math.hypot(...n) < 1e-6) return null;
  return [unit(a), unit(cross(n, a)), unit(n)];
}

export function frame(s, side) {
  const { site, plane } = s;
  const [u, v, n] = plane === "fiber" ? s.tangent : axes[plane];
  const origin = site.origins[side];
  const sourceLocal = sub(site.source, site.origins[0]);
  let center =
    plane === "fiber"
      ? plus(origin, sourceLocal)
      : origin.map((x) => x + (site.side - 1) / 2);
  if (plane !== "fiber") center = plus(center, n, 0.5);
  center = plus(center, n, s.offsets[side]);
  const field = site.side / s.zoom;
  const pan = s.pan;
  center = plus(plus(center, u, pan[0]), v, pan[1]);
  const from = (x, y) =>
    plus(plus(center, u, (x - 0.5) * field), v, (y - 0.5) * field);
  const to = (p) => {
    const a = sub(p, center);
    return [0.5 + dot(a, u) / field, 0.5 + dot(a, v) / field, dot(a, n)];
  };
  return {
    from,
    to,
    u,
    v,
    n,
    field,
    origin,
    center,
    slice: plane === "fiber" ? s.offsets[side] : dot(center, n),
  };
}

export function sample(data, n, p) {
  const [x, y, z] = p;
  if (x < 0 || y < 0 || z < 0 || x > n - 1 || y > n - 1 || z > n - 1)
    return null;
  const a = Math.min(Math.floor(x), n - 2),
    b = Math.min(Math.floor(y), n - 2),
    c = Math.min(Math.floor(z), n - 2);
  const dx = x - a,
    dy = y - b,
    dz = z - c;
  const i = a + n * (b + n * c),
    j = i + n * n;
  return (
    ((data[i] * (1 - dx) + data[i + 1] * dx) * (1 - dy) +
      (data[i + n] * (1 - dx) + data[i + n + 1] * dx) * dy) *
      (1 - dz) +
    ((data[j] * (1 - dx) + data[j + 1] * dx) * (1 - dy) +
      (data[j + n] * (1 - dx) + data[j + n + 1] * dx) * dy) *
      dz
  );
}

export function intensity(s, side, p) {
  return sample(s.ct[side], s.site.side, sub(p, s.site.origins[side]));
}

const cache = new WeakMap();
function texture(s, side, plane) {
  const key = [s.site.id, s.plane, s.offsets[side], s.contrast, side].join("/");
  const prev = cache.get(s.ct[side]);
  if (prev?.key === key) return prev.image;
  const n = s.site.side;
  const pixel = document.createElement("canvas");
  pixel.width = pixel.height = n;
  const ctx = pixel.getContext("2d"),
    image = ctx.createImageData(n, n);
  const at = frame({ ...s, zoom: 1, pan: [0, 0] }, side);
  for (let j = 0; j < n; j++)
    for (let i = 0; i < n; i++) {
      const p = at.from((i + 0.5) / n, (j + 0.5) / n);
      const value = intensity(s, side, p);
      const g = value
        ? clamp(Math.round((value - 98) * (s.contrast / 100) + 124), 0, 255)
        : 0;
      const k = (j * n + i) * 4;
      image.data[k] = g;
      image.data[k + 1] = g;
      image.data[k + 2] = g;
      image.data[k + 3] = value == null ? 0 : 255;
    }
  ctx.putImageData(image, 0, 0);
  cache.set(s.ct[side], { key, image: pixel });
  return pixel;
}
export function canvasContext(el) {
  const box = el.getBoundingClientRect();
  const dpr = Math.min(3, window.devicePixelRatio || 1);
  const width = Math.round(box.width * dpr),
    height = Math.round(box.height * dpr);
  if (el.width !== width || el.height !== height) {
    el.width = width;
    el.height = height;
  }
  const ctx = el.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, w: box.width, h: box.height };
}
function stroke(ctx, x1, y1, x2, y2) {
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x2, y2);
  ctx.stroke();
}
function reticle(ctx, x, y, color, off, shape, r) {
  ctx.save();
  ctx.translate(x, y);
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.shadowColor = "#000";
  ctx.shadowBlur = 2;
  if (off) ctx.setLineDash([3, 3]);
  ctx.beginPath();
  if (shape === "manual") ctx.rect(-r, -r, 2 * r, 2 * r);
  else if (shape === "ref") {
    ctx.moveTo(0, -r);
    ctx.lineTo(r, 0);
    ctx.lineTo(0, r);
    ctx.lineTo(-r, 0);
    ctx.closePath();
  } else ctx.arc(0, 0, r, 0, 2 * Math.PI);
  ctx.stroke();
  ctx.setLineDash([]);
  if (shape === "pick") {
    for (let i = 0; i < 4; i++) {
      stroke(ctx, r + 2, 0, r + 11, 0);
      ctx.rotate(Math.PI / 2);
    }
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.arc(0, 0, 1.75, 0, 2 * Math.PI);
    ctx.fill();
  }
  ctx.restore();
}
function polyline(ctx, coords, w, h, color) {
  if (coords.length < 2) return;
  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";
  for (let i = 1; i < coords.length; i++) {
    const a = coords[i - 1],
      b = coords[i];
    if (!a || !b) continue;
    ctx.setLineDash(Math.abs(b[2]) > 1 ? [3, 3] : []);
    for (const [strokeStyle, lineWidth] of [
      ["rgba(0,0,0,.55)", 4],
      [color, 2.3],
    ]) {
      ctx.strokeStyle = strokeStyle;
      ctx.lineWidth = lineWidth;
      stroke(ctx, a[0] * w, a[1] * h, b[0] * w, b[1] * h);
    }
  }
  ctx.restore();
}
export function paintPlane(el, s, side) {
  const { ctx, w, h } = canvasContext(el);
  if (!w || !h) return;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#090d10";
  ctx.fillRect(0, 0, w, h);
  const shown = s.blinkOn && side === 1 ? 0 : side;
  const projection = frame(s, shown);
  const image = texture(s, shown, projection);
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  const x = w * (0.5 - s.zoom * 0.5 - s.pan[0] / projection.field);
  const y = h * (0.5 - s.zoom * 0.5 - s.pan[1] / projection.field);
  ctx.drawImage(image, x, y, w * s.zoom, h * s.zoom);
  const color = shown ? "#72f4df" : "#ffca72";
  if (s.overlays) {
    if (!shown || !s.blind) {
      const p = shown ? s.prediction?.q : s.pick;
      if (p) {
        const [u, v, off] = projection.to(p);
        reticle(
          ctx,
          u * w,
          v * h,
          color,
          Math.abs(off) > 1,
          "pick",
          w > 240 ? 8 : 5,
        );
      }
      const trace = shown ? s.mapped : s.line;
      polyline(
        ctx,
        trace.map((p) => (p ? projection.to(p) : null)),
        w,
        h,
        color,
      );
    }
    if (shown) {
      if (s.reference && !s.blind) {
        const [u, v, d] = projection.to(s.site.reference);
        reticle(
          ctx,
          u * w,
          v * h,
          "#ffffff",
          Math.abs(d) > 1,
          "ref",
          w > 240 ? 6 : 4,
        );
      }
      if (s.mark) {
        const [u, v, d] = projection.to(s.mark);
        reticle(
          ctx,
          u * w,
          v * h,
          "#f6a2e6",
          Math.abs(d) > 1,
          "manual",
          w > 240 ? 6 : 4,
        );
      }
    }
  }
  const um = s.model.pitch_um * projection.field;
  const tick =
    [500, 200, 100, 50, 20, 10, 5, 2, 1].find((t) => t / um < 0.31) || 1;
  const len = Math.round((w * tick) / um);
  ctx.save();
  ctx.font = w > 270 ? "500 11px Plex,monospace" : "500 9px Plex,monospace";
  ctx.shadowColor = "#000";
  ctx.shadowBlur = 3;
  ctx.fillStyle = "#fff";
  ctx.strokeStyle = "#fff";
  ctx.lineWidth = 2;
  stroke(ctx, 13, h - 14, 13 + len, h - 14);
  ctx.fillText(tick + " µm", 13, h - 21);
  const [u, v] = planeLabels[s.plane];
  ctx.fillStyle = "#fff";
  ctx.textAlign = "right";
  ctx.fillText(u + " →", w - 12, h - 13);
  ctx.fillText(v + " ↓", w - 12, h - 27);
  ctx.restore();
}

export function selectPoint(s, p) {
  s.pick = p;
  s.prediction = predict(p, s.model, s.method);
}

export function setLine(s, start, end) {
  const count = Math.max(1, Math.min(256, Math.ceil(distance(start, end) * 2)));
  s.line = Array.from({ length: count + 1 }, (_, i) =>
    plus(start, sub(end, start), i / count),
  );
  s.mapped = s.line.map((p) => predict(p, s.model, s.method).q);
  selectPoint(s, end);
}

export function strokeStats(s) {
  const line = s.line;
  if (!line.length) return null;
  const length = (ps) =>
    ps
      .slice(1)
      .reduce((n, p, i) => n + (p && ps[i] ? distance(p, ps[i]) : 0), 0) *
    s.model.pitch_um;
  const c = frame(s, 1);
  const offsets = s.mapped.filter(Boolean).map((p) => c.to(p)[2]);
  return {
    lengthA: length(line),
    lengthC: length(s.mapped),
    samples: line.length,
    kept: offsets.length,
    maxOffset: offsets.length ? Math.max(...offsets.map(Math.abs)) : null,
  };
}
