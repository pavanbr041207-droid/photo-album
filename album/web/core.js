/* Pure geometry shared by the editor. Must match album/layouts.py exactly (tests compare them). */
(function (root) {
  const C = {};

  // Photo placement inside a frame, all mm. Same as layouts.crop_geometry.
  C.cropGeometry = function (pw, ph, iw, ih, cx, cy, zoom) {
    const s = Math.max(iw / pw, ih / ph) * zoom, W = pw * s, H = ph * s;
    let left = iw / 2 - cx * W, top = ih / 2 - cy * H;
    left = W >= iw ? Math.min(0, Math.max(iw - W, left)) : (iw - W) / 2;
    top = H >= ih ? Math.min(0, Math.max(ih - H, top)) : (ih - H) / 2;
    return { left, top, W, H, s };
  };

  // Face-aware crop centre for a photo of aspect pa in a frame of aspect sa. Same as layouts._focus_window.
  C.focusCenter = function (faces, pa, sa) {
    let fcx = 0.5, fcy = 0.42;
    if (faces && faces.length) {
      const x1 = Math.min(...faces.map(f => f[0])), y1 = Math.min(...faces.map(f => f[1]));
      const x2 = Math.max(...faces.map(f => f[2])), y2 = Math.max(...faces.map(f => f[3]));
      fcx = (x1 + x2) / 2; fcy = (y1 + y2) / 2;
    }
    let cx = 0.5, cy = 0.5;
    if (pa > sa + 1e-6) { const vw = sa / pa, x0 = Math.min(Math.max(fcx - vw / 2, 0), 1 - vw); cx = x0 + vw / 2; }
    else if (pa < sa - 1e-6) { const vh = pa / sa, y0 = Math.min(Math.max(fcy - vh / 2, 0), 1 - vh); cy = y0 + vh / 2; }
    return { cx, cy };
  };

  C.innerFromBox = (b, mat, extra) => [b[0] + mat, b[1] + mat, b[2] - 2 * mat, b[3] - 2 * mat - extra];

  // Smallest zoom that still shows the whole photo (frame letterboxed).
  C.zoomFit = (pw, ph, iw, ih) => Math.min(iw / pw, ih / ph) / Math.max(iw / pw, ih / ph);

  // Feasible crop-centre range so the photo keeps covering the frame.
  C.cropRange = function (pw, ph, iw, ih, zoom) {
    const g = C.cropGeometry(pw, ph, iw, ih, 0.5, 0.5, zoom);
    const rx = g.W > iw ? [iw / 2 / g.W, 1 - iw / 2 / g.W] : [0.5, 0.5];
    const ry = g.H > ih ? [ih / 2 / g.H, 1 - ih / 2 / g.H] : [0.5, 0.5];
    return { rx, ry };
  };

  // Resize a (possibly rotated) box by dragging a corner. The opposite corner stays fixed on the page.
  C.resizeBox = function (box, handle, dx, dy, rotDeg, o) {
    const [bx, by, bw, bh] = box, r = rotDeg * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
    const ldx = dx * c + dy * s, ldy = -dx * s + dy * c;
    const sx = handle.includes('e') ? 1 : -1, sy = handle.includes('s') ? 1 : -1;
    let w = bw + sx * ldx, h = bh + sy * ldy;
    if (o.lockAspect) { const k = Math.max(w / bw, h / bh); w = bw * k; h = bh * k; }
    w = Math.max(o.min, w); h = Math.max(o.min, h);
    const cx0 = bx + bw / 2, cy0 = by + bh / 2;
    const ox = -sx * bw / 2, oy = -sy * bh / 2;
    const oppx = cx0 + ox * c - oy * s, oppy = cy0 + ox * s + oy * c;
    const nx = -sx * w / 2, ny = -sy * h / 2;
    const ncx = oppx - (nx * c - ny * s), ncy = oppy - (nx * s + ny * c);
    return [ncx - w / 2, ncy - h / 2, w, h];
  };

  // Snap a set of 1-D edge positions to targets; returns the shift to apply (0 if none close).
  C.snapShift = function (edges, targets, thr) {
    let best = null;
    for (const e of edges) for (const t of targets) {
      const d = t - e;
      if (Math.abs(d) <= thr && (best === null || Math.abs(d) < Math.abs(best))) best = d;
    }
    return best === null ? 0 : best;
  };

  // Usable photo area, mirrors fillplan.content_rect (mm).
  C.contentRect = function (W, H, t, ms) {
    const base = t.margin_k * Math.min(W, H) * 0.72 * ms;
    const floor = ({ film: 17, minimal: 15, polaroid: 14 })[t.style] || 12.5;
    const m = Math.max(base, floor * Math.min(1, Math.max(0.5, ms)));
    const top = m + (t.pn_style === 'corner' ? 4 : 0), bottom = m + (t.pn_style === 'corner' ? 0 : 9.5);
    return { x: m, y: top, w: W - 2 * m, h: H - top - bottom };
  };

  C.normDeg = d => { d = ((d + 180) % 360 + 360) % 360 - 180; return d === -180 ? 180 : d; };
  C.clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  C.starsOf = p => p.stars_user || p.stars || 0;

  if (typeof module !== 'undefined' && module.exports) module.exports = C; else root.Core = C;
})(typeof self !== 'undefined' ? self : this);
