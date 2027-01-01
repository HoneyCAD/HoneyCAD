# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - eine Sitzung: das Objekt aus dem Projekt, seine Figuren (getrennte Huellen), Auswahl, Schnitte, Uebernehmen. Das
Fenster und die KI (mcp.py) arbeiten mit derselben Sitzung. Teile haben eine Nummer: Figur * 1000 + Teil."""
import queue
import threading
import time
import types

import numpy as np
from scipy.spatial import cKDTree

from hc import bigmesh

from . import body as bd
from . import cavity, cut
from . import farm as fm
from . import near, review, seams, sheet, voxel
from .body import SepError
from .marks import Marks

INSET = 0.4, 0.35               # Einsatz: mindestens so viel seiner Oberflaeche liegt an, und hoechstens so gross ist er im Vergleich zum anderen
BEAR = 0.5                      # Gesicht: nur Teile, die mindestens diesen Anteil vom groessten Stueck tragen
SCRAP = 0.1                     # zweite Pruefung: Reste der anderen Seite ab diesem Anteil am Quadrat des Nahtradius melden
BARE = 0.25                     # und eine Naht, die zu weniger als diesem Anteil in einer Falte oder auf einer Farbgrenze liegt
STEP = 1000
BIG = 400000                     # ab so vielen Punkten werden die Naehte der Vorschlaege erst bei Bedarf scharf gerechnet
MOST_FINE = 12                   # so viele davon bleiben dann im Speicher (je rund 5 MB)


class Figure:
    """Eine zusammenhaengende Huelle des Objekts"""

    def __init__(self, V, F, src, name):
        self.V, self.F, self.src, self.name = V, F, src, name
        self.vol = voxel.volume(V, F)
        self.body = None
        self.state = 'wait'                                       # wait, build, find, ready, small, bad
        self.progress = 0.0
        self.error = ''
        self.nodelab = None
        self.tone = None                                          # Farbe des Modells je Punkt, False: keine


class Choice:
    """Auswahl: Bereich eines Teils, der abgetrennt werden kann"""

    def __init__(self, fi, pid, psi, part=None, kind='part', flat=False):
        self.fi, self.pid, self.psi, self.part, self.kind, self.flat = fi, pid, psi, part, kind, flat
        self.keep = ()                                            # hier sollen spaeter Verbinder hinein
        self.fine = False                                         # nach der Farbe schon nachgesehen (_refine)

    @property
    def uid(self):
        return self.fi * STEP + self.pid


def load(o):
    """Projekt-Objekt -> (Dreiecke in Welt-mm, Farbe je Dreieck (Liste) oder None)"""
    from hc import scene as sc
    A, cols = sc.world_tri_array(o)
    return np.asarray(A, float).reshape(-1, 3, 3), (cols if isinstance(cols, (list, tuple)) else None)


def unfold(body, M, scale=1.0, look=None):
    """Umgestuelpte Taschen aufloesen. Laeuft eine Trennflaeche ein Stueck ausserhalb der Figur quer durch eine Falte, bekommt ein Teil dort
    einen kleinen Klumpen und sein Nachbar dieselbe Form umgestuelpt; manche Slicer fuellen die Tasche, dann passen die Teile nicht zusammen.
    M = {Teil: Manifold oder None} wird geaendert, scale = echte Groesse je Einheit; look(j) = [(Stueck von a, Stueck von b)], wenn bekannt ist, wo
    sich die beiden Teile ueberhaupt beruehren (grosse Netze) -> [geaenderte Teile]; mit look bleibt M, wie es ist -> {Teil: [was von ihm weg muss]}"""
    from hc import csg
    out, seen, todo = set(), set(), {}
    for j in body.joints:
        A, B = M.get(j.a), M.get(j.b)
        if A is None or B is None or (j.a, j.b) in seen:
            continue
        seen.add((j.a, j.b))
        off = {j.a: [], j.b: []}
        at = [(A, B)] if look is None else look(j)
        for i, (a, b) in enumerate(at):
            n = {p: len(Q) for p, Q in off.items()}
            for c in (a ^ b).decompose():
                if c.volume() * scale ** 3 > -0.05:
                    continue
                T, _c = csg.manifold_to_arrays(c)
                q = csg.manifold_from_arrays(np.asarray(T)[:, ::-1], np.zeros(len(T), int))
                for p, m in ((j.a, a), (j.b, b)) if q is not None else ():
                    if (m - q).volume() > m.volume():             # hier war die Tasche: der andere behaelt seinen Klumpen
                        off[p].append(q)
                        break
            if look is not None:
                at[i] = tuple(_less(m, off[p][n[p]:]) if off[p][n[p]:] else m for p, m in ((j.a, a), (j.b, b)))
        for p, Q in off.items():
            if Q and look is not None:
                todo.setdefault(p, []).extend(Q)
            elif Q:
                D = [x for x in _less(M[p], Q).decompose() if abs(x.volume()) * scale ** 3 > 1e-3]
                M[p] = D[0] if len(D) == 1 else type(A).compose(D)
                out.add(p)
    return sorted(out) if look is None else todo


def _less(m, Q):
    """m ohne alles in Q, in einer Rechnung"""
    import manifold3d as mf
    return type(m).batch_boolean([m] + Q, mf.OpType.Subtract)


AFTER = 3.0                   # so weit (mm) muss das Teil auch danach noch frei sein, wenn der Zapfen schon heraus ist
BEHIND = 8.0                  # so weit (mm) von der Schnittflaeche weg reicht der Freischnitt hoechstens


def room(body, j, scale):
    """So viel mm³ darf ease an der Verbindung j hoechstens wegnehmen (body.room)"""
    return bd.room(sum(np.linalg.norm(cut.area_vector(body.V[q])) for q in j.lines()) * scale ** 2)


def partners(body, a):
    """Alle Teile, an denen das Teil a mit einer Schnittflaeche liegt; zuerst das, in dem es steckt"""
    return list(dict.fromkeys(j.b for j in sorted((j for j in body.joints if j.a == a), key=lambda j: not j.main)))


def ease(body, M, scale=1.0, step=0.4, look=None):
    """Freischnitt: Was beim Zusammenstecken im Weg waere, wird vom Teil weggenommen. Bei einer sehr welligen Naht wird die Schnittflaeche nach
    innen manchmal ein paar Zehntel mm breiter (Schwalbenschwanz): sie passt, laesst sich aber nicht hineinschieben. M wie bei unfold, dazu look(j, p)
    fuer ein weiteres Teil p, an dem j.a liegt. Mehr als room wird nie weggenommen. Nur an der Schnittflaeche: streift weit weg eine Fluegelspitze,
    bleibt sie heil -> [geaenderte Teile]"""
    import manifold3d as mf
    from hc import csg
    from scipy.spatial import cKDTree
    out, todo = [], {}
    for j in body.joints:
        A, B = M.get(j.a), M.get(j.b)
        if A is None or B is None or not j.main or j.plug is None or j.detail:
            continue
        d, L, most = np.asarray(j.plug.d, float), j.plug.depth if j.plug.kind != 'none' else 2.0, room(body, j, body.scale)
        by = [p for p in partners(body, j.a) if M.get(p) is not None]
        face = cKDTree(np.concatenate([x for k in body.joints if k.a == j.a or {k.a, k.b} == {j.a, j.b} for x in [body.V[k.loop]] + [c[0] for c in (k.caps or {}).values() if c is not None]]) * body.scale)      # Druckgroesse, auch wenn M schon in mm ist

        at, side = [[q for p in P for q in ([(A, M[p])] if look is None else look(j, p))] for P in (by, by[1:])]

        def hit(s, at=at):
            """Was bei s mm Abstand noch aneinanderstoesst -> (mm³, Ecken am Platz des Teils in mm)"""
            C = [a.translate(tuple(float(x) for x in d * (s / scale))) ^ b for a, b in at]
            v, out = sum(c.volume() for c in C) * scale ** 3, [np.zeros((0, 3))]
            for c in (q for c in C for q in c.decompose()) if 1e-3 < v < most else ():
                if c.volume() > 0:                                # beginnt es an der Schnittflaeche, gehoert die ganze Stelle dazu, bis BEHIND mm weit
                    X = np.asarray(c.refine_to_length(0.5 / scale).to_mesh().vert_properties, float)[:, :3] * scale - d * s
                    t = face.query(X, distance_upper_bound=BEHIND)[0]
                    out.append(X[t < BEHIND] if t.min() < 1.0 else X[:0])
            return v, np.concatenate(out)
        v = max(hit(s)[0] for s in (0.15 * L, 0.3 * L, 0.5 * L, 0.75 * L, L, L + AFTER))
        if v < 0.2 or v > most:                                   # sehr viel ist kein Haken: ein anderes Koerperteil ist im Weg
            continue
        P = np.concatenate([hit(0.0, side)[1]] + [hit(s)[1] for s in np.arange(step, L + AFTER + 0.5 * step, step)])
        if len(P) < 4:
            continue
        e = np.cross(d, np.eye(3)[np.argmin(np.abs(d))])
        e /= np.linalg.norm(e)
        near = np.concatenate([w * x for w in (-0.08, 0.08) for x in (e, np.cross(d, e))]).reshape(-1, 3)      # etwas Luft zur Seite
        H = []
        for q in np.unique(np.floor(P), axis=0):                  # in Stuecken von 1 mm: jede Huelle folgt der Flaeche
            k = P[((P > q - 0.25) & (P < q + 1.25)).all(1)]
            if len(k) > 3:
                h = mf.Manifold.hull_points((k[:, None] + near).reshape(-1, 3).astype(np.float32) / np.float32(scale))
                if h.volume() > 0:
                    H.append(h)
        if look is not None and H:
            todo.setdefault(j.a, []).extend(H)
        if not H or look is not None:
            continue
        N = _less(A, H)
        gone = (A.volume() - N.volume()) * scale ** 3
        T, c = csg.manifold_to_arrays(N)
        N = csg.manifold_from_arrays(T, c)                        # wie beim Speichern: nur, wenn das Netz danach noch geschlossen ist
        if N is None or gone > most:
            continue
        D = [x for x in N.decompose() if x.volume() * scale ** 3 > 0.05]
        if D:
            M[j.a] = D[0] if len(D) == 1 else type(A).compose(D)
            out.append(j.a)
    return out if look is None else todo


class Session(Marks):
    project = None                                                 # Nummer des Projekts, zu dem obj gehoert (api.project)

    def __init__(self, obj, options=None, later=False):
        """later: das Modell erst in start() lesen (Fenster: bis loaded gibt es noch keine Figuren)"""
        self.obj, self.name = obj, obj.name or ''
        self.color = obj.color
        self.cols = self._many = None                             # Farbe je Dreieck; sind es mehrere?
        self.opt = dict(bd.OPT, **(options or {}))
        self.figs, self.note = [], ''
        self.undo, self.redo = [], []
        self.choice = None
        self.version = 0                                          # zaehlt bei jeder Aenderung der Teile hoch
        self.stop = False
        self.farm = self.thread = None
        self._home_key, self._homes, self._inset = None, {}, (0, {})
        self.loaded, self.error = False, ''
        self.plate = (256, 256)                                   # Druckplatte des Projekts (mm)
        self._rim = {}                                            # Stellen, deren Tasche in die Luft ragt: je Detail sein Zustand und die Verbindungen
        self._for = {}                                            # fuer welche Teile gilt der Vorschlag des Gesichts?
        self._bear = {}
        self.faces, self.sure, self.guard = {}, {}, True          # Gesichter je Figur [(Mitte, Blickrichtung, Radius, Grenze, oben)]: dort nie eine Stuetze
        self.laid, self._lays, self._pick, self._own = {}, {}, {}, {}      # Lagen fuer den Druck: je Teil sein Zustand, dazu die gefundenen Lagen
        self.together, self._pairs = True, {}                     # Paare (beide Beine) mit einem Verbinder
        self.hues, self.turn = True, 0                            # Farbgrenzen helfen beim Finden der Naehte; Nummer der Suche
        self.hand = set()                                         # (Figur, Verbindung) mit von Hand gelegter Naht
        self._init_marks()
        self._fix = {}                                            # grosse Netze: Teil -> (Stand, Quader, in denen result() etwas berichtigen muss)
        self._seen, self.proof = {}, {}                           # zweite Pruefung je Teil: Naht, alles zusammen
        if not later:
            self._load()

    def _load(self):
        T, self.cols = load(self.obj)
        self._split_shells(T)
        self.loaded = True

    # ------------------------------------------------------------------ Vorbereiten
    def _split_shells(self, T):
        self.figs = self._shells(T)

    def _shells(self, T):
        V, F, src = bd.weld(T, rows=True)
        V, F, bad, src = bd.clean(V, F, src)
        if bad:
            r = self._repair(T)
            if r is None:
                raise SepError('Das Modell ist nicht geschlossen und ließ sich nicht flicken.')
            V, F, src = r
            self.note = 'Kleine Löcher im Modell wurden geschlossen.'
        n, fl = bd.shells(V, F)
        if n > 1:
            vol = np.bincount(fl, weights=np.einsum('ij,ij->i', V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])) / 6.0, minlength=n)
            if (vol < 0).any() and (vol > 0).any():               # Hohlraeume innen: zum Trennen gefuellt (der Slicer fuellt mit Muster)
                keep = vol[fl] > 0
                F, src = F[keep], None if src is None else src[keep]
                self.note = 'Das Modell ist innen hohl. Zum Trennen wird der Hohlraum gefüllt.'
                n, fl = bd.shells(V, F)
        if n > 1 and self._overlap(V, F, fl, n):
            r = self._union(V[F], fl, n)
            if r is not None:
                V, F, src = r[0], r[1], None if src is None else src[r[2]]
                n, fl = bd.shells(V, F)
        size = np.bincount(fl, minlength=n)
        vol = np.abs(np.bincount(fl, weights=np.einsum('ij,ij->i', V[F[:, 0]] - V[0], np.cross(V[F[:, 1]] - V[0], V[F[:, 2]] - V[0])) / 6.0, minlength=n))
        figs = []
        by = np.argsort(fl, kind='stable')
        at = np.r_[0, np.cumsum(size)]
        for i in np.argsort(-size, kind='stable'):
            if vol[i] < 1e-9 * vol.max():                         # zwei Dreiecke Ruecken an Ruecken: kein Material, im fertigen Teil nur ein loser Splitter
                continue
            f = by[at[i]:at[i + 1]]
            u, inv = np.unique(F[f], return_inverse=True)
            figs.append(Figure(V[u], inv.reshape(-1, 3), None if src is None else src[f], self.name))
        big = max(abs(g.vol) for g in figs)
        for g in figs:
            if g.vol <= 0 or g.vol < 0.02 * big or len(g.F) < 60:
                g.state = 'small'
        return figs

    @staticmethod
    def _repair(T):
        try:
            from hc import csg
            r = csg.repair_mesh(T, np.arange(len(T)))             # statt Farben die Nummern: so bleibt die Herkunft bekannt
            if r is None:
                return None
            V, F = np.asarray(r[0], float), np.asarray(r[1], np.int64)
            V, F, bad, src = bd.clean(V, F, np.asarray(r[2], np.int64))
            return None if bad else (V, F, src)
        except Exception:   # noqa
            return None

    @staticmethod
    def _overlap(V, F, fl, n):
        lo = np.full((n, 3), np.inf)
        hi = np.full((n, 3), -np.inf)
        for k in range(3):
            np.minimum.at(lo, fl, V[F[:, k]])
            np.maximum.at(hi, fl, V[F[:, k]])
        for i in range(min(n, 400)):
            m = (lo < hi[i]).all(1) & (hi > lo[i]).all(1)
            if m.sum() > 1:
                return True
        return False

    @staticmethod
    def _union(T, fl, n):
        """Ineinander steckende Huellen vereinigen -> (V, F, aus welchem Dreieck von T es stammt) oder None"""
        try:
            from hc import csg
            m = None
            for i in range(n):
                k = csg.manifold_from_arrays(T[fl == i], np.zeros(int((fl == i).sum()), int), repair=True)
                if k is None:
                    return None
                m = k if m is None else m + k
            A, _c = csg.manifold_to_arrays(m)
            V, F = bd.weld(A)
            V, F, bad, _r = bd.clean(V, F)
            return None if bad else (V, F, bd.origin(T, V, F))
        except Exception:   # noqa
            return None

    def start(self):
        """Im Hintergrund vorbereiten: Netz, Wuerfel, Naehte - die groesste Figur zuerst"""
        if self.thread is None:
            self.farm = fm.make()
            self.thread = threading.Thread(target=self._prepare, daemon=True)
            self.thread.start()

    def _prepare(self):
        """Hintergrund: lesen, Figuren nacheinander aufbauen; waehrend die naechste aufgebaut wird, sucht _search schon Naehte"""
        halt = lambda turn=self.turn: self.stop or self.turn != turn  # noqa: E731
        try:
            if not self.loaded:
                self._load()
        except Exception as ex:   # noqa
            self.error = str(ex) or type(ex).__name__
            return
        q = queue.Queue()
        t = threading.Thread(target=self._search, args=(q, halt), daemon=True)
        t.start()
        for g in self.figs:
            if g.state != 'wait' or halt():
                continue
            try:
                g.state = 'build'
                b = bd.Body(g.V, g.F, stop=halt, progress=lambda f, g=g: setattr(g, 'progress', 0.5 * f), rgb=self.rgb_of(g) if self.hues else None)
                g.progress, g.body, g.state = 0.5, b, 'find'
                q.put(g)
            except InterruptedError:
                break
            except Exception as ex:   # noqa
                g.state, g.error = 'bad', str(ex)
        q.put(None)
        t.join()

    def colored(self):
        """Hat das Modell mehrere Farben, die beim Finden helfen koennten?"""
        return self.cols is not None and len(set(self.cols)) > 1 and any(g.src is not None for g in self.figs)

    def rgb_of(self, g):
        """Farbe je Dreieck einer Figur (n, 3) von 0 bis 1 oder None"""
        if self.cols is None or g.src is None:
            return None
        k = {c: i for i, c in enumerate(dict.fromkeys(self.cols))}
        if len(k) < 2:
            return None
        t = np.array([rgb(c or self.color) for c in k], np.float32)
        return t[np.fromiter((k[c] for c in self.cols), np.int64, len(self.cols))[g.src]]

    @property
    def colorful(self):
        """Hat das Modell eigene Farben (Textur, bemalt), also mehr als eine?"""
        if self._many is None and self.loaded:
            self._many = self.cols is not None and len({c or self.color for c in self.cols}) > 1
        return bool(self._many)

    def own_colors(self, i):
        """Farben des Modells je Punkt der Figur i, wie sie jetzt ist, (n, 3) von 0 bis 1 oder None"""
        g = self.figs[i]
        if g.tone is None:
            c = self.rgb_of(g)
            g.tone = False if c is None else np.stack([np.bincount(g.F.ravel(), weights=np.repeat(c[:, k], 3), minlength=len(g.V)) for k in range(3)], 1).astype(
                np.float32) / np.maximum(np.bincount(g.F.ravel(), minlength=len(g.V)), 1)[:, None].astype(np.float32)
        return None if g.tone is False else g.tone if g.body is None else review.carry(g.body, g.tone)

    def set_hues(self, on):
        """Farbgrenzen beim Suchen beachten oder nur die Form -> True, wenn neu gesucht wird (nur solange nichts getrennt ist)"""
        if bool(on) == self.hues or any(g.body is not None and g.body.joints for g in self.figs):
            return False
        self.hues = bool(on)
        self.turn += 1                                            # haelt die laufende Suche an
        if self.thread is not None:
            self.thread.join()
        for g in self.figs:
            if g.state != 'small':
                g.body, g.nodelab, g.state, g.progress, g.error = None, None, 'wait', 0.0, ''
        self.undo, self.redo, self.choice, self._pairs = [], [], None, {}
        self.version += 1
        if self.thread is not None:
            self.thread = threading.Thread(target=self._prepare, daemon=True)
            self.thread.start()
        return True

    def _search(self, q, halt):
        fm.calm()
        later = []
        while not halt():
            g = q.get()
            if g is None:
                break
            b = g.body
            try:
                b.suggest(lambda f, g=g: setattr(g, 'progress', 0.5 + 0.5 * f), halt, self.farm)
                big = len(b.V) > BIG                              # Millionen Punkte: eine Naht wird erst scharf gerechnet, wenn die Maus darauf zeigt (sharpen)
                self._fine(b, [p for p in b.shown if p.sure][:4 if big else None], halt)
                g.state = 'ready'
                if not big:
                    self._fine(b, [p for p in b.shown if id(p) not in b.fine], halt)
                    later.append(b)
            except InterruptedError:
                return
            except Exception as ex:   # noqa
                g.state, g.error = 'bad', str(ex)
        for b in later:                                           # der Rest in Ruhe, damit jede Auswahl sofort scharf ist
            try:
                self._fine(b, [p for p in b.parts if id(p) not in b.fine], halt)
            except InterruptedError:
                return

    def sharpen(self, fi, part):
        """Feine Naht eines Vorschlags am unzerlegten Modell nachholen (darf in einem eigenen Faden laufen) -> ist sie jetzt da?"""
        b = self.figs[fi].body
        if id(part) not in b.fine:
            if getattr(b, 'plain', None) is None:
                b.plain = bd.Body.light(b.data0)
            psi = bd.job_trace(b.plain, part.m, part.bar)
            if psi is not None:
                b.fine[id(part)] = psi
                L = [k for k in b.fine if k != id(part)]
                for k in L[:max(0, len(L) - MOST_FINE)] if len(b.V) > BIG else ():
                    b.fine.pop(k, None)
        return id(part) in b.fine

    def _fine(self, b, parts, halt):
        if not self.farm.procs or not parts:
            return
        try:
            if not hasattr(b, 'file'):
                b.file = self.farm.share(**b.data0)
            for i in range(0, len(parts), 28):
                for p, psi in zip(parts[i:i + 28], self.farm.map(b.file, 'trace', [(p.m, p.bar) for p in parts[i:i + 28]], stop=halt)):
                    if psi is not None:
                        b.fine[id(p)] = psi
        except (OSError, RuntimeError):
            pass

    def busy(self):
        """Figuren, an denen noch gearbeitet wird -> Text oder ''"""
        for g in self.figs:
            if g.state in ('wait', 'build', 'find'):
                return g
        return None

    def wait(self, pump=None, limit=180.0, what=('ready', 'small', 'bad')):
        """Warten, bis alle Figuren fertig sind (KI)"""
        self.start()
        t = time.time()
        while (not self.loaded and not self.error or any(g.state not in what for g in self.figs)) and time.time() - t < limit and not self.stop:
            if pump is not None:
                pump()
            time.sleep(0.01)
        if self.error:
            raise SepError(self.error)
        return self.loaded and not any(g.state not in what for g in self.figs)

    def close(self):
        self.stop = True
        if self.farm is not None:
            self.farm.close()

    # ------------------------------------------------------------------ Teile
    def pieces(self):
        """[(Nummer, Figur, Piece oder None)], Koerper zuerst"""
        out = []
        for i, g in enumerate(self.figs):
            if g.body is None:
                out.append((i * STEP, g, None))
            else:
                out += [(i * STEP + p.id, g, p) for p in g.body.pieces.values()]
        return out

    def body(self, uid):
        g = self.figs[uid // STEP] if 0 <= uid // STEP < len(self.figs) else None
        if g is None or g.body is None or uid % STEP not in g.body.pieces:
            raise SepError('Dieses Teil gibt es nicht (mehr).')
        return g.body, uid % STEP

    def piece(self, uid):
        b, p = self.body(uid)
        return b.pieces[p]

    def title(self, uid):
        g = self.figs[uid // STEP]
        p = g.body.pieces.get(uid % STEP) if g.body else None
        if p is not None and uid % STEP and p.name:
            return p.name
        from hc.i18n import T
        if uid % STEP:
            j = self.joint(uid)
            return T('Detail %d' if j is not None and j.detail else 'Teil %d') % self.count_of(uid)
        base = p.name if p is not None and p.name not in ('', 'Körper') else T('Körper')
        many = sum(1 for i, g in enumerate(self.figs) if g.state != 'small' and i not in self.small_home()) > 1
        return base + (' %d' % (uid // STEP + 1) if many else '')

    def count_of(self, uid):
        """Laufende Nummer ueber alle Figuren (Teil 1, 2, 3 ...)"""
        k = [u for u, _g, p in self.pieces() if u % STEP]
        return sorted(k).index(uid) + 1 if uid in k else 0

    def small_home(self):
        """Winzige Huellen (Augen, Knoepfe) und Einsaetze (Bauch, Flughaut) gehoeren zum Teil, an dem sie liegen: {Figur: Teil-Nummer}"""
        ready = sum(1 for g in self.figs if g.body is not None)
        if self._home_key != (self.version, ready):
            from scipy.spatial import cKDTree
            self._home_key, self._homes = (self.version, ready), {}
            small = [i for i, g in enumerate(self.figs) if g.body is None and g.state == 'small']
            inset = {i: j for i, j in self._insets(ready).items() if not self.figs[i].body.joints}      # selbst zerlegt: dann ist es eine eigene Figur
            big = [(i, g.body) for i, g in enumerate(self.figs) if g.body is not None and i not in inset]
            if (small or inset) and big:
                P = np.concatenate([b.V[b.F].mean(1) for _i, b in big])
                U = np.concatenate([i * STEP + b.lab for i, b in big])
                t = cKDTree(P)
                for i in small:
                    V = self.figs[i].V
                    d, k = t.query(V[:: max(1, len(V) // 40)])
                    self._homes[i] = int(U[k[int(np.argmin(d))]])
                for i, j in inset.items():
                    on = U // STEP == j
                    d, k = cKDTree(P[on]).query(sheet.scatter(self.figs[i].V[self.figs[i].F], 1500)[0])
                    near = U[on][k[d <= np.quantile(d, 0.5)]]
                    self._homes[i] = int(np.bincount(near).argmax())
        return self._homes

    def _insets(self, ready):
        """Huellen, die grossflaechig an einer viel groesseren anliegen: {Figur: groessere Figur}"""
        if self._inset[0] != ready:
            from scipy.spatial import cKDTree
            figs = [i for i, g in enumerate(self.figs) if g.body is not None]
            S = {i: sheet.scatter(self.figs[i].V[self.figs[i].F], 30000) for i in figs} if len(figs) > 1 else {}
            size = max((float(np.ptp(self.figs[i].V, axis=0).max()) for i in figs), default=0.0)
            out = {}
            for i in S:
                for j in sorted((j for j in S if S[i][1] < INSET[1] * S[j][1]), key=lambda j: -S[j][1]):
                    if (cKDTree(S[j][0]).query(S[i][0][:3000], distance_upper_bound=0.008 * size)[0] < np.inf).mean() > INSET[0]:
                        out[i] = j
                        break
            for i in out:                                         # Einsatz im Einsatz: zum aeussersten
                while out[i] in out:
                    out[i] = out[out[i]]
            self._inset = ready, out
        return self._inset[1]

    def joint(self, uid):
        """Hauptverbindung eines abgetrennten Teils (dort sitzt der Verbinder) oder None"""
        g = self.figs[uid // STEP]
        if g.body is None:                                        # wird noch vorbereitet
            return None
        b, p = self.body(uid)
        js = [j for j in b.joints if j.a == p]
        return next((j for j in js if j.main), js[0] if js else None)

    def next_color(self):
        used = [tuple(p.color) for _u, _g, p in self.pieces() if p is not None and p.color is not None]
        for c in bd.COLORS:
            if tuple(c) not in used:
                return c
        return bd.COLORS[len(used) % len(bd.COLORS)]

    # ------------------------------------------------------------------ Auswahl
    def _nodes(self, g):
        b = g.body
        key = (len(b.V), b.count, len(b.joints), len(b.pieces))
        if g.nodelab is None or g.nodelab[0] != key:
            nl = np.full(b.skin.nn, -1, np.int32)
            nl[b.lb[b.F.ravel()]] = np.repeat(b.lab, 3)
            g.nodelab = (key, nl)
        return g.nodelab[1]

    def options_at(self, fi, pid, node):
        """Vorschlaege, die den Knoten enthalten, klein nach gross. -> ([Part], Nummer der Vorgabe)"""
        g = self.figs[fi]
        b = g.body
        nl = self._nodes(g)
        here = nl == pid
        tot = float(b.skin.na[here].sum())
        out = []
        for p in b.parts:
            if not p.m[node] or p.q > 2.6:
                continue
            a = float(b.skin.na[p.m & here].sum())
            if a < 0.0012 * b.skin.tot or a > 0.985 * tot:
                continue
            out.append((a, p))
        out.sort(key=lambda t: t[0])
        keep = []
        for a, p in out:                                          # fast gleich grosse: die schaerfere Naht behalten
            if keep and a < 1.12 * keep[-1][0]:
                if (p.level == 1, -p.q) > (keep[-1][1].level == 1, -keep[-1][1].q):
                    keep[-1] = (a, p)
            else:
                keep.append((a, p))
        ps = [p for _a, p in keep]
        if not ps:
            return [], 0
        best = [i for i, p in enumerate(ps) if p.sure] or [i for i, p in enumerate(ps) if p.level == 1]
        if not best:
            best = [int(np.argmin([p.q for p in ps]))]
        return ps, best[0]

    def pick(self, fi, pid, part):
        """Vorschlag auswaehlen (feine Naht) -> Choice"""
        b = self.figs[fi].body
        return self._choose(self._refine(Choice(fi, pid, b.seam(part, pid), part)))      # gezeigt wird die Naht, die auch geschnitten wird

    def _refine(self, c):
        """Zweite Pruefung vor dem Schnitt: haengt nach der Farbe noch ein Fetzen der anderen Seite daran? Dann die Naht berichtigen"""
        if c.part is not None and not c.flat and not c.keep and not c.fine:
            c.psi, c.fine = review.refine(self.figs[c.fi].body, c.psi, c.pid, c.part.bar)[0], True
        return c

    def rough(self, fi, part):
        """Schnelle Anzeige: feine Naht, wenn schon gerechnet, sonst grob"""
        b = self.figs[fi].body
        f = b.fine.get(id(part))
        if f is None:
            return np.where(part.m[b.lb], 1.0, -1.0)
        psi = f.astype(float)
        for a, c, t in b.splits:
            psi = np.concatenate([psi, psi[a] + (psi[c] - psi[a]) * t])
        return psi

    def pick_mask(self, fi, pid, x, snap=True, kind='brush'):
        """Freie Auswahl (bool je Punkt); umrandete Stellen gehoeren dazu. snap: Naht in die naechste Falte ziehen"""
        b = self.figs[fi].body
        f = np.flatnonzero(b.lab == pid)
        x = b.tidy(x, f, pid)
        s = x[b.F[f]].sum(1)
        if not (s == 3).any() or not (s == 0).any():
            raise SepError('Bitte einen Teil auswählen, nicht das Ganze.')
        psi = b.trace(x, pid, snap=snap)
        if snap:                                                  # keine Falte in der Naehe: es gilt genau das Gemalte
            ar, F = b._areas()[f], b.F[f]
            was, now = (x[F].sum(1) >= 2), (psi[F] > 0).sum(1) >= 2
            both, one = float(ar[was & now].sum()), float(ar[was].sum())
            if both < 0.6 * one or float(ar[now].sum()) > 2.5 * one:
                psi = b.trace(x, pid, snap=False)
        return self._choose(Choice(fi, pid, psi, None, kind))

    def pick_plane(self, fi, pid, o, n, only=None, snap=False):
        b = self.figs[fi].body
        psi = b.plane(pid, o, n, only)
        if snap:
            psi = b.trace(psi > 0, pid, width=4.0)
        return self._choose(Choice(fi, pid, psi, None, 'line', not snap))

    def pick_path(self, fi, path, ring=False, far=None):
        """Gezeichnete Naht (path.Path) schliessen und das Stueck auswaehlen. ring: die Punkte liegen schon ringsum;
        far() -> Gegenpunkt auf der Rueckseite, falls die Naht hinten herum weiterlaufen soll"""
        path.ring = bool(ring)
        b = self.figs[fi].body
        m = path.close(None if far is None or len(path.pts) < 2 or path.around() else far())
        x = b.region(m, path.pid)
        psi = b.trace(x, path.pid, width=1.3, snap=path.snap)
        if path.snap:                                             # die feine Naht bleibt bei der gezeichneten
            f = b.lab == path.pid
            ar, F = b._areas()[f], b.F[f]
            was, now = x[F].sum(1) >= 2, (psi[F] > 0).sum(1) >= 2
            if float(ar[was & now].sum()) < 0.7 * float(ar[was].sum()) or float(ar[now].sum()) > 1.5 * float(ar[was].sum()):
                psi = b.trace(x, path.pid, snap=False)
        return self._choose(Choice(fi, path.pid, psi, None, 'path'))

    def _choose(self, c):
        """Auswahl uebernehmen, wenn wirklich etwas (und nicht alles) darin liegt"""
        b = self.figs[c.fi].body
        n = (c.psi[b.F[b.lab == c.pid]] > 0).sum(1) >= 2
        if n.sum() < 4 or (~n).sum() < 4:
            raise SepError('Die Auswahl ist zu klein. Bitte etwas mehr markieren.')
        self.choice = c
        return c

    def share(self, c):
        """Anteil der Auswahl an der Oberflaeche ihres Teils"""
        b = self.figs[c.fi].body
        f = b.lab == c.pid
        a = b._areas()
        s = (c.psi[b.F] > 0).sum(1) >= 2
        return float(a[f & s].sum() / max(a[f].sum(), 1e-9))

    # ------------------------------------------------------------------ Aendern
    def _do(self, fi, fn):
        """Aenderung an einer Figur (oder an mehreren: fi = Liste) mit Rueckgaengig"""
        many = list(fi) if isinstance(fi, (list, tuple)) else [fi]
        bs = [self.figs[i].body for i in many]
        for b in bs:
            b.mark()
        hold = self.farm is not None and not self.farm.pause
        try:
            if hold:                                              # was der Nutzer gerade tut, geht vor
                self.farm.pause = True
            r = [fn(b) for b in bs][0]
        except Exception:
            for b in bs:
                b._restore(b.undo.pop())
            raise
        finally:
            if hold:
                self.farm.pause = False
        self.undo.append(many)
        self._mark_at.pop(len(self.undo), None)
        while any(sum(m.count(i) for m in self.undo) > bd.STEPS for i in many):      # so weit zurueck reichen die Figuren
            self.undo.pop(0)
            self._mark_at = {n - 1: q for n, q in self._mark_at.items() if n > 1}
        self.redo = []
        self.version += 1
        return r

    def cut(self, c=None, opt=None, name=None):
        """Auswahl abtrennen -> Nummer des neuen Teils"""
        c = c or self.choice
        if c is None:
            raise SepError('Es ist nichts ausgewählt.')
        col = self.next_color()

        def go(b):
            self._refine(c)
            legs = c.part if c.part is not None and c.part.stand else None
            again = lambda d=None: b.cut(c.psi, c.pid, dict(self.opt, **(opt or {})), name, c.flat, c.keep, legs, d)  # noqa: E731
            back = b._state()
            n = self._loosen(b, c.fi, again(), again, back) if not c.flat and legs is None else again()
            b.pieces[n].color = col
            if c.part is None:                                    # von Hand gelegt: wo die Naht laeuft, hat der Nutzer entschieden
                self.hand.update((c.fi, j.id) for j in b.joints if j.a == n)
            return n
        try:
            n = self._do(c.fi, go)
        except ValueError as ex:
            raise ex if isinstance(ex, SepError) else SepError(str(ex))
        self.choice = None
        return c.fi * STEP + n

    def _loosen(self, b, fi, n, again, back):
        """Laesst sich das neue Teil n wirklich herausziehen? Wenn nicht (die Spitze eines Fluegels stoesst weit unten ans Kleid): messen, wohin es frei ist,
        und noch einmal so schneiden. again(Richtung) schneidet, back = Stand davor -> Nummer des Teils"""
        def jam(n):
            r = self.check(fi * STEP + n)
            r = r[0] if r else {}
            if not r.get('closed', True):                         # offenes Netz: schlechter als jedes klemmende
                return np.inf
            ok = r.get('fits', True) and r.get('pulls_out', True)
            return 0.0 if ok else max(r['overlap_mm3'], r['pull_mm3'])
        j = next((j for j in b.joints if j.a == n and j.main and not j.detail), None)
        best = jam(n) if j is not None and bigmesh.R is not None else 0.0
        if not best:
            return n
        now = b._state()
        for d in b.ways_out(j, 3):
            b._restore(back)
            try:
                m = again(d)
            except ValueError:
                continue
            v = jam(m)
            if v < best:
                best, now, n = v, b._state(), m
            if not v:
                break
        b._restore(now)
        return n

    def connector(self, uid, **kw):
        """Verbinder eines Teils aendern (kind, shape, tol, size, depth, gap)"""
        j = self.joint(uid)
        if j is None:
            raise SepError('Der Körper hat keinen eigenen Verbinder. Bitte ein abgetrenntes Teil wählen.')

        deep = kw.pop('deep', None)
        if j.detail:                                              # Details haben keinen Verbinder: nur Spiel und Tiefe
            if 'tol' not in kw and deep is None:
                raise SepError('Details stecken mit ihrem Fuß in der Figur und haben keinen Verbinder. Ändern lassen sich Tiefe und Spiel.')

            def foot(b):
                for q in b.joints:
                    if q.a == j.a and q.detail:
                        q.opt = dict(q.opt, tol=float(kw.get('tol', q.opt['tol'])))
                        q.want = q.want if deep is None else float(deep)
                b.fit_detail(j.a)
            self._do(uid // STEP, foot)
            return

        def go(b):
            k = next(q for q in b.joints if q.id == j.id)
            k.opt = dict(k.opt, **kw)
            for q in b.joints:
                if q.group == k.group and q.a == k.a:
                    q.opt = dict(q.opt, **kw)
                    b.fit(q)
        self._do(uid // STEP, go)

    def connector_all(self, **kw):
        """Verbinder aller Teile auf einmal aendern -> Zahl der Teile"""
        fis = [i for i, g in enumerate(self.figs) if g.body is not None and any(not j.detail for j in g.body.joints)]

        def go(b):
            J = [j for j in b.joints if not j.detail]
            for j in J:
                j.opt, j.plug = dict(j.opt, **kw), None
            for j in sorted(J, key=lambda j: not j.main):
                b.fit(j)
        if fis:
            self._do(fis, go)
        return sum(1 for i in fis for j in self.figs[i].body.joints if j.main and not j.detail)

    def join(self, uid):
        """Teil wieder mit dem Teil verbinden, von dem es kam"""
        j = self.joint(uid)
        if j is None:
            raise SepError('Dieses Teil hängt an nichts.')
        self._do(uid // STEP, lambda b: b.join(j.id))
        self.choice = None

    # ------------------------------------------------------------------ Innen hohl
    def hollow_at(self, uid=None):
        """Teil, das sich aushoehlen laesst: das gewaehlte (oder die Figur, in der das gewaehlte Detail steckt), sonst das mit den meisten
        herausgetrennten Fenstern -> Nummer oder None"""
        n = {}
        for i, g in enumerate(self.figs):
            for j in g.body.joints if g.body is not None else ():
                if j.detail and not j.flat:
                    n[i * STEP + j.b] = n.get(i * STEP + j.b, 0) + 1
        j = self.joint(uid) if uid is not None else None
        if j is not None and j.detail:
            uid = uid // STEP * STEP + j.b
        return uid if uid in n else max(n, key=n.get) if n else None

    def hollow(self, uid, wall=None):
        """Teil innen aushoehlen (Wand in mm) oder wieder massiv machen (None) -> Angaben oder None. Hinter jedem Fenster geht es in den Hohlraum"""
        p = self.piece(uid)
        if p is None or wall is None and p.hollow is None:
            return None

        def go(b):
            b.pieces[uid % STEP].hollow = None if wall is None else float(np.clip(wall, *cavity.WALL))
            r = b.cave(uid % STEP)
            if isinstance(r, str):
                raise SepError(r)
        self._do(uid // STEP, go)
        return self.cave(uid)

    def cave(self, uid):
        """Angaben zum Hohlraum: dict(wall, volume (cm³), size, openings, opening (mm), closed), Text (warum es nicht geht) oder None"""
        p = self.piece(uid) if uid is not None else None
        if p is None or p.hollow is None or p.cave is None:
            return None
        return p.cave[1] if isinstance(p.cave[1], str) else p.cave[1][4]

    def stale(self):
        """Muss ein Hohlraum neu gerechnet werden?"""
        return any(g.body is not None and g.body.stale() for g in self.figs)

    def caves(self):
        """Hohlraeume neu rechnen, wo sich etwas geaendert hat"""
        if self.stale():
            for g in self.figs:
                for i in g.body.stale() if g.body is not None else ():
                    g.body.cave(i)
            self.version += 1

    # ------------------------------------------------------------------ Groesse der ganzen Figur
    @property
    def scale(self):
        return next((g.body.scale for g in self.figs if g.body is not None), 1.0)

    def size(self):
        """Masse des ganzen Objekts in mm bei der jetzigen Groesse"""
        lo = np.min([g.V.min(0) for g in self.figs], 0)
        hi = np.max([g.V.max(0) for g in self.figs], 0)
        return (hi - lo) * self.scale

    def resize(self, z):
        """Ganze Figur vergroessern oder verkleinern (1 = wie im Projekt)"""
        z = float(z)
        if not 0.1 <= z <= 20.0:
            raise SepError('Die Größe muss zwischen 10 und 2000 % liegen.')
        self._do([i for i, g in enumerate(self.figs) if g.body is not None], lambda b: b.resize(z))

    def grow_hint(self):
        """Vorschlaege fuer die Groesse der ganzen Figur, damit um jeden Verbinder 1 mm (geht) oder 2 mm Wand (druckt sicher) bleibt.
        -> [dict(wall, scale (zur Projektgroesse), tight (zu enge Verbindungen), solved (davon geloest), size (mm))], leer: alles gut"""
        J = [j.plug for g in self.figs if g.body is not None for j in g.body.joints if j.main and j.opt['kind'] not in ('none', 'fil')]
        out = []
        for wall, few, need in ((cut.GOOD_WALL, [p for p in J if p.tight], 'need'),
                                (cut.SAFE_WALL, [p for p in J if p.tight or p.wall < cut.SAFE_WALL - 0.01], 'safe')):
            ok = [getattr(p, need) for p in few if getattr(p, need) > 1.0]
            if ok:
                z = round(self.scale * max(ok) * 20 + 0.499) / 20.0
                out.append(dict(wall=wall, scale=z, tight=len(few), solved=len(ok), size=[float(v) for v in self.size() / self.scale * z]))
        if len(out) == 2 and out[1]['scale'] <= out[0]['scale']:
            if out[1]['solved'] >= out[1]['tight']:               # bei dieser Groesse sind es ueberall schon 2 mm
                out[1]['scale'], out[1]['size'] = out[0]['scale'], out[0]['size']
                out.pop(0)
            else:                                                 # 2 mm sind nicht ueberall erreichbar: nur 1 mm versprechen
                out.pop()
        return out

    def too_big(self, z):
        """Teile, die in der Groesse z auf keine Weise mehr auf die Platte passen (laengste Seite) -> Namen"""
        out, B = [], {}
        for u, g, p in self.pieces():
            if g.state != 'small':
                b = g.body
                if p is not None and id(b) not in B:
                    B[id(b)] = bigmesh.boxes(b.V, b.F, b.lab, max(b.pieces) + 1)
                lo, hi = (g.V.min(0), g.V.max(0)) if p is None else B[id(b)][p.id]
                if float((hi - lo).max()) * z > max(self.plate):
                    out.append(self.title(u))
        return out

    def rename(self, uid, name):
        _b, p = self.body(uid)
        self._do(uid // STEP, lambda b: setattr(b.pieces[p], 'name', str(name).strip()[:60]))

    def recolor(self, uid, rgb):
        _b, p = self.body(uid)
        self._do(uid // STEP, lambda b: setattr(b.pieces[p], 'color', tuple(float(v) for v in rgb)))

    def bundle(self, n):
        """Die letzten n Schritte zu einem zusammenfassen (Automatik)"""
        self.undo[-n:] = [[i for m in self.undo[-n:] for i in m]]

    def step(self, back=True):
        a, b = (self.undo, self.redo) if back else (self.redo, self.undo)
        if not a:
            return False
        n = len(self.undo) + (not back)
        many = a.pop()
        for i in many:
            self.figs[i].body.step(back)
        b.append(many)
        self._marks_follow(back, n)
        self.version += 1
        self.choice = None
        return True

    # ------------------------------------------------------------------ Automatik
    def pairs(self, fi):
        """Nachbarglieder einer Figur, die sich zusammen mit einem Verbinder abtrennen lassen: [(Part, [einzelne])]"""
        b = self.figs[fi].body
        if id(b) not in self._pairs:
            self._pairs[id(b)] = seams.pairs(b.skin, b.parts, b.shown)
        return self._pairs[id(b)]

    def auto_list(self, together=None):
        """Alle Vorschlaege fuer die Automatik, die sichersten zuerst: [(Figur, Part)], Zahl der empfohlenen.
        together: Paare (beide Beine) als ein Teil vorschlagen, None = wie eingestellt"""
        out = []
        for i, g in enumerate(self.figs):
            if g.state == 'ready' and i not in self.small_home():
                nl = self._nodes(g)
                home = {id(p): self._home(g, nl, p) for p in g.body.shown}
                later = set()
                if self.together if together is None else together:
                    for c, mine in self.pairs(i):
                        h = self._home(g, nl, c)
                        if any(home[id(p)] is None for p in mine) or h is not None and any(home[id(p)] != h for p in mine):
                            continue                              # eins davon ist schon einzeln ab
                        later |= {id(p) for p in mine}            # einzeln weiter moeglich, aber nicht mehr noetig
                        if h is not None:
                            out.append(((0, c.q), i, c))
                for p in g.body.shown:
                    if home[id(p)] is not None:
                        out.append(((0 if p.sure and id(p) not in later else max(1, p.level), p.q), i, p))
        out.sort(key=lambda t: t[0])
        return [(i, p) for _k, i, p in out], sum(1 for k, _i, _p in out if k[0] == 0)

    @staticmethod
    def _home(g, nl, p):
        """Teil, in dem der Vorschlag liegt - oder None, wenn er dort nichts Neues abtrennt"""
        na = g.body.skin.na
        c = np.bincount(np.maximum(nl[p.m], 0), weights=na[p.m], minlength=g.body.count)
        tot = np.bincount(np.maximum(nl, 0), weights=na, minlength=g.body.count)
        lo = max(0.0012 * g.body.skin.tot, 0.06 * c.sum())        # schmale Reste neben einer vorhandenen Naht sind nichts Neues
        ok = [k for k in np.argsort(-c) if c[k] > lo and c[k] < 0.94 * tot[k]]
        if c.sum() - c[1:][c[1:] >= 0.94 * tot[1:]].sum() < 0.2 * c.sum():      # schon ab: die Naht sitzt nur ein Stueck neben dem Vorschlag
            return None
        return int(ok[0]) if ok else None

    def auto(self, items, opt=None, tick=None):
        """Vorschlaege [(Figur, Part)] nacheinander abtrennen, grosse zuerst -> (Nummern, Fehlertexte)"""
        done, bad = [], []
        items = sorted(items, key=lambda t: -t[1].share)
        if self.farm is not None:
            self.farm.pause = True
        try:
            self._auto(items, opt, tick, done, bad)
        finally:
            if self.farm is not None:
                self.farm.pause = False
        return done, bad

    def _auto(self, items, opt, tick, done, bad):
        up = lambda f: tick is None or tick(f)  # noqa: E731
        new, err, at = [None] * len(items), [None] * len(items), [0] * len(items)
        self._round(items, opt, lambda f: up(0.6 * f), {}, new, err, at)
        plan = {} if self.stop or len(items) > 30 else self._plan(new)
        if plan:                                                  # ein Verbinder passt nicht, weil zwei Naehte zu dicht beieinander liegen
            old, was, k = self._keep(), self._weak(new, err), min(plan)
            while len(self.undo) > at[k] and self.step(True):
                pass
            n2, e2 = new[:k] + [None] * (len(items) - k), err[:k] + [None] * (len(items) - k)
            self._round(items, opt, lambda f: up(0.6 + 0.4 * f), plan, n2, e2, at, k)
            if not self.stop and self._weak(n2, e2) < was:
                new, err = n2, e2
            else:                                                 # hat nichts gebracht: Naht bleibt in der Falte
                self._give(old)
        up(1.0)
        done += [u for u in new if u is not None]
        bad += [e for e in err if e is not None]

    def _keep(self):
        """Stand aller Figuren merken"""
        st = {i: (g.body._state(), list(g.body.undo), list(g.body.redo)) for i, g in enumerate(self.figs) if g.body is not None}
        return st, list(self.undo), list(self.redo)

    def _give(self, keep):
        for i, (s, u, r) in keep[0].items():
            b = self.figs[i].body
            b._restore(s)
            b.undo, b.redo = u, r
        self.undo, self.redo = keep[1:]
        self.version += 1
        self.choice = None

    def _round(self, items, opt, tick, plan, new, err, at, start=0):
        """Ab Platz start alles abtrennen. plan = {Platz: [(Punkte der anderen Naht, Sperrzone)]}; new = Nummern, err = Fehlertexte,
        at = Laenge des Verlaufs vor jedem Schnitt"""
        for k in range(start, len(items)):
            if self.stop:
                break
            fi, p = items[k]
            g = self.figs[fi]
            at[k] = len(self.undo)
            pid = self._home(g, self._nodes(g), p)
            if pid is None:
                continue
            try:
                q = plan.get(k)
                c = Choice(fi, pid, g.body.seam(p, pid, np.concatenate([a for a, _z in q]) if q else None), p)
                c.keep = tuple(b for _a, b in q or ())
                new[k] = self.cut(c, opt)
            except (SepError, ValueError) as ex:
                err[k] = str(ex)
            tick((k + 1 - start) / (len(items) - start))

    WEAK = {'none': 4, 'thin': 2, 'flip': 2, 'small': 1}

    def _weak(self, new, err):
        """Wie viele Teile haben keinen richtigen Verbinder bekommen? Gar keiner zaehlt am meisten"""
        return sum(self.WEAK.get(self.joint(u).note, 0) for u in new if u is not None) + 4 * sum(e is not None for e in err)

    def _plan(self, new):
        """Teile ohne richtigen Verbinder: liegt eine groessere Naht zu dicht daran, soll sie Abstand halten -> {Platz: [(Punkte, Sperrzone)]}"""
        out = {}
        for k, u in enumerate(new):
            j = None if u is None else self.joint(u)
            if j is None or j.note not in self.WEAK:
                continue
            b = self.figs[u // STEP].body
            P = b.V[j.loop]
            t = cKDTree(P)
            for i, v in enumerate(new[:k]):                       # frueher getrennt = groesser
                q = None if v is None or v // STEP != u // STEP else self.joint(v)
                if q is None or q.way is None or t.query(b.V[q.loop])[0].min() * b.scale > bd.APART:
                    continue
                r = min(2.2, 0.6 * float(np.sqrt(np.linalg.norm(cut.area_vector(P)) / np.pi)) * b.scale)
                out.setdefault(i, []).append((P[::max(1, len(P) // 1500)], (P.mean(0), j.plug.d, r, 4.5)))
        return out

    # ------------------------------------------------------------------ Pruefen, Uebernehmen
    def seam_review(self, uid):
        """Zweite Pruefung der fertigen Naht eines Teils (review.joint), einmal gerechnet -> dict oder None"""
        j = self.joint(uid)
        if j is None:
            return None
        key = self._sign(uid)[:3]
        if self._seen.get(uid, (None,))[0] != key:
            self._seen[uid] = key, review.joint(self.figs[uid // STEP].body, uid % STEP)
        return self._seen[uid][1]

    def _sign(self, uid):
        """Woran man erkennt, dass sich an einem geprueften Teil etwas geaendert hat"""
        j = self.joint(uid)
        if j is None:
            return None
        q = j.plug
        return j.id, hash(np.asarray(j.loop).tobytes()), self.figs[uid // STEP].body.scale, q.kind, q.shape, q.tol, q.a, q.depth, *q.c, *q.d, *q.u

    def verify(self, uid=None):
        """Zweite Pruefung nach dem Trennen: Naht (seam_review) und Volumenrechnung (check) -> [dict], dazu trouble = Grund oder None:
        open (nicht geschlossen), fit (passt nicht zusammen), pull (laesst sich nicht herausziehen), scrap (Rest der anderen Seite daran),
        bare (Naht liegt fast nur auf glatter Flaeche)"""
        out = self.check(uid)
        for r in out:
            j = self.joint(r['id'])
            q = r['seam'] = None if j is not None and j.detail else self.seam_review(r['id'])
            t = 'open' if not r['closed'] else 'fit' if not r.get('fits', True) else 'pull' if not r.get('pulls_out', True) else None
            if t is None and q is not None:
                big = sum(a for a, _c in q['scraps'])
                t = 'scrap' if big > SCRAP * (q['length'] / 6.2832) ** 2 else \
                    'bare' if q['on'] < BARE and not j.flat and not self._stands(r['id'], j) and (r['id'] // STEP, j.id) not in self.hand else None
            r['trouble'] = t
            self.proof[r['id']] = self._sign(r['id']), r
        return out

    def _stands(self, uid, j):
        """Schnitt am Sockel: Er wird mit Absicht glatt durch die Beine gelegt"""
        P = self.figs[uid // STEP].body.pieces
        return P[j.a].stand or P[j.b].stand

    def proved(self, uid):
        """Letztes Ergebnis von verify, wenn es noch gilt, sonst None"""
        s, r = self.proof.get(uid, (None, None))
        return r if r is not None and s == self._sign(uid) else None

    def hints(self, uid):
        """Hinweise zum Verbinder eines Teils: [(Schluessel, Wert)]"""
        j = self.joint(uid)
        if j is None or not j.note:
            return []
        return [(j.note, int(round(j.plug.need * self.scale * 100)) if j.plug.need > 1 else 0)]

    def check(self, uid=None):
        """Echte Pruefung mit Volumenrechnung: dicht? passt es zusammen, laesst es sich herausziehen? -> [dict]"""
        from hc import csg
        out, M = [], {}

        def steps(j):
            """So weit wird das Teil zur Probe herausgezogen (mm)"""
            L = j.plug.depth if j.plug.kind != 'none' or j.detail else 2.0
            return [0.0, 0.5 * L, L, L + AFTER]

        def small(b, j, rims):
            """Grosse Netze: nur die Teile an der Verbindung j, mit Strahlen statt Volumenrechnung (rechnet auf allen Kernen und haelt das Fenster
            nicht auf) -> (alle geschlossen?, Stellen zum Berichtigen beim Uebernehmen [(lo, hi)] in mm, Inhalt und was zusammenstoesst je Weg:
            beides je getrennter Stelle)"""
            by = [j.b] if j.detail else partners(b, j.a)
            N = {i: (V * b.scale, F) for i, (V, F) in ((i, b.mesh(i)) for i in [j.a] + by)}
            vol = {i: float(np.einsum('ij,ij->', V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]]))) / 6.0 for i, (V, F) in N.items()}
            if not all(vol[i] > 0 and bigmesh.closed(F) for i, (_V, F) in N.items()):
                return False, [], 0.0, None
            K = j.plug.depth if j.plug.kind != 'none' else 2.0
            ways = steps(j) + [s * K for s in (0.15, 0.3, 0.5, 0.75, 1.0)]
            I = b.isles(j.a) if j.detail else ()                  # getrennte Stellen gehen jede in ihrer Richtung heraus
            S = [(j.plug.d, *N[j.a])] if len(I) < 2 else [(J[0].plug.d, V * b.scale, F) for J, V, F in I]
            v = [bigmesh.slide((V, F), N[j.b], d, ways) for d, V, F in S]
            if rims:                                              # dort faellt die umgestuelpte Wand beim Uebernehmen weg
                v = [(q[0], 0.0 * q[1], []) if J and J[0].id in rims else q for (J, _V, _F), q in zip(I, v)]
            fold = sum(q[1][0] for q in v)
            for p in by if not j.detail else ():
                if p != j.b:                                      # es liegt noch an einem anderen Teil: auch daran muss es vorbei
                    q = bigmesh.slide(N[j.a], N[p], j.plug.d, ways)
                    v[0] = v[0][0] + q[0], v[0][1] + q[1], v[0][2] + q[2]
            hit, at = sum(q[0] + q[1] for q in v), [(d, q[2]) for (d, _V, _F), q in zip(S, v)]
            fix = fold > 0.04 or not j.detail and 0.15 < hit[1:].max() < 1.08 * room(b, j, b.scale)      # Grenzen wie in unfold und ease, mit etwas Luft
            box = [(np.minimum(lo, lo - K * d) - 1.0, np.maximum(hi, hi - K * d) + 1.0) for d, q in at for lo, hi in q]      # Platz am Koerper und am Teil
            ref = [vol[j.a]] if len(S) < 2 else [abs(float(np.einsum('ij,ij->', V[F[:, 0]], np.cross(V[F[:, 1]], V[F[:, 2]])))) / 6.0 for _d, V, F in S]
            return True, box if fix else [], ref, np.array([(q[0] + q[1])[:4] for q in v])

        def mended(b, j, box):
            """Die Stellen box (mm) so berichtigt wie beim Uebernehmen (unfold, ease): Was stoesst dann noch zusammen? -> mm³ je Weg"""
            z, by = b.scale, partners(b, j.a)
            at = {p: [q for q in (tuple(near.around(*b.mesh(k), lo / z, hi / z, 1.0, True)[0] for k in (j.a, p)) for lo, hi in box) if None not in q] for p in by}
            one = types.SimpleNamespace(joints=[k for k in b.joints if k.a == j.a or {k.a, k.b} == {j.a, j.b}], V=b.V, scale=z)
            all_ = dict.fromkeys([j.a] + by, True)
            unfold(types.SimpleNamespace(joints=[j]), all_, z, look=lambda _j: at[j.b])
            for Q in ease(one, all_, z, look=lambda _j, p: at[p]).values():
                at = {p: [(_less(x, Q), y) for x, y in q] for p, q in at.items()}
            return np.array([sum(abs((x.translate(tuple(float(t) for t in j.plug.d * (s / z))) ^ y).volume()) for q in at.values() for x, y in q) for s in steps(j)]) * z ** 3

        def man(b, p):
            if id(b) not in M:
                q = M[id(b)] = {}
                for i in b.pieces if uid is None else {i for j in b.joints if uid % STEP in (j.a, j.b) for i in (j.a, j.b)} | {uid % STEP}:
                    T = self._tidy(next(k for k, g in enumerate(self.figs) if g.body is b), i)[0] * b.scale
                    q[i] = csg.manifold_from_arrays(T, np.zeros(len(T), int))
                unfold(b, q)
                ease(b, q)
            return M[id(b)].get(p)
        for u, g, p in self.pieces():
            if p is None or u % STEP == 0 or uid is not None and u != uid:
                continue
            b = g.body
            j, v = self.joint(u), None
            if j is not None and bigmesh.R is not None and len(b.F) > near.BIG:
                shut, fix, ref, v = small(b, j, self._rims(u // STEP, j.a) if j.detail else ())
                r = dict(id=u, closed=shut)
                self._fix[u] = self._sign(u), fix
            else:
                r = dict(id=u, closed=man(b, p.id) is not None and man(b, j.b if j else 0) is not None)
            if j is not None and r['closed']:
                if v is None:
                    A, B = man(b, j.a), [q for q in (man(b, p) for p in ([j.b] if j.detail else partners(b, j.a))) if q is not None]
                    I = b.isles(j.a) if j.detail else ()          # getrennte Stellen gehen jede in ihrer Richtung heraus
                    S = [(j.plug.d, A)] if len(I) < 2 else [(J[0].plug.d, near.solid(V * b.scale, F)) for J, V, F in I]
                    v, ref = [[sum(abs((a.translate(tuple(float(x) for x in d * s)) ^ q).volume()) for q in B) for s in steps(j)] for d, a in S], [a.volume() for _d, a in S]
                v, ref = np.atleast_2d(v), np.maximum(ref, 1e-6)  # je getrennter Stelle: eine klemmende Scheibe geht unter hundert anderen nicht unter
                few = (np.minimum(bd.FEW[0], bd.FEW[2] / ref), np.minimum(bd.FEW[1], bd.FEW[3] / ref)) if j.detail else (2e-3, 3e-3)
                # kleine Teile: ein Hauch am Rand gibt beim Druck nach
                if v.max() > 0.5 and not j.detail and self._fix.get(u, (None,))[0] == self._sign(u) and self._fix[u][1]:
                    v = mended(b, j, self._fix[u][1])[None]       # das wird beim Uebernehmen noch berichtigt: gleich so messen
                if not j.detail:                                  # grosse Teile: im Mittel hoechstens 0.01 und 0.02 mm auf der ganzen Schnittflaeche
                    ar = sum(np.linalg.norm(cut.area_vector(b.V[q])) for q in j.lines()) * b.scale ** 2
                    few = np.minimum(few[0], 0.01 * ar / ref), np.minimum(few[1], 0.02 * ar / ref)
                r['overlap_mm3'], r['pull_mm3'] = round(float(v[:, 0].sum()), 3), round(float(v[:, 1:].sum(0).max()), 3)
                fits, pulls = v[:, 0] < np.maximum(0.5, few[0] * ref), v[:, 1:].max(1) < np.maximum(0.5, few[1] * ref)
                r['fits'], r['pulls_out'] = bool(fits.all()), bool(pulls.all())
                if len(v) > 1 and not (fits & pulls).all():
                    r['stuck'] = int((~(fits & pulls)).sum())     # so viele der getrennten Stellen klemmen
            out.append(r)
        return out

    # ------------------------------------------------------------------ Fuer den Druck ausrichten
    def _solid(self, u):
        """Teil in echter Groesse mit seinen winzigen Huellen -> (Dreiecke, innen liegend?, Richtung der Verbindungsstelle)"""
        g, z = self.figs[u // STEP], self.scale
        T, hid, ax = g.V[g.F] if g.body is None else None, None, np.zeros(3)
        if g.body is not None:
            f, cap = g.body.tris(u % STEP)
            T = np.concatenate([g.body.V[g.body.F[f]], cap])
            hid = np.arange(len(T)) >= len(f)
            for j in g.body.joints if not g.body.pieces[u % STEP].stand else ():
                if j.a == u % STEP:                               # Flaechenvektor der Schnittflaeche: zeigt aus dem Teil heraus
                    a = sum(cut.area_vector(g.body.V[q]) for q in j.lines())
                    ax += a * (1.0 if np.dot(a, j.plug.d) < 0 else -1.0)
        more = [self.figs[i].V[self.figs[i].F] for i, h in self.small_home().items() if h == u]
        n = len(T)
        T = np.concatenate([T] + more) * z
        h = np.zeros(len(T), bool)
        if hid is not None:
            h[:n] = hid
        return T, h, ax

    def _solids(self):
        """{Schluessel: Funktion -> (Dreiecke, innen, Richtung)} aller Teile und losen Stifte"""
        home, out, k = self.small_home(), {}, 0
        for u, g, _p in self.pieces():
            if u // STEP not in home:
                out[u] = lambda u=u: self._solid(u)
        for g in self.figs:
            for _j, V, F in g.body.pins() if g.body is not None else ():
                k += 1
                out['pin%d' % k] = lambda V=V, F=F: (V[F] * self.scale, np.ones(len(F), bool), None)
        return out

    def find_faces(self):
        """Wo ist das Gesicht? Vorschlag fuer jede Figur, zu der noch nichts festgelegt ist"""
        from . import lay
        for i, g in enumerate(self.figs):
            if g.body is not None and g.state == 'ready' and i not in self.small_home() and self.sure.get(i) != 'user' and self._for.get(i) != tuple(sorted(g.body.pieces)):
                b, sk = g.body, g.body.skin
                w = np.bincount((b.lb[b.F] * b.count + b.lab[:, None]).ravel(), weights=np.repeat(b._areas(), 3), minlength=sk.nn * b.count).reshape(sk.nn, b.count)
                self._for[i] = tuple(sorted(b.pieces))
                mean = lambda X: np.stack([np.bincount(sk.lb, weights=X[:, j] * sk.va, minlength=sk.nn) for j in range(3)], 1)  # noqa: E731
                N, nl = mean(sk.vn), w.argmax(1)
                lab = nl.copy()
                for p in sorted((p for p in b.shown if p.sure), key=lambda p: -p.share):      # empfohlene Teile zaehlen schon als abgetrennt: ohne Fluegel, Schwert und Arme ist der Kopf viel leichter zu finden
                    h = self._home(g, nl, p)
                    if h is not None:
                        lab[p.m & (nl == h)] = lab.max() + 1
                r = lay.find_face(sk.P, N / np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-12), sk.na, [(p.m, p.q, p.length) for p in b.parts], lab,
                                  None if sk.tint is None or sk.hue is None else mean(sk.tint) / np.maximum(sk.na, 1e-12)[:, None])
                self.faces[i], self.sure[i] = ([], False) if r is None else ([r[0]], r[1])
        return self.faces

    def _bears(self, i):
        """Teile der Figur i, die das Gesicht wirklich tragen (Feuer vor dem Maul oder eine Hand davor gehoeren nicht dazu)"""
        from . import lay
        b, L = self.figs[i].body, self.faces.get(i, [])
        key = tuple(sorted(b.pieces)), tuple(tuple(np.round(np.r_[f[0], f[1], f[2], f[3]], 4)) for f in L)
        if self._bear.get(i, (None,))[0] != key:
            t, w = b._areas(), np.zeros(b.count)
            P = b.V[b.F].mean(1)
            n = np.cross(b.V[b.F[:, 1]] - b.V[b.F[:, 0]], b.V[b.F[:, 2]] - b.V[b.F[:, 0]])
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30)
            for f in L:
                m = lay.in_face(P, n, [f])
                v = np.bincount(b.lab[m], weights=t[m], minlength=b.count)
                w = np.maximum(w, v / max(v.max(initial=0.0), 1e-9))
            self._bear[i] = key, set(np.flatnonzero(w >= BEAR).tolist())
        return self._bear[i][1]

    def face_of(self, k):
        """Gesichter fuer ein Teil, in echter Groesse"""
        if isinstance(k, str) or not self.guard or not self.faces.get(k // STEP) or k % STEP not in self._bears(k // STEP):
            return []
        z = self.scale
        return [(np.asarray(c) * z, np.asarray(f), r * z, m, *up) for c, f, r, m, *up in self.faces.get(k // STEP, [])]

    def set_face(self, fi, point, radius=None, direction=None, add=False):
        """Gesicht festlegen: Mitte (Modell-mm, zum Beispiel die Nase), Radius und Blickrichtung (sonst aus der Oberflaeche dort)"""
        b = self.figs[fi].body
        if b is None:
            raise SepError('Diese Figur ist noch nicht bereit.')
        sk, old = b.skin, self.faces.get(fi) or []
        c = np.asarray(point, float)
        r = float(radius) if radius else old[0][2] if old else 0.12 * sk.size
        f = None if direction is None else np.asarray(direction, float)
        if f is None:
            d = ((b.V[:len(sk.lb)] - c) ** 2).sum(1)
            near = d < max((0.45 * r) ** 2, np.partition(d, 20)[20])
            n0 = sk.vn[int(np.argmin(d))]
            near &= sk.vn @ n0 > -0.2
            f = (sk.vn[near] * sk.va[near, None]).sum(0)
        if not np.linalg.norm(f) > 1e-9:
            raise SepError('Die Blickrichtung darf nicht null sein.')
        f = f / np.linalg.norm(f)
        up = [old[0][4]] if old and len(old[0]) > 4 else [np.array([0.0, 0, 1]), np.array([0.0, 1, 0])]      # wo ist oben an der Figur? Sie schaut nie genau dorthin
        new = (c, f, r, -0.2, next((u for u in up + [np.array([0.0, 0, 1]), np.array([0.0, 1, 0])] if abs(f @ u) < 0.8)))
        self.faces[fi] = (old if add else []) + [new]
        self.sure[fi] = 'user'

    def lay(self, tick=None):
        """Fuer jedes Teil gute Lagen zum Drucken suchen (auf allen Kernen; was sich nicht geaendert hat, ist gleich fertig)"""
        import os
        from concurrent.futures import ThreadPoolExecutor, wait
        from . import lay
        self.find_faces()
        now, jobs = {}, {}
        for k, fn in self._solids().items():
            T, h, ax = fn()
            fc = self.face_of(k)
            keep = self._whole(k)
            sig = (keep, len(T), hash(T.astype('f4').tobytes()), None if ax is None else tuple(np.round(ax, 4)), tuple(tuple(np.round(np.concatenate([np.ravel(x) for x in f]), 3)) for f in fc))
            now[k] = sig
            if sig not in self._lays and sig not in jobs:
                jobs[sig] = (T, h, ax, fc), keep
        if jobs:
            with ThreadPoolExecutor(max(2, min(len(jobs), os.cpu_count() or 4))) as ex:
                run = {ex.submit(lay.best, *a, keep=w): s for s, (a, w) in jobs.items()}
                left = set(run)
                while left:
                    done, left = wait(left, 0.03)
                    for f in done:
                        self._lays[run[f]] = f.result()
                    if tick is not None:
                        tick(1 - len(left) / len(run))
        used = set(now.values())                                  # was gerade gebraucht wird, bleibt auch bei sehr vielen Teilen
        for q in [q for q in self._lays if q not in used][:max(len(self._lays) - 200, 0)]:
            del self._lays[q]
        self.laid = now

    def _whole(self, k):
        """Ist das die ganze Figur, aus der hoechstens Details herausgeloest sind?"""
        b = None if isinstance(k, str) else self.figs[k // STEP].body
        J = [] if b is None else [j for j in b.joints if k % STEP in (j.a, j.b)]
        return bool(J) and all(j.detail and j.b == k % STEP for j in J)

    def lay_list(self, k):
        """Gute Lagen eines Teils, die beste zuerst -> (Liste, Nummer der gewaehlten)"""
        sig = self.laid[k]
        L = self._lays[sig][0]
        own = self._own.get(sig)
        return L + ([own] if own else []), self._pick.get(sig, 0)

    def lay_pick(self, k, n):
        L, _n = self.lay_list(k)
        self._pick[self.laid[k]] = int(n) % len(L)

    def lay_dir(self, k, down):
        """Eigene Richtung: diese Seite (an der Figur gesehen) kommt zur Platte"""
        from . import lay
        d = np.asarray(down, float)
        if not np.linalg.norm(d) > 1e-9:
            raise SepError('Die Richtung darf nicht null sein.')
        T, h, ax = self._solids()[k]()
        self._own[self.laid[k]] = lay.one(T, h, self.face_of(k), d, ax)
        self.lay_pick(k, len(self.lay_list(k)[0]) - 1)

    def thin(self, k=None):
        """Wo kann ein Teil in der gewaehlten Lage beim Drucken abbrechen? Duenne Stelle, die lange alles darueber allein traegt
        -> dict(danger, height, thick, up, at, free) oder None; ohne k: {Schluessel: dict} aller Teile, das schlimmste zuerst"""
        from . import lay
        if k is None:
            q = {u: self.thin(u) for u in self.laid if not isinstance(u, str)}
            return dict(sorted(((u, t) for u, t in q.items() if t), key=lambda t: -t[1]['danger']))
        L, n = self.lay_list(k)
        t = L[n].get('thin')
        return t[0] if t and t[0]['danger'] >= lay.WARN else None

    def thin_marks(self):
        """Diese Stellen fuer die Anzeige: {Teil: [(Mitte, Radius)]} in Modell-mm"""
        z = self.scale
        return {u: [(np.asarray(t['at']) / z, max(3.0, 1.5 * t['thick']) / z)] for u, t in self.thin().items()}

    def lay_place(self, at=(0.0, 0.0, 0.0)):
        """Alle Teile ausgerichtet auf der Platte -> {Schluessel: (R, t)}: Punkt in echter Groesse x -> R x + t"""
        from . import lay
        keys, RR, lo, hi = list(self.laid), [], [], []
        for k in keys:
            L, n = self.lay_list(k)
            X = self._lays[self.laid[k]][2]
            R = lay.turn(L[n]['down'])
            R = lay.spin(X @ R.T) @ R
            Y = X @ R.T
            RR.append(R)
            lo.append(Y.min(0))
            hi.append(Y.max(0))
        t = spots(np.array(lo), np.array(hi), self.plate)
        return {k: (R, q + np.asarray(at, float)) for k, R, q in zip(keys, RR, t)}

    def lay_sum(self):
        """Vergleich mit der Haltung an der Figur: dict(volume mm³, seen, hidden, face mm², before, seen_before, face_before, fits)"""
        A = [(self.lay_list(k), self._lays[s][1]) for k, s in self.laid.items() if not isinstance(k, str)]
        P = self.lay_place()
        X = np.concatenate([self._lays[self.laid[k]][2] @ R.T + t for k, (R, t) in P.items()])
        return dict(face=sum(L[n]['hang'] for (L, n), _b in A), face_before=sum(b['hang'] for _l, b in A), hidden=sum(L[n]['hidden'] for (L, n), _b in A), volume=sum(L[n]['volume'] for (L, n), _b in A), seen=sum(L[n]['seen'] for (L, n), _b in A), before=sum(b['volume'] for _a, b in A),
                    seen_before=sum(b['seen'] for _a, b in A), fits=bool((np.ptp(X[:, :2], axis=0) <= np.array(self.plate[:2]) + 0.01).all()))

    def _to_fix(self, i):
        """Was gibt es an der Figur i zu berichtigen (unfold, ease)? Bei grossen Netzen weiss das schon die Pruefung nach dem Trennen
        -> (Teile, look) wie bei unfold; Teile leer: nichts"""
        b = self.figs[i].body
        if len(b.F) <= near.BIG or bigmesh.R is None:
            return {p for j in b.joints for p in (j.a, j.b)}, None
        do, got = {}, {}
        for u in sorted({i * STEP + j.a for j in b.joints}):
            if self._fix.get(u, (None,))[0] != self._sign(u):
                self.check(u)
            if self._fix[u][1]:
                do[u % STEP] = [(lo / b.scale, hi / b.scale) for lo, hi in self._fix[u][1]]

        def look(j, by=None):
            by = j.b if by is None else by
            if (j.a, by) not in got:
                q = [tuple(near.around(*b.mesh(p), lo, hi, 1.0, True)[0] for p in (j.a, by)) for lo, hi in do.get(j.a, ())]
                got[j.a, by] = [x for x in q if None not in x]
            return got[j.a, by]
        return {p for j in b.joints if j.a in do for p in (j.a, j.b)}, look

    def _rims(self, i, a=None):
        """Sitzt ein Detail auf einem schmaleren Stiel (ein Zahnrad auf seiner Achse), reicht seine Tasche ringsum ein Stueck in die Luft; dort haette der
        Koerper eine duenne Wand mit der Innenseite nach aussen -> Nummern der Verbindungen dieser Stellen (Figur i, nur Teil a)"""
        b, out = self.figs[i].body, set()
        for p in sorted({j.a for j in b.joints if j.detail}) if a is None else [a]:
            k = self._sign(i * STEP + p)
            if self._rim.get((i, p), (None,))[0] != k:
                L = []
                for J, V, F in b.isles(p, 'body'):
                    B = b.mesh(J[0].b)
                    q = bigmesh.slide((V * b.scale, F), (B[0] * b.scale, B[1]), J[0].plug.d, [0.0])
                    if q is not None and q[1][0] > 0.02:
                        L += [j.id for j in J]
                self._rim[i, p] = k, L
            out.update(self._rim[i, p][1])
        return out

    def _tidy(self, i, pid, colors=False):
        """Teil pid der Figur i zum Uebernehmen -> (Dreiecke, Farben oder None). Taschen, die in die Luft ragen: erst zulassen, dann das Detail abziehen"""
        from hc import csg
        g = self.figs[i]
        b, rims = g.body, self._rims(i)
        rims = {j.id for j in b.joints if j.id in rims and j.b == pid} - b.seen(pid)
        for fill in (rims, ()) if rims else ((),):
            f, cap = b.tris(pid, fill)
            A, cols = np.concatenate([b.V[b.F[f]], cap]), None
            if colors and self.cols is not None and g.src is not None:
                cols = [self.cols[k] or self.color for k in g.src[b.src[f]]] + [self.color] * len(cap)
            Q = [csg.manifold_from_arrays(V[F], np.zeros(len(F), int)) for a in {j.a for j in b.joints if j.id in fill} for J, V, F in b.isles(a, 'body') if J[0].id in fill]
            q = self._carve(A, cols, Q) if Q and None not in Q else None if Q else (A, cols)
            if q is not None:
                return q

    def _carve(self, T, cols, Q, most=None, bit=1e-3):
        """Die Koerper Q vom Netz T abziehen (near.carve) -> (Dreiecke, Farben) oder None"""
        q = near.carve(T, Q, self.scale, most, bit)
        if q is None:
            return None
        keep, new = q
        if cols is not None:                                      # neue Dreiecke: Farbe vom naechsten, das dafuer wegfiel
            lost = np.setdiff1d(np.arange(len(T)), keep)
            n = cKDTree(T[lost].mean(1)).query(new.mean(1))[1] if len(lost) and len(new) else ()
            cols = [cols[k] for k in keep] + [cols[lost[k]] for k in n] + ([self.color] * len(new) if not len(lost) else [])
        return np.concatenate([T[keep], new]), cols

    def _mend(self, body, R, look):
        """Grosse Netze berichtigen (unfold, ease), ohne sie ganz an die Volumenrechnung zu geben; R = {Teil: Zeile von result} -> geschafft?"""
        z, A = self.scale, {p: (r[2], r[3]) for p, r in R.items()}
        for fn, bit in ((unfold, 1e-3), (ease, 0.05)):
            for p, Q in fn(body, dict.fromkeys(A, True), z, look=look).items():
                A[p] = self._carve(*A[p], Q, None if fn is unfold else sum(room(body, j, z) for j in body.joints if j.a == p), bit)
                if A[p] is None:
                    return False
        for p, r in R.items():
            r[2], r[3] = A[p]
        return True

    def result(self, spread=False, keep_colors=False, plate=(256, 256), laid=None):
        """Fertige Teile: [(Name, Farbe hex, Dreiecke (n, 3, 3), Farben je Dreieck oder None)]. laid: Lagen aus lay_place"""
        from hc import csg
        from hc.i18n import T
        self.caves()
        out = []
        for u, g, p in self.pieces():
            if p is None or g.body is None:
                src = g.src
                cols = [self.cols[i] or self.color for i in src] if self.cols is not None and src is not None else None
                out.append([None if u // STEP in self.small_home() else self.title(u), self.color, g.V[g.F], cols, u])
                continue
            A, cols = self._tidy(u // STEP, p.id, keep_colors)
            col = hexc(p.color) if p.color is not None and not keep_colors else self.color
            out.append([None if u // STEP in self.small_home() else self.title(u), col, A, cols, u])
        k = 0
        for g in self.figs:
            if g.body is not None:
                for _j, V, F in g.body.pins():
                    k += 1
                    out.append([T('Stift %d') % k, self.color, V[F], None, 'pin%d' % k])
        for i, g in enumerate(self.figs):                           # umgestuelpte Taschen aufloesen
            who, look = self._to_fix(i) if g.body is not None else ((), None)
            if who:
                R = {r[4] % STEP: r for r in out if not isinstance(r[4], str) and r[4] // STEP == i and r[4] % STEP in who}
                if look is not None and self._mend(g.body, R, look):
                    continue
                C = {p: sorted({c for c in r[3]}) if r[3] is not None else None for p, r in R.items()}
                M = {p: csg.manifold_from_arrays(r[2], np.zeros(len(r[2]), int) if C[p] is None else np.searchsorted(C[p], r[3])) for p, r in R.items()}
                for p in sorted(set(unfold(g.body, M, self.scale)) | set(ease(g.body, M, self.scale))):
                    A, c = csg.manifold_to_arrays(M[p])
                    R[p][2], R[p][3] = np.asarray(A, float), None if C[p] is None else [C[p][int(k)] for k in c]
        z = self.scale
        if laid is not None:
            for r in out:
                R, t = laid[self.small_home()[r[4] // STEP] if r[0] is None else r[4]]
                r[2] = r[2] * z @ R.T + t
        elif z != 1.0:                                              # um die Mitte des Bodens groesser: die Figur bleibt stehen, wo sie war
            c = (np.min([g.V.min(0) for g in self.figs], 0) + np.max([g.V.max(0) for g in self.figs], 0)) / 2
            c[2] = min(g.V[:, 2].min() for g in self.figs)
            for r in out:
                r[2] = (r[2] - c) * z + c
        small = [r for r in out if r[0] is None]                  # winzige Huellen (Augen, Knoepfe) bleiben beim Koerper
        out = [r for r in out if r[0] is not None]
        for r in small:
            i = next(k for k, q in enumerate(out) if q[4] == self.small_home()[r[4] // STEP])
            if out[i][3] is not None or r[3] is not None:
                out[i][3] = (out[i][3] or [out[i][1]] * len(out[i][2])) + (r[3] or [r[1]] * len(r[2]))
            out[i][2] = np.concatenate([out[i][2], r[2]])
        if spread and laid is None:
            layout(out, plate)
        self.shields = [[] for _r in out]                         # je Teil die Gesichter an ihrem neuen Platz: dort sperrt die 3MF-Datei Stuetzen
        if laid is not None:
            from . import lay
            for r, q in zip(out, self.shields):
                R, t = laid[r[4]]
                for c, f, rad, m, *up in self.face_of(r[4]):
                    z = (R @ c + t, R @ f, float(rad), float(m), *(R @ u for u in up))
                    n = np.cross(r[2][:, 1] - r[2][:, 0], r[2][:, 2] - r[2][:, 0])
                    if lay.in_face(r[2].mean(1), n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-30), [z]).any():
                        q.append(z)
        return [tuple(r[:4]) for r in out]


def hexc(c):
    return '#%02x%02x%02x' % tuple(int(round(255 * min(1.0, max(0.0, v)))) for v in c)


def rgb(h):
    h = str(h).lstrip('#')
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def pack(S, plate, gap=4.0):
    """Rechtecke S (n, 2) dicht nebeneinander legen, moeglichst innerhalb der Platte -> linke untere Ecken (n, 2)"""
    S, best = np.asarray(S, float), None
    P = np.maximum(np.asarray(plate, float)[:2], 1.0)
    for key in (S.prod(1), S[:, 1], S[:, 0], S.max(1)):           # grosse zuerst, in vier Reihenfolgen
        at, done = np.zeros_like(S), []
        for i in np.argsort(-key, kind='stable'):
            q = np.zeros((1, 2))
            if done:
                a, b = at[done], at[done] + S[done] + gap
                q = np.array([(x, y) for x in np.unique(np.r_[0.0, b[:, 0]]) for y in np.unique(np.r_[0.0, b[:, 1]])])
                hit = (q[:, None, 0] < b[:, 0] - 1e-6) & (q[:, None, 0] + S[i, 0] + gap > a[:, 0] + 1e-6) & \
                      (q[:, None, 1] < b[:, 1] - 1e-6) & (q[:, None, 1] + S[i, 1] + gap > a[:, 1] + 1e-6)
                q = q[~hit.any(1)]
                top = np.maximum(q + S[i], (at[done] + S[done]).max(0)) / P
                q = q[np.lexsort((q.sum(1), top.sum(1).round(6), np.maximum(top.max(1), 1.0).round(6)))[:1]]
            at[i] = q[0]
            done.append(i)
        full = ((at + S).max(0) / P).max()
        if best is None or full < best[0] - 1e-6:
            best = full, at
    return best[1]


def layout(rows, plate, gap=4.0):
    """Teile nebeneinander auf die Druckplatte stellen: dicht gepackt, das Ganze mittig (die Mitte der Platte ist der Nullpunkt)"""
    lo = np.array([r[2].reshape(-1, 3).min(0) for r in rows])
    hi = np.array([r[2].reshape(-1, 3).max(0) for r in rows])
    for r, t in zip(rows, spots(lo, hi, plate, gap)):
        r[2] = r[2] + t


def spots(lo, hi, plate, gap=4.0):
    """Kaesten lo..hi auf die Platte stellen -> Verschiebung je Kasten; der erste (Koerper) kommt nach hinten"""
    S = (hi - lo)[:, :2]
    at = pack(S, plate, gap)
    all_ = (at + S).max(0)
    if at[0, 1] + S[0, 1] / 2 < all_[1] / 2:                      # der Koerper nach hinten: von vorn sind dann alle Teile zu sehen
        at[:, 1] = all_[1] - at[:, 1] - S[:, 1]
    at -= all_ / 2
    return np.c_[at - lo[:, :2], -lo[:, 2]]
