// A small, dependency-free NumPy writer. ZIP entries are stored without loss.
const enc = new TextEncoder();
const lut = Uint32Array.from({ length: 256 }, (_, i) => {
  let a = i;
  for (let j = 0; j < 8; j++) a = (a >>> 1) ^ (a & 1 ? 0xedb88320 : 0);
  return a >>> 0;
});
function crc32(buf) {
  let x = 0xffffffff;
  for (let i = 0; i < buf.length; i++) x = (x >>> 8) ^ lut[(x ^ buf[i]) & 255];
  return (x ^ 0xffffffff) >>> 0;
}
function header(n) {
  const bytes = new Uint8Array(n),
    view = new DataView(bytes.buffer);
  return { bytes, u16: (i, v) => view.setUint16(i, v, true), u32: (i, v) => view.setUint32(i, v, true) };
}
function npy(input, shape, dtype = "|u1") {
  const name = shape.length === 1 ? shape[0] + "," : shape.join(", ");
  const dict = `{'descr': '${dtype}', 'fortran_order': False, 'shape': (${name}), }`;
  const pad = 64 - ((dict.length + 11) % 64);
  const text = enc.encode(dict + " ".repeat(pad) + "\n");
  const buf = new Uint8Array(10 + text.length + input.byteLength);
  buf.set([147, 78, 85, 77, 80, 89, 1, 0, text.length & 255, text.length >> 8]);
  buf.set(text, 10);
  buf.set(new Uint8Array(input.buffer, input.byteOffset, input.byteLength), 10 + text.length);
  return buf;
}
export function zip(entries, suffix = ".npy") {
  const parts = [],
    index = [];
  let offset = 0,
    central = 0;
  for (const [name, buf] of Object.entries(entries)) {
    const n = enc.encode(name + suffix),
      crc = crc32(buf);
    const local = header(30);
    local.u32(0, 0x04034b50);
    local.u16(4, 20);
    local.u16(12, 0x21);
    local.u32(14, crc);
    local.u32(18, buf.length);
    local.u32(22, buf.length);
    local.u16(26, n.length);
    const dir = header(46);
    dir.u32(0, 0x02014b50);
    dir.u16(4, 20);
    dir.u16(6, 20);
    dir.u16(14, 0x21);
    dir.u32(16, crc);
    dir.u32(20, buf.length);
    dir.u32(24, buf.length);
    dir.u16(28, n.length);
    dir.u32(42, offset);
    parts.push(local.bytes, n, buf);
    index.push(dir.bytes, n);
    offset += 30 + n.length + buf.length;
    central += 46 + n.length;
  }
  const end = header(22);
  end.u32(0, 0x06054b50);
  end.u16(8, index.length / 2);
  end.u16(10, index.length / 2);
  end.u32(12, central);
  end.u32(16, offset);
  return new Blob([...parts, ...index, end.bytes], { type: "application/octet-stream" });
}
export function downloadPair(s, all) {
  const { ex, a, b, method, k, info } = s;
  const [, , w, h] = ex.box,
    span = w * h;
  const first = all ? 0 : k,
    depth = all ? 31 : 1,
    size = depth * span;
  const images = new Uint8Array(size * 2),
    support = new Uint8Array(size);
  images.set(a.values.subarray(first * span, first * span + size));
  images.set(b.values.subarray(first * span, first * span + size), size);
  for (let i = 0; i < size; i++)
    support[i] = Number(images[i] > 0 && !!a.present[i % span]) + 2 * Number(images[i + size] > 0);
  const layers = Uint8Array.from({ length: depth }, (_, i) => i + first);
  const metadata = {
    format: "scanpair-viewer-1",
    sample: "PHerc1447",
    segment: ex.segment,
    window: ex.id,
    volumes: info.volumes,
    energy_keV: [116, 99],
    pitch_um: info.pitch,
    method,
    box_xywh: ex.box,
    axes: "channel (A, B), layer, y, x",
    layers: [...layers],
    signed_normal_um: [...layers].map((t) => (15 - t) * 8.64),
    support: ["neither", "A only", "B only", "both"],
    present: "A source object present, YX",
    guarded:
      ex.id === "edge"
        ? "Not scored. No analysis mask."
        : "All four methods, all depths, 14-pixel interior guard, YX",
    geometry: "Full trace grids, rows × columns × XYZ. Level-zero voxel centres. Invalid = (-1,-1,-1).",
    normal: "Column tangent cross row tangent",
    grid_nodes_per_pixel: ex.scale,
    source: ex.source,
    trace: ex.trace,
    native: info.native,
    license: info.license,
    credit: ex.credit,
    changes: "Cropped A, transferred vertices and sampled native B. Noncommercial use with attribution.",
    caution: "A supported sample is not proof of physical sheet identity or ink.",
  };
  const bytes = enc.encode(JSON.stringify(metadata, null, 2));
  const entries = {
    images: npy(images, [2, depth, h, w]),
    support: npy(support, [depth, h, w]),
    present: npy(a.present, [h, w], "|b1"),
    layers: npy(layers, [depth]),
    source_xyz: npy(a.xyz, [...ex.shape, 3], "<f4"),
    target_xyz: npy(b.xyz, [...ex.shape, 3], "<f4"),
    metadata: npy(bytes, [bytes.length]),
  };
  if (ex.id !== "edge") entries.guarded = npy(a.guarded, [h, w], "|b1");
  const url = URL.createObjectURL(zip(entries));
  const link = document.createElement("a");
  link.href = url;
  link.download = `PHerc1447-${ex.id}-${method}-${all ? "0-30" : "k" + k}.npz`;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}
