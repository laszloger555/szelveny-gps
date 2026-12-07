// ===== 3D modellek (IFC → .szm): 3D nézet, „Alattad” sor, elem-adatlap, rétegek, körvonalak a térképen =====
(function () {
const map = window.__map; if (!map || !window.V3) return;
const $ = id => document.getElementById(id);
const LS = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} } };
const esc = t => String(t == null ? '' : t).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const hex = c => '#' + c.map(v => v.toString(16).padStart(2, '0')).join('');
const ALS = () => (window.__test && window.__test.ALS()) || [];
const mOn = k => LS.get('m3:' + k) !== '0';
let v3ready = false, manifest = [], lastYX = null, curPick = null;

function prog(t) { $('prog').textContent = t || ''; $('prog').classList.toggle('on', !!t); }
function warn(t) { const s = $('state'); s.className = 'state warn'; s.textContent = t; }

function update3d(Y, X) {
  lastYX = [Y, X];
  if (!v3ready || !V3.models().length) { $('under').classList.remove('on'); return; }
  const s = V3.setGPS(Y, X);
  $('under').classList.toggle('on', !!s);
  if (s) { $('uname').textContent = s.el.n + (s.el.g ? ' (' + s.el.g + ')' : ''); $('uz').textContent = s.z.toFixed(2) + ' m'; $('usw').style.background = hex(s.el.col); }
}
const prevFix = window.__onFix;
window.__onFix = fix => { if (prevFix) prevFix(fix); const p = wgsToEov(fix.lat, fix.lon); update3d(p.Y, p.X); };

async function loadManifest() {
  try { manifest = await (await fetch('models/index.json')).json(); } catch (e) { manifest = []; }
  const hl = L.layerGroup().addTo(map);
  manifest.forEach(m => {
    const ll = m.hull.map(p => eovToWgs(p[0], p[1]));
    L.polygon(ll, { color: '#14171a', weight: 1.5, dashArray: '4 4', fillColor: '#14171a', fillOpacity: .06 }).addTo(hl)
      .on('click', e => { L.DomEvent.stopPropagation(e); open3d(m.file); });
    const c = eovToWgs((m.bbox[0] + m.bbox[3]) / 2, (m.bbox[1] + m.bbox[4]) / 2);
    if (m.bbox[3] - m.bbox[0] < 1000) L.marker(c, { interactive: false, icon: L.divIcon({ className: 'hull-lbl', html: esc(m.name), iconSize: null }) }).addTo(hl);
  });
  if (!manifest.length) $('b3d').hidden = true;
}
const fetchBuf = k => async () => (await fetch('models/' + k)).arrayBuffer();
async function loadModelFile(key, getBuf) {
  prog('3D modell betöltése: ' + key + '…');
  try { const m = await V3.addModel(await getBuf(), key); renderLayers(); return m; }
  catch (e) { console.error('model load', key, e); warn('Hiba a modell betöltésekor (' + key + '): ' + e.message); }
  finally { prog(''); }
}
async function open3d(focusKey) {
  document.body.classList.add('mode3d');
  if (!v3ready) {
    try { V3.init($('v3'), showPick); } catch (e) { document.body.classList.remove('mode3d'); warn(e.message); return; }
    V3.onFollow(on => $('bMe').classList.toggle('on', on));
    v3ready = true;
    for (const m of manifest) if (mOn(m.file) || m.file === focusKey) await loadModelFile(m.file, fetchBuf(m.file));
    if (lastYX) update3d(...lastYX);
    if (!focusKey && !(lastYX && V3.centerOnMe()) && V3.models()[0]) V3.focusModel(V3.models()[0]);
  }
  if (focusKey) {
    let m = V3.models().find(x => x.key === focusKey);
    if (!m) m = await loadModelFile(focusKey, fetchBuf(focusKey));
    if (m) { V3.setModelOn(m, true); V3.focusModel(m); renderLayers(); }
  }
  V3.invalidate();
}
function showPick(h) {
  curPick = h;
  if (!h) { $('isheet').classList.remove('open'); return; }
  $('iname').textContent = h.el.n;
  const rows = [['Modell', h.model.H.name], ['Kategória / réteg', h.el.c]];
  if (h.el.g) rows.push(['Építmény', h.el.g]);
  Object.entries(h.el.p || {}).forEach(([k, v]) => { if (!['Megnevezés', 'Építmény elnevezése'].includes(k)) rows.push([k, v]); });
  const b = h.el.bb; rows.push(['Magasság (min–max)', b[2].toFixed(2) + ' – ' + b[5].toFixed(2) + ' m']);
  const als = ALS();
  if (als.length) {
    const cY = (b[0] + b[3]) / 2, cX = (b[1] + b[4]) / 2;
    const r = als.map(a => ({ a, r: locate(a, cY, cX) })).filter(o => !o.r.outside).sort((p, q) => Math.abs(p.r.off) - Math.abs(q.r.off))[0];
    if (r && Math.abs(r.r.off) < 150) rows.push(['Közép szelvénye', r.a.name + ' · ' + fmtSta(r.r.sta) + ' · ' + (r.r.off >= 0 ? 'J ' : 'B ') + Math.abs(r.r.off).toFixed(1) + ' m']);
  }
  $('itab').innerHTML = rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join('');
  $('isheet').classList.add('open'); $('lsheet').classList.remove('open');
}
function renderLayers() {
  const loaded = V3.models();
  const keys = [...new Set([...manifest.map(m => m.file), ...loaded.map(m => m.key)])];
  $('mlist').innerHTML = keys.map(k => {
    const mf = manifest.find(m => m.file === k), m = loaded.find(x => x.key === k);
    const name = m ? m.H.name : mf.name, on = m ? m.on : false;
    const info = m ? Math.round(m.H.ni / 3 / 1000) + 'e háromszög' : 'nincs betöltve';
    return `<div class="grp"><input type="checkbox" data-m="${esc(k)}" ${on ? 'checked' : ''}> ${esc(name)} <small>${info}</small>${m ? `<button class="lnk" data-f="${esc(k)}">Mutasd</button>` : ''}</div>` +
      (m && on ? `<div class="cats">${m.H.cats.map((c, i) => `<label><input type="checkbox" data-mk="${esc(k)}" data-c="${i}" ${m.catOn[i] ? 'checked' : ''}><span class="sw" style="background:${hex(c.col)}"></span>${esc(c.name)}<em>${c.n} db</em></label>`).join('')}</div>` : '');
  }).join('') || '<p>Nincs 3D modell. Tölts be egy .szm fájlt.</p>';
  $('mlist').querySelectorAll('[data-m]').forEach(cb => cb.onchange = async () => {
    const k = cb.dataset.m; LS.set('m3:' + k, cb.checked ? '1' : '0');
    const m = V3.models().find(x => x.key === k);
    if (cb.checked && !m) await loadModelFile(k, fetchBuf(k));
    else if (m) V3.setModelOn(m, cb.checked);
    renderLayers(); if (lastYX) update3d(...lastYX);
  });
  $('mlist').querySelectorAll('[data-c]').forEach(cb => cb.onchange = () => {
    const m = V3.models().find(x => x.key === cb.dataset.mk); V3.setCatOn(m, +cb.dataset.c, cb.checked);
    if (lastYX) update3d(...lastYX);
  });
  $('mlist').querySelectorAll('[data-f]').forEach(b => b.onclick = () => { const m = V3.models().find(x => x.key === b.dataset.f); if (m) { V3.focusModel(m); $('lsheet').classList.remove('open'); } });
}

$('b3d').onclick = () => open3d();
$('bMap').onclick = () => { document.body.classList.remove('mode3d'); $('isheet').classList.remove('open'); $('lsheet').classList.remove('open'); map.invalidateSize(); };
$('bMe').onclick = () => { if (!V3.centerOnMe()) warn('Még nincs GPS pozíció (Teszt módban koppints a térképre).'); };
$('bLayers').onclick = () => { renderLayers(); $('lsheet').classList.add('open'); $('isheet').classList.remove('open'); };
$('bLClose').onclick = () => $('lsheet').classList.remove('open');
$('bIClose').onclick = () => { $('isheet').classList.remove('open'); V3.clearSel(); };
$('bIFocus').onclick = () => { if (curPick) V3.focusEl(curPick.model, curPick.el); $('isheet').classList.remove('open'); };
$('bLoadM').onclick = () => $('mfile').click();
$('mfile').onchange = async () => {
  const f = $('mfile').files[0]; if (!f) return;
  if (!v3ready) await open3d();
  const m = await loadModelFile(f.name, () => f.arrayBuffer());
  if (m) V3.focusModel(m);
  $('mfile').value = '';
};
loadManifest();
window.__3d = { open3d, update3d, models: () => V3.models() };
})();
