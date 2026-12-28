# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zweite Pruefung: Ist die Naht sorgfaeltig gelungen? Beurteilt wird die fertige Naht noch einmal unabhaengig von der Suche.

1. Sitz: welcher Teil der Naht liegt in einer Falte oder auf einer Farbgrenze, wo laeuft sie am laengsten ueber eine glatte Stelle?
2. Fetzen: haengt an der Naht ein Stueck, das nach der Farbe zur anderen Seite gehoert (Stoff am Bein, Haut am Rock)?
Texturen haben Fehler. Darum ist die Farbe nur ein Hinweis: Eine Naht wird danach nur verlegt, wenn sie auch nach der Form nicht schlechter wird."""
import numpy as np
from scipy.sparse import csgraph as cg
import scipy.sparse as sp
from scipy.spatial import cKDTree
from . import seams

SIT = 0.3                     # ab hier (Faltentiefe oder Farbgrenze, 0 bis 1) liegt die Naht richtig
NEAR = 0.25, 0.75             # Streifen an der Naht und Vergleichsflaeche dahinter, in Nahtradien
APART = 12.0                  # so verschieden (Farbabstand) muessen beide Seiten sein, damit die Farbe etwas aussagt
SCRAP = 0.05                  # kleinere Fetzen (Anteil am Quadrat des Nahtradius) sieht niemand
WORSE = 1.03, 1.25            # so viel schlechter darf eine nach der Farbe verlegte Naht nach der Form sein; das zweite nur, wenn sie
DEEP = 0.85                   # auch nach der Form allein zu diesem Anteil in Falten liegt - eine fehlerhafte Textur kann sie so nicht auf glatte Flaeche ziehen


def carry(b, x):
    """Wert je Punkt des unzerlegten Modells -> je Punkt jetzt (auf den Kanten sind Punkte dazugekommen)"""
    x = np.asarray(x)
    for p, q, t in b.splits:
        x = np.concatenate([x, x[p] + (x[q] - x[p]) * (t if x.ndim == 1 else np.asarray(t)[:, None]).astype(x.dtype)])
    return x


def line(b, psi, pid):
    """Naht psi = 0 im Teil pid -> (Enden je Nahtstueck (n, 2, 3), Kanten (n, 2, 2), Lage auf der Kante (n, 2))"""
    F = b.F[b.lab == pid]
    up = psi[F] > 0
    F = F[(up.sum(1) > 0) & (up.sum(1) < 3)]
    up = psi[F] > 0
    one = np.where((up.sum(1) == 1)[:, None], up, ~up).argmax(1)  # die Ecke, die allein auf ihrer Seite liegt
    r = np.arange(len(F))
    e = np.stack([np.stack([F[r, one], F[r, (one + k) % 3]], 1) for k in (1, 2)], 1)
    p, q = psi[e[..., 0]], psi[e[..., 1]]
    t = np.clip(p / np.where(p == q, 1.0, p - q), 0.0, 1.0)
    return b.V[e[..., 0]] + (b.V[e[..., 1]] - b.V[e[..., 0]]) * t[..., None], e, t


def sit(b, P, val):
    """Nahtstuecke P (n, 2, 3) mit Werten val {Name: (n,)} -> dict: Laenge in mm, Anteil richtig, laengste glatte Stelle"""
    ln = np.linalg.norm(P[:, 1] - P[:, 0], axis=1)
    tot = max(float(ln.sum()), 1e-9)
    ok = {k: v > SIT for k, v in val.items()}
    good = np.any(list(ok.values()), axis=0)
    out = dict(length=tot * b.scale, on=float(ln[good].sum()) / tot, **{k: float(ln[v].sum()) / tot for k, v in ok.items()})
    bare = np.flatnonzero(~good)
    out['bare'], out['place'] = 0.0, None
    if len(bare):                                                 # zusammenhaengende glatte Stuecke; Luecken unter 2 % der Naht zaehlen nicht
        C = P[bare].mean(1)
        k = cKDTree(C).query_pairs(max(0.02 * tot, 2.0 * float(ln.mean())), output_type='ndarray')
        _n, cc = cg.connected_components(sp.coo_matrix((np.ones(len(k), np.int8), (k[:, 0], k[:, 1])), shape=(len(bare),) * 2), directed=False)
        w = np.bincount(cc, weights=ln[bare])
        i = int(np.argmax(w))
        out['bare'], out['place'] = float(w[i]) * b.scale, np.average(C[cc == i], axis=0, weights=ln[bare][cc == i] + 1e-12)
    return out


def scraps(b, x, pid, P, r):
    """Fetzen an der Naht. x = bool je Punkt (Teil), P = Punkte der Naht, r = Nahtradius -> bool je Punkt: liegt nach der Farbe auf der falschen Seite"""
    T = b.skin.tint
    bad = np.zeros(len(b.V), bool)
    if T is None:
        return bad
    T = carry(b, T)
    v = np.zeros(len(b.V), bool)
    v[b.F[b.lab == pid]] = True
    v &= ((b.V > P.min(0) - NEAR[1] * r) & (b.V < P.max(0) + NEAR[1] * r)).all(1)
    v = np.flatnonzero(v)
    d = cKDTree(P).query(b.V[v], distance_upper_bound=NEAR[1] * r, workers=-1)[0]
    v, d = v[np.isfinite(d)], d[np.isfinite(d)]
    far = d > NEAR[0] * r
    A, B = v[far & x[v]], v[far & ~x[v]]
    n = v[~far]
    if min(len(A), len(B)) < 30 or not len(n):
        return bad
    A, B = (S[::max(1, len(S) // 3000)] for S in (A, B))
    a, c = (np.median(T[S[cKDTree(b.V[S]).query(b.V[n], k=9, workers=-1)[1]]], axis=1) for S in (A, B))      # Farbe beider Seiten in der Naehe
    mine, other = np.where(x[n][:, None], a, c), np.where(x[n][:, None], c, a)
    dm, do = np.linalg.norm(T[n] - mine, axis=1), np.linalg.norm(T[n] - other, axis=1)
    bad[n[(np.linalg.norm(a - c, axis=1) > APART) & (do < 0.4 * dm)]] = True
    return bad


def patches(b, bad, x, pid, P, r):
    """Nur Fetzen, die an der Naht haengen und gross genug sind -> (bool je Punkt, [(mm², Mitte)])"""
    out, L = np.zeros(len(b.V), bool), []
    F = b.F[b.lab == pid]
    k = bad[F].all(1) & (x[F].all(1) | ~x[F].any(1))
    if not k.any():
        return out, L
    F = F[k]
    u, i = np.unique(F, return_inverse=True)
    i = i.reshape(-1, 3)
    _n, cc = cg.connected_components(sp.coo_matrix((np.ones(2 * len(F), np.int8), (np.r_[i[:, 0], i[:, 1]], np.r_[i[:, 1], i[:, 2]])), shape=(len(u),) * 2), directed=False)
    T = b.V[F]
    ar = np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1) / 2
    w = np.bincount(cc[i[:, 0]], weights=ar, minlength=cc.max() + 1)
    d = np.full(cc.max() + 1, np.inf)
    np.minimum.at(d, cc, cKDTree(P).query(b.V[u], workers=-1)[0])
    for q in np.flatnonzero((w > SCRAP * r * r) & (d < 3.0 * b.skin.el)):
        m = cc[i[:, 0]] == q
        out[u[cc == q]] = True
        L.append((float(w[q]) * b.scale ** 2, np.average(T[m].mean(1), axis=0, weights=ar[m])))
    return out, sorted(L, key=lambda t: -t[0])


def _whole(b, bad, x, pid, P, r):
    """Fetzen reichen oft weiter als der gepruefte Streifen: um die anhaengende Flaeche derselben Farbe ergaenzen (nur auf ihrer Seite der Naht)"""
    T, out = carry(b, b.skin.tint), bad.copy()
    F = b.F[b.lab == pid]
    v = np.zeros(len(b.V), bool)
    v[F] = True
    near = np.zeros(len(b.V), bool)
    k = np.flatnonzero(v)
    near[k] = np.isfinite(cKDTree(P).query(b.V[k], distance_upper_bound=NEAR[1] * r, workers=-1)[0])
    for side in (True, False):
        s = v & (x == side)
        own, new = s & near & ~bad, s & bad
        if not new.any() or own.sum() < 30:
            continue
        a, c = np.median(T[own], axis=0), np.median(T[new], axis=0)
        ok = new | s & (np.linalg.norm(T - c, axis=1) < 0.6 * np.linalg.norm(T - a, axis=1))
        G = F[ok[F].all(1)]
        n = len(b.V)
        _n, cc = cg.connected_components(sp.coo_matrix((np.ones(2 * len(G), np.int8), (np.r_[G[:, 0], G[:, 1]], np.r_[G[:, 1], G[:, 2]])), shape=(n, n)), directed=False)
        out |= ok & np.isin(cc, np.unique(cc[new]))
    return out


def _values(b):
    """{'form': Faltentiefe, 'color': Farbgrenze} je Punkt jetzt"""
    v = {'form': carry(b, b.skin.fold_)}
    if b.skin.hue is not None:
        v['color'] = carry(b, b.skin.hue)
    return v


def _score(b, psi, pid):
    P, e, t = line(b, psi, pid)
    at = lambda v: (v[e[..., 0]] + (v[e[..., 1]] - v[e[..., 0]]) * t).max(1)  # noqa: E731
    val = {k: at(v) for k, v in _values(b).items()}
    ln = np.linalg.norm(P[:, 1] - P[:, 0], axis=1)
    return P, val, ln, float((ln * seams.cost(val['form'])).sum())


def seat(b, psi, pid):
    """Anteil der Naht psi = 0, der in einer Falte oder auf einer Farbgrenze liegt (0 bis 1)"""
    P, val, _l, _w = _score(b, psi, pid)
    return sit(b, P, val)['on'] if len(P) else 0.0


def refine(b, psi, pid, bar=None):
    """Fetzen an der ausgewaehlten Naht der richtigen Seite zuschlagen und die Naht neu legen -> (psi, berichtigt?). Die Form entscheidet"""
    if getattr(b.skin, 'tint', None) is None:
        return psi, False
    P, _v, ln, was = _score(b, psi, pid)
    if not len(P):
        return psi, False
    r = float(ln.sum()) / (2 * np.pi)
    x = psi > 0
    bad, L = patches(b, scraps(b, x, pid, P.reshape(-1, 3), r), x, pid, P.reshape(-1, 3), r)
    if not L:
        return psi, False
    y = b.tidy(x ^ _whole(b, bad, x, pid, P.reshape(-1, 3), r), np.flatnonzero(b.lab == pid), pid)
    f = y[b.F[b.lab == pid]].sum(1)
    if not (f == 3).any() or not (f == 0).any():
        return psi, False
    try:
        new = b.trace(y, pid, width=1.3, bar=bar)
    except ValueError:
        return psi, False
    Q, v2, l2, now = _score(b, new, pid)
    deep = float(l2[v2['form'] > SIT].sum()) >= DEEP * float(l2.sum())
    if now > WORSE[deep] * was or l2.sum() > 1.15 * ln.sum():
        return psi, False
    r2 = patches(b, scraps(b, new > 0, pid, Q.reshape(-1, 3), r), new > 0, pid, Q.reshape(-1, 3), r)[1]
    return (new, True) if sum(a for a, _c in r2) < 0.5 * sum(a for a, _c in L) else (psi, False)


def joint(b, a):
    """Fertige Naht des abgetrennten Teils a beurteilen -> dict oder None: length (mm), on (Anteil in Falte oder Farbgrenze), form, color,
    bare (mm, laengste glatte Stelle), place (deren Mitte), scraps [(mm², Mitte)]"""
    J = [j for j in b.joints if j.a == a]
    if not J:
        return None
    val = _values(b)
    L = [q for j in J for q in j.lines()]
    P = np.concatenate([np.stack([b.V[q], b.V[np.roll(q, -1)]], 1) for q in L])
    V = {k: np.concatenate([np.maximum(v[q], v[np.roll(q, -1)]) for q in L]) for k, v in val.items()}
    out = sit(b, P, V)
    out['scraps'] = []
    if b.skin.tint is not None:
        r = out['length'] / b.scale / (2 * np.pi)
        lab = b.lab
        try:                                                      # beide Seiten fuer den Vergleich als ein Stueck ansehen
            b.lab = np.where(np.isin(lab, [a] + [j.b for j in J]), 0, 1)
            x = np.zeros(len(b.V), bool)
            x[b.F[lab == a]] = True
            out['scraps'] = patches(b, scraps(b, x, 0, P[:, 0], r), x, 0, P[:, 0], r)[1]
        finally:
            b.lab = lab
    return out
