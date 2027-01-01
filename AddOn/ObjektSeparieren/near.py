# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Nur die Umgebung rechnen (seit 0.190.0): Ein kleines Teil beruehrt nur ein kleines Stueck der Figur. Bei Millionen Dreiecken wird fuer die
Volumenrechnung deshalb ein geschlossenes Stueck herausgeschnitten (crop); das Ergebnis ist dasselbe. Dazu: was laesst sich in einer Richtung
herausziehen, und was haengt hinter anderen Stellen fest (clear)?"""
import numpy as np
from scipy import ndimage as ndi
from scipy.spatial import cKDTree

from hc import bigmesh

from . import cut

BIG = 120000                  # ab so vielen Dreiecken lohnt das Herausschneiden


def crop(V, F, lo, hi, tag=None):
    """Geschlossenes Netz mit dem Quader lo..hi schneiden: ebene Schnitte, jeder gleich wieder geschlossen -> (V, F) oder None: nichts darin.
    tag = (Nummer je Punkt, Nummer je Dreieck): kommen mit zurueck, an den Schnitten steht -1"""
    import manifold3d as mf
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    todo = [(k, s) for k in range(3) for s in (1.0, -1.0)]
    todo.sort(key=lambda q: float(((V[::50, q[0]] - (lo if q[1] > 0 else hi)[q[0]]) * q[1] > 0).mean()))      # was viel wegnimmt, zuerst
    same = True
    for k, s in todo:
        r = bigmesh.slab(V, F, k, (lo if s > 0 else hi)[k], s)
        if r is None:
            continue
        same, (V, F, vo, fo, st, en) = False, r
        if not len(F):
            return None
        if tag is not None:
            tag = np.where(vo >= 0, tag[0][vo], -1), np.where(fo >= 0, tag[1][fo], -1)
        if len(st):
            a, b = [(1, 2), (2, 0), (0, 1)][k]
            a, b = (b, a) if s > 0 else (a, b)                    # von aussen gesehen laufen die Umrisse links herum
            L = [q[::-1] for q in sorted(cut._rings(st, en), key=lambda q: -cut._length(V[q]))]
            T = np.asarray(mf.triangulate([V[q][:, [a, b]] for q in L], allow_convex=False), np.int64)
            F = np.concatenate([F, np.concatenate(L)[T]])
            if tag is not None:
                tag = tag[0], np.r_[tag[1], np.full(len(T), -1)]
    if same:
        u, F = bigmesh.compact(F, len(V))
        V, tag = V[u], tag if tag is None else (tag[0][u], tag[1])
    return (V, F) if tag is None else (V, F) + tag


def solid(V, F, tag=False):
    """Netz -> Manifold oder None; tag: mit einer Spalte fuer die Farbe wie in hc.csg"""
    import manifold3d as mf
    if not len(F):
        return None
    V = np.c_[V, np.zeros(len(V))] if tag else V
    m = mf.Manifold(mf.Mesh64(np.ascontiguousarray(V, float), np.ascontiguousarray(F, np.uint64)))
    return m if m.status() == mf.Error.NoError else None


def around(V, F, lo, hi, scale=1.0, tag=False):
    """Manifold des Netzes (Punkte mal scale), bei grossen Netzen nur das Stueck im Quader lo..hi -> (Manifold oder None, nichts darin?)"""
    if len(F) > BIG:
        q = crop(V, F, np.asarray(lo) / scale, np.asarray(hi) / scale)
        if q is None:
            return None, True
        V, F = q
    return solid(np.asarray(V, float) * scale, F, tag), False


def _keys(T):
    """Schluessel je Dreieck (n, 3, 3), gleich fuer jede Anfangsecke; so genau wie float32"""
    T = np.asarray(T, np.float32) + np.float32(0.0)               # aus -0.0 wird 0.0
    o = np.lexsort(np.moveaxis(T, 2, 0)[::-1], axis=1)[:, 0]
    T = T[np.arange(len(T))[:, None], (o[:, None] + np.arange(3)) % 3]
    return np.ascontiguousarray(T.reshape(-1, 9)).view(np.dtype((np.void, 36))).ravel()


def _apart(x, y):
    """Welche Eintraege von x haben in y kein Gegenstueck, und umgekehrt? Was doppelt vorkommt, zaehlt doppelt -> (bool je x, bool je y)"""
    _u, k = np.unique(np.concatenate([x, y]), return_inverse=True)
    out = []
    for a, b in ((k[:len(x)], k[len(x):]), (k[len(x):], k[:len(x)])):
        n = np.bincount(b, minlength=len(_u))
        o = np.argsort(a, kind='stable')
        s = a[o]
        nth = np.empty(len(a), int)                               # der wievielte gleiche Eintrag ist es?
        nth[o] = np.arange(len(a)) - np.searchsorted(s, s)
        out.append(nth >= n[a])
    return out


def _names(P):
    """Nummer je Punkt (n, 3), gleiche Punkte (float32) haben dieselbe -> (Nummern, erstes Vorkommen)"""
    P = np.ascontiguousarray(P, np.float32) + np.float32(0.0)
    first, inv = bigmesh.uniq_rows(P.view(np.int32).astype(np.int64))
    return np.asarray(inv).ravel(), np.asarray(first)


def _volume(T):
    return float(np.einsum('ij,ij->', T[:, 0], np.cross(T[:, 1], T[:, 2]))) / 6.0


def _groups(Q, pad):
    """Koerper, deren Quader (mit Rand pad) sich beruehren, zusammenfassen -> [([Koerper], lo, hi)]"""
    G = []
    for q in Q:
        b = np.reshape(q.bounding_box(), (2, 3))
        g = [q], b[0] - pad, b[1] + pad
        while True:
            hit = [h for h in G if (h[1] <= g[2]).all() and (h[2] >= g[1]).all()]
            if not hit:
                break
            G = [h for h in G if not any(h is x for x in hit)]
            g = g[0] + [x for h in hit for x in h[0]], np.min([g[1]] + [h[1] for h in hit], 0), np.max([g[2]] + [h[2] for h in hit], 0)
        G.append(g)
    return G


def carve(T, Q, scale=1.0, most=None, bit=1e-3, pads=(1.0, 3.0, 8.0)):
    """Die kleinen Koerper Q (Manifolds) von einem grossen geschlossenen Netz T (n, 3, 3) abziehen. Gerechnet wird nur in Quadern rund um sie,
    ausgetauscht werden nur die Dreiecke, die sich dabei aendern. most: hoechstens so viele mm³ duerfen verschwinden; Kruemel unter bit mm³
    entfallen -> (Dreiecke, die bleiben, neue Dreiecke) oder None: geht so nicht (dann mit dem ganzen Netz rechnen); pads = Rand der Quader in mm,
    der naechste gilt, wenn grosse Dreiecke bis an den Rand reichen"""
    for pad in pads:
        r = _carve(T, Q, scale, most, bit, pad)
        if r is not None:
            return r
    return None


def _carve(T, Q, scale, most, bit, pad):
    import manifold3d as mf
    from hc import csg
    P = np.asarray(T, float).reshape(-1, 3)
    first, inv = bigmesh.uniq_rows(np.round(P * 1e5).astype(np.int64))
    V, F = P[first], np.asarray(inv, np.int64).reshape(-1, 3)
    stay, new, gone = np.ones(len(F), bool), [], 0.0
    for q, lo, hi in _groups(Q, pad / scale):
        c = crop(V, F, lo, hi)
        if c is None:                                             # hier ist gar nichts
            continue
        X = c[0][c[1]]
        a = csg.manifold_from_arrays(X, np.zeros(len(X), int))    # so genau wie Q
        if a is None:
            return None
        n = mf.Manifold.batch_boolean([a] + q, mf.OpType.Subtract)
        D = [x for x in n.decompose() if abs(x.volume()) * scale ** 3 > bit]
        n = D[0] if len(D) == 1 else mf.Manifold.compose(D)
        Y, _c = csg.manifold_to_arrays(n)
        if csg.manifold_from_arrays(Y, np.zeros(len(Y), int)) is None:
            return None
        kx, ky = _keys(X), _keys(Y)
        ox, oy = _apart(kx, ky)
        old, add = X[ox], Y[oy]
        # zusammenhaengende Flecken: Wo nur am Rand des Quaders anders geteilt wurde, bleibt das Netz, wie es war
        N, at = _names(np.concatenate([old, add]).reshape(-1, 3))
        N = N.reshape(-1, 3)
        spot = np.asarray(bigmesh.tri_comps(N, len(at))[1])[N[:, 0]] if len(N) else np.zeros(0, int)
        so, sa = spot[:len(old)], spot[len(old):]
        i = np.flatnonzero(bigmesh.tri_count(F, ((V >= lo) & (V <= hi)).all(1)) == 3)
        ki, ko = _keys(V[F[i]]), kx[ox]
        bad = np.unique(so[_apart(ko, ki)[0]])
        ko, old, add = ko[~np.isin(so, bad)], old[~np.isin(so, bad)], add[~np.isin(sa, bad)]
        k = ~_apart(ki, ko)[0]
        dv = a.volume() - n.volume()
        if k.sum() != len(old) or abs(_volume(old - lo) - _volume(add - lo) - dv) * scale ** 3 > 1e-3:      # die Aenderung reicht bis an den Rand
            return None
        gone += dv * scale ** 3
        stay[i[k]] = False
        S = V[F[i[k]]].reshape(-1, 3)                             # alte Punkte behalten ihre genaue Lage
        N, _at = _names(np.concatenate([S, add.reshape(-1, 3)]))
        to = np.full(N.max() + 1 if len(N) else 1, -1)
        to[N[:len(S)][::-1]] = np.arange(len(S))[::-1]
        Z, t = add.reshape(-1, 3).copy(), to[N[len(S):]]
        Z[t >= 0] = S[t[t >= 0]]
        new.append(Z.reshape(-1, 3, 3))
    if most is not None and gone > most:
        return None
    new = np.concatenate(new) if new else np.zeros((0, 3, 3))
    first, inv = bigmesh.uniq_rows(np.round(np.concatenate([P.reshape(-1, 3, 3)[stay], new]).reshape(-1, 3) * 1e5).astype(np.int64))
    return (np.flatnonzero(stay), new) if bigmesh.closed(np.asarray(inv).reshape(-1, 3)) else None


PATCH = 4.0                   # mm2: kleinere Reste entfallen beim Beschneiden
DIP = 1.2, 0.15, 1.2, 0.35    # Stiche im Rand (mm): so weit ringsum vergleichen, ab dieser Tiefe, so weit daneben wirkt es; so steil ist eine Ritze
SLIM = 0.35, 0.6              # schmalere Zungen (halbe Breite in mm) entfallen beim Beschneiden: bei kleinen und bei grossen Stellen (sie braechen beim Druck ab)


def way(n, w):
    """Haeufigste Blickrichtung einer Flaeche: n = Normale, w = Flaeche je Dreieck"""
    d = (n * w[:, None]).sum(0)
    for lim in (0.3, 0.6, 0.8, 0.9):
        ln = np.linalg.norm(d)
        if ln < 1e-9:
            break
        d = d / ln
        k = n @ d > lim
        if w[k].sum() < 0.2 * w.sum():
            break
        d = (n[k] * w[k, None]).sum(0)
    return d / max(np.linalg.norm(d), 1e-12)


def even(V, F, psi, d):
    """Kurze, tiefe Stiche im Rand begradigen: In einer engen Ritze (Stein und Kralle) reicht der Rand stellenweise tief hinab. Liegt das Detail glatt auf,
    staende dort ein Stachel ab. V in mm, psi = Markierung (> 0 innen, je Punkt), d = Steckrichtung -> psi"""
    c = bigmesh.tri_count(F, psi > 0)
    T = F[(c > 0) & (c < 3)]
    E = T[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    E = E[(psi[E[:, 0]] > 0) != (psi[E[:, 1]] > 0)]
    if not len(E):
        return psi
    t = psi[E[:, 0]] / (psi[E[:, 0]] - psi[E[:, 1]])
    L = V[E[:, 0]] + (V[E[:, 1]] - V[E[:, 0]]) * t[:, None]
    u, v = cut.frame(d)[:2]
    q, h = np.stack([L @ u, L @ v], 1), L @ d
    k = np.round(np.concatenate([q, h[:, None]], 1) / 0.08).astype(int)      # gleich dicht, egal wie fein das Netz ist
    _k, i = np.unique(k, axis=0, return_index=True)
    q, h, L = q[i], h[i], L[i]
    tree = cKDTree(q)

    def level(x):
        """Uebliche Hoehe des Randes rund um die Stellen x"""
        n, i = tree.query(x, k=min(60, len(q)), distance_upper_bound=DIP[0], workers=-1)
        z = np.where(np.isfinite(n), np.r_[h, np.nan][i], np.nan).reshape(len(x), -1)
        return np.nanmedian(np.where(np.isfinite(z).any(1)[:, None], z, 0.0), 1)
    bad = h < level(q) - DIP[1]
    if not bad.any():
        return psi
    T = F[c > 0]
    n, ar, _c = bigmesh.tri_shape(V, T)
    at = np.unique(T)                                             # nur Flaechen, die steil in der Ritze stehen: Was man von vorn sieht, bleibt ganz
    steep = np.bincount(T.ravel(), weights=np.repeat(n @ d, 3), minlength=len(V))[at] < DIP[3] * np.bincount(T.ravel(), weights=np.repeat(np.linalg.norm(n, axis=1), 3), minlength=len(V))[at]
    at = at[steep & (psi[at] > 0)]
    at = at[cKDTree(L[bad]).query(V[at], distance_upper_bound=DIP[2], workers=-1)[0] < np.inf]
    if not len(at):
        return psi
    gone = cKDTree(L).query(V[at], workers=-1)[0]                 # mm bis zum Rand
    w = (psi[at] > 0) & (gone > 0.05)
    k = float(np.median(gone[w] / psi[at][w])) if w.any() else 1.0
    out = psi.copy()
    out[at] = np.minimum(psi[at], (V[at] @ d - level(np.stack([V[at] @ u, V[at] @ v], 1)) + 0.5 * DIP[1]) / max(k, 1e-9))
    return out


def hidden(V, F, up, at, d, reach, own=True):
    """Was von den Dreiecken up liegt in Richtung d hinter etwas anderem (hoechstens reach mm davor)? at = ihre Punkte -> Weg je Punkt bis zur naechsten verdeckten Stelle
    (mm, quer zu d gemessen; 0 = selbst verdeckt) oder None: nichts ist verdeckt. own=False: was die Dreiecke up selbst verdecken, zaehlt nicht
    (die Rueckseite eines freistehenden Steins kommt ja mit)"""
    u, v = cut.frame(d)[:2]
    p = np.stack([V[at] @ u, V[at] @ v], 1)
    lo, hi = p.min(0), p.max(0)
    g = max(0.04, float((hi - lo).max()) / 1200)
    lo = lo - 3 * g
    n = np.ceil((hi - lo) / g).astype(int) + 4
    X = np.stack([(V @ u - lo[0]) / g, (V @ v - lo[1]) / g, V @ d], 1)
    h = X[at, 2]
    near = X[:, 2] < h.max() + reach                              # was weit davor steht, stoert nicht
    for k in (0, 1):
        near &= (X[:, k] > -2) & (X[:, k] < n[k] + 2)
    all_ = bigmesh.top_map(X, F[(bigmesh.tri_count(F, near) == 3) & (own | ~up)], *n)
    mine = bigmesh.top_map(X, F[up], *n)
    shut = np.isfinite(mine) & (all_ > mine + 0.02)
    i, j = X[at, 0].astype(int), X[at, 1].astype(int)
    low = np.min([all_[np.clip(i + a, 0, n[0] - 1), np.clip(j + b, 0, n[1] - 1)] for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)
    no = low > h + 0.03
    if not no.any():
        return None
    if not shut.any():
        return np.where(no, 0.0, 1e3)
    far = ndi.gaussian_filter(ndi.distance_transform_edt(~shut) * g, 2.0)
    return np.where(no, 0.0, ndi.map_coordinates(far, (X[at, :2] - 0.5).T, order=1, mode='nearest'))


def clear(V, F, up, psi, d, reach, gap=0.1, own=True):
    """Markierung psi (> 0 innen, je Punkt) so beschneiden, dass sich das Stueck in Richtung d herausziehen laesst: Was hinter anderen Stellen der
    Figur liegt, bleibt an ihr. V in mm, up = Dreieck gehoert dazu, own wie bei hidden -> (psi, uebriger Anteil der Flaeche) oder None"""
    T = F[up]
    at = np.unique(T)
    ar = bigmesh.tri_shape(V, T)[1]
    far = hidden(V, F, up, at, d, reach, own)
    if far is None:
        return psi, 1.0
    far = far - gap
    E = T[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    c = E[(psi[E[:, 0]] > 0) != (psi[E[:, 1]] > 0)]
    t = psi[c[:, 0]] / (psi[c[:, 0]] - psi[c[:, 1]])
    line = V[c[:, 0]] + (V[c[:, 1]] - V[c[:, 0]]) * t[:, None]
    q = np.where(psi[at] > 0, 1.0, -1.0) * (cKDTree(line).query(V[at], workers=-1)[0] if len(c) else 1e3)      # mm bis zum markierten Rand
    slim = float(np.clip(0.3 * np.minimum(q, far).max(), *SLIM))
    core = np.minimum(q, far) > slim
    if not core.any():
        return None
    wide = slim - cKDTree(V[at[core]]).query(V[at], workers=-1)[0]      # schmale Zungen entfallen, Ecken werden rund
    old = (psi[at] > 0) & (q > 0.05) & (q < 1.0)
    k = float(np.median(q[old] / psi[at][old])) if old.any() else 1.0      # psi in ungefaehr mm
    x = np.minimum(psi[at] * k, far)                              # der markierte Rand bleibt genau, wo er ist
    x = np.where((far < q) & (far < 4 * slim) | (wide < -0.15), np.minimum(x, wide + 0.15), x)
    out = np.minimum(psi, -1e-3)
    out[at] = x
    s = bigmesh.tri_count(T, out > 0) == 3
    if not s.any():
        return None
    cc = bigmesh.tri_comps(T, len(V), out > 0)[1]
    a = np.bincount(cc[T[s, 0]], weights=ar[s])
    good = np.flatnonzero(a >= min(PATCH, a.max()))               # etwas davor teilt die Stelle manchmal: alle nennenswerten Stuecke
    out[(out > 0) & ~np.isin(cc, good)] = -slim
    return out, float(a[good].sum() / ar.sum())
