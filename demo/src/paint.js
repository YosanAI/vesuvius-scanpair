import { id, clamp, paired } from "./data.js";
import { trace } from "./trace.js";

const canvas = id("scene"),
  ctx = canvas.getContext("2d", { alpha: false });
function layerPixels(s, k = s.k) {
  const [, , w, h] = s.ex.box;
  const i = k * w * h + s.y * w + s.x;
  return [s.a.values[i], s.b.values[i]];
}
export { layerPixels };

function palette(scan, validity, tint) {
  const colors = new Uint8ClampedArray(256 * 4 * 4);
  const swatches = [
    [26, 30, 35],
    [242, 162, 69],
    [44, 197, 223],
    [65, 194, 137],
  ];
  for (let mask = 0; mask < 4; mask++)
    for (let value = 0; value < 256; value++) {
      const i = (mask * 256 + value) * 4;
      const l = clamp((value - 27) * 1.68, 0, 255);
      const gain = tint ? (scan === 0 ? [1.055, 0.962, 0.835] : [0.81, 0.99, 1.08]) : [1, 1, 1];
      const mix = validity ? (mask === 3 ? 0.23 : 0.73) : 0;
      for (let j = 0; j < 3; j++) {
        const base = value === 0 ? [16, 19, 22][j] : l * gain[j];
        colors[i + j] = base * (1 - mix) + swatches[mask][j] * mix;
      }
      colors[i + 3] = 255;
    }
  return new Uint32Array(colors.buffer);
}
const maps = new Map();
function raster(s, scan, a, b, w, h) {
  const code = [scan, s.valid, s.color].join("-");
  if (!maps.has(code)) maps.set(code, palette(scan, s.valid, s.color));
  const lut = maps.get(code);
  const item = document.createElement("canvas");
  item.width = w;
  item.height = h;
  const c = item.getContext("2d"),
    img = c.createImageData(w, h),
    d = new Uint32Array(img.data.buffer);
  for (let i = 0; i < w * h; i++) {
    const support = paired(a[i], b[i]);
    const v = scan ? b[i] : a[i];
    d[i] = lut[(support << 8) + v];
    if (!support && s.valid && ((i % w) + Math.floor(i / w)) % 5 === 0) d[i] = 0xff51443d;
  }
  c.putImageData(img, 0, 0);
  return item;
}
let tiles = [],
  last = "";
function pairRaster(s, width, height, a, b, key) {
  const finger = [s.ex.id, s.method, s.color, s.valid, key].join(":");
  if (finger !== last) {
    tiles = [0, 1].map((n) => raster(s, n, a, b, width, height));
    last = finger;
  }
  return tiles;
}
function target(ctx, x, y, r) {
  ctx.save();
  for (const [color, w] of [
    ["#0c0f12e6", 3.5],
    ["white", 1.3],
  ]) {
    ctx.beginPath();
    ctx.strokeStyle = color;
    ctx.lineWidth = w * r;
    ctx.arc(x, y, 5.6 * r, 0, Math.PI * 2);
    for (const [dx, dy] of [
      [1, 0],
      [-1, 0],
      [0, 1],
      [0, -1],
    ]) {
      ctx.moveTo(x + dx * 7 * r, y + dy * 7 * r);
      ctx.lineTo(x + dx * 11 * r, y + dy * 11 * r);
    }
    ctx.stroke();
  }
  ctx.restore();
}
export function compareRect(s) {
  const z = s.zoom;
  const start = (1 - z) / 2;
  return { x: start + s.panX, y: start + s.panY, w: z, h: z };
}
function compare(s, N, dpr) {
  const [, , w, h] = s.ex.box;
  const o = s.k * w * h;
  const imgs = pairRaster(
    s,
    w,
    h,
    s.a.values.subarray(o, o + w * h),
    s.b.values.subarray(o, o + w * h),
    "k" + s.k,
  );
  const r = compareRect(s);
  const left = r.x * N,
    top = r.y * N,
    side = s.zoom * N;
  ctx.imageSmoothingEnabled = s.zoom < 3;
  for (const i of [0, 1]) {
    ctx.save();
    ctx.beginPath();
    const mid = Math.round(N * s.divider);
    ctx.rect(i ? mid : 0, 0, i ? N - mid : mid, N);
    ctx.clip();
    ctx.drawImage(imgs[i], left, top, side, side);
    ctx.restore();
  }
  const x = left + ((s.x + 0.5) * side) / w,
    y = top + ((s.y + 0.5) * side) / h;
  const onscreen = x > 0 && y > 0 && x < N && y < N;
  id("returnProbe").hidden = onscreen;
  if (onscreen) target(ctx, x, y, Math.min(dpr, N / 358));
  const px = [1, 2, 4, 8, 16, 32].filter((n) => n <= (0.17 * w) / s.zoom).at(-1) || 1;
  id("ruler").textContent = px + " px";
  id("ruler").style.setProperty("--width", (px * side) / w / dpr + "px");
  document.querySelector(".badge.a").hidden = s.divider < 0.21;
  document.querySelector(".badge.b").hidden = s.divider > 0.79;
}
export function slices(s) {
  const len = s.ex.box[2];
  if (s.cut === "axial")
    return [
      [0.035, 0.234, 0.455, 0.455],
      [0.51, 0.234, 0.455, 0.455],
    ];
  const height = Math.min(0.275, (0.86 * 31) / len),
    width = (height * len) / 31;
  return [
    [(1 - width) / 2, 0.255 - height / 2, width, height],
    [(1 - width) / 2, 0.645 - height / 2, width, height],
  ];
}
function sections(s, N, dpr) {
  const [sx, sy, w, h] = s.ex.box;
  const rects = slices(s),
    ax = s.cut === "axial",
    alongX = s.cut === "x";
  const cols = ax ? 128 : alongX ? w : h,
    rows = ax ? 128 : 31;
  let a, b;
  if (ax) {
    a = s.axial.images.original;
    b = s.axial.images[s.method];
  } else {
    const extract = (arr) => {
      const line = new Uint8Array(cols * 31);
      for (let k = 0; k < 31; k++)
        for (let j = 0; j < cols; j++) {
          line[k * cols + j] = arr[k * w * h + (alongX ? s.y * w + j : j * w + s.x)];
        }
      return line;
    };
    a = extract(s.a.values);
    b = extract(s.b.values);
  }
  const images = pairRaster(s, cols, rows, a, b, s.cut + (ax ? "" : alongX ? s.y : s.x));
  const r = Math.min(dpr, N / 374);
  ctx.fillStyle = "#111719";
  ctx.fillRect(0, 0, N, N);
  const ref = ax ? s.axial.meta.A.bounds[0] : null;
  const title = ax
    ? `Native A plane   /   Z ${ref[2]}`
    : alongX
      ? `Trace X   /   Y ${s.y + sy}`
      : `Trace Y   /   X ${s.x + sx}`;
  ctx.fillStyle = "#eff3f2";
  ctx.font = `600 ${14 * r}px sans-serif`;
  ctx.textAlign = "center";
  ctx.fillText(title, N * 0.5, N * 0.061);
  for (let i = 0; i < 2; i++) {
    const [x, y, width, height] = rects[i].map((t) => t * N);
    const column = ax ? s.ax : alongX ? s.x : s.y;
    const row = ax ? s.ay : s.k;
    const col = x + (width * (column + 0.5)) / cols,
      line = y + (height * (row + 0.5)) / rows;
    ctx.fillStyle = i ? "#77dae9" : "#f6bf76";
    ctx.textAlign = "left";
    ctx.font = `600 ${12 * r}px monospace`;
    ctx.fillText(i ? "B   99 keV" : "A   116 keV", x, y - 7 * r);
    ctx.imageSmoothingEnabled = ax;
    ctx.drawImage(images[i], x, y, width, height);
    if (ax) {
      target(ctx, col, line, 0.82 * r);
    } else {
      ctx.textAlign = "right";
      ctx.fillStyle = "#b7c0c4";
      ctx.font = `${11 * r}px monospace`;
      ctx.fillText("0", x - 6 * r, y + 8 * r);
      ctx.fillText("30", x - 6 * r, y + height);
      ctx.lineWidth = Math.max(1, r);
      ctx.strokeStyle = i ? "#7de9fa" : "#ffd08c";
      ctx.shadowColor = "#111";
      ctx.shadowBlur = r;
      ctx.beginPath();
      ctx.moveTo(x, line);
      ctx.lineTo(x + width, line);
      ctx.moveTo(col, y);
      ctx.lineTo(col, y + height);
      ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = "#e1e9ed";
      ctx.fillText("K " + s.k, x + width, y - 7 * r);
    }
  }
  ctx.textAlign = "center";
  ctx.fillStyle = "#aebbc2";
  ctx.font = `${12 * r}px monospace`;
  if (ax) {
    const i = s.ay * 128 + s.ax;
    ctx.fillText(`X ${ref[0] + s.ax}   Y ${ref[1] + s.ay}     A ${a[i]}   B ${b[i]}`, N / 2, N * 0.778);
    ctx.fillText("Paired in A voxel coordinates", N / 2, N * 0.838);
  } else ctx.fillText("Depth   +129.6 to −129.6 µm", N / 2, N * 0.839);
  ctx.textAlign = "left";
}
export function draw(s) {
  if (!s.ready) return;
  const css = canvas.clientWidth;
  if (!css) return;
  const N = Math.min(1580, Math.round(css * devicePixelRatio));
  if (canvas.width !== N || canvas.height !== N) {
    canvas.width = N;
    canvas.height = N;
  }
  const dpr = N / css;
  ctx.save();
  ctx.fillStyle = "#0e1214";
  ctx.fillRect(0, 0, N, N);
  if (s.mode === "sections") sections(s, N, dpr);
  else if (s.mode === "trace") trace(ctx, s, N, dpr);
  else compare(s, N, dpr);
  ctx.restore();
}
