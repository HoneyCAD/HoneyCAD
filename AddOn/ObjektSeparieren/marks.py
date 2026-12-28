# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Markierungen des Magischen Pinsels (Teil der Sitzung): Jeder Strich findet den Rand eines Details (magic.py) und markiert es nur. Ein Strich, der in
einer Markierung beginnt oder durch sie laeuft, erweitert sie; „gehoert nicht dazu“ rechnet ihre Grenze neu. Eigene Schritte zurueck und vor.
Getrennt wird erst mit mark_cut: jedes Detail wird ein Teil mit Fuss, der in einer passenden Tasche steckt (inlay.py)."""
import numpy as np
from scipy.spatial import cKDTree

from . import body as bd
from . import inlay, magic
from .body import SepError

KEEP = 60                     # so viele Schritte
STEP = 1.06                   # um so viel muss sich die Flaeche bei Kleiner und Groesser mindestens aendern
SHARP = 5                     # von so vielen Markierungen bleiben alle Groessen im Speicher


class Mark:
    """Eine Markierung; wird nie geaendert, nur ersetzt. at/out = gemalte Punkte (dazu, nicht dazu), ix/val = Rand je Punkt (> 0 innen)"""
    __slots__ = ('id', 'fi', 'at', 'out', 'r', 'kind', 'k', 'levels', 'on', 'ix', 'val', 'n', 'since', '_full')

    def full(self, b):
        """Rand je Punkt der Figur, wie sie jetzt ist (nach Schnitten kommen Punkte dazu)"""
        if self._full is None or self._full[0] is not b.V or self._full[4] is not b.lab:
            x = np.full(self.n, -1.0)
            x[self.ix] = self.val
            for p, q, t in b.splits[self.since:]:
                x = np.concatenate([x, x[p] + (x[q] - x[p]) * t])
            x = x[:len(b.V)]
            f = (x[b.F] > 0).sum(1) >= 2
            self._full = b.V, x, int(np.bincount(b.lab[f]).argmax()) if f.any() else 0, float(b._areas()[f].sum()), b.lab
        return self._full[1]

    def part(self, b):
        self.full(b)
        return self._full[2]

    def area(self, b):
        """mm2 in der Groesse des Projekts"""
        self.full(b)
        return self._full[3] * b.scale ** 2


class Marks:
    def _init_marks(self):
        self.marks, self.active = (), None                        # Markierungen, Nummer der gewaehlten
        self.mundo, self.mredo = [], []
        self._mark_at = {}                                        # {Zahl der Schritte: (Markierungen davor, danach)} beim Heraustrennen
        self._sharp, self._tint, self._mark_no = [], {}, 0

    # ------------------------------------------------------------------ Rechnen (darf in einem eigenen Faden laufen)
    def mark_find(self, fi, pid, X, r, out=False, kind='auto', to=None, k=None, like=True):
        """Strich X (Punkte im Modell) mit Halbmesser r -> (neue Markierung oder None: nichts mehr uebrig, Nummern der ersetzten). Aendert noch nichts.
        out: X gehoert nicht dazu; to: Markierungen, die erweitert oder verkleinert werden"""
        b = self.figs[fi].body
        X = np.asarray(X, float).reshape(-1, 3)
        old = [m for m in self.marks if to and m.id in to]
        at = np.concatenate([m.at for m in old] + ([] if out else [X])) if old or not out else X[:0]
        no = np.concatenate([m.out for m in old] + ([X] if out else [])) if old or out else X[:0]
        if out:                                                   # neu weggenommen: fruehere Striche gelten dort nicht mehr
            at = at[cKDTree(X).query(at)[0] > 0.8 * r] if len(at) else at
            if not len(at):
                return None, [m.id for m in old]
        elif len(no):
            no = no[cKDTree(X).query(no)[0] > 0.8 * r]
        r = max([r] + [m.r for m in old]) if not out and old else old[0].r if old else r
        same, like = like, None
        if old and same:
            like = np.max([m.full(b) for m in old], axis=0) > 0
        f = magic.Find(b.V, b.F, at, r, self._rgb(fi), no, kind, b.lab == pid, like=like, less=out)
        m = Mark()
        m.id, m.fi, m.at, m.out, m.r, m.kind = (old[0].id if old else self._next()), fi, at, no, r, kind
        m.n, m.since, m._full = len(b.V), len(b.splits), None
        return self._level(m, f, f.best if k is None else k), [q.id for q in old]

    def mark_level(self, i, n):
        """Naechstgroessere (n = 1) oder kleinere Moeglichkeit zur Markierung i -> Markierung oder None, wenn es keine gibt"""
        m = self.mark(i)
        f = next((f for q, f in self._sharp if q == self._key(m)), None)
        if f is None:
            b = self.figs[m.fi].body
            f = magic.Find(b.V, b.F, m.at, m.r, self._rgb(m.fi), m.out, m.kind, b.lab == m.part(b))
        b, k = self.figs[m.fi].body, min(m.k, len(f.sets) - 1)
        was = m.area(b)
        while 0 <= k + n < len(f.sets):
            k += n
            q = Mark()
            for a in ('id', 'fi', 'at', 'out', 'r', 'kind'):
                setattr(q, a, getattr(m, a))
            q.n, q.since, q._full = len(b.V), len(b.splits), None
            self._level(q, f, k)
            if (q.area(b) > STEP * was if n > 0 else STEP * q.area(b) < was):      # derselbe Rand noch einmal: weiter
                return q
        return None

    def _level(self, m, f, k):
        m.k, m.levels, m.on = k, len(f.sets), float(f.sets[k][1])
        m.ix, m.val = f.ix(k), f.line(k).astype(np.float32)
        if not (m.val > 0).any():
            raise SepError('Hier ist kein Rand zu finden. Bitte etwas mehr oder mit anderem Pinsel markieren.')
        self._sharp = [(self._key(m), f)] + [q for q in self._sharp if q[0] != self._key(m)][:SHARP - 1]
        return m

    @staticmethod
    def _key(m):
        return m.id, m.r, m.kind, m.n, m.at.tobytes(), m.out.tobytes()

    def _next(self):
        self._mark_no += 1
        return self._mark_no

    def _rgb(self, fi):
        """Farben als Hilfe: je Dreieck der Figur, wie sie jetzt ist"""
        g = self.figs[fi]
        if not self.hues or not self.colored():
            return None
        if fi not in self._tint:
            self._tint[fi] = self.rgb_of(g)
        c = self._tint[fi]
        return None if c is None else c[g.body.src]

    # ------------------------------------------------------------------ Zeigen
    def paint_marks(self, g):
        """Alle Markierungen in ihren Farben an die Grafik g (gl.SepGL) geben, die gewaehlte kraeftiger, jede mit klarem Rand"""
        g.marks = {}
        for fi in {m.fi for m in self.marks}:
            f = self.figs[fi]
            if f.state != 'ready':
                continue
            b = f.body
            psi, rgba = np.full(len(b.V), -1.0), np.zeros((len(b.V), 4), np.uint8)
            for m in sorted((m for m in self.marks if m.fi == fi), key=lambda m: -m.area(b)):      # kleine liegen oben
                x = m.full(b)
                on = x > 0
                a = 1.0 if m.id == self.active else 0.62
                both = on & (psi > 0)
                psi = np.where(both, np.minimum(psi, np.abs(x)), np.maximum(psi, x)) if both.any() else np.maximum(psi, x)
                rgba[on] = [*(int(255 * a * v) for v in self.mark_color(m)), int(255 * a)]
            if g.set_psi(fi, psi):
                g.set_pre(fi, rgba)
                g.marks[fi] = True

    # ------------------------------------------------------------------ Aendern
    def mark_for(self, fi, nodes, out=False):
        """Welche Markierungen meint ein Strich ueber diese Punkte (Nummern in V)? out: er nimmt etwas weg -> Menge der Nummern"""
        on = [self.mark_at(fi, n) for n in nodes]
        to = {i for i in on if i is not None}
        if out:                                                   # der Anfang zaehlt; daneben: die gewaehlte bekommt dort eine Grenze
            to = {on[0]} if on[0] is not None else to or ({self.active} if self.active is not None and self.mark(self.active).fi == fi else set())
        return to

    def mark(self, i):
        m = next((m for m in self.marks if m.id == i), None)
        if m is None:
            raise SepError('Diese Markierung gibt es nicht.')
        return m

    def mark_at(self, fi, node):
        """Nummer der Markierung, die den Punkt node (Nummer in V) enthaelt, sonst None; kleine liegen oben"""
        b = self.figs[fi].body
        on = [m for m in self.marks if m.fi == fi and m.full(b)[node] > 0]
        return min(on, key=lambda m: m.area(b)).id if on else None

    def mark_put(self, m, gone=()):
        """Ergebnis von mark_find oder mark_level uebernehmen (ein Schritt)"""
        gone = set(gone) | ({m.id} if m is not None else set())
        i = next((i for i, q in enumerate(self.marks) if q.id in gone), len(self.marks))
        L = [q for q in self.marks if q.id not in gone]
        if m is not None:
            L.insert(min(i, len(L)), m)
        self._mark_set(tuple(L), m.id if m is not None else L[-1].id if L else None)

    def _mark_set(self, marks, active):
        self.mundo = (self.mundo + [(self.marks, self.active)])[-KEEP:]
        self.mredo = []
        self.marks, self.active = marks, active

    def mark_drop(self, i=None):
        """Markierung i (None: alle) entfernen"""
        if self.marks:
            L = () if i is None else tuple(m for m in self.marks if m.id != i)
            self._mark_set(L, L[-1].id if L else None)

    def mark_step(self, back=True):
        """Einen Schritt der Markierungen zurueck oder vor -> ging es?"""
        a, b = (self.mundo, self.mredo) if back else (self.mredo, self.mundo)
        if not a:
            return False
        b.append((self.marks, self.active))
        self.marks, self.active = a.pop()
        return True

    # ------------------------------------------------------------------ Heraustrennen
    def mark_cut(self, deep=inlay.DEEP, tol=inlay.TOL, which=None):
        """Markierte Details heraustrennen -> ([Nummern der neuen Teile], [(Markierung, Grund)], die nicht gingen: sie bleiben markiert)"""
        M = [m for m in self.marks if which is None or m.id in which]
        if not M:
            raise SepError('Es ist noch nichts markiert.')
        fis = sorted({m.fi for m in M})
        got, bad, was = [], [], (self.marks, self.active)

        def go(b):
            fi = next(i for i in fis if self.figs[i].body is b)
            for m in sorted((m for m in M if m.fi == fi), key=lambda m: -m.area(b)):      # grosse zuerst: die Pupille steckt danach im Auge
                back, x = b._state(), m.full(b)
                try:
                    n = b.cut_detail(x, m.part(b), None, None, deep, tol)
                except ValueError as ex:
                    b._restore(back)
                    bad.append((m, str(ex)))
                    continue
                b.pieces[n].color = self.mark_color(m)
                got.append((m, fi * bd_step() + n))
                self.hand.update((fi, j.id) for j in b.joints if j.a == n)
            if fi == fis[-1] and not got:
                raise SepError(bad[0][1])
        self._do(fis, go)
        done = {m.id for m, _u in got}
        L = tuple(m for m in self.marks if m.id not in done)
        self.marks, self.active, self.mundo, self.mredo = L, L[-1].id if L else None, [], []
        self._mark_at[len(self.undo)] = was, (self.marks, self.active)
        self.choice = None
        return [u for _m, u in got], bad

    def _marks_follow(self, back, n):
        """Ein Schritt der Teile ging zurueck oder vor (n = Nummer des Schritts): Markierungen von damals zeigen"""
        q = self._mark_at.get(n)
        if q is not None:
            self.marks, self.active = q[0 if back else 1]
            self.mundo, self.mredo = [], []

    @staticmethod
    def mark_color(m):
        return bd.COLORS[(m.id - 1) % len(bd.COLORS)]


def bd_step():
    from .session import STEP
    return STEP
