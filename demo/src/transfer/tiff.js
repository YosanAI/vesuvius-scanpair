// Single-sample TIFF and BigTIFF for local geometry. Pixels stay in the tab.
const MAX_GRID = 2_000_000,
  MAX_MASK = 64_000_000;
function check(ok, why = "Invalid or unsupported TIFF layout.") {
  if (!ok) throw Error(why);
}

export async function expand(bytes, codec, size) {
  if (!globalThis.DecompressionStream)
    throw Error("Your browser needs gzip support.");
  const reader = new Blob([bytes])
    .stream()
    .pipeThrough(new DecompressionStream(codec))
    .getReader();
  const output = new Uint8Array(size);
  let count = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    if (count + value.length > size) {
      await reader.cancel();
      throw Error("Expanded data exceeds its declared size.");
    }
    output.set(value, count);
    count += value.length;
  }
  check(count === size, "Data shorter than expected.");
  return output;
}

// TIFF uses most-significant-bit-first LZW with the early code-width change.
function lzw(input, expected) {
  let n = 0,
    next = 258,
    width = 9,
    bits = 0,
    buffer = 0,
    at = 0,
    prev = -1,
    leading = 0;
  const output = new Uint8Array(expected),
    before = new Uint16Array(4096),
    last = new Uint8Array(4096),
    stack = new Uint8Array(4097);
  for (;;) {
    while (bits < width) {
      check(at < input.length, "Truncated LZW.");
      buffer = (buffer << 8) | input[at++];
      bits += 8;
    }
    const code = (buffer >>> (bits - width)) & ((1 << width) - 1);
    bits -= width;
    if (code === 256) {
      next = 258;
      width = 9;
      prev = -1;
      continue;
    }
    if (code === 257) break;
    check(code <= next && !(prev < 0 && code >= 256), "Bad LZW stream.");
    let c = code,
      j = 0;
    if (c === next) {
      stack[j++] = leading;
      c = prev;
    }
    while (c >= 258) {
      check(c < next && j < 4096);
      stack[j++] = last[c];
      c = before[c];
    }
    check(c < 256 && n + j < expected);
    output[n++] = leading = c;
    while (j) output[n++] = stack[--j];
    if (prev >= 0 && next < 4096) {
      before[next] = prev;
      last[next] = leading;
      next++;
      if (width < 12 && next === (1 << width) - 1) width++;
    }
    prev = code;
  }
  check(n === expected, "Incomplete LZW block.");
  return output;
}

function unshuffle(buf, pixelsPerRow, little) {
  // Floating point predictor 3. Undo horizontal byte differences, then interleave.
  const n = pixelsPerRow * 4,
    t = new Uint8Array(n);
  for (let i = 0; i < buf.length; i += n) {
    t[0] = buf[i];
    for (let j = 1; j < n; j++) t[j] = t[j - 1] + buf[i + j];
    for (let j = 0; j < pixelsPerRow; j++)
      for (let b = 0; b < 4; b++)
        buf[i + 4 * j + (little ? 3 - b : b)] = t[b * pixelsPerRow + j];
  }
}

export async function decodeTIFF(buf, mask = false) {
  check(buf.byteLength >= 10);
  const view = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const little = buf[0] === 73;
  check(
    (little || buf[0] === 77) && buf[0] === buf[1],
    "Expected TIFF byte order.",
  );
  const short = (i) => view.getUint16(i, little),
    long = (i) => view.getUint32(i, little);
  const big = short(2) === 43;
  check(
    big ? short(4) === 8 && short(6) === 0 : short(2) === 42,
    "Unsupported TIFF version.",
  );
  const wide = (i) => {
    const x = Number(view.getBigUint64(i, little));
    check(Number.isSafeInteger(x));
    return x;
  };
  const ptr = big ? wide : long,
    countBytes = big ? 8 : 2,
    slot = big ? 8 : 4,
    stride = big ? 20 : 12;
  const ifd = ptr(big ? 8 : 4),
    n = (big ? wide : short)(ifd);
  check(
    n > 0 && n <= 1024 && ptr(ifd + countBytes + stride * n) === 0,
    "Each file needs one 2D image.",
  );
  const fields = new Map();
  for (let j = 0; j < n; j++) {
    const entry = ifd + countBytes + j * stride;
    const key = short(entry);
    check(!fields.has(key), "Duplicate TIFF field.");
    fields.set(key, entry);
  }
  function values(tag) {
    const i = fields.get(tag);
    check(i);
    const type = short(i + 2),
      count = ptr(i + 4);
    check(
      (type === 3 || type === 4 || (big && type === 16)) &&
        count > 0 &&
        count <= 262144,
    );
    const size = type === 3 ? 2 : type === 4 ? 4 : 8,
      pos = i + 4 + slot,
      offset = count * size <= slot ? pos : ptr(pos);
    check(offset + size * count <= buf.length);
    return Array.from({ length: count }, (_, j) =>
      (size === 2 ? short : size === 4 ? long : wide)(offset + j * size),
    );
  }
  function value(tag, fallback) {
    if (!fields.has(tag)) return fallback;
    const v = values(tag);
    check(v.length === 1);
    return v[0];
  }
  const cols = value(256),
    rows = value(257),
    bits = value(258),
    format = value(339, 1);
  check(
    rows && cols && cols * rows <= (mask ? MAX_MASK : MAX_GRID),
    "Use the CLI for grids above 2 million vertices or masks above 64 million samples.",
  );
  check(
    value(274, 1) === 1 &&
      value(277, 1) === 1 &&
      value(262, 1) === 1 &&
      value(32997, 1) === 1 &&
      value(32998, 1) === 1,
    "Expected top-left, single-channel grayscale TIFFs.",
  );
  check(
    mask
      ? [1, 2].includes(format) && [8, 16, 32].includes(bits)
      : format === 3 && bits === 32,
    mask
      ? "Mask needs an 8, 16 or 32-bit integer plane."
      : "Expected float32 X, Y and Z.",
  );
  const tiled = fields.has(324);
  const starts = values(tiled ? 324 : 273),
    sizes = values(tiled ? 325 : 279);
  const tw = tiled ? value(322) : cols,
    th = tiled ? value(323) : Math.min(rows, value(278, rows));
  const compression = value(259, 1),
    predictor = value(317, 1);
  check(
    [1, 5, 8, 32946].includes(compression),
    "Unsupported compression. Try the Python CLI.",
  );
  check(
    predictor === 1 || (predictor === 3 && !mask) || (predictor === 2 && mask),
    "Unsupported TIFF predictor. Try the Python CLI.",
  );
  check(tw > 0 && th > 0 && tw * th <= (mask ? MAX_MASK : MAX_GRID * 2));
  const across = Math.ceil(cols / tw),
    down = Math.ceil(rows / th);
  check(starts.length === sizes.length && sizes.length === across * down);
  const result = mask
    ? new Uint8Array(rows * cols)
    : new Float32Array(rows * cols);
  const bytes = bits / 8;
  for (let t = 0; t < starts.length; t++) {
    const x = (t % across) * tw,
      y = Math.floor(t / across) * th;
    const w = Math.min(cols - x, tw),
      h = Math.min(rows - y, th);
    const need = tw * (tiled ? th : h) * bytes;
    const start = starts[t];
    check(sizes[t] > 0 && start + sizes[t] <= buf.byteLength);
    const segment = buf.subarray(start, start + sizes[t]);
    let data;
    if (compression === 1) data = segment.slice();
    else if (compression === 5) data = lzw(segment, need);
    else data = await expand(segment, "deflate", need);
    check(data.length === need, "Strip or tile length mismatch.");
    if (predictor === 3) unshuffle(data, tw, little);
    const v = new DataView(data.buffer, data.byteOffset, data.byteLength);
    for (let r = 0; r < h; r++) {
      let previous = 0;
      for (let c = 0; c < w; c++) {
        const i = (r * tw + c) * bytes,
          k = (y + r) * cols + x + c;
        if (!mask) result[k] = v.getFloat32(i, little);
        else {
          let a =
            bits === 8
              ? v.getUint8(i)
              : bits === 16
                ? v.getUint16(i, little)
                : v.getUint32(i, little);
          if (predictor === 2) {
            a = (previous + a) % 2 ** bits;
            previous = a;
          }
          result[k] = bits === 8 ? a : Number(a !== 0);
        }
      }
    }
  }
  return { rows, cols, data: result };
}

export function encodeTIFF(data, rows, cols) {
  const fp = data instanceof Float32Array;
  check((fp || data instanceof Uint8Array) && rows * cols === data.length);
  const n = 11,
    first = 8 + 2 + 12 * n + 4;
  const raw = new Uint8Array(first + data.byteLength),
    v = new DataView(raw.buffer);
  const u16 = (i, a) => v.setUint16(i, a, true),
    u32 = (i, a) => v.setUint32(i, a, true);
  u16(0, 0x4949);
  u16(2, 42);
  u32(4, 8);
  u16(8, n);
  let at = 10;
  function tag(id, type, value) {
    u16(at, id);
    u16(at + 2, type);
    u32(at + 4, 1);
    (type === 3 ? u16 : u32)(at + 8, value);
    at += 12;
  }
  tag(256, 4, cols);
  tag(257, 4, rows);
  tag(258, 3, fp ? 32 : 8);
  tag(259, 3, 1);
  tag(262, 3, 1);
  tag(273, 4, first);
  tag(274, 3, 1);
  tag(277, 3, 1);
  tag(278, 4, rows);
  tag(279, 4, data.byteLength);
  tag(339, 3, fp ? 3 : 1);
  if (fp)
    for (let i = 0; i < data.length; i++)
      v.setFloat32(first + 4 * i, data[i], true);
  else raw.set(data, first);
  return raw;
}
