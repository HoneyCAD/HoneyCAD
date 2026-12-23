# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Spiegeln (wie in Tinkercad): Taste M / Knopf schaltet den Spiegel-Modus ein. Am gewaehlten Objekt erscheinen nur noch drei
Doppelpfeile (X, Y, Z); ein Klick auf einen Pfeil spiegelt das Objekt an seiner Mitte entlang dieser Achse. Beim Ueberfahren eines
Pfeils zeigt eine gelbe, durchsichtige Vorschau, wo das Objekt nach dem Klick steht. Als Mixin fuer die App (self.mirror = None | dict)."""
import math

from . import scene as sc

HALF = 24.0              # halbe Pfeillaenge in Pixeln
OUT = 36.0               # Abstand der Pfeilmitte vom Objekt in Pixeln
AXC = ('#e0584f', '#2fb35a', '#3b82f0')


class MirrorMixin:
    def _mirror_init(self):
        self.mirror = None
        self._mirror_arrows = []

    def _mirror_busy(self):
        return bool(self.selr or self.align or self.bend or self.place)

    def cmd_mirror_toggle(self):
        if self.mirror is not None:
            self._mirror_off()
            return
        if not self.sel:
            self.nein('Spiegeln: erst ein Objekt auswählen')
            return
        self.mirror = dict(hover=None)
        self.b_mirror.set_active(True)
        self.hint('Spiegeln AN: Pfeil anklicken = Objekt an dieser Achse spiegeln (gelbe Vorschau beim Überfahren). M / Esc = aus')
        self.request_redraw()

    def _mirror_off(self):
        if self.mirror is not None:
            self.mirror = None
            self._mirror_arrows = []
            self._set_ghosts([])
            self.b_mirror.set_active(False)
            self.canvas.configure(cursor='arrow')
            self.hint('Spiegeln ausgeschaltet')
            self.request_redraw()

    # ---- Pfeile
    def _mirror_geom(self):
        """[(Achse, (x0, y0, x1, y1))] - Bildschirmstrecken der drei Pfeile."""
        objs = [o for o in self.sel if not o.hidden]
        if not objs:
            return []
        cam = self.cam
        mn, mx = self._sel_aabb()
        cx, cy, cz = [(mn[i] + mx[i]) / 2.0 for i in range(3)]
        eye = cam.eye
        fy = mn[1] if eye[1] < cy else mx[1]                         # dem Betrachter zugewandte Seite
        pa, pb = cam.project((mn[0], cy, mn[2])), cam.project((mx[0], cy, mn[2]))
        if pa and pb:
            fx = mx[0] if pb[0] >= pa[0] else mn[0]                   # Seite, die auf dem Bildschirm rechts liegt
        else:
            fx = mx[0]
        pc = cam.project((cx, cy, cz))
        if not pc:
            return []
        anchors = ((cx, fy, mn[2]), (fx, cy, mn[2]), (fx, fy, cz))
        out = []
        for ax, a in enumerate(anchors):
            pa_ = cam.project(a)
            if not pa_:
                continue
            ox, oy = pa_[0] - pc[0], pa_[1] - pc[1]
            L = math.hypot(ox, oy) or 1.0
            ox, oy = ox / L, oy / L
            off = OUT + (14.0 if ax == 2 else 0.0)
            m = (pa_[0] + ox * off, pa_[1] + oy * off)                 # Pfeilmitte: vom Objekt weg
            e = [a[0], a[1], a[2]]
            e[ax] += 5.0
            pe = cam.project(tuple(e))
            dx, dy = (pe[0] - pa_[0], pe[1] - pa_[1]) if pe else (1.0, 0.0)
            dl = math.hypot(dx, dy)
            if dl < 1e-6:
                dx, dy, dl = 1.0, 0.0, 1.0
            dx, dy = dx / dl, dy / dl
            out.append((ax, (m[0] - dx * HALF, m[1] - dy * HALF, m[0] + dx * HALF, m[1] + dy * HALF)))
        return out

    @staticmethod
    def _seg_dist(x, y, s):
        x0, y0, x1, y1 = s
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        t = 0.0 if L2 < 1e-9 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / L2))
        return math.hypot(x - (x0 + dx * t), y - (y0 + dy * t))

    def _mirror_find(self, x, y):
        best, bd = None, 12.0
        for ax, s in self._mirror_geom():
            d = self._seg_dist(x, y, s)
            if d < bd:
                best, bd = ax, d
        return best

    # ---- Maus
    def _mirror_hover(self, e):
        m = self.mirror
        h = self._mirror_find(e.x, e.y)
        if h != m['hover']:
            m['hover'] = h
            self._set_ghosts(self._mirror_ghosts(h) if h is not None else [])
            self.request_redraw()
        self.canvas.configure(cursor='hand2' if h is not None else 'arrow')

    def _mirror_press(self, e):
        h = self._mirror_find(e.x, e.y)
        if h is None:
            return False
        self.cmd_mirror(h)
        self.mirror['hover'] = h
        self._set_ghosts(self._mirror_ghosts(h))
        self.hint('Gespiegelt an %s (Strg+Z = rückgängig)' % 'XYZ'[h])
        return True

    def _mirror_ghosts(self, axis):
        c = self._sel_center()
        n = tuple(1.0 if i == axis else 0.0 for i in range(3))
        gh = []
        for o in self.sel:
            if o.hidden:
                continue
            g = o.clone(new_id=False)
            sc.reflect_obj(g, n, c)
            g.id = -10 - len(gh)
            g.hole, g.ghost, g.hidden, g.locked = True, True, False, False
            g.touch()
            gh.append(g)
        return gh

    # ---- Zeichnen
    def _draw_mirror(self):
        c = self.canvas
        arrows = self._mirror_geom()
        self._mirror_arrows = arrows
        hov = self.mirror['hover']
        for ax, s in arrows:
            on = ax == hov
            c.create_line(s, fill='#e03030' if on else '#2b2b2b', width=4 if on else 3, arrow='both',
                          arrowshape=(13, 15, 5), capstyle='round')
