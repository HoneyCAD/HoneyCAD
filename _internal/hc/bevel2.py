# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Selektives Glaetten als topologisches Bevel nach Blenders Prinzip (bmesh_bevel.cc) - fuer jede Kante und jede Ecke.

Das Netz wird nicht mit Schneidkoerpern bearbeitet, sondern direkt umgebaut:
  1. Netz: gemeinsame Punkte, Flaechen als Polygone (ebene Vielecke der Grundform bzw. Dreiecke einer STL), Halbkanten.
  2. Je Punkt mit gerundeten Kanten wird der Flaechenfaecher in Sektoren geteilt (zwischen je zwei gerundeten Kanten). Jeder Sektor
     bekommt EINEN Randpunkt:
       - ebener Sektor: Schnitt der beiden Versatzlinien (Abstand d = r * tan(Knick/2) von der Kante, in der Flaeche),
       - Sektor mit einer ungerundeten Knickkante: der Randpunkt gleitet auf dieser Kante (wie Blenders "loop slide"),
       - mehrere Knickkanten: auf der mittleren.
     Alle Flaechen des Sektors ersetzen den Punkt durch diesen Randpunkt.
  3. Je gerundeter Kante ein Streifen zwischen den Profilen ihrer beiden Enden. Profil = Kreisbogen als rationale quadratische
     Bezierkurve (Anfang, Ecke, Ende; Gewicht cos(Knick/2)) mit N Schritten - exakt rund, konvex wie konkav.
  4. Kettenende (nur eine gerundete Kante am Punkt): zwei Randpunkte auf den Nachbarkanten; liegt genau eine Flaeche dazwischen,
     wird das Profil in diese Endflaeche projiziert (wie Blender), sonst wird vom Punkt aus aufgefaechert.
  5. Die uebrigen Loecher (Ecken mit 2+ gerundeten Kanten) werden gefuellt: 2 Kanten = Uebergang zwischen den beiden Profilen,
     3+ Kanten = Eckflicken aus Ringen auf einer an den Rand angepassten Kugel (wuerfelartige Ecke: exakt eine Kugel).
  6. Pruefung: geschlossen (manifold3d), keine umgeklappten Flaechen; sonst Radius verkleinern (wie Blenders "Clamp Overlap").
"""
import math, os
from itertools import chain

import numpy as np

from . import csg

LAST = {'r': None, 'clamped': False, 'info': ''}
_MEMO = {}          # Netz-Fingerabdruck -> {Punkt: Versatzfaktor}, {Punkte ohne Rundung}: der naechste Klick setzt dort fort


# ---------------------------------------------------------------- Netz
class Mesh:
    def __init__(self, polys, tol=2e-3, collapse=0.0):
        # Punkte verschmelzen, die naeher als tol beieinander liegen (STL: fast doppelte Punkte -> sonst Kanten der Laenge 0)
        allp = np.asarray([q for p in polys for q in p.v], dtype=np.float64).reshape(-1, 3)
        rep = np.arange(len(allp))
        if len(allp):
            from scipy.spatial import cKDTree
            pairs = cKDTree(allp).query_pairs(tol, output_type='ndarray')
            par = np.arange(len(allp))

            def find(x):
                while par[x] != x:
                    par[x] = par[par[x]]
                    x = par[x]
                return x
            for a_, b_ in pairs.tolist():
                ra, rb = find(a_), find(b_)
                if ra != rb:
                    par[max(ra, rb)] = min(ra, rb)
            if collapse > 0:
                # Edge Collapse: nur ECHTE Netzkanten kuerzer als 'collapse' zusammenziehen (Mikro-Fasen/-Streifen einer STL, z. B.
                # 0,04 mm hohe Streifen entlang einer Kante) - anders als Abstands-Verschmelzen werden keine fremden Flaechen vereint.
                # Es bleibt der Punkt auf der SCHAERFEREN Kante erhalten (Knick der anliegenden Flaechen): so wandert eine scharfe Kante
                # nicht auf die Unterseite eines Mikrostreifens, und der Streifen faellt zu einer Linie zusammen (danach _fix_slivers).
                nrm = np.asarray([_unit(np.asarray(p.n, dtype=np.float64)) for p in polys]).reshape(-1, 3)
                en = {}
                pos_ = 0
                for pi, p in enumerate(polys):
                    k_ = len(p.v)
                    for j in range(k_):
                        ra, rb = find(pos_ + j), find(pos_ + (j + 1) % k_)
                        if ra != rb:
                            en.setdefault((min(ra, rb), max(ra, rb)), []).append(pi)
                    pos_ += k_
                sharp = np.zeros(len(allp))
                for (ra, rb), fs in en.items():
                    if len(fs) == 2:
                        c_ = float(np.dot(nrm[fs[0]], nrm[fs[1]]))
                        if c_ < 1.0:
                            ang = math.acos(max(-1.0, c_))
                            sharp[ra] = max(sharp[ra], ang)
                            sharp[rb] = max(sharp[rb], ang)
                pos_ = 0
                for p in polys:
                    k_ = len(p.v)
                    for j in range(k_):
                        a_, b_ = pos_ + j, pos_ + (j + 1) % k_
                        if np.linalg.norm(allp[a_] - allp[b_]) < collapse:
                            ra, rb = find(a_), find(b_)
                            if ra != rb:
                                if abs(sharp[ra] - sharp[rb]) > 1e-3:
                                    keep, gone = (ra, rb) if sharp[ra] > sharp[rb] else (rb, ra)
                                else:
                                    keep, gone = min(ra, rb), max(ra, rb)
                                par[gone] = keep
                    pos_ += k_
            rep = np.asarray([find(i) for i in range(len(allp))])
        keys, V, faces, cols, fn = {}, [], [], [], []
        pos = 0
        for p in polys:
            f = []
            for q in p.v:
                k = int(rep[pos])
                pos += 1
                i = keys.get(k)
                if i is None:
                    i = keys[k] = len(V)
                    V.append(tuple(float(x) for x in allp[k]))
                if not f or f[-1] != i:
                    f.append(i)
            while len(f) > 1 and f[0] == f[-1]:
                f.pop()
            if len(f) >= 3 and len(set(f)) == len(f):
                faces.append(f)
                cols.append(p.col)
                fn.append(p.n)
        faces, cols, fn = _fix_slivers(np.asarray(V, dtype=np.float64), faces, cols, fn, tol)
        # gleiche Flaeche zweimal mit entgegengesetztem Umlauf (Null-Dicke-Doppelflaeche aus STL): beide entfernen
        seen = {}
        for fi, f in enumerate(faces):
            seen.setdefault(frozenset(f), []).append(fi)
        drop = set()
        for fs in seen.values():
            if len(fs) >= 2:
                for i in range(len(fs)):
                    for j in range(i + 1, len(fs)):
                        a, b = faces[fs[i]], faces[fs[j]]
                        if fs[i] in drop or fs[j] in drop or len(a) != len(b):
                            continue
                        k = b.index(a[0])
                        rb = b[k:] + b[:k]
                        if [rb[0]] + rb[1:][::-1] == a:
                            drop.update((fs[i], fs[j]))
        if drop:
            faces = [f for i, f in enumerate(faces) if i not in drop]
            cols = [c for i, c in enumerate(cols) if i not in drop]
            fn = [x for i, x in enumerate(fn) if i not in drop]
        self.V = np.asarray(V, dtype=np.float64)
        self.F = faces
        self.col = cols
        self.N = np.asarray([_unit(np.asarray(n, dtype=np.float64)) for n in fn]) if fn else np.zeros((0, 3))
        self.he = {}
        for fi, f in enumerate(faces):
            for i in range(len(f)):
                self.he[(f[i], f[(i + 1) % len(f)])] = (fi, i)
        self.ok = all((b, a) in self.he for (a, b) in self.he) and len(self.he) == sum(len(f) for f in faces)
        if self.ok:
            self._merge_planar()
        self.vf = {}
        for fi, f in enumerate(self.F):
            for x in f:
                self.vf.setdefault(x, fi)

    def _merge_planar(self, cos_tol=math.cos(math.radians(0.05)), dist_tol=1e-4, keep=(), keep_edges=()):
        """Zusammenhaengende ebene Dreiecke/Vielecke gleicher Farbe zu EINEM Vieleck vereinen (wie Blenders "Limited Dissolve") -
        nur wenn der Bereich genau einen Rand hat (keine Loecher). Lange, duenne Dreiecke einer STL stoeren dann nicht mehr: der
        Bereich wird nach dem Runden aus seinem Rand neu trianguliert."""
        F, V = self.F, self.V
        nF = len(F)
        parent = list(range(nF))

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x
        offs = [float(np.dot(self.N[i], V[F[i][0]])) for i in range(nF)]
        for (a, b), (fi, _i) in self.he.items():
            if a > b:
                continue
            fj = self.he[(b, a)][0]
            if self.col[fi] != self.col[fj] or (a, b) in keep_edges:
                continue                                 # gewaehlte Kanten nie wegfassen
            if float(np.dot(self.N[fi], self.N[fj])) > cos_tol and abs(offs[fi] - offs[fj]) < dist_tol:
                ra, rb = find(fi), find(fj)
                if ra != rb:
                    parent[ra] = rb
        groups = {}
        for i in range(nF):
            groups.setdefault(find(i), []).append(i)
        if all(len(g) == 1 for g in groups.values()):
            return
        newF, newC, newN = [], [], []
        for g in groups.values():
            if len(g) == 1:
                i = g[0]
                newF.append(F[i]); newC.append(self.col[i]); newN.append(self.N[i])
                continue
            gs = set(g)
            nxt = {}
            for i in g:
                f = F[i]
                for k in range(len(f)):
                    a, b = f[k], f[(k + 1) % len(f)]
                    if self.he[(b, a)][0] not in gs:
                        if a in nxt:
                            nxt = None
                            break
                        nxt[a] = b
                if nxt is None:
                    break
            loop = None
            if nxt:
                s0 = next(iter(nxt))
                loop = [s0]
                x = nxt[s0]
                while x != s0 and x in nxt and len(loop) <= len(nxt):
                    loop.append(x)
                    x = nxt[x]
                if x != s0 or len(loop) != len(nxt):
                    loop = None                       # mehrere Raender (Loch) oder unsauber: Dreiecke behalten
            if loop is None or len(loop) < 3:
                for i in g:
                    newF.append(F[i]); newC.append(self.col[i]); newN.append(self.N[i])
            else:
                newF.append(loop); newC.append(self.col[g[0]]); newN.append(self.N[g[0]])
        # Zwischenpunkte mit nur 2 anliegenden Flaechen (gerade Kante zwischen zwei Vielecken) entfernen
        deg = {}
        for f in newF:
            for x in f:
                deg[x] = deg.get(x, 0) + 1
        drop = {x for x, dgr in deg.items() if dgr == 2 and x not in keep}
        if drop:
            # nur Punkte entfernen, deren beide Flaechen danach noch mindestens 3 Ecken haben (sonst Netz kaputt)
            for _r in range(3):
                bad = set()
                for f in newF:
                    rest = [x for x in f if x not in drop]
                    if len(rest) < 3:
                        bad.update(x for x in f if x in drop)
                if not bad:
                    break
                drop -= bad
            newF = [[x for x in f if x not in drop] for f in newF]
        self.F, self.col, self.N = newF, newC, np.asarray(newN)
        self.he = {}
        for fi, f in enumerate(self.F):
            for i in range(len(f)):
                self.he[(f[i], f[(i + 1) % len(f)])] = (fi, i)
        self.ok = all((b, a) in self.he for (a, b) in self.he) and len(self.he) == sum(len(f) for f in self.F)
        self.vf = {}
        for fi, f in enumerate(self.F):
            for x in f:
                self.vf.setdefault(x, fi)

    def fan(self, v, f0):
        """Flaechen um Punkt v (Reihenfolge wie der Umlaufsinn der Flaechen): [(f, i_corner, n)], n = naechster Punkt von v in f;
        zwischen fan[k] und fan[k+1] liegt die Kante (v, n_k)."""
        out = []
        f = f0
        for _ in range(512):
            fl = self.F[f]
            i = fl.index(v)
            n = fl[(i + 1) % len(fl)]
            out.append((f, i, n))
            g = self.he.get((n, v))
            if g is None:
                return None
            f = g[0]
            if f == f0:
                return out
        return None


def _sliver_look(V, faces, lim):
    """Alle Flaechen auf einmal vorsortieren -> (Nummern, die zu einer Linie zusammengefallen sein koennten, Halbkanten gegenueber ihren Kanten
    {(a, b): [Flaechen]}). Meist sind es keine oder eine Handvoll unter Hunderttausenden; genau geprueft werden nur sie."""
    n = np.fromiter(map(len, faces), np.int64, len(faces))
    flat = np.fromiter(chain.from_iterable(faces), np.int64, int(n.sum()))
    start = np.cumsum(n) - n
    maybe = []
    for k in np.unique(n[n >= 3]).tolist():
        fi = np.nonzero(n == k)[0]
        P = V[flat[start[fi][:, None] + np.arange(k)]]
        L = np.linalg.norm(np.roll(P, -1, axis=1) - P, axis=2)
        row, j = np.arange(len(fi)), L.argmax(axis=1)
        ln = L[row, j]
        a, d = P[row, j], P[row, (j + 1) % k] - P[row, j]
        q = P[row[:, None], (j[:, None] + 2 + np.arange(k - 2)) % k] - a[:, None]
        t = np.einsum('mij,mj->mi', q, d) / np.maximum(ln * ln, 1e-300)[:, None]
        h = np.linalg.norm(q - t[..., None] * d[:, None], axis=2)
        hit = ((h <= lim * (1 + 1e-9) + 1e-15) & (t > -1e-9) & (t < 1 + 1e-9)).all(axis=1)
        hit |= (L >= (ln * (1 - 1e-9))[:, None]).sum(axis=1) > 1                     # zwei gleich lange Kanten: genau pruefen, welche gilt
        maybe.append(fi[hit])
    maybe = np.sort(np.concatenate(maybe)) if maybe else np.zeros(0, np.int64)
    he = {}
    if len(maybe):
        nxt = np.arange(len(flat)) + 1
        nxt[start[n > 0] + n[n > 0] - 1] = start[n > 0]
        face = np.repeat(np.arange(len(n)), n)
        big = len(V)
        own = np.zeros(len(n), bool)
        own[maybe] = True
        own = own[face]
        for i in np.nonzero(np.isin(flat * big + flat[nxt], flat[nxt][own] * big + flat[own]))[0].tolist():
            he.setdefault((int(flat[i]), int(flat[nxt[i]])), []).append(int(face[i]))
    return maybe.tolist(), he


def _fix_slivers(V, faces, cols, fn, tol, lim=None):
    """Nach dem Zusammenlegen zu einer Linie zusammengefallene Dreiecke (dritter Punkt liegt auf der langen Kante) entfernen und
    ihren mittleren Punkt in die Nachbarflaeche jenseits der langen Kante einfuegen - wie Blenders "Merge by Distance"; das Netz
    bleibt dabei geschlossen."""
    if lim is None:
        lim = max(tol, 0.06)              # Mikro-Streifen (z. B. 0,04 mm hohe Fase entlang einer Kante) ebenfalls aufloesen
    for _round in range(40):
        maybe, he = _sliver_look(V, faces, lim)
        drop, ins, locked, taken = set(), {}, set(), set()
        for fi in maybe:
            if fi in drop or fi in locked:
                continue
            f = faces[fi]
            # auch Vielecke: ein zu einer Linie zusammengefallener Streifen kann durch eine vorige Runde schon mehr Ecken haben
            nf = len(f)
            P = V[f]
            L = [np.linalg.norm(P[(i + 1) % nf] - P[i]) for i in range(nf)]
            k = int(np.argmax(L))
            a, b = f[k], f[(k + 1) % nf]
            cs = [f[(k + 2 + j) % nf] for j in range(nf - 2)]       # Weg b -> c1 -> ... -> a
            dab = V[b] - V[a]
            ln = float(np.linalg.norm(dab))
            if ln < 1e-12:
                continue
            okc = True
            ts = []
            for c in cs:
                t = float(np.dot(V[c] - V[a], dab)) / (ln * ln)
                h = float(np.linalg.norm(V[c] - V[a] - t * dab))
                if h > lim or not (0.0 < t < 1.0):
                    okc = False
                    break
                ts.append(t)
            if not okc or any(ts[j] < ts[j + 1] for j in range(len(ts) - 1)):   # Reihenfolge b -> a (t faellt)
                continue
            g = he.get((b, a), [])
            g = [x for x in g if x != fi and x not in drop]
            if len(g) != 1 or g[0] in locked or g[0] in taken:
                continue
            # Nachbarflaechen an den anderen Kanten duerfen in dieser Runde nicht selbst wegfallen
            drop.add(fi)
            ins[(g[0], b, a)] = cs
            taken.add(g[0])
            locked.add(g[0])
            path = [b] + cs + [a]
            for j in range(len(path) - 1):
                locked.update(he.get((path[j + 1], path[j]), []))
        if not drop:
            break
        for (gi, b, a), c in ins.items():
            fl = faces[gi]
            for i in range(len(fl)):
                if fl[i] == b and fl[(i + 1) % len(fl)] == a:
                    faces[gi] = fl[:i + 1] + list(c) + fl[i + 1:]
                    break
        keep = [i for i in range(len(faces)) if i not in drop]
        faces = [faces[i] for i in keep]
        cols = [cols[i] for i in keep]
        fn = [fn[i] for i in keep]
    return faces, cols, fn


def _unit(v):
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-30 else v * 0.0


def _inward(V, F, f, a, b, nrm):
    """Richtung in der Ebene der Flaeche f senkrecht zur Kante a-b, ins Innere der Flaeche - aus dem Umlaufsinn (das Innere liegt
    links der Kante in Umlaufrichtung), auch fuer nicht-konvexe Vielecke richtig."""
    fl = F[f]
    n_ = len(fl)
    fwd = any(fl[i] == a and fl[(i + 1) % n_] == b for i in range(n_))
    d = _unit(V[b] - V[a]) if fwd else _unit(V[a] - V[b])
    return _unit(np.cross(nrm, d))


def _line_meet(p1, d1, p2, d2, nrm):
    """Schnitt zweier Geraden in einer Ebene (Normale nrm); parallel -> None."""
    m = np.array([[np.dot(d1, d1), -np.dot(d1, d2)], [np.dot(d1, d2), -np.dot(d2, d2)]])
    rhs = np.array([np.dot(p2 - p1, d1), np.dot(p2 - p1, d2)])
    det = np.linalg.det(m)
    if abs(det) < 1e-10 * max(1.0, abs(m).max() ** 2):
        return None
    s, t = np.linalg.solve(m, rhs)
    return 0.5 * ((p1 + d1 * s) + (p2 + d2 * t))


def _profile(S0, S1, M, phi, n):
    """Kreisbogen (rationale quadratische Bezierkurve) von S0 ueber die Ecke M nach S1, n Abschnitte -> (n+1, 3)."""
    w = math.cos(phi / 2.0)
    out = []
    for i in range(n + 1):
        t = i / float(n)
        a, b, c = (1 - t) ** 2, 2 * t * (1 - t) * w, t * t
        out.append((a * S0 + b * M + c * S1) / (a + b + c))
    return np.asarray(out)


# ---------------------------------------------------------------- Triangulierung
def _ear_clip(P, idx):
    """Polygon (Indizes idx, Punkte P) -> Dreiecke (Ohrenschneiden in der Ebene der Newell-Normale)."""
    n = len(idx)
    if n == 3:
        return [tuple(idx)]
    pts = P[idx]
    nrm = np.zeros(3)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        nrm += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
    nrm = _unit(nrm)
    ax = _unit(np.cross(nrm, [1.0, 0, 0] if abs(nrm[0]) < 0.9 else [0, 1.0, 0]))
    ay = np.cross(nrm, ax)
    q = np.stack([pts @ ax, pts @ ay], 1)
    rem = list(range(n))
    tris = []

    def cross2(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    guard = 0
    while len(rem) > 3 and guard < 10 * n:
        guard += 1
        m = len(rem)
        best = None
        for j in range(m):
            i0, i1, i2 = rem[j - 1], rem[j], rem[(j + 1) % m]
            a, b, c = q[i0], q[i1], q[i2]
            cr = cross2(a, b, c)
            if cr <= 1e-14:
                continue
            inside = False
            for k in rem:
                if k in (i0, i1, i2):
                    continue
                p = q[k]
                if cross2(a, b, p) >= -1e-14 and cross2(b, c, p) >= -1e-14 and cross2(c, a, p) >= -1e-14:
                    inside = True
                    break
            if inside:
                continue
            # bestes Ohr: groesster kleinster Winkel (keine Splitter)
            la, lb, lc = np.linalg.norm(b - a), np.linalg.norm(c - b), np.linalg.norm(a - c)
            qual = cr / max(la * la + lb * lb + lc * lc, 1e-30)
            if best is None or qual > best[0]:
                best = (qual, j)
        if best is None:
            break
        j = best[1]
        tris.append((idx[rem[j - 1]], idx[rem[j]], idx[rem[(j + 1) % m]]))
        rem.pop(j)
    if len(rem) == 3:
        tris.append((idx[rem[0]], idx[rem[1]], idx[rem[2]]))
    elif len(rem) > 3:                                   # nicht sauber zerlegbar: Faecher (Pruefung entscheidet spaeter)
        for j in range(1, len(rem) - 1):
            tris.append((idx[rem[0]], idx[rem[j]], idx[rem[j + 1]]))
    return tris


def _fit_sphere(P):
    """Kugel durch Punkte (algebraisch, kleinste Quadrate) -> (Mitte, Radius) oder None."""
    A = np.hstack([2 * P, np.ones((len(P), 1))])
    b = (P * P).sum(1)
    try:
        sol, *_ = np.linalg.lstsq(A, b, rcond=None)
    except Exception:  # noqa
        return None
    c = sol[:3]
    r2 = sol[3] + c @ c
    if r2 <= 0:
        return None
    return c, math.sqrt(r2)


def _fail(msg):
    LAST['info'] = msg
    return None


# ---------------------------------------------------------------- Kern
def bevel(polys, sel, steps, rscale=1.0, vscale=None):
    """polys: CPoly-Liste (geschlossenes Netz); sel: {(a, b) Punktpaar-Schluessel der Kante: (r, phi)} -> (V, Dreiecke, Farben) oder None.
    sel wird ueber Kantenkoordinaten angegeben (siehe select_from_edges)."""
    M = sel['mesh']
    V, F = M.V, M.F
    bev = sel['edges']                     # {(min, max): r}
    if not bev and not sel.get('corners'):
        return None
    N = max(2, int(steps))
    newV = [p for p in V]

    def addv(p):
        newV.append(np.asarray(p, dtype=np.float64))
        return len(newV) - 1

    def isb(a, b):
        return (min(a, b), max(a, b)) in bev

    def rad(a, b):
        return bev[(min(a, b), max(a, b))] * rscale

    def phi_of(a, b):
        g1, g2 = M.he[(a, b)][0], M.he[(b, a)][0]
        return math.acos(max(-1.0, min(1.0, float(np.dot(M.N[g1], M.N[g2])))))

    vscale = vscale or {}

    def dist(a, b):
        return _dist0(a, b) * vscale.get(a, 1.0)

    def _dist0(a, b):
        # Tangentenabstand des Rundungsradius; bei sehr spitzen Schneiden begrenzt (3 r ~ 143 Grad Knick), sonst laeuft die
        # Rundung weit in die Flaechen (wie Blenders Clamp Overlap)
        ph = phi_of(a, b)
        r_ = rad(a, b)
        return min(r_ * math.tan(min(ph, math.radians(170)) / 2.0), 3.0 * r_)

    corners_v = {v: r_ for v, r_ in sel.get('corners', {}).items()}
    verts = {a for k in bev for a in k} | set(corners_v)
    domes = {}
    corner = {}                            # (f, v) -> Liste neuer Punkt-Indizes, die die Ecke v in Flaeche f ersetzen
    side = {}                              # (f, v) -> Randpunkt fuer Streifen (Flaeche f an Punkt v)
    endprof = {}                           # (Kante (a,b) gerichtet wie in Flaeche A, Punkt v) -> projiziertes Profil (Punkte)
    vinfo = {}
    for v in verts:
        fan = M.fan(v, M.vf[v])
        if fan is None:
            return _fail('Flaechenfaecher offen')
        m = len(fan)
        bflag = [isb(v, fan[k][2]) for k in range(m)]   # Kante zwischen fan[k] und fan[k+1]
        nb = sum(bflag)
        vinfo[v] = (fan, bflag)
        if nb == 0:
            if v in corners_v:
                # einzelne Ecke (Blender "Vertex Bevel"): Punkte auf allen Kanten der Ecke, dazwischen eine Kugelkappe
                rv = corners_v[v] * rscale * vscale.get(v, 1.0)
                qs = []
                for k in range(m):
                    n_ = fan[k][2]
                    L_ = float(np.linalg.norm(V[n_] - V[v]))
                    qs.append(addv(V[v] + (V[n_] - V[v]) / max(L_, 1e-12) * min(rv, 0.45 * L_)))
                for k in range(m):
                    corner[(fan[k][0], v)] = [qs[k - 1], qs[k]]
                domes[frozenset(qs)] = v
            continue
        if nb == 1 and m == 2:
            # Zwischenpunkt auf einer geraden Kante, nur eine Seite gerundet: der Streifen laeuft spitz im Punkt aus
            for k in range(m):
                side[(fan[k][0], v)] = v
            continue
        if nb == 1:
            k = bflag.index(True)
            w = fan[k][2]                                # gerundete Kante (v, w)
            fA = fan[(k + 1) % m][0]                     # Flaeche mit Kante v->? ... Seiten der Kante
            fB = fan[k][0]
            d = dist(v, w)
            e_dir = _unit(V[w] - V[v])
            # Randpunkt S1 in fA auf der naechsten Kante (zwischen fan[k+1] und fan[k+2]), S2 in fB auf der vorigen
            k1 = (k + 1) % m
            n1 = fan[k1][2]                              # Kante (v, n1) zwischen fan[k1] und fan[k1+1]
            kb = (k - 1) % m
            n2 = fan[kb][2]                              # Kante (v, n2) zwischen fan[kb] und fan[k]
            uA = _inward(V, F, fA, v, w, M.N[fA])
            uB = _inward(V, F, fB, v, w, M.N[fB])
            S1 = _line_meet(V[v] + uA * d, e_dir, V[v], _unit(V[n1] - V[v]), M.N[fA])
            S2 = _line_meet(V[v] + uB * d, e_dir, V[v], _unit(V[n2] - V[v]), M.N[fB])
            # Randpunkt bleibt auf der Nachbarkante (hoechstens 45 % ihrer Laenge - oertlich begrenzt, wie Blenders Clamp)
            def clampon(S, nn):
                L = max(np.linalg.norm(V[nn] - V[v]), 1e-12)
                dn = (V[nn] - V[v]) / L
                t = float(np.dot(S - V[v], dn)) if S is not None else -1.0
                if t <= 1e-9 or t > 4.0 * d:
                    LAST['fallback'] = LAST.get('fallback', 0) + 1
                    t = d                                 # Schnitt hinter dem Punkt / sehr weit: im Versatzabstand auf die Nachbarkante
                lim = 0.45 * L * vscale.get(v, 1.0)
                if t > lim:
                    LAST['local'] = LAST.get('local', 0) + 1
                    t = lim
                return V[v] + dn * t
            S1, S2 = clampon(S1, n1), clampon(S2, n2)
            if S1 is None or S2 is None:
                LAST['info'] = 'Randpunkt hinter dem Kantenende'
                return 'clamp'
            i1, i2 = addv(S1), addv(S2)
            side[(fA, v)] = i1
            side[(fB, v)] = i2
            mids = [fan[(k1 + j) % m][0] for j in range(1, m - 1)]   # Flaechen zwischen fA und fB (gegen den Umlauf)
            corner[(fA, v)] = [i1]
            corner[(fB, v)] = [i2]
            if len(mids) == 1:
                C = mids[0]
                nC = M.N[C]
                tM = 0.5 * (np.dot(S1 - V[v], e_dir) + np.dot(S2 - V[v], e_dir))
                Mv = V[v] + e_dir * min(max(tM, 0.0), 0.5 * float(np.linalg.norm(V[w] - V[v])))
                prof = _profile(S1, S2, Mv, phi_of(v, w), N)
                den = float(np.dot(e_dir, nC))
                proj_ok = abs(den) > 0.35
                if proj_ok:                               # Profil entlang der Kante in die Endflaeche projizieren
                    prof = prof - np.outer((prof - V[v]) @ nC / den, e_dir)
                    proj_ok = float(np.linalg.norm(prof - V[v], axis=1).max()) < 2.5 * max(d, 1e-9)
                if proj_ok:
                    ids = [i1] + [addv(p) for p in prof[1:-1]] + [i2]
                    endprof[(v, w)] = ids
                    # Ecke v in C: Kante (n1 -> v) kommt von fA-Seite (S1), weiter Richtung n2 (S2)
                    corner[(C, v)] = ids
                else:
                    # Endflaeche steht fast in Kantenrichtung (spitze Ecke): Projektion verzerrt -> Faecher vom Eckpunkt
                    corner[(C, v)] = [i1, v, i2]
            else:
                for j, fm in enumerate(mids):
                    if j == 0:
                        corner[(fm, v)] = [i1, v]
                    elif j == len(mids) - 1:
                        corner[(fm, v)] = [v, i2]
                    else:
                        corner[(fm, v)] = [v]
                if len(mids) == 0:
                    return _fail('Kettenende ohne Endflaeche')
            continue
        # 2+ gerundete Kanten: Sektoren
        ks = [k for k in range(m) if bflag[k]]
        for si, k in enumerate(ks):
            k2 = ks[(si + 1) % len(ks)]
            faces = []
            j = (k + 1) % m
            while True:
                faces.append(j)
                if j == k2:
                    break
                j = (j + 1) % m
            # Versatzlinien der beiden begrenzenden Kanten
            wl, wr = fan[k][2], fan[k2][2]
            fl, fr = fan[faces[0]][0], fan[faces[-1]][0]
            dl, dr = dist(v, wl), dist(v, wr)
            ul = _inward(V, F, fl, v, wl, M.N[fl])
            ur = _inward(V, F, fr, v, wr, M.N[fr])
            el, er = _unit(V[wl] - V[v]), _unit(V[wr] - V[v])
            nrms = [M.N[fan[j][0]] for j in faces]
            crease = [j for j in faces[:-1] if np.dot(M.N[fan[j][0]], M.N[fan[(j + 1) % m][0]]) < math.cos(math.radians(1.0))]
            if not crease:
                S = _line_meet(V[v] + ul * dl, el, V[v] + ur * dr, er, nrms[0])
                if S is None or np.linalg.norm(S - V[v]) > 2.5 * max(dl, dr):
                    # fast gerade Fortsetzung oder sehr spitzer Winkel (Versatzlinien fast parallel): auf der Winkelhalbierenden
                    bis = _unit(ul * dl + ur * dr)
                    S = V[v] + bis * min(2.5 * max(dl, dr), max(dl, dr) / max(float(np.dot(bis, _unit(ul))), 0.2))
            elif len(crease) == 1 or len(faces) == 2:
                g = crease[len(crease) // 2]
                gd = _unit(V[fan[g][2]] - V[v])
                pl = _line_meet(V[v] + ul * dl, el, V[v], gd, M.N[fl])
                pr = _line_meet(V[v] + ur * dr, er, V[v], gd, M.N[fr])
                ss = [np.dot(p - V[v], gd) for p in (pl, pr) if p is not None]
                L = np.linalg.norm(V[fan[g][2]] - V[v])
                s = float(np.mean(ss)) if ss else -1.0
                lim = 0.45 * L * vscale.get(v, 1.0)
                if s <= 1e-9 or s > 4.0 * max(dl, dr):
                    LAST['fallback'] = LAST.get('fallback', 0) + 1
                    s = min(max(dl, dr), lim)
                if s > lim:                               # oertlich begrenzen statt das ganze Modell zu verkleinern
                    LAST['local'] = LAST.get('local', 0) + 1
                    s = lim
                S = V[v] + gd * s
            else:
                # mehrere Knickkanten (gekruemmte Facetten): auf JEDER inneren Kante des Sektors ein eigener Randpunkt (Blender
                # "loop slide") - die Facetten werden nur verkuerzt, nicht umgeklappt
                inner = faces[:-1]                       # Kante zwischen fan[j] und fan[j+1]
                q = len(inner)
                gds = [_unit(V[fan[j][2]] - V[v]) for j in inner]
                Ls = [float(np.linalg.norm(V[fan[j][2]] - V[v])) for j in inner]
                p0 = _line_meet(V[v] + ul * dl, el, V[v], gds[0], M.N[fl])
                p1 = _line_meet(V[v] + ur * dr, er, V[v], gds[-1], M.N[fr])
                s0 = float(np.dot(p0 - V[v], gds[0])) if p0 is not None else -1.0
                s1 = float(np.dot(p1 - V[v], gds[-1])) if p1 is not None else -1.0
                if not (1e-9 < s0 < 4.0 * dl):
                    s0 = dl
                if not (1e-9 < s1 < 4.0 * dr):
                    s1 = dr
                ids = []
                for t_, j in enumerate(inner):
                    st = s0 + (s1 - s0) * (t_ / float(max(q - 1, 1)))
                    if st > 0.45 * Ls[t_] * vscale.get(v, 1.0):
                        LAST['local'] = LAST.get('local', 0) + 1
                        st = 0.45 * Ls[t_] * vscale.get(v, 1.0)
                    ids.append(addv(V[v] + gds[t_] * st))
                # Flaechen: erste -> [Q0], zwischen Kante i und i+1 -> [Qi, Qi+1], letzte -> [Q_last]
                for t_, j in enumerate(faces):
                    fj = fan[j][0]
                    if t_ == 0:
                        corner[(fj, v)] = [ids[0]]
                    elif t_ == len(faces) - 1:
                        corner[(fj, v)] = [ids[-1]]
                    else:
                        corner[(fj, v)] = [ids[t_ - 1], ids[t_]]
                side[(fan[faces[0]][0], v)] = ids[0]
                side[(fan[faces[-1]][0], v)] = ids[-1]
                continue
            iS = addv(S)
            for j in faces:
                corner[(fan[j][0], v)] = [iS]
                side[(fan[j][0], v)] = iS
    # ---- Flaechen neu aufbauen
    outF, outC = [], []
    for fi, f in enumerate(F):
        nf = []
        for v in f:
            nf.extend(corner.get((fi, v), [v]))
        dd = []
        for x in nf:
            if not dd or dd[-1] != x:
                dd.append(x)
        while len(dd) > 1 and dd[0] == dd[-1]:
            dd.pop()
        if len(dd) >= 3:
            outF.append(dd)
            outC.append(M.col[fi])
    # ---- Ueberlappung pruefen (wie Blenders Clamp Overlap, aber oertlich): betroffene Punkte bekommen kleineren Versatz
    bad_v = set()
    bnb = {}
    for (a_, b_) in bev:
        bnb.setdefault(a_, []).append(b_)
        bnb.setdefault(b_, []).append(a_)
    for fi2, f in enumerate(F):
        ch = [v for v in f if (fi2, v) in corner]
        if not ch:
            continue
        nf = []
        for v in f:
            nf.extend(corner.get((fi2, v), [v]))
        def newell(pts):
            nr = np.zeros(3)
            for i in range(len(pts)):
                a_, b_ = pts[i], pts[(i + 1) % len(pts)]
                nr += np.array([(a_[1] - b_[1]) * (a_[2] + b_[2]), (a_[2] - b_[2]) * (a_[0] + b_[0]), (a_[0] - b_[0]) * (a_[1] + b_[1])])
            return nr
        n0 = newell(V[f])
        a0n = float(np.linalg.norm(n0))
        if a0n < 1e-9:
            continue                                     # schon im Original flaechenlos: nicht pruefen
        # winzige Flaechen (kleiner als die Rundung) werden von ihr verschluckt - ihr Umklappen ist unsichtbar und harmlos
        ext = float(np.max(np.linalg.norm(V[f] - V[f].mean(0), axis=1)))
        dmax = max([dist(v, w_) for v in ch for w_ in bnb.get(v, ())] + [0.0])
        if dmax > 0 and ext < 0.75 * dmax:
            continue
        n1 = newell(np.asarray([newV[x] for x in nf]))
        if float(np.dot(n1, n0)) <= 0.02 * a0n * a0n / max(a0n, 1e-30):
            bad_v.update(ch)
            sel.setdefault('why', {}).setdefault('flaeche', 0)
            sel['why']['flaeche'] += 1
    for (a0, b0) in bev:
        a, b = (a0, b0) if (a0, b0) in M.he else (b0, a0)
        fA_, fB_ = M.he[(a, b)][0], M.he[(b, a)][0]
        ed = V[b] - V[a]
        Le = float(np.linalg.norm(ed))
        ed = ed / max(Le, 1e-12)
        sA, sB = side.get((fA_, a)), side.get((fB_, a))
        tA, tB = side.get((fA_, b)), side.get((fB_, b))
        if None in (sA, sB, tA, tB):
            continue
        for v_, pts, sg in ((a, (sA, sB), 1.0), (b, (tA, tB), -1.0)):
            for x in pts:
                if sg * float(np.dot(newV[x] - V[v_], ed)) > 0.45 * Le:
                    bad_v.add(v_)
                    sel.setdefault('why', {}).setdefault('laenge', 0)
                    sel['why']['laenge'] += 1
        qa, qb = newV[sA] - newV[sB], newV[tA] - newV[tB]
        qa, qb = qa - np.dot(qa, ed) * ed, qb - np.dot(qb, ed) * ed      # nur quer zur Kante vergleichen
        if float(np.dot(qa, qb)) <= 0:
            bad_v.update((a, b))
            sel.setdefault('twist', []).append((a, b, sA, sB, tA, tB, fA_, fB_))
            sel.setdefault('why', {}).setdefault('verdreht', 0)
            sel['why']['verdreht'] += 1
    if bad_v:
        sel['bad_v'] = bad_v
        return 'vclamp'
    # ---- Streifen je gerundeter Kante
    # Punkte mit genau 2 gerundeten Kanten, deren Profile dieselben Randpunkte haben: EIN gemeinsames Profil (wie Blender verschweisst),
    # Ecke = Mittel der beiden Kantenecken
    shared, sh_ids = {}, {}
    for v in verts:
        fan, bflag = vinfo[v]
        ws = [fan[k][2] for k in range(len(fan)) if bflag[k]]
        if len(ws) == 2:
            shared[v] = ws
    P = None
    for (a0, b0) in bev:
        if (a0, b0) in M.he:
            a, b = a0, b0
        else:
            a, b = b0, a0
        fA = M.he[(a, b)][0]                      # Flaeche mit a -> b
        fB = M.he[(b, a)][0]
        ph = phi_of(a, b)
        col = M.col[fA]

        def prof_at(v, w):
            SA, SB = side.get((fA, v)), side.get((fB, v))
            if SA is None or SB is None:
                return None
            if (v, w) in endprof:
                ids = endprof[(v, w)]
                if ids[0] == SA and ids[-1] == SB:
                    return list(ids)
                if ids[0] == SB and ids[-1] == SA:
                    return list(reversed(ids))
            pA, pB = newV[SA], newV[SB]
            key = (v, min(SA, SB), max(SA, SB))
            if v in shared and key in sh_ids:
                ids = sh_ids[key]
                return list(ids) if ids[0] == SA else list(reversed(ids))

            def corner_pt(wx):
                # Ecke des Profils auf der Kante (zwischen ihren Enden) - sonst zeigt das Profil nach aussen
                ed = V[wx] - V[v]
                Le = float(np.linalg.norm(ed))
                ed = ed / max(Le, 1e-12)
                t = 0.5 * (np.dot(pA - V[v], ed) + np.dot(pB - V[v], ed))
                return ed * min(max(t, 0.0), 0.5 * Le)
            if v in shared:
                Mv = V[v] + 0.5 * (corner_pt(shared[v][0]) + corner_pt(shared[v][1]))
            else:
                Mv = V[v] + corner_pt(w)
            pr = _profile(pA, pB, Mv, ph, N)
            ids = [SA] + [addv(p) for p in pr[1:-1]] + [SB]
            if v in shared:
                sh_ids[key] = ids
            return ids
        pa = prof_at(a, b)
        pb = prof_at(b, a)
        if pa is None or pb is None:
            return _fail('Randpunkt fehlt')
        for i in range(N):
            outF.append([pa[i], pa[i + 1], pb[i + 1], pb[i]])
            outC.append(col)
        sel.setdefault('profiles', {}).setdefault(a, []).append(pa)
        sel['profiles'].setdefault(b, []).append(pb)
    # ---- Loecher (Ecken) fuellen
    P = np.asarray(newV)
    he = {}
    for fi, f in enumerate(outF):
        for i in range(len(f)):
            he[(f[i], f[(i + 1) % len(f)])] = fi
    bnd = {}
    for (x, y) in he:
        if (y, x) not in he:
            bnd[y] = x                               # Loch laeuft entgegen: y -> x
    loft = {}
    for v, profs in sel.get('profiles', {}).items():
        if len(profs) == 2 and set((profs[0][0], profs[0][-1])) == set((profs[1][0], profs[1][-1])):
            loft[frozenset(profs[0]) | frozenset(profs[1])] = (profs[0][0], profs[0][-1])
    seen = set()
    for s0 in list(bnd):
        if s0 in seen:
            continue
        loop = [s0]
        seen.add(s0)
        x = bnd[s0]
        g = 0
        while x != s0 and g < 100000:
            if x in seen:
                return _fail('Lochrand verzweigt')
            loop.append(x)
            seen.add(x)
            x = bnd.get(x)
            g += 1
            if x is None:
                return _fail('Lochrand offen')
        col = outC[0]
        if len(loop) < 3:
            return _fail('Loch zu klein')
        orig = [q for q in loop if q < len(V)]
        if orig:                                     # Kettenende mit Faecher vom Originalpunkt
            c = orig[0]
            j = loop.index(c)
            ring = loop[j:] + loop[:j]
            for t in range(1, len(ring) - 1):
                outF.append([c, ring[t], ring[t + 1]])
                outC.append(col)
            continue
        dv = domes.get(frozenset(loop))
        if dv is not None:                           # Kugelkappe der einzelnen Ecke
            P = np.asarray(newV)
            Q = P[loop]
            cen = Q.mean(0)
            ax = V[dv] - cen
            H = float(np.linalg.norm(ax))
            if H > 1e-9:
                ax = ax / H
                h = 0.42 * H                          # Kappe reicht bis knapp unter die halbe Hoehe zur Spitze
                R0 = float(np.linalg.norm(Q - cen, axis=1).mean())
                s_ = (h * h - R0 * R0) / (2 * h)
                c_ = cen + ax * s_
                sr = h - s_
                A_ = cen + ax * h
                rings = max(1, N // 2)
                idx_prev = loop
                nl = len(loop)
                for rj in range(1, rings + 1):
                    t = rj / float(rings + 1)
                    pts = Q * (1 - t) + A_ * t
                    dvv = pts - c_
                    pts = c_ + dvv / np.maximum(np.linalg.norm(dvv, axis=1, keepdims=True), 1e-12) * abs(sr)
                    ids = [addv(p) for p in pts]
                    for i in range(nl):
                        outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ids[(i + 1) % nl], ids[i]])
                        outC.append(col)
                    idx_prev = ids
                ic = addv(A_)
                for i in range(nl):
                    outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ic])
                    outC.append(col)
                continue
        two = loft.get(frozenset(loop))
        if two is not None:                          # Punkt mit 2 gerundeten Kanten: Streifen zwischen den beiden Profilen
            e1, e2 = two
            j = loop.index(e1)
            lp = loop[j:] + loop[:j]
            jn = lp.index(e2)
            A_, B_ = lp[:jn + 1], lp[jn:] + [lp[0]]
            if len(A_) == len(B_):
                n_ = len(A_) - 1
                for i in range(n_):
                    outF.append([A_[i], A_[i + 1], B_[n_ - i - 1], B_[n_ - i]])
                    outC.append(col)
                continue
        P = np.asarray(newV)
        Q = P[loop]
        if len(loop) <= 4:
            outF.append(loop)
            outC.append(col)
            continue
        # Eckflicken: Ringe zur Mitte, auf angepasste Kugel gelegt
        cen = Q.mean(0)
        fit = _fit_sphere(Q)
        span = float(np.linalg.norm(Q - cen, axis=1).max())
        rings = max(1, N // 2)
        idx_prev = loop
        nl = len(loop)
        nrm = np.zeros(3)
        for i in range(nl):
            nrm += np.cross(Q[i] - cen, Q[(i + 1) % nl] - cen)
        nrm = _unit(nrm)
        # Mitte: auf der Kugel (Seite der Rundung) bzw. leicht nach aussen gewoelbt
        resid = abs(np.linalg.norm(Q - fit[0], axis=1) - fit[1]).max() if fit is not None else 1e9
        if fit is not None and fit[1] < 50 * span and np.linalg.norm(cen - fit[0]) > 1e-9 and resid < 0.08 * span:
            sc_, sr = fit
            top = sc_ + _unit(cen - sc_) * sr            # naechster Kugelpunkt zur Lochmitte (konvex wie konkav)
        else:
            # Rand liegt nicht auf einer Kugel (gemischte Ecke konvex/konkav, Facetten dazwischen): Membranflaeche - Ringe zur Mitte,
            # innere Punkte glaetten (Minimalflaeche bei festem Rand), passt sich auch Saetteln an
            rings_m = max(2, min(N // 2, 8))
            grid = [Q]
            for rj in range(1, rings_m + 1):
                t = rj / float(rings_m + 1)
                grid.append(Q * (1 - t) + cen * t)
            G = np.stack(grid)                        # (rings+1, nl, 3)
            C_ = cen.copy()
            for _it in range(60):
                Gn = G.copy()
                for rj in range(1, rings_m + 1):
                    outer = G[rj - 1]
                    inner = G[rj + 1] if rj < rings_m else np.repeat(C_[None], nl, 0)
                    Gn[rj] = 0.25 * (outer + inner + np.roll(G[rj], 1, 0) + np.roll(G[rj], -1, 0))
                C_ = G[rings_m].mean(0)
                G = Gn
            idx_prev = loop
            for rj in range(1, rings_m + 1):
                ids = [addv(p) for p in G[rj]]
                for i in range(nl):
                    outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ids[(i + 1) % nl], ids[i]])
                    outC.append(col)
                idx_prev = ids
            ic = addv(C_)
            for i in range(nl):
                outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ic])
                outC.append(col)
            continue
        for rj in range(1, rings + 1):
            t = rj / float(rings + 1)
            pts = Q * (1 - t) + top * t
            if sc_ is not None:
                dv = pts - sc_
                ln = np.linalg.norm(dv, axis=1, keepdims=True)
                pts = sc_ + dv / np.maximum(ln, 1e-12) * sr
            ids = [addv(p) for p in pts]
            P = None
            for i in range(nl):
                outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ids[(i + 1) % nl], ids[i]])
                outC.append(col)
            idx_prev = ids
        ic = addv(top)
        for i in range(nl):
            outF.append([idx_prev[i], idx_prev[(i + 1) % nl], ic])
            outC.append(col)
        P = np.asarray(newV)
    P = np.asarray(newV)
    # ---- in Dreiecke
    tris, tcol = [], []
    for f, c in zip(outF, outC):
        if len(f) == 3:
            tris.append(tuple(f))
            tcol.append(c)
        elif len(f) == 4:
            a, b, c2, d = f
            if np.linalg.norm(P[a] - P[c2]) <= np.linalg.norm(P[b] - P[d]):
                tris += [(a, b, c2), (a, c2, d)]
            else:
                tris += [(a, b, d), (b, c2, d)]
            tcol += [c, c]
        else:
            t = _ear_clip(P, f)
            tris += t
            tcol += [c] * len(t)
    T = np.asarray(tris, dtype=np.int64)
    ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
    return P, T[ok], [c for c, k in zip(tcol, ok) if k]


def select_from_edges(polys, E, chosen, corners=None):
    """Gewaehlte Kanten aus find_sharp_edges (E, chosen = {Index: (r, Schritte)}) auf Netzkanten abbilden."""
    # "Merge by Distance" (wie in Blender vor dem Bevel): Punkte naeher als 0,15 mm zusammenlegen - Reste von Facetten-Rundungen
    # einer STL (Mini-Kanten 0,01-0,13 mm) klappen sonst beim Runden um; fuer den Druck (0,4-mm-Duese) bedeutungslos. Verdirbt das
    # Zusammenlegen das Netz, stufenweise feiner.
    M = None
    for wtol, cl in ((1e-5, 0.1), (1e-5, 0.05), (1e-5, 0.02), (0.02, 0.0), (2e-3, 0.0), (1e-5, 0.0)):
        M = Mesh(polys, wtol, cl)
        if M.ok:
            break
    if not M.ok or not len(M.V):
        return None
    und = {}
    for (a, b) in M.he:
        und[(min(a, b), max(a, b))] = True
    keys = np.asarray(list(und), dtype=np.int64).reshape(-1, 2)
    if not len(keys):
        return None
    A, B = M.V[keys[:, 0]], M.V[keys[:, 1]]
    bev = {}
    steps = 2
    for i, (r, st) in chosen.items():
        e = E[i]
        c0, c1 = np.asarray(e['C0']), np.asarray(e['C1'])
        dc = _unit(c1 - c0)
        L = np.linalg.norm(c1 - c0)
        tol = max(0.02, 1.5 * wtol) + 1e-6 * L        # STL-Reste: Endpunkte liegen oft einige 1/100 mm neben der Linie

        def off(X):
            w = X - c0
            t = w @ dc
            return t, np.linalg.norm(w - np.outer(t, dc), axis=1)
        ta, da = off(A)
        tb, db = off(B)
        # Netzkante liegt auf der Kantenlinie und ueberdeckt ueberwiegend die gewaehlte Kante (Zwischenpunkte koennen beim
        # Zusammenfassen weggefallen sein - dann ist die Netzkante etwas laenger)
        lo_, hi_ = np.minimum(ta, tb), np.maximum(ta, tb)
        ov = np.minimum(hi_, L) - np.maximum(lo_, 0.0)
        hit = (da < tol) & (db < tol) & (ov > 0.5 * np.maximum(hi_ - lo_, 1e-9)) & (ov > 1e-6)
        for k in np.nonzero(hit)[0]:
            if np.linalg.norm(A[k] - B[k]) < 0.05:     # winzige Kantenstuecke (STL-Reste) nicht runden: sie verdrehen den Streifen
                continue
            bev[(int(keys[k, 0]), int(keys[k, 1]))] = float(r)
        steps = max(steps, int(st))
    _widen_sides(M, bev)
    _split_long(M, bev)
    cmap = {}
    if corners:
        from scipy.spatial import cKDTree
        tr = cKDTree(M.V)
        for Pc, (r, st) in corners.items():
            dd, ii = tr.query(np.asarray(Pc, dtype=np.float64))
            if dd < 1e-2:
                cmap[int(ii)] = float(r)
                steps = max(steps, int(st))
    return {'mesh': M, 'edges': bev, 'steps': steps, 'corners': cmap}


def _widen_sides(M, bev, max_turn=20.0, max_total=60.0):
    """Facetten-Wand neben einer gerundeten Kante (z. B. Kante zwischen Deckflaeche und einer schon runden, fein facettierten
    Seitenwand einer STL): ist die anliegende Flaeche schmaler als der Rundungsversatz d, liegt der Rundungsrand eigentlich mehrere
    Facetten weiter. Blenders Bevel kann das nicht (Clamp Overlap -> fast kein Radius, ohne Clamp -> Ueberlappung). Hier werden die
    Wandpunkte bis zur ersten Facettenreihe jenseits von d auf die SEKANTENEBENE durch die Kante und diese Reihe gelegt: die Facetten
    werden dort eine ebene, breite Flaeche (verschwindet ohnehin in der Rundung), die Reihe jenseits von d bleibt unveraendert -
    der Rand der Rundung liegt also genau auf der echten Wand. Gruppiert gerade, aneinander liegende Kantenstuecke zu Linien."""
    if not bev:
        return
    V = M.V.copy()
    und = {}
    for (a, b) in bev:
        und.setdefault(a, []).append(b)
        und.setdefault(b, []).append(a)
    # 1. Linien: zusammenhaengende, gerade Ketten gewaehlter Kanten
    done, lines = set(), []
    for (a, b), r in bev.items():
        if (a, b) in done:
            continue
        d0 = _unit(V[b] - V[a])
        grp, pts, stack = [], {a, b}, [a, b]
        done.add((a, b))
        grp.append((a, b))
        while stack:
            x = stack.pop()
            for y in und.get(x, ()):
                k = (min(x, y), max(x, y))
                if k in done or k not in bev:
                    continue
                dv = V[y] - V[x]
                ln = float(np.linalg.norm(dv))
                if ln < 1e-9 or abs(float(np.dot(dv / ln, d0))) < math.cos(math.radians(0.5)):
                    continue
                w = V[y] - V[a]
                if float(np.linalg.norm(w - np.dot(w, d0) * d0)) > 0.01:
                    continue
                done.add(k)
                grp.append(k)
                pts.add(y)
                stack.append(y)
        lines.append((grp, d0, V[a].copy(), max(bev[k] for k in grp)))
    # Stuecke derselben Geraden (auch mit Luecke, z. B. kleine Kerbe in der Kante) zu einer Linie vereinen: die Wandfacetten
    # einer STL laufen oft ueber die ganze Laenge
    merged = []
    for grp, d0, A0, r in sorted(lines, key=lambda l_: -len(l_[0])):
        for m in merged:
            if abs(float(np.dot(d0, m[1]))) > math.cos(math.radians(0.5)):
                w = A0 - m[2]
                if float(np.linalg.norm(w - np.dot(w, m[1]) * m[1])) < 0.01 and abs(r - m[3]) < 1e-9:
                    m[0].extend(grp)
                    break
        else:
            merged.append([list(grp), d0, A0, r])
    lines = merged
    bset = set(bev)
    moved = set()
    touched = set()
    for grp, d0, A0, r in lines:
        ts = [float(np.dot(V[x] - A0, d0)) for k in grp for x in k]
        t0, t1 = min(ts), max(ts)
        if t1 - t0 < 1.0:
            continue
        online = {x for k in grp for x in k}
        ka, kb = max(grp, key=lambda k_: float(np.linalg.norm(V[k_[1]] - V[k_[0]])))
        if M.he.get((ka, kb)) is None or M.he.get((kb, ka)) is None:
            continue
        for side in (0, 1):
            ref = M.N[M.he[(ka, kb) if side == 0 else (kb, ka)][0]]
            starts = []
            for (a, b) in grp:
                g1, g2 = M.he.get((a, b)), M.he.get((b, a))
                if g1 is None or g2 is None:
                    continue
                # Stuecke koennen andersherum orientiert sein: die Flaeche dieser Seite ist die mit der aehnlicheren Normale
                g, o = (g1, g2) if float(np.dot(M.N[g1[0]], ref)) >= float(np.dot(M.N[g2[0]], ref)) else (g2, g1)
                starts.append((g[0], o[0], float(np.linalg.norm(V[b] - V[a]))))
            if not starts:
                continue
            fi, fo, _l = max(starts, key=lambda s_: s_[2])
            nf, no = M.N[fi], M.N[fo]
            ph = math.acos(max(-1.0, min(1.0, float(np.dot(nf, no)))))
            if ph < math.radians(20):
                continue
            dd = min(r * math.tan(min(ph, math.radians(170)) / 2.0), 3.0 * r)
            need = 1.15 * dd

            def perp(x):
                w = V[x] - A0
                t = float(np.dot(w, d0))
                return t, float(np.linalg.norm(w - t * d0))
            wmin = min(max(perp(x)[1] for x in M.F[s_[0]]) for s_ in starts)
            if wmin >= need:
                continue
            # 2. Wandflaechen dieser Seite: glatt verbunden (Knick < max_turn), im Laengsbereich der Linie, naeher als need
            region = set(s_[0] for s_ in starts)
            front = list(region)
            while front:
                f = front.pop()
                fl = M.F[f]
                for k in range(len(fl)):
                    p_, q_ = fl[k], fl[(k + 1) % len(fl)]
                    if (min(p_, q_), max(p_, q_)) in bset:
                        continue
                    h = M.he.get((q_, p_))
                    if h is None or h[0] in region:
                        continue
                    nb = h[0]
                    cn = float(np.dot(M.N[nb], M.N[f]))
                    if cn < math.cos(math.radians(max_turn)) or float(np.dot(M.N[nb], nf)) < math.cos(math.radians(max_total)):
                        continue
                    tp = [perp(x) for x in M.F[nb]]
                    if any(t < t0 - 0.02 or t > t1 + 0.02 for t, _q in tp) or min(q for _t, q in tp) >= need:
                        continue
                    region.add(nb)
                    front.append(nb)
            rv = {x for f in region for x in M.F[f] if x not in online}
            far = [(perp(x)[1], x) for x in rv if perp(x)[1] >= need]
            if not far:
                continue
            Dst = min(q for q, _x in far)
            # Sekantenebene: Kante + Punkt der Reihe bei Dst (Mittel aller Punkte dieser Reihe)
            row = [x for q, x in far if q < Dst + 0.02]
            Q = np.mean([V[x] for x in row], axis=0)
            u = Q - A0
            u = u - np.dot(u, d0) * d0
            nrm = _unit(np.cross(d0, u))
            if float(np.dot(nrm, nf)) < 0:
                nrm = -nrm
            inner = [x for x in rv if perp(x)[1] < Dst - 1e-6 and x not in moved]
            if not inner:
                continue
            shift = [float(np.dot(V[x] - A0, nrm)) for x in inner]
            if max(abs(s_) for s_ in shift) > max(0.3, 0.3 * dd):
                continue                                   # stark gekruemmt (kein Facettenrest): nicht anfassen
            for x, s_ in zip(inner, shift):
                V[x] = V[x] - s_ * nrm
                moved.add(x)
            touched |= region
    if not moved:
        return
    M.V = V
    # Normalen der betroffenen Flaechen neu (Newell), dann ebene Bereiche wieder zusammenfassen
    for fi, f in enumerate(M.F):
        if any(x in moved for x in f):
            P = V[f]
            n = np.zeros(3)
            for i in range(len(f)):
                p_, q_ = P[i], P[(i + 1) % len(f)]
                n += np.cross(p_, q_)
            if np.linalg.norm(n) > 1e-12:
                M.N[fi] = _unit(n)
    M._merge_planar(cos_tol=math.cos(math.radians(0.2)), dist_tol=2e-3, keep={x for k in bev for x in k}, keep_edges=set(bev))


def _split_long(M, bev):
    """Lange gerundete Kanten nahe ihren Enden teilen: eine oertliche Begrenzung am Ende (z. B. winzige Nachbarkante, in die die
    Kante auslaeuft) wirkt dann nur auf das kurze Endstueck - der Rest der Kante behaelt den vollen Radius."""
    add = []
    for (a, b), r in list(bev.items()):
        L = float(np.linalg.norm(M.V[b] - M.V[a]))
        g1, g2 = M.he.get((a, b)), M.he.get((b, a))
        if g1 is None or g2 is None:
            continue
        ph = math.acos(max(-1.0, min(1.0, float(np.dot(M.N[g1[0]], M.N[g2[0]])))))
        dd = min(r * math.tan(min(ph, math.radians(170)) / 2.0), 3.0 * r)
        e = 3.0 * dd                                     # Auslaufstueck am Ende (dort ggf. oertlich kleiner); 3 d, damit der
                                                         # Eck-Randpunkt (bei d) sicher unter 45 % des Endstuecks bleibt
        if L > 3.0 * e and dd > 0:
            add.append((a, b, r, e / L))
    if not add:
        return
    V = list(M.V)
    for a, b, r, f in add:
        m1 = len(V)
        V.append(M.V[a] + (M.V[b] - M.V[a]) * f)
        m2 = len(V)
        V.append(M.V[a] + (M.V[b] - M.V[a]) * (1.0 - f))
        for (x, y, mids) in ((a, b, [m1, m2]), (b, a, [m2, m1])):
            fi = M.he[(x, y)][0]
            fl = M.F[fi]
            k = next(i for i in range(len(fl)) if fl[i] == x and fl[(i + 1) % len(fl)] == y)
            M.F[fi] = fl[:k + 1] + mids + fl[k + 1:]
        del bev[(a, b)]
        M.split_v = getattr(M, 'split_v', set()) | {m1, m2}
        bev[(min(a, m1), max(a, m1))] = r
        bev[(min(m1, m2), max(m1, m2))] = r
        bev[(min(m2, b), max(m2, b))] = r
        M.he = {}
        for fi2, f2 in enumerate(M.F):
            for i in range(len(f2)):
                M.he[(f2[i], f2[(i + 1) % len(f2)])] = (fi2, i)
    M.V = np.asarray(V)
    M.vf = {}
    for fi, f in enumerate(M.F):
        for x in f:
            M.vf.setdefault(x, fi)


def round_items(polys, E, chosen, max_tries=7, corners=None):
    """Selektives Glaetten aller gewaehlten Kanten -> (CPoly-Liste, Anzahl) oder None. Radius wird bei Ueberlappung verkleinert."""
    LAST.update(r=None, clamped=False, info='', local=0, fallback=0, fb_pts=[], skipped=0, total=0)
    sel = select_from_edges(polys, E, chosen, corners)
    if sel is None or not (sel['edges'] or sel['corners']):
        LAST['info'] = 'Netz nicht geschlossen oder Kanten nicht gefunden'
        return None
    M = sel['mesh']
    src = csg._to_manifold(polys, {}) if csg.HAVE_MANIFOLD else None     # Bezugsvolumen aus den Originalpolygonen
    v0 = src.volume() if src is not None else None
    ft = _fan_tris(M)
    folds0 = _folds(M.V, ft, 170.0) if len(ft) else 0
    scale = 1.0
    fp = (len(M.V), round(float(M.V.sum()), 4), len(M.F))
    memo = _MEMO.get(fp, {})
    vscale = dict(memo.get('vscale', {}))
    tries_v = {v: 3 for v in vscale}
    skipped = 0
    n_all = len(sel['edges'])
    for v in memo.get('drop', ()):                       # schon frueher als unrettbar erkannt: gleich auslassen
        for k in [k for k in sel['edges'] if v in k]:
            del sel['edges'][k]
            skipped += 1
    drop_all = set(memo.get('drop', ()))
    for _t in range(max_tries + 40):
        sel.pop('profiles', None)
        sel.pop('bad_v', None)
        res = bevel(polys, sel, sel['steps'], scale, vscale)
        if res == 'vclamp':                              # nur an den betroffenen Punkten den Versatz verkleinern
            drop = set()
            for v in sel['bad_v']:
                tries_v[v] = tries_v.get(v, 0) + 1
                if tries_v[v] > 6:
                    drop.add(v)                          # hilft nicht (Sonderstelle, z. B. Nadelspitze): Kanten hier auslassen
                else:
                    vscale[v] = vscale.get(v, 1.0) * 0.5
            if drop:
                for k in [k for k in sel['edges'] if k[0] in drop or k[1] in drop]:
                    del sel['edges'][k]
                    skipped += 1
                for v in drop:
                    tries_v.pop(v, None)
                    vscale.pop(v, None)
                drop_all |= drop
                if not sel['edges'] and not sel['corners']:
                    LAST['info'] = 'keine Kante rundbar'
                    return None
            LAST['local'] = len(vscale)
            LAST['skipped'] = skipped
            continue
        if isinstance(res, str) or res is None:
            if res is None:
                LAST['info'] = LAST['info'] or 'Fall nicht unterstuetzt'
                return None
            scale *= 0.75
            continue
        P, T, cols = res
        good = _valid(M, P, T, v0, folds0)
        if good:
            if len(_MEMO) > 20:
                _MEMO.clear()
            _MEMO[fp] = {'vscale': dict(vscale), 'drop': set(drop_all)}
            r0 = max(list(sel['edges'].values()) + list(sel['corners'].values()))
            LAST.update(r=r0 * scale, clamped=scale < 0.999 or bool(vscale), skipped=skipped, total=n_all)
            # Ausgabe ueber manifold (wie die CSG): flaechenlose Dreiecke bleiben erhalten (sonst waere das Netz offen)
            names = {}
            ci = np.asarray([names.setdefault(c, len(names)) for c in cols], dtype=np.int64)
            mm = csg.manifold_from_arrays(P[T], ci) if csg.HAVE_MANIFOLD else None
            if mm is not None:
                pal = [None] * len(names)
                for c, i in names.items():
                    pal[i] = c
                return csg._from_manifold(mm, pal), len(sel['edges'])
            pairs = [([tuple(P[a]), tuple(P[b]), tuple(P[c])], col) for (a, b, c), col in zip(T.tolist(), cols)]
            return csg.polys_from(pairs), len(sel['edges'])
        # Falten/offen: die Stellen den naechsten gerundeten Punkten zuordnen und dort wie bei Ueberlappung verfahren
        # (Versatz verkleinern, notfalls die Kanten an diesem Punkt auslassen) - statt das ganze Ergebnis zu verwerfen
        spots = _fold_spots(P, T)
        bverts = np.asarray(sorted({a for k in sel['edges'] for a in k}), dtype=np.int64)
        if len(spots) and len(bverts):
            from scipy.spatial import cKDTree
            _d, ii = cKDTree(M.V[bverts]).query(spots)
            bad = {int(bverts[i]) for i in np.unique(ii)}
            drop = set()
            for v in bad:
                tries_v[v] = tries_v.get(v, 0) + 1
                if tries_v[v] > 3:
                    drop.add(v)
                else:
                    vscale[v] = vscale.get(v, 1.0) * 0.5
            if drop:
                for k in [k for k in sel['edges'] if k[0] in drop or k[1] in drop]:
                    del sel['edges'][k]
                    skipped += 1
                drop_all |= drop
                for v in drop:
                    vscale.pop(v, None)
                if not sel['edges'] and not sel['corners']:
                    LAST['info'] = 'keine Kante rundbar'
                    return None
            continue
        scale *= 0.75
    LAST['info'] = LAST['info'] or 'Ergebnis nicht gueltig (Ueberlappung)'
    return None


def _fan_tris(M):
    out = []
    for f in M.F:
        for j in range(1, len(f) - 1):
            out.append((f[0], f[j], f[j + 1]))
    return np.asarray(out, dtype=np.int64)


def _folds(P, T, deg=150.0):
    A = P[T]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    ln = np.linalg.norm(n, axis=1)
    n = n / np.maximum(ln, 1e-30)[:, None]
    e = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], 1).reshape(-1, 2)
    key = np.minimum(e[:, 0], e[:, 1]) * (len(P) + 1) + np.maximum(e[:, 0], e[:, 1])
    order = np.argsort(key, kind='stable')
    ks = key[order]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    t1, t2 = order[same] // 3, order[same + 1] // 3
    big = (ln[t1] > 1e-10) & (ln[t2] > 1e-10) & (np.maximum(ln[t1], ln[t2]) > 0.02)   # Winzigdreiecke (< 0,01 mm2) zaehlen nicht
    return int(np.sum(big & (np.einsum('ij,ij->i', n[t1], n[t2]) < math.cos(math.radians(deg)))))


def _fold_spots(P, T, deg=170.0):
    """Mittelpunkte der Dreiecke an Falten (Knick > deg) -> (n, 3); Falten zwischen zwei Winzigdreiecken zaehlen nicht."""
    A = P[T]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    ln = np.linalg.norm(n, axis=1)
    n = n / np.maximum(ln, 1e-30)[:, None]
    e = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], 1).reshape(-1, 2)
    key = np.minimum(e[:, 0], e[:, 1]) * (len(P) + 1) + np.maximum(e[:, 0], e[:, 1])
    order = np.argsort(key, kind='stable')
    ks = key[order]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    t1, t2 = order[same] // 3, order[same + 1] // 3
    bad = (ln[t1] > 1e-10) & (ln[t2] > 1e-10) & (np.einsum('ij,ij->i', n[t1], n[t2]) < math.cos(math.radians(deg)))
    bad &= np.maximum(ln[t1], ln[t2]) > 0.02            # Flaeche (2x) > 0,01 mm2
    return A[t1[bad]].mean(1)


def _valid(M, P, T, v0, folds0=0):
    if not len(T):
        return False
    if csg.HAVE_MANIFOLD:
        m = csg.manifold_from_arrays(P[T], np.zeros(len(T), dtype=np.int64))
        if m is None:
            LAST['info'] = 'nicht geschlossen'
            return False
        # Volumen: Rundung traegt nur ab (konvex) bzw. fuellt auf (konkav) - grob plausibel
        if v0 is not None and not (0.5 * v0 < m.volume() < 1.5 * v0):
            LAST['info'] = 'Volumen unplausibel'
            return False
        if m.num_tri() < 0.9 * len(T) - 50:              # manifold hat Selbstueberschneidungen weggeschnitten
            pass
    # umgeklappte Dreiecke (Knick > 170 Grad zum Nachbarn = praktisch gefaltet) - nur neue zaehlen, spitze Originalkanten sind
    # erlaubt; Knicke bis 170 Grad entstehen legitim, wo eine Rundung an einer sehr spitzen Ecke endet
    if _folds(P, T, 170.0) > folds0:
        LAST['info'] = 'umgeklappte Flaechen'
        return False
    return True
