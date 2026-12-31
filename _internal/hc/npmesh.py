# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Schnelle numpy-Hilfen fuer sehr grosse Netze (Millionen Dreiecke).

Die Programm-Netze sind Python-Listen (langsam bei >100000 Dreiecken). Fuer grosse Netze wird einmalig ein numpy-Feld der Dreiecke
(Einheitskoordinaten, float32) samt konvexer Huelle angelegt; damit sind Huelle (aabb), Strahlentest (Auswahl per Klick) und die
GPU-Geometrie in Millisekunden statt Sekunden berechenbar. Schluessel: id(base) (wie die anderen Caches)."""
import re

import numpy as np

from . import bigmesh

NP_LIMIT = 20000          # ab dieser Flaechenzahl wird der numpy-Weg benutzt
RAY_LIMIT = 2000 if bigmesh.R is not None else NP_LIMIT          # ab hier der Strahlentest mit Kaesten (nur wo es schnell gehen soll, z. B. beim Zoomen)
_ARR = {}                 # id(base) -> dict(base, A, e1, e2, hull)


MAX_BYTES = 1500 * 1024 * 1024   # Speichergrenze des Zwischenspeichers (viele Objekte: jedes Netz behaelt sein Feld)
_BYTES = [0]


def seed(base, A):
    """Dreiecksfeld A (n,3,3) float32 in Einheitskoordinaten fuer `base` merken (kein Umrechnen aus der Liste noetig).
    Zuletzt benutzte Netze bleiben (LRU), bis die Speichergrenze erreicht ist."""
    A = np.ascontiguousarray(A, dtype=np.float32)
    old = _ARR.pop(id(base), None)
    if old is not None:
        _BYTES[0] -= old['A'].nbytes
    while _ARR and (_BYTES[0] + A.nbytes > MAX_BYTES or len(_ARR) > 5000):
        e = _ARR.pop(next(iter(_ARR)))
        _BYTES[0] -= e['A'].nbytes
    _ARR[id(base)] = dict(base=base, A=A, e1=None, e2=None, hull=None)
    _BYTES[0] += A.nbytes


class LazyBase(list):
    """Netzliste (base) grosser Dreiecksnetze, die nur ein numpy-Feld haelt: Zeichnen, Huelle, Auswahl, CSG und Speichern arbeiten
    direkt mit dem Feld (npmesh). Die Python-Liste [([p, q, r], Farbe), ...] wird erst gebaut, wenn jemand einzelne Flaechen
    braucht (Export, Rundung ...) - wie Blender, das Netze als C-Felder haelt. Verhaelt sich sonst wie eine normale Liste."""

    def __init__(self, U=None, cols=None):
        super().__init__()
        self._U = None if U is None else np.ascontiguousarray(U, dtype=np.float32).reshape(-1, 3, 3)
        self._cols = cols                      # None (Objektfarbe) oder Liste je Dreieck
        self._done = U is None
        if self._U is not None:
            seed(self, self._U)

    def _fill(self):
        if not self._done:
            self._done = True
            P = list(map(tuple, self._U.astype(np.float64).reshape(-1, 3).tolist()))
            it = iter(P)
            cols = self._cols if self._cols is not None else [None] * len(self._U)
            list.extend(self, [([a, b, c], col) for a, b, c, col in zip(it, it, it, cols)])

    def lazy(self):
        """True, solange die Python-Liste noch nicht gebaut ist."""
        return not self._done

    def __len__(self):
        return len(self._U) if not self._done else list.__len__(self)

    def __bool__(self):
        return len(self) > 0

    def __reduce_ex__(self, proto):           # Kopien/Pickle: als normale Liste
        self._fill()
        return (list, (list(list.__iter__(self)),))


_MUT = {'__setitem__', '__delitem__', '__iadd__', '__imul__', 'append', 'extend', 'insert', 'pop', 'remove', 'reverse', 'sort',
        'clear'}


def _wrap(name):
    meth = getattr(list, name)
    mut = name in _MUT

    def f(self, *a, **k):
        self._fill()
        if mut:
            self._mut = True                   # Liste veraendert: das Feld (_U, _cols) gilt nicht mehr
        return meth(self, *a, **k)
    f.__name__ = name
    return f


for _n in ('__iter__', '__getitem__', '__setitem__', '__delitem__', '__contains__', '__reversed__', '__eq__', '__ne__', '__lt__',
           '__le__', '__gt__', '__ge__', '__add__', '__iadd__', '__mul__', '__rmul__', '__imul__', '__repr__', 'append',
           'extend', 'insert', 'pop', 'remove', 'reverse', 'sort', 'clear', 'copy', 'index', 'count'):
    setattr(LazyBase, _n, _wrap(_n))
LazyBase.__hash__ = None


def is_lazy(base):
    return isinstance(base, LazyBase) and base.lazy()


def _arr_ok(base):
    """Feld noch gueltig: traege Liste oder nur gelesen gebaut (seit 0.148.0: die Rahmenauswahl baute die Liste von Groot und
    Co. - danach lief jedes Bild ueber 2 Mio. Eintraege, 80-270 ms; der Nutzer sah die Bildrate einbrechen, auch abgewaehlt)"""
    return isinstance(base, LazyBase) and base._U is not None and not getattr(base, '_mut', False)


def tri_colors(base):
    """Farbe je Dreieck (Liste) oder None, wenn alle Flaechen die Objektfarbe haben - ohne eine traege Liste zu bauen."""
    if is_lazy(base) or _arr_ok(base):
        return base._cols
    if not any(c is not None for _v, c in base):
        return None
    out = []
    for verts, c in base:
        out.extend([c] * (len(verts) - 2))
    return out


def first_color(base):
    if is_lazy(base) or _arr_ok(base):
        return base._cols[0] if base._cols else None
    return base[0][1] if len(base) else None


def all_tris(base):
    """True, wenn das Netz nur aus Dreiecken besteht."""
    if is_lazy(base):
        return True
    return all(len(v) == 3 for v, _c in base)


def trim(keep):
    """Eintraege aller Netze freigeben, deren id(base) nicht in keep steht (seit 0.130.2: alte Fassungen, geloeschte Objekte).
    Vorher hielt der Zwischenspeicher sie fest, bis 1,5 GB erreicht waren - gezaehlt nur das Dreiecksfeld."""
    for k in list(_ARR):                             # Schluessel in einem Zug (Rechen-Threads tragen evtl. gleichzeitig ein)
        if k not in keep:
            e = _ARR.pop(k, None)
            if e is not None:
                _BYTES[0] -= e['A'].nbytes


def _entry(base):
    e = _ARR.get(id(base))
    if e is not None and e['base'] is base:
        _ARR[id(base)] = _ARR.pop(id(base))          # zuletzt benutzt -> ans Ende (LRU)
        return e
    if isinstance(base, LazyBase) and not base._done and base._U is not None:
        seed(base, base._U)                          # aus dem eigenen Feld - die Python-Liste (vielfacher Speicher) nie bauen
        return _ARR[id(base)]
    tris = []
    for verts, _c in base:
        a = verts[0]
        for i in range(1, len(verts) - 1):
            tris.append((a, verts[i], verts[i + 1]))
    A = np.asarray(tris, dtype=np.float32).reshape(-1, 3, 3)
    seed(base, A)
    return _ARR[id(base)]


def tri_array(base):
    return _entry(base)['A']


def hull(base):
    """Eckpunkte der konvexen Huelle (Einheitskoordinaten) - Huelle/aabb jeder Transformation ergibt sich allein daraus."""
    e = _entry(base)
    h = e['hull']
    if h is None:
        V = e['A'].reshape(-1, 3)
        try:
            from scipy.spatial import ConvexHull
            h = V[ConvexHull(V).vertices]
        except Exception:  # noqa
            h = V
        e['hull'] = h
    return h


def world_aabb(base, R, s, pos):
    """(min, max) des transformierten Netzes: Welt = R @ (v * s) + pos."""
    H = hull(base).astype(np.float64) * np.asarray(s, dtype=np.float64)
    W = H @ np.asarray(R, dtype=np.float64).T + np.asarray(pos, dtype=np.float64)
    return tuple(float(v) for v in W.min(0)), tuple(float(v) for v in W.max(0))


def raycast(base, R, s, pos, o, d):
    """Naechster Treffer des Strahls o + t*d mit dem transformierten Netz -> (t, Welt-Normale) oder None."""
    e = _entry(base)
    A = e['A']
    Rm = np.asarray(R, dtype=np.float64)
    s = np.asarray(s, dtype=np.float64)
    ol = (Rm.T @ (np.asarray(o, dtype=np.float64) - np.asarray(pos, dtype=np.float64))) / s
    dl = (Rm.T @ np.asarray(d, dtype=np.float64)) / s
    if 'ray' not in e:                               # Kaesten einmal je Netz (0.190.0): danach kostet ein Strahl Mikrosekunden statt 180 ms
        e['ray'] = bigmesh.ray_mesh(A)
    if e['ray'] is not None:
        h = e['ray'].hit(tuple(ol.tolist()), tuple(dl.tolist()))
        return None if h is None else (h[0], _normal(Rm, s, (A[h[1], 1] - A[h[1], 0]).astype(np.float64), (A[h[1], 2] - A[h[1], 0]).astype(np.float64), d))
    if e['e1'] is None:
        e['e1'] = (A[:, 1] - A[:, 0]).astype(np.float32)
        e['e2'] = (A[:, 2] - A[:, 0]).astype(np.float32)
    ol32, dl32 = ol.astype(np.float32), dl.astype(np.float32)
    e1, e2, v0 = e['e1'], e['e2'], A[:, 0]
    best_t, best_i = None, -1
    n = len(A)
    step = 400000
    for a in range(0, n, step):
        b = min(n, a + step)
        E1, E2, V0 = e1[a:b], e2[a:b], v0[a:b]
        p = np.cross(dl32, E2)
        det = (E1 * p).sum(1)
        ok = np.abs(det) > 1e-20
        inv = np.zeros_like(det)
        inv[ok] = 1.0 / det[ok]
        sv = ol32 - V0
        u = (sv * p).sum(1) * inv
        ok &= (u >= -1e-6) & (u <= 1.000001)
        q = np.cross(sv, E1)
        v = (q * dl32).sum(1) * inv
        ok &= (v >= -1e-6) & (u + v <= 1.000001)
        t = (q * E2).sum(1) * inv
        ok &= t > 1e-6
        if ok.any():
            tt = np.where(ok, t, np.inf)
            i = int(np.argmin(tt))
            if best_t is None or tt[i] < best_t:
                best_t, best_i = float(tt[i]), a + i
    if best_i < 0:
        return None
    return best_t, _normal(Rm, s, e['e1'][best_i].astype(np.float64), e['e2'][best_i].astype(np.float64), d)


def _normal(Rm, s, e1, e2, d):
    """Welt-Normale des getroffenen Dreiecks (Kanten e1, e2 in Einheitskoordinaten), dem Strahl d entgegen"""
    n3 = np.cross(Rm @ (e1 * s), Rm @ (e2 * s))
    ln = float(np.linalg.norm(n3)) or 1.0
    n3 = n3 / ln
    if float(np.dot(n3, d)) > 0:
        n3 = -n3
    return tuple(float(v) for v in n3)


def components(base):
    """Zusammenhaengende Teile eines Netzes (Dreiecke, die Eckpunkte teilen) -> (Labels je Dreieck (n,), Anzahl).
    Eckpunkte werden ueber ihre Koordinaten verschweisst (Raster 1e-6 der Netzgroesse)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    A = tri_array(base)
    T = len(A)
    V = A.reshape(-1, 3).astype(np.float64)
    mn = V.min(0)
    span = np.maximum(V.max(0) - mn, 1e-12)
    q = np.minimum(((V - mn) / span * 1048575.0).round().astype(np.int64), 1048575)       # 20 Bit je Achse
    key = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
    _u, inv = np.unique(key, return_inverse=True)
    inv = inv.reshape(T, 3)
    nv = int(inv.max()) + 1
    rows = np.concatenate([inv[:, 0], inv[:, 1]])
    cols = np.concatenate([inv[:, 1], inv[:, 2]])
    g = coo_matrix((np.ones(len(rows), dtype=np.int8), (rows, cols)), shape=(nv, nv))
    n, lab = connected_components(g, directed=False)
    return lab[inv[:, 0]], int(n)


# ---------------------------------------------------------------- schnelles Einlesen
def read_stl(path):
    """STL (binaer oder ASCII) -> (n,3,3) float64 oder None."""
    data = open(path, 'rb').read()
    if len(data) >= 84:
        n = int(np.frombuffer(data[80:84], dtype='<u4')[0])
        if 84 + n * 50 == len(data):
            dt = np.dtype([('f', '<f4', (12,)), ('a', '<u2')])
            rec = np.frombuffer(data, dtype=dt, count=n, offset=84)
            return rec['f'][:, 3:12].astype(np.float64).reshape(-1, 3, 3)
    txt = data.decode('utf-8', 'ignore')
    vs = re.findall(r'vertex\s+(\S+)\s+(\S+)\s+(\S+)', txt)
    if not vs:
        return None
    from itertools import chain
    flat = np.fromiter(map(float, chain.from_iterable(vs)), dtype=np.float64, count=3 * len(vs))
    m = len(vs) // 3 * 3
    return flat.reshape(-1, 3)[:m].reshape(-1, 3, 3)
