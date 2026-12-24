# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Parametrischer Import: ein Dreiecksnetz (STL/OBJ) in erkannte Flaechen zerlegen und exakt darauf zurueckfuehren.

Vorgehen (wie Reverse Engineering / Fusion "prismatisch umwandeln"; Literatur: Region Growing, Ausgleichsrechnung bzw. RANSAC
fuer Grundflaechen, Schnitt benachbarter Flaechen fuer Kanten und Ecken):
  1. Punkte verschweissen, Nachbarschaft der Dreiecke ueber gemeinsame Kanten.
  2. Ebenen: Region Growing ueber Nachbardreiecke, solange Knick < PLANE_DEG und Abstand zur (nachgefuehrten) Ebene < tol.
  3. Restliche glatte Bereiche (Knick < SMOOTH_DEG): Zylinder (Achse = Richtung, zu der alle Normalen senkrecht stehen; Kreis
     per Ausgleich im Querschnitt), Kugel oder Kegel - der Typ mit dem kleinsten Fehler unter tol. Sonst "frei".
  4. Einrasten: jeder Punkt wird auf seine Flaeche projiziert; Punkte an zwei Flaechen auf deren Schnittlinie, an drei und mehr
     auf den Schnittpunkt (abwechselnde Projektion). Nur wenn die Verschiebung klein bleibt (Masse bleiben genau).
Ergebnis: dieselbe Dreiecksstruktur mit eingerasteten Punkten, Flaechen-Nummer je Dreieck und die Flaechen-Parameter.
Die echten Kanten sind danach die Grenzen zwischen zwei Flaechen - Facettenkanten innerhalb einer Rundung zaehlen nicht mehr."""
import math
import time

import numpy as np

from . import rustcore

PLANE_DEG = 0.5          # Knick innerhalb einer Ebene (Grad)
SMOOTH_DEG = 25.0        # Knick innerhalb einer gebogenen Flaeche (Facetten einer Rundung)
NORMAL_DEG = 12.0        # Dreiecksnormale gegen Flaechennormale (gebogene Flaechen)
MERGE = False           # Teilflaechen zusammenfassen (Eisschaber: 485 -> 467 Flaechen, 24 -> 86 s - lohnt nicht, aus)
SAG = 0.02              # Neuvernetzung: groesste Sehnenabweichung (mm), unter der Druckaufloesung
PLANE_MIN_W = 2.5        # ebene Flaeche schmaler als das (mm) mit tangentialem Nachbarn = Facette einer Rundung
TOL_ABS = 0.01           # erlaubte Abweichung von der angepassten Flaeche (mm) ...
TOL_REL = 2e-4           # ... plus Anteil der Modellgroesse
LAST = {}


# ---------------------------------------------------------------- Netz
def _weld(T, tol):
    """Punkte (transitiv) verschweissen, die hoechstens tol auseinanderliegen -> (V, F). Rust (hc_rust.weld), sonst Python."""
    if rustcore.R is not None:
        P = np.asarray(T).reshape(-1, 3)
        u, inv = rustcore.R.weld(np.ascontiguousarray(P, dtype=np.float64), float(tol))
        return P[u], inv.reshape(-1, 3)
    return _weld_py(T, tol)


def _weld_py(T, tol):
    from scipy.spatial import cKDTree
    P = T.reshape(-1, 3)
    tr = cKDTree(P)
    pairs = tr.query_pairs(tol, output_type='ndarray')
    par = np.arange(len(P))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    for a, b in pairs.tolist():
        ra, rb = find(a), find(b)
        if ra != rb:
            par[max(ra, rb)] = min(ra, rb)
    rep = np.array([find(i) for i in range(len(P))])
    u, inv = np.unique(rep, return_inverse=True)
    V = P[u]
    F = inv.reshape(-1, 3)
    return V, F


def _adjacency(F):
    """Nachbardreiecke ueber gemeinsame Kanten: Liste je Dreieck."""
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    t = np.tile(np.arange(len(F)), 3)
    key = np.minimum(e[:, 0], e[:, 1]) * (int(F.max()) + 1) + np.maximum(e[:, 0], e[:, 1])
    order = np.argsort(key, kind='stable')
    ks, ts = key[order], t[order]
    nb = [[] for _ in range(len(F))]
    i = 0
    n = len(ks)
    while i < n:
        j = i + 1
        while j < n and ks[j] == ks[i]:
            j += 1
        grp = ts[i:j]
        if j - i == 2:
            a, b = int(grp[0]), int(grp[1])
            nb[a].append(b)
            nb[b].append(a)
        i = j
    return nb


# ---------------------------------------------------------------- Flaechen anpassen
def fit_plane(P, w=None):
    w = np.ones(len(P)) if w is None else w
    c = (P * w[:, None]).sum(0) / w.sum()
    Q = P - c
    _u, _s, vt = np.linalg.svd(Q * np.sqrt(w)[:, None], full_matrices=False)
    n = vt[-1]
    return {'type': 'plane', 'n': n, 'd': float(n @ c)}


def fit_circle_2d(X):
    """Kreis durch 2D-Punkte (algebraisch nach Kasa, dann Gauss-Newton) -> (Mittelpunkt, Radius). Rust, sonst Python."""
    if rustcore.R is not None and len(X) >= 3:
        res = rustcore.R.circle_2d(np.ascontiguousarray(X, dtype=np.float64))
        if res is not None:
            return np.array(res[:2]), res[2]
    return fit_circle_2d_py(X)


def fit_circle_2d_py(X):
    A = np.column_stack([2 * X, np.ones(len(X))])
    b = (X * X).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:2]
    r = math.sqrt(max(sol[2] + c @ c, 1e-18))
    for _ in range(10):
        d = X - c
        L = np.linalg.norm(d, axis=1)
        L = np.maximum(L, 1e-12)
        res = L - r
        J = np.column_stack([-d[:, 0] / L, -d[:, 1] / L, -np.ones(len(X))])
        step, *_ = np.linalg.lstsq(J, -res, rcond=None)
        c = c + step[:2]
        r = r + step[2]
        if np.abs(step).max() < 1e-12:
            break
    return c, abs(r)


_PCODE = {'plane': 0, 'cylinder': 1, 'sphere': 2, 'torus': 3, 'cone': 4}


def _prim_code(pr):
    """Grundflaeche -> (Code, 10 Zahlen) fuer hc_rust.MeshCtx"""
    t = pr['type']
    if t == 'plane':
        v = list(pr['n']) + [pr['d']]
    elif t == 'cylinder':
        v = list(pr['a']) + list(pr['p']) + [pr['r']]
    elif t == 'sphere':
        v = list(pr['c']) + [pr['r']]
    elif t == 'torus':
        v = list(pr['a']) + list(pr['c']) + [pr['R'], pr['r']]
    else:
        v = list(pr['a']) + list(pr['apex']) + [pr['half']]
    return _PCODE[t], [float(x) for x in v] + [0.0] * (10 - len(v))


def fit_cylinder(P, N, w):
    """Achse: Normalen eines Zylinders stehen senkrecht zur Achse -> kleinster Eigenvektor von sum w n n^T."""
    S = (N * w[:, None]).T @ N
    ev, evec = np.linalg.eigh(S)
    a = evec[:, 0]
    if ev[0] > 0.02 * ev.sum():
        return None                                   # Normalen nicht in einer Ebene: kein Zylinder
    h = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(a, h)
    u /= np.linalg.norm(u)
    v = np.cross(a, u)
    X = np.column_stack([P @ u, P @ v])
    c2, r = fit_circle_2d(X)
    p0 = c2[0] * u + c2[1] * v
    return {'type': 'cylinder', 'a': a, 'p': p0, 'r': r}


def fit_sphere(P):
    A = np.column_stack([2 * P, np.ones(len(P))])
    b = (P * P).sum(1)
    sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    c = sol[:3]
    r = math.sqrt(max(sol[3] + c @ c, 1e-18))
    return {'type': 'sphere', 'c': c, 'r': r}


def fit_cone(P, N, w):
    """Kegel: Normalen haben zur Achse den festen Winkel (90 - halber Oeffnungswinkel): Achse a mit n.a = const ->
    Ausgleich ueber n (homogen: [n, -1] . [a, k] = 0); Spitze aus den Tangentialebenen (n.(x - apex) = 0)."""
    M = np.column_stack([N, -np.ones(len(N))]) * np.sqrt(w)[:, None]
    _u, s, vt = np.linalg.svd(M, full_matrices=False)
    sol = vt[-1]
    a = sol[:3]
    na = np.linalg.norm(a)
    if na < 1e-9:
        return None
    k = sol[3] / na
    a = a / na
    if abs(k) > 0.995 or abs(k) < 0.005:
        return None                                   # Ebene bzw. Zylinder
    # Spitze: n_i . apex = n_i . x_i (alle Tangentialebenen gehen durch die Spitze)
    rhs = (N * P).sum(1)
    apex, *_ = np.linalg.lstsq(N * np.sqrt(w)[:, None], rhs * np.sqrt(w), rcond=None)
    half = math.asin(min(1.0, abs(k)))                 # Winkel zwischen Mantel und Achse (Normale hat 90 - half zur Achse)
    if np.dot(P.mean(0) - apex, a) < 0:
        a = -a
    return {'type': 'cone', 'a': a, 'apex': apex, 'half': half}


def fit_torus(P, N, w):
    """Torus-Ausgleich: Rust (hc_rust.fit_torus, gleiches Verfahren), bei entarteten Punkten oder ohne Rust die Python-Fassung."""
    if rustcore.R is not None:
        st, a, c, R, rho = rustcore.R.fit_torus(np.ascontiguousarray(P, dtype=np.float64), np.ascontiguousarray(N, dtype=np.float64),
                                                np.ascontiguousarray(w, dtype=np.float64))
        if st == 0:
            return {'type': 'torus', 'a': np.array(a), 'c': np.array(c), 'R': R, 'r': rho}
        if st == 1:
            return None
    return fit_torus_py(P, N, w)


def fit_torus_py(P, N, w):
    """Torus (Rundung entlang eines gebogenen Randes): die Mittelpunkte der kleinen Kreise c = x - rho n liegen in einer Ebene
    auf einem Kreis (Radius R) um die Achse. rho wird gesucht, Achse/Kreis je rho per Ausgleich."""
    best = None
    span = float(np.linalg.norm(P.max(0) - P.min(0)))
    for rho in np.geomspace(max(1e-3, 0.01 * span), max(0.02, 2.0 * span), 36):
        for sg in (1.0, -1.0):
            C = P - sg * rho * N
            pl = fit_plane(C, w)
            a = pl['n']
            h = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
            u = np.cross(a, h)
            u /= np.linalg.norm(u)
            v = np.cross(a, u)
            X = np.column_stack([C @ u, C @ v])
            try:
                c2, R = fit_circle_2d(X)
            except Exception:   # noqa
                continue
            c = c2[0] * u + c2[1] * v + a * pl['d']
            pr = {'type': 'torus', 'a': a, 'c': c, 'R': R, 'r': rho}
            _y, d = project(pr, P)
            err = float(d.max())
            if best is None or err < best[0]:
                best = (err, pr)
    return best[1] if best else None


def normal_at(prim, X):
    """Flaechennormale (Richtung, Vorzeichen egal) der Grundflaeche an den Punkten X."""
    X = np.asarray(X, dtype=np.float64).reshape(-1, 3)
    t = prim['type']
    if t == 'plane':
        return np.repeat(prim['n'][None], len(X), 0)
    Y, _d = project(prim, X)
    if t == 'cylinder':
        w = Y - prim['p']
        w = w - np.outer(w @ prim['a'], prim['a'])
    elif t == 'sphere':
        w = Y - prim['c']
    elif t == 'torus':
        a, c, R = prim['a'], prim['c'], prim['R']
        w0 = Y - c
        rad = w0 - np.outer(w0 @ a, a)
        L = np.maximum(np.linalg.norm(rad, axis=1), 1e-12)
        w = Y - (c + rad * (R / L)[:, None])
    else:   # Kegel
        a, q = prim['a'], prim['apex']
        w0 = Y - q
        rad = w0 - np.outer(w0 @ a, a)
        L = np.maximum(np.linalg.norm(rad, axis=1), 1e-12)
        e = rad / L[:, None]
        w = np.cos(prim['half']) * e - np.sin(prim['half']) * a[None, :]
    return w / np.maximum(np.linalg.norm(w, axis=1), 1e-12)[:, None]


def project(prim, X):
    """Punkte X (n,3) auf die Flaeche projizieren -> (Projektion, Abstand)."""
    t = prim['type']
    if t == 'plane':
        n, d = prim['n'], prim['d']
        s = X @ n - d
        return X - np.outer(s, n), np.abs(s)
    if t == 'cylinder':
        a, p, r = prim['a'], prim['p'], prim['r']
        w = X - p
        ax = np.outer(w @ a, a)
        rad = w - ax
        L = np.linalg.norm(rad, axis=1)
        L = np.maximum(L, 1e-12)
        Y = p + ax + rad * (r / L)[:, None]
        return Y, np.abs(L - r)
    if t == 'sphere':
        c, r = prim['c'], prim['r']
        w = X - c
        L = np.maximum(np.linalg.norm(w, axis=1), 1e-12)
        return c + w * (r / L)[:, None], np.abs(L - r)
    if t == 'torus':
        a, c, R, rr = prim['a'], prim['c'], prim['R'], prim['r']
        w = X - c
        rad = w - np.outer(w @ a, a)
        L = np.maximum(np.linalg.norm(rad, axis=1), 1e-12)
        ring = c + rad * (R / L)[:, None]
        q = X - ring
        Lq = np.maximum(np.linalg.norm(q, axis=1), 1e-12)
        return ring + q * (rr / Lq)[:, None], np.abs(Lq - rr)
    if t == 'cone':
        a, q, half = prim['a'], prim['apex'], prim['half']
        w = X - q
        h = w @ a
        rad = w - np.outer(h, a)
        L = np.maximum(np.linalg.norm(rad, axis=1), 1e-12)
        e = rad / L[:, None]
        g = np.cos(half) * a[None, :] + np.sin(half) * e      # Mantellinie (Richtung) im Halbschnitt des Punkts
        s = (w * g).sum(1)
        Y = q + g * np.maximum(s, 0.0)[:, None]
        return Y, np.linalg.norm(X - Y, axis=1)
    return X.copy(), np.zeros(len(X))


# ---------------------------------------------------------------- Zerlegung
def _grow(seed, free, nb, Nf, cos_lim, accept):
    reg = [seed]
    free[seed] = False
    k = 0
    while k < len(reg):
        f = reg[k]
        k += 1
        for g in nb[f]:
            if free[g] and float(Nf[f] @ Nf[g]) >= cos_lim and accept(g):
                free[g] = False
                reg.append(g)
    return reg


def reconstruct(T, progress=None, tol=None, retess=True, sag=None, max_tris=400000):
    """T (n,3,3) Dreiecke in mm -> dict(T=eingerastete Dreiecke, gid=Flaeche je Dreieck, prims=[...], info) oder None."""
    t0 = time.time()
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    size = float(np.linalg.norm(T.reshape(-1, 3).max(0) - T.reshape(-1, 3).min(0)))
    tol = tol if tol is not None else TOL_ABS + TOL_REL * size
    V, F = _weld(T, 1e-6 * max(1.0, size))
    keep = (F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])
    F = F[keep]
    A_ = V[F]
    cr = np.cross(A_[:, 1] - A_[:, 0], A_[:, 2] - A_[:, 0])
    area = 0.5 * np.linalg.norm(cr, axis=1)
    Nf = cr / np.maximum(2 * area, 1e-30)[:, None]
    nb = _adjacency(F)
    ctx = None
    if rustcore.R is not None and len(F):
        # Rust: Netz einmal uebergeben, Ebenen-/Flaechenwachstum und Dreieckspruefung dort (gleiche Reihenfolge wie hier)
        ptr = np.zeros(len(F) + 1, dtype=np.int64)
        ptr[1:] = np.cumsum([len(x) for x in nb])
        adj = np.fromiter((g for x in nb for g in x), dtype=np.int64, count=int(ptr[-1]))
        ctx = rustcore.R.MeshCtx(np.ascontiguousarray(A_.reshape(-1, 9)), np.ascontiguousarray(Nf), ptr, adj)
    if progress:
        progress(0.03, 'Netz vorbereitet')
    free = np.ones(len(F), dtype=bool)
    gid = -np.ones(len(F), dtype=np.int64)
    prims = []
    # 2. Ebenen (groesste Dreiecke zuerst als Keim)
    cosp = math.cos(math.radians(PLANE_DEG))
    coss_ = math.cos(math.radians(SMOOTH_DEG))
    order = np.argsort(-area)
    tick = time.time()
    for k_, s in enumerate(order):
        if progress and not k_ & 255 and time.time() - tick > 0.25:         # grosse Netze: der Balken stand hier minutenlang (0.177.0)
            tick = time.time()
            progress(0.03 + 0.07 * k_ / len(order), 'Ebenen erkennen (%d gefunden)' % len(prims))
        if not free[s]:
            continue
        n0 = Nf[s]
        d0 = float(n0 @ A_[s].mean(0))
        state = {'n': n0, 'd': d0}

        def acc(g, st=state):
            return float(np.max(np.abs(A_[g] @ st['n'] - st['d']))) < tol
        if ctx is not None:
            reg = ctx.grow_plane(int(s), [float(x) for x in n0], d0, cosp, tol, free)
            free[reg] = False
        else:
            reg = _grow(s, free, nb, Nf, cosp, acc)
        Pr = A_[reg].reshape(-1, 3)
        # Breite (zweite Hauptrichtung): schmaler Streifen mit tangential anschliessendem Nachbarn = Facette einer Rundung
        Q = Pr - Pr.mean(0)
        _u, _sv, vt = np.linalg.svd(Q, full_matrices=False)
        width = float(np.ptp(Q @ vt[1]))
        regset = set(reg)
        smooth_nb = any(float(Nf[f] @ Nf[g]) > coss_ for f in reg for g in nb[f] if g not in regset)
        if width >= PLANE_MIN_W or not smooth_nb:
            pl = fit_plane(Pr, np.repeat(area[reg], 3))
            if float(np.max(np.abs(Pr @ pl['n'] - pl['d']))) < tol:
                pl['n'] = pl['n'] if float(pl['n'] @ n0) > 0 else -pl['n']
                pl['d'] = float(pl['n'] @ A_[reg].reshape(-1, 3).mean(0))
                gid[reg] = len(prims)
                prims.append(pl)
                continue
        free[reg] = True                              # zu klein/unpassend: spaeter als Teil einer Rundung pruefen
        free[s] = True
        # Keim nicht erneut als Ebene versuchen
    # Einzeldreiecke, die keiner Ebene zugeordnet wurden, sind frei
    if progress:
        progress(0.1, '%d Ebenen erkannt' % len(prims))
    # 3. gebogene Flaechen: gefuehrtes Region Growing - Grundflaeche aus dem Keim-Umfeld schaetzen, Nachbardreiecke aufnehmen,
    #    solange sie auf der Flaeche liegen (Abstand < tol, Normale < NORMAL_DEG), Flaeche laufend nachpassen
    coss = math.cos(math.radians(SMOOTH_DEG))
    cosn = math.cos(math.radians(NORMAL_DEG))
    n_curved = 0

    def fit_all(reg):
        P = A_[reg].reshape(-1, 3)
        Nv = np.repeat(Nf[reg], 3, axis=0)
        w = np.repeat(area[reg], 3)
        for kind in ('cylinder', 'sphere', 'cone', 'torus'):     # einfachere Flaeche zuerst
            try:
                pr = {'cylinder': lambda: fit_cylinder(P, Nv, w), 'sphere': lambda: fit_sphere(P),
                      'cone': lambda: fit_cone(P, Nv, w), 'torus': lambda: fit_torus(P, Nv, w)}[kind]()
            except Exception:   # noqa
                pr = None
            if pr is None:
                continue
            _y, d = project(pr, P)
            if float(d.max()) >= tol:
                continue
            nrm = normal_at(pr, A_[reg].mean(1))
            if float(np.min(np.abs((nrm * Nf[reg]).sum(1)))) < cosn:
                continue
            # riesiger Radius (fast eben, z. B. 6000 mm) -> Ebene, wenn sie passt (sauberer und genauer)
            big = pr.get('r', pr.get('R', 0.0)) if pr['type'] != 'cone' else 0.0
            span = float(np.linalg.norm(P.max(0) - P.min(0)))
            if big > 20.0 * max(span, 1e-9):
                pl = fit_plane(P, w)
                if float(np.max(np.abs(P @ pl['n'] - pl['d']))) < tol:
                    return pl
            return pr
        return None

    def fits_tri(pr, g):
        _y, d = project(pr, A_[g])
        if float(d.max()) >= tol:
            return False
        return abs(float(normal_at(pr, A_[g].mean(0))[0] @ Nf[g])) >= cosn

    def fits_many(pr, idx):
        """[fits_tri(pr, g) for g in idx] - in Rust am Stueck"""
        if ctx is not None and len(idx):
            c_, p_ = _prim_code(pr)
            return ctx.fits_many(c_, p_, [int(g) for g in idx], tol, cosn)
        return [fits_tri(pr, g) for g in idx]

    free = gid < 0
    n_todo = max(1, int(free.sum()))
    tick = time.time()
    for s in np.argsort(-area):
        if not free[s]:
            continue
        if progress and time.time() - tick > 0.25:
            tick = time.time()
            done_ = 1.0 - float(free.sum()) / n_todo
            progress(0.1 + 0.8 * done_, 'gebogene Flächen erkennen (%d gefunden)' % n_curved)
        # Keim-Umfeld: glatte Nachbarn bis 2 Ringe
        ring = [s]
        seen = {s}
        for _k in range(2):
            nxt = []
            for f in ring:
                for g in nb[f]:
                    if free[g] and g not in seen and float(Nf[f] @ Nf[g]) >= coss:
                        seen.add(g)
                        nxt.append(g)
            ring += nxt
        pr = fit_all(ring) if len(ring) >= 3 else None
        if pr is None:
            free[s] = False
            gid[s] = -2                                   # Freiform (oder nicht erkennbar): so lassen
            continue
        reg = [f for f, ok_ in zip(ring, fits_many(pr, ring)) if ok_]
        if s not in reg:
            free[s] = False
            gid[s] = -2
            continue
        for f in reg:
            free[f] = False
        k = 0
        for _stall in range(40):
            if ctx is not None:
                c_, p_ = _prim_code(pr)
                add = ctx.grow_curved(c_, p_, [int(x) for x in reg], k, free, coss, tol, cosn)
                free[add] = False
                reg += add
                k = len(reg)
            while k < len(reg):
                f = reg[k]
                k += 1
                for g in nb[f]:
                    if free[g] and float(Nf[f] @ Nf[g]) >= coss and fits_tri(pr, g):
                        free[g] = False
                        reg.append(g)
            # Wachstum stockt: Grundflaeche auf Bereich + glatte Randdreiecke neu anpassen (alle Typen) - passt der ganze
            # Bereich weiterhin, weiterwachsen (kurzes Kegelstueck sieht anfangs wie ein Zylinder aus)
            regset = set(reg)
            cand = list({g for f in reg for g in nb[f] if free[g] and g not in regset and float(Nf[f] @ Nf[g]) >= coss})
            if not cand:
                break
            pr2 = fit_all(reg + cand)
            if pr2 is None:
                pr2 = fit_all(reg)
                if pr2 is None:
                    break
            if not all(fits_many(pr2, reg[::max(1, len(reg) // 200)])):
                break
            acc_ = [g for g, ok_ in zip(cand, fits_many(pr2, cand)) if ok_]
            if not acc_:
                break
            pr = pr2
            for g in acc_:
                free[g] = False
                reg.append(g)
        pr2 = fit_all(reg)
        if pr2 is not None:
            pr = pr2
        gid[reg] = len(prims)
        prims.append(pr)
        n_curved += 1
    gid[gid == -1] = -2
    # 3b. Teilflaechen zusammenfassen: benachbarte Flaechen, auf die gemeinsam EINE Grundflaeche passt (Rundung in mehrere
    #     Zylinderstuecke zerfallen, Ebene durch Facettenstreifen geteilt ...), werden vereint - weniger Flaechen, weniger Kanten
    if MERGE:
        if progress:
            progress(0.88, 'Teilflächen zusammenfassen ...')
        gid, prims = _merge_groups(gid, prims, nb, A_, Nf, area, fit_all, tol)
        n_curved = sum(1 for p in prims if p['type'] != 'plane')
    if progress:
        progress(0.9, '%d gebogene Flächen erkannt, Punkte einrasten ...' % n_curved)
    # 4. Einrasten: Punkte auf ihre Flaechen (zwei Flaechen: Schnittlinie, mehr: Ecke) - abwechselnd projizieren
    vg = [set() for _ in range(len(V))]
    for f in range(len(F)):
        if gid[f] >= 0:
            for x in F[f]:
                vg[x].add(int(gid[f]))
    V2 = V.copy()
    moved = np.zeros(len(V))
    maxmove = 3.0 * tol
    groups = {}
    for i, gs in enumerate(vg):
        if gs:
            groups.setdefault(tuple(sorted(gs)), []).append(i)
    cos_x = math.cos(math.radians(20.0))
    for gs, idx in groups.items():
        idx = np.asarray(idx)
        X0 = V[idx].copy()
        gl = list(gs)
        if len(gl) > 1 and ctx is not None:
            # Rust: gleiche Auswahl und gleiche abwechselnde Projektion je Punkt (hc_rust.snap_points)
            cp_ = [_prim_code(prims[g]) for g in gl]
            X = np.asarray(rustcore.R.snap_points([c_ for c_, _p in cp_], [p_ for _c, p_ in cp_], np.ascontiguousarray(X0), cos_x)).reshape(-1, 3)
        elif len(gl) > 1:
            # nur Flaechen, die sich hier wirklich schneiden (Normalen > 20 Grad auseinander), gemeinsam einrasten - fast
            # tangentiale Nachbarn (Rundung geht in Rundung ueber) haben keine eindeutige Schnittlinie: dort die naechste Flaeche
            Nn = [normal_at(prims[g], X0) for g in gl]
            dist = np.stack([project(prims[g], X0)[1] for g in gl], 1)
            X = X0.copy()
            for j in range(len(idx)):
                use = [gl[int(np.argmin(dist[j]))]]
                for a_ in range(len(gl)):
                    if gl[a_] in use:
                        continue
                    if all(abs(float(Nn[a_][j] @ Nn[gl.index(u)][j])) < cos_x for u in use):
                        use.append(gl[a_])
                x = X0[j:j + 1].copy()
                for _it in range(30 if len(use) > 1 else 1):
                    xn = np.mean([project(prims[g], x)[0] for g in use], axis=0)
                    if np.abs(xn - x).max() < 1e-9:
                        x = xn
                        break
                    x = xn
                X[j] = x[0]
        else:
            X, _d = project(prims[gl[0]], X0)
        mv = np.linalg.norm(X - V[idx], axis=1)
        ok = mv <= maxmove
        V2[idx[ok]] = X[ok]
        moved[idx[ok]] = mv[ok]
    # Kein Dreieck darf beim Einrasten umklappen (schmale Dreiecke an Schnittlinien): Normale > 45 Grad gedreht oder Flaeche
    # fast null -> seine Punkte zurueck auf die Originallage; wiederholen, bis nichts mehr kippt
    cos45 = math.cos(math.radians(45.0))
    for _it in range(8):
        B = V2[F]
        cn = np.cross(B[:, 1] - B[:, 0], B[:, 2] - B[:, 0])
        an = np.linalg.norm(cn, axis=1)
        dn = (cn * Nf).sum(1) / np.maximum(an, 1e-30)
        badt = (dn < cos45) | (an < 0.1 * 2 * area)
        # Nachbarpaare, die jetzt gegeneinander geklappt sind (> 150 Grad), vorher aber nicht (< 120 Grad)
        nn_ = cn / np.maximum(an, 1e-30)[:, None]
        if ctx is not None:
            badt |= np.asarray(ctx.folded(np.ascontiguousarray(nn_)), dtype=bool)
        else:
            for f in range(len(F)):
                for g in nb[f]:
                    if g > f and float(nn_[f] @ nn_[g]) < -0.866 and float(Nf[f] @ Nf[g]) > -0.5:
                        badt[f] = badt[g] = True
        if not badt.any():
            break
        vb = np.unique(F[badt].ravel())
        vb = vb[moved[vb] > 0]
        if not len(vb):
            break
        V2[vb] = V[vb]
        moved[vb] = 0.0
    tris_in = len(F)
    if retess:
        # 5. Neu vernetzen: Ebenen mit wenigen Dreiecken aus ihrem Umriss, gebogene Flaechen fein (Sehnenfehler <= sag)
        if progress:
            progress(0.92, 'Ebenen neu triangulieren ...')
        F, gid = _retri_planes(V2, F, gid, prims)
        if progress:
            progress(0.95, 'gebogene Flächen fein neu vernetzen ...')
        # nur Flaechen, die sehr gut passen (Restfehler < tol/4, mindestens 8 Dreiecke): sonst landen neue Punkte auf leicht
        # verschiedenen Nachbarstuecken -> Stufen/unruhige Schattierung (Eisschaber: gerundeter Plattenrand)
        good = set()
        for g, pr in enumerate(prims):
            if pr['type'] == 'plane':
                continue
            fi = np.nonzero(np.asarray(gid) == g)[0]
            if len(fi) < 8:
                continue
            _y, dd = project(pr, V[np.asarray(F)[fi]].reshape(-1, 3))
            if float(dd.max()) < 0.25 * tol:
                good.add(g)
        V2, F, gid = _refine_curved(V2, F, gid, prims, sag if sag else SAG, max_tris, 3.0 * tol, good)
        V2 = _clip_to_planes(V2, F, gid, prims, tol)
    if progress:
        progress(0.99, 'Punkte eingerastet')
    T2 = V2[F]
    n_planes = sum(1 for p in prims if p['type'] == 'plane')
    info = dict(planes=n_planes, curved=n_curved, free=int((gid < 0).sum()), tris=len(F), tris_in=tris_in,
                max_move=float(moved.max()),
                mean_move=float(moved[moved > 0].mean()) if (moved > 0).any() else 0.0, tol=tol, time=time.time() - t0,
                types={t: sum(1 for p in prims if p['type'] == t) for t in ('plane', 'cylinder', 'sphere', 'cone', 'torus')})
    LAST.update(info)
    try:
        Nc = corner_normals(T2, gid, prims)
    except Exception:   # noqa
        Nc = None
    return dict(T=T2, gid=gid, prims=prims, info=info, N=Nc)


def regular_share(T, seeds=240, seed=1):
    """Lohnt sich der parametrische Import? Stichprobe ohne die ganze Rechnung (seit 0.177.0, Nutzer: Figur mit 1,95 Mio. Dreiecken,
    der Balken stand bei 3 %): an seeds Stellen (nach Flaeche verteilt) ein glattes Umfeld von rund 4 % der Modellgroesse nehmen und
    pruefen, ob es auf einer Ebene, einem Zylinder, einer Kugel, einem Kegel oder einem Torus liegt.
    -> Anteil 0..1 (technische Teile nahe 1, frei geformte Figuren nahe 0)"""
    from scipy.spatial import cKDTree
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    cr = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(cr, axis=1)
    T, cr, ln = T[ln > 0], cr[ln > 0], ln[ln > 0]
    if not len(T):
        return 0.0
    size = float(np.linalg.norm(T.reshape(-1, 3).max(0) - T.reshape(-1, 3).min(0)))
    tol = TOL_ABS + TOL_REL * size
    N, C = cr / ln[:, None], T.mean(1)
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(T), size=min(seeds, len(T)), replace=len(T) < seeds, p=ln / ln.sum())
    tree = cKDTree(C)
    cosn, coss, rad, ok, n = math.cos(math.radians(NORMAL_DEG)), math.cos(math.radians(SMOOTH_DEG)), 0.04 * size, 0, 0
    for s in pick:
        idx = np.asarray(tree.query_ball_point(C[s], rad), dtype=np.int64)
        if len(idx) > 1500:                                 # feines Netz: 1500 Dreiecke zeigen die Form genauso
            idx = rng.choice(idx, 1500, replace=False)
        if s not in idx:
            idx = np.append(idx, s)
        P_, n_ = T[idx], N[idx]
        # vom Keim aus glatt erreichbar (gemeinsame Ecken, Knick < SMOOTH_DEG); bei Stichproben genuegt die Normale nahe am Keim
        near = (n_ @ N[s]) > math.cos(math.radians(60.0))
        if len(idx) < 1500:
            key = {}
            for i, tri in enumerate(np.round(P_ / max(1e-6 * size, 1e-9)).astype(np.int64).tolist()):
                for v in tri:
                    key.setdefault(tuple(v), []).append(i)
            seen, todo = {int(np.flatnonzero(idx == s)[0])}, [int(np.flatnonzero(idx == s)[0])]
            keys = [[tuple(v) for v in tri] for tri in np.round(P_ / max(1e-6 * size, 1e-9)).astype(np.int64).tolist()]
            while todo:
                i = todo.pop()
                for v in keys[i]:
                    for j in key[v]:
                        if j not in seen and float(n_[i] @ n_[j]) > coss:
                            seen.add(j)
                            todo.append(j)
            sel = np.fromiter(seen, dtype=np.int64)
        else:
            sel = np.flatnonzero(near)
        n += 1
        P, Nv, w = P_[sel].reshape(-1, 3), np.repeat(n_[sel], 3, axis=0), np.repeat(ln[idx[sel]], 3)
        for kind in ('plane', 'cylinder', 'sphere', 'cone', 'torus'):
            try:
                pr = {'plane': lambda: fit_plane(P, w), 'cylinder': lambda: fit_cylinder(P, Nv, w), 'sphere': lambda: fit_sphere(P),
                      'cone': lambda: fit_cone(P, Nv, w), 'torus': lambda: fit_torus(P, Nv, w)}[kind]()
                if pr is None:
                    continue
                _y, d = project(pr, P)
                if float(d.max()) < tol and float(np.min(np.abs((normal_at(pr, P_[sel].mean(1)) * n_[sel]).sum(1)))) >= cosn:
                    ok += 1
                    break
            except Exception:  # noqa
                continue
    return ok / max(1, n)


def _cli(fin, fout):
    """Hilfsprozess (hc.worker, Aufgabe 'recon'): fin .npy mit Dreiecken -> fout .pickle; Fortschritt laufend in fout + '.p'."""
    import json
    import os
    import pickle

    def show(f, m):
        try:
            with open(fout + '.t', 'w', encoding='utf-8') as fh:
                json.dump([float(f), str(m)], fh)
            os.replace(fout + '.t', fout + '.p')
        except OSError:                                     # wird gerade gelesen: dann eben beim naechsten Mal
            pass
    res = reconstruct(np.load(fin), progress=show)
    with open(fout, 'wb') as fh:
        pickle.dump(res, fh, protocol=4)


def job(T):
    """reconstruct in einem eigenen Prozess: das Fenster bleibt bedienbar, „Abbrechen“ (hc.busy) wirkt sofort.
    Wirft busy.Cancelled beim Abbrechen."""
    import json
    import os
    import pickle
    import shutil
    import subprocess
    import sys
    import tempfile
    from . import busy, worker
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tmp = tempfile.mkdtemp(prefix='hc_recon_')
    fin, fout = os.path.join(tmp, 'in.npy'), os.path.join(tmp, 'out.pickle')
    proc = None
    try:
        np.save(fin, np.asarray(T, dtype=np.float64).reshape(-1, 3, 3))
        cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(root, 'honeycad.py')])
        kw = {'creationflags': 0x08000000} if os.name == 'nt' else {}
        proc = subprocess.Popen(cmd + ['--hc-worker', 'recon', fin, fout], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, **kw)
        worker.binde(proc)
        frac, text = 0.01, 'Netz wird vorbereitet ...'
        while proc.poll() is None:
            try:
                with open(fout + '.p', encoding='utf-8') as fh:
                    frac, text = json.load(fh)
            except (OSError, ValueError):
                pass
            if busy.tick(frac, 'Parametrischer Import: %s' % text):
                raise busy.Cancelled()
            time.sleep(0.03)
        if proc.returncode != 0 or not os.path.exists(fout):
            raise RuntimeError('Hilfsprozess: Rückgabe %s' % proc.returncode)
        with open(fout, 'rb') as fh:                        # vom eigenen Hilfsprozess geschrieben
            return pickle.load(fh)
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)


def _merge_groups(gid, prims, nb, A_, Nf, area, fit_all, tol, rounds=6):
    """Benachbarte Flaechen vereinen, wenn eine gemeinsame Grundflaeche passt (Abstand < tol, Normalen passend). Ebenen: gleiche
    Lage (Normalen < 0,5 Grad, Abstand < tol). Gierig, groesste Paare zuerst, mehrere Runden. -> (gid, prims) neu nummeriert."""
    gid = np.asarray(gid).copy()
    prims = list(prims)
    cos_p = math.cos(math.radians(0.5))
    for _r in range(rounds):
        # Nachbarschaft der Flaechen
        pairs = {}
        for f in range(len(gid)):
            a = int(gid[f])
            if a < 0:
                continue
            for g in nb[f]:
                b = int(gid[g])
                if b >= 0 and b != a:
                    k = (min(a, b), max(a, b))
                    pairs[k] = pairs.get(k, 0) + 1
        if not pairs:
            break
        members = {}
        for f, g in enumerate(gid.tolist()):
            if g >= 0:
                members.setdefault(g, []).append(f)
        sizes = {g: float(area[m].sum()) for g, m in members.items()}
        order = sorted(pairs, key=lambda k: -(sizes.get(k[0], 0) + sizes.get(k[1], 0)))
        done = set()
        merged = 0
        for a, b in order:
            if a in done or b in done:
                continue
            pa, pb = prims[a], prims[b]
            if (pa['type'] == 'plane') != (pb['type'] == 'plane'):
                continue
            reg = members[a] + members[b]
            if pa['type'] == 'plane':
                if abs(float(pa['n'] @ pb['n'])) < cos_p:
                    continue
                P = A_[reg].reshape(-1, 3)
                pl = fit_plane(P, np.repeat(area[reg], 3))
                if float(np.max(np.abs(P @ pl['n'] - pl['d']))) >= tol:
                    continue
                if float(pl['n'] @ pa['n']) < 0:
                    pl['n'], pl['d'] = -pl['n'], -pl['d']
                new = pl
            else:
                new = fit_all(reg)
                if new is None:
                    continue
            prims[a] = new
            gid[np.asarray(members[b])] = a
            members[a] = reg
            done.update((a, b))
            merged += 1
        if not merged:
            break
    # neu nummerieren (nur benutzte Flaechen)
    used = sorted({int(g) for g in gid.tolist() if g >= 0})
    remap = {g: i for i, g in enumerate(used)}
    gid = np.asarray([remap[g] if g >= 0 else g for g in gid.tolist()])
    return gid, [prims[g] for g in used]


def _snap(prims, gs, X, cos_x=math.cos(math.radians(20.0))):
    """Punkte X (n,3) auf die Flaechen gs einrasten: naechste Flaeche, dazu alle, die sie dort wirklich schneiden (Normalen
    > 20 Grad auseinander) -> Schnittlinie/Ecke per abwechselnder Projektion."""
    gl = [g for g in gs if g >= 0]
    if not gl:
        return X.copy()
    if len(gl) == 1:
        return project(prims[gl[0]], X)[0]
    Nn = [normal_at(prims[g], X) for g in gl]
    dist = np.stack([project(prims[g], X)[1] for g in gl], 1)
    out = X.copy()
    for j in range(len(X)):
        use = [int(np.argmin(dist[j]))]
        for a_ in range(len(gl)):
            if a_ not in use and all(abs(float(Nn[a_][j] @ Nn[u][j])) < cos_x for u in use):
                use.append(a_)
        x = X[j:j + 1].copy()
        for _it in range(30 if len(use) > 1 else 1):
            xn = np.mean([project(prims[gl[u]], x)[0] for u in use], axis=0)
            if np.abs(xn - x).max() < 1e-10:
                x = xn
                break
            x = xn
        out[j] = x[0]
    return out


def _retri_planes(V, F, gid, prims):
    """Jede erkannte Ebene aus ihrem Umriss (mit Loechern) neu triangulieren: wenige saubere Dreiecke statt vieler Nadeln.
    Randpunkte bleiben (gemeinsam mit den Nachbarflaechen), innere Punkte entfallen. Bei Problemen bleibt die Ebene wie sie war."""
    from .csg import _mf
    F = np.asarray(F)
    gid = np.asarray(gid)
    keepF = np.ones(len(F), dtype=bool)
    newF, newG = [], []
    for g, pr in enumerate(prims):
        if pr['type'] != 'plane':
            continue
        idx = np.nonzero(gid == g)[0]
        if len(idx) < 3:
            continue
        he = {}
        for f in idx:
            a, b, c = (int(x) for x in F[f])
            for u, v in ((a, b), (b, c), (c, a)):
                he[(u, v)] = he.get((u, v), 0) + 1
        nxt = {}
        bad = False
        for (u, v) in he:
            if (v, u) not in he:
                if u in nxt:
                    bad = True                       # Punkt mehrfach auf dem Rand (Einschnuerung): so lassen
                    break
                nxt[u] = v
        if bad or not nxt:
            continue
        loops = []
        seen = set()
        for s in nxt:
            if s in seen:
                continue
            loop = [s]
            seen.add(s)
            x = nxt[s]
            while x != s and x in nxt and x not in seen:
                loop.append(x)
                seen.add(x)
                x = nxt[x]
            if x != s:
                bad = True
                break
            loops.append(loop)
        if bad:
            continue
        n = pr['n']
        hh = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
        u_ = np.cross(n, hh)
        u_ /= np.linalg.norm(u_)
        v_ = np.cross(n, u_)
        pts = [np.column_stack([V[lp] @ u_, V[lp] @ v_]) for lp in loops]
        flat = [x for lp in loops for x in lp]
        try:
            tri = np.asarray(_mf.triangulate([np.ascontiguousarray(p, dtype=np.float64) for p in pts]))
        except Exception:   # noqa
            continue
        if len(tri) == 0 or len(tri) > len(idx):
            continue
        # Flaeche muss gleich bleiben (sonst Ueberlappungen) und alle neuen Dreiecke gleich orientiert
        P2 = np.vstack(pts)
        A2 = 0.5 * np.cross(P2[tri[:, 1]] - P2[tri[:, 0]], P2[tri[:, 2]] - P2[tri[:, 0]])
        Ao = V[F[idx]]
        Ao = 0.5 * np.linalg.norm(np.cross(Ao[:, 1] - Ao[:, 0], Ao[:, 2] - Ao[:, 0]), axis=1).sum()
        if (A2 <= 0).any() or abs(A2.sum() - Ao) > 1e-6 * max(Ao, 1.0) + 1e-9:
            continue
        keepF[idx] = False
        fl = np.asarray(flat)
        newF.append(fl[tri])
        newG.append(np.full(len(tri), g))
    if not newF:
        return F, gid
    F2 = np.vstack([F[keepF]] + newF)
    g2 = np.concatenate([gid[keepF]] + newG)
    return F2, g2


def _refine_curved(V, F, gid, prims, sag, max_tris, maxdev=0.5, good=None):
    """Gebogene Flaechen fein neu vernetzen: Kanten, deren Mitte weiter als sag von der erkannten Flaeche liegt, werden geteilt
    (neuer Punkt exakt auf der Flaeche bzw. auf der Schnittlinie zweier Flaechen) - je Runde hoechstens eine Kante pro Dreieck
    (laengste Abweichung zuerst), damit das Netz geschlossen bleibt."""
    V = [tuple(p) for p in np.asarray(V)]
    F = [list(map(int, f)) for f in np.asarray(F)]
    gid = list(map(int, gid))
    curved = {g for g, p in enumerate(prims) if p['type'] != 'plane' and (good is None or g in good)}
    for _round in range(16):
        if len(F) >= max_tris:
            break
        # Kanten -> Dreiecke
        em = {}
        for fi, f in enumerate(F):
            for k in range(3):
                a, b = f[k], f[(k + 1) % 3]
                em.setdefault((min(a, b), max(a, b)), []).append(fi)
        cand = []
        # nur Kanten INNERHALB einer gut passenden gebogenen Flaeche (beide Dreiecke dieselbe Flaeche)
        keys = [e for e, fs in em.items() if len(fs) == 2 and gid[fs[0]] == gid[fs[1]] and gid[fs[0]] in curved]
        if not keys:
            break
        Va = np.asarray(V)
        E = np.asarray(keys)
        M = 0.5 * (Va[E[:, 0]] + Va[E[:, 1]])
        gsets = [tuple(sorted({gid[f] for f in em[e]})) for e in keys]
        # Ziel der Mitte: je Gruppenmenge gesammelt einrasten
        tgt = M.copy()
        byg = {}
        for i, gs in enumerate(gsets):
            byg.setdefault(gs, []).append(i)
        for gs, ii in byg.items():
            if any(g < 0 for g in gs):
                continue                                  # an Freiform: nicht teilen
            ii = np.asarray(ii)
            tgt[ii] = _snap(prims, gs, M[ii])
        dev = np.linalg.norm(tgt - M, axis=1)
        # Plausibel: die Mitte einer Sehne liegt hoechstens L/4 (Halbkreis: L/2) neben der Flaeche - weiter weg ist ein
        # falscher Treffer (andere Stelle der Flaeche, Kegelspitze ...): nicht teilen
        Le = np.linalg.norm(Va[E[:, 1]] - Va[E[:, 0]], axis=1)
        dev = np.where(dev <= np.minimum(0.25 * Le, maxdev), dev, 0.0)
        order = np.argsort(-dev)
        used = set()
        splits = []
        for i in order:
            if dev[i] <= sag:
                break
            fs = em[keys[i]]
            if any(f in used for f in fs):
                continue
            used.update(fs)
            splits.append(i)
            if len(F) + 2 * len(splits) >= max_tris:
                break
        if not splits:
            break
        for i in splits:
            a, b = keys[i]
            m = len(V)
            V.append(tuple(tgt[i]))
            for fi in em[keys[i]]:
                f = F[fi]
                k = next(k for k in range(3) if {f[k], f[(k + 1) % 3]} == {a, b})
                p, q, r = f[k], f[(k + 1) % 3], f[(k + 2) % 3]
                F[fi] = [p, m, r]
                F.append([m, q, r])
                gid.append(gid[fi])
    return np.asarray(V), np.asarray(F), np.asarray(gid)


def _clip_to_planes(V, F, gid, prims, tol):
    """Tangentialer Uebergang Rundung -> Ebene: der angepasste Zylinder liegt im Rahmen der Toleranz minimal schief und ragt
    sonst knapp ueber die Ebene (z. B. 0,04 mm ueber die Deckflaeche). Punkte gebogener Flaechen, die weniger als tol ueber eine
    angrenzende Ebene hinausragen, werden auf die Ebene zurueckgesetzt."""
    V = np.asarray(V, dtype=np.float64).copy()
    F = np.asarray(F)
    gid = np.asarray(gid)
    vg = {}
    for f, g in zip(F.tolist(), gid.tolist()):
        for x in f:
            vg.setdefault(x, set()).add(g)
    adj = {}
    for gs in vg.values():
        pl = [g for g in gs if g >= 0 and prims[g]['type'] == 'plane']
        cu = [g for g in gs if g >= 0 and prims[g]['type'] != 'plane']
        for c in cu:
            adj.setdefault(c, set()).update(pl)
    for c, pls in adj.items():
        vi = np.unique(F[gid == c].ravel())
        for p in pls:
            n, d = prims[p]['n'], prims[p]['d']
            s = V[vi] @ n - d
            m = (s > 0) & (s < tol)
            V[vi[m]] -= np.outer(s[m], n)
    return V


def corner_normals(T, gid, prims, smooth_deg=25.0):
    """Schattier-Normalen je Dreiecksecke (n,3,3): gebogene Flaechen bekommen die exakte Normale ihrer erkannten Flaeche (glatt,
    keine sichtbaren Facetten); tangential aneinanderliegende Teilflaechen werden an gemeinsamen Punkten gemittelt; Ebenen und
    nicht erkannte Dreiecke bleiben flach; echte Kanten (Normalen > smooth_deg auseinander) bleiben scharf."""
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    gid = np.asarray(gid)
    fn = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    fn /= np.maximum(np.linalg.norm(fn, axis=1), 1e-30)[:, None]
    N = np.repeat(fn[:, None, :], 3, axis=1).copy()
    for g in np.unique(gid):
        if g < 0 or prims[g]['type'] == 'plane':
            continue
        idx = np.nonzero(gid == g)[0]
        # minimal zur Dreiecksmitte versetzt auswerten: an Kegelspitze/Kugelpol ist die Normale sonst nicht definiert
        Tc = T[idx]
        X = (Tc + 0.03 * (Tc.mean(1, keepdims=True) - Tc)).reshape(-1, 3)
        nn = normal_at(prims[g], X).reshape(-1, 3, 3)
        sgn = np.sign(np.einsum('ijk,ik->ij', nn, fn[idx]))
        sgn[sgn == 0] = 1.0
        N[idx] = nn * sgn[..., None]
    # an gemeinsamen Punkten tangentialer Flaechen mitteln (Naht zwischen Teilflaechen unsichtbar) - je Ecke nur ueber die
    # Nachbarnormalen, die selbst innerhalb von smooth_deg liegen (Deckel/Ebenen an echten Kanten fliessen nicht ein)
    key = np.round(T.reshape(-1, 3), 6)
    _u, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    Nf = N.reshape(-1, 3).copy()
    curved = np.repeat(np.array([g >= 0 and prims[g]['type'] != 'plane' for g in gid]), 3)
    cos_s = math.cos(math.radians(smooth_deg))
    order = np.argsort(inv, kind='stable')
    iv = inv[order]
    cuts = np.nonzero(np.diff(iv))[0] + 1
    out = Nf.copy()
    for grp in np.split(order, cuts):
        if len(grp) < 2 or not curved[grp].any():
            continue
        G = Nf[grp]
        sim = (G @ G.T) > cos_s
        A = sim.astype(float) @ G
        A /= np.maximum(np.linalg.norm(A, axis=1), 1e-30)[:, None]
        cg = curved[grp]
        out[grp[cg]] = A[cg]
    Nf = out
    return Nf.reshape(-1, 3, 3)


def boundary_keys(T, gid, nd=4):
    """Echte Kanten = Netzkanten zwischen zwei verschiedenen Flaechen (oder an Freiform) -> Menge von Kanten-Schluesseln
    (gerundete Endpunkte), passend zu find_sharp_edges (C0/C1)."""
    out = set()
    T = np.asarray(T).reshape(-1, 3, 3)
    key = lambda p: tuple(round(float(x), nd) for x in p)
    em = {}
    for f in range(len(T)):
        for k in range(3):
            a, b = key(T[f][k]), key(T[f][(k + 1) % 3])
            em.setdefault((min(a, b), max(a, b)), []).append(int(gid[f]))
    for e, gs in em.items():
        if len(set(gs)) > 1 or any(g < 0 for g in gs):
            out.add(e)
    return out


def edge_filter(T, gid, tol=1e-3):
    """Filter fuer fillet.find_sharp_edges: eine (zusammengefasste) Kante ist echt, wenn sie auf Grenzen zwischen zwei
    verschiedenen erkannten Flaechen liegt (oder an Freiform). T, gid: Dreiecke in denselben Koordinaten wie die Kanten."""
    from scipy.spatial import cKDTree
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    keys = boundary_keys(T, gid, nd=5)
    if not keys:
        return lambda e: False
    S = np.asarray([[a, b] for a, b in keys], dtype=np.float64)
    M = 0.5 * (S[:, 0] + S[:, 1])
    L = np.linalg.norm(S[:, 1] - S[:, 0], axis=1)
    tr = cKDTree(M)
    rmax = float(L.max()) * 0.5 + tol

    def on_boundary(P):
        idx = tr.query_ball_point(P, rmax)
        if not idx:
            return False
        A, B = S[idx, 0], S[idx, 1]
        d = B - A
        t = np.clip(((P - A) * d).sum(1) / np.maximum((d * d).sum(1), 1e-30), 0, 1)
        return float(np.min(np.linalg.norm(P - (A + d * t[:, None]), axis=1))) < tol

    def flt(e):
        a, b = np.asarray(e['C0'], dtype=float), np.asarray(e['C1'], dtype=float)
        return on_boundary(0.5 * (a + b)) and on_boundary(0.75 * a + 0.25 * b) and on_boundary(0.25 * a + 0.75 * b)
    return flt
