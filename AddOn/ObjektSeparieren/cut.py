# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - der Schnitt: Das Netz wird entlang der Naht geteilt. Ueber die Naht spannt sich eine glatte Flaeche (wie eine
Seifenhaut), die beide Teile gemeinsam haben - so liegen sie nahtlos aneinander. In ihrer Mitte sitzt ein ebenes Feld fuer den Verbinder:
Zapfen am Glied, Loch im Koerper (Vorgabe des Nutzers). Alles wird direkt ins Netz gebaut, ohne Boolesche Rechnung; beide Teile sind von
selbst geschlossen. Richtung und Groesse des Zapfens kommen aus dem Wuerfelgitter: das Teil muss sich gerade herausziehen lassen, und rund
um das Loch bleibt genug Wand."""
import numpy as np
from scipy import ndimage as ndi
from scipy import sparse as sp
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

from hc import bigmesh

from . import net, voxel

K = 72                        # Punkte im Umriss des Verbinders
END = 0.6                     # Luft am Lochboden (mm), auch fuer Kleber
MOUTH = 0.4                   # Fase am Locheingang (mm)
LAND = 0.35                   # ebener Rand um das Loch (mm)
FINE = 0.3                    # Dreiecke der Schnittflaeche am Rand (mm)
EDGE = 0.4                    # so schmal liegt der Rand auf, dahinter ist ueberall Luft (mm)
GOOD_WALL, SAFE_WALL = 1.0, 2.0       # Wand rund um den Verbinder: geht noch / druckt sicher (Vorgaben des Nutzers fuer den Groessenvorschlag)
GOOD_PIN, SAFE_PIN = 1.1, 1.3         # halbe Dicke, ab der ein gedruckter Zapfen haelt (mm)
TRY = ((SAFE_WALL, SAFE_PIN), (1.5, SAFE_PIN), (1.2, SAFE_PIN), (GOOD_WALL, GOOD_PIN), (0.8, 1.2))      # Wand, Zapfen: der Reihe nach
GROW_MAX = 4.0                # mehr als das Vierfache wird nicht vorgeschlagen (ausser bei kleinen Figuren: bis rund 300 mm)


class CutError(ValueError):
    pass


# ---------------------------------------------------------------------------- Netz teilen
def split(V, F, psi, src=None):
    """Netz entlang psi = 0 teilen. -> (V, F, psi, Herkunft je Dreieck, neue Ecken als (a, b, t), Schleifen). Schleifen laufen so, wie
    die Dreiecke der positiven Seite sie durchlaufen."""
    s = psi > 0
    n = bigmesh.tri_count(F, s)
    mix = np.flatnonzero((n == 1) | (n == 2))
    src = np.arange(len(F)) if src is None else src
    if not len(mix):
        return V, F, psi, src, (np.zeros(0, int),) * 2 + (np.zeros(0),), []
    G = F[mix]
    g = s[G]
    lone = np.where(n[mix] == 1, np.argmax(g, 1), np.argmax(~g, 1))        # Ecke, die allein auf ihrer Seite liegt
    r = np.arange(len(mix))
    i, j, k = G[r, lone], G[r, (lone + 1) % 3], G[r, (lone + 2) % 3]
    nv = len(V)
    e = np.concatenate([np.stack([i, j], 1), np.stack([i, k], 1)])
    lo, hi = e.min(1).astype(np.int64), e.max(1).astype(np.int64)
    u, inv = np.unique(lo * nv + hi, return_inverse=True)
    a, b = u // nv, u % nv
    t = np.clip(psi[a] / (psi[a] - psi[b]), 0.02, 0.98)
    P = V[a] + (V[b] - V[a]) * t[:, None]
    pij, pik = inv[:len(mix)] + nv, inv[len(mix):] + nv
    V2 = np.concatenate([V, P])
    d1 = np.linalg.norm(V2[pij] - V[k], axis=1) <= np.linalg.norm(V2[pik] - V[j], axis=1)
    q1 = np.where(d1[:, None], np.stack([pij, j, k], 1), np.stack([pij, j, pik], 1))
    q2 = np.where(d1[:, None], np.stack([pij, k, pik], 1), np.stack([j, k, pik], 1))
    keep = np.ones(len(F), bool)
    keep[mix] = False
    F2 = np.concatenate([F[keep], np.stack([i, pij, pik], 1), q1, q2])
    s2 = np.concatenate([src[keep], src[mix], src[mix], src[mix]])
    up = s[i]
    st, en = np.where(up, pij, pik), np.where(up, pik, pij)
    loops = _rings(st, en)
    loops.sort(key=lambda q: -_length(V2[q]))
    return V2, F2, np.concatenate([psi, np.zeros(len(P))]), s2, (a, b, t), loops


def _rings(st, en):
    """Kanten von st nach en zu geschlossenen Umlaeufen verbinden. Wo sich die Haut selbst beruehrt (gleiche Ecken), gehen mehrere durch denselben
    Punkt; ein Dreieck, das zum Strich zusammengefallen ist, gibt keine Kante"""
    k = st != en
    nxt = {}
    for a, b in zip(st[k].tolist(), en[k].tolist()):
        nxt.setdefault(a, []).append(b)
    loops = []
    while nxt:
        c0, q = nxt.popitem()
        c, lp = q.pop(), [c0]
        if q:
            nxt[c0] = q
        while c != c0:
            lp.append(c)
            q = nxt.get(c)
            if q is None:
                raise CutError('Die Naht ist nicht geschlossen.')
            n = q.pop()
            if not q:
                del nxt[c]
            c = n
        loops.append(np.array(lp))
    return loops


def _length(P):
    return float(np.linalg.norm(P - np.roll(P, -1, 0), axis=1).sum())


def area_vector(P):
    Q = P - P.mean(0)
    return 0.5 * np.cross(Q, np.roll(Q, -1, 0)).sum(0)


# ---------------------------------------------------------------------------- Seifenhaut
def _strip(ia, ta, ib, tb):
    """Band zwischen zwei Ringen (Nummern und Umlauf 0..1). Die Kante des ersten Rings laeuft in Umlaufrichtung."""
    na, nb = len(ia), len(ib)
    ma = np.r_[(ta[1:] + ta[:-1]) / 2, (ta[-1] + ta[0] + 1) / 2]
    mb = np.r_[(tb[1:] + tb[:-1]) / 2, (tb[-1] + tb[0] + 1) / 2]
    o = np.argsort(np.r_[ma, mb], kind='stable')
    A = o < na
    ca, cb = np.cumsum(A), np.cumsum(~A)
    x = np.where(A, ca - 1, ca)
    y = np.where(A, cb, cb - 1)
    return np.where(A[:, None], np.stack([ia[x % na], ia[(x + 1) % na], ib[y % nb]], 1), np.stack([ia[x % na], ib[(y + 1) % nb], ib[y % nb]], 1))


def _around(P):
    d = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
    c = np.r_[0.0, np.cumsum(d)]
    return c[:-1] / max(c[-1], 1e-30), float(c[-1])


def _at(P, t, x):
    x = np.mod(x, 1.0)
    return np.stack([np.interp(x, np.r_[t, 1.0], np.r_[P[:, j], P[0, j]]) for j in range(3)], 1)


def film(loop, pad=None, phi=None, sh=None, way=None):
    """Glatte Flaeche in der Schleife loop (n, 3), auf Wunsch mit dem ebenen Vieleck pad (k, 3) als Loch in der Mitte.
    -> (neue Punkte, Dreiecke); Nummern: 0..n-1 Schleife, dann pad (falls da), dann neue Punkte. Die Schleife wird vorwaerts durchlaufen.
    sh = Trennflaeche als Hoehenfeld (sheet.Sheet): dann liegt die Flaeche genau darauf; way: Hoehenfeld in dieser Richtung oder None"""
    if sh is not None:
        r = _sheet(loop, pad, sh)
        sh.ok = r is not None
        if sh.ok:
            return r
    r = _sheet(loop, pad, None, way)
    if r is None and way is not None:
        return None
    if r is None:
        r = _disc(loop, pad)
    X, F = r
    return _inside(loop if pad is None else np.concatenate([loop, pad]), X, F, phi), F


def spans(loop, sh):
    """Laesst sich die Schleife auf der Trennflaeche sh vernetzen?"""
    import shapely
    A = sh.flat(loop)[0]
    g = shapely.Polygon(A)
    return g.is_valid or shapely.Polygon(net.untangle(A)).is_valid


def _sheet(loop, pad, sh=None, way=None):
    """Von vorn gesehen ohne Ueberschneidung: Hoehenfeld ueber einer Ebene - kann sich nicht falten. Sonst None"""
    d = area_vector(loop)
    ln = np.linalg.norm(d)
    if ln < 1e-9:
        return None
    if sh is None:
        d = d / ln if way is None else way if d @ way > 0 else -way
        u, v = frame(d)
        o = loop.mean(0)
    else:
        o, u, v = sh.o, sh.u, sh.v if d @ sh.d > 0 else -sh.v
        d = sh.d
    n = len(loop)
    fix = loop if pad is None else np.concatenate([loop, pad])
    A = np.stack([(fix - o) @ u, (fix - o) @ v], 1)
    ring = [np.stack([np.arange(n), np.roll(np.arange(n), -1)], 1)]
    if pad is not None:
        k = len(pad)
        ring.append(np.stack([np.roll(np.arange(k), -1), np.arange(k)], 1) + n)      # Loch laeuft andersherum
    E = np.concatenate(ring)
    try:
        import shapely
        g = shapely.Polygon(A[:n], [A[n:]] if pad is not None else None)
        if not g.is_valid:
            q = net.untangle(A[:n], None if pad is None else A[n:])      # nur zum Vernetzen, der Rand selbst bleibt
            if sh is not None or np.linalg.norm(q - A[:n], axis=1).max() < (0.02 if way is None else 0.08) * np.sqrt(ln):      # ohne Trennflaeche nur, was winzig ist
                A[:n] = q
                g = shapely.Polygon(A[:n], [A[n:]] if pad is not None else None)
        if not g.is_valid or g.area <= 0:
            return None
        shapely.prepare(g)
    except Exception:   # noqa
        return None
    size = np.sqrt(g.area)
    if sh is not None:
        el = np.zeros(len(A))
        for q in (0, 1):
            np.maximum.at(el, E[:, q], np.linalg.norm(A[E[:, 0]] - A[E[:, 1]], axis=1))
        r = net.fill(A, g, lambda P, d, i: np.maximum(np.minimum(FINE + 0.5 * d, max(size / 14.0, FINE)), el[i]))
        if r is None or not _borders(r[1], E, len(r[0])):
            return None
        B, F = r
        m = len(A)
        z = (fix - o) @ d
        if len(B) == m:
            return np.zeros((0, 3)), F
        q = np.stack([B[:, 0], B[:, 1] * (1.0 if v @ sh.v > 0 else -1.0)], 1)
        r = np.zeros(len(B))                                      # die winzigen Abweichungen der Naht laufen nach innen aus
        r[:m] = z - sh.at(q[:m])
        r[m:] = _solve(_cot(F, np.concatenate([B, np.zeros((len(B), 1))], 1)[F], len(B)), r[:, None], m)[:, 0]
        return o + B[m:, :1] * u + B[m:, 1:] * v + (sh.at(q[m:]) + r[m:])[:, None] * d, F
    tree = cKDTree(A)
    s = float(np.linalg.norm(A[E[:, 0]] - A[E[:, 1]], axis=1).mean())
    smax = max(size / 14.0, s)
    lo, hi = A.min(0), A.max(0)
    pts, D = [], 0.0
    s = max(s, size / 260.0)
    while True:                                                   # innen immer weiter auseinander
        nx, ny = int((hi[0] - lo[0]) / s) + 2, int((hi[1] - lo[1]) / (0.866 * s)) + 2
        gx, gy = np.meshgrid(np.arange(nx), np.arange(ny))
        q = np.stack([(gx + 0.5 * (gy % 2)).ravel() * s + lo[0], gy.ravel() * 0.866 * s + lo[1]], 1)
        last = s >= smax
        a, b = D + 0.85 * s, np.inf if last else D + 1.75 * s
        r = tree.query(q, distance_upper_bound=b * 1.001 if np.isfinite(b) else np.inf)[0]
        q = q[(r >= a) & (r < b)] if not last else q[r >= a]
        if len(q):
            pts.append(q[shapely.contains_xy(g, q[:, 0], q[:, 1])])
        if last:
            break
        D += 0.9 * s
        s = min(1.45 * s, smax)
    B = np.concatenate([A] + pts)
    F = _bound(B, E, g)
    if F is None:                                # schmale Stellen: von den Randpunkten aus verfeinern, sonst kommt innen das Spiel nicht an
        el = np.zeros(len(A))
        for q in (0, 1):
            np.maximum.at(el, E[:, q], np.linalg.norm(A[E[:, 0]] - A[E[:, 1]], axis=1))
        r = net.fill(A, g, lambda P, d, i: np.maximum(np.minimum(FINE + 0.5 * d, max(size / 14.0, FINE)), el[i]))
        if r is not None and _borders(r[1], E, len(r[0])):
            B, F = r
    if F is None:                                # klappt auch das nicht: nur die Randpunkte verbinden
        B = A
        try:
            t = shapely.constrained_delaunay_triangles(g)
            T = np.array([np.asarray(q.exterior.coords)[:3] for q in t.geoms])
            dist, i = tree.query(T.reshape(-1, 2))
            F = i.reshape(-1, 3)
            F = np.where((_turn(B, F) < 0)[:, None], F[:, ::-1], F)
        except Exception:   # noqa
            return None
        if dist.max() > 1e-6 * size or not _borders(F, E, len(B)):
            return None
    z = np.zeros(len(B))
    m = len(A)
    z[:m] = (fix - o) @ d
    if len(B) > m:
        Q = np.concatenate([B, np.zeros((len(B), 1))], 1)
        for it in range(4):                                       # zuerst gespannt wie ein Tuch, dann zur kleinsten Flaeche
            z[m:] = _solve(_cot(F, Q[F], len(B)), z[:, None], m)[:, 0]
            Q[:, 2] = z
    X = o + B[m:, :1] * u + B[m:, 1:] * v + z[m:, None] * d
    return X, F


def _turn(B, F):
    a, b, c = B[F[:, 0]], B[F[:, 1]], B[F[:, 2]]
    return (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])


def _bound(B, E, g):
    """Punkte B vernetzen, sodass alle Randkanten E vorkommen: fehlende Kanten werden voruebergehend geteilt, die Teilpunkte danach wieder
    in das Kantenende geschoben. -> Dreiecke oder None"""
    import shapely
    from scipy.spatial import Delaunay
    n = len(B)
    P, S = B, E.copy()                                            # S: Teilkanten
    own, edge = np.arange(len(E)), np.zeros(0, int)               # Kante je Teilkante und je Teilpunkt
    for _ in range(9):
        T = Delaunay(P).simplices
        e = np.sort(np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]]), 1).astype(np.int64)
        q = np.sort(S, 1).astype(np.int64)
        miss = ~np.isin(q[:, 0] * len(P) + q[:, 1], e[:, 0] * len(P) + e[:, 1])
        if not miss.any():
            break
        a, b = S[miss, 0], S[miss, 1]
        m = np.arange(len(a)) + len(P)
        P = np.concatenate([P, (P[a] + P[b]) / 2])
        edge = np.concatenate([edge, own[miss]])
        S = np.concatenate([S[~miss], np.stack([a, m], 1), np.stack([m, b], 1)])
        own = np.concatenate([own[~miss], own[miss], own[miss]])
    else:
        return None
    c = P[T].mean(1)
    T = T[shapely.contains_xy(g, c[:, 0], c[:, 1])]
    T = np.where((_turn(P, T) < 0)[:, None], T[:, ::-1], T)
    end = np.zeros(len(E), int)                                   # die Teilpunkte einer Kante wandern an ihren Anfang (0) oder ihr Ende (1)
    best = None
    for k in range(6):
        home = np.concatenate([np.arange(n), E[edge, end[edge]]]).astype(int)
        F = home[T]
        ok = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 2] != F[:, 0])
        F = F[ok]
        w = _turn(B, F)
        bad = w < -1e-9 * g.area
        s = float(-w[bad].sum()) / g.area
        if (best is None or s < best[0]) and _borders(F, E, n):
            best = (s, F)
        if not bad.any():
            break
        v = T[ok][bad].ravel()
        q = np.unique(edge[v[v >= n] - n])
        end[q] = 1 - end[q] if k % 2 == 0 else (np.arange(len(q)) + k) % 2
    return best[1] if best is not None and best[0] < 2e-3 else None


def _borders(F, E, n):
    """Sind genau die Kanten E der Rand von F (jede innere Kante zweimal)?"""
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]).astype(np.int64)
    k, r = e[:, 0] * n + e[:, 1], e[:, 1] * n + e[:, 0]
    if len(np.unique(k)) != len(k):
        return False
    b = np.sort(k[~np.isin(k, r)])
    return np.array_equal(b, np.sort(E[:, 0].astype(np.int64) * n + E[:, 1]))


def _disc(loop, pad=None):
    """Beliebige Schleife: Ringe von aussen nach innen, wie eine Seifenhaut gespannt"""
    n = len(loop)
    t0, ln = _around(loop)
    R = ln / (2 * np.pi)
    if pad is not None:
        k = len(pad)
        tp = np.arange(k) / k
        sh = np.arange(0, 1, 1.0 / 180)                           # Drehung des Feldes passend zur Schleife
        err = [((_at(loop, t0, tp + s) - pad) ** 2).sum() for s in sh]
        ph = float(sh[int(np.argmin(err))])
        r0 = min(_around(pad)[1] / (2 * np.pi), 0.8 * R)
        ce = pad.mean(0)
    else:
        k, r0, ph, ce = 0, 0.0, 0.0, loop.mean(0)
    s, r, cnt, rad = ln / n, R, [], []
    smax = max(R / 9.0, s)
    while True:
        s = min(s * 1.35, smax)
        r -= 0.87 * s
        if r <= r0 + 0.5 * s or r < 0.6 * s:
            break
        cnt.append(max(6, int(round(2 * np.pi * r / s))))
        rad.append(r)
    idx, tt, par = [np.arange(n)], [t0], [np.stack([R * np.cos(2 * np.pi * t0), R * np.sin(2 * np.pi * t0)], 1)]
    if k:
        a = tp + ph
        o = np.argsort(np.mod(a, 1.0))
        pi, pt = np.arange(k)[o] + n, np.mod(a, 1.0)[o]
        pp = np.stack([r0 * np.cos(2 * np.pi * a), r0 * np.sin(2 * np.pi * a)], 1)
        par.append(pp)
    c = n + k
    Fs, last = [], 0
    for q, r in zip(cnt, rad):
        t = (np.arange(q) + 0.5 * (last % 2)) / q
        idx.append(np.arange(q) + c)
        tt.append(t)
        par.append(np.stack([r * np.cos(2 * np.pi * t), r * np.sin(2 * np.pi * t)], 1))
        c += q
        last += 1
    for i in range(len(idx) - 1):
        Fs.append(_strip(idx[i], tt[i], idx[i + 1], tt[i + 1]))
    if k:
        Fs.append(_strip(idx[-1], tt[-1], pi, pt))
    else:
        par.append(np.zeros((1, 2)))
        z = idx[-1]
        Fs.append(np.stack([z, np.roll(z, -1), np.full(len(z), c)], 1))
        c += 1
    Fs = np.concatenate(Fs)
    par = np.concatenate(par)
    X = np.zeros((c, 3))
    X[:n] = loop
    if k:
        X[n:n + k] = pad
    fix = n + k
    if c > fix:
        A = par[Fs]
        W = _cot(Fs, np.concatenate([A, np.zeros(A.shape[:2] + (1,))], 2), c)
        X[fix:] = _solve(W, X, fix)
        for _ in range(3):                                        # in Richtung kleinster Flaeche nachspannen
            X[fix:] = _solve(_cot(Fs, X[Fs], c), X, fix)
    return X[fix:], Fs


def _inside(fixed, Y, F, phi):
    """Haut, die aus dem Koerper herausragt, nach innen schieben. phi = (Tiefe, Ursprung, Wuerfel)"""
    if phi is None or not len(Y):
        return Y
    n, h = len(fixed), phi[2]
    X = np.concatenate([fixed, Y])
    for _ in range(6):
        d = _phi(phi, X[n:])
        out = np.flatnonzero(d < 0.0)
        if not len(out):
            break
        q = X[n + out]
        g = np.stack([_phi(phi, q + e) - _phi(phi, q - e) for e in np.eye(3) * h], 1)
        g /= np.maximum(np.linalg.norm(g, axis=1, keepdims=True), 1e-9)
        X[n + out] = q + g * np.minimum(0.6 * h - d[out], 1.5 * h)[:, None]
        W = _cot(F, X[F], len(X))
        s = np.asarray(W.sum(1)).ravel()
        Z = (W @ X) / np.maximum(s, 1e-12)[:, None]
        X[n:] = 0.5 * X[n:] + 0.5 * Z[n:]
    return X[n:]


def _phi(phi, X):
    P, o, h = phi
    return ndi.map_coordinates(P, np.moveaxis((X - o) / h, -1, 0), order=1, mode='constant', cval=-9.0)


def _cot(F, A, n):
    I, J, Wt = [], [], []
    for i in range(3):
        a, b, c = A[:, i], A[:, (i + 1) % 3], A[:, (i + 2) % 3]
        u, v = b - a, c - a
        w = np.einsum('ij,ij->i', u, v) / np.maximum(np.linalg.norm(np.cross(u, v), axis=1), 1e-12)
        I.append(F[:, (i + 1) % 3])
        J.append(F[:, (i + 2) % 3])
        Wt.append(np.clip(w, 0.05, 20.0))
    I, J, Wt = np.concatenate(I), np.concatenate(J), np.concatenate(Wt)
    return sp.coo_matrix((np.r_[Wt, Wt], (np.r_[I, J], np.r_[J, I])), shape=(n, n)).tocsr()


def _solve(W, X, fix):
    d = np.asarray(W.sum(1)).ravel()
    L = (sp.diags(d) - W).tocsr()[fix:]
    return sla.splu(L[:, fix:].tocsc(), permc_spec='MMD_AT_PLUS_A').solve(-(L[:, :fix] @ X[:fix]))


# ---------------------------------------------------------------------------- Verbinder
def outline(shape, a, k=K):
    """Umriss (k, 2) mit Normalen; a = halbe Breite. Ein Versatz um d ist p + d * n."""
    if shape == 'round':
        w = 2 * np.pi * np.arange(k) / k
        n = np.stack([np.cos(w), np.sin(w)], 1)
        return a * n, n
    m = 6 if shape == 'hex' else 4                                # Sechskant oder Vierkant mit runden Ecken
    r = 0.30 * a
    q = k // m
    s = q * 7 // 18 if m == 4 else q // 2                         # so viele davon auf der geraden Seite: sonst haengen dort Splitterdreiecke
    R = (a - r) / np.cos(np.pi / m)
    P, N = [], []
    for c in range(m):
        w0 = 2 * np.pi * c / m + np.pi / m
        w = w0 + np.linspace(-np.pi / m, np.pi / m, q - s)
        n = np.stack([np.cos(w), np.sin(w)], 1)
        P.append(R * np.array([np.cos(w0), np.sin(w0)]) + r * n)
        w1 = w0 + 2 * np.pi / m
        e = R * np.array([np.cos(w1), np.sin(w1)]) + r * n[-1]
        P.append(P[-1][-1] + (e - P[-1][-1]) * (np.arange(1, s + 1) / (s + 1.0))[:, None])
        N += [n, np.repeat(n[-1:], s, 0)]
    return np.concatenate(P), np.concatenate(N)


def reach(shape):
    """Abstand der Ecke zur Mitte im Verhaeltnis zur halben Breite"""
    p, _n = outline(shape, 1.0)
    return float(np.linalg.norm(p, axis=1).max())


def frame(d, hint=None):
    """Zwei Achsen quer zu d, die erste moeglichst entlang hint"""
    d = d / np.linalg.norm(d)
    h = np.array([0.0, 0.0, 1.0]) if hint is None else np.asarray(hint, float)
    u = h - d * (h @ d)
    if np.linalg.norm(u) < 1e-3 * max(np.linalg.norm(h), 1e-9):
        h = np.eye(3)[int(np.argmin(np.abs(d)))]
        u = h - d * (h @ d)
    u /= np.linalg.norm(u)
    return u, np.cross(d, u)


class Plug:
    """Sitz des Verbinders: Mitte auf der Schnittflaeche, Achse d (vom Koerper ins Teil), Umriss"""

    def __init__(self, c, d, u, a, depth, shape='square', kind='part', tol=0.2, wall=0.0, clash=0.0):
        self.c, self.d, self.u = np.asarray(c, float), np.asarray(d, float), np.asarray(u, float)
        self.a, self.depth, self.shape, self.kind, self.tol = float(a), float(depth), shape, kind, float(tol)
        self.wall, self.clash = wall, clash
        self.need = self.safe = 1.0                               # ab dieser Vergroesserung (1.45 = 145 %) bleiben 1 mm / 2 mm Wand; 0 = nie
        self.tight = False                                        # weniger als 1 mm oder anderer Verbinder als gewuenscht

    def ring(self, off, h):
        """Umrissring: Versatz off nach aussen, Hoehe h entlang d"""
        p, n = outline(self.shape, self.a)
        q = p + off * n
        v = np.cross(self.d, self.u)
        return self.c + q[:, :1] * self.u + q[:, 1:] * v + h * self.d

    def on(self, off, sh, h=0.0):
        """Umrissring auf der Trennflaeche sh (ohne: in der Ebene durch die Mitte)"""
        q = self.ring(off, h)
        if sh is None:
            return q
        A, z = sh.flat(q)
        return q + (sh.at(A) - z + h)[:, None] * sh.d

    def pad(self, sh=None):
        return self.on(self.tol + MOUTH + LAND, sh)

    def lies(self, sh, tight=False):
        """Ist der Verbinder lang genug, um der Trennflaeche zu folgen? Sonst braucht er ein ebenes Feld. tight: geht es gerade noch, ohne dass
        Zapfen oder Lochboden aus der Flaeche herausschauen?"""
        q = ((self.on(self.tol + MOUTH, sh) if tight else self.pad(sh)) - self.c) @ self.d
        return np.abs(q).max() < (0.9 if tight else 0.6) * self.depth

    def rings(self, hole, side, sh=None):
        """Ringe vom Feldrand nach innen. side = -1: in den Koerper hinein, +1: ins Teil hinein; hole: Loch, sonst Zapfen in diese Richtung"""
        t, L = self.tol, self.depth
        if hole:
            m = min(MOUTH, 0.3 * L)
            return [self.on(t + m, sh), self.on(t, sh, side * m), self.ring(t, side * (L + END))]
        c = min(0.8, 0.3 * self.a, 0.3 * L)
        return [self.on(0.0, sh), self.ring(0.0, side * (L - c)), self.ring(-c, side * L)]


def _fan(i0, k):
    return np.stack([np.full(k - 2, i0), i0 + np.arange(1, k - 1), i0 + np.arange(2, k)], 1)


def _tower(first, rings, base):
    """Ringe gleicher Punktzahl verbinden und oben schliessen. first = Nummern des Feldrands, base = Nummer des ersten neuen Punkts"""
    k = len(first)
    P, F, prev = np.concatenate(rings), [], first
    for j in range(len(rings)):
        cur = base + j * k + np.arange(k)
        a, b = prev, np.roll(prev, -1)
        c, d = cur, np.roll(cur, -1)
        F += [np.stack([a, b, d], 1), np.stack([a, d, c], 1)]
        prev = cur
    F.append(_fan(prev[0], k))
    return P, np.concatenate(F)


def _sunk(loop, X, F, gap):
    """Schnittflaeche des Koerpers innen um gap tiefer legen: nur der Rand liegt auf, innen ist Platz fuer Kleber und Druckfehler"""
    if gap <= 0:
        return X
    P = np.concatenate([loop, X])
    A = P[F]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    N = np.stack([np.bincount(F.ravel(), weights=np.repeat(n[:, i], 3), minlength=len(P)) for i in range(3)], 1)
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12)
    d = cKDTree(loop).query(X)[0]
    return X - (gap * np.minimum(1.0, d / EDGE))[:, None] * N[len(loop):]


def rim(V, F, loop, X, T=None, ab=None):
    """Kantenwinkel am Rand: wie viel Material (Grad) hat jedes Teil zwischen Haut und Schnittflaeche (X, T)? V, F = Haut beider Teile.
    Ohne T: X = Richtung der Schnittflaeche nach innen je Randkante. ab = mittlere Hautrichtungen (sheet.sides): grobe Netze treffen die
    Falte nur ungefaehr, das erste Dreieck allein sagt dort nichts.
    -> (Winkel Teil, Winkel Koerper, Laenge) je Randkante; unter 0: die Schnittflaeche liegt dort ausserhalb des Koerpers"""
    n = len(loop)
    ix = np.full(len(V), -1, np.int64)
    ix[loop] = np.arange(n)
    f = ix[F]
    f, G = f[(f >= 0).sum(1) >= 2], F[(f >= 0).sum(1) >= 2]
    P = V[loop]
    e = np.roll(P, -1, 0) - P
    ln = np.linalg.norm(e, axis=1)
    e = e / np.maximum(ln, 1e-12)[:, None]
    Y, W, Z = np.zeros((n, 3)), np.zeros((n, 3)), np.zeros((n, 3))
    for i in range(3):
        a, b, c = f[:, i], f[:, (i + 1) % 3], V[G[:, (i + 2) % 3]]
        k = (a >= 0) & (b == (a + 1) % n)
        Y[a[k]] = c[k] - P[a[k]]
        k = (b >= 0) & (a == (b + 1) % n) & (a >= 0)
        W[b[k]] = c[k] - P[b[k]]
        if T is None:
            Z = X
            continue
        a, b = T[:, i], T[:, (i + 1) % 3]
        k = (a < n) & (b == (a + 1) % n)
        Z[a[k]] = np.concatenate([P, X])[T[k, (i + 2) % 3]] - P[a[k]]
    if ab is not None:
        Y, W = np.cross(ab[2], e), np.cross(e, ab[3])
    m = max(1.0, 0.4 / max(float(ln.mean()), 1e-9))               # einzelne Dreiecke sind unruhig: ueber einen halben Millimeter mitteln
    out = []
    for q in (Y, W, Z):
        q = q - (q * e).sum(1)[:, None] * e
        q = ndi.gaussian_filter1d(q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12), m, axis=0, mode='wrap')
        out.append(q - (q * e).sum(1)[:, None] * e)
    y, w, z = out
    u = -np.cross(e, y)
    ang = lambda q: np.degrees(np.arctan2((q * u).sum(1), (q * y).sum(1))) % 360.0  # noqa: E731
    al, th = ang(z), ang(w)
    al = np.where(al > (th + 360.0) / 2, al - 360.0, al)
    return al, th - al, ln


def caps(loop, plug, gap=0.0, phi=None, sh=None):
    """Schnittflaeche fuer beide Seiten. -> dict(part=(Punkte, Dreiecke), body=(Punkte, Dreiecke), pin=(Punkte, Dreiecke) oder None).
    Nummern 0..n-1 sind die Schleife, danach neue Punkte. body laeuft die Schleife vorwaerts, part rueckwaerts."""
    n = len(loop)
    if plug is None or plug.kind == 'none':
        X, F = film(loop, None, phi, sh)
        return dict(part=(X, F[:, ::-1]), body=(_sunk(loop, X, F, gap), F), pin=None)
    if sh is not None and not plug.lies(sh, True):                # auch das ebene Feld hilft nicht: nach alter Art
        sh = None
    pad = plug.pad(sh)
    fwd = area_vector(pad) @ plug.d * (area_vector(loop) @ plug.d) > 0      # Feld laeuft wie die Schleife?
    od = np.arange(K) if fwd else np.arange(K)[::-1]
    X, F = film(loop, pad[od], phi, sh)
    base = n + K + len(X)
    Q = np.concatenate([pad[od], X])
    first = n + np.arange(K)

    def side(hole, sgn, flip):
        R = [r[od] for r in plug.rings(hole, sgn, sh)]
        q = Q
        if not flip and gap > 0:
            q = _sunk(loop, Q, F, gap)
            for r, x in ((q, Q[:K]), (R[0], R[0])):               # am Loch senkrecht nach unten, auf Schraegen entsprechend mehr
                w = 1.0 if sh is None else np.sqrt(1.0 + (sh.slope(sh.flat(x)[0]) ** 2).sum(1))[:, None]
                r[:K] = x - gap * w * plug.d * (1.0 if fwd else -1.0)
        P, T = _tower(first, R, base)
        T = np.concatenate([F, T])
        return np.concatenate([q, P]), T[:, ::-1] if flip else T
    kd = plug.kind
    if kd == 'part':                                              # Zapfen am Teil, Loch im Koerper
        part, body = side(False, -1.0, True), side(True, -1.0, False)
    elif kd == 'body':                                            # Zapfen am Koerper, Loch im Teil
        part, body = side(True, 1.0, True), side(False, 1.0, False)
    else:                                                         # loser Stift oder Filamentstift: Loch in beiden
        part, body = side(True, 1.0, True), side(True, -1.0, False)
    return dict(part=part, body=body, pin=pin_mesh(plug) if kd == 'pin' else None)


def hooked(loop, cap, d):
    """So viel der Schnittflaeche cap = (Punkte, Dreiecke) zeigt beim Stecken in Richtung d zur falschen Seite (mm2, von vorn gesehen): dort hakt sie"""
    T = np.concatenate([loop, cap[0]])[cap[1]]
    h = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]) @ np.asarray(d, float) / 2
    return float(np.maximum(-h if h.sum() > 0 else h, 0).sum())


def pin_mesh(plug):
    """Loser Stift, steht in beiden Loechern; an beiden Enden 0,3 mm kuerzer als die Loecher ohne Luft"""
    L = plug.depth - 0.3
    c = min(0.8, 0.3 * plug.a, 0.3 * L)
    R = [plug.ring(-c, -L), plug.ring(0.0, -L + c), plug.ring(0.0, L - c), plug.ring(-c, L)]
    k = K
    F = [_fan(0, k)[:, ::-1], _fan(3 * k, k)]
    for j in range(3):
        a, c_ = j * k + np.arange(k), (j + 1) * k + np.arange(k)
        b, d = np.roll(a, -1), np.roll(c_, -1)
        F += [np.stack([a, b, d], 1), np.stack([a, d, c_], 1)]
    return np.concatenate(R), np.concatenate(F)


# ---------------------------------------------------------------------------- Sitz des Verbinders suchen
def cone(d, most=45.0):
    u, v = frame(d)
    out = [(0.0, d)]
    for w, n in ((12, 6), (24, 10), (36, 14), (45, 16)):
        if w <= most:
            for i in range(n):
                p = 2 * np.pi * i / n
                x = np.cos(np.radians(w)) * d + np.sin(np.radians(w)) * (np.cos(p) * u + np.sin(p) * v)
                out.append((float(w), x))
    return out


def clash(g, A, B, dirs, far=None):
    """Wie stark stoesst das Teil beim Herausziehen an? A, B = Wuerfel von Teil und Rest (bool-Gitter). -> Anteil je Richtung"""
    a = ndi.binary_erosion(A, iterations=1)
    b = ndi.binary_erosion(B, iterations=1)
    I = np.argwhere(a & ~ndi.binary_erosion(a, iterations=2))
    if not len(I) or not b.any():
        return np.zeros(len(dirs))
    if len(I) > 10000:
        I = I[:: len(I) // 10000 + 1]
    ext = np.ptp(np.argwhere(A), axis=0).max()
    st = [1.5, 3, 5, 7, 10, 14, 19, 26, 35, 48, 64, 90, 120]
    st = [s for s in st if s <= (far or 1.2 * ext)] or [1.5]
    n = np.array(b.shape)
    out = np.zeros(len(dirs))
    for k, d in enumerate(dirs):
        for s in st:
            J = np.rint(I + d * s).astype(int)
            ok = ((J >= 0) & (J < n)).all(1)
            J = J[ok]
            if not len(J):
                break
            out[k] = max(out[k], b[J[:, 0], J[:, 1], J[:, 2]].sum() / len(I))
    return out


def rub(g, A, B, dirs, way):
    """Wie stark streift das Teil auf den ersten Millimetern (way) an einer Stelle, an der es nur anliegt (Hand an der Huefte)? Feiner als clash:
    ohne abgeschliffene Wuerfel. -> Anteil je Richtung"""
    out = np.zeros(len(dirs))
    box = ndi.find_objects(A.astype(np.int8))
    if not box or box[0] is None:
        return out
    a = np.pad(A[box[0]], 1)
    I = np.argwhere(a & ~ndi.binary_erosion(a)) - 1 + [q.start for q in box[0]]
    I = I[:: len(I) // 12000 + 1]
    n = np.array(B.shape)
    for k, d in enumerate(dirs):
        for s in np.linspace(2.5, max(4.0, way / g.h), 8):
            J = np.rint(I + d * s).astype(int)
            J = J[((J >= 0) & (J < n)).all(1)]
            out[k] = max(out[k], B[J[:, 0], J[:, 1], J[:, 2]].sum() / len(I))
    return out


def seat(g, loop, A, B, opt, taken=(), way=None, X=None, sides=(), sh=None, beside=None):
    """Bester Sitz fuer den Verbinder. A, B = Wuerfel des Teils und des Koerpers, opt = dict(kind, shape, tol, size, depth, wall),
    taken = schon vergebene Verbinder (Plug), way = feste Steckrichtung (sonst wird sie gesucht), X = Punkte der Schnittflaeche,
    sh = Trennflaeche als Hoehenfeld: der Verbinder sucht eine ebene Stelle,
    sides = Flaechenvektoren weiterer Schnittflaechen desselben Teils: auch die muessen sich in Steckrichtung loesen,
    beside = Wuerfel weiterer Teile, an denen es auch liegt: auch die sollen beim Stecken nicht im Weg sein
    -> Plug (kind 'none', wenn nichts passt)"""
    d0 = area_vector(loop)
    d0 = d0 / max(np.linalg.norm(d0), 1e-12)
    if X is None:
        X, _f = film(loop)
    if len(X) < 12:
        X, _f = _disc(loop)
    r0 = min(6.0, 0.45 * np.sqrt(np.linalg.norm(area_vector(loop)) / np.pi))      # dicker wird kein Zapfen: nur dieses Umfeld zaehlt
    deep = min(16.0, max(2.6 * r0 * max(1.0, opt.get('depth', 1.0)), 2.2))
    pad = deep + END + 1.5 * r0 + 3.0
    lo = np.maximum(np.floor((X.min(0) - pad - g.o) / g.h).astype(int), 0)
    hi = np.minimum(np.ceil((X.max(0) + pad - g.o) / g.h).astype(int) + 1, A.shape)
    full, box = g, tuple(slice(a, b) for a, b in zip(lo, hi))
    g = g.cropped(lo)
    free = A[box] | B[box]
    E = ndi.distance_transform_edt(np.pad(free, 1))[1:-1, 1:-1, 1:-1] * g.h if free.all() else ndi.distance_transform_edt(free) * g.h
    if len(taken):                                                # Abstand zu Loechern, die es schon gibt
        J = np.argwhere(free)
        P = J * g.h + g.o
        far = np.full(len(P), 1e9)
        for t in taken:
            v = P - t.c
            lo, hi = -t.depth - END, t.depth + END
            if t.kind == 'part':
                hi = 0.0
            elif t.kind == 'body':
                lo = 0.0
            s = v @ t.d
            r = np.linalg.norm(v - s[:, None] * t.d, axis=1) - t.a * reach(t.shape) - t.tol
            s = np.maximum(s - hi, lo - s)                        # er endet flach, nicht rund: sonst sperrt er auch, was hinter ihm liegt
            far = np.minimum(far, np.where((r > 0) & (s > 0), np.hypot(r, s), np.maximum(r, s)))
        E[J[:, 0], J[:, 1], J[:, 2]] = np.minimum(E[J[:, 0], J[:, 1], J[:, 2]], np.maximum(far, 0.0))
    con = cone(d0) if way is None else [(0.0, way)]
    D = np.array([c[1] for c in con])
    cl = clash(full, A, B, D)
    for a in sides:
        s = np.linalg.norm(a)
        cl += 0.3 * np.maximum(0.0, 0.1 - D @ a / max(s, 1e-12)) * min(1.0, s / max(np.linalg.norm(area_vector(loop)), 1e-12))
    cost = 0.004 * np.array([c[0] for c in con]) + 60.0 * cl      # gerade stecken ist schoen, aber nichts darf im Weg sein
    free = np.flatnonzero(cl <= cl.min() + 0.01)
    cost[free] += 30.0 * rub(full, A, B, D[free], min(deep, 8.0) + 3.0)
    if beside is not None and len(free) > 1:
        cost[free] += 60.0 * clash(full, A, beside, D[free]) + 30.0 * rub(full, A, beside, D[free], min(deep, 8.0) + 3.0)
    order = [i for i in np.argsort(cost, kind='stable') if cl[i] <= cl.min() + 0.01][:10]
    if way is None and opt.get('ways') is not None:
        opt['ways'][:] = [D[i] for i in np.argsort(cost, kind='stable') if cl[i] <= cl.min() + 0.01]
    e = g.sample(E, X)
    i = np.argsort(-e)                                            # dort ist am meisten Fleisch, und dazu Stellen ueberall sonst, wo genug ist
    k = i[160:][e[i[160:]] > 0.35 * e[i[0]]]
    ce = X[np.r_[i[:160], k[::max(1, -(-len(k) // 120))]]]
    tol = opt['tol']
    kind = opt['kind']
    mid = X.mean(0)
    bend, lift = _level(sh, ce, min(r0, 2.0) + tol + MOUTH + LAND) if sh is not None else (np.zeros(len(ce)), np.zeros(len(ce)))
    steep = np.maximum(bend / (min(r0, 2.0) + tol + MOUTH + LAND), 1e-6)      # Steigung der Flaeche an jeder Stelle
    room = np.full(len(ce), 1e9) if sh is None else _room(sh, loop, ce) - tol - MOUTH - LAND
    rin = float(g.sample(E, ce[:1])[0])

    st = np.arange(0.0, deep + END + 1e-9, max(0.4, 0.7 * g.h))
    free_r = {}

    def radii(i, sg):
        """Freier Radius je Mittelpunkt und Tiefe entlang der Achse i (Seite sg)"""
        if (i, sg) not in free_r:
            free_r[i, sg] = g.sample(E, ce[:, None] + (sg * st)[None, :, None] * D[i]) - 0.35 * g.h
        return free_r[i, sg]
    SIDES = {'part': (-1.0,), 'body': (1.0,)}

    AX, LONG = {}, [deep] + [q for q in (13.0, 11.0, 9.5, 8.0, 7.0, 6.0, 5.0, 4.5, 4.0, 3.5, 3.0, 2.6, 2.2) if q < deep]
    SS = np.round(np.r_[0.0, 0.8, 1.5, np.array(LONG[::-1]) + END], 3)

    def hole(i, sg, shape, C, A_, S, fine=False):
        """Kleinster Abstand zur Aussenhaut an der Lochwand und im Loch: Mitten C, halbe Breiten A_, Tiefen S -> (n, m, k). Genauer als ein freier
        Halbmesser um die Achse: unter dem Lochboden reicht die Wand selbst (Zapfen in einer Platte)"""
        p, n = outline(shape, 1.0)
        q = slice(None, None, 2 if fine else 6)
        p, n, (u, v) = p[q], n[q], frame(D[i], _long(loop, D[i]))
        Q = np.array([np.concatenate([[[0.0, 0.0]], 0.5 * a * p[::3], a * p + tol * n]) for a in A_])      # (m, r, 2)
        W = Q[..., :1] * u + Q[..., 1:] * v
        return g.sample(E, C[:, None, None, None] + W[None, :, None] + sg * S[None, None, :, None, None] * D[i]).min(3) - 0.35 * g.h

    def flat(kind, shape, wall, least, r0):
        """Wie best, aber mit der wirklichen Lochwand gerechnet; r0 = Ergebnis von best (oder None). -> ebenso"""
        f, res, cap = reach(shape), r0 and r0[3] >= least and (r0[0] - 0.03, *r0[1:]) or None, min(6.0, 0.45 * rin)
        A_ = np.geomspace(cap, 0.8, 9) if cap > 0.9 else np.array([cap])
        w = wall * (0.5 + 0.5 * np.minimum(1.0, SS / 1.5))
        for i in order[:4]:
            if (i, kind, shape) not in AX:
                AX[i, kind, shape] = np.minimum.reduce([hole(i, sg, shape, ce, A_, SS) for sg in SIDES.get(kind, (-1.0, 1.0))])
            M = np.minimum.accumulate(AX[i, kind, shape] - w, 2)
            for L in LONG:
                m = M[:, :, min(int(np.searchsorted(SS, L + END - 1e-6)), len(SS) - 1)]
                k = np.where((m >= 0).any(1), (m >= 0).argmax(1), -1)
                j, n = np.arange(len(m)), np.maximum(k - 1, 0)
                a = A_[k] + np.where(k > 0, (A_[n] - A_[k]) * m[j, k] / np.maximum(m[j, k] - m[j, n], 1e-9), 0.0)
                a = np.where(k < 0, -1.0, np.minimum(np.minimum(a, room / f), np.minimum((0.72 * L / steep - tol - MOUTH) / f, L / 1.7)))
                sc = a * min(1.0, (L / max(2.0 * a.max(), 1e-6)) ** 0.5) - cost[i] * cap - 0.02 * np.linalg.norm(ce - mid, axis=1) \
                    - 0.05 * bend - 0.25 * np.maximum(bend - 0.5 * L, 0.0)
                j = int(np.argmax(np.where(a > 0, sc, -9.0)))
                if a[j] >= least and (res is None or sc[j] > res[0]):
                    res = (float(sc[j]), ce[j] + lift[j] * D[i], D[i], float(a[j]), L, float(cl[i]), None,
                           float((a[j] * f + tol + MOUTH) * steep[j] / 0.72), i)
        return r0 if res is None or len(res) < 9 else res

    def best(kind, shape, wall, fixed=None):
        f, res = reach(shape), None
        sides = SIDES.get(kind, (-1.0, 1.0))
        cap = min(6.0, 0.45 * rin)
        w = wall * (0.5 + 0.5 * np.minimum(1.0, st / 1.5))        # am Eingang darf die Wand duenner sein
        for i in order:
            R = np.minimum.reduce([radii(i, sg) for sg in sides]) - w
            R = np.minimum.accumulate(R, 1)                       # freier Radius bis zu dieser Tiefe
            for L in LONG:
                C = R[:, min(int(np.ceil((L + END) / (st[1] - st[0]))), len(st) - 1)]
                a = np.minimum(np.minimum(C - tol, room) / f, cap)  # auch das Feld um das Loch muss innerhalb der Naht bleiben
                a = np.minimum(a, (0.72 * L / steep - tol - MOUTH) / f)      # je steiler, desto schlanker: der Zapfen schaut ueberall heraus
                a = np.minimum(a, L / 1.7) if fixed is None else np.where(a >= fixed, fixed, -1.0)
                sc = a * min(1.0, (L / max(2.0 * a.max(), 1e-6)) ** 0.5) - cost[i] * cap - 0.02 * np.linalg.norm(ce - mid, axis=1) \
                    - 0.05 * bend - 0.25 * np.maximum(bend - 0.5 * L, 0.0)      # zu steil: der Zapfen kaeme nicht ganz heraus
                j = int(np.argmax(np.where(a > 0, sc, -9.0)))
                if a[j] > 0 and (res is None or sc[j] > res[0]):
                    res = (float(sc[j]), ce[j] + lift[j] * D[i], D[i], float(a[j]), L, float(cl[i]), float(C[j]),
                           float((a[j] * f + tol + MOUTH) * steep[j] / 0.72))      # so lang muss er wenigstens sein
        return res

    def grow(kind, shape, wall, pin):
        """Ab welcher Vergroesserung der ganzen Figur bleibt um den Verbinder so viel Wand? 1 = passt schon, 0 = nicht unter GROW_MAX"""
        f = reach(shape)
        want = pin * f + tol + wall
        deep = 2.4 * pin + END
        Z = np.arange(1.0, GROW_MAX + 1e-9, 0.05)
        if opt.get('most', 0) > GROW_MAX:                         # winzige Figur: auch viel groesser vorschlagen
            Z = np.r_[Z, np.ceil(GROW_MAX * 1.05 ** np.arange(1, 90) * 20) / 20]
            Z = Z[Z <= opt['most']]
        for z in Z:
            k = min(int(np.ceil(deep / z / (st[1] - st[0]))), len(st) - 1) + 1
            for i in order:
                R = np.minimum.reduce([radii(i, sg)[:, :k] for sg in SIDES.get(kind, (-1.0, 1.0))]).min(1).max()
                if R * z >= want:
                    return float(z)
        return 0.0

    def make(r, kind, shape, wall, fixed=False):
        _s, c, d, a, L, k, C = r[:7]
        f = reach(shape)
        if fixed:
            return Plug(c, d, frame(d)[0], a, L, shape, kind, tol, wall + C - tol - a, k)
        z = opt.get('size', 1.0)
        if C is None:                                             # mit der wirklichen Lochwand gerechnet (flat): hier noch einmal fein, und so breit wie gewuenscht
            S = np.arange(0.0, L + END + 1e-9, 0.5)
            w = wall * (0.5 + 0.5 * np.minimum(1.0, S / 1.5))
            A_ = np.maximum(np.linspace(a * z, 0.6 * min(a, a * z), 15), min(0.8, a))
            M = np.minimum.reduce([hole(r[8], sg, shape, c[None], A_, S, True) for sg in SIDES.get(kind, (-1.0, 1.0))])[0]
            j = np.flatnonzero((M - w).min(1) > -0.1)
            if not len(j):
                return None
            a, wd = float(A_[j[0]]), float(M[j[0], S >= 1.5].min())
            L = float(np.clip(min(L, max(2.2, 2.6 * a, r[7])) * opt.get('depth', 1.0), 1.5, L))
            return Plug(c, d, frame(d, _long(loop, d))[0], a, L, shape, kind, tol, wd, k)
        a = max(0.8, a * z) if z <= 1 else min((C - tol) / f, a * z)
        L = float(np.clip(min(L, max(2.2, 2.6 * a, r[7])) * opt.get('depth', 1.0), 1.5, L))
        return Plug(c, d, frame(d, _long(loop, d))[0], a, L, shape, kind, tol, wall + C - tol - a * f, k)
    shape = opt['shape']
    empty = Plug(mid, D[order[0]], frame(d0)[0], 1.0, 1.0, kind='none', tol=tol, clash=float(cl[order[0]]))
    if kind == 'none':
        return empty
    if kind != 'fil':
        empty.need, empty.safe = grow(kind, shape, GOOD_WALL, GOOD_PIN), grow(kind, shape, SAFE_WALL, SAFE_PIN)
        empty.tight = empty.need != 1.0
        for w, least in TRY:
            r = best(kind, shape, w)
            for r in (None if opt.get('plain') else flat(kind, shape, w, least, r), r):
                p = make(r, kind, shape, w) if r is not None and r[3] >= least else None
                if p is not None and p.a >= 0.9 * least * min(1.0, opt.get('size', 1.0)):      # duenner nur, wenn so gewuenscht
                    if w >= GOOD_WALL:
                        p.need, p.safe = 1.0, 1.0 if w >= SAFE_WALL else empty.safe
                    else:
                        p.need, p.safe = empty.need, empty.safe
                    p.tight = p.need != 1.0 and w < GOOD_WALL
                    return p
    r = best('fil', 'round', 0.6, 0.875)                          # zu duenn fuer einen gedruckten Zapfen: Stueck Filament als Stift
    out = None
    if r is not None:
        out = make(r, 'fil', 'round', 0.6, True)
    elif kind != 'fil':
        for kd in (kind, 'body' if kind == 'part' else 'part'):   # duenner runder Zapfen, notfalls auf der anderen Seite
            r = best(kd, 'round', 0.6)
            if r is not None and r[3] >= 0.8:
                out = make(r, kd, 'round', 0.6)
                break
    if out is None:
        return empty
    out.need, out.safe, out.tight = empty.need, empty.safe, empty.tight
    return out


def pad(plug):
    """Ebenes Feld um den Verbinder -> (Mitte, Radius, Radius der Oeffnung)"""
    r = plug.a * reach(plug.shape) + plug.tol + MOUTH
    return plug.c, r + LAND, r + 0.15


def _room(sh, loop, X):
    """Abstand der Punkte X vom Rand der Trennflaeche sh, von vorn gesehen; ausserhalb negativ"""
    import shapely
    g = shapely.make_valid(shapely.Polygon(sh.flat(loop)[0]))
    p = shapely.points(sh.flat(X)[0])
    return shapely.distance(shapely.boundary(g), p) * np.where(shapely.contains(g, p), 1.0, -1.0)


def _level(sh, X, r):
    """Wie uneben ist die Trennflaeche sh um die Punkte X (Halbmesser r)? -> (groesste Abweichung, Weg zur mittleren Hoehe)"""
    A, z = sh.flat(X)
    w = np.arange(16) * np.pi / 8
    H = np.stack([sh.at(A + q * np.array([np.cos(t), np.sin(t)])) for q in (0.5 * r, r) for t in w], 1)
    m = H.mean(1)
    return np.abs(H - m[:, None]).max(1), m - z


def _long(P, d):
    """Laengste Richtung der Schleife quer zu d: der Vierkant steht gerade zur Schnittflaeche"""
    Q = P - P.mean(0)
    Q = Q - np.outer(Q @ d, d)
    return np.linalg.eigh(Q.T @ Q)[1][:, 2]


def closed(V, F):
    """Zahl der offenen oder mehrfachen Kanten"""
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]).astype(np.int64)
    k = e[:, 0] * len(V) + e[:, 1]
    r = e[:, 1] * len(V) + e[:, 0]
    u, c = np.unique(k, return_counts=True)
    return int((c > 1).sum() + (~np.isin(u, r)).sum())


def cells_of(g, V, F):
    """Wuerfel des Gitters g, die im geschlossenen Netz (V, F) liegen"""
    out = np.zeros(g.G.shape, bool)
    lo = np.floor((V.min(0) - g.o) / g.h).astype(int) - 3
    W, o = voxel.fill_on(V, F, g.h, g.o + lo * g.h, np.ceil((V.max(0) - g.o) / g.h).astype(int) - lo + 3)
    a = np.maximum(lo, 0)
    b = np.minimum(lo + np.array(W.shape), np.array(g.G.shape))
    s = W[tuple(slice(x - y, z - y) for x, y, z in zip(a, lo, b))]
    out[tuple(slice(x, z) for x, z in zip(a, b))] = s > 0
    return out, int((W < 0).sum() + (W > 1).sum())
