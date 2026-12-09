import re, json, gzip, struct, sys, numpy as np
src, dst = sys.argv[1], sys.argv[2]
x = open(src, encoding='utf-8').read()
# tengely (állomásoláshoz és körvonalhoz)
L = [(float(a), float(c), float(b)) for a, b, c in re.findall(r'<Line staStart="([\d.]+)"><Start>([\d.]+) ([\d.]+)</Start>', x)]
ax = np.array([[e, n] for _, e, n in L]); axs = np.array([s for s, _, _ in L])
SURF = [  # (név a fájlban kezdete, rövid név, szín, alapból kikapcsolva)
    ('Terv - foldmu felszin', 'Terv földmű-felszín (védőréteg teteje + rézsű + árok)', (190, 152, 104), False),
    ('Terv - F100A50 alja', 'Terv F100A50 alja (védőréteg teteje − 1,00 m)', (140, 108, 78), True),
    ('IFC M1 vedoreteg teteje', 'IFC védőréteg teteje 30+500–31+800', (150, 156, 166), True),
    ('Repules', 'Repülés 2026.12.02–03', (112, 138, 104), True)]
blocks = re.findall(r'<Surface name="([^"]*)" desc="([^"]*)">(.*?)</Surface>', x, re.S)
from scipy.spatial import cKDTree
kd = cKDTree(ax)
def fmt(s): k = int(s // 1000); return f'{k}+{s - k * 1000:06.2f}'
els = []; cats = []
for key, short, col, off in SURF:
    nm, desc, body = next(b for b in blocks if b[0].startswith(key))
    P = re.findall(r'<P id="(\d+)">([-\d.]+) ([-\d.]+) ([-\d.]+)</P>', body)
    ids = np.array([int(p[0]) for p in P]); V = np.array([[float(p[2]), float(p[1]), float(p[3])] for p in P])
    idx = np.full(ids.max() + 1, -1); idx[ids] = np.arange(len(ids))
    Fc = np.array([[int(a), int(b), int(c)] for a, b, c in re.findall(r'<F>(\d+) (\d+) (\d+)</F>', body)])
    T = idx[Fc]; T = T[(T >= 0).all(1)]
    cen = V[T].mean(1)[:, :2]; _, ii = kd.query(cen); sta = axs[ii]
    bins = (sta // 100).astype(int)
    ncat = 0
    for b in np.unique(bins):
        t = T[bins == b]; u, inv = np.unique(t.ravel(), return_inverse=True)
        v = V[u]; tt = inv.reshape(-1, 3)
        s0, s1 = b * 100, b * 100 + 100
        els.append(dict(n=f'{short.split(" (")[0]} {fmt(max(s0, 27200))}–{fmt(min(s1, 31800))}', c=short, g='M1 Colas', col=list(col),
                        p={'Felület': nm, 'Leírás': desc, 'Szelvény': f'{fmt(max(s0, 27200))} – {fmt(min(s1, 31800))}', 'Forrás': 'Colas_M1_27200-31800_modell_EOV.xml (közelítő modell, nem kitűzési adat)'},
                        v=v, t=tt))
        ncat += 1
    cats.append((short, col, off)); print(short, 'pont', len(V), 'háromszög', len(T), 'darab', ncat)
allv = np.concatenate([e['v'] for e in els]); origin = np.round((allv.min(0) + allv.max(0)) / 2)
vb, ib, meta, C = [], [], [], {}; vo = io = 0
for e in els:
    nv, nt = len(e['v']), len(e['t'])
    vb.append(np.round((e['v'] - origin) * 1000).astype(np.int64)); ib.append(e['t'] + vo)
    bb = np.concatenate([e['v'].min(0), e['v'].max(0)])
    meta.append(dict(n=e['n'], c=e['c'], g=e['g'], col=e['col'], vs=vo, vk=nv, s=io, k=nt * 3, bb=[round(q, 2) for q in bb.tolist()], p=e['p']))
    c = C.setdefault(e['c'], dict(name=e['c'], s=io, k=0, col=e['col'], n=0, off=dict((a, o) for a, _, o in cats)[e['c']]))
    c['k'] += nt * 3; c['n'] += 1; vo += nv; io += nt * 3
V = np.concatenate(vb); I = np.concatenate(ib).ravel()
Vd = np.diff(V, axis=0, prepend=np.zeros((1, 3), np.int64)).astype(np.int32); Id = np.diff(I, prepend=0).astype(np.int32)
# körvonal: a tengely ±80 m-es sávja
d = np.gradient(ax, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]; nrm = np.column_stack([-d[:, 1], d[:, 0]])
sel = np.r_[0:len(ax):5, len(ax) - 1]
hull = [[round(q, 2) for q in p] for p in np.vstack([ax[sel] + 80 * nrm[sel], (ax[sel] - 80 * nrm[sel])[::-1]]).tolist()]
H = dict(v=1, name='M1 27+200–31+800 (Colas)', origin=origin.tolist(), nv=int(len(V)), ni=int(len(I)), cats=list(C.values()), els=meta, hull=hull,
         bbox=[round(q, 2) for q in np.concatenate([allv.min(0), allv.max(0)]).tolist()])
hj = json.dumps(H, ensure_ascii=False, separators=(',', ':')).encode(); hj += b' ' * ((4 - len(hj) % 4) % 4)
with gzip.open(dst, 'wb', 9) as f: f.write(b'SZM1' + struct.pack('<I', len(hj)) + hj + Vd.tobytes() + Id.tobytes())
print('kész', dst, len(meta), 'elem', len(I) // 3, 'háromszög', 'bbox', H['bbox'])
