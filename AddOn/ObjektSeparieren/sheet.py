# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - die Trennflaeche: ein glattes Hoehenfeld ueber der Ebene quer zur Steckrichtung. Damit gilt von selbst:
1. nichts verhakt sich beim Zusammenstecken (keine Hinterschneidung, keine Steilwand),
2. der Rand ist nie eine Messerschneide: die Flaeche verlaesst die Haut in der Winkelhalbierenden, beide Teile sind dort gleich kraeftig,
3. die Naht folgt der Falte, aber nicht jeder Fellstraehne: was feiner ist, als ein Drucker drucken kann, wird geglaettet,
4. ueber und unter der Flaeche bleibt genug Material.
Gerechnet wird wie eine duenne, gespannte Platte auf einem Gitter. Alles in echten mm."""
import numpy as np
from scipy import ndimage as ndi
from scipy import sparse as sp
from scipy.sparse import linalg as sla
from scipy.spatial import cKDTree

WAVE = 0.03                   # Steifigkeit der Platte: Wellen der Naht unter rund 3 mm werden geglaettet
CALM = 1.2                    # so weit (mm) reicht die Neigung am Rand nach innen, danach spannt sich die Flaeche flach
LEAN = np.tan(np.radians(50.0))       # steilste Neigung am Rand
STEEP = np.tan(np.radians(60.0))      # steilste Neigung innen
SKIN = 1.2                    # in diesem Umkreis (mm) wird die Richtung der Haut gemittelt
NEAR = 0.6                    # so weit reicht der Blick, wenn der Winkel der Kante beurteilt wird (mm)
THICK = 1.2                   # so viel Material (mm) bleibt ueber und unter der Flaeche, wo es geht
FREE = 1.0                    # so weit (mm) darf die Naht frei von der Falte abweichen, danach wird es immer teurer
FAR = 3.4                     # weiter als das weicht die Naht nie von der Falte ab (mm)
WHOLE = 0.15                  # lieber eine Straehne ganz lassen: so viel Abweichung (mm3) ist 1 mm kuerzere Naht wert
NODES = 9000


class Sheet:
    """Hoehenfeld: z = h(x, y) im Rahmen (o, u, v, d)"""

    def __init__(self, o, u, v, d, lo, s, H):
        self.o, self.u, self.v, self.d, self.lo, self.s, self.H = o, u, v, d, lo, s, H
        self.c = ndi.spline_filter(H, order=3, mode='nearest')
        self.ok = True                                            # liess sich die Naht darauf vernetzen?

    def flat(self, P):
        """Punkte -> (x, y), z"""
        Q = np.asarray(P, float) - self.o
        return np.stack([Q @ self.u, Q @ self.v], 1), Q @ self.d

    def at(self, A):
        return ndi.map_coordinates(self.c, ((A - self.lo) / self.s).T, order=3, mode='nearest', prefilter=False)

    def slope(self, A):
        e = 0.25 * self.s
        return np.stack([self.at(A + [e, 0]) - self.at(A - [e, 0]), self.at(A + [0, e]) - self.at(A - [0, e])], 1) / (2 * e)

    def lift(self, A, z):
        return self.o + A[:, :1] * self.u + A[:, 1:] * self.v + z[:, None] * self.d


def resample(P, step):
    d = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
    c = np.r_[0.0, np.cumsum(d)]
    n = max(int(np.ceil(c[-1] / step)), 16)
    t = np.linspace(0.0, c[-1], n, endpoint=False)
    Q = np.r_[P, P[:1]]
    return np.stack([np.interp(t, c, Q[:, i]) for i in range(3)], 1), c[-1] / n


def _mean_normal(C, N, Q, r):
    """Mittlere Richtung der Haut (Dreiecksmitten C, Normalen mal Flaeche N) im Umkreis r um jeden Punkt Q"""
    if not len(C):
        return np.zeros_like(Q)
    k = np.floor((C - C.min(0)) / (0.3 * r)).astype(np.int64)     # feine Netze: erst zu Klumpen zusammenfassen
    m = k.max(0) + 1
    _u, i = np.unique((k[:, 0] * m[1] + k[:, 1]) * m[2] + k[:, 2], return_inverse=True)
    n = np.bincount(i)
    C = np.stack([np.bincount(i, weights=C[:, j]) for j in range(3)], 1) / n[:, None]
    N = np.stack([np.bincount(i, weights=N[:, j]) for j in range(3)], 1)
    t = cKDTree(C)
    kk = min(40, len(C))
    d, j = t.query(Q, k=kk, workers=-1)
    d, j = d.reshape(len(Q), kk), j.reshape(len(Q), kk)
    w = np.maximum(1.0 - (d / r) ** 2, 0.0)
    w[:, 0] = np.maximum(w[:, 0], 1e-3)
    s = (N[j] * w[..., None]).sum(1)
    return s / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-12)


def sides(P, V, F, up):
    """Mittlere Richtung der Haut des Teils (up) und des Koerpers an den Randpunkten P, danach dasselbe im engen Umkreis (NEAR)"""
    lo, hi = V < P.min(0) - 2 * SKIN, V > P.max(0) + 2 * SKIN
    near = np.flatnonzero(~((lo[F[:, 0]] & lo[F[:, 1]] & lo[F[:, 2]]) | (hi[F[:, 0]] & hi[F[:, 1]] & hi[F[:, 2]])).any(1))
    A, x, t = V[F[near]], up[near], cKDTree(P)
    for turn in range(9):                                         # grobe Netze: grosse Dreiecke in der Naehe vierteln
        C = A.mean(1)
        r = np.sqrt(((A - C[:, None]) ** 2).sum(2).max(1))
        k = t.query(C, distance_upper_bound=1.6 * SKIN + r.max(initial=0.0), workers=-1)[0] < 1.6 * SKIN + r
        A, C, x, big = A[k], C[k], x[k], r[k] > 0.6 * NEAR
        if turn == 8 or not big.any():
            break
        B = A[big]
        M = 0.5 * (B + np.roll(B, -1, 1))                         # Mitten der Kanten 01, 12, 20
        A = np.concatenate([A[~big], np.stack([B[:, 0], M[:, 0], M[:, 2]], 1), np.stack([M[:, 0], B[:, 1], M[:, 1]], 1), np.stack([M[:, 2], M[:, 1], B[:, 2]], 1), M])
        x = np.concatenate([x[~big], np.tile(x[big], 4)])
    N = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    return tuple(_mean_normal(C[q], N[q], P, r) for r in (SKIN, NEAR) for q in (x, ~x))


def lean(P, d, ab):
    """Gewuenschte Neigung der Trennflaeche an den Randpunkten P: in Richtung der Winkelhalbierenden zwischen der Haut des Teils und der
    des Koerpers (ab = sides(...)). -> (Richtung in der Ebene (n, 3), Steigung dorthin, Vertrauen 0..1: 0 = die Falte liegt fast in der Trennflaeche)"""
    n = ab[0] + ab[1]
    k = max(1, int(round(0.8 / max(np.linalg.norm(P[1] - P[0]), 1e-6))))      # entlang der Naht beruhigen
    n = ndi.gaussian_filter1d(n, k, axis=0, mode='wrap')
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    h = n @ d
    q = n - h[:, None] * d
    ln = np.linalg.norm(q, axis=1)
    s = h / np.maximum(ln, 1e-6)
    sure = ndi.gaussian_filter1d(np.clip((75.0 - np.degrees(np.arctan(np.abs(s)))) / 15.0, 0.0, 1.0), k, mode='wrap')
    q = q / np.maximum(ln, 1e-9)[:, None]
    t = np.roll(P, -1, 0) - np.roll(P, 1, 0)                      # Kragen, der flach aufliegt: steil in den Koerper hinein, quer zur Naht
    o = np.cross(t, d)
    o *= 1.0 if (np.cross(P - P.mean(0), np.roll(P, -1, 0) - P.mean(0)) @ d).sum() > 0 else -1.0
    o = ndi.gaussian_filter1d(o / np.maximum(np.linalg.norm(o, axis=1, keepdims=True), 1e-9), k, axis=0, mode='wrap')
    q = sure[:, None] * q + (1.0 - sure[:, None]) * o
    return q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9), np.clip(s, -LEAN, LEAN), sure


def _ops(nx, ny, s):
    """Ableitungen auf dem Gitter"""
    def d1(n):
        return sp.diags([-np.ones(n - 1), np.ones(n - 1)], [0, 1], shape=(n - 1, n)) / s

    def d2(n):
        return sp.diags([np.ones(n - 2), -2 * np.ones(n - 2), np.ones(n - 2)], [0, 1, 2], shape=(n - 2, n)) / s ** 2
    I, J = sp.identity(nx), sp.identity(ny)
    return (sp.kron(d2(nx), J).tocsr(), sp.kron(I, d2(ny)).tocsr(), sp.kron(d1(nx), d1(ny)).tocsr(), sp.kron(d1(nx), J).tocsr(), sp.kron(I, d1(ny)).tocsr())


def _weights(A, lo, s, nx, ny):
    """Lineare Gewichte der vier Gitterpunkte je Punkt -> Matrix"""
    q = np.clip((A - lo) / s, 0, [nx - 1.001, ny - 1.001])
    i = q.astype(int)
    f = q - i
    r = np.arange(len(A))
    R, C, W = [], [], []
    for a in (0, 1):
        for b in (0, 1):
            R.append(r)
            C.append((i[:, 0] + a) * ny + i[:, 1] + b)
            W.append(np.where(a, f[:, 0], 1 - f[:, 0]) * np.where(b, f[:, 1], 1 - f[:, 1]))
    return sp.csr_matrix((np.concatenate(W), (np.concatenate(R), np.concatenate(C))), shape=(len(A), nx * ny))


def _room(sh, X, Y, H, m, dist, solid, up, g):
    """Material ueber und unter der Flaeche an den Gitterpunkten m -> Ziele (Hoehe) und wo sie gelten.
    solid, up = Wuerfel: Material der beiden Teile / davon das abgetrennte Teil"""
    i = np.flatnonzero(m)
    if not len(i):
        return i, np.zeros(0)
    A = np.stack([X.ravel()[i], Y.ravel()[i]], 1)
    h = H.ravel()[i]
    st = 0.5 * g.h
    K = int(np.ceil((THICK + 2.5) / st))
    k = np.arange(-K, K + 1) * st
    P = sh.lift(np.repeat(A, len(k), 0), (h[:, None] + k).ravel())
    J = np.rint((P - g.o) / g.h).astype(int)
    ok = ((J >= 0) & (J < np.array(solid.shape))).all(1)
    S, U = np.zeros(len(P), bool), np.zeros(len(P), bool)
    S[ok] = solid[J[ok, 0], J[ok, 1], J[ok, 2]]
    U[ok] = up[J[ok, 0], J[ok, 1], J[ok, 2]]
    S, U = S.reshape(len(i), -1), U.reshape(len(i), -1)
    hi, lo = S[:, K:], S[:, K::-1]
    big = K + 1
    first = lambda B: np.where(B.any(1), B.argmax(1), big)  # noqa: E731
    a, b = first(~hi) * st, first(~lo) * st                       # Material nach oben / unten
    r = np.arange(len(i))
    want, w = h.copy(), np.zeros(len(i), bool)
    on = S[:, K]
    need = np.minimum(np.minimum(THICK, 0.5 * (a + b)), dist.ravel()[i])
    t = on & (a < need)
    want[t], w[t] = h[t] - (need - a)[t], True
    t = on & (b < need)
    want[t], w[t] = h[t] + (need - b)[t], True
    x, y = first(hi), first(lo)                                   # Luft: gehoert die Haut drumherum ganz zu einem Teil, liegt die Flaeche falsch
    au = U[r, np.minimum(K + x, 2 * K)] & (x < big)
    bu = U[r, np.maximum(K - y, 0)] & (y < big)
    t = ~on & (x < big) & (y < big) & (au == bu)
    q = t & ~au
    want[q], w[q] = h[q] + x[q] * st + 0.6 * THICK, True
    q = t & au
    want[q], w[q] = h[q] - y[q] * st - 0.6 * THICK, True
    return i[w], want[w]


def fit(P, d, dirs=None, tilt=None, sure=None, solid=None, up=None, g=None, pad=None, exact=False, frame=None):
    """Trennflaeche durch die Naht P (n, 3), Steckrichtung d. dirs, tilt: Neigung am Rand (lean). solid, up, g: Wuerfel fuer die Materialstaerke.
    pad = (Mitte, Radius, Radius der Oeffnung): ebenes Feld fuer den Verbinder. exact: genau durch P, sonst geglaettet. -> Sheet"""
    import shapely
    u, v = frame(d)
    o = P.mean(0)
    Q = P - o
    A, z = np.stack([Q @ u, Q @ v], 1), Q @ d
    sure = np.ones(len(P)) if sure is None else np.maximum(sure, 0.6)
    seg = np.linalg.norm(np.roll(P, -1, 0) - P, axis=1)
    w = 0.5 * (seg + np.roll(seg, 1))
    lo, hi = A.min(0) - 4.5, A.max(0) + 4.5
    s = max(0.3, float(np.sqrt(np.prod(hi - lo) / NODES)))
    nx, ny = (np.ceil((hi - lo) / s).astype(int) + 1)
    X, Y = np.meshgrid(lo[0] + np.arange(nx) * s, lo[1] + np.arange(ny) * s, indexing='ij')
    poly = shapely.Polygon(A)
    if not poly.is_valid:
        poly = shapely.buffer(poly, 0)
        if poly.is_empty or poly.area < 0.5 * abs(shapely.Polygon(A).area):
            poly = shapely.MultiPoint(A).convex_hull
    shapely.prepare(poly)
    inside = shapely.contains_xy(poly, X.ravel(), Y.ravel()).reshape(nx, ny)
    dist = cKDTree(A).query(np.stack([X.ravel(), Y.ravel()], 1))[0].reshape(nx, ny)
    Dxx, Dyy, Dxy, Dx, Dy = _ops(nx, ny, s)
    ar = s * s
    lam = WAVE * max(1.0, (s / 0.45) ** 3)
    bend = (Dxx.T @ Dxx + Dyy.T @ Dyy + 2.0 * (Dxy.T @ Dxy)) * ar
    ix = (inside[1:] | inside[:-1]).ravel().astype(float)
    iy = (inside[:, 1:] | inside[:, :-1]).ravel().astype(float)
    pull = (Dx.T @ sp.diags(ix) @ Dx + Dy.T @ sp.diags(iy) @ Dy) * ar
    B = _weights(A, lo, s, nx, ny)
    G = None
    if dirs is not None:
        e = 0.5 * s
        t = np.stack([dirs @ u, dirs @ v], 1)
        G = (_weights(A + e * t, lo, s, nx, ny) - _weights(A - e * t, lo, s, nx, ny)) / (2 * e)
    fix = np.zeros(nx * ny)
    val = np.zeros(nx * ny)
    if pad is not None:
        c = np.array([(pad[0] - o) @ u, (pad[0] - o) @ v])
        k = np.hypot(X - c[0], Y - c[1])
        k = ((k <= pad[1] + 0.5 * s) & ((dist > 0.7) | (k <= pad[2]))).ravel()      # am Rand der Naht bestimmt die Haut, nicht der Verbinder
        fix[k], val[k] = 50.0 * ar, (pad[0] - o) @ d
    stiff, beta, rob = 1.0, np.full(len(z), 0.25), np.ones(len(z))
    edge = tuple(np.clip(np.rint((A - lo) / s).astype(int), 0, [nx - 1, ny - 1]).T)
    hold = np.zeros(nx * ny)
    aim = np.zeros(nx * ny)
    H = sh = None
    base = 400.0 if exact else 1.0
    for turn in range(9):
        W = sp.diags(base * w * rob)
        M = lam * stiff * bend + lam * stiff / CALM ** 2 * pull + B.T @ W @ B + sp.diags(fix + hold + 1e-9)
        rhs = B.T @ (base * w * rob * z) + fix * val + hold * aim
        if G is not None:
            g_ = sp.diags(beta * w * sure)
            M = M + G.T @ g_ @ G
            rhs = rhs + G.T @ (beta * w * sure * tilt)
        H = sla.splu(M.tocsc(), permc_spec='MMD_AT_PLUS_A', diag_pivot_thresh=0.0, options=dict(SymmetricMode=True)).solve(rhs).reshape(nx, ny)
        sh = Sheet(o, u, v, d, lo, s, H)
        more = False
        if not exact and turn < 4:                                # Ausreisser (einzelne Straehnen) ziehen die Naht nicht mit
            r = np.abs(B @ H.ravel() - z)
            q = 1.0 / np.maximum(1.0, r / 0.5)
            more = bool(np.abs(q - rob).max() > 0.05)
            rob = q
        gx, gy = np.gradient(H, s)
        steep = np.where(inside, np.hypot(gx, gy), 0.0)
        if inside.any() and turn < 7 and np.percentile(steep[inside], 98) > STEEP:
            if exact:                                             # nur dort nachgeben, wo es zu steil wird
                k = (ndi.maximum_filter(steep, 2 * int(np.ceil(1.5 / s)) + 1)[edge] > STEEP) & (beta > 0.02)
                beta[k] *= 0.5
                more = bool(k.any())
            else:
                stiff, beta, more = stiff * 1.6, beta * 0.5, True
        if solid is not None and turn < 7:
            m = inside & (dist > (1.0 if exact else 0.6 * g.h))   # am fertigen Rand bestimmt die Haut die Richtung
            if pad is not None:
                m &= (fix == 0).reshape(nx, ny)
            i, want = _room(sh, X, Y, H, m, dist, solid, up, g)
            hold = 0.97 * hold
            if len(i):
                more = more or bool(np.abs(want - H.ravel()[i]).max() > 0.5 * g.h)
                aim[i], hold[i] = want, 1.5 * ar
        if not more:
            break
    return sh


def scatter(T, n):
    """n zufaellige Punkte gleichmaessig auf den Dreiecken T (k, 3, 3) -> (Punkte, Oberflaeche)"""
    a = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    s, r = np.cumsum(a), np.random.default_rng(1)
    Q = T[np.minimum(np.searchsorted(s, r.random(n) * s[-1]), len(T) - 1)]
    u, v = np.sqrt(r.random(n))[:, None], r.random(n)[:, None]
    return Q[:, 0] * (1 - u) + Q[:, 1] * (u * (1 - v)) + Q[:, 2] * (u * v), float(s[-1] / 2)


def inward(sh, P):
    """Wohin laeuft die Flaeche an jeder Randkante P[i] -> P[i + 1] nach innen? -> Richtungen (n, 3)"""
    A = sh.flat(P)[0]
    e = np.roll(A, -1, 0) - A
    e /= np.maximum(np.linalg.norm(e, axis=1, keepdims=True), 1e-9)
    q = np.stack([-e[:, 1], e[:, 0]], 1) * (1.0 if (A[:, 0] * np.roll(A[:, 1], -1) - np.roll(A[:, 0], -1) * A[:, 1]).sum() > 0 else -1.0)
    g = sh.slope(0.5 * (A + np.roll(A, -1, 0)) + 0.15 * q)
    return q[:, :1] * sh.u + q[:, 1:] * sh.v + (g * q).sum(1)[:, None] * sh.d


def air(sh, P, solid, g):
    """Welcher Anteil der Flaeche innerhalb der Naht P laeuft durch Luft (Tasche zwischen Umhang und Brust)?"""
    import shapely
    A = sh.flat(P)[0]
    lo, hi = A.min(0), A.max(0)
    s = max(0.3, float(np.sqrt(np.prod(hi - lo) / 4000.0)))
    Q = np.stack(np.meshgrid(*[np.arange(a + s / 2, b, s) for a, b in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 2)
    Q = Q[shapely.contains_xy(shapely.buffer(shapely.Polygon(A), 0), Q[:, 0], Q[:, 1])] if len(Q) else Q
    if not len(Q):
        return 0.0
    J = np.rint((sh.lift(Q, sh.at(Q)) - g.o) / g.h).astype(int)
    ok = ((J >= 0) & (J < np.array(solid.shape))).all(1)
    ok[ok] = solid[J[ok, 0], J[ok, 1], J[ok, 2]]
    return float((~ok & (cKDTree(A).query(Q)[0] > 1.5 * g.h)).sum() / len(Q))


def inside(sh, P, step=0.3, most=6000):
    """Gleichmaessige Punkte auf der Flaeche innerhalb der Naht P -> (Punkte, Flaeche je Punkt)"""
    import shapely
    A = sh.flat(P)[0]
    lo, hi = A.min(0), A.max(0)
    s = max(step, float(np.sqrt(np.prod(hi - lo) / most)))
    Q = np.stack(np.meshgrid(*[np.arange(a + s / 2, b, s) for a, b in zip(lo, hi)], indexing='ij'), -1).reshape(-1, 2)
    Q = Q[shapely.contains_xy(shapely.buffer(shapely.Polygon(A), 0), Q[:, 0], Q[:, 1])] if len(Q) else Q
    if not len(Q):
        return np.zeros((0, 3)), np.zeros(0)
    return sh.lift(Q, sh.at(Q)), s * s * np.sqrt(1.0 + (sh.slope(Q) ** 2).sum(1))


def bulge(Q, a, skin):
    """Wie viel Stoff (mm3) steht aus der Figur heraus, weil die Trennflaeche in einer Kehle ausserhalb laeuft? Q, a = Punkte der Flaeche und
    ihr Anteil, skin = (Suchbaum, Punkte, Normalen) der Aussenhaut"""
    if not len(Q):
        return 0.0
    t, P, N = skin
    d, i = t.query(Q, workers=-1)
    h = ((Q - P[i]) * N[i]).sum(1)
    return float((a * np.where((h > 0.08) & (h > 0.35 * d), h, 0.0)).sum())


def shift(P, W, old, sh, r, sure, free=FREE):
    """Neue Trennung an den Punkten W des Netzes: > 0 ueber der Flaeche. Weit weg von der bisherigen Naht P (r = Weg dorthin ueber die
    Haut) und wo die Flaeche der Falte nicht folgen kann (sure = 0), gilt die alte Seite (old, bool)"""
    A, z = sh.flat(W)
    g = sh.slope(A)
    q = np.clip((z - sh.at(A)) / np.sqrt(1.0 + (g ** 2).sum(1)), -2.0, 2.0)
    keep = 3.0 * (1.0 - sure[cKDTree(P).query(W, workers=-1)[1]])
    return q + np.where(old, 1.0, -1.0) * (0.9 * np.maximum(r - free, 0.0) + keep)


def without(solid, g, plugs):
    """Wuerfel ohne die Loecher vorhandener Verbinder: dort darf keine neue Trennflaeche hindurch"""
    out = solid
    for p in plugs:
        r = p.a * 1.35 + p.tol + 0.5
        L = p.depth + 1.0
        lo = np.maximum(np.floor((p.c - r - L - g.o) / g.h).astype(int), 0)
        hi = np.minimum(np.ceil((p.c + r + L - g.o) / g.h).astype(int) + 1, solid.shape)
        if (hi <= lo).any():
            continue
        I = np.stack(np.meshgrid(*[np.arange(a, b) for a, b in zip(lo, hi)], indexing='ij'), -1)
        q = I * g.h + g.o - p.c
        s = q @ p.d
        m = (np.linalg.norm(q - s[..., None] * p.d, axis=-1) < r) & (s > (-L if p.kind != 'body' else 0)) & (s < (L if p.kind != 'part' else 0))
        if m.any():
            out = out.copy() if out is solid else out
            out[tuple(slice(a, b) for a, b in zip(lo, hi))] &= ~m
    return out
