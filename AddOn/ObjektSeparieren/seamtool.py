# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Werkzeug „Naht“: Punkte setzen, die Linie rastet dazwischen in Falten und auf Farbgrenzen ein (path.py). Klick auf den ersten Punkt,
Doppelklick oder Eingabetaste schliesst sie. Punkte lassen sich danach ziehen, Umschalt + Klick nimmt einen weg, ein Klick auf die Linie
setzt einen dazu. Das Modell darf zwischendurch gedreht werden."""
import numpy as np

from . import path as pt
from . import session as ss
from .body import SepError

GRAB = 11                     # so nah (Bildpunkte) gilt ein Punkt als getroffen
SHIFT = 0x1


def far(pgl, cam, s, fi, p):
    """Gegenpunkt auf der Rueckseite, durch die Mitte der gezeichneten Linie gesehen"""
    uid = fi * ss.STEP + p.pid
    X = p.middle()
    W = pgl.to_world(X[None], uid)[0]
    d = np.asarray(cam.f, float) if cam.ortho else W - np.asarray(cam.eye, float)
    d = d / max(np.linalg.norm(d), 1e-12)
    a, b = pgl.to_model((W - d * 3.0 * p.b.skin.size * s.scale)[None], uid)[0], pgl.to_model(W[None], uid)[0]
    return pt.behind(p.b, p.pid, a, b - a, b)


class SeamTool:
    def _init_seam(self):
        self.path = None                                          # (Figur, Path)
        self._ahead = None                                        # Weg zur Maus
        self._pull = None                                         # Nummer des Punkts, der gezogen wird
        self._moved = False

    def drop_path(self):
        self.path = self._ahead = self._pull = None

    # ------------------------------------------------------------------ Bild
    def _seam_xy(self, X, N):
        """Punkte im Modell -> (Bildpunkte, zur Kamera gewandt?)"""
        fi, p = self.path
        uid = fi * ss.STEP + p.pid
        W, Q = self.pgl.to_world(np.asarray(X, float), uid), self.pgl.to_world(np.asarray(X, float) + np.asarray(N, float), uid)
        cam = self.view.cam
        xy, _z = self.pgl.project(cam, W)
        d = np.asarray(cam.f, float) if cam.ortho else W - np.asarray(cam.eye, float)
        return xy, ((Q - W) * d).sum(1) < 0

    def _seam_over(self, c):
        """Linie und Punkte ueber die Ansicht zeichnen, hinten gestrichelt"""
        if self.path is None:
            return
        p = self.path[1]
        sk = p.b.skin
        L = p.lines()
        if self._ahead is not None and p.back is None and self._stroke is None:
            w = np.asarray(self._ahead)
            L.append(pt.smooth(sk.P[w]) + (sk.nq[w],))
        for i, (X, N) in enumerate(L):
            if len(X) < 2:
                continue
            xy, on = self._seam_xy(X, N)
            on = on[:-1] | on[1:]
            k = np.flatnonzero(np.r_[True, on[1:] != on[:-1]])
            for a, b in zip(k, np.r_[k[1:], len(on)]):
                q = [float(v) for v in xy[a:b + 1].ravel()]
                if on[a]:
                    c.create_line(*q, fill='#101010', width=5)
                    c.create_line(*q, fill='#ffd21f' if i < len(p.legs) or p.back is not None else '#ffffff', width=3)
                else:
                    c.create_line(*q, fill='#ffd21f', width=1, dash=(4, 4))
        if p.pts:
            xy, on = self._seam_xy(sk.P[p.pts], sk.nq[p.pts])
            for i, ((x, y), o) in enumerate(zip(xy, on)):
                r = 6 if i == 0 and p.back is None else 5
                c.create_oval(x - r, y - r, x + r, y + r, fill='#ffffff' if o else '', outline='#101010' if o else '#ffd21f', width=2)

    # ------------------------------------------------------------------ Maus
    def _seam_point(self, x, y):
        """Nummer des Punkts unter der Maus oder None"""
        if self.path is None or not self.path[1].pts:
            return None
        p = self.path[1]
        xy, on = self._seam_xy(p.b.skin.P[p.pts], p.b.skin.nq[p.pts])
        d = np.hypot(xy[:, 0] - x, xy[:, 1] - y) + np.where(on, 0, 1e6)
        i = int(np.argmin(d))
        return i if d[i] < GRAB else None

    def _seam_line(self, x, y):
        """Nummer des Linienstuecks unter der Maus oder None"""
        best = None
        for i, (X, N) in enumerate(self.path[1].lines()):
            xy, on = self._seam_xy(X, N)
            d = float((np.hypot(xy[:, 0] - x, xy[:, 1] - y) + np.where(on, 0, 1e6)).min())
            if d < GRAB and (best is None or d < best[0]):
                best = d, i
        return None if best is None else best[1]

    def _seam_node(self, h, fi, pid):
        """Knoten unter der Maus; liegt gleich daneben eine Falte, dann dort"""
        b = self.s.figs[fi].body
        n = int(b.lb[b.F[h.tri][0]])
        if not self.st['snap_seam']:
            return n
        cam = self.view.cam
        W = np.asarray(h.pos if getattr(h, 'pos', None) is not None else self.pgl.to_world(b.skin.P[[n]], h.uid)[0], float)
        z = float((W - np.asarray(cam.eye, float)) @ np.asarray(cam.f, float))
        r = 7.0 / (cam.ok if cam.ortho else cam.k / max(z, 1e-6)) / self.s.scale      # 7 Bildpunkte
        return pt.near_fold(b, n, min(r, 0.02 * b.skin.size), self.s._nodes(self.s.figs[fi]) == pid)

    def _seam_press(self, e, h, fi, pid):
        i = self._seam_point(e.x, e.y)
        if i is not None:
            p = self.path[1]
            if e.state & SHIFT:
                self._seam_do(lambda: p.remove(i))
            elif i == 0 and p.back is None and len(p.pts) > 2:
                self.close_path(True)
            else:
                self._pull, self._moved, self._stroke = i, False, 'seam'
            return
        if h is None or h.tri < 0:
            return
        if self.path is not None and self.path[1].back is not None:
            k = self._seam_line(e.x, e.y)
            if k is None:
                self.say('Die Naht ist geschlossen: Punkte ziehen, auf die Linie klicken für einen neuen Punkt, „Trennen“ oder Esc für eine neue Naht.')
                return
            p = self.path[1]
            w = np.asarray((p.legs + [p.back])[k])                 # der neue Punkt liegt genau auf der Linie, erst Ziehen aendert sie
            xy, on = self._seam_xy(p.b.skin.P[w], p.b.skin.nq[w])
            n = int(w[np.argmin(np.hypot(xy[:, 0] - e.x, xy[:, 1] - e.y) + np.where(on, 0, 1e6))])
            if n not in p.pts:
                self._seam_do(lambda: self.path[1].insert(k, n))
                self._pull, self._moved, self._stroke = self.path[1].pts.index(n), False, 'seam'
            return
        n = self._seam_node(h, fi, pid)
        try:
            if self.path is None:
                self.s.choice = None
                self.path = fi, pt.Path(self.s.figs[fi].body, pid, self.s._nodes(self.s.figs[fi]), bool(self.st['snap_seam']))
            elif self.path[0] != fi or self.path[1].pid != pid:
                raise SepError('Bitte auf demselben Teil bleiben.')
            self.path[1].add(n)
        except SepError as ex:
            self.say(str(ex))
            return
        self._ahead = None
        k = len(self.path[1].pts)
        self.say('Weiter klicken: Die Linie rastet in Falten und auf Farbgrenzen ein.' if k < 2 else
                 'Doppelklick oder Eingabetaste schließt die Naht, hinten herum von selbst. Die Rücktaste nimmt den letzten Punkt weg.')
        self._show()

    def _seam_hover(self, e):
        """Vorschau des naechsten Stuecks"""
        if self.path is None or self.path[1].back is not None:
            return
        h, fi, pid = self._at(e.x, e.y)
        w = None
        if h is not None and h.tri >= 0 and fi == self.path[0] and pid == self.path[1].pid:
            w = self.path[1].preview(self._seam_node(h, fi, pid))
        if w != self._ahead:
            self._ahead = w
            self.redraw()

    def _seam_drag(self, e):
        if self._pull is None:
            return
        h, fi, pid = self._at(e.x, e.y)
        p = self.path[1]
        if h is None or h.tri < 0 or fi != self.path[0] or pid != p.pid:
            return
        n = self._seam_node(h, fi, pid)
        if n == p.pts[self._pull] or n in p.pts:
            return
        self._moved = True
        try:
            p.drag(self._pull, n)
        except SepError:
            return
        self.redraw()

    def _seam_release(self):
        i, self._pull = self._pull, None
        if i is not None and self._moved:
            self._seam_do(lambda: None)

    def _seam_do(self, fn):
        """Punkte aendern; war die Naht geschlossen, danach die Auswahl neu rechnen"""
        p = self.path[1]
        was = p.back is not None or p.shut
        try:
            fn()
        except SepError as ex:
            self.say(str(ex))
        if not p.pts:
            self.path = None
        self._ahead = None
        if was and self.path is not None:
            self.close_path(p.ring)
        else:
            self._show()

    # ------------------------------------------------------------------ Schliessen
    def close_path(self, ring=False):
        """Naht schliessen und das Stueck auswaehlen. ring: auf den ersten Punkt geklickt - die Punkte liegen schon ringsum"""
        if self.path is None or self._busy:
            return None
        fi, p = self.path
        try:
            c = self._wait(lambda: self.s.pick_path(fi, p, ring, self._far))
            self.cand = None
            self._tell(c)
        except SepError as ex:
            self.s.choice = c = None
            p.open()
            self.say(str(ex))
        self._show()
        return c

    def _far(self):
        return far(self.pgl, self.view.cam, self.s, *self.path)

    def path_back(self):
        """Letzten Punkt wegnehmen"""
        if self.path is None:
            return False
        p = self.path[1]
        p.shut = False
        p.open()
        self.s.choice = None
        p.remove()
        if not p.pts:
            self.path = None
        self._ahead = None
        self._show()
        return True

    def _snap_seam(self, on):
        """Einrasten ein oder aus: gilt auch fuer die gezeichnete Naht"""
        self.st['snap_seam'] = bool(on)
        if self.path is not None:
            p = self.path[1]
            p.magnet(bool(on))
            self._seam_do(p.redo)
