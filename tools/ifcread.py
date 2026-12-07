"""Minimal IFC2x3 STEP reader -> triangle meshes per product (world coords)."""
import re, sys, math
import numpy as np

# ---------- STEP tokenising ----------
def decode_str(s):
    s = s.replace("''", "'")
    def x2(m):
        h = m.group(1); return ''.join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h), 4))
    s = re.sub(r'\\X2\\([0-9A-Fa-f]+)\\X0\\', x2, s)
    s = re.sub(r'\\X\\([0-9A-Fa-f]{2})', lambda m: bytes([int(m.group(1), 16)]).decode('latin-1'), s)
    s = re.sub(r'\\S\\(.)', lambda m: chr(ord(m.group(1)) + 128), s)
    return s

class Ref(int):
    pass

def parse_args(s):
    """parse 'a,b,(c,d)' -> python list"""
    i, n = 0, len(s)
    stack = [[]]
    while i < n:
        c = s[i]
        if c == '(':
            stack.append([]); i += 1
        elif c == ')':
            v = stack.pop(); stack[-1].append(v); i += 1
        elif c == ',' or c == ' ' or c == '\n' or c == '\r':
            i += 1
        elif c == "'":
            j = i + 1
            while True:
                j = s.index("'", j)
                if j + 1 < n and s[j + 1] == "'": j += 2; continue
                break
            stack[-1].append(decode_str(s[i + 1:j])); i = j + 1
        elif c == '#':
            j = i + 1
            while j < n and s[j].isdigit(): j += 1
            stack[-1].append(Ref(int(s[i + 1:j]))); i = j
        elif c == '$' or c == '*':
            stack[-1].append(None); i += 1
        elif c == '.':
            j = s.index('.', i + 1)
            if s[i + 1:j].replace('E', '').replace('-', '').isdigit() or s[i + 1:j] == '':
                # number like .5 (rare)
                k = i + 1
                while k < n and s[k] not in ',)': k += 1
                stack[-1].append(float(s[i:k])); i = k
            else:
                stack[-1].append('.' + s[i + 1:j] + '.'); i = j + 1
        elif c.isalpha():  # typed value IFCLABEL('x')
            j = s.index('(', i)
            k, depth = j, 0
            while True:
                if s[k] == '(': depth += 1
                elif s[k] == ')':
                    depth -= 1
                    if depth == 0: break
                elif s[k] == "'":
                    k = s.index("'", k + 1)
                    while k + 1 < n and s[k + 1] == "'": k = s.index("'", k + 2)
                k += 1
            inner = parse_args(s[j + 1:k])
            stack[-1].append(inner[0] if inner else None); i = k + 1
        else:
            j = i
            while j < n and s[j] not in ',)': j += 1
            t = s[i:j].strip()
            try: stack[-1].append(float(t))
            except ValueError: stack[-1].append(t)
            i = j
    return stack[0]

LINE = re.compile(r'#(\d+)\s*=\s*([A-Z0-9_]+)\s*\((.*)\)\s*;\s*$', re.S)
NUMS = re.compile(r'[-+0-9.Ee]+')
REFS = re.compile(r'#(\d+)')

class IfcFile:
    def __init__(self, path, log=print):
        self.pts = {}; self.loops = {}; self.bounds = {}; self.faces = {}
        self.raw = {}; self.types = {}; self.cache = {}; self.unknown = {}
        buf = ''
        with open(path, 'r', encoding='latin-1') as f:
            data = False
            for line in f:
                if not data:
                    if line.startswith('DATA;'): data = True
                    continue
                if buf: buf += line
                else: buf = line
                if not buf.rstrip().endswith(';'): continue
                st, buf = buf, ''
                if st.startswith('ENDSEC'): break
                m = LINE.match(st.strip())
                if not m: continue
                i, t, a = int(m.group(1)), m.group(2), m.group(3)
                if t == 'IFCCARTESIANPOINT':
                    v = [float(x) for x in NUMS.findall(a)]
                    self.pts[i] = (v + [0.0, 0.0])[:3]
                elif t == 'IFCPOLYLOOP':
                    self.loops[i] = [int(x) for x in REFS.findall(a)]
                elif t in ('IFCFACEOUTERBOUND', 'IFCFACEBOUND'):
                    self.bounds[i] = (int(REFS.search(a).group(1)), '.F.' not in a, t == 'IFCFACEOUTERBOUND')
                elif t == 'IFCFACE':
                    self.faces[i] = [int(x) for x in REFS.findall(a)]
                else:
                    self.raw[i] = a; self.types[i] = t
        log(f'  parsed: {len(self.pts)} pts, {len(self.faces)} faces, {len(self.raw)} other')

    def get(self, i):
        if i in self.cache: return self.cache[i]
        v = (self.types[i], parse_args(self.raw[i])); self.cache[i] = v
        return v

    def of_type(self, *ts):
        return [i for i, t in self.types.items() if t in ts]

    # ---------- transforms ----------
    def axis2(self, i):
        if i is None: return np.eye(4)
        t, a = self.get(i)
        loc = np.array(self.pts[a[0]])
        if t == 'IFCAXIS2PLACEMENT2D':
            x = np.array((self.dir(a[1]) if a[1] else [1, 0, 0]) + [0])[:3]
            z = np.array([0, 0, 1.0])
        else:
            z = np.array(self.dir(a[1]) if a[1] else [0, 0, 1.0])
            x = np.array(self.dir(a[2]) if len(a) > 2 and a[2] else [1.0, 0, 0])
        z = z / np.linalg.norm(z)
        x = x - np.dot(x, z) * z; x = x / np.linalg.norm(x)
        y = np.cross(z, x)
        M = np.eye(4); M[:3, 0] = x; M[:3, 1] = y; M[:3, 2] = z; M[:3, 3] = loc
        return M

    def dir(self, i):
        t, a = self.get(i); v = [float(x) for x in a[0]]
        return (v + [0.0, 0.0])[:3]

    def placement(self, i):
        key = ('pl', i)
        if key in self.cache: return self.cache[key]
        if i is None: return np.eye(4)
        t, a = self.get(i)
        M = self.axis2(a[1])
        if a[0] is not None: M = self.placement(a[0]) @ M
        self.cache[key] = M
        return M

    def cto(self, i):  # IfcCartesianTransformationOperator3D(axis1, axis2, origin, scale, axis3)
        t, a = self.get(i)
        x = np.array(self.dir(a[0])) if a[0] else np.array([1.0, 0, 0])
        y0 = np.array(self.dir(a[1])) if a[1] else np.array([0, 1.0, 0])
        z = np.array(self.dir(a[4])) if len(a) > 4 and a[4] else np.cross(x, y0)
        z /= np.linalg.norm(z); x = x - np.dot(x, z) * z; x /= np.linalg.norm(x); y = np.cross(z, x)
        s = a[3] if a[3] is not None else 1.0
        M = np.eye(4); M[:3, 0] = x * s; M[:3, 1] = y * s; M[:3, 2] = z * s; M[:3, 3] = self.pts[a[2]]
        return M

    # ---------- geometry ----------
    def tri_faces(self, face_ids, out):
        P = self.pts
        for fid in face_ids:
            bs = self.faces.get(fid)
            if not bs: continue
            outer, holes = None, []
            for b in bs:
                lp, ori, isout = self.bounds[b]
                pts = [P[k] for k in self.loops[lp]]
                if not ori: pts = pts[::-1]
                if isout and outer is None: outer = pts
                else: holes.append(pts)
            if outer is None: outer = holes.pop(0) if holes else None
            if not outer or len(outer) < 3: continue
            if len(outer) == 3 and not holes: out.append(outer); continue
            if len(outer) == 4 and not holes:
                out.append([outer[0], outer[1], outer[2]]); out.append([outer[0], outer[2], outer[3]]); continue
            for tri in triangulate_polygon(outer, holes): out.append(tri)

    def item_tris(self, i, M, out):
        t, a = self.get(i)
        tris = []
        if t == 'IFCFACETEDBREP':
            _, sh = self.get(a[0]); self.tri_faces(sh[0], tris)
        elif t in ('IFCCLOSEDSHELL', 'IFCOPENSHELL', 'IFCCONNECTEDFACESET'):
            self.tri_faces(a[0], tris)
        elif t in ('IFCFACEBASEDSURFACEMODEL', 'IFCSHELLBASEDSURFACEMODEL'):
            for s in a[0]: self.item_tris(s, M, out)
            return
        elif t == 'IFCMAPPEDITEM':
            _, rm = self.get(a[0])  # RepresentationMap(origin, rep)
            Mo = self.axis2(rm[0]) if self.types.get(rm[0], '').startswith('IFCAXIS2') else np.eye(4)
            Mt = self.cto(a[1]) if a[1] else np.eye(4)
            _, rep = self.get(rm[1])
            for it in rep[3]: self.item_tris(it, M @ Mt @ Mo, out)
            return
        elif t == 'IFCEXTRUDEDAREASOLID':
            tris = self.extrude(a)
        elif t in ('IFCBOOLEANCLIPPINGRESULT', 'IFCBOOLEANRESULT'):
            self.item_tris(a[1], M, out); return  # first operand only
        else:
            self.unknown[t] = self.unknown.get(t, 0) + 1
            return
        if tris:
            arr = np.asarray(tris, dtype=np.float64).reshape(-1, 3)
            arr = arr @ M[:3, :3].T + M[:3, 3]
            out.append(arr.reshape(-1, 3, 3))

    def profile(self, i):
        t, a = self.get(i)
        if t == 'IFCARBITRARYCLOSEDPROFILEDEF':
            _, pl = self.get(a[2]); pts = [self.pts[k][:2] for k in pl[0]]
            if len(pts) > 1 and pts[0] == pts[-1]: pts = pts[:-1]
            return pts
        if t == 'IFCRECTANGLEPROFILEDEF':
            M = self.axis2(a[2]); w, h = a[3] / 2, a[4] / 2
            return [(M @ [x, y, 0, 1])[:2].tolist() for x, y in ((-w, -h), (w, -h), (w, h), (-w, h))]
        if t == 'IFCCIRCLEPROFILEDEF':
            M = self.axis2(a[2]); r = a[3]; n = 16
            return [(M @ [r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), 0, 1])[:2].tolist() for k in range(n)]
        self.unknown[t] = self.unknown.get(t, 0) + 1
        return None

    def extrude(self, a):
        prof = self.profile(a[0])
        if not prof: return []
        P = self.axis2(a[1]); d = np.array(self.dir(a[2])); d /= np.linalg.norm(d); depth = a[3]
        base = [np.array([x, y, 0.0]) for x, y in prof]
        top = [b + d * depth for b in base]
        tris = []
        cap = triangulate_polygon([b.tolist() for b in base], [])
        for t in cap: tris.append(t[::-1]); tris.append([(np.array(p) + d * depth).tolist() for p in t])
        n = len(base)
        for k in range(n):
            b0, b1, t0, t1 = base[k], base[(k + 1) % n], top[k], top[(k + 1) % n]
            tris.append([b0.tolist(), b1.tolist(), t1.tolist()]); tris.append([b0.tolist(), t1.tolist(), t0.tolist()])
        arr = np.asarray(tris).reshape(-1, 3)
        arr = arr @ P[:3, :3].T + P[:3, 3]
        return arr.reshape(-1, 3, 3).tolist()

    def product_mesh(self, pid):
        t, a = self.get(pid)
        if len(a) < 7 or a[6] is None: return None
        M = self.placement(a[5])
        _, pds = self.get(a[6])
        out = []
        reps = [self.get(r)[1] for r in pds[2]]
        body = [r for r in reps if r[1] in ('Body', 'Facetation')] or reps
        for r in body[:1]:
            for it in r[3]: self.item_tris(it, M, out)
        if not out: return None
        return np.concatenate(out)


def triangulate_polygon(outer, holes):
    """Ear clipping on the best-fit plane; holes bridged naively."""
    pts = np.asarray(outer, dtype=np.float64)
    if len(pts) < 3: return []
    # Newell normal
    nrm = np.zeros(3)
    for k in range(len(pts)):
        p, q = pts[k], pts[(k + 1) % len(pts)]
        nrm += [(p[1] - q[1]) * (p[2] + q[2]), (p[2] - q[2]) * (p[0] + q[0]), (p[0] - q[0]) * (p[1] + q[1])]
    ax = int(np.argmax(np.abs(nrm)))
    i0, i1 = [(1, 2), (2, 0), (0, 1)][ax]
    sgn = 1 if nrm[ax] >= 0 else -1
    poly = list(range(len(pts)))
    allp = [tuple(p) for p in pts]
    for h in holes:
        if len(h) < 3: continue
        hp = np.asarray(h); hi = int(np.argmax(hp[:, i0]))
        oi = int(np.argmin([((pts[k][i0] - hp[hi][i0]) ** 2 + (pts[k][i1] - hp[hi][i1]) ** 2) for k in range(len(pts))]))
        base = len(allp); allp.extend(tuple(p) for p in h)
        hidx = [base + ((hi + k) % len(h)) for k in range(len(h))] + [base + hi]
        pos = poly.index(oi)
        poly = poly[:pos + 1] + hidx + [oi] + poly[pos + 1:]
    P2 = [(p[i0] * sgn, p[i1]) for p in allp]
    def area2(a, b, c): return (P2[b][0] - P2[a][0]) * (P2[c][1] - P2[a][1]) - (P2[b][1] - P2[a][1]) * (P2[c][0] - P2[a][0])
    def inside(p, a, b, c):
        return area2(a, b, p) >= 0 and area2(b, c, p) >= 0 and area2(c, a, p) >= 0
    res = []; V = poly[:]; guard = 0
    while len(V) > 3 and guard < 10000:
        guard += 1; ear = False
        for k in range(len(V)):
            a, b, c = V[k - 1], V[k], V[(k + 1) % len(V)]
            if area2(a, b, c) <= 1e-12: continue
            if any(inside(p, a, b, c) for p in V if p not in (a, b, c) and P2[p] not in (P2[a], P2[b], P2[c])): continue
            res.append((a, b, c)); V.pop(k); ear = True; break
        if not ear: break
    if len(V) >= 3:
        for k in range(1, len(V) - 1): res.append((V[0], V[k], V[k + 1]))
    return [[list(allp[i]) for i in t] for t in res]
