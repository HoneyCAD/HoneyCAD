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
    P = [np.asarray(V, float) @ M.T for V, _F in (A, B)]
    lo, hi = np.max([p[:, :2].min(0) for p in P], axis=0), np.min([p[:, :2].max(0) for p in P], axis=0)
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


def ray_mesh(A):
    """Kaesten ueber einem Dreiecksfeld (n, 3, 3) float32 fuer schnelle Strahlentests: .hit(o, d) -> (t, Dreieck) oder None. None: kein Rust"""
    return R.RayMesh(A) if R is not None and A.dtype == np.float32 and A.flags.c_contiguous else None
