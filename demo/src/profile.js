import { id } from "./data.js";

// The ordinate spans the full uint8 scale. A gap means no supported value.
export function drawProfile(s) {
  const canvas = id("profile"),
    ctx = canvas.getContext("2d");
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    ratio = devicePixelRatio;
  if (!w || !h) return;
  canvas.width = w * ratio;
  canvas.height = h * ratio;
  ctx.scale(ratio, ratio);
  const x = (i) => 7 + (i * (w - 14)) / 30,
    y = (v) => h - 7 - (v * (h - 14)) / 255;
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#2b3135";
  ctx.beginPath();
  for (const v of [0, 128, 255]) {
    ctx.moveTo(x(0), y(v));
    ctx.lineTo(x(30), y(v));
  }
  for (const i of [0, 5, 10, 15, 20, 25, 30]) {
    ctx.moveTo(x(i), y(0));
    ctx.lineTo(x(i), y(255));
  }
  ctx.stroke();
  ctx.strokeStyle = "#cad1d5";
  ctx.beginPath();
  ctx.moveTo(x(s.k), 3);
  ctx.lineTo(x(s.k), h - 3);
  ctx.stroke();
  const [, , width, height] = s.ex.box;
  const index = (k) => (k * height + s.y) * width + s.x;
  const values = [];
  for (const [series, color] of [
    [s.a, "#f5bd72"],
    [s.b, "#76d8e5"],
  ]) {
    ctx.strokeStyle = color;
    ctx.lineJoin = "round";
    ctx.lineWidth = 1.65;
    ctx.beginPath();
    let active = false;
    for (let k = 0; k <= 30; k++) {
      const v = series.values[index(k)];
      if (!v) {
        active = false;
        continue;
      }
      if (active) ctx.lineTo(x(k), y(v));
      else ctx.moveTo(x(k), y(v));
      active = true;
    }
    ctx.stroke();
    const v = series.values[index(s.k)];
    values.push(v || "no signal");
    if (v) {
      ctx.beginPath();
      ctx.fillStyle = color;
      ctx.arc(x(s.k), y(v), 3.3, 0, 2 * Math.PI);
      ctx.fill();
      ctx.strokeStyle = "#121619";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }
  canvas.setAttribute("aria-valuenow", s.k);
  canvas.setAttribute("aria-valuetext", `Layer ${s.k}, A ${values[0]}, B ${values[1]}`);
}
