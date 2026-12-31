# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Wandloecher - Rechenteil (ohne Tk): ein Lochmuster durch die Waende eines Objekts schneiden.

Ablauf (je Objekt, in mm, lokale Koordinaten wie die anderen Merkmale):
  1. Flaechen: Knickkanten trennen (hc.surface.face_regions); jede Flaeche eben oder Zylindermantel. Zusammengewachsene
     Flaechen (gerundete Kanten) werden zerlegt: erst Zylindermaentel, dann grosse ebene Stuecke.
  2. Waende: Strahlen von der Flaeche nach innen messen die Wandstaerke und finden die Gegenflaeche. Innen- und Aussenseite
     derselben Wand werden nur EINMAL gelocht (von der groesseren Seite). Volle Koerper: das Loch geht ganz durch.
  3. Muster in 2D auf der Flaeche (eben: u waagerecht, v nach oben; Zylinder abgewickelt mit ganzer Zahl rundum = ohne Naht),
     mittig, mit Rand; nur dort, wo hinter der Flaeche wirklich die Gegenwand liegt.
  4. Jedes Loch ein Schneidkoerper (Huelle der Lochform aussen und innen): aussen Stege 'strut', innen 'strut_in' - dazwischen
     gerade (konisch). Am Zylinder wird der Abstand innen kleiner (kleinerer Umfang) - das ist eingerechnet.
Seit 0.139.1 (Nutzer: Neu-Rechnen bei jeder Groessenaenderung "ruckelt wie sau") rechnet "Uebernehmen" die Loecher FEST ins
Objekt ein (api.set_mesh): es wird ein Netz, beim Strecken werden die Loecher mitgestreckt, ihre Zahl bleibt. Das Merkmal
params['x_wl'] (0.139.0, rechnete bei jeder Groesse neu) gibt es nur noch in alten Projekten - apply() zeigt es, das Add-on
rechnet es gleich danach fest ein (__init__._apply_old).
"""
import math

import numpy as np

KEY = 'x_wl'
EPS = 0.08                        # so weit ragt ein Schneidkoerper ueber die Wand hinaus (mm)
MAX_HOLES = 6000                  # Schutz: mehr Loecher werden nicht geschnitten (Meldung)
PLANE_DEG = 2.0                   # so stark duerfen die Normalen einer ebenen Flaeche streuen
MIN_AREA = 1.0                    # kleinere Flaechen (mm²) werden gar nicht erst untersucht

DEFAULTS = dict(pattern='hex', size=4.0, strut=1.2, strut_in=1.2, same=True, margin=1.5, angle=0.0, whole=True,
                faces='walls', pick=(), region=(), grad=0.0, depth=0.0, seed=1, aspect=2.5, shift_u=0.0, shift_v=0.0)
FACE_MODES = ('walls', 'sides', 'pick', 'region')
LAST = {'info': {}, 'error': ''}  # letzte Rechnung (fuer das Fenster)


# ------------------------------------------------------------------ Einstellungen
def norm(v):
    """Wert aus params (dict oder Paare) -> sortierte Paare mit gueltigen, hashbaren Werten (oder None)"""
    if v is None:
        return None
    try:
        d = dict(v)
    except (TypeError, ValueError):
        return None
    from . import patterns as pt
    out = dict(DEFAULTS)
    if d.get('pattern') in pt.PATTERNS:
        out['pattern'] = d['pattern']

    def num(k, lo, hi):
        try:
            x = float(d.get(k, out[k]))
        except (TypeError, ValueError):
            return
        if x == x:
            out[k] = min(hi, max(lo, round(x, 4)))
    num('size', 0.3, 200.0)
    num('strut', 0.2, 100.0)
    num('strut_in', 0.2, 100.0)
    num('margin', 0.0, 200.0)
    num('angle', -180.0, 180.0)
    num('grad', -1.0, 1.0)
    num('depth', 0.0, 500.0)
    num('aspect', 1.0, 10.0)
    num('shift_u', -500.0, 500.0)
    num('shift_v', -500.0, 500.0)
    try:
        out['seed'] = int(d.get('seed', out['seed'])) % 100000
    except (TypeError, ValueError):
        pass
    for k in ('same', 'whole'):
        if k in d:
            out[k] = bool(d[k])
    if d.get('faces') in FACE_MODES:
        out['faces'] = d['faces']

    def tup(it, n_min):
        try:
            t = tuple(round(float(x), 6) for x in it)
        except (TypeError, ValueError):
            return None
        return t if len(t) >= n_min and all(x == x for x in t) else None
    out['pick'] = tuple(t[:6] for t in (tup(it, 6) for it in (d.get('pick') or ())) if t)
    out['region'] = tuple(t[:6 + 3 * ((len(t) - 6) // 3)] for t in (tup(it, 15) for it in (d.get('region') or ())) if t)
    if out['same']:
        out['strut_in'] = out['strut']
    return tuple(sorted(out.items()))


def _n1(x):
    return ('%.1f' % x)


def get(params):
    v = (params or {}).get(KEY)
    return dict(v) if v else None


# ------------------------------------------------------------------ Flaechen
class Face:
    """Eine Flaeche des Koerpers: eben ('plane') oder Zylindermantel ('cyl')."""

    def __init__(self, idx, kind, area):
        self.idx, self.kind, self.area = idx, kind, area
        self.id = -1
        self.n = self.u = self.v = self.o = None      # eben: Normale (nach aussen), Achsen, Ursprung
        self.axis = self.c = self.r = self.e1 = self.e2 = None
        self.sign = 1                                  # Zylinder: +1 Normale weg von der Achse (aussen), -1 zur Achse
        self.full = False                              # Zylinder: ganz rundum
        self.t0 = self.t1 = 0.0                        # Zylinder: Winkelbereich
        self.h0 = self.h1 = 0.0                        # Zylinder: Hoehenbereich (entlang der Achse)
        self.t = None                                  # Wandstaerke (Strahlen), Gegenflaeche, Streuung
        self.other = -1
        self.spread = 0.0
        self.tmin = self.tmax = 0.0
        self.thru = False                              # hinter der Wand ist freier Raum (voller Koerper, Platte) - kein Hohlraum

    def side(self):
        """steht die Flaeche (Seitenwand)?"""
        if self.kind == 'plane':
            return abs(float(self.n[2])) < 0.3
        return abs(float(self.axis[2])) > 0.7


def _frame(n):
    """Achsen u, v zur Normalen n (rechtshaendig, u x v = n): an stehenden Waenden u waagerecht, v nach oben"""
    n = n / np.linalg.norm(n)
    if abs(n[2]) < 0.9:
        u = np.cross(np.array([0.0, 0.0, 1.0]), n)
    else:
        u = np.array([1.0, 0.0, 0.0]) - n * n[0]
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def analyze(M):
    """Netz des Manifolds M (mm) untersuchen -> dict(M, V, F, FN, TA, faces, label)"""
    from hc import surface
    mesh = M.to_mesh64()
    V = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3]
    F = np.asarray(mesh.tri_verts, dtype=np.int64)
    if not len(F):
        return dict(M=M, V=V, F=F, FN=np.zeros((0, 3)), TA=np.zeros(0), faces=[], label=np.zeros(0, dtype=np.int64))
    lab, FN = surface.face_regions(V, F)
    TA = 0.5 * np.linalg.norm(np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]]), axis=1)
    faces = []
    label = np.full(len(F), -1, dtype=np.int64)
    order = np.argsort(lab, kind='stable')
    cuts = np.nonzero(np.diff(lab[order]))[0] + 1
    for idx in np.split(order, cuts):
        if not len(idx) or float(TA[idx].sum()) < MIN_AREA:
            continue
        for f in _classify(V, F, FN, TA, idx):
            f.id = len(faces)
            label[f.idx] = f.id
            faces.append(f)
    return dict(M=M, V=V, F=F, FN=FN, TA=TA, faces=faces, label=label)


def _is_plane(FN, TA, idx):
    nm = (FN[idx] * TA[idx][:, None]).sum(0)
    ln = np.linalg.norm(nm)
    if ln < 1e-12:
        return None
    nm = nm / ln
    return nm if float((FN[idx] @ nm).min()) > math.cos(math.radians(PLANE_DEG)) else None


def _classify(V, F, FN, TA, idx):
    nm = _is_plane(FN, TA, idx)
    if nm is not None:
        return [_plane(V, F, TA, idx, nm)]
    c = _cylinder(V, F, FN, TA, idx)
    if c is not None:
        return [c]
    # zusammengewachsene Flaechen (gerundete Kanten): Zylindermaentel quer zur auffaelligsten Achse, dann ebene Stuecke
    out, rest = [], idx
    a = _axis(FN[idx], TA[idx])
    if a is not None:
        perp = idx[np.abs(FN[idx] @ a) < 0.08]
        taken = []
        for comp in _components(F, FN, perp, 30.0):
            if float(TA[comp].sum()) < 4 * MIN_AREA:
                continue
            c = _cylinder(V, F, FN, TA, comp)
            if c is not None:
                out.append(c)
                taken.append(comp)
        if taken:
            rest = np.setdiff1d(idx, np.concatenate(taken))
    left = []
    for comp in _components(F, FN, rest, 1.0):
        nm = _is_plane(FN, TA, comp) if float(TA[comp].sum()) >= 4 * MIN_AREA else None
        if nm is not None and _wide(V, F, comp, nm, 2.5):
            out.append(_plane(V, F, TA, comp, nm))
        else:
            left.append(comp)
    if left:
        for comp in _components(F, FN, np.concatenate(left), 30.0):
            if float(TA[comp].sum()) >= 8 * MIN_AREA:
                c = _cylinder(V, F, FN, TA, comp)
                if c is not None:
                    out.append(c)
    return out


def _wide(V, F, idx, n, w):
    u, v = _frame(n)
    P = V[np.unique(F[idx])]
    a, b = P @ u, P @ v
    return min(a.max() - a.min(), b.max() - b.min()) >= w


def _components(F, FN, idx, deg):
    """Dreiecke idx in zusammenhaengende Gruppen (Knick an der Kante hoechstens deg) -> [Index-Arrays]"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    idx = np.asarray(idx, dtype=np.int64)
    if not len(idx):
        return []
    sub = F[idx]
    e = np.concatenate([sub[:, [0, 1]], sub[:, [1, 2]], sub[:, [2, 0]]])
    fi = np.tile(np.arange(len(idx)), 3)
    key = np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * (int(F.max()) + 1) + np.maximum(e[:, 0], e[:, 1])
    o = np.argsort(key, kind='stable')
    ks, fs = key[o], fi[o]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    f1, f2 = fs[same], fs[same + 1]
    ok = np.einsum('ij,ij->i', FN[idx][f1], FN[idx][f2]) > math.cos(math.radians(deg))
    g = coo_matrix((np.ones(int(ok.sum())), (f1[ok], f2[ok])), shape=(len(idx), len(idx)))
    _k, lab = connected_components(g, directed=False)
    order = np.argsort(lab, kind='stable')
    cuts = np.nonzero(np.diff(lab[order]))[0] + 1
    return [idx[g_] for g_ in np.split(order, cuts)]


def _axis(N, w):
    """Achse aus der Streuung der Normalen: die Richtung mit dem auffaelligsten Eigenwert (Mantel: kleinster, mit grossen Deckeln:
    groesster)"""
    S = (N * w[:, None]).T @ N
    ev, evec = np.linalg.eigh(S)
    tot = max(float(ev.sum()), 1e-12)
    d0, d2 = (ev[1] - ev[0]) / tot, (ev[2] - ev[1]) / tot
    if max(d0, d2) < 0.08:
        return None
    a = evec[:, 0] if d0 >= d2 else evec[:, 2]
    return a / np.linalg.norm(a)


def _canon(a):
    a = np.asarray(a, dtype=np.float64)
    a = a / np.linalg.norm(a)
    for k in (2, 0, 1):
        if abs(a[k]) > 1e-6:
            return a if a[k] > 0 else -a
    return a


def _plane(V, F, TA, idx, n):
    f = Face(idx, 'plane', float(TA[idx].sum()))
    C = V[F[idx]].mean(1)
    f.o = (C * TA[idx][:, None]).sum(0) / max(float(TA[idx].sum()), 1e-12)
    f.n = n
    f.u, f.v = _frame(n)
    return f


def _cylinder(V, F, FN, TA, idx):
    N, w = FN[idx], TA[idx]
    S = (N * w[:, None]).T @ N
    ev, evec = np.linalg.eigh(S)
    if ev[1] < 0.04 * ev[2]:                         # Normalen fast alle gleich: eben, nicht rund
        return None
    a = _canon(evec[:, 0])
    if float(np.abs(N @ a).max()) > 0.1:
        return None
    if abs(a[2]) > 0.995:
        a = np.array([0.0, 0.0, 1.0])
    e1 = np.cross(a, [1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.cross(a, [0.0, 1.0, 0.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(a, e1)
    P = V[np.unique(F[idx])]
    x, y = P @ e1, P @ e2
    sol = np.linalg.lstsq(np.column_stack([x, y, np.ones(len(x))]), -(x * x + y * y), rcond=None)[0]
    cx, cy = -sol[0] / 2.0, -sol[1] / 2.0
    r2 = cx * cx + cy * cy - sol[2]
    if r2 <= 0:
        return None
    r = math.sqrt(r2)
    rr = np.hypot(x - cx, y - cy)
    if float(np.abs(rr - r).max()) > max(0.015 * r, 0.03):
        return None
    # auch die Dreiecksmitten muessen auf dem Kreis liegen (eine Box mit kleinen Fasen hat alle Ecken auf einem Kreis, ihre
    # flachen Seiten aber nicht)
    C0 = V[F[idx]].mean(1)
    rc = np.hypot(C0 @ e1 - cx, C0 @ e2 - cy)
    if float(np.abs(rc - r).max()) > max(0.03 * r, 0.05):
        return None
    f = Face(idx, 'cyl', float(w.sum()))
    f.axis, f.e1, f.e2, f.r = a, e1, e2, r
    f.c = cx * e1 + cy * e2
    C = V[F[idx]].mean(1)
    rad = (C @ e1 - cx)[:, None] * e1 + (C @ e2 - cy)[:, None] * e2
    f.sign = 1 if float(np.sum(np.einsum('ij,ij->i', rad, N) * w)) >= 0 else -1
    th = np.sort(np.arctan2(y - cy, x - cx))
    h = P @ a
    f.h0, f.h1 = float(h.min()), float(h.max())
    gaps = np.diff(np.concatenate([th, th[:1] + 2 * math.pi]))
    g = int(np.argmax(gaps))
    if gaps[g] < math.radians(20.0):
        f.full = True
        f.t0, f.t1 = -math.pi, math.pi
    else:
        f.t0 = float(th[(g + 1) % len(th)])
        f.t1 = f.t0 + 2 * math.pi - float(gaps[g])
    return f


# ------------------------------------------------------------------ Waende (Strahlen)
def measure(A, f):
    """Wandstaerke hinter der Flaeche f und Gegenflaeche (Strahlen nach innen) -> f.t, f.other, f.spread"""
    if f.t is not None:
        return
    V, F, M, label = A['V'], A['F'], A['M'], A['label']
    TA = A['TA'][f.idx]
    pick = f.idx[np.argsort(-TA)[:9]]
    C = V[F[pick]].mean(1)
    N = A['FN'][pick]
    if f.kind == 'cyl':                               # genau radial (Facetten-Normalen weichen leicht ab)
        q = C - f.c - np.outer(C @ f.axis, f.axis)
        N = q / np.maximum(np.linalg.norm(q, axis=1), 1e-12)[:, None] * f.sign
    lo, hi = V.min(0), V.max(0)
    L = float(np.linalg.norm(hi - lo)) * 1.5 + 2.0
    T, other, thru = [], [], []
    for c, n in zip(C, N):
        s = c - n * 1e-3
        e = c - n * L
        hits = M.ray_cast(tuple(float(x) for x in s), tuple(float(x) for x in e))
        if not hits:
            continue
        hh = hits[0]
        T.append(1e-3 + float(hh.distance) * (L - 1e-3))
        thru.append(len(hits) == 1)                   # nach dem Austritt nichts mehr: freier Raum, kein Hohlraum
        other.append(_face_at(A, np.asarray(hh.position, dtype=np.float64), np.asarray(hh.normal, dtype=np.float64)))
    if not T:
        f.t, f.other = 0.0, -1
        return
    T = np.asarray(T)
    f.t = float(np.median(T))
    f.thru = sum(thru) * 2 > len(thru)
    f.spread = float(T.max() - T.min())
    f.tmin, f.tmax = float(T.min()), float(T.max())
    o = np.asarray(other)
    o = o[o >= 0]
    if len(o):
        vals, cnt = np.unique(o, return_counts=True)
        f.other = int(vals[np.argmax(cnt)])


def _face_at(A, p, n):
    """Flaeche am Punkt p mit Normale n (Treffer eines Strahls; face_id des Strahls ist nach dem Verschneiden nicht die
    Dreiecksnummer) -> Nummer oder -1"""
    from scipy.spatial import cKDTree
    if A.get('tree') is None:
        A['C'] = A['V'][A['F']].mean(1)
        A['tree'] = cKDTree(A['C'])
    k = min(16, len(A['F']))
    _d, ii = A['tree'].query(p, k=k)
    ii = np.atleast_1d(ii)
    ok = ii[A['FN'][ii] @ n > 0.9]
    if not len(ok):
        return -1
    from hc import deform as df
    Q = df.closest_on_tri(np.repeat(p[None], len(ok), 0), A['V'][A['F'][ok, 0]], A['V'][A['F'][ok, 1]], A['V'][A['F'][ok, 2]])
    j = ok[int(np.argmin(np.linalg.norm(Q - p, axis=1)))]
    return int(A['label'][j])


# ------------------------------------------------------------------ Gebiet je Flaeche
def _proj_union(V, F, idx, o, u, v):
    """Dreiecke idx (laengs der Normalen) in die Ebene (o, u, v) -> CrossSection (Vereinigung)"""
    import manifold3d as m
    P = V[F[idx]] - o
    X = np.stack([P @ u, P @ v], axis=-1)                 # (k, 3, 2)
    return m.CrossSection([t for t in X], m.FillRule.NonZero)


def domain_plane(A, f, s):
    """ebene Flaeche: Gebiet (2D in u, v um f.o), um den Rand verkleinert; nur wo die Gegenwand dahinter liegt"""
    import manifold3d as m
    V, F = A['V'], A['F']
    D = _proj_union(V, F, f.idx, f.o, f.u, f.v)
    if 0 <= f.other < len(A['faces']):
        g = A['faces'][f.other]
        if g.kind == 'plane' and float(g.n @ f.n) < -0.995:
            D = D ^ _proj_union(V, F, g.idx, f.o, f.u, f.v)
    if s.get('_region') is not None:
        D = D ^ s['_region']
    mg = float(s['margin'])
    if mg > 0 and not D.is_empty():
        D = D.offset(-mg, m.JoinType.Miter, 2.0)
    return D


def box_cyl(A, f, s):
    """Zylinder: Gebiet abgewickelt (Bogen um die Mitte, Hoehe) -> ((x0, y0, x1, y1), Umfang rundum oder None, Mittelwinkel)"""
    mg = float(s['margin'])
    h0, h1 = f.h0, f.h1
    t0, t1, full = f.t0, f.t1, f.full
    if 0 <= f.other < len(A['faces']):
        g = A['faces'][f.other]
        if g.kind == 'cyl' and abs(float(g.axis @ f.axis)) > 0.995 and g is not f:
            h0, h1 = max(h0, g.h0), min(h1, g.h1)
            if not g.full and full:
                t0, t1, full = g.t0, g.t1, False
    L = (t1 - t0) * f.r
    if full:
        return (-L / 2.0, h0 + mg, L / 2.0, h1 - mg), L, 0.5 * (t0 + t1)
    return (-L / 2.0 + mg, h0 + mg, L / 2.0 - mg, h1 - mg), None, 0.5 * (t0 + t1)


# ------------------------------------------------------------------ Schneidkoerper
def _area(p):
    p = np.asarray(p)
    return 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1]))


def _offset_part(part, d):
    """konvexes Teil um d nach aussen (d < 0: nach innen) -> Punkte (k, 2) oder None"""
    import manifold3d as m
    if abs(d) < 1e-9:
        return part
    cs = m.CrossSection([part], m.FillRule.NonZero).offset(d, m.JoinType.Miter, 10.0)
    if cs.is_empty():
        return None
    polys = cs.to_polygons()
    return max(polys, key=lambda q: abs(_area(q))) if polys else None


def _inradius(part):
    c = part.mean(0)
    best = np.inf
    for i in range(len(part)):
        a, b = part[i], part[(i + 1) % len(part)]
        d = b - a
        ln = math.hypot(d[0], d[1])
        if ln > 1e-12:
            best = min(best, abs((c[0] - a[0]) * d[1] - (c[1] - a[1]) * d[0]) / ln)
    return best if best < np.inf else 0.0


def _outline(part, a, dd, ku):
    """Lochform an der Stelle a (0 = Flaeche, 1 = Gegenseite): um dd*a nach innen, in u um 1 + (ku - 1)*a gestaucht"""
    off = -dd * a
    if off < 0:
        off = max(off, -0.96 * _inradius(part))
    q = _offset_part(part, off)
    if q is None:
        c = part.mean(0)
        q = np.array([c + (0.01, 0.0), c + (-0.005, 0.009), c + (-0.005, -0.009)])
    q = np.asarray(q, dtype=np.float64).copy()
    q[:, 0] *= max(1.0 + (ku - 1.0) * a, 0.02)
    return q


def cutter(parts, P, u, v, n, z_o, z_i, z_top, z_bot, dd, ku, sym=False):
    """Schneidkoerper eines Lochs (Teile um 0, 0 in u/v) an P: von z_top (ueber der Flaeche) bis z_bot (hinter der Wand);
    die Form gilt bei z_o (Flaeche) und verengt/weitet sich bis z_i (Gegenseite) - dazwischen und darueber hinaus gerade.
    sym: z_i ist die Mitte - danach wieder wie aussen (Sanduhr: beide Seiten sehen gleich aus)."""
    import manifold3d as m
    span = (z_o - z_i) if abs(z_o - z_i) > 1e-9 else 1.0
    a_top = (z_o - z_top) / span
    a_bot = (z_o - z_bot) / span
    out = []

    def P3(q, z):
        return P + np.outer(q[:, 0], u) + np.outer(q[:, 1], v) + n * z
    for part in parts:
        q1 = _outline(part, a_top, dd, ku)
        if sym and abs(dd) > 1e-9:
            qm = _outline(part, 1.0, dd, ku)
            pieces = [np.vstack([P3(q1, z_top), P3(qm, z_i)]), np.vstack([P3(qm, z_i), P3(q1, 2 * z_i - z_top)])]
        else:
            q2 = _outline(part, a_bot, dd, ku)
            pieces = [np.vstack([P3(q1, z_top), P3(q2, z_bot)])]
        for pts in pieces:
            h = m.Manifold.hull_points(pts)
            if not h.is_empty():
                out.append(h)
    if not out:
        return None
    return out[0] if len(out) == 1 else m.Manifold.batch_boolean(out, m.OpType.Add)


def _ku(parts, ratio, w, wi):
    """Stauchung in u auf der Gegenseite (Zylinder: kleinerer/groesserer Umfang), damit dort der Steg wi bleibt"""
    if abs(ratio - 1.0) < 1e-9:
        return 1.0
    from . import patterns as pt
    lo, hi = pt.extent(parts)
    pu = float(hi[0] - lo[0]) + w
    return 1.0 - (1.0 - ratio) * pu / max(pu - wi, 1e-3)


# ------------------------------------------------------------------ Loecher einer Flaeche
def face_holes(A, f, s):
    """-> (Schneidkoerper, angeschnittene Schneidkoerper, Schnittraum fuer die angeschnittenen, Zahl, Meldung)"""
    import manifold3d as m
    from . import patterns as pt
    h, w = float(s['size']), float(s['strut'])
    wi = float(s['strut_in'])
    dd = (wi - w) / 2.0
    t = float(f.t or 0.0)
    if t <= 1e-3:
        return [], [], None, 0, ''
    blind = 0.0 < float(s['depth']) < t - 1e-6
    d = float(s['depth']) if blind else t
    cut, clip = [], []
    if f.kind == 'plane':
        D = domain_plane(A, f, s)
        if D.is_empty() or D.offset(-h * 0.45, m.JoinType.Miter, 2.0).is_empty():
            return [], [], None, 0, ''
        holes = pt.cells(s['pattern'], h, w, D, s, up=f.side())
        if not holes:
            return [], [], None, 0, ''
        sym = f.thru and not blind                      # voller Koerper/Platte: beide Seiten sichtbar - Mitte = Steg innen
        z_o, z_i = 0.0, (-t / 2.0 if sym else -d)
        z_top, z_bot = EPS, (-d if blind else -(t + EPS))
        for hh in holes[:MAX_HOLES]:
            X, Y = hh['c']
            P = f.o + f.u * X + f.v * Y
            c = cutter(hh['parts'], P, f.u, f.v, f.n, z_o, z_i, z_top, z_bot, dd, 1.0, sym)
            if c is not None:
                (clip if hh.get('clip') else cut).append(c)
        room = None
        if clip:
            room = m.Manifold.extrude(D, t + 4 * EPS).translate((0.0, 0.0, -(t + 2 * EPS)))
            room = room.transform(np.column_stack([f.u, f.v, f.n, f.o]).tolist())
        return cut, clip, room, len(holes), ''
    # Zylindermantel
    box, wrap, tm = box_cyl(A, f, s)
    if box[2] - box[0] < h * 0.9 or box[3] - box[1] < h * 0.9:
        return [], [], None, 0, ''
    R = f.r
    solid = f.other == f.id                            # voller Stab: quer ganz hindurch
    D = m.CrossSection.square((box[2] - box[0], box[3] - box[1])).translate((box[0], box[1]))
    holes = pt.cells(s['pattern'], h, w, D, s, up=f.side(), wrap=wrap)
    if not holes:
        return [], [], None, 0, ''
    note = ''
    if s.get('_wrap_h') and abs(s['_wrap_h'][0] - h) > 0.01:
        note = ('Am Zylinder (Ø %s mm) rundum %d Löcher ohne Naht: Lochgröße dort %s statt %s mm, die Stege bleiben genau.',
                (_n1(2 * R), s['_wrap_h'][1], ('%.2f' % s['_wrap_h'][0]), ('%.2f' % h)))
    if solid and wrap is not None:
        holes = [hh for hh in holes if hh['c'][0] < -1e-6]        # nur die eine Haelfte - die andere ist der Austritt
    for hh in holes[:MAX_HOLES]:
        X, Y = hh['c']
        lo, hi = pt.extent(hh['parts'])
        xe = max(abs(lo[0]), abs(hi[0]))
        if xe >= 0.8 * R:
            return [], [], None, 0, ('Löcher zu groß für die Rundung (Radius %s mm).', (_n1(R),))
        th = tm + f.sign * X / R
        rad = math.cos(th) * f.e1 + math.sin(th) * f.e2
        n = rad * f.sign
        u = np.cross(f.axis, n)
        v = f.axis
        P = f.c + f.axis * Y + rad * R
        if solid:
            c = cutter(hh['parts'], P, u, v, n, 0.0, -2 * R, EPS, -(2 * R + EPS + xe * xe / R), 0.0, 1.0)
        else:
            Rb = R - f.sign * d
            ku = _ku(hh['parts'], Rb / R, w, wi)
            xi = max(xe - dd, 0.01) * max(ku, 0.05)            # Halbbreite des Lochs an der Gegenseite
            z_o = f.sign * (math.sqrt(max(R * R - xe * xe, 0.0)) - R)
            z_i = f.sign * (math.sqrt(max(Rb * Rb - xi * xi, 0.0)) - R) if not blind else -d
            xm = max(xe, xi) * 1.15 + EPS
            if f.sign > 0:
                z_top = EPS
                z_bot = (math.sqrt(max(Rb * Rb - xm * xm, 0.0)) - R - EPS) if not blind else -d
            else:
                z_top = R - math.sqrt(max(R * R - xm * xm, 0.0)) + EPS
                z_bot = -(t + EPS) if not blind else -d
            c = cutter(hh['parts'], P, u, v, n, z_o, z_i, z_top, z_bot, dd, ku)
        if c is not None:
            (clip if hh.get('clip') else cut).append(c)
    room = None
    if clip:
        big = R + t + 5.0
        y0, y1 = box[1], box[3]
        if wrap is not None:
            sec = m.CrossSection.circle(big, 96)
        else:
            ta, tb = tm + f.sign * box[0] / R, tm + f.sign * box[2] / R
            a0, a1 = min(ta, tb), max(ta, tb)
            ang = np.linspace(a0, a1, max(8, int((a1 - a0) / math.radians(4.0)) + 2))
            pts = [(0.0, 0.0)] + [(big * math.cos(x), big * math.sin(x)) for x in ang]
            sec = m.CrossSection([np.asarray(pts)], m.FillRule.NonZero)
        room = m.Manifold.extrude(sec, y1 - y0).translate((0.0, 0.0, y0))
        room = room.transform(np.column_stack([f.e1, f.e2, f.axis, f.c]).tolist())
    return cut, clip, room, len(holes), note


def targets(A, s, size=None):
    """Flaechen, die gelocht werden sollen (Nummern), nach Einstellung 'faces'"""
    from hc import surface
    faces = A['faces']
    h = float(s['size'])
    mode = s['faces']
    if mode in ('pick', 'region'):
        want = []
        sz = np.asarray(size, dtype=np.float64) if size is not None else np.ones(3)
        for it in (s['pick'] if mode == 'pick' else [r[:6] for r in s['region']]):
            p = np.asarray(it[:3], dtype=np.float64) * sz
            k = surface.locate_face(A['V'], A['F'], A['FN'], p, it[3:6])
            if 0 <= k < len(A['label']) and A['label'][k] >= 0 and int(A['label'][k]) not in want:
                want.append(int(A['label'][k]))
        return want
    out = [f.id for f in faces if f.area >= 0.8 * h * h and (mode != 'sides' or f.side())]
    return sorted(out, key=lambda i: -faces[i].area)


def region_cs(A, f, reg, size):
    """gezeichneter Bereich (Einheitskoordinaten) -> 2D-Gebiet in den Achsen der ebenen Flaeche f (oder None)"""
    import manifold3d as m
    if f.kind != 'plane':
        return None
    sz = np.asarray(size, dtype=np.float64) if size is not None else np.ones(3)
    P = np.asarray(reg[6:], dtype=np.float64).reshape(-1, 3) * sz - f.o
    q = np.column_stack([P @ f.u, P @ f.v])
    if len(q) < 3:
        return None
    if _area(q) < 0:
        q = q[::-1]
    cs = m.CrossSection([q], m.FillRule.NonZero)
    return None if cs.is_empty() else cs


def perforate(A, s, size=None):
    """Untersuchtes Netz A (analyze) mit Wandloechern -> (Manifold, Info)"""
    import manifold3d as m
    M = A['M']
    faces = A['faces']
    info = dict(faces=0, holes=0, walls=[], notes=[], sel=[], open=0.0)
    if not faces:
        info['notes'].append('Keine passenden Flächen gefunden.')
        return M, info
    tg = targets(A, s, size)
    regions = {}
    if s['faces'] == 'region':
        for reg in s['region']:
            k = targets(A, dict(s, faces='pick', pick=(reg[:6],)), size)
            if k:
                cs = region_cs(A, faces[k[0]], reg, size)
                if cs is not None:
                    regions[k[0]] = cs if k[0] not in regions else regions[k[0]] + cs
        tg = [k for k in tg if k in regions]
    for k in tg:
        measure(A, faces[k])
    done, cut, clip_all = set(), [], []
    explicit = s['faces'] in ('pick', 'region')
    for k in tg:
        f = faces[k]
        if k in done and not explicit:
            continue
        done.add(k)
        if f.other >= 0:
            done.add(f.other)                          # Gegenseite derselben Wand / Rueckseite des vollen Koerpers
        ss = dict(s)
        if k in regions:
            ss['_region'] = regions[k]
        c, cl, room, n, msg = face_holes(A, f, ss)
        if msg and msg not in info['notes']:
            info['notes'].append(msg)
        if not c and not cl:
            continue
        info['faces'] += 1
        info['sel'].append(k)
        info['walls'].append(round(float(f.t), 2))
        cut.extend(c)
        if cl:
            U = cl[0] if len(cl) == 1 else m.Manifold.batch_boolean(cl, m.OpType.Add)
            clip_all.append(U ^ room if room is not None else U)
        info['holes'] += n
        if f.spread > max(0.3, 0.25 * f.t):
            note = ('Wandstärke ungleich (%s–%s mm) – die Löcher gehen evtl. nicht überall durch.',
                    (_n1(f.tmin), _n1(f.tmax)))
            if note not in info['notes']:
                info['notes'].append(note)
        if len(cut) >= MAX_HOLES:
            info['notes'].append(('Sehr viele Löcher – nur die ersten %d geschnitten.', (MAX_HOLES,)))
            break
    if s['strut_in'] - s['strut'] >= s['size'] - 0.05:
        info['notes'].append('Steg innen so breit, dass die Löcher innen zugehen.')
    allc = cut + clip_all
    if not allc:
        if not info['notes']:
            if s['faces'] == 'pick' and not s['pick']:
                info['notes'].append('Noch keine Fläche gewählt – in der Vorschau anklicken.')
            elif s['faces'] == 'region' and not s['region']:
                info['notes'].append('Noch kein Bereich – in der Vorschau zeichnen.')
            else:
                info['notes'].append('Auf den gewählten Flächen ist kein Platz für ein ganzes Loch '
                                     '(Loch kleiner, Rand kleiner oder „nur ganze Löcher“ aus).')
        return M, info
    U = allc[0] if len(allc) == 1 else m.Manifold.batch_boolean(allc, m.OpType.Add)
    R = M - U
    if R.is_empty():
        info['notes'].append('Es bliebe nichts übrig.')
        return M, info
    info['open'] = max(0.0, 1.0 - R.volume() / max(M.volume(), 1e-9))
    return R, info


# ------------------------------------------------------------------ Merkmal alter Projekte (0.139.0) und Zwischenspeicher
# Gemerkt wird nach dem INHALT des Grundnetzes (Fingerabdruck), nicht nach dem Python-Objekt: baut HoneyCAD das Grundnetz neu
# (obj.touch), bleibt der Fingerabdruck gleich, also wird nicht noch einmal gerechnet.
_CACHE = {}
_ANA = {}


def _src(base):
    """Grundnetz -> (Dreiecke (n, 3, 3) in Einheitskoordinaten, Hauptfarbe, Fingerabdruck)"""
    import hashlib
    from hc import npmesh
    T = np.ascontiguousarray(np.asarray(npmesh.tri_array(base), dtype=np.float32).reshape(-1, 3, 3))
    cols = npmesh.tri_colors(base)
    col = None
    if cols:
        cs_ = [x for x in cols if x is not None]
        col = max(set(cs_), key=cs_.count) if cs_ else None
    fp = hashlib.blake2b(T.view(np.uint8), digest_size=16).hexdigest() + str(T.shape) + str(col)
    return T, col, fp


def analysis(base, size):
    """untersuchtes Netz je Grundnetz (Inhalt) und Groesse (gemerkt) -> (Analyse oder None, Farbe, Fingerabdruck)"""
    from hc import csg
    T, col, fp = _src(base)
    key = (fp, tuple(round(float(v), 6) for v in size))
    c = _ANA.get(key)
    if c is not None:
        return c, col, fp
    A3 = T.astype(np.float64) * np.asarray(size, dtype=np.float64)
    M = csg.manifold_from_arrays(A3, np.zeros(len(A3), dtype=np.int64))
    A = analyze(M) if M is not None and not M.is_empty() else None
    _ANA[key] = A
    if len(_ANA) > 6:
        for k in list(_ANA)[:2]:
            _ANA.pop(k, None)
    return A, col, fp


def compute(base, size, s):
    """-> (Manifold mit Loechern, Info, untersuchtes Netz, Farbe); nicht geschlossen: ValueError"""
    A, col, _fp = analysis(base, size)
    if A is None:
        raise ValueError('Der Körper ist nicht geschlossen - Wandlöcher gehen nur an geschlossenen Körpern.')
    R, info = perforate(A, s, size)
    return R, info, A, col


def unit_tris(R, size):
    """Manifold (mm) -> Dreiecke (n, 3, 3) float32 in Einheitskoordinaten des Objekts (fuer api.set_mesh)"""
    mesh = R.to_mesh64()
    X = np.asarray(mesh.vert_properties, dtype=np.float64)[:, :3][np.asarray(mesh.tri_verts, dtype=np.int64)]
    return (X / np.asarray(size, dtype=np.float64)).astype(np.float32)


def lazy(R, size, col):
    """Manifold (mm) -> Einheits-Netz fuer HoneyCAD"""
    from hc import npmesh
    U = unit_tris(R, size)
    return npmesh.LazyBase(U, [col] * len(U) if col is not None else None)


def _key(fp, size, s):
    return (fp, tuple(round(float(v), 6) for v in size), tuple(sorted(s.items())))


def _put(key, val):
    _CACHE[key] = val
    while len(_CACHE) > 12 and sum(0 if v[0] is None else len(v[0]) for v in _CACHE.values()) > 600000:      # viele kleine duerfen bleiben (0.191.0)
        _CACHE.pop(next(iter(_CACHE)), None)


def apply(o, base):
    """Merkmal x_wl alter Projekte (0.139.0): Einheits-Netz des Objekts mit Wandloechern (gemerkt je Grundnetz, Groesse,
    Einstellungen) oder None. Neue Loecher werden beim Uebernehmen fest eingerechnet (api.set_mesh) und brauchen das nicht."""
    from hc import roundfeat
    s = get(o.params)
    if not s:
        return None
    size = np.asarray([float(v) for v in o.size], dtype=np.float64)
    try:
        _T, _col, fp = _src(base)
    except Exception:   # noqa
        return None
    key = _key(fp, size, s)
    if key in _CACHE:
        out, info = _CACHE[key]
        LAST['info'], LAST['error'] = info, ''
        return out
    if roundfeat.PREVIEW:
        return None                                    # beim Ziehen an Griffen: erst beim Loslassen neu
    out, info = None, {}
    try:
        R, info, _A, col = compute(base, size, s)
        LAST['info'], LAST['error'] = info, ''
        out = lazy(R, size, col)
    except Exception as ex:   # noqa - lieber ohne Loecher zeigen als abstuerzen
        LAST['error'] = str(ex) if isinstance(ex, ValueError) else 'Wandlöcher nicht möglich (%s).' % repr(ex)[:120]
        out = None
    _put(key, (out, info))
    return out


def highlight(V, F, FN, A, sel):
    """Dreiecke (V, F) des Ergebnisses, die auf den Flaechen sel liegen (zum Aufleuchten) -> Index-Array"""
    if not len(F) or not sel:
        return np.zeros(0, dtype=np.int64)
    C = V[F].mean(1)
    hit = np.zeros(len(F), dtype=bool)
    for k in sel:
        f = A['faces'][k]
        if f.kind == 'plane':
            ok = (np.abs((C - f.o) @ f.n) < 0.02) & (FN @ f.n > 0.995)
        else:
            q = C - f.c - np.outer(C @ f.axis, f.axis)
            r = np.linalg.norm(q, axis=1)
            rad = q / np.maximum(r, 1e-12)[:, None]
            hgt = C @ f.axis
            ok = (np.abs(r - f.r) < max(0.02 * f.r, 0.03)) & (np.einsum('ij,ij->i', rad, FN) * f.sign > 0.9) & \
                (hgt > f.h0 - 0.01) & (hgt < f.h1 + 0.01)
        hit |= ok
    return np.nonzero(hit)[0]
