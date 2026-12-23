/* Album editor UI. All coordinates are mm on the trimmed page; px = mm * scale. */
(() => {
'use strict';
const TOKEN = window.ALBUM_TOKEN;
const BASE = window.ALBUM_BASE || '';
const WEB = !!window.ALBUM_WEB;
const $ = s => document.querySelector(s);
const h = (tag, attrs, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'style' && typeof v === 'object') Object.assign(e.style, v);
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
};
async function api(method, url, body) {
  const r = await fetch(BASE + url, { method, headers: { 'X-Album-Token': TOKEN, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body) });
  const j = await r.json().catch(() => ({ ok: false, error: 'bad response' }));
  if (!r.ok || j.ok === false) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}
const thumbUrl = (id, w) => `${BASE}/api/thumb/${id}?w=${w}&t=${TOKEN}`;
const thumbW = px => { const need = px * (window.devicePixelRatio || 1); return [240, 480, 960, 1600].find(w => w >= need) || 1600; };

const S = { proj: null, theme: null, cfg: null, page: 0, sel: null, mode: 'move', undo: [], redo: [], libSel: null,
  sc: 1, drag: null, frameEls: [], saveTimer: null, decoVer: '', pending: null, wheelTimer: null };
const PM = new Map();
const rebuild = () => { PM.clear(); S.proj.photos.forEach(p => PM.set(p.id, p)); };
const slotsOn = i => i < 0 ? (S.proj.cover ? [S.proj.cover] : []) : S.proj.pages[i].slots;
const curSlots = () => slotsOn(S.page);
const snap = () => JSON.stringify({ pages: S.proj.pages, cover: S.proj.cover, photos: S.proj.photos });
const clone = o => JSON.parse(JSON.stringify(o));

function toast(msg, ms = 3500) {
  const t = $('#toast'); t.textContent = msg; t.style.display = 'block';
  clearTimeout(toast.t); toast.t = setTimeout(() => t.style.display = 'none', ms);
}
const MS = { tight: .75, normal: 1, loose: 1.35 };
const marginScale = () => MS[S.proj.settings.margin || 'normal'] || 1;
function borderOf(sl) {
  const t = S.theme; let w = t.border_w, st = t.border_style || 'solid', col = t.border_color || t.gold; const o = sl.style || {};
  if (o.border === 'none') { w = 0; st = 'none'; } else if (o.border === 'thin') { w = .25; st = 'solid'; }
  else if (o.border === 'thick') { w = 1.2; st = 'solid'; } else if (o.border === 'double') { w = 1.6; st = 'double'; }
  if (o.border_color) col = o.border_color;
  return { w, st, col };
}
const savedLabel = s => { $('#save').textContent = s; };

// ---------------------------------------------------------------- state load / save
async function loadState() {
  const j = await api('GET', '/api/state');
  S.proj = j.project; S.theme = j.theme; S.cfg = j; rebuild();
  S.decoVer = encodeURIComponent(JSON.stringify(S.proj.settings.theme) + S.proj.settings.w + 'x' + S.proj.settings.h);
}
function markDirty() {
  savedLabel('Unsaved...'); clearTimeout(S.saveTimer);
  S.saveTimer = setTimeout(saveNow, 500);
}
async function saveNow() {
  try { await api('PUT', '/api/project', S.proj); savedLabel('Saved'); }
  catch (e) { savedLabel('NOT SAVED'); toast('Save failed: ' + e.message, 8000); }
}
function mutate(fn) {
  const before = snap(); fn();
  S.undo.push(before); if (S.undo.length > 60) S.undo.shift(); S.redo = [];
  markDirty(); renderAll();
}
function restore(json) {
  const o = JSON.parse(json); Object.assign(S.proj, o); rebuild();
  S.page = Math.min(S.page, S.proj.pages.length - 1); if (S.sel != null && !curSlots()[S.sel]) S.sel = null;
  markDirty(); renderAll();
}
const undo = () => { if (!S.undo.length) return; S.redo.push(snap()); restore(S.undo.pop()); };
const redo = () => { if (!S.redo.length) return; S.undo.push(snap()); restore(S.redo.pop()); };

// ---------------------------------------------------------------- rendering
function fitScale() {
  const w = $('#pagewrap'); const aw = w.clientWidth - 28, ah = w.clientHeight - 28;
  return Math.max(0.4, Math.min(aw / S.proj.settings.w, ah / S.proj.settings.h));
}
function pageEl(idx, sc, interactive) {
  const st = S.proj.settings, t = S.theme;
  const el = h('div', { class: 'page', style: { width: st.w * sc + 'px', height: st.h * sc + 'px', background: t.bg_css || t.bg } });
  el.append(h('img', { class: 'deco', src: `${BASE}/api/deco?kind=${idx < 0 ? 'cover' : 'page'}&t=${TOKEN}&v=${S.decoVer}` }));
  if (idx < 0) {
    el.append(h('div', { class: 'ttl', style: { top: st.h * .085 * sc + 'px', fontSize: st.h * .045 * sc + 'px', color: t.ink,
      fontFamily: t.font_title, letterSpacing: '.06em' } }, st.title || ''));
  }
  const els = [];
  slotsOn(idx).forEach((sl, i) => { const f = frameEl(sl, i, sc, interactive, idx); els.push(f); el.append(f); });
  if (interactive) S.frameEls = els;
  return el;
}
function frameEl(sl, i, sc, interactive, idx) {
  const t = S.theme, ph = PM.get(sl.photo);
  const wrap = h('div', { class: 'fr' });
  const shadow = t.shadow ? h('div', { style: { position: 'absolute' } }) : null;
  const mat = h('div', { style: { position: 'absolute', left: 0, top: 0, boxSizing: 'border-box' } });
  const frame = h('div', { style: { position: 'absolute', overflow: 'hidden' } });
  const ibox = h('div', { class: 'ibox' });
  const img = h('img', { draggable: 'false', loading: interactive ? 'eager' : 'lazy' });
  ibox.append(img); frame.append(ibox);
  const keyl = h('div', { style: { position: 'absolute', pointerEvents: 'none', boxSizing: 'border-box' } });
  const mounts = h('div', { style: { position: 'absolute', pointerEvents: 'none' } });
  wrap.append(...[shadow, mat, frame, keyl, mounts].filter(Boolean));
  wrap._upd = () => {
    const b = sl.box, n = sl.inner;
    Object.assign(wrap.style, { left: b[0] * sc + 'px', top: b[1] * sc + 'px', width: b[2] * sc + 'px', height: b[3] * sc + 'px',
      transform: `rotate(${sl.rot || 0}deg)` });
    if (shadow) Object.assign(shadow.style, { left: t.shadow_off * sc + 'px', top: t.shadow_off * sc + 'px', width: b[2] * sc + 'px',
      height: b[3] * sc + 'px', background: t.shadow, borderRadius: t.radius * sc + 'px' });
    const bd = borderOf(sl), hasBorder = bd.w > 0 && bd.st !== 'none', hasMat = t.mat_pad > 0 || hasBorder;
    Object.assign(mat.style, { width: b[2] * sc + 'px', height: b[3] * sc + 'px', background: t.mat, display: hasMat ? 'block' : 'none',
      border: hasBorder ? `${Math.max(1, bd.w * sc)}px ${bd.st === 'double' ? 'double' : 'solid'} ${bd.col}` : '0', borderRadius: t.radius * sc + 'px' });
    const fx = (n[0] - b[0]) * sc, fy = (n[1] - b[1]) * sc;
    Object.assign(keyl.style, { display: t.keyline ? 'block' : 'none', left: fx - sc + 'px', top: fy - sc + 'px', width: n[2] * sc + 2 * sc + 'px',
      height: n[3] * sc + 2 * sc + 'px', border: `${Math.max(1, .2 * sc)}px solid ${bd.col}` });
    if (t.corner_mounts) {
      const m = Math.min(6, n[2] / 4, n[3] / 4) * sc, W = n[2] * sc, H = n[3] * sc;
      mounts.style.cssText = `position:absolute;pointer-events:none;left:${fx}px;top:${fy}px;width:${W}px;height:${H}px`;
      mounts.innerHTML = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><g fill="${bd.col}">` +
        `<polygon points="0,0 ${m},0 0,${m}"/><polygon points="${W},0 ${W - m},0 ${W},${m}"/>` +
        `<polygon points="0,${H} ${m},${H} 0,${H - m}"/><polygon points="${W},${H} ${W - m},${H} ${W},${H - m}"/></g></svg>`;
    } else mounts.innerHTML = '';
    Object.assign(frame.style, { left: (n[0] - b[0]) * sc + 'px', top: (n[1] - b[1]) * sc + 'px', width: n[2] * sc + 'px',
      height: n[3] * sc + 'px', borderRadius: (t.radius ? Math.max(t.radius - t.mat_pad, .6) : 0) * sc + 'px' });
    const g = Core.cropGeometry(ph.w, ph.h, n[2], n[3], sl.cx, sl.cy, sl.zoom);
    Object.assign(ibox.style, { left: g.left * sc + 'px', top: g.top * sc + 'px', width: g.W * sc + 'px', height: g.H * sc + 'px' });
    Object.assign(img.style, { width: '100%', height: '100%' });
    const want = thumbW(g.W * sc);
    if (+img.dataset.w !== want) { img.dataset.w = want; img.src = thumbUrl(ph.id, want); }
    wrap.classList.toggle('sel', interactive && S.sel === i && S.page === idx);
    wrap.classList.toggle('crop', S.mode === 'crop');
  };
  wrap._upd();
  if (!interactive) return wrap;
  for (const hd of ['nw', 'ne', 'sw', 'se'])
    wrap.append(h('div', { class: 'hd ' + hd, onpointerdown: ev => { ev.stopPropagation(); ev.preventDefault(); setSel(i); beginDrag(ev, 'resize', i, hd); } }));
  wrap.append(h('div', { class: 'hd stem' }));
  wrap.append(h('div', { class: 'hd rot', onpointerdown: ev => { ev.stopPropagation(); ev.preventDefault(); setSel(i); beginDrag(ev, 'rotate', i); } }));
  wrap.addEventListener('pointerdown', ev => {
    if (ev.button !== 0) return; ev.preventDefault(); setSel(i);
    beginDrag(ev, S.mode === 'crop' ? 'crop' : 'move', i);
  });
  wrap.addEventListener('dblclick', () => { S.mode = S.mode === 'crop' ? 'move' : 'crop'; renderBar(); S.frameEls.forEach(f => f._upd()); renderInspector(); });
  wrap.addEventListener('wheel', ev => {
    if (S.mode !== 'crop' || S.sel !== i) return;
    ev.preventDefault(); wheelZoom(sl, ev.deltaY);
  }, { passive: false });
  wrap.addEventListener('dragover', ev => ev.preventDefault());
  wrap.addEventListener('drop', ev => { ev.preventDefault(); const id = ev.dataTransfer.getData('text/plain'); if (PM.has(id)) replacePhoto(i, id); });
  return wrap;
}
function setSel(i) {
  S.sel = i; S.frameEls.forEach((f, k) => f.classList.toggle('sel', k === i)); renderInspector();
}
function renderStage() {
  const wrap = $('#pagewrap'); wrap.replaceChildren(); S.sc = fitScale();
  wrap.append(pageEl(S.page, S.sc, true)); S.frameEls.forEach(f => f._upd());
}
function renderStrip() {
  const box = $('#pages'); box.replaceChildren();
  const st = S.proj.settings, sc = 96 / st.w;
  for (let i = -1; i < S.proj.pages.length; i++) {
    const pg = i < 0 ? null : S.proj.pages[i];
    const it = h('div', { class: 'pitem' + (i === S.page ? ' cur' : ''), 'data-i': i, onclick: () => goPage(i) },
      pageEl(i, sc, false), h('div', null, i < 0 ? 'Cover' : `Page ${i + 1}`));
    if (pg && pg.pinned) it.append(h('span', { class: 'lk', title: 'Locked' }, '\u{1F512}'));
    box.append(it);
  }
  const cur = box.querySelector('.cur'); if (cur) cur.scrollIntoView({ block: 'nearest' });
}
function refreshStripItem(i) {
  const it = $(`#pages .pitem[data-i="${i}"]`); if (!it) return;
  const old = it.querySelector('.page'); const keepFrames = S.frameEls;
  const fresh = pageEl(i, 96 / S.proj.settings.w, false); S.frameEls = keepFrames; old.replaceWith(fresh);
}
function renderBar() {
  const bar = $('#pbar'); bar.replaceChildren();
  const n = S.proj.pages.length, pg = S.page < 0 ? null : S.proj.pages[S.page];
  const layoutSel = h('select', { title: 'Layout for this page', onchange: ev => applyLayout(ev.target.value) });
  layoutSel.append(h('option', { value: '' }, S.page < 0 ? 'Cover' : (pg.layout ? `Layout: ${pg.layout}` : 'Layout: custom')));
  if (pg) layoutSel.append(h('option', { value: 'fill' }, 'Auto-fit (fills the page)'));
  if (pg) Object.entries(S.cfg.layouts).sort((a, b) => a[1] - b[1]).forEach(([k, c]) => layoutSel.append(h('option', { value: k }, `${k} (${c})`)));
  bar.append(
    h('button', { onclick: () => goPage(S.page - 1), disabled: S.page <= -1 }, '\u2039 Prev'),
    h('b', null, S.page < 0 ? 'Cover' : `Page ${S.page + 1} / ${n}`),
    pg ? h('span', { class: 'note', title: 'How much of the usable page the photos cover' }, `fill ${Math.round(pageFill(pg))}%`) : null,
    h('button', { onclick: () => goPage(S.page + 1), disabled: S.page >= n - 1 }, 'Next \u203A'),
    layoutSel,
    h('button', { class: S.mode === 'move' ? 'on' : '', onclick: () => setMode('move'), title: 'Drag to move, corners to resize, top dot to rotate' }, 'Move / resize'),
    h('button', { class: S.mode === 'crop' ? 'on' : '', onclick: () => setMode('crop'), title: 'Drag to pan the photo, wheel to zoom (C)' }, 'Crop'),
    h('span', { class: 'sp' }),
    h('button', { onclick: addPage, title: 'New page with the best unused photo' }, '+ Page'),
    h('button', { onclick: () => movePage(-1), disabled: !pg || S.page === 0 }, '\u2191'),
    h('button', { onclick: () => movePage(1), disabled: !pg || S.page >= n - 1 }, '\u2193'),
    h('button', { class: pg && pg.pinned ? 'on' : '', onclick: toggleLock, disabled: !pg, title: 'Locked pages are kept when you re-flow' }, '\u{1F512} Lock'),
    h('button', { onclick: deletePage, disabled: !pg }, 'Delete page'),
    h('button', { onclick: undo, disabled: !S.undo.length }, 'Undo'),
    h('button', { onclick: redo, disabled: !S.redo.length }, 'Redo'));
}
function pageFill(pg) {
  const st = S.proj.settings, cr = Core.contentRect(st.w, st.h, S.theme, marginScale());
  return 100 * pg.slots.reduce((a, s) => a + s.box[2] * s.box[3], 0) / (cr.w * cr.h);
}
function stars(cur, on) {
  const w = h('span', { class: 'stars' });
  for (let k = 1; k <= 5; k++) w.append(h('span', { class: k <= cur ? 'on' : '', onclick: () => on(k) }, '\u2605'));
  return w;
}
function renderInspector() {
  const box = $('#insp'); box.replaceChildren();
  const sl = curSlots()[S.sel];
  if (!sl) {
    box.append(h('h4', null, 'Page'),
      h('div', { class: 'note' }, 'Click a photo to edit it. Drag to move, corners resize, the top dot rotates. In Crop mode (C or double-click) drag to pan and scroll to zoom. Arrow keys nudge, Delete removes, Cmd/Ctrl+Z undoes.'));
    return;
  }
  const ph = PM.get(sl.photo), n = sl.inner, t = S.theme;
  const fit = Core.zoomFit(ph.w, ph.h, n[2], n[3]);
  const bind = (inp, apply, commitOnly) => {
    let before = null;
    const start = () => { if (before === null) before = snap(); };
    inp.addEventListener('pointerdown', start); inp.addEventListener('focus', start);
    inp.addEventListener('input', () => { apply(+inp.value); S.frameEls[S.sel] && S.frameEls[S.sel]._upd(); });
    inp.addEventListener('change', () => {
      if (before !== null && before !== snap()) { S.undo.push(before); S.redo = []; sl.locked = true; markDirty(); renderBar(); refreshStripItem(S.page); }
      before = null;
    });
  };
  const rot = h('input', { type: 'range', min: -180, max: 180, step: 0.5, value: sl.rot || 0 });
  const rotN = h('input', { type: 'number', min: -180, max: 180, step: 0.5, value: (sl.rot || 0).toFixed(1) });
  const zoom = h('input', { type: 'range', min: Math.min(fit, 1), max: 8, step: 0.01, value: sl.zoom });
  const zoomN = h('input', { type: 'number', min: 0.05, max: 20, step: 0.05, value: sl.zoom.toFixed(2) });
  bind(rot, v => { sl.rot = Core.normDeg(v); sl.rot_auto = false; rotN.value = sl.rot.toFixed(1); });
  bind(rotN, v => { sl.rot = Core.normDeg(v || 0); sl.rot_auto = false; rot.value = sl.rot; });
  bind(zoom, v => { setZoom(sl, v); zoomN.value = sl.zoom.toFixed(2); });
  bind(zoomN, v => { setZoom(sl, v || 1); zoom.value = sl.zoom; });
  const dl = h('a', { class: 'btn', href: `${BASE}/api/original/${ph.id}?t=${TOKEN}`, download: ph.path.split('/').pop() }, 'Download original');
  box.append(
    h('h4', null, 'Selected photo'),
    h('div', null, h('b', null, ph.path.split('/').pop())),
    h('div', { class: 'note' }, `${ph.w}\u00d7${ph.h}px`, ph.score != null ? ` \u00b7 score ${ph.score}` : '', ph.notes && ph.notes.length ? ` \u00b7 ${ph.notes.join(', ')}` : ''),
    h('div', { class: 'row' }, h('label', null, 'Rating'), stars(Core.starsOf(ph), k => mutate(() => { ph.stars_user = ph.stars_user === k ? null : k; }))),
    h('div', { class: 'note' }, ph.stars_user ? 'Your rating (used on re-flow)' : 'Automatic rating'),
    h('div', { class: 'row' }, h('label', null, 'Border'),
      (() => { const sel = h('select', { onchange: e => mutate(() => { sl.style = { ...(sl.style || {}) }; if (e.target.value) sl.style.border = e.target.value; else delete sl.style.border; sl.locked = true; }) },
        ...['', 'none', 'thin', 'thick', 'double'].map(v => h('option', { value: v }, v || 'theme default'))); sel.value = (sl.style && sl.style.border) || ''; return sel; })(),
      h('input', { type: 'color', value: (sl.style && sl.style.border_color) || t.border_color || t.gold, onchange: e => mutate(() => { sl.style = { ...(sl.style || {}), border_color: e.target.value }; sl.locked = true; }) })),
    h('div', { class: 'row' }, h('label', null, 'Rotate'), rot, rotN),
    h('div', { class: 'row' }, h('label', null, 'Zoom'), zoom, zoomN),
    h('div', { class: 'row' },
      h('button', { onclick: () => fillFrame(sl) }, 'Fill frame'),
      h('button', { onclick: () => fitWhole(sl) }, 'Fit whole photo'),
      h('button', { onclick: () => mutate(() => { sl.rot = 0; sl.rot_auto = false; }) }, 'Straighten')),
    h('div', { class: 'row' }, dl, WEB ? null : h('button', { onclick: () => copyOriginal(ph.id) }, 'Copy original file')),
    h('div', { class: 'row' },
      h('button', { onclick: () => makeCover(ph.id), disabled: S.page < 0 }, 'Use as cover'),
      h('button', { class: 'bad', onclick: removeSel, disabled: S.page < 0 }, 'Remove from page')));
}
function renderLib() {
  const lib = $('#lib'); lib.replaceChildren();
  const filt = $('#l-filter').value, sort = $('#l-sort').value;
  const used = new Map();
  S.proj.pages.forEach((pg, i) => pg.slots.forEach(s => used.set(s.photo, i + 1)));
  if (S.proj.cover) used.set(S.proj.cover.photo, 0);
  let list = S.proj.photos.filter(p => filt === 'dups' ? p.excluded : !p.excluded && (filt === 'all' || !used.has(p.id)));
  const outN = S.proj.photos.filter(p => p.excluded).length;
  $('#l-filter').options[2].textContent = `Left out (${outN}) with reasons`;
  if (sort === 'rating') list = list.slice().sort((a, b) => (b.score || 0) - (a.score || 0));
  for (const p of list) {
    const it = h('div', { class: 'li' + (S.libSel === p.id ? ' sel' : '') + (p.excluded ? ' dup' : ''), draggable: 'true',
      title: p.path.split('/').pop() },
      h('img', { src: thumbUrl(p.id, 240), loading: 'lazy', draggable: 'false' }),
      p.excluded ? h('span', { class: 'why' }, p.excluded_reason || 'left out') : null,
      h('span', { class: 'b' }, '\u2605'.repeat(Core.starsOf(p)) || '\u2013'),
      used.has(p.id) ? null : h('span', { class: 'u' }, p.excluded ? 'dup' : 'new'));
    it.addEventListener('click', () => { S.libSel = p.id; renderLib(); });
    it.addEventListener('dblclick', () => { const pgi = used.get(p.id); if (pgi != null) goPage(pgi - 1 < 0 && pgi === 0 ? -1 : pgi - 1); });
    it.addEventListener('dragstart', ev => ev.dataTransfer.setData('text/plain', p.id));
    lib.append(it);
  }
  if (!list.length) lib.append(h('div', { class: 'note', style: { gridColumn: '1/-1' } }, 'Nothing here.'));
  renderLibActions(used);
}
function renderLibActions(used) {
  const box = $('#libact'); box.replaceChildren();
  const p = S.libSel && PM.get(S.libSel); if (!p) { box.append(h('span', { class: 'note' }, 'Click a photo for actions, or drag it onto a frame.')); return; }
  box.append(h('span', { class: 'note', style: { width: '100%' } }, p.path.split('/').pop() + (used.has(p.id) ? ` \u00b7 page ${used.get(p.id) || 'cover'}` : ' \u00b7 not placed')));
  if (p.excluded) { box.append(h('span', { class: 'note', style: { width: '100%' } }, p.excluded_reason || ''), h('button', { onclick: () => mutate(() => { p.excluded = false; p.excluded_reason = ''; p.override = 'keep'; }) }, 'Restore to album')); return; }
  box.append(
    h('button', { onclick: () => replacePhoto(S.sel, p.id), disabled: S.sel == null }, 'Replace selected'),
    h('button', { onclick: () => addToPage(p.id), disabled: S.page < 0 || curSlots().length >= 6 }, 'Add to page'),
    h('button', { onclick: () => makeCover(p.id) }, 'Use as cover'),
    h('button', { onclick: () => leaveOut(p.id) }, 'Leave out'));
}
function renderAll() { renderStrip(); renderStage(); renderBar(); renderInspector(); renderLib(); }

// ---------------------------------------------------------------- interactions
function beginDrag(ev, kind, i) {
  const sl = curSlots()[i]; if (!sl) return;
  const hd = ev.target.classList && [...ev.target.classList].find(c => ['nw', 'ne', 'sw', 'se'].includes(c));
  S.drag = { kind, i, handle: hd, sx: ev.clientX, sy: ev.clientY, orig: clone(sl), before: snap(), moved: false, shift: ev.shiftKey };
  window.addEventListener('pointermove', onMove); window.addEventListener('pointerup', onUp, { once: true });
}
function snapTargets(i) {
  const st = S.proj.settings, cr = Core.contentRect(st.w, st.h, S.theme, marginScale());
  const xs = [cr.x, cr.x + cr.w, st.w / 2], ys = [cr.y, cr.y + cr.h, st.h / 2];
  curSlots().forEach((s, k) => { if (k !== i && !(s.rot)) { xs.push(s.box[0], s.box[0] + s.box[2]); ys.push(s.box[1], s.box[1] + s.box[3]); } });
  return { xs, ys };
}
function onMove(ev) {
  const d = S.drag; if (!d) return; const sl = curSlots()[d.i], t = S.theme, o = d.orig;
  const dx = (ev.clientX - d.sx) / S.sc, dy = (ev.clientY - d.sy) / S.sc;
  if (Math.abs(dx) + Math.abs(dy) > 0.1) d.moved = true; if (!d.moved) return;
  if (d.kind === 'move') {
    let mx = dx, my = dy;
    if (!ev.altKey && !o.rot) {
      const tg = snapTargets(d.i), b = o.box, thr = 5 / S.sc;
      mx += Core.snapShift([b[0] + dx, b[0] + dx + b[2] / 2, b[0] + dx + b[2]], tg.xs, thr);
      my += Core.snapShift([b[1] + dy, b[1] + dy + b[3] / 2, b[1] + dy + b[3]], tg.ys, thr);
    }
    sl.box = [o.box[0] + mx, o.box[1] + my, o.box[2], o.box[3]];
    sl.inner = [o.inner[0] + mx, o.inner[1] + my, o.inner[2], o.inner[3]];
  } else if (d.kind === 'resize') {
    sl.box = Core.resizeBox(o.box, d.handle, dx, dy, o.rot || 0, { min: 14, lockAspect: ev.shiftKey });
    sl.inner = Core.innerFromBox(sl.box, t.mat_pad, t.mat_extra_bottom);
  } else if (d.kind === 'rotate') {
    const r = S.frameEls[d.i].getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    let a = Core.normDeg(Math.atan2(ev.clientY - cy, ev.clientX - cx) * 180 / Math.PI + 90);
    if (ev.shiftKey) a = Math.round(a / 5) * 5; else if (Math.abs(a) < 2) a = 0;
    sl.rot = Math.round(a * 10) / 10; sl.rot_auto = false;
  } else if (d.kind === 'crop') {
    const ph = PM.get(sl.photo), r = (o.rot || 0) * Math.PI / 180, c = Math.cos(r), s = Math.sin(r);
    const ldx = dx * c + dy * s, ldy = -dx * s + dy * c, n = o.inner;
    const g = Core.cropGeometry(ph.w, ph.h, n[2], n[3], o.cx, o.cy, o.zoom), rg = Core.cropRange(ph.w, ph.h, n[2], n[3], o.zoom);
    sl.cx = Core.clamp(o.cx - ldx / g.W, rg.rx[0], rg.rx[1]); sl.cy = Core.clamp(o.cy - ldy / g.H, rg.ry[0], rg.ry[1]);
  }
  S.frameEls[d.i]._upd();
}
function onUp() {
  window.removeEventListener('pointermove', onMove);
  const d = S.drag; S.drag = null; if (!d || !d.moved) return;
  const sl = curSlots()[d.i]; sl.locked = true;
  S.undo.push(d.before); if (S.undo.length > 60) S.undo.shift(); S.redo = [];
  markDirty(); renderBar(); renderInspector(); refreshStripItem(S.page);
}
function setZoom(sl, z) {
  const ph = PM.get(sl.photo), n = sl.inner, fit = Core.zoomFit(ph.w, ph.h, n[2], n[3]);
  sl.zoom = Core.clamp(z, Math.min(fit, 1), 8);
  const rg = Core.cropRange(ph.w, ph.h, n[2], n[3], sl.zoom);
  sl.cx = Core.clamp(sl.cx, rg.rx[0], rg.rx[1]); sl.cy = Core.clamp(sl.cy, rg.ry[0], rg.ry[1]);
}
function wheelZoom(sl, dy) {
  if (!S.pending) S.pending = snap();
  setZoom(sl, sl.zoom * Math.exp(-dy * 0.0015)); S.frameEls[S.sel]._upd();
  clearTimeout(S.wheelTimer);
  S.wheelTimer = setTimeout(() => {
    S.undo.push(S.pending); S.pending = null; S.redo = []; sl.locked = true; markDirty(); renderBar(); renderInspector(); refreshStripItem(S.page);
  }, 350);
}
function fillFrame(sl) {
  mutate(() => { const ph = PM.get(sl.photo), n = sl.inner; const c = Core.focusCenter(ph.faces, ph.w / ph.h, n[2] / n[3]);
    sl.zoom = 1; sl.cx = c.cx; sl.cy = c.cy; sl.locked = true; });
}
function fitWhole(sl) {
  mutate(() => { const ph = PM.get(sl.photo), n = sl.inner; sl.zoom = Core.zoomFit(ph.w, ph.h, n[2], n[3]); sl.cx = .5; sl.cy = .5; sl.locked = true; });
}
function setMode(m) { S.mode = m; renderBar(); S.frameEls.forEach(f => f._upd()); }

// ---------------------------------------------------------------- photo / page operations
function newCrop(sl, id) {
  const ph = PM.get(id), n = sl.inner, c = Core.focusCenter(ph.faces, ph.w / ph.h, n[2] / n[3]);
  sl.photo = id; sl.cx = c.cx; sl.cy = c.cy; sl.zoom = 1; sl.mode = 'cover'; sl.locked = true;
}
function replacePhoto(i, id) {
  if (i == null || !curSlots()[i]) return toast('Select a frame first');
  mutate(() => newCrop(curSlots()[i], id));
}
function addToPage(id) {
  if (S.page < 0) return;
  const st = S.proj.settings, t = S.theme, ph = PM.get(id), asp = ph.w / ph.h;
  let iw = st.w * (asp >= 1 ? .5 : .34), ih = iw / asp; if (ih > st.h * .45) { ih = st.h * .45; iw = ih * asp; }
  const b = [(st.w - iw) / 2 - t.mat_pad, (st.h - ih) / 2 - t.mat_pad, iw + 2 * t.mat_pad, ih + 2 * t.mat_pad + t.mat_extra_bottom];
  const sl = { photo: id, box: b, inner: Core.innerFromBox(b, t.mat_pad, t.mat_extra_bottom), mode: 'cover', cx: .5, cy: .5, zoom: 1, rot: 0, locked: true };
  newCrop(sl, id);
  mutate(() => { S.proj.pages[S.page].slots.push(sl); S.sel = S.proj.pages[S.page].slots.length - 1; });
}
function removeSel() {
  if (S.page < 0 || S.sel == null) return;
  mutate(() => {
    const pg = S.proj.pages[S.page]; pg.slots.splice(S.sel, 1); S.sel = null;
    if (!pg.slots.length) { S.proj.pages.splice(S.page, 1); S.page = Math.min(S.page, S.proj.pages.length - 1); reid(); }
  });
}
function reid() { S.proj.pages.forEach((pg, n) => { pg.id = 'pg' + String(n + 1).padStart(3, '0'); }); }
function unusedBest() {
  const used = new Set(S.proj.pages.flatMap(p => p.slots.map(s => s.photo))); if (S.proj.cover) used.add(S.proj.cover.photo);
  return S.proj.photos.filter(p => !p.excluded && !used.has(p.id)).sort((a, b) => Core.starsOf(b) - Core.starsOf(a) || (b.score || 0) - (a.score || 0));
}
async function addPage() {
  const free = unusedBest(); const pick = (S.libSel && free.find(p => p.id === S.libSel)) || free[0];
  if (!pick) return toast('No unused photos left. Leave a photo out of a page first, or restore a duplicate.');
  try {
    const j = await api('POST', '/api/layout', { layout: 'hero', photos: [pick.id] });
    mutate(() => {
      const at = S.page < 0 ? 0 : S.page + 1;
      S.proj.pages.splice(at, 0, { id: '', kind: 'photos', layout: 'hero', pinned: true, slots: j.slots.map(s => ({ ...s, locked: true })) });
      reid(); S.page = at; S.sel = null;
    });
  } catch (e) { toast(e.message); }
}
function deletePage() {
  if (S.page < 0) return;
  if (!confirm(`Delete page ${S.page + 1}? Its photos go back to "Not placed".`)) return;
  mutate(() => { S.proj.pages.splice(S.page, 1); reid(); S.page = Math.min(S.page, S.proj.pages.length - 1); S.sel = null; });
}
function movePage(d) {
  const j = S.page + d; if (S.page < 0 || j < 0 || j >= S.proj.pages.length) return;
  mutate(() => { const [pg] = S.proj.pages.splice(S.page, 1); S.proj.pages.splice(j, 0, pg); reid(); S.page = j; });
}
function toggleLock() { if (S.page < 0) return; mutate(() => { const pg = S.proj.pages[S.page]; pg.pinned = !pg.pinned; }); }
async function applyLayout(name) {
  if (!name || S.page < 0) return renderBar();
  const pg = S.proj.pages[S.page], need = name === 'fill' ? Math.min(6, pg.slots.length) : S.cfg.layouts[name];
  let ids = pg.slots.map(s => s.photo);
  if (ids.length > need) ids = ids.slice().sort((a, b) => Core.starsOf(PM.get(b)) - Core.starsOf(PM.get(a))).slice(0, need);
  while (ids.length < need) { const f = unusedBest().find(p => !ids.includes(p.id)); if (!f) { toast(`Layout ${name} needs ${need} photos and none are free.`); return renderBar(); } ids.push(f.id); }
  try {
    const j = await api('POST', '/api/layout', { layout: name, photos: ids });
    mutate(() => { pg.slots = j.slots.map(s => ({ ...s, locked: true })); pg.layout = name; pg.pinned = true; S.sel = null; });
  } catch (e) { toast(e.message); renderBar(); }
}
async function makeCover(id) {
  try {
    const j = await api('POST', '/api/layout', { layout: 'cover', photos: [id] });
    mutate(() => {
      S.proj.pages.forEach(pg => { pg.slots = pg.slots.filter(s => s.photo !== id); });
      S.proj.pages = S.proj.pages.filter(pg => pg.slots.length); reid();
      S.proj.cover = { ...j.slots[0], locked: true }; S.page = -1; S.sel = null;
    });
  } catch (e) { toast(e.message); }
}
function leaveOut(id) {
  if (S.proj.cover && S.proj.cover.photo === id) return toast('This is the cover photo. Pick another cover first.');
  mutate(() => {
    const p = PM.get(id); p.excluded = true; p.override = 'out'; p.excluded_reason = 'left out by you';
    S.proj.pages.forEach(pg => { pg.slots = pg.slots.filter(s => s.photo !== id); });
    S.proj.pages = S.proj.pages.filter(pg => pg.slots.length); reid();
    S.page = Math.min(S.page, S.proj.pages.length - 1); S.sel = null;
  });
}
async function copyOriginal(id) {
  try { const j = await api('POST', `/api/copy/${id}?t=${TOKEN}`, {}); toast(`Copied ${j.file}. Paste it in Finder, Mail or WhatsApp.`); }
  catch (e) { toast(`Copy failed: ${e.message}. Use Download original.`, 6000); }
}
function goPage(i) {
  i = Math.max(-1, Math.min(S.proj.pages.length - 1, i)); S.page = i; S.sel = null; renderAll();
}

// ---------------------------------------------------------------- settings bar
function fillSettings() {
  const st = S.proj.settings;
  $('#f-title').value = st.title || ''; $('#f-sub').value = st.subtitle || '';
  const paper = $('#f-paper'); paper.replaceChildren();
  const names = Object.keys(S.cfg.papers); if (!names.includes(st.paper)) names.unshift(st.paper);
  names.forEach(k => paper.append(h('option', { value: k }, k + (S.cfg.papers[k] ? ` (${Math.round(S.cfg.papers[k][0])}\u00d7${Math.round(S.cfg.papers[k][1])} mm)` : ''))));
  paper.append(h('option', { value: '__custom' }, 'Custom...')); paper.value = st.paper;
  const per = $('#f-per'); per.replaceChildren(); for (let k = 1; k <= 6; k++) per.append(h('option', { value: k }, k)); per.value = st.per_page || 4;
  $('#f-pat').value = (st.pattern || []).join(',');
  const ps = $('#f-psize'); ps.replaceChildren(h('option', { value: '' }, 'Auto layouts'));
  S.cfg.photo_sizes.forEach(k => ps.append(h('option', { value: k.toLowerCase() }, k.toLowerCase())));
  ps.value = (st.photo_size || '').toLowerCase();
  const th = $('#f-theme'); th.replaceChildren(h('option', { value: 'auto' }, 'Auto (analyse photos)'));
  Object.entries(S.cfg.themes).forEach(([k, v]) => th.append(h('option', { value: k }, `${k} (${v[1]})`))); th.value = st.theme.key;
  th.dataset.cur = st.theme.key;
}
async function applyChange(ch, okMsg) {
  const lockedPages = S.proj.pages.filter(p => p.pinned || p.slots.some(x => x.locked)).length;
  try {
    savedLabel('Applying...'); await saveNow();
    const j = await api('POST', '/api/replan', ch);
    await loadState(); S.undo = []; S.redo = []; S.page = Math.min(S.page, S.proj.pages.length - 1); S.sel = null;
    fillSettings(); renderAll(); savedLabel('Saved');
    toast(j.warnings.length ? j.warnings.join(' ') : (okMsg || `Applied. ${lockedPages} edited page(s) kept as they were.`), 5000);
  } catch (e) { savedLabel('Error'); toast('Could not apply: ' + e.message, 7000); fillSettings(); }
}
function styleFromControls() {
  const st = {};
  const b = $('#s-border').value; if (b) st.border = b;
  if ($('#s-bcol').dataset.set) st.border_color = $('#s-bcol').value;
  if ($('#s-mat').dataset.set) st.mat_w = +$('#s-mat').value;
  if ($('#s-matcol').dataset.set) st.mat_color = $('#s-matcol').value;
  if ($('#s-rad').dataset.set) st.radius = +$('#s-rad').value;
  if ($('#s-shadow').dataset.set) st.shadow = $('#s-shadow').checked;
  if ($('#s-frame').dataset.set) st.page_frame = $('#s-frame').checked;
  if ($('#s-bg').dataset.set) st.page_bg = $('#s-bg').value;
  return Object.keys(st).length ? st : null;
}
function wireStyle() {
  const mark = (id, ev = 'change') => $(id).addEventListener(ev, () => { $(id).dataset.set = '1'; });
  ['#s-bcol', '#s-matcol', '#s-bg'].forEach(i => mark(i)); mark('#s-mat'); mark('#s-rad'); mark('#s-shadow'); mark('#s-frame');
  $('#s-mat').addEventListener('input', () => { $('#s-mat-v').textContent = $('#s-mat').value; });
  $('#s-rad').addEventListener('input', () => { $('#s-rad-v').textContent = $('#s-rad').value; });
  for (const i of ['#s-border', '#s-bcol', '#s-mat', '#s-matcol', '#s-rad', '#s-shadow', '#s-frame', '#s-bg'])
    $(i).addEventListener('change', () => applyChange({ style: styleFromControls() }, 'Style applied to every page.'));
  for (const [btn, inp] of [['#s-bcol0', '#s-bcol'], ['#s-matcol0', '#s-matcol'], ['#s-bg0', '#s-bg']])
    $(btn).addEventListener('click', () => { delete $(inp).dataset.set; applyChange({ style: styleFromControls() }, 'Back to the theme colour.'); });
}
function fillSettings() {
  const st = S.proj.settings;
  $('#f-title').value = st.title || ''; $('#f-sub').value = st.subtitle || '';
  const paper = $('#f-paper'); paper.replaceChildren();
  const names = Object.keys(S.cfg.papers); if (!names.includes(st.paper)) names.unshift(st.paper);
  names.forEach(k => paper.append(h('option', { value: k }, k + (S.cfg.papers[k] ? ` (${Math.round(S.cfg.papers[k][0])}\u00d7${Math.round(S.cfg.papers[k][1])} mm)` : ''))));
  paper.append(h('option', { value: '__custom' }, 'Custom...')); paper.value = st.paper;
  const per = $('#f-per'); per.replaceChildren(); for (let k = 1; k <= 6; k++) per.append(h('option', { value: k }, k)); per.value = st.per_page || 4;
  $('#f-pat').value = (st.pattern || []).join(',');
  const ps = $('#f-psize'); ps.replaceChildren(h('option', { value: '' }, 'Auto layouts'));
  S.cfg.photo_sizes.forEach(k => ps.append(h('option', { value: k.toLowerCase() }, k.toLowerCase())));
  ps.value = (st.photo_size || '').toLowerCase();
  const th = $('#f-theme'); th.replaceChildren(h('option', { value: 'auto' }, 'Auto (analyse photos)'));
  Object.entries(S.cfg.themes).forEach(([k, v]) => th.append(h('option', { value: k }, `${k} (${v[1]})`))); th.value = st.theme.key;
  th.dataset.cur = st.theme.key;
  $('#f-junk').value = st.junk_level || 'normal'; $('#f-best').value = st.best_n || ''; $('#f-minstars').value = st.min_stars || '';
  $('#f-engine').value = st.layout_mode || 'fill'; $('#f-margin').value = st.margin || 'normal'; $('#f-gap').value = st.gap || 'normal';
  const sty = st.style || {};
  $('#s-border').value = sty.border || '';
  const setv = (id, key, def, fmt) => { const e = $(id); if (sty[key] !== undefined) { e.dataset.set = '1'; e.value = sty[key]; } else { delete e.dataset.set; e.value = def; } if (fmt) $(fmt).textContent = e.value; };
  setv('#s-bcol', 'border_color', S.theme.border_color || S.theme.gold); setv('#s-mat', 'mat_w', S.theme.mat_pad, '#s-mat-v');
  setv('#s-matcol', 'mat_color', S.theme.mat); setv('#s-rad', 'radius', S.theme.radius, '#s-rad-v'); setv('#s-bg', 'page_bg', S.theme.bg);
  $('#s-shadow').checked = !!S.theme.shadow; $('#s-frame').checked = S.theme.deco !== false;
  refreshSizeMenu();
}
async function refreshSizeMenu() {
  const sel = $('#f-size'), keep = sel.value || S.proj.settings.pdf_size || 'print';
  let e = null; try { e = await api('GET', '/api/estimate'); } catch (_) { /* menu still works without estimates */ }
  const mb = n => n >= 1e7 ? Math.round(n / 1e6) + ' MB' : (n / 1e6).toFixed(1) + ' MB';
  const lbl = { original: 'Original photos', print: 'Print 300 ppi', compact: 'Compact 220 ppi', share: 'Share 150 ppi' };
  sel.replaceChildren(...Object.keys(lbl).map(k => h('option', { value: k }, lbl[k] + (e ? ` (~${mb(e[k])})` : ''))), h('option', { value: 'custom' }, 'Custom size (MB)...'));
  sel.value = ['original', 'print', 'compact', 'share', 'custom'].includes(keep) ? keep : 'print';
  $('#f-mb').style.display = sel.value === 'custom' ? '' : 'none';
  if (e) savedLabel(`Your photos: ${mb(e.input)}`);
}
async function reflow() {
  const st = S.proj.settings; let paper = $('#f-paper').value;
  if (paper === '__custom') { paper = prompt('Custom paper size, e.g. 300x200 (mm), 21x30cm or 12x12in', st.paper); if (!paper) return fillSettings(); }
  if (paper !== st.paper && !confirm('Changing paper size re-flows every page and drops your manual frames. Continue?')) return fillSettings();
  const ch = { paper, per_page: +$('#f-per').value, pattern: $('#f-pat').value.trim(), photo_size: $('#f-psize').value,
    layout_mode: $('#f-engine').value, margin: $('#f-margin').value, gap: $('#f-gap').value };
  const th = $('#f-theme'); if (th.value !== th.dataset.cur) ch.theme = th.value;
  await applyChange(ch);
}
async function makePdf() {
  const b = $('#b-pdf'); b.disabled = true; $('#a-pdf').style.display = 'none';
  try {
    const mode = $('#f-size').value, body = { mode, also_share: $('#f-share').checked };
    if (mode === 'custom') { const mb = +$('#f-mb').value; if (!(mb >= 5)) { toast('Type the size you want in MB (for example 300).'); b.disabled = false; return; } body.target_mb = mb; }
    S.proj.settings.pdf_size = mode;
    await saveNow(); await api('POST', '/api/render', body);
    for (;;) {
      await new Promise(r => setTimeout(r, 900));
      const s = await api('GET', '/api/render/status');
      savedLabel(s.message);
      if (s.state === 'done') { const a = $('#a-pdf'); a.href = `${BASE}/api/pdf?t=${TOKEN}`; a.style.display = ''; toast(s.message, 9000); break; }
      if (s.state === 'error') { toast(s.message, 9000); break; }
    }
  } catch (e) { toast(e.message, 6000); }
  b.disabled = false;
}

// ---------------------------------------------------------------- keyboard + boot
document.addEventListener('keydown', ev => {
  const tag = (ev.target.tagName || '').toLowerCase(); if (['input', 'select', 'textarea'].includes(tag)) return;
  const mod = ev.metaKey || ev.ctrlKey;
  if (mod && ev.key.toLowerCase() === 'z') { ev.preventDefault(); ev.shiftKey ? redo() : undo(); return; }
  if (mod && ev.key.toLowerCase() === 'y') { ev.preventDefault(); redo(); return; }
  if (ev.key === 'c' && !mod) { setMode(S.mode === 'crop' ? 'move' : 'crop'); return; }
  if (ev.key === 'PageDown') return goPage(S.page + 1);
  if (ev.key === 'PageUp') return goPage(S.page - 1);
  if (ev.key === 'Escape') { S.sel = null; S.frameEls.forEach(f => f.classList.remove('sel')); renderInspector(); return; }
  const sl = curSlots()[S.sel]; if (!sl) return;
  if (ev.key === 'Delete' || ev.key === 'Backspace') { ev.preventDefault(); removeSel(); return; }
  const step = ev.shiftKey ? 5 : 1, mv = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[ev.key];
  if (mv) {
    ev.preventDefault(); const before = snap();
    sl.box = [sl.box[0] + mv[0], sl.box[1] + mv[1], sl.box[2], sl.box[3]]; sl.inner = [sl.inner[0] + mv[0], sl.inner[1] + mv[1], sl.inner[2], sl.inner[3]];
    sl.locked = true; S.undo.push(before); S.redo = []; S.frameEls[S.sel]._upd(); markDirty(); renderBar(); refreshStripItem(S.page);
  }
});
let rz; window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => { if (S.proj) renderStage(); }, 150); });
$('#f-title').addEventListener('change', e => mutate(() => { S.proj.settings.title = e.target.value; }));
$('#f-sub').addEventListener('change', e => mutate(() => { S.proj.settings.subtitle = e.target.value; }));
$('#b-reflow').addEventListener('click', reflow);
$('#f-theme').addEventListener('change', e => applyChange({ theme: e.target.value }, 'Theme applied to every page.'));
const filt = () => applyChange({ junk: $('#f-junk').value, best_n: +$('#f-best').value || 0, min_stars: +$('#f-minstars').value || 0 }, 'Filters applied. Left-out photos are in the library with their reasons.');
['#f-junk', '#f-best', '#f-minstars'].forEach(i => $(i).addEventListener('change', filt));
['#f-engine', '#f-margin', '#f-gap'].forEach(i => $(i).addEventListener('change', () => applyChange({ layout_mode: $('#f-engine').value, margin: $('#f-margin').value, gap: $('#f-gap').value }, 'Layout updated.')));
$('#f-size').addEventListener('change', () => { $('#f-mb').style.display = $('#f-size').value === 'custom' ? '' : 'none'; });
wireStyle();
$('#b-pdf').addEventListener('click', makePdf);
$('#l-filter').addEventListener('change', renderLib); $('#l-sort').addEventListener('change', renderLib);
window.addEventListener('beforeunload', ev => { if ($('#save').textContent.startsWith('Unsaved')) { ev.preventDefault(); ev.returnValue = ''; } });
window.__album = S;      // handy for debugging and tests
function webExtras() {
  if (!WEB) return;
  const sid = BASE.split('/')[2], top = $('#top');
  top.insertBefore(h('a', { class: 'btn', href: `${BASE}/api/project.json?t=${TOKEN}`, download: 'album.json', title: 'Save this file to continue the album later (upload it again with your photos)' }, 'Save project file'), $('#save'));
  top.insertBefore(h('button', { onclick: async () => {
    if (!confirm('Delete your photos and album from the server now?')) return;
    await fetch(`/api/s/${sid}/delete`, { method: 'POST', headers: { 'X-Album-Token': TOKEN } });
    document.body.innerHTML = '<div style="padding:40px">Your data was deleted. <a href="/" style="color:#e6b34a">Start again</a></div>';
  } }, 'Delete my data'), $('#save'));
  toast('Online version: your photos are deleted automatically after a few hours. Use "Save project file" to continue later, and download your PDF when it is ready.', 9000);
}
loadState().then(() => { webExtras(); fillSettings(); renderAll(); savedLabel('Loaded'); }).catch(e => toast('Could not load project: ' + e.message, 10000));
})();
