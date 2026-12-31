# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Markierung des Magischen Pinsels (Teil der Sitzung). Es gibt immer nur EIN markiertes Teil (seit 0.190.0): Jeder Strich findet den Rand der Stelle
darunter (magic.py) und nimmt sie dazu, auch wenn sie daneben liegt. Ein Strich, der in einer Stelle beginnt oder durch sie laeuft, erweitert sie;
„gehoert nicht dazu“ rechnet die Grenze neu. Eigene Schritte zurueck und vor. Getrennt wird erst mit mark_cut: Alles Markierte wird ein Teil mit
Fuss, der in einer passenden Tasche steckt (inlay.py). Danach beginnt das naechste Teil."""
import numpy as np
from scipy.spatial import cKDTree

from hc import bigmesh

from . import inlay, magic
from .body import SepError

KEEP = 60                     # so viele Schritte
STEP = 1.06                   # um so viel muss sich die Flaeche bei Kleiner und Groesser mindestens aendern
RIM = 0.5                     # mm: so weit bleibt eine Markierung von schon getrennten Teilen weg
SHARP = 5                     # von so vielen Markierungen bleiben alle Groessen im Speicher


OTHER = 'Es wird immer nur ein Teil auf einmal markiert. Bitte zuerst „Markiertes heraustrennen“ oder „Alles entfernen“, dann geht es an dieser Stelle weiter.'


class Mark:
    """Eine Stelle der Markierung; wird nie geaendert, nur ersetzt. at/out = gemalte Punkte (dazu, nicht dazu), ix/val = Rand je Punkt (> 0 innen)"""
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
        self.marks, self.active = (), None                        # Stellen des markierten Teils, Nummer der zuletzt bearbeiteten
        self.mundo, self.mredo = [], []
        self.mark_left = 0                                        # Stellen, die beim letzten Heraustrennen nicht herausgingen
        self._mark_at = {}                                        # {Zahl der Schritte: (Markierung davor, danach)} beim Heraustrennen
        self._sharp, self._tint, self._mark_no, self._whole_mark = [], {}, 0, None

    # ------------------------------------------------------------------ Das markierte Teil
    def marked(self):
        """Alles Markierte zusammen -> (Figur, Rand je Punkt (> 0 innen), Nummer des Teils, Flaeche in mm2, Zahl getrennter Stellen) oder None"""
        if not self.marks:
            return None
        fi = self.marks[0].fi
        b = self.figs[fi].body
        k = self._whole_mark
        if k is None or k[0] is not self.marks or k[1] is not b.V or k[2] is not b.lab:
            X = [m.full(b) for m in self.marks]
            x = X[0] if len(X) == 1 else _bridge(b, self.marks, X)
            n = bigmesh.tri_count(b.F, x > 0) >= 2
            c = bigmesh.tri_comps(b.F[n], len(b.V), x > 0)[1] if n.any() else None
            T = b.F[n]
            isles = 0 if c is None else len(np.unique(c[T[x[T] > 0]]))
            k = self._whole_mark = self.marks, b.V, b.lab, x, int(np.bincount(b.lab[n]).argmax()) if n.any() else 0, float(b._areas()[n].sum()), isles
        return fi, k[3], k[4], k[5] * b.scale ** 2, k[6]

    def mark_stroke(self, fi, pid, X, r, out=False, kind='auto', nodes=()):
        """Strich X (Punkte im Modell, nodes = Punkte des Netzes darunter) mit Halbmesser r: nimmt die Stelle zum markierten Teil dazu, out: gehoert nicht
        dazu. -> neuer Stand fuer mark_set; aendert noch nichts (darf in einem eigenen Faden laufen)"""
        q = self.marked()
        if q is not None and (q[0], q[2]) != (fi, pid):
            raise SepError(OTHER)
        L, b = list(self.marks), self.figs[fi].body
        on = [m for m in L if len(nodes) and (m.full(b)[np.asarray(nodes, int)] > 0).any()]
        if not out:
            m, gone = self.mark_find(fi, pid, X, r, False, kind, {m.id for m in on})
            return self._swap(L, m, gone)
        if not L:
            raise SepError('Umschalt nimmt etwas von der Markierung weg. Bitte zuerst etwas markieren.')
        if not on:                                                # daneben: die naechste Stelle bekommt dort eine Grenze
            P = np.asarray(X, float).reshape(-1, 3)
            on = [min(L, key=lambda m: float(cKDTree(b.V[m.full(b) > 0]).query(P)[0].min()))]
        state = tuple(L), None
        for m in on:                                              # ueberlappen sich Stellen, gibt jede dort etwas ab
            n, gone = self.mark_find(fi, pid, X, r, True, kind, {m.id})
            state = self._swap(list(state[0]), n, gone)
        return state

    @staticmethod
    def _swap(L, m, gone=()):
        """Stelle m statt der Stellen gone -> neuer Stand (Stellen, zuletzt bearbeitete)"""
        gone = set(gone) | ({m.id} if m is not None else set())
        i = next((i for i, q in enumerate(L) if q.id in gone), len(L))
        L = [q for q in L if q.id not in gone]
        if m is not None:
            L.insert(min(i, len(L)), m)
        return tuple(L), m.id if m is not None else L[-1].id if L else None

    # ------------------------------------------------------------------ Eine Stelle rechnen
    def mark_find(self, fi, pid, X, r, out=False, kind='auto', to=None, k=None, like=True):
        """Strich X (Punkte im Modell) mit Halbmesser r -> (neue Stelle oder None: nichts mehr uebrig, Nummern der ersetzten). Aendert noch nichts.
        out: X gehoert nicht dazu; to: Stellen, die erweitert oder verkleinert werden"""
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
        f = magic.Find(b.V, b.F, at, r, self._rgb(fi), no, kind, like=like, less=out)      # auf der ganzen Figur: Schnittkanten sind keine Raender
        m = Mark()
        m.id, m.fi, m.at, m.out, m.r, m.kind = (old[0].id if old else self._next()), fi, at, no, r, kind
        m.n, m.since, m._full = len(b.V), len(b.splits), None
        for i in range(f.best if k is None else k, len(f.sets)):      # der beste Rand kann ganz in einem schon getrennten Teil liegen: dann der naechste
            try:
                return self._level(m, f, i, pid), [q.id for q in old]
            except SepError:
                pass
        raise SepError('Hier ist kein Rand zu finden. Bitte etwas mehr oder mit anderem Pinsel markieren.')

    def mark_kind(self, kind):
        """Zuletzt bearbeitete Stelle mit einer anderen Art von Raendern neu rechnen -> neuer Stand fuer mark_set"""
        m = self.mark(self.active)
        q, gone = self.mark_find(m.fi, m.part(self.figs[m.fi].body), m.at, m.r, False, kind, {m.id}, like=False)
        return self._swap(list(self.marks), q, gone)

    def mark_level(self, n):
        """Naechstgroessere (n = 1) oder kleinere Moeglichkeit zur zuletzt bearbeiteten Stelle -> neuer Stand fuer mark_set oder None, wenn es keine gibt"""
        m = self.mark(self.active)
        f = next((f for q, f in self._sharp if q == self._key(m)), None)
        if f is None:
            b = self.figs[m.fi].body
            f = magic.Find(b.V, b.F, m.at, m.r, self._rgb(m.fi), m.out, m.kind)
        b, k = self.figs[m.fi].body, min(m.k, len(f.sets) - 1)
        was = m.area(b)
        while 0 <= k + n < len(f.sets):
            k += n
            q = Mark()
            for a in ('id', 'fi', 'at', 'out', 'r', 'kind'):
                setattr(q, a, getattr(m, a))
            q.n, q.since, q._full = len(b.V), len(b.splits), None
            self._level(q, f, k, m.part(b))
            if (q.area(b) > STEP * was if n > 0 else STEP * q.area(b) < was):      # derselbe Rand noch einmal: weiter
                return self._swap(list(self.marks), q)
        return None

    def _level(self, m, f, k, pid):
        m.k, m.levels, m.on = k, len(f.sets), float(f.sets[k][1])
        m.ix, m.val = f.ix(k), f.line(k).astype(np.float32)
        b = self.figs[m.fi].body
        if len(b.pieces) > 1:                                     # zu anderen Teilen und ihren Taschen bleibt etwas Wand stehen
            X, gap = b.V[m.ix], RIM / b.scale
            o = np.unique(b.F[b.lab != pid])
            o = b.V[o]
            o = o[((o > X.min(0) - gap) & (o < X.max(0) + gap)).all(1)]
            if len(o):
                m.val = np.minimum(m.val, (cKDTree(o).query(X, workers=-1)[0] / gap - 1.0).astype(np.float32))
        if not (m.val[self._near_at(m, b)] > 0).any():
            raise SepError('Hier ist kein Rand zu finden. Bitte etwas mehr oder mit anderem Pinsel markieren.')
        self._sharp = [(self._key(m), f)] + [q for q in self._sharp if q[0] != self._key(m)][:SHARP - 1]
        return m

    @staticmethod
    def _near_at(m, b):
        """Punkte der Stelle, die unter dem Pinsel liegen"""
        return cKDTree(m.at).query(b.V[m.ix], distance_upper_bound=max(m.r, 1e-6), workers=-1)[0] <= m.r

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
        """Das markierte Teil in seiner Farbe und mit klarem Rand an die Grafik g (gl.SepGL) geben"""
        g.marks = {}
        q = self.marked()
        if q is None or self.figs[q[0]].state != 'ready' or not g.set_psi(q[0], q[1]):
            return
        rgba = np.zeros((len(q[1]), 4), np.uint8)
        rgba[q[1] > 0] = [*(int(255 * v) for v in self.mark_color()), 255]
        g.set_pre(q[0], rgba)
        g.marks[q[0]] = True

    def mark_color(self):
        """Farbe, die das Teil beim Heraustrennen bekommt"""
        return self.next_color()

    # ------------------------------------------------------------------ Aendern
    def mark(self, i):
        m = next((m for m in self.marks if m.id == i), None)
        if m is None:
            raise SepError('Es ist noch nichts markiert.')
        return m

    def mark_set(self, state):
        """Neuen Stand uebernehmen: (Stellen, zuletzt bearbeitete); ein Schritt"""
        self.mundo = (self.mundo + [(self.marks, self.active)])[-KEEP:]
        self.mredo = []
        self.marks, self.active = state

    def mark_drop(self, last=False):
        """Alles Markierte entfernen, last: nur die zuletzt bearbeitete Stelle"""
        if self.marks:
            L = tuple(m for m in self.marks if last and m.id != self.active)
            self.mark_set((L, L[-1].id if L else None))

    def mark_step(self, back=True):
        """Einen Schritt der Markierungen zurueck oder vor -> ging es?"""
        a, b = (self.mundo, self.mredo) if back else (self.mredo, self.mundo)
        if not a:
            return False
        b.append((self.marks, self.active))
        self.marks, self.active = a.pop()
        return True

    # ------------------------------------------------------------------ Heraustrennen
    def mark_cut(self, deep=inlay.DEEP, tol=inlay.TOL, name=None, tell=None):
        """Alles Markierte als ein Teil heraustrennen -> seine Nummer. Danach ist nichts mehr markiert; was sich nicht herausnehmen laesst, bleibt markiert.
        tell(i, n) meldet den Fortschritt"""
        q = self.marked()
        if q is None:
            raise SepError('Es ist noch nichts markiert.')
        fi, x, pid, _a, _n = q
        was, col = (self.marks, self.active), self.mark_color()

        def go(b):
            b.missed, b.tell = [], tell
            try:
                n = b.cut_detail(x, pid, None, name, deep, tol)
            finally:
                b.tell = None
            b.pieces[n].color = col
            self.hand.update((fi, j.id) for j in b.joints if j.a == n)
            return n
        try:
            n = self._do(fi, go)
        except ValueError as ex:
            raise ex if isinstance(ex, SepError) else SepError(str(ex))
        b = self.figs[fi].body
        rest = tuple(m for m in was[0] if len(b.missed) and self._was_missed(m, b))
        self.marks, self.active, self.mundo, self.mredo = rest, rest[0].id if rest else None, [], []
        self.mark_left = len(b.missed)                            # so viele Stellen liessen sich nicht herausnehmen
        self._mark_at[len(self.undo)] = was, (self.marks, self.active)
        self.choice = None
        return fi * bd_step() + n

    @staticmethod
    def _was_missed(m, b):
        on = m.ix[m.val > 0]
        return np.isin(on, np.concatenate(b.missed)).mean() > 0.5

    def _marks_follow(self, back, n):
        """Ein Schritt der Teile ging zurueck oder vor (n = Nummer des Schritts): Markierungen von damals zeigen"""
        q = self._mark_at.get(n)
        if q is not None:
            self.marks, self.active = q[0 if back else 1]
            self.mundo, self.mredo = [], []


def _bridge(b, marks, X):
    """Rand je Punkt fuer alle Stellen zusammen. Liegen zwei fast aneinander (sie enden an derselben Kante oder Rille), wachsen sie dort zusammen"""
    x = np.max(X, axis=0)
    E = [(0, 1), (1, 2), (2, 0)]

    def rim(q):
        T = b.F[(lambda n: (n > 0) & (n < 3))(bigmesh.tri_count(b.F, q > 0))]
        e = np.concatenate([T[:, k] for k in E])
        e = e[(q[e[:, 0]] > 0) != (q[e[:, 1]] > 0)]
        t = q[e[:, 0]] / (q[e[:, 0]] - q[e[:, 1]])
        return b.V[e[:, 0]] + (b.V[e[:, 1]] - b.V[e[:, 0]]) * t[:, None]
    R = [rim(q) for q in X]
    no = np.concatenate([m.out for m in marks]) if any(len(m.out) for m in marks) else None
    for i in range(len(X)):
        for j in range(i):
            if not len(R[i]) or not len(R[j]):
                continue
            g = 0.5 * min(marks[i].r, marks[j].r)
            ti, tj = cKDTree(R[i]), cKDTree(R[j])
            P = R[j][ti.query(R[j], distance_upper_bound=g, workers=-1)[0] < g]
            if not len(P):
                continue
            k = np.flatnonzero(((b.V > P.min(0) - g) & (b.V < P.max(0) + g)).all(1) & (x <= 0))
            d = ti.query(b.V[k], distance_upper_bound=g, workers=-1)[0] + tj.query(b.V[k], distance_upper_bound=g, workers=-1)[0]
            on = d < g
            if no is not None:                                    # „gehoert nicht dazu“ gilt auch hier
                on &= cKDTree(no).query(b.V[k])[0] > min(marks[i].r, marks[j].r)
            k, d = k[on], d[on]
            if not len(k):
                continue
            new = np.zeros(len(x), bool)
            new[k] = True
            T = b.F[bigmesh.tri_count(b.F, new) > 0]
            c = bigmesh.tri_comps(T, len(x), new)[1]              # nur wo es wirklich beide verbindet (nicht durch eine duenne Wand)
            t = T.ravel()
            by = [np.unique(np.repeat(np.where(new[T], c[T], -1).max(1), 3)[X[q][t] > 0]) for q in (i, j)]
            ok = np.isin(c[k], np.intersect1d(*by))
            x = x.copy()
            x[k[ok]] = 0.5 * (1.0 - d[ok] / g)
    return x


def bd_step():
    from .session import STEP
    return STEP
