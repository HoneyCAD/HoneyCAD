# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kleine Details als Einsatz: Das Detail bekommt unter seiner Haut einen Fuss, der ein Stueck in die Figur hineinreicht, die Figur bekommt die passende
Tasche. Alle Waende laufen in Steckrichtung, das Spiel liegt ganz am Einsatz. Einen Verbinder braucht es nicht: Der Umriss selbst fuehrt."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from scipy import ndimage as ndi
from scipy import sparse as sp
from scipy.spatial import Delaunay, cKDTree

from . import cut, near, sheet

DEEP, TOL = 2.0, 0.15         # Vorgaben in mm: Tiefe des Fusses, Spiel rundum
THIN = 0.5                    # flacher als das lohnt kein Fuss
WALL = 0.8                    # so viel Stoff bleibt hinter und neben der Tasche
BACK = 0.5                    # in duennen Platten hinter ihr etwas weniger, aber nie weniger als das
FLOOR = 0.15                  # Luft unter dem Fuss fuer Kleber
EDGE = 0.3                    # Fase unten am Fuss: die erste Schicht quillt sonst ueber


class InlayError(ValueError):
    pass


class Inlay:
    """Ergebnis: d Steckrichtung (nach aussen), part/body = (Punkte, Dreiecke) wie cut.caps, move = (Punkte der Haut, neue Lage), deep = Tiefe"""


def axis(V, F, up, P):
    """Steckrichtung: Mittel ueber das Detail, dann so gekippt, dass auch die am staerksten geneigte Stelle des Randes noch gut wegkommt"""
    A = V[F[up]]
    d = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]).sum(0)
    ln = np.linalg.norm(d)
    if ln < 1e-9:
        raise InlayError('closed')
    d = d / ln
    n = sheet.sides(P, V, F, up)[1]                               # Haut der Figur am Rand
    n = n[np.linalg.norm(n, axis=1) > 0.5]
    best = d, float(np.quantile(n @ d, 0.03)) if len(n) else 1.0
    q = d
    for _ in range(25):
        if best[1] > 0.75 or not len(n):
            break
        h = n @ q
        q = q + 0.25 * n[h <= np.quantile(h, 0.1)].mean(0)
        q /= np.linalg.norm(q)
        v = float(np.quantile(n @ q, 0.03))
        if v > best[1] + 0.01:
            best = q, v
    return best[0]


def flat(P, d):
    u, v = cut.frame(d)[:2]
    return np.stack([P @ u, P @ v], 1), P @ d, u, v


def _area(Q):
    x, y = Q[:, 0], Q[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


GONE = 4.0                    # wandert ein Punkt weiter als so viel Mal g, gibt es den Umriss dort nicht mehr (schmale Zunge)


def shrink(polys, g, far=None):
    """Umriss (aussen links herum, Loecher rechts herum) um g kleiner -> je Schleife ein Ring mit gleich vielen Punkten oder None, wenn er dabei
    zerfaellt. far = Ringe (je Schleife): Diese Punkte gelten dort, wo der Umriss verschwaende, zum Beispiel in einer schmalen Zunge"""
    import manifold3d as mf
    if g <= 0:
        return [q.copy() for q in polys]
    tiny = {}
    for i, q in enumerate(polys):                                 # winzige Schleifen gehen beim Versetzen verloren: zur Mitte ziehen oder weiten
        a = _area(q)
        if len(polys) > 1 and abs(a) < 12.0 * g * g + 1e-6 and abs(a) < 0.05 * max(abs(_area(k)) for k in polys):
            tiny[i] = q.mean(0) + (0.5 if a > 0 else 1.2) * (q - q.mean(0))
    all_, polys, far = polys, [q for i, q in enumerate(polys) if i not in tiny], far and [q for i, q in enumerate(far) if i not in tiny]
    cs = mf.CrossSection([np.asarray(q, float) for q in polys], mf.FillRule.Positive).offset(-g, mf.JoinType.Miter, 2.5)
    R = [np.asarray(q, float) for q in cs.to_polygons()]
    R = sorted((q for q in R if abs(_area(q)) > 0.02 * g), key=lambda q: -abs(_area(q)))
    more = R[len(polys):]                                         # schmale Zungen reissen ab: Kruemel weglassen
    if len(R) < len(polys) or sum(abs(_area(q)) for q in more) > 0.02 * sum(abs(_area(q)) for q in polys):
        return None
    R = R[:len(polys)]
    out, left = [], list(range(len(R)))
    for q in polys:
        s = np.sign(_area(q))
        k = min((i for i in left if np.sign(_area(R[i])) == s), key=lambda i: float(cKDTree(R[i]).query(q)[0].mean()), default=None)
        if k is None:
            return None
        left.remove(k)
        r = _follow(q, R[k])
        if far is None and np.linalg.norm(r - q, axis=1).max() > GONE * g:
            return None
        out.append(r if far is None else _keep(far[len(out)], q, r, GONE * g))
    out = iter(out)
    return [tiny[i] if i in tiny else next(out) for i in range(len(all_))]


def _keep(e, q, r, most):
    """Ring r der Schleife q; wo er weiter als most von ihr weg ist, gilt e (und ein Stueck daneben)"""
    bad = np.linalg.norm(r - q, axis=1) > most
    if not bad.any():
        return r
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.roll(q, -1, 0) - q, axis=1))]
    n, at = s[-1], s[:-1]
    p = at[bad]
    i = np.searchsorted(p, at)
    d = np.minimum(np.abs(at - p[i % len(p)]), np.abs(at - p[i - 1]))      # Weg entlang der Schleife bis zur naechsten solchen Stelle
    return np.where((np.minimum(d, n - d) < most)[:, None], e, r)


def _follow(q, r):
    """Zu jedem Punkt der Schleife q den passenden auf dem Ring r, der Reihe nach und ohne Doppelte"""
    n = len(q)
    e = np.roll(r, -1, 0) - r
    le = np.maximum(np.linalg.norm(e, axis=1), 1e-12)
    s = np.r_[0.0, np.cumsum(le)]
    m = max(8, min(4000, int(s[-1] / max(float(np.median(np.linalg.norm(np.roll(q, -1, 0) - q, axis=1))), 1e-6) * 2)))
    t = np.linspace(0, s[-1], m, endpoint=False)

    def at(t):
        t = np.mod(t, s[-1])
        k = np.clip(np.searchsorted(s, t, 'right') - 1, 0, len(r) - 1)
        return r[k] + e[k] * ((t - s[k]) / le[k])[:, None]
    a = t[cKDTree(at(t)).query(q)[1]]
    a = np.unwrap(a, period=s[-1])                                # laeuft einmal herum
    a = a - s[-1] * round((a[0]) / s[-1])
    lo, hi = np.maximum.accumulate(a), np.minimum.accumulate(a[::-1])[::-1]
    a = 0.5 * (lo + hi)
    a = a[0] + np.clip(a - a[0], 0.0, s[-1])
    lq = np.r_[0.0, np.cumsum(np.linalg.norm(np.roll(q, -1, 0) - q, axis=1))]
    even = a[0] + s[-1] * lq[:n] / lq[-1]
    return at(0.97 * a + 0.03 * even)


def simple(polys):
    """Ueberschneidet sich der Umriss nirgends?"""
    import manifold3d as mf
    a = np.array([_area(q) for q in polys])
    return abs(mf.CrossSection([np.asarray(q, float) for q in polys], mf.FillRule.Positive).area() - a.sum()) < 0.002 * np.abs(a).max()


def _cover(R, cuts, most):
    """Umriss R (Schleifen hintereinander, Grenzen cuts) mit gleichmaessigen Dreiecken fuellen -> (Punkte, Dreiecke); vorne stehen die Randpunkte"""
    n, polys = len(R), np.split(R, cuts[1:-1])
    lo, hi = R.min(0), R.max(0)
    g = max(most, float(np.sqrt(np.prod(hi - lo + 1e-9) / 12000)))
    x, y = np.meshgrid(np.arange(lo[0], hi[0] + g, g), np.arange(lo[1], hi[1] + g, 0.866 * g))
    x[1::2] += 0.5 * g
    G = np.stack([x.ravel(), y.ravel()], 1)
    G = G[_inside(polys, G)]
    G = G[cKDTree(R).query(G)[0] > 0.6 * g] if len(G) else G
    Q = np.concatenate([R, G])
    T = Delaunay(Q).simplices.astype(np.int64)
    A = Q[T]
    s = (A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1]) - (A[:, 1, 1] - A[:, 0, 1]) * (A[:, 2, 0] - A[:, 0, 0])
    T[s < 0] = T[s < 0][:, ::-1]
    a = np.arange(n)
    b = np.concatenate([np.r_[np.arange(i + 1, j), i] for i, j in zip(cuts, cuts[1:])])
    E = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1)
    miss = ~np.isin(np.minimum(a, b) * len(Q) + np.maximum(a, b), E[:, 0] * len(Q) + E[:, 1])
    if miss.any():
        T = _force(Q, T, a[miss], b[miss])
        if T is None:
            return R, _tri(polys)
    T = T[_inside(polys, Q[T].mean(1))]
    return (Q, T) if _rim_ok(T, a, b, len(Q)) else (R, _tri(polys))


def _rim_ok(T, a, b, n):
    """Ist der Rand des Netzes T genau die Kantenfolge a -> b?"""
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    k = E[:, 0] * n + E[:, 1]
    once = k[~np.isin(k, E[:, 1] * n + E[:, 0])]
    return len(once) == len(a) and np.array_equal(np.sort(once), np.sort(a * n + b))


def _force(Q, T, a, b):
    """Fehlende Randkanten a-b ins Netz T zwingen: kreuzende Kanten umklappen"""
    def o(p, q, r):
        return (Q[q, 0] - Q[p, 0]) * (Q[r, 1] - Q[p, 1]) - (Q[q, 1] - Q[p, 1]) * (Q[r, 0] - Q[p, 0])
    T = [list(map(int, x)) for x in T]
    own = {}
    for i, x in enumerate(T):
        for k in range(3):
            own[x[k], x[(k + 1) % 3]] = i
    at = {}
    for i, x in enumerate(T):
        for q in x:
            at.setdefault(q, set()).add(i)
    for p, q in zip(map(int, a), map(int, b)):
        for _ in range(200):
            if (p, q) in own or (q, p) in own:
                break
            hit = None
            for (r, s), i in list(own.items()) if len(own) < 600 else [((T[i][k], T[i][(k + 1) % 3]), i) for i in _walk(T, own, at, o, p, q) for k in range(3)]:
                if r in (p, q) or s in (p, q) or (s, r) not in own:
                    continue
                if o(p, q, r) * o(p, q, s) < 0 and o(r, s, p) * o(r, s, q) < 0:
                    m = next(v for v in T[i] if v not in (r, s))
                    j = own[s, r]
                    n = next(v for v in T[j] if v not in (r, s))
                    if o(m, n, s) * o(m, n, r) < 0 and abs(o(m, r, n)) > 1e-14 and abs(o(n, s, m)) > 1e-14:
                        hit = i, j, r, s, m, n
                        break
            if hit is None:
                return None
            i, j, r, s, m, n = hit
            for x in (i, j):
                for k in range(3):
                    own.pop((T[x][k], T[x][(k + 1) % 3]), None)
                    at[T[x][k]].discard(x)
            T[i], T[j] = [m, r, n], [n, s, m]
            for x in (i, j):
                for k in range(3):
                    own[T[x][k], T[x][(k + 1) % 3]] = x
                    at[T[x][k]].add(x)
        else:
            return None
    return np.array(T, np.int64)


def _walk(T, own, at, o, p, q):
    """Dreiecke entlang der Strecke p-q"""
    out, todo, seen = [], list(at.get(p, ())), set()
    while todo:
        i = todo.pop()
        if i in seen:
            continue
        seen.add(i)
        x = T[i]
        s = [o(p, q, v) for v in x]
        if min(s) > 0 or max(s) < 0:
            continue
        out.append(i)
        for k in range(3):
            r, u = x[k], x[(k + 1) % 3]
            if o(p, q, r) * o(p, q, u) < 0 and o(r, u, p) * o(r, u, q) < 0 and (u, r) in own:
                todo.append(own[u, r])
    return out


def _shut(phi, X, d, span):
    """Anteil der Stellen, ueber denen beim Herausziehen in Richtung d noch Figur im Weg ist"""
    A, o, h = phi
    hit = np.zeros(len(X), bool)
    for t in np.arange(1.0, 13.0, 1.0):
        v = ndi.map_coordinates(A, ((X + (span + t) * d - o) / h).T, order=1, mode='constant', cval=-9.0)
        hit |= v > 0.4 * h
    return float(hit.mean())


def _free(phi, solid, X, d, most, wall):
    """Wie tief kommt man von den Punkten X aus gegen d in die Figur, bis davor oder daneben weniger als wall Stoff bliebe?"""
    A, o, h = phi
    s = np.arange(0.15, most + 0.1, 0.15)
    out, ok = np.zeros(len(X)), np.ones(len(X), bool)
    thick, on, was = np.full(len(X), np.inf), np.zeros(len(X), bool), np.zeros(len(X))      # so dick ist die Figur hier in Steckrichtung
    for t in np.arange(0.0, most + wall + FLOOR + 0.15, 0.15):
        v = ndi.map_coordinates(A, ((X - t * d - o) / h).T, order=1, mode='constant', cval=-9.0)
        end = on & (v < 0.0) & (thick == np.inf)
        thick[end] = t - 0.15 * np.clip(v / np.minimum(v - was, -1e-9), 0.0, 1.0)[end]
        was, on = v, on | (v > 0.0)
        if t > 1.5 * h:                                           # bis hier nie in der Figur: darunter ist Luft
            thick[~on] = 0.0
    v0 = ndi.map_coordinates(A, ((X - o) / h).T, order=1, mode='constant', cval=-9.0)
    off = np.clip(-v0, 0.0, 0.7 * h)                              # Wuerfel sind grob: an Stufen liegt der Punkt rechnerisch schon draussen
    for t in s:
        Q = X - t * d
        c = (Q - o) / h
        v = ndi.map_coordinates(A, c.T, order=1, mode='constant', cval=-9.0)
        ok &= v >= min(wall, 0.25 * t) - 0.35 * h - off * max(0.0, 1.0 - t / (2.5 * h))
        if solid is not None and t > 1.5 * h:
            k = np.rint((Q - solid[1]) / solid[2]).astype(int)
            i = ((k >= 0) & (k < np.array(solid[0].shape))).all(1)
            i[i] &= solid[0][k[i, 0], k[i, 1], k[i, 2]]
            ok &= i
        out[ok] = t
        if not ok.any():
            break
    return np.minimum(out, np.maximum(thick - FLOOR - np.clip(0.35 * thick, BACK, wall), 0.0))


class Bed:
    """Boden des Fusses als Hoehenfeld: so eben wie moeglich, hoechstens slope geneigt, ueberall unter den Grenzen (q, c)"""
    def __init__(self, q, c, slope):
        self.slope, self.low = slope, float(c.min())
        self.flat = slope == 0.0
        if self.flat:
            return
        self.o = q.min(0) - 1e-6
        self.g = max(0.12, float(np.ptp(q, axis=0).max()) / 70)
        k = ((q - self.o) / self.g).round().astype(int)
        n = k.max(0) + 1
        Z = np.full(n, np.inf)
        np.minimum.at(Z, (k[:, 0], k[:, 1]), c)
        a, b = np.nonzero(np.isfinite(Z))
        z = Z[a, b]
        A = np.stack([a, b], 1).astype(np.float32)
        G = np.stack(np.meshgrid(np.arange(n[0]), np.arange(n[1]), indexing='ij'), 2).reshape(-1, 2).astype(np.float32)
        out = np.empty(len(G))
        for s in range(0, len(G), 1500):
            d = np.sqrt(((G[s:s + 1500, None] - A[None]) ** 2).sum(2))
            out[s:s + 1500] = (z[None] + slope * self.g * d).min(1)
        self.Z = ndi.gaussian_filter(out.reshape(n), 1.2, mode='nearest')
        self.Z -= max(0.0, float(np.quantile(self.at(q) - c, 0.995)))

    def at(self, q):
        if self.flat:
            return np.full(len(q), self.low)
        return ndi.map_coordinates(self.Z, ((q - self.o) / self.g).T, order=1, mode='nearest')


# Kosten: genug Material zaehlt vor einem ebenen Boden, ein ebener Boden vor der vollen Tiefe
DEPTHS = ((1.0, 0.0), (0.7, 0.5), (0.45, 1.1), (0.25, 2.6))
SLOPES = ((0.0, 0.0), (0.2, 1.2), (0.45, 1.5))
STEEP = 0.9, 1.4, 2.0         # geht es nur schraeg zur Flaeche heraus (Scheibe hinter einer Figur): eine schraege Platte statt eines tiefen Klotzes


def block(deep):
    """Ab dieser Tiefe (mm) ist der Fuss ein Klotz"""
    return 2.0 * deep + 1.0


def make(V, F, up, loops, phi, solid=None, deep=DEEP, tol=TOL, force=False, way=None):
    """Einsatz bauen. V, F = Haut (mm), up = Dreieck gehoert zum Detail, loops = Schnittlinien (Nummern in V), phi = (Tiefe je Wuerfel, Ursprung, Weite),
    solid = (Wuerfel des Teils, Ursprung, Weite), way = feste Steckrichtung"""
    L = np.concatenate(loops)
    n, P = len(L), V[L]
    cuts = np.r_[0, np.cumsum([len(q) for q in loops])]
    si = np.unique(F[up])
    S = V[si]
    d0 = axis(V, F, up, P) if way is None else way
    few = S[np.linspace(0, len(S) - 1, min(len(S), 2500)).astype(int)]

    T = V[F[up]]
    N = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    w = np.linalg.norm(N, axis=1)
    d1 = d0 if way is not None else near.way(N / np.maximum(w, 1e-30)[:, None], w)      # senkrecht auf der Platte

    def plan(d):
        s = _plan(P, few, cuts, d, phi, solid, deep)
        if s is not None:                                         # wenig gekippt und nicht unnoetig tief
            s.score += 0.8 * (1.0 - float(max(d @ d0, d @ d1))) + 0.25 * max(0.0, s.why[3] / deep - 1.2)
        return s
    best = plan(d0)
    if d1 @ d0 < 0.996:
        best = min([s for s in (best, plan(d1)) if s is not None], key=lambda s: s.score, default=None)
    if way is None and (best is None or best.score > GOOD):                         # gekippt besser?
        with ThreadPoolExecutor(8) as ex:
            R = [s for s in ex.map(plan, tilts(d0)) if s is not None] + ([] if best is None else [best])
        best = min(R, key=lambda s: s.score, default=None)
    if best is None:
        raise InlayError('around')
    if best.score > POOR and way is not None:                     # eine andere Richtung gibt es nicht
        low = _plan(P, few, cuts, way, phi, solid, deep, True)
        if low.score <= LAST:
            return _build(low, V, S, si, L, cuts, tol)
    if best.score > POOR and not force:
        raise InlayError('slim' if 40.0 * best.why[2] > POOR else 'thin')      # dahinter fehlt Platz / es klemmt
    return _build(best, V, S, si, L, cuts, tol)


GOOD, POOR = 0.6, 3.2         # Note des Einsatzes: bis hier nicht weitersuchen / ab hier lohnt kein Fuss
LAST = 4.8                    # steht die Steckrichtung fest, ist auch ein flacher, schraeger Fuss besser als keiner


def tilts(d):
    u, v = cut.frame(d)[:2]
    for w in (15.0, 32.0):
        for k in range(8):
            a = np.pi * k / 4
            q = np.cos(np.radians(w)) * d + np.sin(np.radians(w)) * (np.cos(a) * u + np.sin(a) * v)
            yield q / np.linalg.norm(q)


class _Plan:
    pass


def _plan(P, S, cuts, d, phi, solid, deep, fixed=False):
    """Geht es in Steckrichtung d? -> Umriss, Boden und eine Note (0 = eben, volle Tiefe, nichts klemmt) oder None. fixed: es gibt keine andere Richtung,
    dann lieber ein flacher Fuss als einer, der irgendwo durchstoesst"""
    import manifold3d as mf
    s, n = _Plan(), len(P)
    s.d = d
    s.uv, s.z, s.u, s.v = flat(P, d)
    polys = [s.uv[a:b] for a, b in zip(cuts, cuts[1:])]
    ar = np.array([_area(q) for q in polys])
    if ar[int(np.argmax(np.abs(ar)))] < 0:
        return None
    whole = mf.CrossSection([np.asarray(q, float) for q in polys], mf.FillRule.Positive).area()
    if ar.sum() < 0.1 * np.abs(ar).sum() or abs(whole - ar.sum()) > 0.03 * ar.max():
        return None
    s.polys, s.area = polys, float(ar.sum())
    s.suv, s.sz = np.stack([S @ s.u, S @ s.v], 1), S @ d
    I = _inside(polys, s.suv)
    pick = np.linspace(0, n - 1, min(n, 300)).astype(int)
    rim = cKDTree(s.uv[pick])
    zr = s.z[pick][rim.query(s.suv)[1]]                           # Hoehe des Randes daneben
    k = np.flatnonzero(~I & (s.sz < zr - 0.02))                   # greift unter den Rand der Figur
    under = float(np.minimum(cKDTree(s.uv).query(s.suv[k])[0], 1.0).sum()) / max(1, len(S)) if len(k) else 0.0
    inner = np.flatnonzero(I)[::max(1, int(np.ceil(I.sum() / 450)))]
    q = np.concatenate([s.uv[pick], s.suv[inner]])
    low = s.z[pick].copy()                                        # Stufe am Rand (vertieftes Detail): es zaehlt der Grund daneben
    a, b = cKDTree(s.suv).query(s.uv[pick], k=min(12, len(S)))
    a, b = a.reshape(len(pick), -1), b.reshape(len(pick), -1)
    low = np.minimum(low, np.where(a < 0.6, s.sz[b], np.inf).min(1))
    a, b = cKDTree(s.uv).query(s.uv[pick], k=min(24, n), distance_upper_bound=0.6)
    low = np.minimum(low, np.where(np.isfinite(a), np.r_[s.z, np.inf][b], np.inf).min(1))      # laeuft der Rand senkrecht hoch, zaehlt sein tiefster Punkt
    top = np.concatenate([low, np.minimum(s.sz[inner], zr[inner])])      # erhabene Details: es zaehlt der Rand, nicht die Kuppe
    span = float(np.ptp(top))
    X = np.concatenate([P[pick] + (low - s.z[pick])[:, None] * d, S[inner] + (top[len(pick):] - s.sz[inner])[:, None] * d])
    free = _free(phi, solid, X, d, span + deep, WALL)
    k = min(5, len(X))
    free = np.median(free[cKDTree(q).query(q, k=k)[1].reshape(len(X), -1)], 1)      # einzelne Ausreisser zaehlen nicht
    D = np.sqrt(((q[:, None].astype(np.float32) - q[None].astype(np.float32)) ** 2).sum(2))
    room, best, much = np.maximum(free, 0.4), None, 160.0 if fixed else 40.0
    for part, ca in DEPTHS:
        full = max(0.4, part * deep)
        for slope, cb in SLOPES:
            if best is not None and ca + cb >= best[0]:
                continue
            c = top - (np.minimum(full, room) if slope else full)
            depth = top - ((c[None] + slope * D).min(1) if slope else c.min())
            out = depth - room                                    # so weit ragt der Boden ueber den vorhandenen Platz hinaus
            bad = float(np.mean(out > 0.35)) + float(np.quantile(out, 0.995) > 1.0) * 0.1
            v = ca + cb + much * max(0.0, bad - 0.01) + 2.0 * float(np.mean(depth < 0.6 * full))
            if best is None or v < best[0]:
                best = v, (q, c, slope), (part, slope, bad, float(np.median(depth)))
    if best[2][3] > block(deep):
        for slope in STEEP:
            full = deep * np.sqrt(1.0 + slope * slope)            # quer zur Platte gemessen bleibt es bei deep
            c = top - np.minimum(full, room)
            depth = top - (c[None] + slope * D).min(1)
            out = depth - room
            bad = float(np.mean(out > 0.35)) + float(np.quantile(out, 0.995) > 1.0) * 0.1
            v = much * max(0.0, bad - 0.01) + 2.0 * float(np.mean(depth < 0.6 * full))
            if np.median(depth) < 0.6 * best[2][3] and v < best[0] + 0.5:
                best = best[0], (q, c, slope), (1.0, slope, bad, float(np.median(depth)))
                if best[2][3] <= block(deep):
                    break
    s.bed = best[1]
    shut = _shut(phi, X, d, span) if best[0] < LAST else 0.0
    s.score = best[0] + 25.0 * under + 6.0 * shut
    s.why = best[2] + (under, shut)
    return s


def _build(s, V, S, si, L, cuts, tol):
    r, n = Inlay(), len(L)
    r.score, r.why = s.score, s.why
    s.bed = Bed(*s.bed)
    s.suv, s.sz = np.stack([S @ s.u, S @ s.v], 1), S @ s.d
    d, u, v, uv, z = s.d, s.u, s.v, s.uv, s.z
    for g in (tol, 0.6 * tol, 0.35 * tol, 0.0):                   # duennste Stellen vertragen manchmal nicht das volle Spiel
        ends = shrink(s.polys, g)
        if ends is not None:
            break
    r.d, r.flat, r.tol, r.tight = d, s.bed.flat, g, g < tol
    ring = np.concatenate(ends)

    # Haut des Details am Rand um das Spiel zurueck, nach innen auslaufend
    w = 5.0 * max(tol, 1e-6)
    dist, at = cKDTree(V[L]).query(S, distance_upper_bound=w)
    near = np.isfinite(dist)
    new = s.suv.copy()
    new[near] += (ring - uv)[at[near]] * (1.0 - dist[near] / w)[:, None]
    k = np.flatnonzero(~_inside(ends, new))                       # Haut, die unter den Rand der Figur greift: bis an den Umriss zurueck
    k = k[s.sz[k] < z[cKDTree(uv).query(s.suv[k])[1]] - 0.01] if len(k) else k
    if len(k):
        new[k] = ring[cKDTree(ring).query(new[k])[1]]
        near[k] = True
    m = new[near] - s.suv[near]
    r.move = si[near], S[near] + m[:, :1] * u + m[:, 1:] * v

    def lift(q, h):
        return q[:, :1] * u + q[:, 1:] * v + np.asarray(h).reshape(-1, 1) * d

    bed = s.bed
    hp, gap = bed.at(ring), FLOOR + bed.slope * tol
    r.deep, r.least = float(np.median(z - hp)), float((z - hp).min())
    foot = shrink(s.polys, r.tol + EDGE, ends) if bed.flat and r.least > 2 * EDGE else None
    foot = None if foot is None or not simple(foot) else np.concatenate(foot)
    most = max(0.4, float(np.ptp(uv, axis=0).max()) / 60)

    def side(R, h, off, chamfer):
        """Wand von der Schleife hinunter und Boden -> (neue Punkte, Dreiecke), laeuft die Schleife vorwaerts"""
        rows, pts, m, T = [np.arange(n)], [], n, []
        for q, e in ([(R, h + EDGE), (chamfer, h)] if chamfer is not None else [(R, h)]):
            pts.append(lift(q, e))
            rows.append(m + np.arange(n))
            m += n
        for a, b in zip(rows, rows[1:]):
            for i, j in zip(cuts, cuts[1:]):
                k0 = np.arange(i, j)
                k1 = np.r_[k0[1:], i]
                T += [np.stack([a[k0], a[k1], b[k1]], 1), np.stack([a[k0], b[k1], b[k0]], 1)]
        R = R if chamfer is None else chamfer
        if bed.flat:
            T.append(rows[-1][0] + _tri(np.split(R, cuts[1:-1])))
        else:
            Q, B = _cover(R, cuts, most)
            pts.append(lift(Q[n:], bed.at(Q[n:]) - off))
            T.append(np.where(B < n, rows[-1][0] + B, m + B - n))
        return np.concatenate(pts), np.concatenate(T)
    q, T = side(ring, hp, 0.0, foot)
    r.part = q, T[:, ::-1]
    r.body = side(uv, bed.at(uv) - gap, gap, None)
    return r


SIDE = 0.35, 0.7              # so weit muss die Flaeche in Steckrichtung zeigen (Kosinus), damit der Fuss beginnt / seine volle Tiefe hat


def plate(W, T, h):
    """Duenne Platte hinter der Flaeche W, T: reicht ueberall h tief hinein -> (Punkte, Dreiecke, Flaeche)"""
    k, T = np.unique(T, return_inverse=True)
    W, T = W[k], T.reshape(-1, 3)
    a = np.cross(W[T[:, 1]] - W[T[:, 0]], W[T[:, 2]] - W[T[:, 0]])
    N = np.stack([np.bincount(T.ravel(), weights=np.repeat(a[:, k], 3), minlength=len(W)) for k in range(3)], 1)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-30)
    m, E = len(W), np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    k0, k1 = E[~np.isin(E[:, 0] * m + E[:, 1], E[:, 1] * m + E[:, 0])].T      # Rand: nur in einer Richtung belaufen
    F = np.concatenate([T, T[:, ::-1] + m, np.stack([k1, k0, m + k0], 1), np.stack([k1, m + k0, m + k1], 1)])
    return np.concatenate([W, W - h * N]), F, 0.5 * float(np.linalg.norm(a, axis=1).sum())


def shell(V, si, L, Y, T, phi, solid, deep, tol, way=None):
    """Stark gewoelbtes Detail: gleichmaessig dicke Schale statt Fuss mit geraden Waenden. L = Schnittlinie (Nummern in V), Y, T = glatte Flaeche hinein
    (Punkte, Dreiecke wie am Koerper), si = Punkte des Details. way = Steckrichtung: Die Waende laufen in diese Richtung, und der Fuss reicht nur dort
    in die Figur, wo die Flaeche nach vorn zeigt; an den Seiten (Arme eines Kreuzes um einen Stab) liegt er glatt auf -> Inlay"""
    n = len(L)
    P = V[L]
    W = np.concatenate([P, Y])
    m = len(W)
    E = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    M = sp.coo_matrix((np.ones(2 * len(E)), (np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]])), shape=(m, m)).tocsr()
    M.data[:] = 1.0
    M = sp.diags(1.0 / np.maximum(np.asarray(M.sum(1)).ravel(), 1)) @ M

    def cross(Q):
        return np.cross(Q[T[:, 1]] - Q[T[:, 0]], Q[T[:, 2]] - Q[T[:, 0]])

    def unit(x):
        return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-12)
    a = cross(W)
    A = np.linalg.norm(a, axis=1)
    k = np.argsort(-A)[:2500]
    C = W[T[k]].mean(1)
    rho = max(1.2, 0.8 * deep)
    G = np.concatenate([np.exp(-((W[i:i + 500, None] - C[None]) ** 2).sum(2) / (2 * rho * rho)) for i in range(0, m, 500)])      # raeumlich mitteln
    N = unit(G @ a[k])
    G *= A[k]
    G /= np.maximum(G.sum(1, keepdims=True), 1e-12)
    r = Inlay()
    r.d, r.flat, r.tol, r.tight = unit(a.sum(0)[None])[0] if way is None else way, False, tol, False
    D = N if way is None else np.tile(way, (m, 1))
    full = deep if way is None else deep * np.clip((N @ way - SIDE[0]) / (SIDE[1] - SIDE[0]), 0.0, 1.0)
    foot = np.ones(m, bool) if way is None else full > 0.5 * deep

    e = np.roll(P, -1, 0) - P                                     # in der Flaeche nach innen, ueber ein Stueck Rand gemittelt
    s = np.cross(0.5 * (N[:n] + np.roll(N[:n], -1, 0)), e)
    q = np.r_[0.0, np.cumsum(np.linalg.norm(e, axis=1))]
    g = np.linspace(0, q[-1], max(16, int(q[-1] / 0.05)), endpoint=False)
    s = np.stack([ndi.gaussian_filter1d((s / np.maximum(np.linalg.norm(e, axis=1), 1e-12)[:, None])[np.clip(np.searchsorted(q, g, 'right') - 1, 0, n - 1), k], 0.3 / (q[-1] / len(g)), mode='wrap') for k in range(3)], 1)
    s = tol * unit(s[np.minimum((q[:n] / q[-1] * len(g)).astype(int), len(g) - 1)])
    w = 5.0 * max(tol, 1e-6)
    tree = cKDTree(P)

    def drawn(X):
        dist, at = tree.query(X, distance_upper_bound=w)
        k = np.isfinite(dist)
        X = X.copy()
        X[k] += s[at[k]] * (1.0 - dist[k] / w)[:, None]
        return X, k
    U, _k = drawn(W)
    S, near = drawn(V[si])
    r.move = si[near], S[near]

    room = _free(phi, solid, W, D, deep + 0.15, WALL)
    E = np.concatenate([E, np.stack([np.full(m, m), np.arange(m)], 1)])
    ln = np.linalg.norm(W[E[:-m, 0]] - W[E[:-m, 1]], axis=1)

    def even(t, steep=1.0):                                       # die Tiefe aendert sich nie steiler als 1 : 1, sonst wird der Rand zur Saege
        q = sp.csr_matrix((np.r_[steep * ln, t + 1e-9], (E[:, 0], E[:, 1])), shape=(m + 1, m + 1))
        return np.minimum(t, sp.csgraph.dijkstra(q.maximum(q.T), directed=False, indices=m)[:m])
    t = None
    if way is not None and foot.any() and A[(a @ way < 0.0) & foot[T].any(1)].sum() < 0.02 * A.sum():      # von vorn gesehen faltet sich nichts
        t = _level(W @ way - _lie(W, way, foot), lambda most: _free(phi, solid, W, D, most, WALL), full, foot, even, deep)
    r.flat = t is not None
    if t is None:
        t = even(np.minimum(G @ np.clip(room, 0.4, deep)[T[k]].mean(1), full))
        for _ in range(12):                                       # enge Woelbung: dort duenner, bevor sich der Boden faltet
            b = (cross(W - t[:, None] * D - FLOOR * N) * a).sum(1) < 0.15 * (a * a).sum(1)
            b |= (cross(U - t[:, None] * D) * a).sum(1) < 0.1 * (a * a).sum(1)
            if not b.any():
                break
            t[np.unique(T[b])] *= 0.75
            t = even(np.minimum(t, 0.5 * t + 0.5 * (M @ t)))
    r.deep, r.least = float(np.median(t[foot])) if foot.mean() > 0.2 else 0.0, float(t.min())
    r.rough = float(np.mean(t[foot] < 0.35 * r.deep)) if foot.any() else 1.0      # Anteil der Stellen, an denen er duenn bleiben muss
    k0 = np.arange(n)
    k1 = np.r_[k0[1:], 0]
    B = np.concatenate([np.stack([k0, k1, n + k1], 1), np.stack([k0, n + k1, n + k0], 1), n + T])
    gap = FLOOR * N
    if r.flat:                                                    # unter dem Fuss gerade nach unten, an Schraegen so viel mehr, wie das Spiel zur Seite ausmacht
        h, (i, j) = W @ way, E[:-m].T
        s = np.abs((h - t)[i] - (h - t)[j]) / np.sqrt(np.maximum(ln ** 2 - (h[i] - h[j]) ** 2, 0.0025))
        s = np.maximum(np.bincount(i, weights=s > 1.0, minlength=m), np.bincount(j, weights=s > 1.0, minlength=m)) > 0
        q = np.clip(t / 0.3, 0.0, 1.0)[:, None]
        gap = (FLOOR + 3.0 * tol * q * s[:, None]) * unit((1.0 - q) * N + q * way)
    r.part = U - t[:, None] * D, B[:, ::-1]
    r.body = W - t[:, None] * D - gap, B
    return r


def _lie(W, way, foot):
    """Hoehe der Ebene, auf der das Detail liegt (bis 14 Grad schief zur Steckrichtung), an jedem Punkt W: Parallel dazu ist ueberall gleich viel Platz"""
    u, v = cut.frame(way)[:2]
    X, h = np.stack([W @ u, W @ v, np.ones(len(W))], 1), W @ way
    X[:, :2] -= X[foot, :2].mean(0)
    k = foot & (h <= np.quantile(h[foot], 0.6))
    for _ in range(5):
        c = np.linalg.lstsq(X[k], h[k], rcond=None)[0]
        q = np.abs(X @ c - h)
        k = foot & (q < max(0.3, 1.5 * float(np.median(q[k]))))
    return X[:, :2] @ c[:2] if np.hypot(c[0], c[1]) < 0.25 else np.zeros(len(W))


def _level(h, room, full, foot, even, deep):
    """Ebener Boden fuer shell(), damit das Teil darauf stehend gedruckt werden kann: Tiefe je Punkt (h = Hoehe der Flaeche in Steckrichtung) oder None,
    wenn er zu tief reichte. Wo dahinter kein Platz ist (duenne Spitzen), laeuft er nach oben aus"""
    top = float(np.quantile(h[foot], 0.02))
    if float(np.median(h[foot])) - top > 1.5 * deep:             # auf einer Rundung reichte er in der Mitte viel zu tief
        return None
    room = room(min(float(h[foot].max()) - top + deep + 0.15, 3.0 * block(deep)))
    high = h - np.where(full > 0.0, np.where(room < 0.4, 0.0, room), 0.0)
    fit, c = float(np.quantile(high[foot], 0.9)), float(high.max())      # bis hier ist fast ueberall Platz
    for part in (1.0, 0.7, 0.45):
        low = max(top - part * deep, min(fit, top - 0.45 * deep))
        t = np.maximum(h - np.maximum(low, c - even(c - high, 3.0)), 0.0)      # Schraegen so steil, dass sie ohne Stuetzen gelingen
        good = t > 0.6 * part * deep
        if float(np.median(t[foot])) <= 1.5 * deep and good[foot].mean() > 0.85:
            return t
    return None


def _tri(polys):
    """Dreiecke in einem ebenen Umriss mit Loechern; laufen wie die Schleifen"""
    import manifold3d as mf
    return np.asarray(mf.triangulate([np.asarray(q, float) for q in polys], allow_convex=False), np.int64)


def _inside(polys, X):
    """Liegen die Punkte X (n, 2) im Umriss? (gerade/ungerade)"""
    on = np.zeros(len(X), bool)
    y = X[:, 1]
    o = np.argsort(y)
    ys = y[o]
    for q in polys:
        a, b = q, np.roll(q, -1, 0)
        lo, hi = np.minimum(a[:, 1], b[:, 1]), np.maximum(a[:, 1], b[:, 1])
        i0, i1 = np.searchsorted(ys, lo), np.searchsorted(ys, hi)
        for k in np.flatnonzero(i1 > i0):
            j = o[i0[k]:i1[k]]
            x = a[k, 0] + (y[j] - a[k, 1]) * (b[k, 0] - a[k, 0]) / (b[k, 1] - a[k, 1])
            on[j] ^= X[j, 0] < x
    return on
