import {
  REGION_NAMES,
  METHOD_NAMES,
  inside,
  predict,
  resolveMethod,
  transfer,
  filterGrid,
  clamp,
  distance,
} from "./model.js";
import {
  readJSON,
  loadModel,
  packed,
  bundledMesh,
  inspectLocal,
  readWindow,
  confirmFrame,
  buildMesh,
  download,
} from "./files.js";
import {
  planeLabels,
  frame,
  paintPlane,
  tangent,
  selectPoint,
  setLine,
  strokeStats,
  intensity,
} from "./planes.js";
import { geometry, paintMesh, nearest, home } from "./meshplot.js";
import { showSection } from "./section.js";

const $ = (id) => document.getElementById(id),
  all = (selector) => document.querySelectorAll(selector);
const number = (n) => n.toLocaleString("en-US");
const fix = (v, k = 2) => Number(v).toFixed(k);
const xyz = (p, k = 1) =>
  p ? p.map((v) => fix(v, k)).join("  ·  ") : "Outside frame";
const signed = (v, k = 0) => (v > 0 ? "+" : "") + fix(v, k);
const put = (id, text) => {
  $(id).textContent = text;
};
const status = (id, pressed) =>
  $(id).setAttribute("aria-pressed", String(pressed));
const params = () => new URLSearchParams(location.hash.slice(1));
const s = {
  index: null,
  samples: null,
  site: null,
  model: null,
  mesh: null,
  ct: null,
  local: false,
  ready: false,
  method: "auto",
  uv: false,
  camera: home(),
  tool: "point",
  plane: "xy",
  pick: null,
  mark: null,
  line: [],
  mapped: [],
  grid: null,
  field: null,
  geometry: null,
  selectedIndex: null,
  reference: false,
  overlays: true,
  blinkOn: false,
};
let seq = 0,
  compute = 0,
  loadTimer,
  toastTimer,
  blinkTimer,
  gesture,
  privateFile,
  fileSeq = 0,
  catalogSeq = 0,
  catalogMap,
  preferredPair;
const canUse = () => s.ready && !!s.ct;
function toast(text) {
  put("toast", text);
  $("toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").hidden = true), 2900);
}
function begin(msg) {
  stopBlink();
  seq++;
  compute++;
  $("workspace").classList.remove("failed");
  $("evidence").hidden = $("localNote").hidden = true;
  $("notice").hidden = true;
  if ($("sheetView").open) $("sheetView").close();
  if ($("windowDialog").open) $("windowDialog").close();
  $("workspace").setAttribute("aria-busy", "true");
  $("busy").hidden = false;
  $("busy").querySelector("span").textContent = msg;
  for (const id of [
    "exportMesh",
    "share",
    "mapDetails",
    "method",
    "downloadMap",
  ])
    $(id).disabled = true;
  $("workspace")
    .querySelectorAll(".scene,.inspector")
    .forEach((el) => (el.inert = true));
  s.ready = false;
  return seq;
}
function failure(error, retry) {
  stopBlink();
  $("notice").hidden = false;
  $("workspace").classList.add("failed");
  $("evidence").hidden = $("localNote").hidden = true;
  $("notice").querySelector("span").textContent =
    error.message || "Could not open the sample.";
  $("retry").onclick = retry;
  $("busy").hidden = true;
  $("workspace").setAttribute("aria-busy", "false");
  $("exportMesh").disabled = true;
  $("workspace")
    .querySelectorAll(".scene,.inspector")
    .forEach((el) => (el.inert = true));
  s.ready = false;
}
function end() {
  $("workspace").classList.remove("failed");
  $("evidence").hidden = s.local;
  $("localNote").hidden = !s.local;
  s.ready = true;
  $("workspace").setAttribute("aria-busy", "false");
  $("workspace")
    .querySelectorAll(".scene,.inspector")
    .forEach((el) => (el.inert = false));
  $("busy").hidden = true;
  for (const id of [
    "method",
    "mapDetails",
    "downloadMap",
    "samples",
    "previous",
    "following",
  ])
    $(id).disabled = false;
  $("catalogButton").disabled = false;
  $("share").disabled = s.local;
}
function setPressed(selector, key, value) {
  all(selector).forEach((b) =>
    b.setAttribute("aria-pressed", String(b.dataset[key] === value)),
  );
}
function changeTool(tool) {
  s.tool = tool;
  gesture = null;
  setPressed("[data-tool]", "tool", tool);
  $("scene").dataset.tool = tool;
  if (canUse()) readout();
}
function clearLine() {
  s.line = [];
  s.mapped = [];
}
function clearMarks() {
  clearLine();
  s.mark = null;
  s.blind = false;
  s.reference = false;
  s.overlays = true;
  $("overlays").checked = true;
  $("reference").checked = false;
}
function reset(q = new URLSearchParams()) {
  stopBlink();
  clearMarks();
  gesture = null;
  s.blind = q.get("blind") === "1";
  s.plane =
    Object.hasOwn(planeLabels, q.get("plane")) &&
    (q.get("plane") !== "fiber" || s.tangent)
      ? q.get("plane")
      : "xy";
  s.pan = [0, 0];
  const param = (key, low, high, fallback) =>
    q.has(key) && Number.isFinite(+q.get(key))
      ? clamp(+q.get(key), low, high)
      : fallback;
  s.zoom = param("zoom", 1, 8, 1);
  s.contrast = Math.round(param("contrast", 65, 275, 139));
  const k = Math.round(param("slice", -32, 32, 0)),
    j = Math.round(param("trim", -12, 12, 0));
  s.offsets = [k, k + j];
  $("depth").value = k;
  $("targetOffset").value = j;
  $("contrast").value = s.contrast;
  const p = s.site.source;
  selectPoint(s, k ? frame(s, 0).from(0.5, 0.5) : p);
  changeTool("point");
  setPressed("[data-plane]", "plane", s.plane);
  document.querySelector('[data-plane="fiber"]').disabled = !s.tangent;
}
function setupMethods(q) {
  const m = s.model;
  const first = resolveMethod(m, "auto");
  const keys = [
    first,
    ...Object.keys(METHOD_NAMES).filter(
      (k) =>
        k !== first &&
        (k in m.methods || (k === "guarded" && m.methods.periodic)),
    ),
  ];
  const select = $("method");
  select.replaceChildren(
    ...keys.map((k) => new Option(METHOD_NAMES[k], k === first ? "auto" : k)),
  );
  const choice = q.get("map");
  s.method = Array.from(select.options).some((o) => o.value === choice)
    ? choice
    : "auto";
  select.value = s.method;
  put("identifier", m.scroll + " · " + fix(m.pitch_um, 3) + " µm/voxel");
  put("acqLabel", "Scan " + m.acquisition);
  put("aID", m.source);
  put("cID", m.target);
  const credit = s.index.meshes[s.mesh?.segment]?.credits?.join(", ");
  put(
    "specificCredit",
    m.scroll +
      " · acquisition " +
      m.acquisition +
      ". A " +
      m.source +
      " → C " +
      m.target +
      ". " +
      (s.mesh?.segment
        ? "Surface " + s.mesh.segment + (credit ? " by " + credit : "") + ". "
        : "") +
      "CT cropped for inspection. Transforms evaluated in native XYZ.",
  );
}
function install(data, q) {
  Object.assign(s, data);
  s.uv = false;
  s.camera = home();
  s.geometry = null;
  s.grid = null;
  s.field = null;
  s.selectedIndex = null;
  meshGesture = null;
  $("selection").hidden = true;
  $("supportOnly").checked = false;
  $("workspace").classList.toggle("large", s.local);
  $("expandMesh").hidden = s.local;
  status("expandMesh", false);
  $("scene").hidden = s.local;
  $("attachCT").hidden = !s.local;
  $("reference").parentElement.hidden = s.local;
  $("localNote").querySelector("strong").textContent = "Local geometry only";
  $("fibers").hidden = s.local || !s.site?.section;
  $("share").hidden = s.local;
  $("privateTitle").hidden = !s.local;
  document.querySelector(".siteBlock .field").hidden = s.local;
  $("evidence").hidden = s.local;
  $("localNote").hidden = !s.local;
  $("localNote").querySelector("span").textContent =
    "Pick a vertex in UV, then choose Open CT to inspect a local window. Check the export on volume " +
    s.model.target +
    " before use.";
  if (s.local)
    put(
      "privateName",
      s.model.scroll + "  " + s.model.source + " → " + s.model.target,
    );
  setupMethods(q);
  if (!s.local) {
    s.tangent = tangent(s.mesh, s.site.uv);
    $("samples").value = s.site.id;
    reset(q);
  } else {
    s.tangent = null;
    s.pick = null;
    s.prediction = null;
    clearMarks();
  }
  end();
  changeMethod();
  if (q.get("fibers") === "1" && !s.blind && s.site?.section) showSection(s);
}
async function openSample(id, q = new URLSearchParams()) {
  const site = s.samples.sites.find((v) => v.id === id) || s.samples.sites[0];
  const token = begin("Checking native CT and map…");
  try {
    const [{ model, src }, raw, mesh] = await Promise.all([
      loadModel(s.index, site.key),
      packed(site.pixels),
      site.segment ? bundledMesh(s.index, s.samples, site.segment) : null,
    ]);
    if (token !== seq) return;
    const n = site.side ** 3;
    if (raw.length !== 2 * n) throw Error("Unexpected CT dimensions.");
    const ct = [raw.subarray(0, n), raw.subarray(n)];
    install({ model, src, site, ct, mesh, local: false }, q);
  } catch (error) {
    if (token === seq) failure(error, () => openSample(id, q));
  }
}
function nav(id) {
  const url = "#sample=" + id + (s.blind ? "&blind=1" : "");
  if (location.hash === url) openSample(id, params());
  else location.hash = url;
}
function walk(n) {
  const k = s.samples.sites.findIndex((o) => o.id === $("samples").value);
  nav(
    s.samples.sites[(k + n + s.samples.sites.length) % s.samples.sites.length]
      .id,
  );
}
function summary() {
  const m = s.model,
    method = resolveMethod(m, s.method);
  $("workspace").classList.toggle("blind", !!s.blind);
  put("defaultTag", s.method === "auto" ? "Default" : "Comparison");
  let note;
  if (method === "legacy")
    note =
      "Prior full field. Colors show the newer calibration only. Check each layer in C.";
  else if (method === "guarded")
    note =
      "The wave fades into the ordinary fit near sparse regions. Amber areas need inspection.";
  else if (method === "ordinary")
    note =
      m.decision === "insufficient"
        ? "Too few turns to validate a wave. Using the ordinary fit."
        : "Ordinary spline. Amber areas extrapolate beyond the new calibration.";
  else
    note =
      s.method === "auto"
        ? "Release safety choice. Colors describe the new calibration."
        : "Affine comparison. Colors describe the new calibration.";
  if (m.key === "0483A" || m.key === "0490B")
    note +=
      " The fitted affine passed more volume checks than the locked policy.";
  put("mapNote", note);
  if (!s.local) {
    put(
      "caseKind",
      (s.site.volume_site ? "CT block" : "Surface site") +
        " · " +
        s.site.id +
        " · " +
        m.study,
    );
    put(
      "caseStory",
      s.blind
        ? "Mark a feature in C before revealing the result."
        : s.site.description,
    );
    const metric = (name) => {
      const e = s.site.error_vox[name];
      return s.blind
        ? "Hidden"
        : fix(e, 3) + " vx · " + fix(e * m.pitch_um, 1) + " µm";
    };
    put("ordinaryError", metric("ordinary"));
    put("methodError", metric(method === "guarded" ? "policy" : method));
  }
}
function changeMethod() {
  s.method = $("method").value;
  if (s.selectedIndex != null && !s.mesh) inspectVertex(s.selectedIndex);
  if (s.ct) {
    selectPoint(s, s.pick);
    s.mapped = s.line.map((p) => predict(p, s.model, s.method).q);
    paint();
  }
  summary();
  refreshGrid();
}
function drawMesh() {
  if (!s.geometry || !s.ready) return;
  const pos = s.selectedIndex;
  let selected = null;
  if (s.grid) {
    const index =
      pos != null
        ? pos
        : s.site
          ? s.site.uv[1] * s.mesh.cols + s.site.uv[0]
          : null;
    if (index != null && s.grid.mask[index]) {
      selected = s.uv
        ? [index % s.grid.cols, Math.floor(index / s.grid.cols), 0]
        : Array.from(s.grid.target.subarray(index * 3, index * 3 + 3));
    }
  } else if (s.site)
    selected =
      s.selectedIndex == null
        ? s.site.source
        : s.model.calibration.controls[s.selectedIndex];
  paintMesh($("surface"), s.geometry, s.camera, selected, s.uv);
}
function applyMask() {
  if (!s.field) return;
  const g = (s.grid = filterGrid(s.field, $("supportOnly").checked));
  const { counts: c } = g;
  const omitted = c.valid_source - c.retained;
  put("retained", number(c.retained));
  put(
    "total",
    "/ " +
      number(c.valid_source) +
      " in frame" +
      (g.strict ? " & supported" : ""),
  );
  put(
    "meshId",
    (s.mesh.segment ? "ID " + s.mesh.segment : "Local surface") +
      " · " +
      s.mesh.rows +
      " × " +
      s.mesh.cols,
  );
  put("solidCount", number(c.interior));
  put("blendCount", number(c.transition));
  put("outCount", number(c.extrapolation));
  put("skipCount", number(omitted));
  $("skipCount").title =
    number(c.outside_source) +
    " outside A · " +
    number(c.outside_target) +
    " outside C · " +
    number(c.withheld) +
    " masked";
  all("#bar i").forEach(
    (el, i) =>
      (el.style.width =
        (100 * [c.interior, c.transition, c.extrapolation, omitted][i]) /
          c.valid_source +
        "%"),
  );
  $("exportMesh").disabled = c.retained === 0;
  if (!c.retained)
    put(
      "mapNote",
      "No supported vertices remain. Uncheck the mask to inspect extrapolated geometry.",
    );
  else summary();
  s.geometry = geometry(g, s.model, s.uv);
  if (s.selectedIndex != null && !g.mask[s.selectedIndex]) {
    s.selectedIndex = null;
    $("selection").hidden = true;
  } else if (s.selectedIndex != null) inspectVertex(s.selectedIndex);
  drawMesh();
}
async function refreshGrid() {
  const token = ++compute;
  const empty = !s.mesh;
  s.geometry = null;
  s.grid = null;
  s.field = null;
  $("exportMesh").disabled = true;
  $("supportOnly").disabled = true;
  $("meshMinus").disabled = $("meshPlus").disabled = s.uv;
  for (const id of ["bar", "legend", "supportBox", "exportMesh"])
    $(id).hidden = empty;
  document.querySelector('[data-mesh="uv"]').disabled = empty;
  setPressed("[data-mesh]", "mesh", s.uv ? "uv" : "3d");
  $("meshHint").hidden = false;
  put("meshHint", s.uv ? "Pick a vertex" : "Drag to rotate");
  put("coverageTitle", empty ? "Calibration controls" : "Surface coverage");
  put("total", "");
  if (empty) {
    s.geometry = geometry(null, s.model);
    put("meshId", "CT block · no sample mesh");
    put("retained", number(s.model.selection.accepted));
    put("total", "controls in A");
    drawMesh();
    return;
  }
  put("meshId", "Mapping the full UV grid…");
  put("retained", "0%");
  try {
    const field = await transfer(
      s.mesh,
      s.model,
      s.method,
      (n) => put("retained", Math.floor(n * 100) + "%"),
      () => token !== compute,
    );
    if (token !== compute) return;
    field.requested = s.method;
    s.field = field;
    $("supportOnly").disabled = false;
    applyMask();
  } catch (error) {
    if (token === compute)
      failure(error, () => {
        end();
        changeMethod();
      });
  }
}
function inspectVertex(i) {
  if (!s.mesh) {
    const p = s.model.calibration.controls[i];
    put(
      "selection",
      "Calibration A · " +
        xyz(p) +
        "\nPredicted C · " +
        xyz(predict(p, s.model, s.method).q),
    );
  } else {
    const p = Array.from(s.mesh.xyz.subarray(3 * i, 3 * i + 3));
    const r = predict(p, s.model, s.method);
    const t =
      "UV " +
      (i % s.mesh.cols) +
      ", " +
      Math.floor(i / s.mesh.cols) +
      " · " +
      REGION_NAMES[r.region] +
      "\nA  " +
      xyz(p) +
      "\nC  " +
      xyz(r.q) +
      "\nNearest control " +
      fix(r.gap, 0) +
      " vx · new wave " +
      fix(100 * r.used, 0) +
      "%";
    put("selection", t);
  }
  s.selectedIndex = i;
  $("selection").hidden = false;
  drawMesh();
}
function readout() {
  const s0 = s.site;
  let title = "Inspect a point",
    msg = "Pick on A or draw a line. The ring on C follows the 3D map.";
  if (s.blind) {
    title = "Place your mark on C";
    msg = s.mark
      ? "Your square is set. Reveal to compare the 3D positions."
      : "Pick A, then mark C. Adjust C trim for depth.";
  } else if (!s.prediction.q) {
    title = "Outside the target frame";
    msg = "This point cannot be exported.";
  } else if (s.mark) {
    const d = distance(s.prediction.q, s.mark);
    title =
      "Your mark is " +
      fix(d * s.model.pitch_um, 2) +
      " µm from the prediction";
    msg = fix(d, 3) + " target voxels in 3D. This is your own comparison.";
  } else if (s.line.length) {
    const d = strokeStats(s);
    title = "A " + fix(d.lengthA, 1) + " µm  →  C " + fix(d.lengthC, 1) + " µm";
    msg =
      d.kept +
      " / " +
      d.samples +
      " points in C. Largest plane offset " +
      (d.maxOffset == null ? "—" : fix(d.maxOffset, 2) + " vx") +
      ".";
  } else if (s.tool === "draw") {
    title = "Trace a short feature";
    msg =
      "Drag across A. The line on C uses the transformed XYZ of every sample.";
  } else if (s.tool === "pan") {
    title = "Move both planes";
    msg = "Zoom in, then drag either image. Both viewports move together.";
  } else if (distance(s.pick, s0.source) > 1e-6) {
    const a = intensity(s, 0, s.pick),
      b = intensity(s, 1, s.prediction.q);
    title =
      REGION_NAMES[s.prediction.region] +
      " · " +
      fix(100 * s.prediction.used, 0) +
      "% new wave";
    msg =
      "CT at pick  A " +
      (a ? fix(a, 0) : "missing") +
      " · C " +
      (b ? fix(b, 0) : "missing") +
      (s.local
        ? ". Window fixed at UV " + s0.uv.join(", ") + "."
        : ". Sample errors below stay fixed.");
  } else if (s.reference) {
    title = "Measured CT reference";
    msg =
      "White diamond at the original sample. Two filters differed by " +
      fix(s.site.filter_distance_vox * s.model.pitch_um, 2) +
      " µm.";
  }
  put("readTitle", title);
  put("readout", msg);
  $("resetLine").hidden = !s.line.length && !s.mark;
  put("resetLine", s.line.length ? "Clear line" : "Clear mark");
  $("traceDownload").hidden = !s.line.length || s.blind;
  $("reveal").hidden = !s.blind;
  $("reveal").disabled = !s.mark;
  put("blind", s.blind ? "Cancel" : "Blind check");
  $("reference").disabled = s.blind || s.local;
  $("blinkCT").disabled = s.blind;
  $("mapDetails").disabled = s.blind;
  $("catalogButton").disabled = s.blind;
  document.querySelector('[data-tool="draw"]').disabled = s.blind;
}
function paint() {
  if (!canUse()) return;
  const a = frame(s, 0),
    c = frame(s, 1);
  const ax = planeLabels[s.plane][2];
  put("aSlice", ax + " " + a.slice);
  put("cSlice", ax + " " + (s.blinkOn ? a.slice : c.slice));
  put(
    "targetTitle",
    s.blinkOn ? "Original" : s.blind ? "Your mark" : "Alternate",
  );
  put("cChip", s.blinkOn ? "A" : "C");
  put("cID", s.blinkOn ? s.model.source : s.model.target);
  put("aXYZ", xyz(s.pick, 2));
  put(
    "cXYZ",
    s.blinkOn
      ? xyz(s.pick, 2)
      : s.blind
        ? s.mark
          ? xyz(s.mark, 2)
          : "Prediction hidden"
        : xyz(s.prediction.q, 2),
  );
  put("depthVal", signed(s.offsets[0]));
  put("trimVal", signed(s.offsets[1] - s.offsets[0]));
  put("zoomValue", Number(s.zoom.toFixed(1)) + "×");
  put(
    "offsetLabel",
    s.blind
      ? "Prediction hidden"
      : s.prediction.q
        ? "Δ" +
          ax +
          " " +
          signed(c.slice - a.slice) +
          " · C mark " +
          signed(c.to(s.prediction.q)[2], 2) +
          " vx off plane"
        : "Outside target",
  );
  paintPlane($("original"), s, 0);
  paintPlane($("alternate"), s, 1);
  readout();
}

function stopBlink() {
  clearInterval(blinkTimer);
  s.blinkOn = false;
  blinkTimer = null;
  status("blinkCT", false);
}
function zoom(value) {
  s.zoom = clamp(value, 1, 8);
  limitPan();
  paint();
}
function limitPan() {
  const d = 0.5 * s.site.side * (1 - 1 / s.zoom);
  s.pan = s.pan.map((v) => clamp(v, -d, d));
}
function pointer(el, e) {
  const r = el.getBoundingClientRect();
  return [
    clamp((e.clientX - r.left) / r.width, 0, 1),
    clamp((e.clientY - r.top) / r.height, 0, 1),
  ];
}
function place(side, p, start) {
  if (!inside(p, side ? s.model.target_shape : s.model.source_shape)) return;
  if (!side) {
    if (s.tool === "draw" && start && !s.blind) setLine(s, start, p);
    else {
      clearLine();
      selectPoint(s, p);
    }
    s.mark = null;
  } else {
    s.mark = p;
    clearLine();
  }
  s.overlays = true;
  $("overlays").checked = true;
  paint();
}
for (const [side, el] of [$("original"), $("alternate")].entries()) {
  // Pointer events own the canvas gesture. Cancel only its native touch default
  // so a rapid stroke cannot suppress the next tap on a neighboring button.
  el.addEventListener(
    "touchstart",
    (event) => {
      if (event.cancelable) event.preventDefault();
    },
    { passive: false },
  );
  el.onpointerdown = (e) => {
    if (!canUse() || !e.isPrimary || e.button !== 0) return;
    stopBlink();
    const u = pointer(el, e),
      p = frame(s, side).from(...u);
    el.setPointerCapture(e.pointerId);
    gesture = { id: e.pointerId, side, p, u, pan: s.pan.slice() };
    if (s.tool !== "pan") place(side, p);
    else if (s.zoom === 1) toast("Zoom in to pan.");
  };
  function move(e) {
    if (!canUse() || gesture?.id !== e.pointerId || gesture.side !== side)
      return;
    const u = pointer(el, e),
      f = frame(s, side);
    if (s.tool === "pan") {
      s.pan = u.map((v, i) => gesture.pan[i] - (v - gesture.u[i]) * f.field);
      limitPan();
      paint();
    } else if (u.some((v, i) => Math.abs(v - gesture.u[i]) > 1e-5)) {
      place(side, f.from(...u), gesture.p);
    }
  }
  el.onpointermove = move;
  el.onpointerup = (e) => {
    move(e);
    gesture = null;
  };
  el.onpointercancel = el.onlostpointercapture = () => (gesture = null);
  el.addEventListener(
    "wheel",
    (e) => {
      if (!canUse() || e.ctrlKey) return;
      e.preventDefault();
      zoom(s.zoom * (e.deltaY < 0 ? 1.25 : 0.8));
    },
    { passive: false },
  );
  el.onkeydown = (e) => {
    const d = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    }[e.key];
    if (!canUse() || !d) return;
    e.preventDefault();
    const f = frame(s, side);
    const p = side ? s.mark || f.center : s.pick;
    const [u, v] = f.to(p);
    const step = (e.shiftKey ? 0.1 : 1) / f.field;
    place(
      side,
      f.from(clamp(u + d[0] * step, 0, 1), clamp(v + d[1] * step, 0, 1)),
    );
  };
}
all("[data-tool]").forEach(
  (el) =>
    (el.onclick = () => {
      if (!canUse()) return;
      if (s.blind && el.dataset.tool === "draw") {
        toast("Finish or cancel your blind check first.");
        return;
      }
      changeTool(el.dataset.tool);
    }),
);
all("[data-plane]").forEach(
  (el) =>
    (el.onclick = () => {
      if (!canUse()) return;
      stopBlink();
      s.plane = el.dataset.plane;
      s.pan = [0, 0];
      s.offsets = [0, 0];
      $("depth").value = $("targetOffset").value = 0;
      setPressed("[data-plane]", "plane", s.plane);
      paint();
    }),
);
$("resetView").onclick = () => {
  if (canUse()) {
    reset();
    paint();
    summary();
  }
};
$("resetLine").onclick = () => {
  clearLine();
  s.mark = null;
  selectPoint(s, s.site.source);
  paint();
};
$("zoomIn").onclick = () => zoom(s.zoom * 1.5);
$("zoomOut").onclick = () => zoom(s.zoom / 1.5);
$("zoomValue").onclick = () => zoom(1);
$("contrast").oninput = (e) => {
  s.contrast = +e.target.value;
  paint();
};
$("depth").oninput = () => {
  s.offsets = [+$("depth").value, +$("depth").value + +$("targetOffset").value];
  if (!s.line.length && !s.mark) {
    const f = frame(s, 0),
      [u, v] = f.to(s.pick);
    selectPoint(s, f.from(u, v));
  }
  paint();
};
$("targetOffset").oninput = () => {
  s.offsets[1] = s.offsets[0] + +$("targetOffset").value;
  paint();
};
$("overlays").onchange = (e) => {
  s.overlays = e.target.checked;
  paint();
};
$("reference").onchange = (e) => {
  s.reference = !s.local && e.target.checked;
  if (s.reference) {
    s.overlays = true;
    $("overlays").checked = true;
  }
  paint();
};
$("blinkCT").onclick = () => {
  if (blinkTimer) {
    stopBlink();
    paint();
    return;
  }
  if (!canUse() || s.blind) return;
  status("blinkCT", true);
  const toggle = () => {
    s.blinkOn = !s.blinkOn;
    paint();
  };
  toggle();
  blinkTimer = setInterval(toggle, 730);
};
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    stopBlink();
    paint();
  }
});
$("blind").onclick = () => {
  stopBlink();
  const blind = !s.blind;
  if (blind) {
    s.selectedIndex = null;
    $("selection").hidden = true;
  }
  clearMarks();
  s.blind = blind;
  changeTool("point");
  paint();
  summary();
};
$("reveal").onclick = () => {
  if (s.mark) {
    s.blind = false;
    paint();
    summary();
  }
};
$("traceDownload").onclick = () => {
  if (!s.line.length || s.blind) return;
  const meta = {
    schema: "scanpair.line.v1",
    site: s.site.id,
    source: s.model.source,
    target: s.model.target,
    method: resolveMethod(s.model, s.method),
    coordinates: "level-zero XYZ",
    pitch_um: s.model.pitch_um,
    map_sha256: s.model.sha256,
    plane: s.plane,
    plane_centers: [frame(s, 0).center, frame(s, 1).center],
    original: s.line,
    alternate: s.mapped,
    summary: strokeStats(s),
    notice: s.model.notice,
  };
  download(
    s.site.id + "-line.json",
    JSON.stringify(meta, null, 2) + "\n",
    "application/json",
  );
};

let meshGesture = null;
const canvas = $("surface");
canvas.onpointerdown = (e) => {
  if (!s.ready || !s.geometry || !e.isPrimary || e.button !== 0) return;
  canvas.setPointerCapture(e.pointerId);
  meshGesture = {
    x: e.clientX,
    y: e.clientY,
    id: e.pointerId,
    initial: { ...s.camera },
  };
};
canvas.onpointermove = (e) => {
  if (!meshGesture || e.pointerId !== meshGesture.id || s.uv) return;
  s.camera.yaw = meshGesture.initial.yaw + (e.clientX - meshGesture.x) * 0.012;
  s.camera.pitch =
    meshGesture.initial.pitch + (e.clientY - meshGesture.y) * 0.012;
  drawMesh();
};
canvas.onpointerup = (e) => {
  if (!meshGesture || e.pointerId !== meshGesture.id) return;
  if (Math.hypot(e.clientX - meshGesture.x, e.clientY - meshGesture.y) < 5) {
    const r = canvas.getBoundingClientRect();
    const i = nearest(s.geometry, e.clientX - r.left, e.clientY - r.top);
    if (i != null) inspectVertex(i);
  }
  meshGesture = null;
};
canvas.onpointercancel = canvas.onlostpointercapture = () =>
  (meshGesture = null);
function meshZoom(scale) {
  if (s.uv) return;
  s.camera.zoom = clamp(s.camera.zoom * scale, 0.4, 5);
  drawMesh();
}
canvas.addEventListener(
  "wheel",
  (e) => {
    if (!s.ready || s.uv || e.ctrlKey) return;
    e.preventDefault();
    meshZoom(e.deltaY < 0 ? 1.2 : 1 / 1.2);
  },
  { passive: false },
);
canvas.onkeydown = (e) => {
  if (!e.key.startsWith("Arrow")) return;
  e.preventDefault();
  s.camera.yaw += { ArrowRight: 0.14, ArrowLeft: -0.14 }[e.key] || 0;
  s.camera.pitch += { ArrowDown: 0.14, ArrowUp: -0.14 }[e.key] || 0;
  drawMesh();
};
$("meshPlus").onclick = () => meshZoom(1.3);
$("meshMinus").onclick = () => meshZoom(1 / 1.3);
$("meshReset").onclick = () => {
  s.camera = home();
  s.selectedIndex = null;
  $("selection").hidden = true;
  drawMesh();
};
all("[data-mesh]").forEach(
  (el) =>
    (el.onclick = () => {
      if (!s.ready || !s.mesh || !s.grid) return;
      s.uv = el.dataset.mesh === "uv";
      setPressed("[data-mesh]", "mesh", el.dataset.mesh);
      s.geometry = geometry(s.grid, s.model, s.uv);
      put("meshHint", s.uv ? "Pick a vertex" : "Drag to rotate");
      $("meshMinus").disabled = $("meshPlus").disabled = s.uv;
      drawMesh();
    }),
);
$("expandMesh").onclick = () => {
  if (!s.ct || s.blind) return;
  const large = $("workspace").classList.toggle("large");
  status("expandMesh", large);
  stopBlink();
  drawMesh();
  paint();
};
$("supportOnly").onchange = applyMask;
window.addEventListener("keydown", (e) => {
  if (
    e.key === "Escape" &&
    !document.querySelector("dialog[open]") &&
    s.ct &&
    $("workspace").classList.contains("large")
  )
    $("expandMesh").click();
});
const observer = new ResizeObserver(() => {
  paint();
  drawMesh();
});
observer.observe($("surface"));
observer.observe($("original"));
$("method").onchange = changeMethod;
$("samples").onchange = (e) => nav(e.target.value);
$("previous").onclick = () => walk(-1);
$("following").onclick = () => walk(1);
$("backSamples").onclick = () => openSample(params().get("sample"), params());
for (const a of all(".brand,.modes a[aria-current]")) {
  a.onclick = (event) => {
    if (a.hash === location.hash && s.samples) {
      event.preventDefault();
      openSample(params().get("sample"), params());
    }
  };
}
window.addEventListener("hashchange", () => {
  if (s.samples && !params().has("case"))
    openSample(params().get("sample"), params());
});
$("share").onclick = async () => {
  if (!canUse() || s.local) return;
  const url = new URL(location.href);
  url.hash = new URLSearchParams({
    sample: s.site.id,
    map: s.method,
    plane: s.plane,
    slice: s.offsets[0],
    trim: s.offsets[1] - s.offsets[0],
    zoom: fix(s.zoom, 2),
    contrast: s.contrast,
    ...(s.blind ? { blind: 1 } : {}),
  }).toString();
  history.replaceState(null, "", url.href);
  const link =
    url.protocol === "file:"
      ? "https://vesuvius-scanpair.netlify.app/" + url.hash
      : url.href;
  try {
    await navigator.clipboard.writeText(link);
    toast("Sample link copied. Private marks stay here.");
  } catch {
    window.prompt("Copy this public sample link", link);
  }
};

function mapInfo() {
  const m = s.model;
  if (!m || s.blind) return;
  const method = resolveMethod(m, s.method);
  const test = m.evaluation.volume[method === "guarded" ? "policy" : method];
  const info = $("methodInfo");
  info.replaceChildren();
  function line(text, tag = "p") {
    const el = document.createElement(tag);
    el.textContent = text;
    info.append(el);
  }
  line(
    m.scroll + " · " + METHOD_NAMES[method] + " · " + m.study + " cohort",
    "b",
  );
  line("A " + m.source + " → C " + m.target, "code");
  line(
    "Scan " +
      m.acquisition +
      ". Level-zero XYZ. " +
      fix(m.pitch_um, 3) +
      " µm per voxel.",
  );
  line(
    number(m.selection.accepted) +
      " reliable controls over " +
      m.selection.distinct_z +
      " heights. Calibration decision: " +
      m.decision +
      ".",
  );
  const rule = m.methods.periodic?.wave;
  if (rule)
    line(
      "Rotating term: " +
        rule.period +
        " A slices, hand " +
        signed(rule.hand) +
        ". The default is " +
        METHOD_NAMES[resolveMethod(m, "auto")] +
        ".",
    );
  if (m.selection.missing.length)
    line("Insufficient evidence: " + m.selection.missing.join(", ") + ".");
  if (test)
    line(
      "Volume checks within one voxel: " +
        test.hits +
        " / " +
        test.attempts +
        ". " +
        test.refs +
        " CT matches. Matched p95: " +
        fix(test.p95_um, 2) +
        " µm.",
    );
  line("SHA-256 " + m.sha256, "code");
  $("mapInfo").showModal();
}
$("mapDetails").onclick = mapInfo;
$("fibers").onclick = () => {
  stopBlink();
  paint();
  showSection(s);
};
$("downloadMap").onclick = $("saveModel").onclick = () => {
  if (s.ready)
    download(
      s.model.scroll + "-" + s.model.source + "-to-" + s.model.target + ".json",
      s.src,
      "application/json",
    );
};
$("exportMesh").onclick = async () => {
  if (!s.grid || !s.ready || !s.grid.counts.retained) return;
  const grid = s.grid;
  $("exportMesh").disabled = true;
  try {
    const { name, blob } = await buildMesh(s.mesh, s.model, grid);
    if (grid !== s.grid) return;
    download(name, blob, "application/zip");
    toast("Saved a new mesh with mask, preview and transfer receipt.");
  } catch (error) {
    toast("Export failed. " + error.message);
  } finally {
    if (grid === s.grid) $("exportMesh").disabled = false;
  }
};

all("[data-dialog]").forEach(
  (b) => (b.onclick = () => $(b.dataset.dialog).showModal()),
);
all("dialog").forEach(
  (d) =>
    (d.onclick = (e) => {
      if (e.target !== d) return;
      const b = d.getBoundingClientRect();
      if (
        e.clientX < b.left ||
        e.clientY < b.top ||
        e.clientX > b.right ||
        e.clientY > b.bottom
      )
        d.close();
    }),
);
function message(text, error = false) {
  $("fileStatus").dataset.error = String(error);
  put("fileStatus", text);
}
function chooseSource() {
  const k = $("sourceID").value,
    rec = s.index.pairs[k];
  $("targetID").replaceChildren(
    new Option(
      rec ? rec.scroll + " · " + rec.target : "Choose a source first",
      rec?.target || "",
    ),
  );
  $("confirmBox").hidden = !privateFile?.requiresCheck;
  $("applyFiles").disabled = !(
    rec &&
    privateFile &&
    (!privateFile.requiresCheck || $("confirm").checked)
  );
}
$("sourceID").onchange = () => {
  $("confirm").checked = false;
  chooseSource();
};
$("confirm").onchange = chooseSource;
async function inspect(files) {
  const id = ++fileSeq;
  privateFile = null;
  $("confirm").checked = false;
  $("sourceID").value = preferredPair || "";
  $("sourceID").disabled = false;
  chooseSource();
  message("Checking planes and source metadata…");
  try {
    const mesh = await inspectLocal(files, s.index);
    if (id !== fileSeq) return;
    if (preferredPair && mesh.pair && mesh.pair !== preferredPair)
      throw Error(
        "These files belong to another pair. Choose the matching map or use Open tifxyz.",
      );
    privateFile = mesh;
    $("sourceID").value = mesh.pair || preferredPair || "";
    $("sourceID").disabled = !!mesh.pair;
    message(
      mesh.rows +
        " × " +
        mesh.cols +
        " grid · " +
        number(mesh.valid) +
        " valid · " +
        (mesh.requiresCheck ? "verify frame below" : mesh.frame_evidence),
    );
    chooseSource();
  } catch (error) {
    if (id === fileSeq) message(error.message, true);
  }
}
$("pickFiles").onclick = () => $("files").click();
$("pickDirectory").onclick = () => $("directory").click();
if (!("webkitdirectory" in $("directory"))) $("pickDirectory").hidden = true;
for (const id of ["files", "directory"])
  $(id).onchange = (e) => {
    const chosen = [...e.target.files];
    e.target.value = "";
    if (chosen.length) inspect(chosen);
  };
$("drop").ondragover = (e) => {
  e.preventDefault();
  $("drop").classList.add("drag");
};
$("drop").ondragleave = () => $("drop").classList.remove("drag");
$("drop").ondrop = (e) => {
  e.preventDefault();
  $("drop").classList.remove("drag");
  inspect([...e.dataTransfer.files]);
};
function localDialog(key = "") {
  preferredPair = key;
  stopBlink();
  paint();
  privateFile = null;
  fileSeq++;
  $("files").value = $("directory").value = "";
  $("confirm").checked = false;
  $("sourceID").disabled = false;
  $("sourceID").value = preferredPair;
  chooseSource();
  message("");
  $("local").showModal();
}
$("openFiles").onclick = () => localDialog();
$("local").addEventListener("close", () => {
  fileSeq++;
  privateFile = null;
  preferredPair = "";
  $("files").value = $("directory").value = "";
});
$("applyFiles").onclick = async () => {
  const key = $("sourceID").value,
    rec = s.index.pairs[key],
    mesh = privateFile,
    token = fileSeq;
  $("applyFiles").disabled = true;
  try {
    if (!mesh || rec?.target !== $("targetID").value)
      throw Error("Choose the exact acquisition pair.");
    confirmFrame(mesh, rec, $("confirm").checked);
    message("Checking the public map…");
    const { model, src } = await loadModel(s.index, key);
    if (token !== fileSeq) return;
    $("local").close();
    begin("Transferring vertices locally…");
    install(
      { model, src, site: null, ct: null, mesh, local: true },
      new URLSearchParams(),
    );
  } catch (error) {
    if (token === fileSeq) {
      message(error.message, true);
      chooseSource();
    }
  }
};

let windowSeq = 0;
function applyWindow({ site, ct }) {
  // Keep the current map, crop-independent transfer, mask and mesh view.
  s.site = site;
  s.ct = ct;
  s.tangent = tangent(s.mesh, site.uv);
  $("windowDialog").close();
  $("workspace").classList.remove("large");
  status("expandMesh", false);
  $("scene").hidden = $("expandMesh").hidden = false;
  $("localNote").querySelector("strong").textContent =
    "Local CT · UV " + site.uv.join(", ");
  $("localNote").querySelector("span").textContent =
    "Fixed native crops at this vertex. Choosing another mesh point does not move the CT. Check nearby layers in the full target volume.";
  $("reference").parentElement.hidden = true;
  s.selectedIndex = null;
  $("selection").hidden = true;
  reset(new URLSearchParams());
  summary();
  drawMesh();
  paint();
  if (matchMedia("(max-width: 900px)").matches)
    $("scene").scrollIntoView({ block: "start" });
}
function windowMessage(msg, error = false) {
  $("windowStatus").dataset.error = String(error);
  put("windowStatus", msg);
}
$("attachCT").onclick = () => {
  if (!s.ready || !s.local || !s.mesh) return;
  stopBlink();
  const i = s.selectedIndex;
  const uv =
    i == null ? s.site?.uv : [i % s.mesh.cols, Math.floor(i / s.mesh.cols)];
  const example =
    s.mesh.segment &&
    s.samples.sites.find(
      (x) =>
        x.segment === s.mesh.segment &&
        x.key === s.model.key &&
        s.mesh.xyz[3 * (x.uv[1] * s.mesh.cols + x.uv[0])] >= 0,
    );
  const verify = s.mesh.requiresCheck;
  const snippet =
    "scanpair transfer window ORIGINAL.tifxyz vertex.spct --uv " +
    (uv ? uv.join(" ") : "U V") +
    " --source " +
    s.model.source +
    " --target " +
    s.model.target +
    (verify ? " --confirm-level-zero" : "") +
    " --cache cache/ct --public";
  put("windowCommand", snippet);
  $("windowConfirm").hidden = !verify;
  $("copyWindow").disabled = !uv;
  $("useSample").hidden = !example;
  if (example)
    put("useSample", "Use bundled CT at UV " + example.uv.join(", "));
  windowMessage(
    uv
      ? "Selected UV " + uv.join(", ")
      : "Choose a mesh point first or open an existing window.",
  );
  $("windowDialog").showModal();
  $("useSample").onclick = async () => {
    if (!example) return;
    const token = ++windowSeq;
    try {
      windowMessage("Checking sample bytes…");
      const bytes = await packed(example.pixels);
      if (token !== windowSeq) return;
      const n = example.side ** 3;
      if (bytes.length !== 2 * n) throw Error("Unexpected CT dimensions.");
      applyWindow({
        site: example,
        ct: [bytes.subarray(0, n), bytes.subarray(n)],
      });
    } catch (e) {
      if (token === windowSeq) windowMessage(e.message, true);
    }
  };
};
$("copyWindow").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("windowCommand").textContent);
    windowMessage("Copied. Replace ORIGINAL.tifxyz before running.");
  } catch {
    windowMessage("Select the command to copy it manually.");
  }
};
$("windowDialog").addEventListener("close", () => {
  windowSeq++;
  $("windowFile").value = "";
});
$("pickWindow").onclick = () => $("windowFile").click();
$("windowFile").onchange = async (e) => {
  const file = e.target.files[0],
    token = ++windowSeq;
  if (!file) return;
  try {
    windowMessage("Checking local CT, map and grid…");
    const result = await readWindow(file, s.mesh, s.model);
    if (token === windowSeq) applyWindow(result);
  } catch (error) {
    if (token === windowSeq) windowMessage(error.message, true);
  } finally {
    e.target.value = "";
  }
};

async function showCatalog() {
  const key = $("catalogPair").value,
    token = ++catalogSeq;
  $("catalogSave").disabled = $("catalogLoad").disabled = true;
  put("catalogBody", "Checking the selected map…");
  catalogMap = null;
  try {
    const result = await loadModel(s.index, key);
    if (token !== catalogSeq) return;
    const m = result.model,
      method = resolveMethod(m, "auto");
    const score = m.evaluation.volume[method === "guarded" ? "policy" : method];
    catalogMap = result;
    const body = $("catalogBody");
    body.replaceChildren();
    const line = (tag, txt) => {
      const node = document.createElement(tag);
      node.textContent = txt;
      body.append(node);
    };
    line("b", m.scroll + " · " + METHOD_NAMES[method]);
    line(
      "p",
      "A " +
        m.source +
        " → C " +
        m.target +
        ". Same scan " +
        m.acquisition +
        ", " +
        fix(m.pitch_um, 3) +
        " µm per voxel.",
    );
    line(
      "p",
      number(m.selection.accepted) +
        " accepted controls. " +
        score.hits +
        " of " +
        score.attempts +
        " volume checks within one voxel. " +
        score.refs +
        " CT matches, p95 " +
        fix(score.p95_um, 2) +
        " µm.",
    );
    if (method === "legacy")
      line(
        "p",
        "The older full field passed more checks than the guarded wave.",
      );
    if (method === "affine")
      line(
        "p",
        "Exploratory pair. The fitted affine was chosen after scoring. It passed more checks and had a lower p95.",
      );
    if (m.decision === "insufficient")
      line("p", "Too few turns to validate a wave.");
    if (!m.evaluation.mesh) line("p", "No held-out mesh sites for this pair.");
    line("code", "SHA-256 " + m.sha256);
    $("catalogSave").disabled = $("catalogLoad").disabled = false;
  } catch (error) {
    if (token === catalogSeq) put("catalogBody", error.message);
  }
}
$("catalogButton").onclick = () => {
  $("catalogPair").value = s.model?.key || "1447";
  $("catalog").showModal();
  showCatalog();
};
$("catalogPair").onchange = showCatalog;
$("catalogSave").onclick = () => {
  if (!catalogMap) return;
  const { model: m, src } = catalogMap;
  download(
    m.scroll + "-" + m.source + "-to-" + m.target + ".json",
    src,
    "application/json",
  );
};
$("catalogLoad").onclick = () => {
  if (!catalogMap) return;
  $("catalog").close();
  localDialog(catalogMap.model.key);
};

async function boot() {
  begin("Verifying the sample catalog…");
  const sha = (key) =>
    document.querySelector('meta[name="scanpair-' + key + '"]').content;
  try {
    [s.index, s.samples] = await Promise.all([
      readJSON("transfer/maps/index.json", sha("maps")),
      readJSON("transfer/samples.json", sha("samples")),
    ]);
    if (s.index.schema !== "scanpair.index.v1" || s.samples.schema !== 1)
      throw Error("Unknown data version.");
    $("samples").replaceChildren(
      ...s.samples.sites.map(
        (c) => new Option(s.index.pairs[c.key].scroll + " · " + c.title, c.id),
      ),
    );
    $("sourceID").replaceChildren(
      new Option("Select an original volume", ""),
      ...Object.entries(s.index.pairs).map(
        ([k, r]) => new Option(r.scroll + " · " + r.source, k),
      ),
    );
    $("catalogPair").replaceChildren(
      ...Object.entries(s.index.pairs).map(
        ([k, r]) => new Option(r.scroll + " · " + r.source, k),
      ),
    );
    for (const id of [
      "openFiles",
      "samples",
      "previous",
      "following",
      "catalogButton",
    ])
      $(id).disabled = false;
    await openSample(params().get("sample"), params());
  } catch (error) {
    failure(error, boot);
  }
}
boot();
