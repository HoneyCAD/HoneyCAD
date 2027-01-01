# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rechenkerne fuer grosse Netze (seit 0.190.0): gleiche Punkte, Kanten, zusammenhaengende Stuecke, Glaetten, Strahlentest.

Anlass (Nutzer 2026-12-30, Drachenlampe mit 2.5 Mio. Dreiecken): „Es dauert alles ewigkeiten, sogar auf meinem rechner“. numpy und scipy
sortieren und verbinden auf EINEM Kern; das Rust-Modul (rust/hc_rust/src/mesh.rs) macht dasselbe auf allen. Beide Wege liefern dieselben
Zahlen in derselben Reihenfolge (tests/test_rechenkerne.py); ohne das Modul rechnet die Python-Fassung hier."""
import numpy as np

from . import rustcore

R = rustcore.R if rustcore.R is not None and hasattr(rustcore.R, 'top_map') else None
LEAST = 3000                  # darunter lohnt der Umweg nicht


def _i(a):
    return np.ascontiguousarray(a, np.int64)


def _rust(n):
    return R is not None and n >= LEAST


def uniq(k):
    """np.unique(k, return_index=True, return_inverse=True) fuer ganze Zahlen"""
    if _rust(len(k)):
        return R.uniq(_i(k))
    return np.unique(k, return_index=True, return_inverse=True)


def uniq_rows(q):
    """Gleiche Zeilen (n, 3) ganzer Zahlen -> (erstes Vorkommen, Nummer je Zeile)"""
    if _rust(len(q)):
        return R.uniq_rows(_i(q))
    q = _i(q)
    _u, first, inv = np.unique(q.view(np.dtype((np.void, 24))).ravel(), return_index=True, return_inverse=True)
    return first, inv


def uniq3(q):
    """Wie np.unique(q, axis=0, return_index=True, return_inverse=True)[1:] fuer (n, 3) ganze Zahlen: dieselbe Reihenfolge (aufsteigend),
    gut 10-mal so schnell. (uniq_rows vergleicht Byte fuer Byte: mit gedrehten Bytes und gekipptem Vorzeichen ist das die Zahlenfolge)"""
    if not _rust(len(q)):
        _u, first, inv = np.unique(q, axis=0, return_index=True, return_inverse=True)
        return first, inv.ravel()
    return R.uniq_rows(_i((_i(q) ^ np.int64(-2 ** 63)).byteswap()))


def uniq_f32(P):
    """Wie np.unique(P, axis=0, return_index=True, return_inverse=True)[1:] fuer Punkte (n, 3) in einfacher Genauigkeit"""
    b = np.ascontiguousarray(P, np.float32).view(np.int32).astype(np.int64)
    return uniq3(np.where(b < 0, -(b & 0x7fffffff), b))


def argsort(k):
    """np.argsort(k, kind='stable') fuer ganze Zahlen"""
    return R.argsort(_i(k)) if _rust(len(k)) else np.argsort(k, kind='stable')


def edge_pairs(F, nv):
    """Kanten zwischen zwei Dreiecken: (E (k, 2) sortiert, Dreieck a, Dreieck b, Kanten mit nur einem Dreieck)"""
    if _rust(len(F)):
        return R.edge_pairs(_i(F), int(nv))
    F, m = np.asarray(F), len(F)
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]]).astype(np.int64)
    e.sort(axis=1)
    k = e[:, 0] * nv + e[:, 1]
    o = np.argsort(k, kind='stable')
    k = k[o]
    two = np.flatnonzero(k[1:] == k[:-1])
    one = np.ones(len(k), bool)
    one[two] = one[two + 1] = False
    return e[o[two]], o[two] % max(m, 1), o[two + 1] % max(m, 1), e[o[one]]


def neighbors(E, nv):
    """Nachbarn je Punkt aus den Kanten von edge_pairs -> (indptr, indices), Zeilen aufsteigend; jede Kante darf nur einmal vorkommen"""
    if _rust(len(E)):
        return R.neighbors(_i(E), int(nv))
    a, b = np.r_[E[:, 0], E[:, 1]], np.r_[E[:, 1], E[:, 0]]
    o = np.lexsort((b, a))
    return np.r_[0, np.cumsum(np.bincount(a, minlength=nv))].astype(np.int32), b[o].astype(np.int32)


def smooth(X, ptr, ix, d, turns):
    """turns-mal X = 0.5 X + d * (Summe der Nachbarn); X (n,) oder (n, k), einfache Genauigkeit"""
    X = np.ascontiguousarray(X, np.float32)
    A = X.reshape(len(X), -1)
    if _rust(len(X)):
        return R.smooth32(A, ptr, ix, np.ascontiguousarray(d, np.float32), int(turns)).reshape(X.shape)
    from scipy import sparse as sp
    W = sp.csr_matrix((np.ones(len(ix), np.float32), ix, ptr), shape=(len(X),) * 2)
    d = np.asarray(d, np.float32)[:, None]
    for _ in range(turns):
        A = np.float32(0.5) * A + d * (W @ A)
    return A.reshape(X.shape)


def comps(n, a, b):
    """Zusammenhaengende Stuecke aus n Punkten und den Kanten a-b -> (Zahl, Nummer je Punkt) wie scipy.csgraph.connected_components"""
    if _rust(max(len(a), n // 8)):
        return R.comps(int(n), _i(a), _i(b))
    from scipy import sparse as sp
    from scipy.sparse import csgraph as cg
    return cg.connected_components(sp.coo_matrix((np.ones(len(a), np.int8), (a, b)), shape=(n, n)), directed=False)


def tri_comps(F, n, mark=None, a=None, b=None):
    """Stuecke eines Netzes: verbunden sind die Ecken eines Dreiecks mit gleicher Marke (bool je Punkt), dazu die Kanten a-b"""
    if _rust(len(F)):
        return R.tri_comps(_i(F), int(n), None if mark is None else np.ascontiguousarray(mark, bool), None if a is None else _i(a), None if b is None else _i(b))
    u, v = np.asarray(F).ravel(), np.roll(F, -1, 1).ravel()
    if mark is not None:
        k = np.asarray(mark)[u] == np.asarray(mark)[v]
        u, v = u[k], v[k]
    if a is not None:
        u, v = np.r_[u, a], np.r_[v, b]
    from scipy import sparse as sp
    from scipy.sparse import csgraph as cg
    return cg.connected_components(sp.coo_matrix((np.ones(len(u), np.int8), (u, v)), shape=(n, n)), directed=False)


def tri_shape(V, F):
    """Dreiecke -> (Normale mal doppelte Flaeche, Flaeche, Mitte)"""
    if _rust(len(F)):
        return R.tri_shape(np.ascontiguousarray(V, np.float64), _i(F))
    A = np.asarray(V, float)[F]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    return n, np.linalg.norm(n, axis=1) * 0.5, A.mean(1)


def tri_count(F, mark):
    """Wie viele Ecken je Dreieck sind markiert (bool je Punkt)? -> 0 bis 3"""
    if _rust(len(F)):
        return R.tri_count(_i(F), np.ascontiguousarray(mark, bool))
    return np.asarray(mark)[F].sum(1).astype(np.uint8)


def compact(F, n):
    """np.unique(F, return_inverse=True): benutzte Punkte aufsteigend und die Dreiecke in ihrer Zaehlung; n = Zahl aller Punkte"""
    if _rust(len(F)):
        return R.compact(_i(F), int(n))
    F = np.asarray(F)
    on = np.zeros(n, bool)
    on[F] = True
    u = np.flatnonzero(on)
    num = np.zeros(n, np.int64)
    num[u] = np.arange(len(u))
    return u, num[F]


def slab(V, F, k, c, s):
    """Netz mit einer Ebene quer zur Achse k schneiden, nur die Seite (V[:, k] - c) * s > 0 behalten -> None: alles liegt dort, sonst (Punkte, Dreiecke,
    Herkunft je Punkt (-1 = neu), Herkunft je Dreieck (-1 = geteilt), offene Kanten von, nach)"""
    if _rust(len(F)) and hasattr(R, 'slab'):
        return R.slab(np.ascontiguousarray(V, np.float64), _i(F), int(k), float(c), float(s))
    V, F, n = np.asarray(V, float), np.asarray(F), len(V)
    psi = (V[:, k] - c) * s
    on = psi > 0
    m = on[F].sum(1)
    if (m == 3).all():
        return None
    whole, mix = np.flatnonzero(m == 3), np.flatnonzero((m == 1) | (m == 2))
    G, up, r = F[mix], m[mix] == 1, np.arange(len(mix))
    lone = np.where(up, np.argmax(on[G], 1), np.argmax(~on[G], 1))      # Ecke, die allein auf ihrer Seite liegt
    i, j, q = (G[r, (lone + a) % 3].astype(np.int64) for a in range(3))
    e = np.concatenate([np.stack([i, j], 1), np.stack([i, q], 1)])
    u, inv = np.unique(e.min(1) * n + e.max(1), return_inverse=True)
    a, b = u // n, u % n
    P = V[a] + (V[b] - V[a]) * np.clip(psi[a] / (psi[a] - psi[b]), 0.02, 0.98)[:, None]
    used = np.zeros(n, bool)
    for x in (F[whole].ravel(), i[up], j[~up], q[~up]):
        used[x] = True
    old = np.flatnonzero(used)
    num, nu = np.full(n, -1, np.int64), len(old)
    num[old] = np.arange(nu)
    x, y = inv[:len(mix)], inv[len(mix):]
    near = (np.linalg.norm(P[x] - V[q], axis=1) <= np.linalg.norm(P[y] - V[j], axis=1))[~up, None]
    x, y, i, j, q = x + nu, y + nu, num[i], num[j], num[q]
    X, Y, J, Q = x[~up], y[~up], j[~up], q[~up]
    T = np.concatenate([num[F[whole]], np.stack([i, x, y], 1)[up], np.where(near, np.stack([X, J, Q], 1), np.stack([X, J, Y], 1)),
                        np.where(near, np.stack([X, Q, Y], 1), np.stack([J, Q, Y], 1))])
    return (np.concatenate([V[old], P]), T, np.r_[old, np.full(len(P), -1)], np.r_[whole, np.full(len(T) - len(whole), -1)], np.where(up, x, y), np.where(up, y, x))


def peek(V, F, u, w, lo, hi):
    """Blick laengs einer Richtung (u, w = Achsen der Ansicht) -> (Dreiecke, die in das Feld lo..hi reichen, aufsteigend; Feld des ganzen Netzes (2, 2))"""
    if _rust(len(F)) and hasattr(R, 'peek'):
        i, k = R.peek(np.ascontiguousarray(V, np.float64), _i(F), *([float(c) for c in q] for q in (u, w, lo, hi)))
        return i, np.array(k).reshape(2, 2)
    V = np.asarray(V, float)
    Q = np.stack([V @ np.asarray(u, float), V @ np.asarray(w, float)], 1)[np.asarray(F)]
    a, b = Q.min(1), Q.max(1)
    return np.flatnonzero(((b >= lo) & (a <= hi)).all(1)), np.array([a.min(0), b.max(0)])


def tri_sum(F, w, n):
    """Je Punkt die Summe der Werte seiner Dreiecke; w (m,) oder (m, k) -> (n,) oder (n, k)"""
    w = np.asarray(w, np.float64)
    if _rust(len(F)):
        return R.tri_sum(_i(F), np.ascontiguousarray(w.reshape(len(w), -1)), int(n)).reshape((n,) + w.shape[1:])
    at = np.asarray(F).ravel()
    if w.ndim == 1:
        return np.bincount(at, weights=np.repeat(w, 3), minlength=n)
    return np.stack([np.bincount(at, weights=np.repeat(w[:, k], 3), minlength=n) for k in range(w.shape[1])], 1)


def mincut(n, p, q, cap):
    """Kleinster Schnitt zwischen Knoten 0 (Quelle) und 1 (Senke); Kanten p-q lassen in beide Richtungen cap (ganze Zahlen) hindurch.
    -> bool je Knoten: von der Quelle aus noch erreichbar. Diese kleinste Seite haengt nicht vom Rechenweg ab"""
    if R is not None:
        return R.mincut(int(n), _i(p), _i(q), _i(cap))
    from scipy import sparse as sp
    from scipy.sparse import csgraph as cg
    g = sp.coo_matrix((np.r_[cap, cap], (np.r_[p, q], np.r_[q, p])), shape=(n, n)).tocsr()
    g.data = np.minimum(g.data, 2 ** 30).astype(np.int32)
    g.eliminate_zeros()
    res = (g - cg.maximum_flow(g, 0, 1, method='dinic').flow).tocsr()
    res.data[res.data <= 0] = 0
    res.eliminate_zeros()
    on = np.zeros(n, bool)
    on[cg.breadth_first_order(res, 0, directed=True, return_predecessors=False)] = True
    return on


def mask_comps(a, b, x):
    """Zusammenhaengende Stuecke der markierten Knoten x (bool) mit den Kanten a-b -> (Zahl, Nummer je Knoten); nicht markierte sind einzeln.
    Rechnet auf einem Kern: fuer viele Aufrufe gleichzeitig"""
    if R is not None:
        return R.mask_comps(_i(a), _i(b), np.ascontiguousarray(x, bool))
    from scipy import sparse as sp
    from scipy.sparse import csgraph as cg
    k = x[a] & x[b]
    return cg.connected_components(sp.coo_matrix((np.ones(int(k.sum()), np.int8), (a[k], b[k])), shape=(len(x),) * 2), directed=False)


def relax(at, to, off, diag, b):
    """A x = b mit A = diag + off (Zeilen at/to wie bei neighbors, symmetrisch): konjugierte Gradienten, auf ein Promille genau; rechnet auf einem Kern"""
    if R is not None:
        f = lambda x: np.ascontiguousarray(x, np.float64)  # noqa: E731
        return R.relax(np.ascontiguousarray(at, np.int32), np.ascontiguousarray(to, np.int32), f(off), f(diag), f(b))
    from scipy import sparse as sp
    A = sp.csr_matrix((off, to, at), shape=(len(b),) * 2)
    x = b / diag
    r = b - diag * x - A @ x
    q = r / diag
    rz, stop = float(r @ q), 1e-5 * float((b / diag) @ b) + 1e-30
    for _ in range(300):
        if rz <= stop:
            break
        t = diag * q + A @ q
        g = rz / max(float(q @ t), 1e-300)
        x += g * q
        r -= g * t
        z = r / diag
        new = float(r @ z)
        q = z + (new / rz) * q
        rz = new
    return x


class Ways:
    """Kuerzeste Wege auf einem festen Netz: Kanten a-b mit Laenge w (jede Kante einmal)"""

    def __init__(self, n, a, b, w):
        self.n = n
        self.r = R.Ways(int(n), _i(a), _i(b), np.ascontiguousarray(w, np.float64)) if R is not None else None
        if self.r is None:
            from scipy import sparse as sp
            self.g = sp.csr_matrix((np.r_[w, w], (np.r_[a, b], np.r_[b, a])), shape=(n, n))

    def near(self, src, limit=np.inf):
        """Weg zur naechsten der Quellen je Knoten, weiter als limit: unendlich"""
        src = np.atleast_1d(np.asarray(src)).astype(np.int64)
        if self.r is not None:
            return self.r.near(src, float(limit))
        from scipy.sparse import csgraph as cg
        return cg.dijkstra(self.g, directed=False, indices=src, min_only=True, limit=limit)

    def bend(self, rim, m, area, nq, P, s):
        """Knick an einer Naht (seams.Coarse.fold): Mittel ueber die Randknoten rim; 0 = laeuft weich weiter, 1 = ringsum deutliche Kehle"""
        if self.r is not None:
            f = lambda x: np.ascontiguousarray(x, np.float64)  # noqa: E731
            return self.r.bend(_i(rim), np.ascontiguousarray(m, bool), f(area), f(nq), f(P), float(s))
        from scipy.sparse import csgraph as cg
        out = []
        for e in cg.dijkstra(self.g, directed=False, indices=rim, limit=2.0 * s):
            k = np.isfinite(e) & (e > 0.4 * s)
            A, B = np.flatnonzero(k & m), np.flatnonzero(k & ~m)
            if len(A) < 3 or len(B) < 3:
                continue
            u, v = area[A] @ nq[A], area[B] @ nq[B]
            u, v = u / max(np.linalg.norm(u), 1e-20), v / max(np.linalg.norm(v), 1e-20)
            w = np.degrees(np.arccos(np.clip(u @ v, -1, 1)))
            way = np.average(P[B], axis=0, weights=area[B] + 1e-12) - np.average(P[A], axis=0, weights=area[A] + 1e-12)
            out.append(min(w / 40.0, 1.0) if way @ (u - v) > 0 else 0.0)
        return float(np.mean(out)) if out else 1.0


def top_map(X, F, nx, ny):
    """Hoechster Punkt ueber der Mitte jedes Feldes eines Rasters (nx, ny) mit Feldweite 1; X = Punkte (n, 3) im System des Rasters, Hoehe = dritte
    Zahl; leere Felder: -unendlich"""
    if R is not None:
        return R.top_map(np.ascontiguousarray(X, np.float64), _i(F), int(nx), int(ny))
    Z = np.full((nx, ny), -np.inf)
    A = X[F]
    lo, hi = np.ceil(A[..., :2].min(1) - 0.5), np.floor(A[..., :2].max(1) - 0.5)
    lo, hi = np.maximum(lo, 0), np.minimum(hi, (nx - 1, ny - 1))
    A, lo, hi = (q[(lo <= hi).all(1)] for q in (A, lo, hi))
    for (a, b, c), p, q in zip(A, lo.astype(int), hi.astype(int)):
        den = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if den != 0.0:
            i, j = np.meshgrid(np.arange(p[0], q[0] + 1), np.arange(p[1], q[1] + 1), indexing='ij')
            u, v = i + 0.5 - a[0], j + 0.5 - a[1]
            s, w = (u * (c[1] - a[1]) - v * (c[0] - a[0])) / den, ((b[0] - a[0]) * v - (b[1] - a[1]) * u) / den
            k = (s >= -1e-9) & (w >= -1e-9) & (s + w <= 1.0 + 1e-9)
            h = a[2] + s * (b[2] - a[2]) + w * (c[2] - a[2])
            Z[i[k], j[k]] = np.maximum(Z[i[k], j[k]], h[k])
    return Z


def slide(A, B, d, ways, g=None):
    """Teil A = (Punkte, Dreiecke) in Richtung d um jeden Weg aus ways geschoben: Wie viel steckt dann in Teil B? Gerechnet mit Strahlen im Abstand g
    (Vorgabe: ein Tausendstel der gemeinsamen Flaeche, 0.04 bis 0.2). -> (Inhalt je Weg, davon umgestuelpt je Weg, Stellen [(lo, hi)] als Quader an B)
    oder None: kein Rust"""
    if R is None:
        return None
    d = np.asarray(d, float) / np.linalg.norm(d)
    u = np.cross(d, np.eye(3)[np.argmin(np.abs(d))])
    u /= np.linalg.norm(u)
    M = np.stack([u, np.cross(d, u), d])
    P, box = [np.asarray(A[0], float) @ M.T], None
    if len(B[1]) > 4 * len(A[1]) + 50000:                         # B ist viel groesser (eine Scheibe in der Lampe): nur was in ihrem Blickfeld liegt
        i, box = peek(B[0], B[1], M[0], M[1], P[0][:, :2].min(0) - 1e-6, P[0][:, :2].max(0) + 1e-6)
        k, F = compact(np.asarray(B[1])[i], len(B[0]))
        B = np.asarray(B[0])[k], F
    P.append(np.asarray(B[0], float) @ M.T)
    box = [(p[:, :2].min(0), p[:, :2].max(0)) for p in (P if box is None else P[:1])] + ([] if box is None else [box])
    lo, hi = np.max([q[0] for q in box], axis=0), np.min([q[1] for q in box], axis=0)
    if not (hi > lo).all():
        return np.zeros(len(ways)), np.zeros(len(ways)), []
    g = float(np.clip((hi - lo).max() / 1000, 0.04, 0.2)) if g is None else g
    n = np.maximum(np.ceil((hi - lo) / g).astype(int), 1)
    g = (hi - lo) / n                                             # Felder, die genau aufgehen: gerade Kanten zaehlen nicht zu viel
    for p in P:
        p[:, :2] = (p[:, :2] - lo) / g
    s, z0, z1 = R.slide(P[0], _i(A[1]), P[1], _i(B[1]), int(n[0]), int(n[1]), [float(w) for w in ways])
    return s[:, 0] * g[0] * g[1], s[:, 1] * g[0] * g[1], _places(z0, z1, lo, g, M)


def _places(z0, z1, lo, g, M, gap=1.0):
    """Zusammenhaengende Stellen einer Karte (z0..z1 je Feld, leer: z1 < z0) als Quader [(lo, hi)]; was naeher als gap beisammen ist, gehoert zusammen"""
    from scipy import ndimage as ndi
    on = z1 > z0
    if not on.any():
        return []
    k = max(1, int(gap / 2 / g.max()))                                  # grobes Raster: ein Feld = halber Abstand
    i, j = np.nonzero(on)
    c = np.zeros((on.shape[0] // k + 1, on.shape[1] // k + 1), bool)
    c[i // k, j // k] = True
    lab, m = ndi.label(ndi.binary_dilation(c, np.ones((3, 3), bool)), np.ones((3, 3), int))
    q = lab[i // k, j // k]
    out = []
    a, b = z0[i, j], z1[i, j]
    for t in range(1, m + 1):
        w = q == t
        if w.any():
            x, y = i[w], j[w]
            B = np.array([[X, Y, Z] for X in (x.min(), x.max() + 1) for Y in (y.min(), y.max() + 1) for Z in (a[w].min(), b[w].max())], float)
            B[:, :2] = B[:, :2] * g + lo
            B = B @ M
            out.append((B.min(0), B.max(0)))
    return out


def dab(V, F, lab, pid, tri, at, r):
    """Punkte um at (Halbmesser r), die ueber Dreiecke des Stuecks pid mit dem Dreieck tri zusammenhaengen, oder None: kein Rust"""
    if R is None:
        return None
    return R.dab(np.ascontiguousarray(V, np.float64), _i(F), np.ascontiguousarray(lab, np.int32), int(pid), int(tri), [float(x) for x in at], float(r))


def boxes(V, F, lab=None, n=1):
    """Kasten um jedes Stueck eines Netzes; lab = Stueck je Dreieck in 0..n (None: alles eins) -> (n, 2, 3): kleinste und groesste Ecke"""
    if R is not None and len(F):
        return R.boxes(np.ascontiguousarray(V, np.float64), _i(F), np.zeros(len(F), np.int32) if lab is None else np.ascontiguousarray(lab, np.int32), int(n)).reshape(-1, 2, 3)
    out = np.empty((n, 2, 3))
    out[:, 0], out[:, 1] = np.inf, -np.inf
    for k in range(n):
        q = V[np.unique(F if lab is None else F[lab == k])]
        if len(q):
            out[k] = q.min(0), q.max(0)
    return out


def closed(F):
    """Wird jede Kante gleich oft vorwaerts wie rueckwaerts benutzt? (ohne Sortieren: Summe zufaelliger Zahlen je Kante)"""
    def mix(x):
        x = x * np.uint64(0x9E3779B97F4A7C15)
        x ^= x >> np.uint64(29)
        x *= np.uint64(0xBF58476D1CE4E5B9)
        return x ^ (x >> np.uint64(32))
    F = np.asarray(F).astype(np.uint64)
    s = np.uint64(0)
    with np.errstate(over='ignore'):
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = F[:, i], F[:, j]
            h = mix(mix(np.minimum(a, b)) + np.maximum(a, b))
            s = s + h[a < b].sum(dtype=np.uint64) - h[a > b].sum(dtype=np.uint64)
    return bool(len(F)) and int(s) == 0


_AHEAD = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [1, 1, 0], [1, -1, 0], [1, 0, 1], [1, 0, -1], [0, 1, 1], [0, 1, -1], [1, 1, 1], [1, 1, -1], [1, -1, 1], [1, -1, -1]])


class Towers:
    """Duenne Stellen, die beim Drucken alles darueber allein tragen, bis es mit dem Rest zusammenkommt (haengende Fluegelspitze: die bricht ab).
    G = volle Wuerfel eines Koerpers, h = Kantenlaenge in mm. .of(D) -> (n, 12) fuer die Richtungen nach unten D (k, 3): Richtung, Gefahr, Beginn, Hoehe
    ueber der schwaechsten Stelle, ihre Dicke, ihre Hoehe ueber der Platte (mm), ihre Mitte (3, in Wuerfeln), beginnt frei, waechst oben an,
    was daran haengt (mm3).
    Gefahr = Laenge / Dicke, duennes zaehlt mehr (so weit biegt sich ein Stab: Laenge hoch 3 durch Dicke hoch 4); schraeg ist er laenger als hoch.
    AIR: was in der Luft beginnt und kuerzer (mm) und kleiner (mm2) ist, bekommt keine Stuetze und haelt nichts (Straehnen eines Zopfes); bis so hoch
    (mm) halten Rand und kurze Stuetzen auch das (Saum eines Umhangs)
    LEAN: laenger als so viel mal die Hoehe hebelt nichts, flacher als 30 Grad liegt es auf seinen Stuetzen (Pfeil, der fast waagerecht liegt)"""
    AIR, LEAN = (3.0, 6.0, 5.0), 2.0

    def __init__(self, G, h):
        G = np.asarray(G, bool)
        self.pad = 0
        if any(G.take(i, a).any() for a in range(3) for i in (0, -1)):
            G, self.pad = np.pad(G, 1), 1
        self.G, self.h = np.ascontiguousarray(G), float(h)
        self.r = R.Towers(self.G, self.h) if R is not None and hasattr(R, 'Towers') else None

    def of(self, D, dz=None, foot=2.0, least=1.0, unit=2.5, above=4.0):
        """dz = Schicht (mindestens 1.75 h), foot = so weit halten Stuetzen und Rand den Anfang fest (mm), least = kleinste Dicke, unit = Dicke, bei der die
        Gefahr gleich Hoehe durch Dicke ist, above = ab dieser Gefahr melden"""
        D = np.ascontiguousarray(np.atleast_2d(D), np.float64)
        dz = max(1.75 * self.h, 1.0) if dz is None else float(dz)
        q = self.r.of(D, dz, float(foot), float(least), float(unit), float(above)) if self.r is not None else self._slow(D, dz, foot, least, unit, above)
        q[:, 6:9] -= self.pad
        return q

    def _slow(self, D, dz, foot, least, unit, above):
        from scipy import ndimage as ndi
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        G, h = self.G, self.h
        I, out = np.argwhere(G), [np.zeros((0, 12))]
        num = np.full(G.shape, -1)
        num[G] = np.arange(len(I))
        J = [num[tuple((I + v).T)] for v in _AHEAD]
        P, Q = np.concatenate([np.flatnonzero(j >= 0) for j in J]), np.concatenate([j[j >= 0] for j in J])
        e, nf = ndi.distance_transform_edt(G)[G].astype(np.float32), int(np.floor(foot / dz + 0.5))
        for i, d in enumerate(D if len(I) else ()):
            z = -(I[:, 0] * d[0] + I[:, 1] * d[1] + I[:, 2] * d[2])
            band = np.floor((z - z.min()) * h / dz).astype(int)
            on = band[P] == band[Q]                                     # Wuerfel derselben Schicht, die sich beruehren: ein Stueck
            n, lab = connected_components(coo_matrix((np.ones(int(on.sum()), bool), (P[on], Q[on])), (len(I), len(I))), False)
            first = np.full(n, len(I))
            np.minimum.at(first, lab, np.arange(len(I)))
            o = np.lexsort((first, band[first]))
            rank = np.empty(n, int)
            rank[o] = np.arange(n)
            lab, at, size, thick = rank[lab], band[first[o]], np.bincount(rank[lab], minlength=n), np.zeros(n, np.float32)
            np.maximum.at(thick, lab, e)
            w = np.maximum(np.cbrt(size * h * h * h / dz * np.maximum((2.0 * thick.astype(float) - 1.0) * h, 0.5 * h)), least).tolist()
            a, b = lab[P[~on]], lab[Q[~on]]
            k = np.unique(np.minimum(a, b) * n + np.maximum(a, b))
            up, low = [[] for _ in range(n)], [[] for _ in range(n)]
            for a, b in zip((k // n).tolist(), (k % n).tolist()):
                up[a].append(b)
                low[b].append(a)
            for k in range(n):                                          # den Anfang halten Stuetzen und Rand fest
                if not low[k]:
                    C = [k]
                    while len(C) <= nf and up[C[-1]]:
                        x = max(up[C[-1]], key=size.__getitem__)
                        if len(low[x]) > 1:
                            break
                        C.append(x)
                    hold = w[C[-1]]
                    for x in C:
                        w[x] = max(w[x], hold)
            void = [False] * n
            for k in range(n):
                if not low[k] and at[k] > 0:
                    x, big, C = k, size[k], 1
                    while up[x]:
                        x = max(up[x], key=size.__getitem__)
                        if len(low[x]) > 1:
                            break
                        big, C = max(big, size[x]), C + 1
                    void[k] = C * dz < self.AIR[0] and big * h * h * h / dz < self.AIR[1] and at[k] * dz > self.AIR[2]
            by, deep, strong = [-1] * n, [1] * n, [0.0] * n             # by: naechstes Stueck darunter, durch das jeder Weg zum Boden fuehrt
            for s in range(n):
                top = max((strong[p] for p in low[s]), default=0.0)
                strong[s] = 0.0 if void[s] else min(top, w[s]) if low[s] else w[s]
                L = [p for p in low[s] if strong[p] >= 0.5 * top]       # viel duennere Wege halten nichts
                t = L[0] if L else -1
                for q in L[1:]:
                    while t != q and t >= 0 and q >= 0:
                        if deep[t] >= deep[q]:
                            t = by[t]
                        else:
                            q = by[q]
                    t = t if t == q else -1
                by[s], deep[s] = t, 1 if t < 0 else deep[t] + 1
            end, peak, load = (at + 1).tolist(), list(range(n)), size.tolist()
            for s in range(n - 1, -1, -1):
                t = by[s]
                if t >= 0:
                    load[t] += load[s]
                if t >= 0 and end[s] > end[t]:
                    end[t], peak[t] = end[s], peak[s]
            best = {}                                                   # gleicher Gipfel = ein Turm: (Gefahr, Stueck, unterstes Stueck)
            mid = np.stack([np.bincount(lab, I[:, c], n) for c in range(3)], 1) / size[:, None]
            far = np.linalg.norm(mid - mid[peak], axis=1) * h + dz      # bis zur Mitte des obersten Stuecks: schraeg hebelt staerker
            for k in range(n):
                s = (end[k] - at[k]) * dz
                s = float(max(s, min(far[k], self.LEAN * s)) / w[k] * np.cbrt(unit / w[k]))
                b = best.get(peak[k])
                best[peak[k]] = (s, k, k) if b is None else (s, k, b[2]) if s > b[0] else b
            rows = [[i, s, at[a] * dz, (end[k] - at[k]) * dz, w[k], at[k] * dz, *(I[lab == k].sum(0) / size[k]), not low[a], bool(up[g]), load[k] * h ** 3] for g, (s, k, a) in sorted(best.items()) if s >= above]
            if rows:
                r = np.array(rows, float)
                out.append(r[np.argsort(-r[:, 1], kind='stable')])
        return np.concatenate(out)


class Supports:
    """Was wird beim Drucken gestuetzt, wenn eine bestimmte Seite zur Platte zeigt? P, N = gleichmaessige Stichproben der Oberflaeche und ihre Normalen
    (n, 3), hid = nach dem Zusammenstecken verdeckt, pay = so viel zaehlt 1 mm2 Stuetze dort, face = Anteil Gesicht, zone = im Gesicht, pair = Nachbarn
    (i, j), tip = moegliche Spitzen, ring = ihre Nachbarn (je gleich viele), X = Ecken der konvexen Huelle, a = Flaeche je Stichprobe, cell = Breite einer
    Saeule, k = STEEP, FLAT, TOUCH, TREE (2), FLATTEN (2), SMALL (3), TIP (AddOn/ObjektSeparieren/lay.py). Winzige Ueberhaenge (unter Schuppen, Federn,
    Haarspitzen) druckt jeder Drucker ohne Stuetze: sie zaehlen kaum.
    .of(D) -> (len(D), 16) fuer die Richtungen nach unten D, Spalten siehe KEYS. fast: mit dem Rust-Kern, sonst dauert eine Richtung rund 50-mal so lang"""
    KEYS = 'volume', 'seen', 'hidden', 'touch', 'height', 'area', 'own', 'flat', 'hang', 'face', 'tips', 'stand', 'tree', 'pay', 'joint', 'slim'

    def __init__(self, P, N, hid, pay, face, zone, pair, tip, ring, X, a, cell, k):
        f, i = lambda x: np.ascontiguousarray(x, np.float64), lambda x: np.ascontiguousarray(x, np.int64)  # noqa: E731
        b = lambda x: np.ascontiguousarray(x, bool)  # noqa: E731
        ring = i(ring).reshape(len(tip), -1) if len(tip) else np.zeros((0, 1), np.int64)
        self.A = A = f(P), f(N), b(hid), f(pay), f(face), b(zone), i(np.stack(pair, 1)).reshape(-1, 2), i(tip), ring, f(X), float(a), float(cell), f(k)
        self.r = R.Supports(*A) if R is not None and hasattr(R, 'Supports') else None
        self.fast = self.r is not None

    def of(self, D):
        D = np.atleast_2d(np.asarray(D, np.float64))
        D = np.ascontiguousarray(D / np.maximum(np.linalg.norm(D, axis=1, keepdims=True), 1e-300))
        return self.r.of(D) if self.r is not None else np.array([self._one(d) for d in D]).reshape(-1, 16)

    @staticmethod
    def turn(d):
        """Kleinste Drehung, nach der die Richtung d (Laenge 1) nach unten zeigt -> 3x3"""
        if d[2] > 1 - 1e-12:
            return np.diag([1.0, -1.0, -1.0])
        v = np.cross(d, [0.0, 0.0, -1.0])
        K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        return np.eye(3) + K + K @ K / (1 - d[2])

    @staticmethod
    def rim(Q, m):
        """Kleinster Abstand der Mitte m zum Rand der konvexen Huelle von Q, negativ: m liegt ausserhalb"""
        from scipy.spatial import ConvexHull, QhullError
        if len(Q) < 4:
            return -1.0
        try:
            return float(-(ConvexHull(Q).equations @ np.r_[m, 1.0]).max())
        except QhullError:
            return -1.0

    def _one(self, d):
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        P, N, hid, pay, face, zone, pair, tip, ring, X, a, cell, k = self.A
        steep, full, lie, t0, t1, f0, f1, s0, s1, s2, prick = k
        M = self.turn(d)
        P, N, X = P @ M.T, N @ M.T, X @ M.T
        z = P[:, 2] - X[:, 2].min()
        g = np.floor((P[:, :2] - P[:, :2].min(0)) / cell).astype(np.int64)
        col = g[:, 0] * (g[:, 1].max() + 1) + g[:, 1]
        o = np.lexsort((z, col))
        z, nz, col, hi, py, fa, zo = z[o], N[o, 2], col[o], hid[o], pay[o], face[o], zone[o]
        up = np.maximum.accumulate(np.where(nz > 0.05, np.arange(len(z)), -1))      # naechste Oberseite darunter in derselben Saeule
        on = (up >= 0) & (col[up] == col)
        h = np.maximum(z - np.where(on, z[up], 0.0), 0.0)
        w = np.where(h > 0.15, np.clip((-nz - steep) / (full - steep), 0, 1) * -nz * (z > lie) * a, 0.0)
        m = np.zeros(len(w), bool)
        m[o] = w > 0
        i, j = pair.T
        e = m[i] & m[j]
        c = connected_components(coo_matrix((np.ones(int(e.sum()), 'i1'), (i[e], j[e])), shape=(len(w), len(w))), directed=False)[1]
        w = w * np.clip((np.bincount(c, weights=m * a)[c] - s0) / (s1 - s0), s2, 1.0)[o]
        low, under = (z <= lie) & (nz < -0.5), -nz * a
        own = float(under[low & ~hi & (nz < -0.998)].sum())
        press, y, size = (z < f1) & (nz < -0.3), P[:, 2] - X[:, 2].min(), np.ptp(X, axis=0)
        t = tip[y[tip] <= y[ring].min(1)] if len(tip) else tip     # tiefer als alle Nachbarn: faengt in der Luft an
        q, thin = P[::max(1, len(P) // 15000)], 0.0
        for s in np.linspace(0.05, 0.5, 10) * size[2]:
            b = q[np.abs(q[:, 2] - X[:, 2].min() - s) < 0.02 * size[2], :2]
            b = b - b.mean(0) if len(b) else b
            v = float(np.sqrt(np.prod(np.ptp(b @ np.linalg.svd(b, full_matrices=False)[2].T, axis=0)))) if len(b) > 5 else 0.0
            thin = max(thin, (size[2] - s) / max(v, 0.02 * size[2]))
        return [(w * h).sum(), w[~hi].sum() + 0.5 * w[on & ~hi[up]].sum(), w[hi].sum(), under[low].sum(), size[2], max(1.0, size[0] * size[1]), own, under[low & ~hi].sum() - own,
                w[zo].sum() + w[on & zo[up]].sum() + under[zo & (z <= lie) & (nz < -0.3)].sum(),
                (w * fa).sum() + (w * fa[up])[on].sum() + (under * fa * press * np.where(z <= lie, f0, (f0 - 1) * (1 - z / f1))).sum() + prick * min(float(face[t].sum()), 6.0),
                (y[t] > y.min() + lie + 0.3).sum(), self.rim(np.concatenate([P[o][z <= lie, :2], P[o][(w > 0) & ~on, :2]]), P[:, :2].mean(0)),
                (w * (np.minimum(h, t0) + t1 * np.maximum(h - t0, 0))).sum(), (w * py).sum() + 0.5 * (w[on] * py[up[on]]).sum(), float((low & hi).any()), thin]



def ray_mesh(A):
    """Kaesten ueber einem Dreiecksfeld (n, 3, 3) float32 fuer schnelle Strahlentests: .hit(o, d) -> (t, Dreieck) oder None. None: kein Rust"""
    return R.RayMesh(A) if R is not None and A.dtype == np.float32 and A.flags.c_contiguous else None
