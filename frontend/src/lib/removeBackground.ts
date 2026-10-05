/**
 * Background removal for logos, stamps and signatures, done in the browser on the (already shrunk) image.
 *
 * - "logo": the background is the plain colour around the edges. Only background *connected to the edge*
 *   is removed (a flood fill), so white lettering inside a logo stays white.
 * - "stamp" (stamps and signatures, usually a phone photo of paper): the paper colour is estimated locally,
 *   so shadows and uneven light are handled, and everything close to it becomes transparent while the ink
 *   keeps its colour.
 *
 * Edges are softened (partial transparency) and their colour is "unmixed" from the background, so there's no
 * white fringe on a coloured invoice header. Images that already have transparency are left alone.
 */

export type CleanMode = "logo" | "stamp";

type RGB = [number, number, number];

const dist = (d: Uint8ClampedArray, i: number, c: RGB) =>
  Math.hypot(d[i] - c[0], d[i + 1] - c[1], d[i + 2] - c[2]);

const smoothstep = (lo: number, hi: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - lo) / (hi - lo)));
  return t * t * (3 - 2 * t);
};

/** Set pixel i to alpha `a` (0..1), removing the background's contribution from its colour. */
function setAlpha(d: Uint8ClampedArray, i: number, a: number, bg: RGB) {
  if (a <= 0.02) {
    d[i + 3] = 0;
    return;
  }
  if (a < 1) {
    for (let k = 0; k < 3; k++) d[i + k] = Math.min(255, Math.max(0, (d[i + k] - (1 - a) * bg[k]) / a));
  }
  d[i + 3] = Math.round(a * d[i + 3]);
}

function alreadyTransparent(img: ImageData) {
  const { data, width, height } = img;
  let clear = 0;
  for (let i = 3; i < data.length; i += 4) if (data[i] < 250) clear++;
  return clear > width * height * 0.02;
}

function borderPixels(img: ImageData): number[] {
  const { width: w, height: h } = img;
  const out: number[] = [];
  for (let x = 0; x < w; x++) out.push(x, (h - 1) * w + x);
  for (let y = 1; y < h - 1; y++) out.push(y * w, y * w + w - 1);
  return out;
}

function median(values: number[]) {
  const s = [...values].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

function cleanLogo(img: ImageData): boolean {
  const { data, width: w, height: h } = img;
  const border = borderPixels(img);
  const bg: RGB = [0, 1, 2].map((k) => median(border.map((p) => data[p * 4 + k]))) as RGB;
  // A busy edge means a photo or a full-bleed design: there's no plain background to remove.
  const plain = border.filter((p) => dist(data, p * 4, bg) < 40).length / border.length;
  if (plain < 0.6) return false;

  const SOLID = 22; // this close to the background: fully transparent
  const EDGE = 70; // up to this: part of the soft edge
  const seen = new Uint8Array(w * h);
  const queue: number[] = [];
  for (const p of border) {
    if (!seen[p] && dist(data, p * 4, bg) <= EDGE) {
      seen[p] = 1;
      queue.push(p);
    }
  }
  let removed = 0;
  for (let q = 0; q < queue.length; q++) {
    const p = queue[q];
    const d = dist(data, p * 4, bg);
    setAlpha(data, p * 4, smoothstep(SOLID, EDGE, d), bg);
    removed++;
    // Only spread through clear background, so the fill doesn't leak into the logo across a soft edge.
    if (d > SOLID * 1.6) continue;
    const x = p % w;
    const next = [x > 0 ? p - 1 : -1, x < w - 1 ? p + 1 : -1, p - w, p + w];
    for (const n of next) {
      if (n >= 0 && n < w * h && !seen[n] && dist(data, n * 4, bg) <= EDGE) {
        seen[n] = 1;
        queue.push(n);
      }
    }
  }
  return removed > 0;
}

function cleanStamp(img: ImageData): boolean {
  const { data, width: w, height: h } = img;
  const lum = (i: number) => 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
  // 1. Paper colour per block: the average of the brightest pixels (paper is lighter than ink).
  const B = Math.max(8, Math.round(Math.max(w, h) / 24));
  const bw = Math.ceil(w / B);
  const bh = Math.ceil(h / B);
  const paper: { c: RGB; l: number }[] = [];
  for (let by = 0; by < bh; by++) {
    for (let bx = 0; bx < bw; bx++) {
      const px: number[] = [];
      for (let y = by * B; y < Math.min(h, (by + 1) * B); y++) for (let x = bx * B; x < Math.min(w, (bx + 1) * B); x++) px.push((y * w + x) * 4);
      px.sort((a, b) => lum(b) - lum(a));
      const top = px.slice(0, Math.max(1, Math.ceil(px.length * 0.3)));
      const c = [0, 1, 2].map((k) => top.reduce((s, i) => s + data[i + k], 0) / top.length) as RGB;
      paper.push({ c, l: 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2] });
    }
  }
  // 2. A block that's mostly ink has no paper to sample: take the brightest neighbour instead.
  const grown = paper.map((_, idx) => {
    const bx = idx % bw;
    const by = Math.floor(idx / bw);
    let best = paper[idx];
    for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
      const nx = bx + dx;
      const ny = by + dy;
      if (nx >= 0 && ny >= 0 && nx < bw && ny < bh && paper[ny * bw + nx].l > best.l) best = paper[ny * bw + nx];
    }
    return best.c;
  });
  const overall = grown.reduce((s, c) => s + (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]), 0) / grown.length;
  if (overall < 110) return false; // dark background: not a stamp or signature on paper

  // 3. Each pixel: compare with the paper colour around it (bilinear between block centres).
  const at = (x: number, y: number): RGB => {
    const fx = Math.min(bw - 1, Math.max(0, x / B - 0.5));
    const fy = Math.min(bh - 1, Math.max(0, y / B - 0.5));
    const x0 = Math.floor(fx), y0 = Math.floor(fy);
    const x1 = Math.min(bw - 1, x0 + 1), y1 = Math.min(bh - 1, y0 + 1);
    const tx = fx - x0, ty = fy - y0;
    const c00 = grown[y0 * bw + x0], c10 = grown[y0 * bw + x1], c01 = grown[y1 * bw + x0], c11 = grown[y1 * bw + x1];
    return [0, 1, 2].map((k) => (c00[k] * (1 - tx) + c10[k] * tx) * (1 - ty) + (c01[k] * (1 - tx) + c11[k] * tx) * ty) as RGB;
  };
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      const bg = at(x, y);
      setAlpha(data, i, smoothstep(30, 95, dist(data, i, bg)), bg);
    }
  }
  return true;
}

/** Remove the background in place. Returns false when the image was left as it was. */
export function removeBackground(img: ImageData, mode: CleanMode): boolean {
  if (img.width < 4 || img.height < 4 || alreadyTransparent(img)) return false;
  return mode === "logo" ? cleanLogo(img) : cleanStamp(img);
}

/** Trim fully transparent margins, so the logo or stamp sits tight in its box on the invoice. */
export function trimTransparent(canvas: HTMLCanvasElement): HTMLCanvasElement {
  const ctx = canvas.getContext("2d")!;
  const { width: w, height: h } = canvas;
  const d = ctx.getImageData(0, 0, w, h).data;
  let top = h, left = w, right = -1, bottom = -1;
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    if (d[(y * w + x) * 4 + 3] > 8) {
      if (x < left) left = x;
      if (x > right) right = x;
      if (y < top) top = y;
      if (y > bottom) bottom = y;
    }
  }
  if (right < 0) return canvas;
  const pad = 2;
  left = Math.max(0, left - pad); top = Math.max(0, top - pad);
  right = Math.min(w - 1, right + pad); bottom = Math.min(h - 1, bottom + pad);
  const out = document.createElement("canvas");
  out.width = right - left + 1;
  out.height = bottom - top + 1;
  out.getContext("2d")!.drawImage(canvas, left, top, out.width, out.height, 0, 0, out.width, out.height);
  return out;
}
