# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - die Oberflaeche verstehen: Rillen und Kanten (Grenzen zum Fuellen), Teilflaechen, Erhabenes und Vertieftes.

Grenzen: Auf einem feinen Netz ist der Winkel zwischen zwei Nachbardreiecken ueberall klein - die Kantenerkennung der Slicer (Winkel von
Dreieck zu Dreieck) laeuft dort durch jede Rille hindurch. Darum wird hier gemessen, wie stark sich die Flaeche auf WIDTH mm Breite dreht:
Kruemmung je Ecke (Kotangens-Laplace, leicht geglaettet, unabhaengig von der Netzfeinheit) mal Breite. Nach innen gebogene Stellen (Rillen,
Fuss einer Verzierung) sind Grenzen, nach aussen gebogene (runde Ruecken) nicht. Auf groben Netzen (Wuerfel, Text) zaehlt der Winkel an der
Kante selbst, dort auch nach aussen.

Teilflaechen: zusammenhaengende Dreiecke ohne Grenze dazwischen; die schmalen Grenzstreifen wachsen danach der naechsten Teilflaeche zu,
bis sich zwei Flaechen in der Rille treffen (wie Wasserscheiden)."""
import numpy as np

WIDTH = 0.5                  # mm: auf dieser Breite wird die Drehung der Flaeche gemessen
SMOOTH = 0.10                # mm: so weit wird vorher geglaettet (Netzrauschen)
RELIEF = 1.0                 # mm: Erhabenes/Vertieftes gegen eine so weit geglaettete Flaeche (feine Muster an Figuren)
GAP = 0.6                    # mm: so breite Luecken in einer Rille werden geschlossen
TEETH = 0.15                 # mm: so weit werden Grenzen IN einer Rille geglaettet (nur die Zacken des Netzes)
HARD = 28.0                  # Grad: ab hier ist eine einzelne nach aussen gebogene Netzkante eine Grenze


class Laplace:
    """Kotangens-Laplace des geschweissten Netzes: L (n, n) mit L x = sum w (x_i - x_j), Flaeche je Ecke"""

    def __init__(self, P, F):
        from scipy.sparse import coo_matrix
        n = len(P)
        A = P[F]
        I, J, W = [], [], []
        ar = np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
        for k in range(3):
            a, b, c = A[:, k], A[:, (k + 1) % 3], A[:, (k + 2) % 3]
            cot = ((a - c) * (b - c)).sum(1) / np.maximum(ar, 1e-12)
            cot = np.clip(cot, 0.02, 20.0) * 0.5                  # nie negativ: stabil auch bei schlechten Dreiecken
            i, j = F[:, k], F[:, (k + 1) % 3]
            I += [i, j]
            J += [j, i]
            W += [cot, cot]
        I, J, W = np.concatenate(I), np.concatenate(J), np.concatenate(W)
        self.W = coo_matrix((W, (I, J)), shape=(n, n)).tocsr()
        self.d = np.asarray(self.W.sum(1)).ravel()
        self.area = np.maximum(np.bincount(F.ravel(), weights=np.repeat(ar / 6.0, 3), minlength=n), 1e-9)

    def lap(self, X):
        return (self.d[:, None] * X if X.ndim == 2 else self.d * X) - self.W @ X

    def smooth(self, X, s, it=60, tol=1e-3):
        """(Flaeche + s^2 L) Y = Flaeche X: glaettet auf die Laenge s (mm), egal wie fein das Netz ist (CG mit Diagonale)"""
        X = np.asarray(X, dtype=np.float64)
        one = X.ndim == 1
        if one:
            X = X[:, None]
        a, s2 = self.area[:, None], s * s
        M = 1.0 / (self.area + s2 * self.d)[:, None]
        op = lambda v: a * v + s2 * (self.d[:, None] * v - self.W @ v)
        Y = X.copy()
        R = a * X - op(Y)
        Z = M * R
        Q = Z.copy()
        rz = (R * Z).sum(0)
        r0 = np.maximum((R * Z).sum(0), 1e-30)
        for _ in range(it):
            AQ = op(Q)
            al = rz / np.maximum((Q * AQ).sum(0), 1e-300)
            Y += al * Q
            R -= al * AQ
            Z = M * R
            r2 = (R * Z).sum(0)
            if (r2 <= tol * tol * r0).all():
                break
            Q = Z + (r2 / np.maximum(rz, 1e-300)) * Q
            rz = r2
        return Y[:, 0] if one else Y


def vertex_normals(P, F):
    c = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    N = np.stack([np.bincount(F.ravel(), weights=np.repeat(c[:, i], 3), minlength=len(P)) for i in range(3)], 1)
    return N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-300)


class Surface:
    """Messwerte der Oberflaeche eines PaintMesh (Stand beim Anlegen; Teilstuecke erben ueber mesh.carry)"""

    def __init__(self, mesh, stop=None):
        stop = stop or (lambda: None)
        self.mesh = mesh
        self.n = n = mesh.n
        F, P = mesh.F[:n], mesh.P[:mesh.nv].copy()
        self.F = F.copy()
        self.L = Laplace(P, self.F)
        stop()
        Ps = self.L.smooth(P, SMOOTH, 20)
        stop()
        Nv = vertex_normals(Ps, self.F)
        H2 = (self.L.lap(Ps) * Nv).sum(1) / self.L.area           # 2 x mittlere Kruemmung (1/mm): > 0 nach aussen, < 0 Rille
        fine = np.minimum(1.0, (WIDTH * WIDTH) / np.maximum(self.L.area, 1e-12) / 4.0)      # grobe Ecken: hier zaehlt nur der Kantenwinkel
        self.turn = np.degrees(H2 * WIDTH) * fine                 # Drehung der Flaeche auf WIDTH mm (Grad)
        self.Ps = P
        t1, t2, e = mesh.pairs()
        N = mesh.N[:n, :3]
        a, b = self.F[t1, e], self.F[t1, (e + 1) % 3]
        dot = np.clip((N[t1] * N[t2]).sum(1), -1.0, 1.0)
        ang = np.degrees(np.arccos(dot))
        c2 = mesh.centers(t2) - P[a]
        concave = (c2 * N[t1]).sum(1) > 0                         # Nachbar liegt ueber der eigenen Ebene: Innenkante
        self.t1, self.t2 = t1, t2
        self.len = np.linalg.norm(P[b] - P[a], axis=1)
        va, vb = -np.minimum(self.turn[a], 0.0), -np.minimum(self.turn[b], 0.0)
        # kurze Kante: ein Ende in der Rille genuegt; lange Kante (Sockel an feiner Figur): dort zaehlt der Winkel an ihr selbst
        v = np.where(self.len > WIDTH, np.minimum(va, vb) * np.clip(2.0 - self.len / WIDTH, 0.0, 1.0), np.maximum(va, vb))
        self.groove = np.maximum(v, np.where(concave, ang, 0.0))  # Grad, nur nach innen
        self.ridge = np.where(concave, 0.0, ang)                  # Grad, nur nach aussen, Winkel an der Kante selbst
        self._relief = None

    def relief(self, scale=RELIEF):
        """Hoehe ueber der (auf scale mm) geglaetteten Flaeche je Dreieck in mm: > 0 erhaben, < 0 vertieft. Geglaettet wird auf einem
        groben Netz (Ecken in Zellen von scale/4 zusammengefasst, getrennt nach Blickrichtung - duenne Waende bleiben zwei Flaechen)"""
        if self._relief is None or self._relief[0] != scale:
            P, F = self.Ps, self.F
            N = vertex_normals(P, F)
            q = np.floor((P - P.min(0)) / (scale / 4.0)).astype(np.int64)
            side = np.argmax(np.abs(N), 1) * 2 + (N[np.arange(len(N)), np.argmax(np.abs(N), 1)] > 0)
            key = ((q[:, 0] << 40) | (q[:, 1] << 20) | q[:, 2]) * 6 + side
            _u, c = np.unique(key, return_inverse=True)
            c = c.ravel()
            w = self.L.area
            sw = np.bincount(c, weights=w)
            C = np.stack([np.bincount(c, weights=w * P[:, k]) for k in range(3)], 1) / sw[:, None]
            Fc = c[F]
            Fc = Fc[(Fc[:, 0] != Fc[:, 1]) & (Fc[:, 1] != Fc[:, 2]) & (Fc[:, 0] != Fc[:, 2])]
            if len(Fc) < 4:
                h = np.zeros(len(P))
            else:
                Lc = Laplace(C, Fc)
                S = Lc.smooth(C, scale, 120, 1e-3)
                Nc = vertex_normals(S, Fc)
                h = ((P - S[c]) * Nc[c]).sum(1)
                # runde Koerper schrumpfen beim Glaetten ueberall gleich: diesen langsam veraenderlichen Anteil abziehen, sonst gaelte
                # eine ganze Kugel als erhaben
                h -= Lc.smooth(np.bincount(c, weights=w * h) / sw, 2.5 * scale, 200, 1e-3)[c]
                h = self.L.smooth(h, SMOOTH * 1.5, 12, 1e-2)
            self._relief = (scale, h[F].mean(1))
        return self._relief[1]


def _geo(n, src, edges, limit):
    """Weg auf der Oberflaeche (mm, ueber die Mitten benachbarter Dreiecke) von den Dreiecken mit src = Anfangswert (inf = keiner) aus, bis
    limit. edges = (i, j, Laenge), beide Richtungen"""
    from scipy.sparse import csr_matrix
    i, j, w = edges
    d = src.copy()
    act = np.nonzero(np.isfinite(d))[0]
    if not len(act):
        return d
    k = np.arange(len(i))
    A = csr_matrix((k, (i, k)), shape=(n, max(len(i), 1)))        # Kanten nach Anfang sortiert: je Runde nur die der neuen Dreiecke
    ptr, ix = A.indptr.astype(np.int64), A.indices
    for _ in range(400):
        c = ptr[act + 1] - ptr[act]
        e = ix[np.repeat(ptr[act] - np.r_[0, np.cumsum(c)[:-1]], c) + np.arange(int(c.sum()))]
        je = j[e]
        v = np.repeat(d[act], c) + w[e]
        m = (v < d[je]) & (v <= limit)
        if not m.any():
            break
        je, v = je[m], v[m]
        o = np.argsort(-v, kind='stable')                         # der kleinste Wert kommt zuletzt und bleibt
        d[je[o]] = v[o]
        act = np.unique(je)
    return d


def _comps(n, t1, t2):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    return connected_components(coo_matrix((np.ones(len(t1), np.int8), (t1, t2)), shape=(n, n)), directed=False)


def _grow(lb, t1, t2, cost, steps):
    """Dreiecke ohne Nummer (-1) wachsen der Nachbarflaeche ueber die schwaechste Grenze zu"""
    for lim in steps:
        e = np.nonzero(cost <= lim)[0]
        for _ in range(400):
            m = (lb[t1[e]] < 0) != (lb[t2[e]] < 0)
            if not m.any():
                break
            q = e[m]
            x = np.where(lb[t1[q]] < 0, t1[q], t2[q])
            y = np.where(lb[t1[q]] < 0, t2[q], t1[q])
            o = np.lexsort((cost[q], x))
            x, y = x[o], y[o]
            f = np.r_[True, x[1:] != x[:-1]]
            lb[x[f]] = lb[y[f]]
            e = e[(lb[t1[e]] < 0) | (lb[t2[e]] < 0)]
    return lb


def smooth_labels(sf, lb, s, rounds=24, hold=10.0, outer=None):
    """Ausgefranste Grenzen glaetten: Die Nummern werden als Anteile ueber s mm verwischt, jedes Dreieck bekommt die staerkste. Ueber Rillen
    hinweg wird nicht verwischt (hold = Grad) - dort bleibt die Grenze genau liegen. outer = dasselbe fuer Aussenkanten (sonst wie hold). Nur
    nahe an Grenzen gerechnet."""
    from scipy.sparse import coo_matrix, diags
    n = sf.n
    t1, t2 = sf.t1, sf.t2
    lb = np.asarray(lb, dtype=np.int64)
    C = sf.mesh.C
    dl = np.maximum(np.linalg.norm(C[t1] - C[t2], axis=1), 1e-6)
    diff = lb[t1] != lb[t2]
    outer = hold if outer is None else outer
    soft = diff & (sf.groove < 2.0 * hold) & (sf.ridge * 0.5 < 2.0 * outer)
    if s <= 0 or not soft.any():
        return lb
    src = np.full(n, np.inf)
    src[t1[soft]] = src[t2[soft]] = 0.0
    e2 = (np.concatenate([t1, t2]), np.concatenate([t2, t1]), np.concatenate([dl, dl]))
    near = np.isfinite(_geo(n, src, e2, 3.0 * s))
    idx = np.nonzero(near)[0]
    pos = np.full(n, -1, np.int64)
    pos[idx] = np.arange(len(idx))
    e = near[t1] & near[t2]
    a, b = pos[t1[e]], pos[t2[e]]
    w = sf.len[e] / dl[e] * np.exp(-(sf.groove[e] / hold) ** 2 - (sf.ridge[e] / (3 * outer)) ** 2) * s * s
    m = len(idx)
    ar = sf.mesh.N[idx, 3]
    W = coo_matrix((np.r_[w, w], (np.r_[a, b], np.r_[b, a])), shape=(m, m)).tocsr()
    d = np.asarray(W.sum(1)).ravel()
    u, li = np.unique(lb[idx], return_inverse=True)
    li = li.ravel()
    X0 = coo_matrix((np.ones(m, np.float64), (np.arange(m), li)), shape=(m, len(u))).tocsr()
    den = diags(1.0 / np.maximum(ar + d, 1e-12))
    X0 = (den @ diags(ar) @ X0).tocsr()
    W = (den @ W).tocsr()
    X = X0.copy()
    for k in range(rounds):
        X = (X0 + W @ X).tocsr()
        if k % 6 == 5:                                            # winzige Anteile weglassen (bleibt klein und schnell)
            X.data[X.data < 1e-4] = 0.0
            X.eliminate_zeros()
    X = X.tocsr()                                                 # staerkste Nummer je Zeile (argmax von scipy laeuft Zeile fuer Zeile)
    row = np.repeat(np.arange(m), np.diff(X.indptr))
    o = np.lexsort((-X.indices, X.data, row))
    last = np.r_[row[o][1:] != row[o][:-1], True] if len(o) else np.zeros(0, bool)
    best = np.zeros(m, np.int64)
    best[row[o][last]] = X.indices[o][last]
    out = lb.copy()
    out[idx] = u[best]
    return out


def _merge(sf, lb, cost, gap, rounds=8):
    """Zu viel Getrenntes wieder verbinden. Zwischen zwei Nachbarflaechen zaehlt die offene Laenge ihrer Grenze (ohne Rille). Ist sie fast so
    breit wie die breitere der beiden, gehoeren sie zusammen (ein Streifen, der quer zerfallen ist). Eine schmale Oeffnung an einer
    breiten Flaeche trennt weiter (dort liefe sonst Farbe aus). Splitter ohne eigene Rille gehen an den Nachbarn, zu dem sie am
    weitesten offen sind."""
    t1, t2, ln = sf.t1, sf.t2, sf.len
    ar = sf.mesh.N[:sf.n, 3]
    _u, lb = np.unique(lb, return_inverse=True)
    lb = lb.ravel().astype(np.int64)
    for _ in range(rounds):
        n = int(lb.max()) + 1
        a, b = lb[t1], lb[t2]
        e = a != b
        a, b, l_, c = np.minimum(a, b)[e], np.maximum(a, b)[e], ln[e], cost[e]
        area = np.bincount(lb, weights=ar, minlength=n)
        per = np.bincount(a, weights=l_, minlength=n) + np.bincount(b, weights=l_, minlength=n)
        w = 2.0 * area / np.maximum(per, 1e-9)                     # mittlere Breite (Streifen: seine Breite)
        key, inv = np.unique(a * n + b, return_inverse=True)
        inv = inv.ravel()
        x, y = key // n, key % n
        # schmale Flaechen (Grund zwischen zwei Streifen): Querrisse sind viel schwaecher als die Raender links und rechts - sie trennen nicht
        mc = (np.bincount(a, weights=l_ * np.minimum(c, 50), minlength=n) + np.bincount(b, weights=l_ * np.minimum(c, 50), minlength=n)) / np.maximum(per, 1e-9)
        mc[w > 2.0 * gap] = 0.0
        lim = np.maximum(0.8, 0.25 * np.minimum(mc[x], mc[y]))
        op = np.bincount(inv, weights=l_ * (c < lim[inv]))
        wide = np.maximum(w[x], w[y])
        join = op >= np.maximum(0.85 * wide, 0.5 * gap)
        small = np.where(area[x] <= area[y], x, y)
        chip = (op >= 0.35 * per[small]) & ((area[small] < 1.2) | (w[small] < 0.6 * gap))
        root = np.arange(n)
        o = np.nonzero(chip & ~join)[0]                           # Splitter: nur an EINEN Nachbarn
        if len(o):
            o = o[np.lexsort((op[o], small[o]))]
            last = np.r_[small[o][1:] != small[o][:-1], True]
            o = o[last]
            join[o] = True
        if not join.any():
            break
        _k, root = _comps(n, x[join], y[join])
        lb = root[lb].astype(np.int64)
    return lb


def _narrow(sf, ci, cand, d, near=0.35, wide=1.6, side=0.4, r=0.5):
    """Dreiecke (aus cand), deren Farbgrenze auf ihrer Seite gleich die naechste gegenueber hat: schmaler Grund zwischen zwei Verzierungen,
    duenner Steg. Die Grenzpunkte werden oertlich als Gerade genaehert; gesucht wird quer dazu. -> bool je Dreieck"""
    from scipy.spatial import cKDTree
    n, t1, t2 = sf.n, sf.t1, sf.t2
    C, N = sf.mesh.C[:n], sf.mesh.N[:n, :3]
    out = np.zeros(n, bool)
    M = 0.5 * (C[t1[d]] + C[t2[d]])
    c1, c2 = ci[t1[d]], ci[t2[d]]
    V = C[t2[d]] - C[t1[d]]
    Q = N[t1[d]] + N[t2[d]]
    Q /= np.maximum(np.linalg.norm(Q, axis=1), 1e-9)[:, None]
    lo, hi = np.minimum(c1, c2), np.maximum(c1, c2)
    _u, f = np.unique(np.c_[np.floor(M / 0.1).astype(np.int64), lo, hi], axis=0, return_index=True)       # ausduennen
    M, V, Q, a, b, lo, hi = M[f], V[f], Q[f], c1[f], c2[f], lo[f], hi[f]
    m = len(f)
    tr = cKDTree(M)
    pr = tr.sparse_distance_matrix(tr, wide, output_type='coo_matrix')
    i, j, w = pr.row, pr.col, pr.data
    own = (w < r) & ((Q[i] * Q[j]).sum(1) > 0.0) & (lo[i] == lo[j]) & (hi[i] == hi[j])
    oi, oj = np.r_[i[own], np.arange(m)], np.r_[j[own], np.arange(m)]
    add = lambda x: np.stack([np.bincount(oi, weights=x[:, k], minlength=m) for k in range(3)], 1)
    mid = add(M[oj]) / np.bincount(oi, minlength=m)[:, None]
    X = M[oj] - mid[oi]
    T = np.zeros((m, 3, 3))
    np.add.at(T, oi, X[:, :, None] * X[:, None, :])
    u = np.linalg.eigh(T)[1][:, :, 2]                             # Richtung der Grenze
    dx = add(V[oj] * np.where(a[oj] == a[oi], 1.0, -1.0)[:, None])     # quer, von Farbe a nach Farbe b
    nm = add(Q[oj])
    nm /= np.maximum(np.linalg.norm(nm, axis=1), 1e-9)[:, None]
    dx -= (dx * u).sum(1)[:, None] * u
    dx -= (dx * nm).sum(1)[:, None] * nm
    dx /= np.maximum(np.linalg.norm(dx, axis=1), 1e-9)[:, None]
    q = M[j] - mid[i]
    per = (q * dx[i]).sum(1)
    ok = np.abs((q * u[i]).sum(1)) < side
    has = lambda g, c: np.bincount(i[ok & g & ((a[j] == c[i]) | (b[j] == c[i]))], minlength=m) > 0
    fb, fa = has(per > near, b), has(per < -near, a)
    z = np.nonzero(cand)[0]
    if len(z):
        k = tr.query(C[z])[1]
        out[z] = np.where(ci[z] == a[k], fa[k], np.where(ci[z] == b[k], fb[k], True))
    return out


def settle(sf, ci, reach=1.1, low=8.0, teeth=TEETH):
    """Farbgrenzen sauber in ihre Rille legen (seit 0.1.3; Nutzer am Anubis: „an goldstellen teilweise blau“). Verschieben darf sich eine Grenze nur
    innerhalb der Hohlkehle, in der sie liegt (Biegung nach innen ab low Grad), hoechstens reach mm; darin sucht ein Minimalschnitt EINE
    durchgehende, kurze Linie entlang der staerksten Biegung (auf 0,2 mm geglaettet: zwei Knicke mit flachem Grund dazwischen verschmelzen,
    die Linie liegt in ihrer Mitte). Schmaler Grund zwischen zwei Verzierungen und duenne Stege bleiben unberuehrt (_narrow). Danach werden
    die Zacken der Netzdreiecke geglaettet. -> neue Farbnummern
    Die Teilflaechen selbst (segments) bleiben, wie sie sind: ihre Grenze liegt manchmal an einem der beiden Knicke - dort umzubauen riss
    schmale Rillen auf (Nutzer am Testfenster: „blau ist korrekt dann wird es kurz gold dann wieder blau“).
    (Verworfen: tiefste Linie des Reliefs - frass die Kreuze auf der Brust; Rillengrund ganz einer Vorrangfarbe - Stufen und Kleckse.)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, maximum_flow
    ci = np.asarray(ci, dtype=np.int64)
    n, t1, t2 = sf.n, sf.t1, sf.t2
    d = ci[t1] != ci[t2]
    if not d.any():
        return ci.copy()
    C = sf.mesh.C[:n]
    dl = np.linalg.norm(C[t1] - C[t2], axis=1)
    k = -sf.L.smooth(sf.turn, 0.2, 15, 1e-2)[sf.F].mean(1)
    con = k >= low
    same = ~d & con[t1] & con[t2]
    src = np.full(n, np.inf)
    src[t1[d]] = src[t2[d]] = 0.0
    src[~con] = np.inf
    E = (np.r_[t1[same], t2[same]], np.r_[t2[same], t1[same]], np.r_[dl[same], dl[same]])
    free = np.isfinite(_geo(n, src, E, reach)) & con
    free &= ~_narrow(sf, ci, free, d)
    cap = sf.len / (1.0 + (np.maximum(0.5 * (k[t1] + k[t2]), 0.0) / 20.0) ** 2) * 1e5
    new = ci.copy()
    for a, b in np.unique(np.sort(np.stack([ci[t1[d]], ci[t2[d]]], 1), axis=1), axis=0):
        T = (ci == a) | (ci == b)
        f = free & T
        idx = np.nonzero(f)[0]
        m = len(idx)
        if m < 3:
            continue
        e = np.nonzero((f[t1] | f[t2]) & T[t1] & T[t2])[0]
        pos = np.full(n, -1, np.int64)
        pos[idx] = np.arange(m)
        S, Q = m, m + 1                                           # feste Nachbarn: Farbe a = Quelle, b = Senke
        at = lambda t: np.where(f[t], pos[t], np.where(ci[t] == a, S, Q))
        i, j, c = at(t1[e]), at(t2[e]), np.maximum(cap[e], 1.0)
        q = i != j
        i, j, c = i[q], j[q], c[q]
        # nur zusammenhaengende Stuecke, die beide Farben beruehren, koennen eine Grenze haben
        inn = (i < m) & (j < m)
        nc, comp = _comps(m, i[inn], j[inn])
        hit = lambda z: np.bincount(comp[np.r_[i[(j == z) & (i < m)], j[(i == z) & (j < m)]]], minlength=nc) > 0
        ok = (hit(S) & hit(Q))[comp]
        if not ok.any():
            continue
        c = c.astype(np.int32)
        g = coo_matrix((np.r_[c, c], (np.r_[i, j], np.r_[j, i])), shape=(m + 2, m + 2)).tocsr()
        r = g - maximum_flow(g, S, Q).flow
        r.data[r.data < 0] = 0
        r.eliminate_zeros()
        left = np.zeros(m + 2, bool)
        left[breadth_first_order(r, S, directed=True, return_predecessors=False)] = True
        new[idx[ok]] = np.where(left[:m], a, b)[ok]
    sm = smooth_labels(sf, new, teeth, 12, 1e3, 10.0) if teeth > 0 else new
    src[:] = np.inf                                               # glaetten nur an Grenzen in Rillen (freihaendig Gemaltes bleibt)
    d = new[t1] != new[t2]
    g_ = d & (sf.groove >= low)
    src[t1[g_]] = src[t2[g_]] = 0.0
    z = np.isfinite(_geo(n, src, (np.r_[t1, t2], np.r_[t2, t1], np.r_[dl, dl]), 3.0 * max(teeth, 1e-6)))
    return np.where(z, sm, new)


def _thin(sf, ci, d, w):
    """Dreiecke, deren Farbflaeche hier schmaler als rund 2 w ist (duenne Linie, Kreuzarm, spitzes Ende): Von keiner Stelle aus zu erreichen, die
    tiefer als w in der Farbe liegt. Ecken und Zacken breiter Flaechen gehoeren nicht dazu. -> bool je Dreieck"""
    n, t1, t2 = sf.n, sf.t1, sf.t2
    C = sf.mesh.C[:n]
    dl = np.linalg.norm(C[t1] - C[t2], axis=1)
    k = ~d
    E = (np.r_[t1[k], t2[k]], np.r_[t2[k], t1[k]], np.r_[dl[k], dl[k]])
    src = np.full(n, np.inf)
    src[t1[d]] = src[t2[d]] = 0.5 * dl[d].mean()
    near = _geo(n, src, E, 3.0 * w + 0.5)
    deep = np.isfinite(near) & (near >= w)
    back = _geo(n, np.where(deep, 0.0, np.inf), E, w + 0.25)
    return np.isfinite(near) & ~np.isfinite(back)


def border_field(sf, ci, blur, hard=35.0, only=None):
    """Glatte Farbgrenzen vorbereiten: Anteil jeder Farbe an jeder Ecke, ueber blur mm (Standardabweichung) verwischt. Wo zwei Farben gleich
    stark sind, liegt die glatte Grenze - quer durch die Dreiecke, nicht auf ihren Kanten. Nur nahe an Grenzen gerechnet. Grenzen auf
    scharfen Modellkanten (ab hard Grad) bleiben genau dort. only = Dreiecke, in deren Naehe gearbeitet wird (sonst ueberall). -> (Farben, Anteile je Ecke, ok = Ecken, um die geschnitten werden darf) oder None"""
    n, F, P = sf.n, sf.F, sf.Ps
    nv = len(P)
    ci = np.asarray(ci, dtype=np.int64)
    d = ci[sf.t1] != ci[sf.t2]
    if not d.any():
        return None
    a, b = F[:, [0, 1, 2]].ravel(), F[:, [1, 2, 0]].ravel()
    lo, hi = np.full(nv, 1 << 40), np.full(nv, -1)
    np.minimum.at(lo, F.ravel(), np.repeat(ci, 3))
    np.maximum.at(hi, F.ravel(), np.repeat(ci, 3))
    rim = (hi > lo) & (hi >= 0)                                   # Ecken mit mehr als einer Farbe
    ln = np.linalg.norm(P[a] - P[b], axis=1)
    edges = (np.r_[a, b], np.r_[b, a], np.r_[ln, ln])
    near = np.isfinite(_geo(nv, np.where(rim, 0.0, np.inf), edges, 4.0 * blur))
    tri = np.nonzero(near[F].any(1))[0]
    vs, G = np.unique(F[tri], return_inverse=True)
    G = G.reshape(-1, 3)
    Q = P[vs]
    u, li = np.unique(ci[tri], return_inverse=True)
    X = np.zeros((len(vs), len(u)))
    T = Q[G]
    for k in range(3):                                            # Gewicht: Winkel des Dreiecks an der Ecke
        x, y = T[:, (k + 1) % 3] - T[:, k], T[:, (k + 2) % 3] - T[:, k]
        w = np.arccos(np.clip((x * y).sum(1) / np.maximum(np.linalg.norm(x, axis=1) * np.linalg.norm(y, axis=1), 1e-12), -1.0, 1.0))
        X += np.bincount(G[:, k] * len(u) + li.ravel(), weights=w, minlength=X.size).reshape(X.shape)
    X /= np.maximum(X.sum(1, keepdims=True), 1e-12)
    X0 = X

    def soft(X, b, L):                                            # drei Durchgaenge: fast Gauss. Letzte Farbe = Rest auf 1
        Y = X[:, :-1]
        for _ in range(3):
            Y = L.smooth(Y, b / np.sqrt(6.0), 60, 1e-3)
        return np.c_[Y, 1.0 - Y.sum(1)]
    X = soft(X0, blur, Laplace(Q, G))
    thin = _thin(sf, ci, d, 1.5 * blur)                           # schmale Formen frisst starkes Verwischen auf: dort nur halb so weit
    if thin.any():
        src = np.full(nv, np.inf)
        src[F[thin].ravel()] = 0.0
        D = _geo(nv, src, edges, 3.0 * blur)[vs]
        g = np.isfinite(D)
        H = G[g[G].any(1)]                                        # nur dort gerechnet
        q, H = np.unique(H, return_inverse=True)
        m = np.clip(1.0 - (np.where(g[q], D[q], 1e9) - blur) / (2.0 * blur), 0.0, 1.0)[:, None]
        X[q] = X[q] * (1.0 - m) + soft(X0[q], 0.5 * blur, Laplace(Q[q], H.reshape(-1, 3))) * m
    # scharfe Kanten des Modells: Grenze bleibt auf der Kante
    N = sf.mesh.N[:n, :3]
    e = np.nonzero(d)[0]
    e = e[(N[sf.t1[e]] * N[sf.t2[e]]).sum(1) < np.cos(np.radians(hard))]
    hold = np.zeros(nv, bool)
    if len(e):
        A, B = F[sf.t1[e]], F[sf.t2[e]]
        for k in range(3):
            hold[A[:, k][(A[:, k:k + 1] == B).any(1)]] = True
        h = hold[vs]
        X[h] = (X0[h] > 1e-9) / np.maximum((X0[h] > 1e-9).sum(1, keepdims=True), 1)
    # wie weit liegt die heutige Grenze neben der glatten?
    big = np.zeros(nv)                                            # laengste Kante je Ecke: auf grobem Netz (Wuerfel) sagt das Verwischen nichts
    np.maximum.at(big, a, ln)
    np.maximum.at(big, b, ln)
    fine = big <= 3.0 * blur
    r = rim[vs] & ~hold[vs] & fine[vs]
    o = np.argsort(-X0, axis=1)[:, :2] if len(u) > 1 else np.zeros((len(vs), 2), np.int64)
    i = np.arange(len(vs))
    dev = np.where(r, np.abs(X[i, o[:, 0]] - X[i, o[:, 1]]) * blur / 0.8, 0.0)
    rough = np.full(nv, np.inf)
    bad = dev > 0.03
    if only is not None:
        src = np.full(nv, np.inf)
        src[F[only].ravel()] = 0.0
        bad &= np.isfinite(_geo(nv, src, edges, 2.0 * blur))[vs]
    rough[vs[bad]] = 0.0
    ok = np.isfinite(_geo(nv, rough, edges, 4.0 * blur))
    inner = np.zeros(nv, bool)                                    # ausserhalb des gerechneten Bereichs ist nichts bekannt
    inner[vs] = True
    out = np.zeros((nv, len(u)))
    out[vs] = X
    return u, out, ok & inner & fine


def segments(sf, level=15.0, hard=HARD, min_area=0.15, gap=GAP, stop=None):
    """Teilflaechen -> (Nummer je Dreieck 0.., Flaeche je Nummer), groesste zuerst. level = Grad, ab dem eine Rille trennt (klein = mehr
    Teilflaechen), hard = Grad, ab dem eine Aussenkante trennt (180 = nie), gap = mm: so breite Luecken in einer Grenze gelten als
    geschlossen (sonst laeuft die Farbe durch eine offene Ecke der Verzierung in die Nachbarflaeche)"""
    stop = stop or (lambda: None)
    n = sf.n
    ar = sf.mesh.N[:n, 3]
    t1, t2 = sf.t1, sf.t2
    cost = np.maximum(sf.groove / max(level, 1e-3), sf.ridge / max(hard, 1e-3))
    ok = cost < 1.0
    nc, comp = _comps(n, t1[ok], t2[ok])
    lb = comp.astype(np.int64)
    stop()
    if gap > 0 and not ok.all():
        # Luecken schliessen: was naeher als gap/2 an einer Grenze liegt, trennt vorerst mit; uebrig bleiben Kerne. Flaechen, die dabei
        # ganz verschwinden (schmale Stege), bleiben eigene Flaechen.
        r = gap * 0.5
        C = sf.mesh.C
        dl = np.linalg.norm(C[t1] - C[t2], axis=1)
        src = np.full(n, np.inf)
        z = ~ok
        src[t1[z]] = np.minimum(src[t1[z]], dl[z] * 0.5)
        src[t2[z]] = np.minimum(src[t2[z]], dl[z] * 0.5)
        E = (np.concatenate([t1[ok], t2[ok]]), np.concatenate([t2[ok], t1[ok]]), np.concatenate([dl[ok], dl[ok]]))
        core = ~(_geo(n, src, E, r) < r)
        stop()
        k = ok & core[t1] & core[t2]
        nk, ck = _comps(n, t1[k], t2[k])
        big = np.bincount(ck, weights=ar * core, minlength=nk) >= min_area
        sc = core & big[ck]
        seeded = np.zeros(nc, bool)
        seeded[comp[sc]] = True
        lb = np.where(sc, nc + ck, np.where(seeded[comp], -1, comp)).astype(np.int64)
        nc = nc + nk
    ca = np.bincount(np.maximum(lb, 0), weights=ar * (lb >= 0), minlength=nc)
    big = ca >= min_area
    if not big.any():
        big = ca >= ca.max()
    lb = np.where((lb >= 0) & big[np.maximum(lb, 0)], lb, -1)
    stop()
    lb = _grow(lb, t1, t2, cost, (0.5, 1.0, 1.5, 2.2, 3.5, 6.0, np.inf))
    left = lb < 0                                                 # Inseln ohne Nachbarn (lose Koerper, kleiner als min_area)
    if left.any():
        lb[left] = nc + comp[left]
    stop()
    lb = _merge(sf, lb, cost, gap)
    stop()
    lb = smooth_labels(sf, lb, 0.3)
    u, inv = np.unique(lb, return_inverse=True)
    inv = inv.ravel()
    sa = np.bincount(inv, weights=ar)
    o = np.argsort(-sa, kind='stable')
    re = np.empty(len(u), np.int64)
    re[o] = np.arange(len(u))
    return re[inv].astype(np.int32), sa[o]
