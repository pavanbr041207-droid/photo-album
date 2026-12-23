(() => {
'use strict';
const $ = s => document.querySelector(s);
const OK = /\.(jpe?g|png|heic|heif)$/i;
let files = [], lim = null, skipped = 0;
const fmt = n => n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : (n / 1e6).toFixed(0) + ' MB';

async function readEntries(entry, out) {
  if (entry.isFile) { await new Promise(r => entry.file(f => { out.push(f); r(); }, r)); return; }
  if (entry.isDirectory) {
    const rd = entry.createReader();
    for (;;) { const batch = await new Promise(r => rd.readEntries(r, () => r([]))); if (!batch.length) break; for (const e of batch) await readEntries(e, out); }
  }
}
function add(list) {
  for (const f of list) {
    if (f.name.startsWith('.')) continue;
    if (OK.test(f.name) || f.name.toLowerCase() === 'album.json') files.push(f); else skipped++;
  }
  summary();
}
function summary() {
  const photos = files.filter(f => f.name.toLowerCase() !== 'album.json'), total = files.reduce((a, f) => a + f.size, 0);
  let msg = `${photos.length} photo(s), ${fmt(total)}` + (files.some(f => f.name.toLowerCase() === 'album.json') ? ' + album.json (resume)' : '') + (skipped ? `, ${skipped} other file(s) ignored` : '');
  let bad = '';
  if (lim) {
    if (total > lim.max_session_mb * 1e6) bad = `Too big: limit is ${lim.max_session_mb} MB per album. Use fewer photos or the local version.`;
    else if (photos.length > lim.max_files) bad = `Too many photos: limit is ${lim.max_files}.`;
    else if (files.some(f => f.size > lim.max_file_mb * 1e6)) bad = `A file is over the ${lim.max_file_mb} MB limit.`;
  }
  $('#sum').innerHTML = msg + (bad ? `<br><span class="bad">${bad}</span>` : '');
  $('#go').disabled = !files.length || !!bad;
}
$('#pick').onclick = () => $('#f1').click(); $('#pickdir').onclick = () => $('#f2').click();
$('#f1').onchange = e => { add(e.target.files); e.target.value = ''; }; $('#f2').onchange = e => { add(e.target.files); e.target.value = ''; };
const drop = $('#drop');
drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); }; drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = async e => {
  e.preventDefault(); drop.classList.remove('over');
  const out = [], items = [...(e.dataTransfer.items || [])];
  if (items.length && items[0].webkitGetAsEntry) for (const it of items) { const en = it.webkitGetAsEntry(); if (en) await readEntries(en, out); }
  else out.push(...e.dataTransfer.files);
  add(out);
};
fetch('/api/limits').then(r => r.json()).then(l => {
  lim = l; $('#ttl').textContent = l.ttl_hours; if (l.needs_code) $('#codewrap').style.display = '';
  $('#lim').textContent = `Limits: ${l.max_session_mb} MB and ${l.max_files} photos per album, ${l.max_file_mb} MB per photo.`; summary();
});

async function upload(sid, token, f) {
  for (let t = 0; t < 3; t++) {
    try {
      const r = await fetch(`/api/s/${sid}/upload?name=${encodeURIComponent(f.name)}`, { method: 'POST', headers: { 'X-Album-Token': token }, body: f });
      const j = await r.json().catch(() => ({}));
      if (r.ok) return; if (r.status < 500 && r.status !== 0) throw new Error(j.error || ('HTTP ' + r.status));
    } catch (e) { if (t === 2 || /Only|too large|limit|valid/.test(e.message)) throw e; }
    await new Promise(r => setTimeout(r, 800));
  }
  throw new Error('upload failed: ' + f.name);
}
$('#go').onclick = async () => {
  $('#go').disabled = true; $('#prog').style.display = ''; $('#perr').textContent = '';
  const msg = t => $('#pmsg').textContent = t, bar = p => $('#pbar').style.width = p + '%';
  try {
    msg('Creating your private session...');
    let r = await fetch('/api/session', { method: 'POST', headers: { 'X-Access-Code': $('#code').value } });
    let j = await r.json(); if (!r.ok) throw new Error(j.error || 'could not start');
    const { sid, token } = j; let done = 0, bytes = 0; const total = files.reduce((a, f) => a + f.size, 0), q = files.slice(), fails = [];
    const worker = async () => { while (q.length) { const f = q.shift(); try { await upload(sid, token, f); } catch (e) { fails.push(`${f.name}: ${e.message}`); } done++; bytes += f.size; msg(`Uploading ${done}/${files.length} (${fmt(bytes)} of ${fmt(total)})`); bar(40 * bytes / total); } };
    await Promise.all([worker(), worker(), worker()]);
    if (fails.length === files.length) throw new Error(fails[0]);
    if (fails.length) $('#perr').textContent = `${fails.length} file(s) skipped: ` + fails.slice(0, 3).join('; ');
    msg('Starting the build...');
    r = await fetch(`/api/s/${sid}/build`, { method: 'POST', headers: { 'X-Album-Token': token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: $('#title').value, paper: $('#paper').value, junk: $('#junk').value, theme: $('#theme').value }) });
    j = await r.json(); if (!r.ok) throw new Error(j.error || 'build could not start');
    for (;;) {
      await new Promise(r => setTimeout(r, 1200));
      const s = await (await fetch(`/api/s/${sid}/status?t=${token}`)).json();
      msg(s.message || s.state); bar(40 + 0.6 * (s.percent || 0));
      if (s.state === 'done') { bar(100); location.href = s.url; return; }
      if (s.state === 'error') throw new Error(s.message);
    }
  } catch (e) { $('#perr').textContent = e.message; $('#go').disabled = false; }
};
})();
