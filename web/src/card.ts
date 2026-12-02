export type Pt = { x: number; y: number };

export const CARD_RATIO = 1.586; // ISO/IEC 7810 ID-1 (85.6 x 53.98 mm)

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */

const dist = (a: Pt, b: Pt) => Math.hypot(a.x - b.x, a.y - b.y);

function median(arr: number[]) {
  const s = [...arr].sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)] ?? 0;
}

function otsu(values: Float32Array, maxVal: number) {
  const bins = 256;
  const hist = new Float64Array(bins);
  for (let i = 0; i < values.length; i++) {
    const b = Math.min(bins - 1, Math.max(0, Math.floor((values[i] / maxVal) * (bins - 1))));
    hist[b]++;
  }
  const total = values.length;
  let sum = 0;
  for (let i = 0; i < bins; i++) sum += i * hist[i];
  let sumB = 0,
    wB = 0,
    best = -1,
    thr = 0;
  for (let i = 0; i < bins; i++) {
    wB += hist[i];
    if (!wB) continue;
    const wF = total - wB;
    if (!wF) break;
    sumB += i * hist[i];
    const mB = sumB / wB;
    const mF = (sum - sumB) / wF;
    const between = wB * wF * (mB - mF) * (mB - mF);
    if (between > best) {
      best = between;
      thr = i;
    }
  }
  return (thr / (bins - 1)) * maxVal;
}

/** separable box window sum, `outside` is the value used beyond borders */
function windowSum(src: Uint8Array | Float32Array, w: number, h: number, r: number, outside: number) {
  const tmp = new Float32Array(w * h);
  const out = new Float32Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let k = -r; k <= r; k++) {
        const xx = x + k;
        s += xx < 0 || xx >= w ? outside : src[y * w + xx];
      }
      tmp[y * w + x] = s;
    }
  }
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      let s = 0;
      for (let k = -r; k <= r; k++) {
        const yy = y + k;
        s += yy < 0 || yy >= h ? outside * (2 * r + 1) : tmp[yy * w + x];
      }
      out[y * w + x] = s;
    }
  }
  return out;
}

function convexHull(points: Pt[]): Pt[] {
  const pts = [...points].sort((a, b) => a.x - b.x || a.y - b.y);
  if (pts.length < 3) return pts;
  const cross = (o: Pt, a: Pt, b: Pt) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
  const lower: Pt[] = [];
  for (const p of pts) {
    while (lower.length >= 2 && cross(lower[lower.length - 2], lower[lower.length - 1], p) <= 0) lower.pop();
    lower.push(p);
  }
  const upper: Pt[] = [];
  for (let i = pts.length - 1; i >= 0; i--) {
    const p = pts[i];
    while (upper.length >= 2 && cross(upper[upper.length - 2], upper[upper.length - 1], p) <= 0) upper.pop();
    upper.push(p);
  }
  lower.pop();
  upper.pop();
  return lower.concat(upper);
}

function maxAreaQuad(hull: Pt[]): Pt[] {
  let P = hull;
  if (P.length > 110) {
    const step = P.length / 110;
    P = Array.from({ length: 110 }, (_, i) => hull[Math.floor(i * step)]);
  }
  const n = P.length;
  if (n <= 4) return P.slice(0, 4);
  let best = -1;
  let bi: number[] = [0, 1, 2, 3];
  for (let i = 0; i < n - 3; i++) {
    for (let j = i + 1; j < n - 2; j++) {
      for (let k = j + 1; k < n - 1; k++) {
        for (let l = k + 1; l < n; l++) {
          const a = P[i],
            b = P[j],
            c = P[k],
            d = P[l];
          const area = Math.abs(
            a.x * b.y - b.x * a.y + (b.x * c.y - c.x * b.y) + (c.x * d.y - d.x * c.y) + (d.x * a.y - a.x * d.y)
          );
          if (area > best) {
            best = area;
            bi = [i, j, k, l];
          }
        }
      }
    }
  }
  return bi.map((i) => P[i]);
}

function fitLine(pts: Pt[]) {
  const n = pts.length;
  let mx = 0,
    my = 0;
  for (const p of pts) {
    mx += p.x;
    my += p.y;
  }
  mx /= n;
  my /= n;
  let sxx = 0,
    syy = 0,
    sxy = 0;
  for (const p of pts) {
    const dx = p.x - mx,
      dy = p.y - my;
    sxx += dx * dx;
    syy += dy * dy;
    sxy += dx * dy;
  }
  const ang = 0.5 * Math.atan2(2 * sxy, sxx - syy);
  return { p: { x: mx, y: my }, d: { x: Math.cos(ang), y: Math.sin(ang) } };
}

type Line = ReturnType<typeof fitLine>;

function intersect(l1: Line, l2: Line): Pt | null {
  const cr = l1.d.x * l2.d.y - l1.d.y * l2.d.x;
  if (Math.abs(cr) < 1e-6) return null;
  const t = ((l2.p.x - l1.p.x) * l2.d.y - (l2.p.y - l1.p.y) * l2.d.x) / cr;
  return { x: l1.p.x + t * l1.d.x, y: l1.p.y + t * l1.d.y };
}

/** order points clockwise on screen starting from the top-left-most one */
export function orderQuad(q: Pt[]): Pt[] {
  const cx = q.reduce((s, p) => s + p.x, 0) / q.length;
  const cy = q.reduce((s, p) => s + p.y, 0) / q.length;
  const sorted = [...q].sort((a, b) => Math.atan2(a.y - cy, a.x - cx) - Math.atan2(b.y - cy, b.x - cx));
  let start = 0;
  let m = Infinity;
  sorted.forEach((p, i) => {
    if (p.x + p.y < m) {
      m = p.x + p.y;
      start = i;
    }
  });
  return [0, 1, 2, 3].map((i) => sorted[(start + i) % 4]);
}

/* ------------------------------------------------------------------ */
/* Card detection                                                      */
/* ------------------------------------------------------------------ */

export function detectCard(source: HTMLCanvasElement): Pt[] | null {
  const sw = source.width,
    sh = source.height;
  const scale = Math.min(1, 520 / Math.max(sw, sh));
  const w = Math.max(8, Math.round(sw * scale));
  const h = Math.max(8, Math.round(sh * scale));
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(source, 0, 0, w, h);
  const d = ctx.getImageData(0, 0, w, h).data;

  // background colour = median of the border ring
  const ring = Math.max(2, Math.round(0.03 * Math.min(w, h)));
  const rs: number[] = [],
    gs: number[] = [],
    bs: number[] = [];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      if (x < ring || y < ring || x >= w - ring || y >= h - ring) {
        const i = (y * w + x) * 4;
        rs.push(d[i]);
        gs.push(d[i + 1]);
        bs.push(d[i + 2]);
      }
    }
  }
  const bg = [median(rs), median(gs), median(bs)];

  let f: Float32Array = new Float32Array(w * h);
  for (let i = 0; i < w * h; i++) {
    const dr = d[i * 4] - bg[0],
      dg = d[i * 4 + 1] - bg[1],
      db = d[i * 4 + 2] - bg[2];
    f[i] = Math.sqrt(dr * dr + dg * dg + db * db);
  }
  // smooth to suppress texture
  const sm = windowSum(f, w, h, 2, 0);
  for (let i = 0; i < f.length; i++) f[i] = sm[i] / 25;

  const thr = otsu(f, 442);
  let mask = new Uint8Array(w * h);
  for (let i = 0; i < mask.length; i++) mask[i] = f[i] > thr ? 1 : 0;

  // morphological opening (erode then dilate) to remove thin leaks
  const r = Math.max(1, Math.round(Math.min(w, h) * 0.006));
  const full = (2 * r + 1) * (2 * r + 1);
  const er = windowSum(mask, w, h, r, 1);
  const eroded = new Uint8Array(w * h);
  for (let i = 0; i < eroded.length; i++) eroded[i] = er[i] >= full - 0.5 ? 1 : 0;
  const di = windowSum(eroded, w, h, r, 0);
  for (let i = 0; i < mask.length; i++) mask[i] = di[i] > 0.5 ? 1 : 0;

  // largest connected component
  const label = new Int32Array(w * h);
  let bestLabel = 0,
    bestSize = 0,
    cur = 0;
  const stack: number[] = [];
  for (let s = 0; s < mask.length; s++) {
    if (!mask[s] || label[s]) continue;
    cur++;
    let size = 0;
    stack.push(s);
    label[s] = cur;
    while (stack.length) {
      const p = stack.pop()!;
      size++;
      const x = p % w,
        y = (p / w) | 0;
      if (x > 0 && mask[p - 1] && !label[p - 1]) (label[p - 1] = cur), stack.push(p - 1);
      if (x < w - 1 && mask[p + 1] && !label[p + 1]) (label[p + 1] = cur), stack.push(p + 1);
      if (y > 0 && mask[p - w] && !label[p - w]) (label[p - w] = cur), stack.push(p - w);
      if (y < h - 1 && mask[p + w] && !label[p + w]) (label[p + w] = cur), stack.push(p + w);
    }
    if (size > bestSize) {
      bestSize = size;
      bestLabel = cur;
    }
  }
  if (!bestLabel || bestSize < w * h * 0.06) return null;

  // boundary points
  const pts: Pt[] = [];
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const p = y * w + x;
      if (label[p] !== bestLabel) continue;
      const edge =
        x === 0 ||
        y === 0 ||
        x === w - 1 ||
        y === h - 1 ||
        label[p - 1] !== bestLabel ||
        label[p + 1] !== bestLabel ||
        label[p - w] !== bestLabel ||
        label[p + w] !== bestLabel;
      if (edge) pts.push({ x: x + 0.5, y: y + 0.5 });
    }
  }
  const hull = convexHull(pts);
  if (hull.length < 4) return null;
  const rough = maxAreaQuad(hull);

  // densify the hull outline, then refine every side with a line fit
  const dense: Pt[] = [];
  for (let i = 0; i < hull.length; i++) {
    const a = hull[i],
      b = hull[(i + 1) % hull.length];
    const n = Math.max(1, Math.ceil(dist(a, b)));
    for (let k = 0; k < n; k++) dense.push({ x: a.x + ((b.x - a.x) * k) / n, y: a.y + ((b.y - a.y) * k) / n });
  }
  // rough quad must be ordered along the hull; maxAreaQuad keeps hull order already
  const q = rough;
  const lines: (Line | null)[] = [];
  for (let e = 0; e < 4; e++) {
    const a = q[e],
      b = q[(e + 1) % 4];
    const vx = b.x - a.x,
      vy = b.y - a.y;
    const len2 = vx * vx + vy * vy;
    const sel: Pt[] = [];
    for (const p of dense) {
      let bestD = Infinity,
        bestE = -1,
        bestT = 0;
      for (let k = 0; k < 4; k++) {
        const A = q[k],
          B = q[(k + 1) % 4];
        const ux = B.x - A.x,
          uy = B.y - A.y;
        const l2 = ux * ux + uy * uy || 1;
        const t = Math.max(0, Math.min(1, ((p.x - A.x) * ux + (p.y - A.y) * uy) / l2));
        const dd = Math.hypot(p.x - (A.x + t * ux), p.y - (A.y + t * uy));
        if (dd < bestD) {
          bestD = dd;
          bestE = k;
          bestT = t;
        }
      }
      if (bestE === e && bestT > 0.12 && bestT < 0.88) sel.push(p);
    }
    void len2;
    lines.push(sel.length >= 4 ? fitLine(sel) : null);
  }
  const diag = Math.hypot(w, h);
  const corners: Pt[] = [];
  for (let i = 0; i < 4; i++) {
    const l1 = lines[(i + 3) % 4],
      l2 = lines[i];
    let p: Pt | null = l1 && l2 ? intersect(l1, l2) : null;
    if (!p || dist(p, q[i]) > diag * 0.08) p = q[i];
    corners.push(p);
  }
  const inv = 1 / scale;
  return orderQuad(
    corners.map((p) => ({
      x: Math.min(sw, Math.max(0, p.x * inv)),
      y: Math.min(sh, Math.max(0, p.y * inv)),
    }))
  );
}

/* ------------------------------------------------------------------ */
/* Orientation / sizing                                                */
/* ------------------------------------------------------------------ */

/** rotate quad corner order by `t` clockwise quarter-turns */
export function quadForTurns(q: Pt[], t: number): Pt[] {
  const k = ((t % 4) + 4) % 4;
  return [0, 1, 2, 3].map((i) => q[(i - k + 4) % 4]);
}

export function measure(q: Pt[]) {
  return {
    w: (dist(q[0], q[1]) + dist(q[3], q[2])) / 2,
    h: (dist(q[0], q[3]) + dist(q[1], q[2])) / 2,
  };
}

export function outputSize(q: Pt[], scale: number, snap: boolean) {
  let { w, h } = measure(q);
  if (snap) {
    const landscape = w >= h;
    const ratio = landscape ? w / h : h / w;
    if (ratio > 1.3 && ratio < 1.9) {
      const long = Math.sqrt(w * h * CARD_RATIO);
      const short = long / CARD_RATIO;
      w = landscape ? long : short;
      h = landscape ? short : long;
    }
  }
  return { W: Math.max(16, Math.round(w * scale)), H: Math.max(16, Math.round(h * scale)) };
}

/* ------------------------------------------------------------------ */
/* Perspective warp with bicubic sampling                              */
/* ------------------------------------------------------------------ */

function solveHomography(dst: Pt[], src: Pt[]): number[] {
  // maps dst -> src
  const A: number[][] = [];
  for (let i = 0; i < 4; i++) {
    const { x: u, y: v } = dst[i];
    const { x, y } = src[i];
    A.push([u, v, 1, 0, 0, 0, -u * x, -v * x, x]);
    A.push([0, 0, 0, u, v, 1, -u * y, -v * y, y]);
  }
  const n = 8;
  for (let c = 0; c < n; c++) {
    let piv = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(A[r][c]) > Math.abs(A[piv][c])) piv = r;
    [A[c], A[piv]] = [A[piv], A[c]];
    const pv = A[c][c] || 1e-12;
    for (let k = c; k <= n; k++) A[c][k] /= pv;
    for (let r = 0; r < n; r++) {
      if (r === c) continue;
      const fct = A[r][c];
      if (!fct) continue;
      for (let k = c; k <= n; k++) A[r][k] -= fct * A[c][k];
    }
  }
  return A.map((row) => row[n]);
}

function cubicW(t: number) {
  const a = -0.5;
  t = Math.abs(t);
  if (t <= 1) return (a + 2) * t * t * t - (a + 3) * t * t + 1;
  if (t < 2) return a * t * t * t - 5 * a * t * t + 8 * a * t - 4 * a;
  return 0;
}

export function warpCard(src: ImageData, quad: Pt[], W: number, H: number, inset = 0): ImageData {
  const dstCorners: Pt[] = [
    { x: -inset, y: -inset },
    { x: W + inset, y: -inset },
    { x: W + inset, y: H + inset },
    { x: -inset, y: H + inset },
  ];
  const hm = solveHomography(dstCorners, quad);
  const out = new ImageData(W, H);
  const o = out.data;
  const s = src.data;
  const sw = src.width,
    sh = src.height;
  const wx = new Float32Array(4),
    wy = new Float32Array(4);
  const xi = new Int32Array(4),
    yi = new Int32Array(4);

  for (let y = 0; y < H; y++) {
    const v = y + 0.5;
    for (let x = 0; x < W; x++) {
      const u = x + 0.5;
      const den = hm[6] * u + hm[7] * v + 1;
      const sx = (hm[0] * u + hm[1] * v + hm[2]) / den - 0.5;
      const sy = (hm[3] * u + hm[4] * v + hm[5]) / den - 0.5;
      const ix = Math.floor(sx),
        iy = Math.floor(sy);
      const fx = sx - ix,
        fy = sy - iy;
      for (let k = 0; k < 4; k++) {
        wx[k] = cubicW(k - 1 - fx);
        wy[k] = cubicW(k - 1 - fy);
        xi[k] = Math.min(sw - 1, Math.max(0, ix + k - 1));
        yi[k] = Math.min(sh - 1, Math.max(0, iy + k - 1));
      }
      let r = 0,
        g = 0,
        b = 0;
      for (let j = 0; j < 4; j++) {
        const row = yi[j] * sw;
        const wyj = wy[j];
        for (let i = 0; i < 4; i++) {
          const wgt = wx[i] * wyj;
          const p = (row + xi[i]) * 4;
          r += s[p] * wgt;
          g += s[p + 1] * wgt;
          b += s[p + 2] * wgt;
        }
      }
      const q = (y * W + x) * 4;
      o[q] = r < 0 ? 0 : r > 255 ? 255 : r;
      o[q + 1] = g < 0 ? 0 : g > 255 ? 255 : g;
      o[q + 2] = b < 0 ? 0 : b > 255 ? 255 : b;
      o[q + 3] = 255;
    }
  }
  return out;
}

/* ------------------------------------------------------------------ */
/* Orientation guess: the photo (grey, dark, low-saturation block)     */
/* must sit on the left side of an upright card.                       */
/* ------------------------------------------------------------------ */

function photoScore(img: ImageData) {
  const { width: w, height: h, data } = img;
  const frac = (x0: number, x1: number, y0: number, y1: number) => {
    let hit = 0,
      tot = 0;
    for (let y = Math.floor(y0 * h); y < Math.floor(y1 * h); y++) {
      for (let x = Math.floor(x0 * w); x < Math.floor(x1 * w); x++) {
        const i = (y * w + x) * 4;
        const r = data[i],
          g = data[i + 1],
          b = data[i + 2];
        const mx = Math.max(r, g, b),
          mn = Math.min(r, g, b);
        const lum = 0.299 * r + 0.587 * g + 0.114 * b;
        tot++;
        if (mx - mn < 30 && lum < 185) hit++;
      }
    }
    return hit / Math.max(1, tot);
  };
  const left = frac(0.03, 0.27, 0.2, 0.8);
  const right = frac(0.73, 0.97, 0.2, 0.8);
  return left - right;
}

/** returns number of clockwise quarter turns (0-3) that puts the card upright */
export function guessTurns(src: ImageData, quad: Pt[]): number {
  const { w, h } = measure(quad);
  const base = w >= h ? 0 : 1;
  let bestT = base,
    bestS = -Infinity;
  for (const t of [base, base + 2]) {
    const q = quadForTurns(quad, t);
    const small = warpCard(src, q, 240, 151, 0);
    const sc = photoScore(small);
    if (sc > bestS) {
      bestS = sc;
      bestT = t;
    }
  }
  return ((bestT % 4) + 4) % 4;
}
