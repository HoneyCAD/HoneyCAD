# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Obere Kante einer geraden Extrusion runden oder fasen - fuer Schriften mit sehr ungleichen Strichbreiten.

hc.textround (Rollkugel) braucht UEBERALL denselben Radius: eine einzige Haarlinie einer Schreibschrift druckt ihn im ganzen Text auf
Bruchteile eines Millimeters. Hier passt sich die Rundung jeder Stelle an: Sie beginnt ringsum auf derselben Hoehe und endet ringsum auf
derselben Hoehe; ist ein Strich schmaler als zwei Radien, wird sein Querschnitt eine halbe Ellipse (oben voll rund), sonst ein Viertelkreis
mit ebenem Deckel.

Verfahren: fuer jeden Punkt der Flaeche  u = d / (d + m)  mit d = Abstand zum Umriss, m = Abstand zum Kern. Der Kern ist alles, was
mindestens r vom Umriss entfernt liegt, dazu in duennen Strichen deren Mittellinie (nur wo sich zwei Umriss-Seiten gegenueberliegen -
die Winkelhalbierenden der Ecken zaehlen nicht, dort laufen die Kanten in einer Gehrung zusammen). u ist 0 am Umriss und 1 auf dem Kern.
Die Hoehenlinien von u sind ineinander liegende Kurven ohne Ueberschlag; zwischen je zwei davon wird ein Band aufgespannt.
Das Netz ist geschlossen, unten bleibt der Umriss unveraendert (passt also genau in einen Ausschnitt derselben Form)."""
import math

import manifold3d as mf
import numpy as np

U_TOP = 0.96               # bis hierher laeuft die Kante, der Rest ist der ebene Deckel
LAST = {}


def polys(cs):
    return [np.asarray(p, dtype=np.float64) for p in cs.to_polygons() if len(p) >= 3]


class Dist:
    """Genauer Abstand zu einem Umriss (Liste geschlossener Linienzuege) und der Fusspunkt darauf."""

    def __init__(self, loops, step):
        from scipy.spatial import cKDTree
        A = np.concatenate(loops)
        B = np.concatenate([np.roll(p, -1, axis=0) for p in loops])
        n0 = np.concatenate([[0], np.cumsum([len(p) for p in loops])])
        self.prev = np.arange(len(A)) - 1
        self.next = np.arange(len(A)) + 1
        for i in range(len(loops)):
            self.prev[n0[i]] = n0[i + 1] - 1
            self.next[n0[i + 1] - 1] = n0[i]
        self.A, self.D = A, B - A
        self.L2 = np.maximum((self.D ** 2).sum(1), 1e-24)
        self.N = np.stack([self.D[:, 1], -self.D[:, 0]], axis=1) / np.sqrt(self.L2)[:, None]      # nach aussen (Umriss gegen, Loch mit der Uhr)
        k = np.maximum(1, np.ceil(np.sqrt(self.L2) / step).astype(np.int64))
        self.seg = np.repeat(np.arange(len(A)), k)
        first = np.repeat(np.cumsum(k) - k, k)
        t = (np.arange(len(self.seg)) - first + 0.5) / k[self.seg]
        self.tree = cKDTree(A[self.seg] + t[:, None] * self.D[self.seg])

    def __call__(self, X):
        """-> (Abstand, Fusspunkt) je Punkt; der Abstand ist aussen negativ"""
        _d, j = self.tree.query(X, workers=-1)
        s0 = self.seg[j]
        best = np.full(len(X), np.inf)
        foot, nrm = np.zeros_like(X), np.zeros_like(X)
        for s in (s0, self.prev[s0], self.next[s0]):
            t = np.clip(((X - self.A[s]) * self.D[s]).sum(1) / self.L2[s], 0.0, 1.0)
            Q = self.A[s] + t[:, None] * self.D[s]
            d = np.sqrt(((X - Q) ** 2).sum(1))
            w = d < best
            best[w] = d[w]
            foot[w] = Q[w]
            n = self.N[s[w]]
            tw = t[w]
            n = n + np.where((tw <= 0.0)[:, None], self.N[self.prev[s[w]]], 0.0) + np.where((tw >= 1.0)[:, None], self.N[self.next[s[w]]], 0.0)
            nrm[w] = n                                           # an einer Ecke: Mittel der beiden Seiten
        return np.where(((X - foot) * nrm).sum(1) > 0.0, -best, best), foot


def mask_of(loops, x0, y0, px, w, h):
    """Raster der Flaeche (Bildpunkt-Mitten), Loecher gegenlaeufig. Zeile 0 unten."""
    from PIL import Image, ImageDraw
    acc = np.zeros((h, w), dtype=bool)
    ss = 1
    for p in loops:
        im = Image.new('1', (w * ss, h * ss), 0)
        ImageDraw.Draw(im).polygon([(float(x), float(y)) for x, y in zip((p[:, 0] - x0) / px * ss, (p[:, 1] - y0) / px * ss)], fill=1)
        acc ^= np.asarray(im, dtype=bool)
    return acc


def field(cs, r, px):
    """-> (u, Ursprung, px): Feld u auf einem Raster; ausserhalb negativ, weit innen > 1. Gerechnet wird nur im Streifen am Umriss."""
    from scipy import ndimage
    from scipy.spatial import cKDTree
    lo = polys(cs)
    A = np.concatenate(lo)
    pad = 6
    x0, y0 = A.min(0) - pad * px
    w, h = (np.ceil((A.max(0) - A.min(0)) / px).astype(int) + 2 * pad + 1).tolist()
    inside = mask_of(lo, x0, y0, px, w, h)
    deep = cs.offset(-(r + 3.0 * px), mf.JoinType.Round, 2.0, 32)
    band = inside & ~mask_of(polys(deep), x0, y0, px, w, h) if not deep.is_empty() else inside
    rim = ndimage.binary_dilation(inside, iterations=2) & ~inside
    D = Dist(lo, max(px * 1.5, 0.05))
    ys, xs = np.nonzero(band)
    dd, foot = D(np.stack([x0 + xs * px, y0 + ys * px], axis=1))
    # Mittellinien duenner Striche: die Fusspunkte zweier Nachbarpunkte liegen sich gegenueber (Striche, die nicht schneller als rund
    # 40 Grad spitz zulaufen). Nachbarn ueber die laufende Nummer im Streifen
    num = np.full((h, w), -1, dtype=np.int32)
    num[ys, xs] = np.arange(len(ys), dtype=np.int32)
    mid = np.zeros(len(ys), dtype=bool)
    for jy, jx in ((0, 1), (1, 0)):
        q = num[ys + jy, xs + jx]
        i = np.nonzero(q >= 0)[0]
        q = q[i]
        dm = np.maximum(dd[i], dd[q])
        gap = np.sqrt(((foot[i] - foot[q]) ** 2).sum(1))
        hit = (gap > 1.88 * dm) & (dm > 1.2 * px) & (dm < r)     # (dicht am Umriss sagt der Abstand der Fusspunkte nichts)
        first = dd[i] >= dd[q]
        mid[i[hit & first]] = True
        mid[q[hit & ~first]] = True
    thick = dd >= r
    mid &= dd > 0.0
    if mid.any():
        # kurze Stuecke ohne Anschluss sind keine Striche, sondern Ecken (Rasterrauschen dicht am Umriss): sie wuerden Spitzen stehen lassen
        Mk = np.zeros((h, w), dtype=bool)
        Mk[ys[mid | thick], xs[mid | thick]] = True
        Mk = ndimage.binary_dilation(Mk, iterations=1)
        lab, n = ndimage.label(Mk, structure=np.ones((3, 3), bool))
        reg, nr = ndimage.label(inside, structure=np.ones((3, 3), bool))
        l_ = lab[ys, xs]
        keep = np.zeros(n + 1, dtype=bool)
        keep[np.unique(l_[thick])] = True
        for k, sl in enumerate(ndimage.find_objects(lab), 1):
            if sl is not None and max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) >= 18:
                keep[k] = True
        have = np.zeros(nr + 1, dtype=bool)                      # Punkte (i, Ü): ihr einziges Stueck bleibt
        ok = (mid | thick) & keep[l_]
        have[np.unique(reg[ys[ok], xs[ok]])] = True
        mid &= keep[l_] | ~have[reg[ys, xs]]
    core = np.nonzero(mid | thick)[0]
    if not len(core):
        return None
    # oertliche halbe Strichbreite = Abstand des naechsten Kernpunkts vom Umriss, hoechstens r. Breiter Strich: genau r - die
    # Hoehenlinien sind dann echte Parallelkurven, an den Ecken in Gehrung. Wo sich die Breite aendert, weich (auf einem 3x groeberen Raster)
    P = np.stack([xs, ys], axis=1).astype(np.float64)
    M = np.minimum(dd[core[cKDTree(P[core]).query(P, workers=-1)[1]]], r)
    ry, rx = np.nonzero(rim)
    if M.min() < r - 0.5 * px:
        hc, wc = h // 3 + 1, w // 3 + 1
        k = (ys // 3) * wc + xs // 3
        sg = max(1.2, 0.22 / (3.0 * px))
        a_ = ndimage.gaussian_filter(np.bincount(k, M, hc * wc).reshape(hc, wc), sg)
        b_ = ndimage.gaussian_filter(np.bincount(k, None, hc * wc).astype(np.float64).reshape(hc, wc), sg)
        Mc = np.where(b_ > 1e-6, a_ / np.maximum(b_, 1e-6), r)

        def at(y, x):
            return ndimage.map_coordinates(Mc, [(y - 1.0) / 3.0, (x - 1.0) / 3.0], order=1, mode='nearest')
        M, Mr = at(ys, xs), at(ry, rx)
    else:
        M, Mr = np.full(len(ys), r), np.full(len(ry), r)
    u = np.where(inside, 1.2, -1.0)
    u[ys, xs] = np.minimum(dd / np.maximum(M, 1e-6), 1.2)
    du, _f = D(np.stack([x0 + rx * px, y0 + ry * px], axis=1))
    u[ry, rx] = du / np.maximum(Mr, px)
    return u, (x0, y0), px


def _levels(kind, n):
    """[(u, Hoehe 0..1)] von der Unterkante der Rundung bis zum Deckel (ohne u = 0)"""
    if kind == 'chamfer':
        return [(U_TOP * k / 6.0, k / 6.0) for k in range(1, 7)]
    T = math.acos(1.0 - U_TOP)
    th = [T * (k + 0.5) / (n + 0.5) for k in range(1, n + 1)]     # erste Stufe 1,5-mal so gross: sonst liegen zwei Kurven fast aufeinander
    return [(1.0 - math.cos(t), math.sin(t) / math.sin(T)) for t in th]


def _contours(u, o, px, level, eps):
    from skimage import measure
    out = []
    for c in measure.find_contours(u, level):
        if len(c) < 5 or not np.allclose(c[0], c[-1]):
            continue
        out.append(np.stack([o[0] + c[:-1, 1] * px, o[1] + c[:-1, 0] * px], axis=1))
    if not out:
        return mf.CrossSection()
    return mf.CrossSection(out, mf.FillRule.EvenOdd).simplify(eps)


def _dense(p, h):
    """Linienzug mit Zwischenpunkten: keine Strecke laenger als h"""
    q = np.roll(p, -1, axis=0)
    k = np.maximum(1, np.ceil(np.sqrt(((q - p) ** 2).sum(1)) / h).astype(np.int64))
    i = np.repeat(np.arange(len(p)), k)
    t = (np.arange(len(i)) - np.repeat(np.cumsum(k) - k, k)) / k[i]
    return p[i] + t[:, None] * (q[i] - p[i])


def _strip(a, b):
    """Band zwischen zwei gleichlaufenden geschlossenen Linienzuegen a und b: -> Dreiecke (Nummern: a = 0.., b = len(a)..) oder None.
    Die Punkte von a werden auf b gelotet; nach der Bogenlaenge sortiert geht es abwechselnd auf a und b weiter. Gelotet wird nur auf
    Strecken, die in dieselbe Richtung laufen: in einer engen Kerbe liegt die gegenueberliegende Seite manchmal naeher."""
    na, nb = len(a), len(b)
    j0 = int(((b - a[0]) ** 2).sum(1).argmin())
    B = np.roll(b, -j0, axis=0)
    seg = np.roll(B, -1, axis=0) - B
    ln = np.sqrt((seg ** 2).sum(1))
    L = float(ln.sum())
    sb = np.concatenate([[0.0], np.cumsum(ln)])
    tan = np.roll(a, -1, axis=0) - a
    tan = tan / np.maximum(np.sqrt((tan ** 2).sum(1)), 1e-12)[:, None]
    tan = tan + np.roll(tan, 1, axis=0)
    from scipy.spatial import cKDTree
    near = cKDTree(B).query(a, k=min(10, nb))[1].reshape(na, -1)
    best = np.full(na, np.inf)
    s = np.zeros(na)
    for c in range(near.shape[1]):
        for jj in (near[:, c], (near[:, c] - 1) % nb):
            t = np.clip(((a - B[jj]) * seg[jj]).sum(1) / np.maximum(ln[jj] ** 2, 1e-24), 0.0, 1.0)
            dd = ((a - B[jj] - t[:, None] * seg[jj]) ** 2).sum(1) + np.where((seg[jj] * tan).sum(1) < 0.0, 1e6, 0.0)
            w = dd < best
            best[w] = dd[w]
            s[w] = (sb[jj] + t * ln[jj])[w]
    ds = np.diff(np.concatenate([s, s[:1]]))
    ds = (ds + L / 2.0) % L - L / 2.0
    if abs(float(ds.sum()) - L) > 1e-6 * max(L, 1.0):
        return None
    s0 = s[0] if s[0] < L / 2.0 else s[0] - L
    S = s0 + np.concatenate([[0.0], np.cumsum(ds)])              # a[0] .. a[na] (= a[0] eine Runde weiter)
    S = np.maximum.accumulate(S)
    ka = (S[:-1] + S[1:]) / 2.0                                  # Schritt a[i] -> a[i + 1]
    kb = (sb[:-1] + sb[1:]) / 2.0                                # Schritt B[j] -> B[j + 1]
    typ = np.concatenate([np.zeros(na, np.int64), np.ones(nb, np.int64)])
    order = np.lexsort((typ, np.concatenate([ka, kb])))
    typ = typ[order]
    ia = np.cumsum(typ == 0) - (typ == 0)                        # Stand vor dem Schritt
    ib = np.cumsum(typ == 1) - (typ == 1)
    A0, A1 = ia % na, (ia + 1) % na
    B0, B1 = na + (ib + j0) % nb, na + (ib + 1 + j0) % nb
    return np.where((typ == 0)[:, None], np.stack([A0, A1, B0], axis=1), np.stack([A0, B1, B0], axis=1))


def _covers(P, t, area):
    """Deckt das Band genau seine Flaeche? (Summe der Dreiecke ohne Vorzeichen: ein Ueberschlag macht sie groesser)"""
    Q = P[t]
    d1, d2 = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
    return abs(0.5 * float(np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0]).sum()) - area) < 2e-3 * area + 2e-3


def _band(qa, la, na, qb, lb, nb):
    """Flaeche zwischen zwei Ringen (qa aussen herum, qb innen; la / lb ihre Schleifen, na / nb deren Nummern). Je zusammenhaengendes
    Stueck: hat es genau eine Schleife von jedem Ring, ein Streifen; wo Schleifen zusammenlaufen oder verschwinden, trianguliert.
    Welche Schleifen zusammengehoeren, sagt die Flaeche selbst (qa - qb) - nicht die Naehe: eine kleine Schlaufe liegt oft naeher
    an einem fremden Strich als an ihrer eigenen naechsten Hoehenlinie."""
    from scipy.spatial import cKDTree
    lo = list(la) + list(lb)
    own = np.repeat(np.arange(len(lo)), [len(p) for p in lo])
    tree = cKDTree(np.concatenate(lo))
    out = []
    used = set()
    for piece in (qa - qb).decompose():
        ids = []
        for p in polys(piece):
            d, j = tree.query(p)
            i = int(np.bincount(own[j[d < 1e-5]], minlength=len(lo)).argmax()) if (d < 1e-5).any() else -1
            ids.append(i)
        if not ids or -1 in ids or used & set(ids) or len(set(ids)) != len(ids):
            return None
        used |= set(ids)
        ai, bi = [i for i in ids if i < len(la)], [i - len(la) for i in ids if i >= len(la)]
        if len(ai) == 1 and len(bi) == 1:
            x, y = la[ai[0]], lb[bi[0]]
            t, area = _strip(x, y), float(piece.area())
            if t is None or not _covers(np.concatenate([x, y]), t, area):
                t = _strip(y, x)                                 # andersherum gelotet, Nummern und Umlauf zurueck
                if t is not None:
                    t = np.where(t < len(y), t + len(x), t - len(y))[:, ::-1]
                if t is None or not _covers(np.concatenate([x, y]), t, area):
                    t = None
                    LAST['fans'] = LAST.get('fans', 0) + 1
            if t is not None:
                out.append(np.concatenate([na[ai[0]], nb[bi[0]]])[t])
                continue
        loops = [la[k] for k in ai] + [lb[k][::-1] for k in bi]
        nu = np.concatenate([na[k] for k in ai] + [nb[k][::-1] for k in bi])
        t = np.asarray(mf.triangulate(loops, 1e-7), dtype=np.int64)
        if len(t):
            out.append(nu[t])
    if len(used) != len(lo):
        return None
    return np.concatenate(out) if out else np.zeros((0, 3), np.int64)


def extrude(cs, z0, z1, kind='none', r=0.0, steps=6, px=None, tol=0.004):
    """Koerper ueber dem Umriss cs von z0 bis z1, obere Kante rund / gefast (r mm). Geht es nicht, kommt die gerade Extrusion.
    tol = erlaubte Abweichung der Kurven (mm). LAST['r'] = verwendetes Mass (0 = ohne)."""
    H = float(z1 - z0)
    plain = mf.Manifold.extrude(cs, H).translate((0.0, 0.0, z0))
    LAST.clear()
    LAST.update(r=0.0)
    r = min(float(r), H - 0.2)
    if kind not in ('round', 'chamfer') or r < 0.05:
        return plain
    b = cs.bounds()
    span = max(b[2] - b[0], b[3] - b[1])
    if px is None:
        op = cs.offset(-r, mf.JoinType.Round, 2.0, 24)
        thin = 1.0 if op.is_empty() else (cs - op.offset(r, mf.JoinType.Round, 2.0, 24)).area() / max(cs.area(), 1e-9)
        px = min(0.1, max(0.04, r / 14.0)) if thin < 0.01 else min(0.05, max(0.03, r / 14.0))      # duenne Striche: feiner
        px = max(px, span / 3600.0)
    f = field(cs, r, px)
    if f is None:
        return plain
    u, o, px = f
    lv = _levels(kind, max(3, int(steps)))
    P = polys(cs)
    rings = [(cs, z1 - r)]
    u0 = 0.0
    for uk, hk in lv:
        gap = (uk - u0) * r
        q = _contours(u, o, px, uk, min(tol, 0.1 * gap))
        # sicher innerhalb der vorigen Kurve (dort, wo ein Strich duenn ist, liegen sie dicht beieinander)
        q = q ^ rings[-1][0].offset(-min(0.004, 0.1 * gap), mf.JoinType.Miter, 2.0)
        if q.is_empty():
            break
        ps = [s for s in q.decompose() if s.area() > 1e-4]
        if not ps:
            break
        q = mf.CrossSection.compose(ps) if len(ps) > 1 else ps[0]
        rings.append((q, z1 - r + r * hk))
        u0 = uk
    if len(rings) < 2:
        return plain
    rings[-1] = (rings[-1][0], z1)
    V, F, n = [], [], 0
    idx = []                                                     # je Ring: (Schleifen, erste Nummer je Schleife)
    h = max(0.35, 60.0 * tol, span / 400.0)
    for q, z in rings:
        lo = [_dense(p, h) for p in (polys(q) if q is not cs else P)]
        st = []
        for p in lo:
            st.append(n)
            V.append(np.column_stack([p, np.full(len(p), z)]))
            n += len(p)
        idx.append((lo, st))
    st_bot = []
    P = idx[0][0]
    for p in P:
        st_bot.append(n)
        V.append(np.column_stack([p, np.full(len(p), z0)]))
        n += len(p)

    def cap(loops, nums):
        t = np.asarray(mf.triangulate(loops, 1e-7), dtype=np.int64)
        return np.concatenate(nums)[t] if len(t) else np.zeros((0, 3), np.int64)

    num = [[np.arange(s, s + len(p)) for p, s in zip(lo, st)] for lo, st in idx]
    bot = [np.arange(s, s + len(p)) for p, s in zip(P, st_bot)]
    F.append(cap(P, bot)[:, ::-1])
    for a, bb in zip(bot, num[0]):                               # Wand
        a2, b2 = np.roll(a, -1), np.roll(bb, -1)
        F.append(np.stack([a, a2, b2], axis=1))
        F.append(np.stack([a, b2, bb], axis=1))
    for k in range(len(idx) - 1):                                # Baender
        f = _band(rings[k][0], idx[k][0], num[k], rings[k + 1][0], idx[k + 1][0], num[k + 1])
        if f is None:
            lo = list(idx[k][0]) + [p[::-1] for p in idx[k + 1][0]]
            f = cap(lo, num[k] + [q[::-1] for q in num[k + 1]])
            LAST['plain_bands'] = LAST.get('plain_bands', 0) + 1
        F.append(f)
    F.append(cap(idx[-1][0], num[-1]))
    V, F = np.concatenate(V), np.concatenate(F)
    M = mf.Manifold(mf.Mesh64(vert_properties=V, tri_verts=F.astype(np.uint64)))
    if M.status() != mf.Error.NoError or M.is_empty():
        LAST.update(fail=str(M.status()))
        return plain
    LAST.update(r=r, tris=len(F), rings=len(rings))
    return M
