# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Schnelle numpy-Hilfen fuer sehr grosse Netze (Millionen Dreiecke).

Die Programm-Netze sind Python-Listen (langsam bei >100000 Dreiecken). Fuer grosse Netze wird einmalig ein numpy-Feld der Dreiecke
(Einheitskoordinaten, float32) samt konvexer Huelle angelegt; damit sind Huelle (aabb), Strahlentest (Auswahl per Klick) und die
GPU-Geometrie in Millisekunden statt Sekunden berechenbar. Schluessel: id(base) (wie die anderen Caches)."""
import itertools
import threading
import weakref

import numpy as np

from . import bigmesh, biti

NP_LIMIT = 20000          # ab dieser Flaechenzahl wird der numpy-Weg benutzt
RAY_LIMIT = 2000 if bigmesh.R is not None else NP_LIMIT          # ab hier der Strahlentest mit Kaesten (nur wo es schnell gehen soll, z. B. beim Zoomen)
RAY_MIN = 200             # ab hier der Strahlentest mit Biti (Kern "strahl"): keine Vorbereitung, 1 ms je Strahl bei 2.5 Mio. Dreiecken
_ARR = {}                 # id(base) -> dict(base, A, e1, e2, hull)


MAX_BYTES = 1500 * 1024 * 1024   # Speichergrenze des Zwischenspeichers (viele Objekte: jedes Netz behaelt sein Feld)
_BYTES = [0]


def seed(base, A):
    """Dreiecksfeld A (n,3,3) float32 in Einheitskoordinaten fuer `base` merken (kein Umrechnen aus der Liste noetig).
    Zuletzt benutzte Netze bleiben (LRU), bis die Speichergrenze erreicht ist."""
    A = np.ascontiguousarray(A, dtype=np.float32)
    n = A.nbytes + (0 if isinstance(base, LazyBase) and base.lazy() else 600 * len(A))      # eine Python-Liste wiegt 16-mal so viel wie ihr Feld (0.191.0)
    _los(id(base))
    while _ARR and (_BYTES[0] + n > MAX_BYTES or len(_ARR) > 5000):
        _los(next(iter(_ARR)))
    _ARR[id(base)] = dict(base=base, A=A, e1=None, e2=None, hull=None, bytes=n)
    _BYTES[0] += n


def _los(k):
    """Eintrag k aus dem Zwischenspeicher nehmen"""
    e = _ARR.pop(k, None)
    if e is not None:
        _BYTES[0] -= e['bytes']


def forget(base):
    """Das Feld eines Netzes hergeben, das niemand mehr zeigt (0.191.0: alter Stand beim Ziehen eines Reglers - bei einer Million Dreiecken
    wuchs der Speicher sonst um 35 MB je Schritt, bis zur naechsten Ruhepause). Wird es doch noch einmal gebraucht, entsteht es neu"""
    e = _ARR.get(id(base))
    if e is not None and e['base'] is base:
        _los(id(base))


_zaehler = itertools.count(1)


def kennung(base):
    """Nummer eines Netzes fuer Schluessel von Zwischenspeichern, die es nicht selbst festhalten: id() eines geloeschten Netzes bekommt
    schon das naechste neue, diese Nummer bekommt nie wieder eines. (Einfache Listen koennen keine tragen: dort id())"""
    if type(base) is list:
        return id(base)
    n = getattr(base, '_nr', None)
    if n is None:
        n = base._nr = -next(_zaehler)
    return n


def klein(ci, k):
    """Farbnummern bei bis zu 256 Farben mit einem Byte je Dreieck"""
    ci = np.asarray(ci)
    return ci.astype(np.uint8) if k <= 256 and ci.dtype.itemsize > 1 else ci


_FUELLT = threading.Lock()


class LazyBase(list):
    """Netzliste (base) grosser Dreiecksnetze, die nur ein numpy-Feld haelt: Zeichnen, Huelle, Auswahl, CSG und Speichern arbeiten
    direkt mit dem Feld (npmesh). Die Python-Liste [([p, q, r], Farbe), ...] wird erst gebaut, wenn jemand einzelne Flaechen
    braucht (Export, Rundung ...) - wie Blender, das Netze als C-Felder haelt. Verhaelt sich sonst wie eine normale Liste."""

    def __init__(self, U=None, cols=None, ci=None, pal=None):
        """Farben: cols = Liste je Dreieck, oder ci = Nummer je Dreieck und pal = Farben dazu; nichts davon = Objektfarbe"""
        super().__init__()
        self._U = None if U is None else np.ascontiguousarray(U, dtype=np.float32).reshape(-1, 3, 3)
        self._cols = cols
        if ci is not None:
            self._ci, self._pal = klein(ci, len(pal)), list(pal)
        self._done = U is None
        if self._U is not None:
            seed(self, self._U)

    @property
    def _cols(self):
        """Farbe je Dreieck als Liste (8 Byte je Dreieck, entsteht erst, wenn sie jemand braucht) oder None = Objektfarbe"""
        if self._cl is None and self._ci is not None:
            self._cl = color_list(self._ci, self._pal)
        return self._cl

    @_cols.setter
    def _cols(self, cols):
        self._cl, self._ci, self._pal, self._fc = cols, None, None, None

    def _fill(self):
        if not self._done:
            P = list(map(tuple, self._U.astype(np.float64).reshape(-1, 3).tolist()))
            it = iter(P)
            cols = self._cols if self._cols is not None else [None] * len(self._U)
            neu = [([a, b, c], col) for a, b, c, col in zip(it, it, it, cols)]
            with _FUELLT:                                    # das Fenster zeichnet weiter, waehrend ein Faden rechnet: beide duerfen fragen
                if not self._done:
                    list.extend(self, neu)
                    self._done = True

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


def gewicht(netz):
    """Speicher eines Netzes, gezaehlt in Dreiecken eines Feldes (36 Byte): eine Python-Liste wiegt je Flaeche 16-mal so viel (Zahl = schon gezaehlt)"""
    return netz or 0 if netz is None or isinstance(netz, int) else len(netz) if is_lazy(netz) else 16 * len(netz)


class Netz(list):
    """Netzliste, auf die der Vorrat schwach verweisen kann (eine einfache Liste laesst das nicht zu)"""
    __slots__ = '__weakref__', '_nr'

    def __reduce_ex__(self, proto):                          # Kopien/Pickle: als normale Liste
        return list, (list(self),)


class Vorrat(dict):
    """Zuletzt gebrauchte fertige Netze: {Kennung: Wert}. Voll ist er nach Gewicht, nicht nach Anzahl, und es weichen die aeltesten (0.191.0).
    Er ist nur fuer Wiederholungen da: was gezeigt wird, merkt sich jedes Objekt selbst (scene.Obj._netz). Vorher warfen die einzelnen
    Zwischenspeicher bei 6 bis 64 Eintraegen alles weg - ab 65 verschieden gerundeten Teilen rechnete jedes Bild alle neu (16 s je Bild) -,
    und 48 grosse Netze als Python-Listen waren 500 MB, durch die jede Speicherbereinigung laufen musste (bis 190 ms Stillstand).
    schwach: was weichen musste, wird trotzdem gefunden, solange noch irgendein Objekt dieses Netz benutzt (gleiche Teile, Verlauf)"""

    def __init__(self, grenze=600000, mindestens=1, schwach=False):
        super().__init__()
        self.grenze, self.mindestens, self.schwach = grenze, mindestens, schwach
        self.summe, self._g, self._leise, self._schloss = 0, {}, {}, threading.RLock()

    def get(self, k, sonst=None):
        with self._schloss:
            w = self.pop(k, None)
            if w is not None:
                self[k] = w                                  # ans Ende: zuletzt gebraucht
                return w
            ref, w = self._leise.get(k, (None, None))
            netz = ref and ref()
            if netz is None:
                return sonst
            return self.merken(k, netz if w is None else tuple(netz if x is self else x for x in w), netz)

    def merken(self, k, wert, netz):
        with self._schloss:
            self.weg(k)
            self[k], self._g[k] = wert, (gewicht(netz), netz)
            self.summe += self._g[k][0]
            while self.summe > self.grenze and len(self) > self.mindestens:
                a = next(iter(self))
                w, n = self[a], self._g[a][1]
                self.weg(a)
                if self.schwach and isinstance(n, (Netz, LazyBase)):
                    self._leise[a] = weakref.ref(n, lambda _r, a=a: self._leise.pop(a, None)), None if w is n else tuple(self if x is n else x for x in w)
        return wert

    def weg(self, k):
        with self._schloss:
            self.pop(k, None)
            self._leise.pop(k, None)
            self.summe -= self._g.pop(k, (0, None))[0]

    def clear(self):
        with self._schloss:
            super().clear()
            self._g.clear()
            self._leise.clear()
            self.summe = 0


def _arr_ok(base):
    """Feld noch gueltig: traege Liste oder nur gelesen gebaut (seit 0.148.0: die Rahmenauswahl baute die Liste von Groot und
    Co. - danach lief jedes Bild ueber 2 Mio. Eintraege, 80-270 ms; der Nutzer sah die Bildrate einbrechen, auch abgewaehlt)"""
    return isinstance(base, LazyBase) and base._U is not None and not getattr(base, '_mut', False)


def color_list(ci, pal):
    """Nummer je Dreieck + Farben -> Liste der Farben"""
    if len(pal) == 1:
        return [pal[0]] * len(ci)
    P = np.empty(len(pal), dtype=object)
    P[:] = pal
    return P[ci].tolist()


def ordered(ci, pal):
    """Farbnummern so, dass die Farben in der Reihenfolge ihres ersten Auftretens stehen; unbenutzte fallen weg -> (ci, pal)"""
    n = np.bincount(ci, minlength=len(pal))
    da = np.nonzero(n)[0]
    erst = {}                                            # gleiche Farbe unter zwei Nummern: eine
    for i, k in sorted((int(np.argmax(ci == k)), int(k)) for k in da) if len(da) <= 64 else \
            sorted(zip(*(x.tolist() for x in np.unique(ci, return_index=True)[::-1]))):
        erst.setdefault(pal[k], []).append(k)
    neu = np.zeros(len(pal), dtype=np.uint8 if len(erst) <= 256 else np.int64)
    for j, ks in enumerate(erst.values()):
        neu[ks] = j
    return neu[ci], list(erst)


def face_colors(base):
    """(Nummer je Dreieck (n,), Farben) oder None, wenn alle die Objektfarbe haben. Die Nummern folgen dem ersten Auftreten"""
    lazy = is_lazy(base) or _arr_ok(base)
    if lazy and base._fc is not None:
        return base._fc
    if lazy and base._ci is not None:
        r = ordered(base._ci, base._pal)
    else:
        tc = tri_colors(base)
        if tc is None:
            return None
        names = {}
        r = np.fromiter((names.setdefault(c, len(names)) for c in tc), dtype=np.int64, count=len(tc)), list(names)
        if len(r[1]) <= 256:
            r = r[0].astype(np.uint8), r[1]
    if lazy:
        base._fc = r
    return r


def colored(base):
    """Hat das Netz eigene Farben je Dreieck?"""
    if is_lazy(base) or _arr_ok(base):
        return base._cl is not None or base._ci is not None
    return any(c is not None for _v, c in base)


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
        if base._cl is None and base._ci is not None and len(base._ci):
            return base._pal[int(base._ci[0])]
        return base._cl[0] if base._cl else None
    return base[0][1] if len(base) else None


def corners(V, T):
    """Ecken der Dreiecke aus Punkten V (k,3) und Nummern T (n,3): V[T] als float32 (n,3,3)"""
    V, T = np.ascontiguousarray(V, dtype=np.float32), np.ascontiguousarray(T, dtype=np.uint32)
    if hasattr(bigmesh.R, 'ecken'):
        A = bigmesh.R.ecken(V.reshape(-1), T.reshape(-1))
        if A is None:
            raise IndexError('Nummer ohne Punkt')
        return A.reshape(-1, 3, 3)
    return V[T]


def indexed(A):
    """Gegenstueck: Dreiecke (n,3,3) float32 -> (Punkte (k,3), Nummern (n,3) uint32). Gleich sind nur bitgleiche Punkte, corners()
    liefert also genau dasselbe Feld zurueck"""
    A = np.ascontiguousarray(A, dtype=np.float32).reshape(-1, 3)
    if hasattr(bigmesh.R, 'punkte'):
        return bigmesh.R.punkte(A)
    erst, inv = bigmesh.uniq_rows(A.view(np.int32).astype(np.int64))
    return A[erst], np.asarray(inv).astype(np.uint32).reshape(-1, 3)


def all_tris(base):
    """True, wenn das Netz nur aus Dreiecken besteht."""
    if is_lazy(base):
        return True
    return all(len(v) == 3 for v, _c in base)


def faecherbar(base):
    """True, wenn die Dreiecke von fan() genau die Flaechen des Netzes sind: jedes Vieleck eben und von seiner ersten Ecke aus ganz zu sehen
    (bei einer Bucht laegen Dreiecke verkehrt herum darueber, bei einem verwundenen Vieleck knickte die Diagonale)"""
    if all_tris(base):
        return True
    m = np.maximum(np.fromiter((len(v) for v, _c in base), dtype=np.int64, count=len(base)) - 2, 0)
    A = np.asarray(tri_array(base), dtype=np.float64)
    if int(m.sum()) != len(A) or not len(A):
        return False
    N = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    q = np.repeat(np.arange(len(m)), m)
    S = np.stack([np.bincount(q, N[:, i], len(m)) for i in range(3)], 1)[q]
    n, s = np.sqrt((N * N).sum(1)), np.sqrt((S * S).sum(1))
    return bool(((N * S).sum(1) >= 0.9999 * n * s - 1e-12).all())


def trim(keep):
    """Eintraege aller Netze freigeben, deren id(base) nicht in keep steht (seit 0.130.2: alte Fassungen, geloeschte Objekte).
    Vorher hielt der Zwischenspeicher sie fest, bis 1,5 GB erreicht waren - gezaehlt nur das Dreiecksfeld."""
    for k in list(_ARR):                             # Schluessel in einem Zug (Rechen-Threads tragen evtl. gleichzeitig ein)
        if k not in keep:
            _los(k)


def _entry(base):
    e = _ARR.get(id(base))
    if e is not None and e['base'] is base:
        _ARR[id(base)] = _ARR.pop(id(base))          # zuletzt benutzt -> ans Ende (LRU)
        return e
    if isinstance(base, LazyBase) and not base._done and base._U is not None:
        seed(base, base._U)                          # aus dem eigenen Feld - die Python-Liste (vielfacher Speicher) nie bauen
        return _ARR[id(base)]
    seed(base, fan(base))
    return _ARR[id(base)]


def fan(base, back=False):
    """Vielecke einer Netzliste als Dreiecke (n, 3, 3) float64, je Vieleck ein Faecher ab der ersten Ecke; back: Ecken rueckwaerts
    (gespiegelte Objekte)"""
    from itertools import chain
    k = np.fromiter((len(v) for v, _c in base), dtype=np.int64, count=len(base))
    P = np.fromiter(chain.from_iterable(chain.from_iterable(v for v, _c in base)), dtype=np.float64, count=3 * int(k.sum())).reshape(-1, 3)
    if len(k) and k.min() == 3 == k.max():
        P = P.reshape(-1, 3, 3)
        return P[:, ::-1] if back else P
    m = np.maximum(k - 2, 0)                             # Dreiecke je Vieleck
    q = np.repeat(np.arange(len(k)), m)
    i = np.arange(len(q)) - np.repeat(np.cumsum(m) - m, m) + 1
    z = np.cumsum(k)
    if back:
        z = z[q] - 1
        return P[np.stack([z, z - i, z - i - 1], 1)]
    z = (z - k)[q]
    return P[np.stack([z, z + i, z + i + 1], 1)]


def tri_array(base):
    return _entry(base)['A']


def ecken(base):
    """Verschiedene Ecken eines kleinen Netzes, (k, 3) float64 - mit den vollen Zahlen seiner Liste (das Feld hat nur float32)"""
    e = _entry(base)
    P = e.get('ecken')
    if P is None:
        P = e['ecken'] = np.array(list(dict.fromkeys(tuple(p) for v, _c in base for p in v)), dtype=np.float64).reshape(-1, 3)
    return P


def klein_aabb(base, R, s, pos):
    """Huelle (min, max) eines kleinen Netzes, auf jede Stelle wie aus den Weltpolygonen; R = None: nicht gedreht"""
    P = ecken(base)
    if R is None:
        e = _entry(base)
        if e.get('lohi') is None:
            e['lohi'] = P.min(0).tolist(), P.max(0).tolist()
        g = [sorted((lo * k + p, hi * k + p)) for lo, hi, k, p in zip(*e['lohi'], s, pos)]
    else:
        x, y, z = P[:, 0] * s[0], P[:, 1] * s[1], P[:, 2] * s[2]
        g = []
        for r, p in zip(R, pos):
            w = r[0] * x + r[1] * y + r[2] * z + p
            g.append((float(w.min()), float(w.max())))
    return tuple(a for a, _b in g), tuple(b for _a, b in g)


def huelle2d(P):
    """Konvexe Huelle von Punkten (n, 2) gegen den Uhrzeigersinn. (scipy legt unter Windows je Aufruf eine Datei im Temp-Ordner an)"""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 2)
    P = np.unique(P[np.isfinite(P).all(1)], axis=0)          # nach x, dann y geordnet
    if len(P) > 300:                                     # was in dem Achteck aus den aeussersten Punkten liegt, kann keine Ecke sein
        D = np.array([(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)], dtype=np.float64)
        E = P[(P @ D.T).argmax(0)]
        F = np.roll(E, -1, axis=0) - E
        innen = np.ones(len(P), dtype=bool)
        for (ax, ay), (dx, dy) in zip(E.tolist(), F.tolist()):
            if dx or dy:
                innen &= dx * (P[:, 1] - ay) - dy * (P[:, 0] - ax) > 0.0
        P = P[~innen]
    q = P.tolist()
    if len(q) < 3:
        return P
    h = []
    for lauf in (q, q[::-1]):
        n = len(h)
        for c in lauf:
            while len(h) >= n + 2 and (h[-1][0] - h[-2][0]) * (c[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (c[0] - h[-2][0]) <= 0.0:
                h.pop()
            h.append(c)
        h.pop()
    return np.array(h, dtype=np.float64).reshape(-1, 2)


def hull(base):
    """Eckpunkte der konvexen Huelle (Einheitskoordinaten) - Huelle/aabb jeder Transformation ergibt sich allein daraus."""
    e = _entry(base)
    h = e['hull']
    if h is None and len(e['A']) <= 600:                 # kleine Netze: alle Ecken tun dasselbe, die Suche lohnt sich nicht
        h = e['hull'] = ecken(base)
    if h is None:
        V = e['A'].reshape(-1, 3)
        try:
            from scipy.spatial import ConvexHull
            h = V[ConvexHull(V).vertices]
        except Exception:  # noqa
            h = V
        e['hull'] = h
    return h


def lage(R, s, pos):
    """Drehen, Strecken, Verschieben als 3x4-Matrix fuer die Rechenkerne: Welt = R @ (v * s) + pos"""
    M = np.empty((3, 4))
    M[:, :3] = np.asarray(R, dtype=np.float64) * np.asarray(s, dtype=np.float64)
    M[:, 3] = pos
    return M


def grenzen(V):
    """(kleinste, groesste) Koordinaten von Punkten (n, 3) float32 oder float64, als float64. np.min ueber die erste Achse braucht fuer
    7 Millionen Punkte 80 ms, der Rechenkern 1 ms"""
    V = np.asarray(V)
    k = len(V) // 3 * 3
    if k < 60000 or biti.dll() is None or V.dtype not in (np.float32, np.float64):
        return V.min(0).astype(np.float64), V.max(0).astype(np.float64)
    e = biti.kern('netz_grenzen')(ecken=np.ascontiguousarray(V[:k]).reshape(-1, 3, 3), lage=np.eye(3, 4))
    lo, hi = np.asarray(e.unten, dtype=np.float64), np.asarray(e.oben, dtype=np.float64)
    return (np.minimum(lo, V[k:].min(0)), np.maximum(hi, V[k:].max(0))) if k < len(V) else (lo, hi)


def outline(base, R, s, pos):
    """Umriss von oben: konvexe Huelle der Draufsicht, Ecken (k, 2) in Welt-mm"""
    M = lage(R, s, pos)
    if bigmesh.R is not None:
        return bigmesh.R.hull_xy(tri_array(base).reshape(-1, 3), M[:2].ravel().tolist())
    return huelle2d(hull(base) @ M[:2, :3].T + M[:2, 3])


def world_aabb(base, R, s, pos):
    """(min, max) des transformierten Netzes: Welt = R @ (v * s) + pos."""
    if biti.dll() is not None:                           # alle Ecken in 1 ms bei 2.5 Mio. Dreiecken (0.191.0); vorher erst die konvexe Huelle: 0.8 s
        e = biti.kern('netz_grenzen')(ecken=tri_array(base), lage=lage(R, s, pos))
        return tuple(e.unten.tolist()), tuple(e.oben.tolist())
    H = hull(base).astype(np.float64) * np.asarray(s, dtype=np.float64)
    W = H @ np.asarray(R, dtype=np.float64).T + np.asarray(pos, dtype=np.float64)
    return tuple(float(v) for v in W.min(0)), tuple(float(v) for v in W.max(0))


def _ecken(e, i):
    """Ecken des i-ten Dreiecks (float64). Kleine Netze haben in ihrer Liste volle Zahlen: Treffer auf 1e-14 statt 1e-6 mm genau"""
    base = e['base']
    if isinstance(base, LazyBase):
        return e['A'][i].astype(np.float64)
    if 'bis' not in e:                               # so viele Dreiecke bis zum Ende jedes Vielecks
        e['bis'] = np.cumsum(np.fromiter((max(len(v) - 2, 0) for v, _c in base), np.int64, len(base)))
    p = int(np.searchsorted(e['bis'], i, 'right'))
    v, j = base[p][0], i - (int(e['bis'][p - 1]) if p else 0)
    return np.array([v[0], v[j + 1], v[j + 2]], dtype=np.float64)


def raycast(base, R, s, pos, o, d):
    """Naechster Treffer des Strahls o + t*d mit dem transformierten Netz -> (t, Welt-Normale) oder None."""
    e = _entry(base)
    A = e['A']
    Rm = np.asarray(R, dtype=np.float64)
    s = np.asarray(s, dtype=np.float64)
    ol = (Rm.T @ (np.asarray(o, dtype=np.float64) - np.asarray(pos, dtype=np.float64))) / s
    dl = (Rm.T @ np.asarray(d, dtype=np.float64)) / s
    if biti.dll() is not None and len(A):
        if 'weit' not in e:                          # Umkreis um den Ursprung
            g = biti.kern('netz_grenzen')(ecken=A, lage=np.eye(3, 4))
            e['weit'] = float(np.linalg.norm(np.maximum(np.abs(g.unten), np.abs(g.oben)))) * 1.001
        dd = float(dl @ dl) or 1.0
        vor = max(0.0, -float(ol @ dl) / dd - e['weit'] / dd ** 0.5)       # Anfang bis an den Umkreis heran: der Kern rechnet mit f32
        x = biti.kern('strahl')(ecken=A, von=ol + vor * dl, nach=dl)
        if x.t_bei < 0:
            return None
        a, b, c = _ecken(e, x.t_bei)
        n = np.cross(b - a, c - a)
        q = float(n @ dl)
        return (float(n @ (a - ol)) / q if q else vor + x.t), _normal(Rm, s, b - a, c - a, d)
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
    A = tri_array(base)
    T = len(A)
    V = A.reshape(-1, 3).astype(np.float64)
    mn = V.min(0)
    span = np.maximum(V.max(0) - mn, 1e-12)
    q = np.minimum(((V - mn) / span * 1048575.0).round().astype(np.int64), 1048575)       # 20 Bit je Achse
    key = (q[:, 0] << 42) | (q[:, 1] << 21) | q[:, 2]
    inv = bigmesh.uniq(key)[2].reshape(T, 3)
    n, lab = bigmesh.tri_comps(inv, int(inv.max()) + 1)
    return lab[inv[:, 0]], int(n)
