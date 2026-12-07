"""IFC -> .szm (Szelvény GPS 3D modell) konverter.
Használat: python3 convert.py bemenet.ifc kimenet.szm [--cell 0.03] [--name "B1 híd"]
"""
import sys, re, json, gzip, struct, argparse, collections, time
import numpy as np
sys.path.insert(0, __file__.rsplit('/', 1)[0] if '/' in __file__ else '.')
from ifcread import IfcFile

PRODUCT_TYPES = ('IFCBUILDINGELEMENTPROXY', 'IFCRAILING', 'IFCBEAM', 'IFCSLAB', 'IFCWALL', 'IFCWALLSTANDARDCASE',
                 'IFCCOLUMN', 'IFCFOOTING', 'IFCPILE', 'IFCMEMBER', 'IFCPLATE', 'IFCCOVERING', 'IFCSTAIR', 'IFCROOF')
REVIT_CAT = {'FELSZ': 'Felszerkezet', 'ALÉP': 'Alépítmény', 'SZERK': 'Szerkezet', 'FÖLD': 'Földmű', 'FÖLDM': 'Földmű',
             'EGYÉB': 'Egyéb', 'KORLÁT': 'Korlát'}
CAT_COLORS = {  # fallback színek
    'Felszerkezet': (176, 180, 186), 'Alépítmény': (150, 156, 166), 'Szerkezet': (170, 174, 180), 'Földmű': (164, 128, 92),
    'Korlát': (70, 78, 88), 'Egyéb': (120, 128, 140),
    'Kopóréteg': (52, 54, 58), 'Kötőréteg': (78, 80, 84), 'Alapréteg': (100, 100, 104), 'Burkolatalap': (150, 140, 120),
    'Humusz': (96, 140, 60), 'Padka réteg 1': (190, 180, 150), 'Padka réteg 2': (180, 168, 136), 'Padka réteg 3': (170, 158, 128),
    'Padka feltöltés': (160, 140, 110), 'Alsó réteg 1': (200, 170, 120), 'Alsó réteg 2': (186, 150, 104), 'Alsó réteg 3': (170, 134, 92),
    'Betonágyazat': (196, 196, 190), 'KVSZ-A1': (210, 210, 205), 'KVSZ-A2': (210, 210, 205),
}
PALETTE = [(230, 120, 40), (60, 130, 220), (60, 170, 90), (200, 70, 150), (40, 160, 180), (200, 160, 40), (130, 90, 200)]


def build_lookup(F):
    """item/rep -> colour, rep/item -> layer name, product -> props"""
    col = {}
    for i, t in F.types.items():
        if t != 'IFCSTYLEDITEM': continue
        a = F.get(i)[1]
        c = None
        try:
            for psa in a[1]:
                styles = F.get(psa)[1][0] if F.types.get(psa) == 'IFCPRESENTATIONSTYLEASSIGNMENT' else [psa]
                for ss in styles:
                    if F.types.get(ss) != 'IFCSURFACESTYLE': continue
                    for el in F.get(ss)[1][2]:
                        ta, ea = F.get(el)
                        if ta in ('IFCSURFACESTYLESHADING', 'IFCSURFACESTYLERENDERING'):
                            r, g, b = F.get(ea[0])[1][1:4]
                            c = (int(r * 255), int(g * 255), int(b * 255)); break
                    if c: break
                if c: break
        except Exception:
            pass
        if c and a[0] is not None: col[a[0]] = c
    layer = {}
    for i, t in F.types.items():
        if t in ('IFCPRESENTATIONLAYERWITHSTYLE', 'IFCPRESENTATIONLAYERASSIGNMENT'):
            a = F.get(i)[1]
            for it in a[2] or []: layer[it] = a[0]
    props = collections.defaultdict(dict)
    for i, t in F.types.items():
        if t != 'IFCRELDEFINESBYPROPERTIES': continue
        a = F.get(i)[1]
        if F.types.get(a[5]) != 'IFCPROPERTYSET': continue
        ps = F.get(a[5])[1]
        for pv in ps[4]:
            tp, b = F.get(pv)
            if tp == 'IFCPROPERTYSINGLEVALUE' and b[2] not in (None, '', '-'):
                v = b[2]
                if isinstance(v, float): v = round(v, 3)
                for o in a[4]: props[o][b[0]] = v
    return col, layer, props


def items_of(F, pid):
    a = F.get(pid)[1]
    if len(a) < 7 or a[6] is None: return [], []
    reps = F.get(a[6])[1][2]
    items = []
    stack = []
    for r in reps:
        stack += F.get(r)[1][3]
    while stack:
        it = stack.pop(); items.append(it)
        if F.types.get(it) == 'IFCMAPPEDITEM':
            rm = F.get(F.get(it)[1][0])[1]; stack += F.get(rm[1])[1][3]; items.append(rm[1])
    return reps, items


def weld(m, cell):
    v = m.reshape(-1, 3)
    q = np.round(v / cell).astype(np.int64)
    u, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
    t = inv.reshape(-1, 3)
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    if len(t):
        _, ui = np.unique(np.sort(t, 1), axis=0, return_index=True); t = t[np.sort(ui)]
    return v[first], t


def hull2d(P):
    P = sorted(set(map(tuple, P)))
    if len(P) < 3: return P
    def cr(o, a, b): return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def convert(src, dst, cell, name, log=print):
    t0 = time.time()
    F = IfcFile(src, log)
    col, layer, props = build_lookup(F)
    prods = [i for i in F.types if F.types[i] in PRODUCT_TYPES]
    els = []
    for pid in prods:
        m = F.product_mesh(pid)
        if m is None or not len(m): continue
        a = F.get(pid)[1]
        reps, items = items_of(F, pid)
        c = next((col[x] for x in items if x in col), None)
        lay = next((layer[x] for x in reps + items if x in layer), None)
        pr = props.get(pid, {})
        nm = (a[2] or '').strip()
        if F.types[pid] == 'IFCRAILING' or nm.startswith('Railing') or 'korlát' in nm.lower(): cat = 'Korlát'
        elif nm.startswith('_UVA_'):
            tok = nm.split('_')[2] if len(nm.split('_')) > 2 else ''
            cat = REVIT_CAT.get(tok, 'Egyéb')
        elif lay and ' - ' in lay: cat = lay.rsplit(' - ', 1)[1].strip()
        else: cat = 'Egyéb'
        disp = pr.get('Megnevezés') or re.sub(r'^_UVA_[A-ZÁÉÍÓÖŐÚÜŰ]+_', '', nm.split(':')[0]).replace('_', ' ') or F.types[pid]
        group = pr.get('Építmény elnevezése') or ''
        keep = {}
        for k in ('Építmény elnevezése', 'Megnevezés', 'Tételkód', 'Tételszám', 'Mennyiség', 'NIF tételrendben megadott dimenzió'):
            if k in pr: keep[k] = pr[k]
        for k, v in pr.items():
            if len(keep) >= 14: break
            if k not in keep and not str(k).startswith(('Reference', 'IsExternal', 'LoadBearing', 'ExtendToStructure')) and len(str(v)) < 80:
                keep[k] = v
        if lay and ' - ' in lay: keep['Réteg'] = lay
        if nm: keep['IFC név'] = nm
        keep['GUID'] = a[0]
        if lay and cat in CAT_COLORS: c = CAT_COLORS[cat]          # Civil 3D rétegek: egységes színek
        elif c is None or c == (0, 0, 0): c = CAT_COLORS.get(cat, PALETTE[sum(map(ord, cat)) % len(PALETTE)])
        v, t = weld(m, cell)
        if not len(t): continue
        els.append(dict(n=disp, c=cat, g=group, col=list(c), p=keep, v=v, t=t))
    if not els: raise SystemExit('nincs geometria')
    # sort by category so each category is one contiguous index range
    cats_order = sorted(set(e['c'] for e in els), key=lambda c: (list(CAT_COLORS).index(c) if c in CAT_COLORS else 99, c))
    els.sort(key=lambda e: (cats_order.index(e['c']), e['g'], e['n']))
    allv = np.concatenate([e['v'] for e in els])
    origin = np.round((allv.min(0) + allv.max(0)) / 2, 0)
    vb, ib, meta = [], [], []
    vofs = 0; iofs = 0
    cats = collections.OrderedDict()
    for e in els:
        nv, nt = len(e['v']), len(e['t'])
        vb.append(np.round((e['v'] - origin) * 1000).astype(np.int64)); ib.append(e['t'] + vofs)
        bb = np.concatenate([e['v'].min(0), e['v'].max(0)])
        meta.append(dict(n=e['n'], c=e['c'], g=e['g'], col=e['col'], vs=vofs, vk=nv, s=iofs, k=nt * 3,
                         bb=[round(x, 2) for x in bb.tolist()], p=e['p']))
        cs = cats.setdefault(e['c'], dict(name=e['c'], s=iofs, k=0, col=e['col'], n=0))
        cs['k'] += nt * 3; cs['n'] += 1
        vofs += nv; iofs += nt * 3
    V = np.concatenate(vb); I = np.concatenate(ib).reshape(-1)
    # delta coding for better gzip
    Vd = np.diff(V, axis=0, prepend=np.zeros((1, 3), np.int64)).astype(np.int32)
    Id = np.diff(I, prepend=0).astype(np.int32)
    xy = allv[:, :2]
    step = max(1, len(xy) // 200000)
    hull = [[round(x, 2), round(y, 2)] for x, y in hull2d(np.round(xy[::step], 1).tolist())]
    header = dict(v=1, name=name, origin=origin.tolist(), nv=int(len(V)), ni=int(len(I)), cats=list(cats.values()),
                  els=meta, hull=hull, bbox=[round(x, 2) for x in np.concatenate([allv.min(0), allv.max(0)]).tolist()])
    hj = json.dumps(header, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    hj += b' ' * ((4 - len(hj) % 4) % 4)
    body = b'SZM1' + struct.pack('<I', len(hj)) + hj + Vd.tobytes() + Id.tobytes()
    with gzip.open(dst, 'wb', compresslevel=9) as f: f.write(body)
    log(f'  {name}: {len(meta)} elem, {len(I)//3} háromszög, {len(V)} csúcs, '
        f'kategóriák: {[c["name"] for c in cats.values()]}, {time.time()-t0:.0f}s')
    return header




def update_manifest(folder):
    """models/index.json újraírása a mappában lévő összes .szm alapján (a térképes körvonalakhoz)."""
    import os, glob
    man = []
    for f in sorted(glob.glob(os.path.join(folder, '*.szm'))):
        b = gzip.open(f).read(); n = struct.unpack('<I', b[4:8])[0]; h = json.loads(b[8:8 + n])
        man.append(dict(file=os.path.basename(f), name=h['name'], hull=h['hull'], bbox=h['bbox'], tris=h['ni'] // 3, size=os.path.getsize(f)))
    man.sort(key=lambda m: (-m['tris'] if m['bbox'][3] - m['bbox'][0] > 1000 else 0, m['name']))
    json.dump(man, open(os.path.join(folder, 'index.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('  index.json frissítve:', [m['name'] for m in man])


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('dst')
    ap.add_argument('--cell', type=float, default=0.03, help='egyszerűsítési rács (m), 0.001 = csak összevonás')
    ap.add_argument('--name', default=None)
    a = ap.parse_args()
    convert(a.src, a.dst, a.cell, a.name or a.src.rsplit('/', 1)[-1].rsplit('.', 1)[0])
    import os
    update_manifest(os.path.dirname(os.path.abspath(a.dst)))

