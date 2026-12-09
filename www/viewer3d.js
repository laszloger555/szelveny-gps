// Szelvény GPS – 3D modellnéző (WebGL2, külső könyvtár nélkül)
// Koordináták: x = EOV Y (kelet), y = EOV X (észak), z = Balti magasság. Jelenet-origó: sceneO (float64), GPU-n relatív float32.
window.V3 = (() => {
  let nextMi = 0, gl, cv, prog, pinMesh, sceneO = null, models = [], raf = 0, dirty = true, sel = -1, gps = null, onPick = null;
  const cam = { t: [0, 0, 0], dist: 300, yaw: -2.2, pitch: 0.5 };
  const SKY = [0.82, 0.86, 0.9];

  const VS = `#version 300 es
in vec3 aP; in vec4 aC; in uint aI;
uniform mat4 uVP; uniform mat4 uM;
out vec3 vP; out vec3 vC; flat out uint vI;
void main(){ vec4 w = uM * vec4(aP,1.0); vP = w.xyz; vC = aC.rgb; vI = aI; gl_Position = uVP * w; }`;
  const FS = `#version 300 es
precision highp float; precision highp int;
in vec3 vP; in vec3 vC; flat in uint vI;
uniform uint uSel; uniform int uPick; uniform vec3 uEye; uniform float uFog; uniform vec3 uSky;
out vec4 o;
void main(){
  if (uPick == 1) { uint id = vI + 1u; o = vec4(float(id & 255u), float((id >> 8) & 255u), float((id >> 16) & 255u), 255.0) / 255.0; return; }
  vec3 n = normalize(cross(dFdx(vP), dFdy(vP)));
  float d1 = abs(dot(n, normalize(vec3(0.35, 0.45, 0.82))));
  float d2 = abs(dot(n, normalize(vec3(-0.6, -0.3, 0.3))));
  vec3 c = vC * (0.38 + 0.55 * d1 + 0.18 * d2);
  if (vI == uSel) c = mix(c, vec3(1.0, 0.42, 0.07), 0.6);
  float f = clamp(length(vP - uEye) / uFog, 0.0, 1.0);
  o = vec4(mix(c, uSky, f * f * 0.7), 1.0);
}`;

  // ---------- math ----------
  const persp = (fy, a, n, f) => { const t = 1 / Math.tan(fy / 2), r = 1 / (n - f); return [t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (n + f) * r, -1, 0, 0, 2 * n * f * r, 0]; };
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]], cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = a => { const l = Math.hypot(...a) || 1; return a.map(x => x / l); }, dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  function lookAt(e, t, u) { const z = norm(sub(e, t)), x = norm(cross(u, z)), y = cross(z, x); return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -dot(x, e), -dot(y, e), -dot(z, e), 1]; }
  function mul(a, b) { const o = new Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; }
  const I4 = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
  function eye() { const cp = Math.cos(cam.pitch); return [cam.t[0] + cam.dist * cp * Math.cos(cam.yaw), cam.t[1] + cam.dist * cp * Math.sin(cam.yaw), cam.t[2] + cam.dist * Math.sin(cam.pitch)]; }

  function sh(type, src) { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; }

  function init(canvas, pickCb) {
    cv = canvas; onPick = pickCb;
    gl = cv.getContext('webgl2', { antialias: true, preserveDrawingBuffer: false });
    if (!gl) throw new Error('A készülék nem támogatja a WebGL2-t');
    prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FS));
    gl.bindAttribLocation(prog, 0, 'aP'); gl.bindAttribLocation(prog, 1, 'aC'); gl.bindAttribLocation(prog, 2, 'aI');
    gl.linkProgram(prog); if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    prog.u = {}; ['uVP', 'uM', 'uSel', 'uPick', 'uEye', 'uFog', 'uSky'].forEach(n => prog.u[n] = gl.getUniformLocation(prog, n));
    pinMesh = makePin();
    bindGestures();
    new ResizeObserver(() => { dirty = true; }).observe(cv);
    loop();
  }

  function upload(P, C, ID, IDX) {
    const vao = gl.createVertexArray(); gl.bindVertexArray(vao);
    const b = (data, loc, size, type, norm, int) => { const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); gl.enableVertexAttribArray(loc); if (int) gl.vertexAttribIPointer(loc, size, type, 0, 0); else gl.vertexAttribPointer(loc, size, type, norm, 0, 0); return buf; };
    const bufs = [b(P, 0, 3, gl.FLOAT, false), b(C, 1, 4, gl.UNSIGNED_BYTE, true), b(ID, 2, 1, gl.UNSIGNED_INT, false, true)];
    const ib = gl.createBuffer(); gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ib); gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, IDX, gl.STATIC_DRAW);
    gl.bindVertexArray(null); bufs.push(ib);
    return { vao, bufs };
  }

  function makePin() { // narancs gombostű: kúp + gömb-szerű fej, egységnyi magas
    const P = [], IDX = [], n = 16;
    const ring = (z, r) => { const s = P.length / 3; for (let i = 0; i < n; i++) P.push(r * Math.cos(2 * Math.PI * i / n), r * Math.sin(2 * Math.PI * i / n), z); return s; };
    P.push(0, 0, 0); const r1 = ring(0.7, 0.28), r2 = ring(0.95, 0.3), r3 = ring(1.15, 0.2); P.push(0, 0, 1.25); const top = P.length / 3 - 1;
    for (let i = 0; i < n; i++) { const j = (i + 1) % n; IDX.push(0, r1 + j, r1 + i, r1 + i, r1 + j, r2 + j, r1 + i, r2 + j, r2 + i, r2 + i, r2 + j, r3 + j, r2 + i, r3 + j, r3 + i, r3 + i, r3 + j, top); }
    const nv = P.length / 3, C = new Uint8Array(nv * 4), ID = new Uint32Array(nv).fill(0xfffffe);
    for (let i = 0; i < nv; i++) C.set([255, 106, 19, 255], i * 4);
    return Object.assign(upload(new Float32Array(P), C, ID, new Uint32Array(IDX)), { count: IDX.length });
  }

  async function decode(buf) {
    let u8 = new Uint8Array(buf);
    if (u8[0] === 0x1f && u8[1] === 0x8b) {
      buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      u8 = new Uint8Array(buf);
    }
    if (String.fromCharCode(...u8.subarray(0, 4)) !== 'SZM1') throw new Error('Nem .szm modellfájl');
    const hl = new DataView(buf).getUint32(4, true);
    const H = JSON.parse(new TextDecoder().decode(u8.subarray(8, 8 + hl)));
    const off = 8 + hl;
    return { H, Vd: new Int32Array(buf, off, H.nv * 3), Id: new Int32Array(buf, off + H.nv * 12, H.ni) };
  }

  async function addModel(buf, key) {
    const { H, Vd, Id } = await decode(buf);
    if (!sceneO) sceneO = H.origin.slice();
    const mi = (nextMi++) & 0xff;
    const o = [H.origin[0] - sceneO[0], H.origin[1] - sceneO[1], H.origin[2] - sceneO[2]];
    const P = new Float32Array(H.nv * 3); let x = 0, y = 0, z = 0;
    for (let i = 0; i < H.nv; i++) { x += Vd[3 * i]; y += Vd[3 * i + 1]; z += Vd[3 * i + 2]; P[3 * i] = o[0] + x / 1000; P[3 * i + 1] = o[1] + y / 1000; P[3 * i + 2] = o[2] + z / 1000; }
    const IDX = new Uint32Array(H.ni); let c = 0; for (let i = 0; i < H.ni; i++) { c += Id[i]; IDX[i] = c; }
    const C = new Uint8Array(H.nv * 4), ID = new Uint32Array(H.nv);
    H.els.forEach((e, ei) => { for (let v = e.vs; v < e.vs + e.vk; v++) { C[4 * v] = e.col[0]; C[4 * v + 1] = e.col[1]; C[4 * v + 2] = e.col[2]; C[4 * v + 3] = 255; ID[v] = (mi << 16) | ei; } });
    const g = upload(P, C, ID, IDX);
    const m = Object.assign(g, { key, H, P, IDX, on: true, catOn: H.cats.map(c => !c.off), mi });
    models.push(m); dirty = true;
    return m;
  }
  function removeModel(key) {
    const m = models.find(x => x.key === key); if (!m) return;
    m.bufs.forEach(b => gl.deleteBuffer(b)); gl.deleteVertexArray(m.vao); m.removed = true; m.on = false; m.P = m.IDX = null;
    models = models.filter(x => x !== m); dirty = true;
    if (sel >= 0 && (sel >> 16) === m.mi) sel = -1;
  }

  // ---------- render ----------
  function frame(pick) {
    const w = cv.clientWidth * devicePixelRatio | 0, h = cv.clientHeight * devicePixelRatio | 0;
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    gl.viewport(0, 0, w, h);
    gl.clearColor(pick ? 0 : SKY[0], pick ? 0 : SKY[1], pick ? 0 : SKY[2], 1); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST); gl.disable(gl.CULL_FACE);
    const e = eye();
    const VP = mul(persp(0.9, w / Math.max(1, h), Math.max(0.05, cam.dist * 0.004), cam.dist * 60 + 3000), lookAt(e, cam.t, [0, 0, 1]));
    gl.useProgram(prog);
    gl.uniformMatrix4fv(prog.u.uVP, false, VP); gl.uniformMatrix4fv(prog.u.uM, false, I4);
    gl.uniform1ui(prog.u.uSel, sel >= 0 ? sel : 0xffffff); gl.uniform1i(prog.u.uPick, pick ? 1 : 0);
    gl.uniform3fv(prog.u.uEye, e); gl.uniform1f(prog.u.uFog, cam.dist * 12 + 600); gl.uniform3fv(prog.u.uSky, SKY);
    for (const m of models) {
      if (!m.on) continue;
      gl.bindVertexArray(m.vao);
      m.H.cats.forEach((c, i) => { if (m.catOn[i] && c.k) gl.drawElements(gl.TRIANGLES, c.k, gl.UNSIGNED_INT, c.s * 4); });
    }
    if (gps && !pick) {
      const s = cam.dist * 0.045;
      gl.uniformMatrix4fv(prog.u.uM, false, [s, 0, 0, 0, 0, s, 0, 0, 0, 0, s, 0, gps.p[0], gps.p[1], gps.p[2], 1]);
      gl.bindVertexArray(pinMesh.vao); gl.drawElements(gl.TRIANGLES, pinMesh.count, gl.UNSIGNED_INT, 0);
    }
    gl.bindVertexArray(null);
  }
  function loop() { raf = requestAnimationFrame(loop); if (dirty && cv.clientWidth > 0) { dirty = false; frame(false); } }

  function pickAt(px, py) {
    if (!models.length) return null;
    const fb = gl.createFramebuffer(), w = cv.width, h = cv.height;
    const tex = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, tex); gl.renderbufferStorage(gl.RENDERBUFFER, gl.RGBA8, w, h);
    const dep = gl.createRenderbuffer(); gl.bindRenderbuffer(gl.RENDERBUFFER, dep); gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.RENDERBUFFER, tex);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, dep);
    gl.disable(gl.BLEND); frame(true);
    const px2 = new Uint8Array(4); gl.readPixels(px * devicePixelRatio | 0, h - (py * devicePixelRatio | 0) - 1, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px2);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(fb); gl.deleteRenderbuffer(tex); gl.deleteRenderbuffer(dep);
    dirty = true;
    const id = px2[0] | (px2[1] << 8) | (px2[2] << 16);
    if (!id || id >= 0xffffff) return null;
    const g = id - 1, m = models.find(x => x.mi === (g >> 16));
    return m ? { gid: g, model: m, el: m.H.els[g & 0xffff], ei: g & 0xffff } : null;
  }

  // ---------- gestures ----------
  function bindGestures() {
    const pts = new Map(); let last = null, moved = 0, downT = 0, lastTap = 0;
    const pan = (dx, dy) => {
      const k = cam.dist * 0.0016 / Math.max(0.5, devicePixelRatio / 2);
      const fx = -Math.cos(cam.yaw), fy = -Math.sin(cam.yaw), rx = -fy, ry = fx;
      cam.t[0] += (-dx * rx + dy * fx) * k * 1.2; cam.t[1] += (-dx * ry + dy * fy) * k * 1.2; follow(false);
    };
    cv.addEventListener('pointerdown', e => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); last = null; if (pts.size === 1) { moved = 0; downT = Date.now(); } });
    cv.addEventListener('pointermove', e => {
      if (!pts.has(e.pointerId)) return;
      const prev = pts.get(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]);
      const dx = e.clientX - prev[0], dy = e.clientY - prev[1]; moved += Math.abs(dx) + Math.abs(dy);
      if (pts.size === 1) {
        if (e.buttons === 2 || e.shiftKey) pan(dx, dy);
        else { cam.yaw -= dx * 0.006; cam.pitch = Math.min(1.55, Math.max(0.03, cam.pitch + dy * 0.005)); }
      } else if (pts.size === 2) {
        const [a, b] = [...pts.values()]; const d = Math.hypot(a[0] - b[0], a[1] - b[1]), mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        if (last) {
          cam.dist = Math.min(20000, Math.max(3, cam.dist * last.d / d));
          const mdx = mid[0] - last.mid[0], mdy = mid[1] - last.mid[1], ang = Math.atan2(b[1] - a[1], b[0] - a[0]);
          const tilt = (mdy) * 0.004;
          if (Math.abs(mdy) > Math.abs(mdx) * 2 && Math.abs(d - last.d) < 3) cam.pitch = Math.min(1.55, Math.max(0.03, cam.pitch + tilt));
          else pan(mdx, mdy);
          cam.yaw += ang - last.ang;
        }
        last = { d, mid, ang: Math.atan2(b[1] - a[1], b[0] - a[0]) };
      }
      dirty = true;
    });
    const up = e => {
      if (pts.size === 1 && moved < 8 && Date.now() - downT < 400) {
        const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
        const now = Date.now(); const hit = pickAt(x, y);
        if (now - lastTap < 320 && hit) { focusEl(hit.model, hit.el); }
        lastTap = now; sel = hit ? hit.gid : -1; dirty = true; onPick && onPick(hit);
      }
      pts.delete(e.pointerId); last = null;
    };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', e => { pts.delete(e.pointerId); last = null; });
    cv.addEventListener('wheel', e => { e.preventDefault(); cam.dist = Math.min(20000, Math.max(3, cam.dist * Math.exp(e.deltaY * 0.001))); dirty = true; }, { passive: false });
    cv.addEventListener('contextmenu', e => e.preventDefault());
  }

  let following = false, followCb = null;
  function follow(on) { if (following !== on) { following = on; followCb && followCb(on); } }

  const toScene = (Y, X, Z) => [Y - sceneO[0], X - sceneO[1], (Z ?? sceneO[2]) - sceneO[2]];
  function focusEl(m, e) {
    const b = e.bb; cam.t = toScene((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2);
    cam.dist = Math.max(15, Math.hypot(b[3] - b[0], b[4] - b[1], b[5] - b[2]) * 1.3); follow(false); dirty = true;
  }
  function focusModel(m) {
    const b = m.H.bbox; cam.t = toScene((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2);
    cam.dist = Math.max(40, Math.hypot(b[3] - b[0], b[4] - b[1]) * 0.9); follow(false); dirty = true;
  }

  // Felülről lefelé „lövés”: a legmagasabb modell-felület az adott pontban
  function surfaceAt(Y, X) {
    if (!sceneO) return null;
    const px = Y - sceneO[0], py = X - sceneO[1]; let best = null;
    for (const m of models) {
      if (!m.on || !m.P) continue;
      const P = m.P, IDX = m.IDX;
      m.H.els.forEach((e, ei) => {
        const b = e.bb; if (Y < b[0] || Y > b[3] || X < b[1] || X > b[4]) return;
        const ci = m.H.cats.findIndex(c => c.name === e.c); if (ci >= 0 && !m.catOn[ci]) return;
        if (best && b[5] < best.z) return;
        for (let t = e.s; t < e.s + e.k; t += 3) {
          const a = IDX[t] * 3, bb = IDX[t + 1] * 3, c = IDX[t + 2] * 3;
          const x1 = P[a], y1 = P[a + 1], x2 = P[bb], y2 = P[bb + 1], x3 = P[c], y3 = P[c + 1];
          const d = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3); if (Math.abs(d) < 1e-9) continue;
          const l1 = ((y2 - y3) * (px - x3) + (x3 - x2) * (py - y3)) / d, l2 = ((y3 - y1) * (px - x3) + (x1 - x3) * (py - y3)) / d, l3 = 1 - l1 - l2;
          if (l1 < -1e-6 || l2 < -1e-6 || l3 < -1e-6) continue;
          const z = l1 * P[a + 2] + l2 * P[bb + 2] + l3 * P[c + 2] + sceneO[2];
          if (!best || z > best.z) best = { z, el: e, model: m };
        }
      });
    }
    return best;
  }

  function setGPS(Y, X) {
    if (!sceneO) return null;
    const s = surfaceAt(Y, X);
    const z = s ? s.z : (gps ? gps.p[2] + sceneO[2] : cam.t[2] + sceneO[2]);
    gps = { p: toScene(Y, X, z), Y, X };
    if (following) { cam.t = gps.p.slice(); }
    dirty = true; return s;
  }
  function centerOnMe() { if (!gps) return false; cam.t = gps.p.slice(); cam.dist = Math.min(cam.dist, 120); follow(true); dirty = true; return true; }
  function setCatOn(m, i, on) { m.catOn[i] = on; dirty = true; }
  function setModelOn(m, on) { m.on = on; dirty = true; }
  function clearSel() { sel = -1; dirty = true; }
  function invalidate() { dirty = true; }

  return { init, addModel, removeModel, models: () => models, focusModel, focusEl, setGPS, centerOnMe, setCatOn, setModelOn, clearSel, invalidate, surfaceAt, onFollow: cb => followCb = cb, follow, cam, decode };
})();
