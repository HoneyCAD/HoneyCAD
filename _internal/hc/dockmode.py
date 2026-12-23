# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Andocken (Taste S / Knopf): die gewaehlten Objekte an ein anderes Objekt heften. In der Mitte der Auswahl erscheint ein
Magnet-Punkt:
  * Punkt ziehen = Magnet: die Auswahl legt sich auf die Flaeche unter dem Zeiger, dreht ihre Kanten parallel zu denen der Flaeche
    und rastet passgenau ein - Kante buendig, Mitte auf Mitte, Ecke auf Ecke (orange Hilfslinien zeigen, woran).
  * Objekt selbst ziehen = frei: die Auswahl legt sich auf die Flaeche unter dem Zeiger, genau dort, ohne Magnet (wie Tinkercads
    "Cruise" und layerlings Taste C).
  * Shift gedrueckt halten = versenken (in Andock-Richtung): die Oberseite liegt in der Flaeche, der Koerper steckt im Ziel (wie
    layerling); der Punkt bekommt dann einen gelben Ring.
Loslassen setzt ab (ein Schritt Rueckgaengig); der Modus bleibt, bis S, Esc oder ein Klick ins Leere ihn beendet.
Rechnung: hc/dock.py. Als Mixin fuer die App (self.dock = None | dict)."""
import math
import time

import numpy as np

from . import dock
from .geom import euler_from_matrix
from .render import ray_plane_z

PT_R = 12               # Radius des Magnet-Punkts (Bildpunkte)
GUIDE = '#ff8a4c'       # Hilfslinien des Magneten
FACE_COL = '#2f7de0'    # Rand der Zielflaeche
THR_MAX = 25.0          # (mm) groesste Fangweite des Magneten
PANEL_DT = 0.06         # (s) Eigenschaften-Feld beim Ziehen hoechstens so oft auffrischen

_KIND_TXT = {'rand/rand': 'bündig', 'mitte/mitte': 'mittig', 'mitte/rand': 'Mitte auf Kante', 'rand/mitte': 'Kante auf Mitte',
             'rand/ecke': 'Kante an Ecke', 'mitte/ecke': 'Mitte an Ecke', 'raster': 'Raster'}


class DockMixin:
    def _dock_init(self):
        self.dock = None
        for ks in ('Shift_L', 'Shift_R'):          # Shift allein (ohne Mausbewegung) schaltet das Versenken sofort um
            self.bind_all('<KeyPress-%s>' % ks, lambda e: self._dock_shift(True), add='+')
            self.bind_all('<KeyRelease-%s>' % ks, lambda e: self._dock_shift(False), add='+')

    def _dock_shift(self, on):
        if self.dock is None or bool(self.dock.get('shift')) == bool(on):
            return
        self.dock['shift'] = bool(on)
        d = self.drag
        if d and d.get('mode') == 'dock' and d.get('pushed') and d.get('last'):
            self._dock_apply(d['last'][0], d['last'][1], bool(on))           # gleiche Stelle, jetzt (nicht) versenkt
        else:
            self.request_redraw()

    # ---- ein / aus
    def cmd_dock_toggle(self):
        if self.dock is not None:
            self._dock_off()
            return
        if not self.sel:
            self.nein('Andocken: erst ein Objekt auswählen, dann S drücken')
            return
        if any(o.locked for o in self.sel):
            self.nein('Andocken: ein gewähltes Objekt ist gesperrt (Strg+L zum Entsperren)')
            return
        for on, off in ((self.mirror is not None, self._mirror_off), (bool(self.align), self._align_exit),
                        (bool(self.selr), self._selr_exit), (bool(self.bend), self._bend_off)):
            if on:
                off()
        self.dock = dict(hover=False)
        try:
            self.b_dock.set_active(True)
        except Exception:  # noqa
            pass
        self.hint('Andocken AN: Magnet-Punkt ziehen = passgenau an Ecken, Kanten und Mitten · Objekt ziehen = frei anheften · '
                  'S / Esc = aus')
        self.request_redraw()

    def _dock_off(self):
        if self.dock is None:
            return
        d = self.drag
        if d and d.get('mode') == 'dock':                 # Esc mitten im Ziehen: alles zurueck an den Ausgangsort
            if d.get('pushed'):
                for q, (pos0, R0, _c, _e) in zip(d['objs'], d['frames']):
                    q.pos = [float(v) for v in pos0]
                    q.rot = list(euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R0)))
                    q.touch()
                if self.undo_stack:
                    self.undo_stack.pop()
                self._sync_panel()
            self.drag = None
        self.dock = None
        try:
            self.b_dock.set_active(False)
        except Exception:  # noqa
            pass
        self.canvas.configure(cursor='arrow')
        self.hint('Andocken ausgeschaltet')
        self.request_redraw()

    # ---- Geometrie
    def _dock_movers(self):
        return [o for o in self.sel if not o.locked and not o.hidden]

    def _dock_frame(self, q):
        """(pos, R, Mitte der Huelle lokal, Ausdehnung) - der Rahmen, mit dem gesetzt wird."""
        c_loc, ext = self._hull_frame(q)
        return (np.asarray(q.pos, dtype=np.float64), np.asarray(q.rot_mat(), dtype=np.float64),
                np.asarray(c_loc, dtype=np.float64), np.asarray(ext, dtype=np.float64))

    def _dock_center(self):
        """Mitte der Auswahl (Welt) - dort sitzt der Magnet-Punkt."""
        ms = self._dock_movers()
        if not ms:
            return None
        C = np.concatenate([dock.frame_corners(*self._dock_frame(q)) for q in ms])
        return 0.5 * (C.min(0) + C.max(0))

    def _dock_point(self):
        d = self.drag
        if d and d.get('mode') == 'dock' and d.get('info') is not None and d.get('magnet'):
            p = d['info']['foot']                          # beim Ziehen sitzt der Punkt am Fuss, wo die Auswahl andockt
        else:
            p = self._dock_center()
        if p is None:
            return None
        pr = self.cam.project(tuple(float(v) for v in p))
        return (pr[0], pr[1]) if pr else None

    # ---- Zeichnen
    def _draw_dock(self):
        c, cam = self.canvas, self.cam
        d = self.drag
        info = d.get('info') if (d and d.get('mode') == 'dock') else None
        if info is not None and info.get('face') is not None:
            for a, b in info['face']['seg']:                # Rand der Zielflaeche
                sg = cam.segment(tuple(a), tuple(b))
                if sg:
                    c.create_line(sg, fill=FACE_COL, width=2, tags='dock')
        if info is not None and info['magnet']:
            u, v, foot = info['u'], info['v'], info['foot']
            fu, fv = float(foot @ u), float(foot @ v)
            bu = info.get('bu') or (fu + info['ext_u'][0], fu + info['ext_u'][1])
            bv = info.get('bv') or (fv + info['ext_v'][0], fv + info['ext_v'][1])
            lu = (min(bu[0], fu + info['ext_u'][0]) - 3.0, max(bu[1], fu + info['ext_u'][1]) + 3.0)
            lv = (min(bv[0], fv + info['ext_v'][0]) - 3.0, max(bv[1], fv + info['ext_v'][1]) + 3.0)
            pts = {}
            for key, ax, other, rng in (('snap_u', u, v, lv), ('snap_v', v, u, lu)):
                sn = info.get(key)
                if not sn:
                    continue
                val = sn[0] if sn[0] is not None else (float(foot @ ax) + (info['ext_u'][0] if key == 'snap_u' else info['ext_v'][0]))
                pts[key] = val
                o_ = float(foot @ other)
                p0 = foot + (val - float(foot @ ax)) * ax + (rng[0] - o_) * other
                p1 = foot + (val - float(foot @ ax)) * ax + (rng[1] - o_) * other
                sg = cam.segment(tuple(p0), tuple(p1))
                if sg:
                    c.create_line(sg, fill=GUIDE, width=2, dash=(7, 4), tags='dock')
            if len(pts) == 2:                                # beide Richtungen gerastet: der Punkt, an dem es passt
                q = foot + (pts['snap_u'] - float(foot @ u)) * u + (pts['snap_v'] - float(foot @ v)) * v
                pr = cam.project(tuple(q))
                if pr:
                    c.create_oval(pr[0] - 5, pr[1] - 5, pr[0] + 5, pr[1] + 5, fill=GUIDE, outline='#1a1a1a', tags='dock')
        pt = self._dock_point()
        if pt is None:
            return
        x, y = pt
        hot = bool(self.dock.get('hover')) or bool(d and d.get('mode') == 'dock' and d.get('magnet'))
        r = PT_R + (2 if hot else 0)
        if self.dock.get('shift'):                       # Shift: versenken - gelber Ring um den Punkt
            c.create_oval(x - r - 6, y - r - 6, x + r + 6, y + r + 6, outline='#1a1a1a', width=5, tags=('dock', 'dockpt', 'docksink'))
            c.create_oval(x - r - 6, y - r - 6, x + r + 6, y + r + 6, outline='#ffd400', width=3, tags=('dock', 'dockpt', 'docksink'))
        c.create_oval(x - r, y - r, x + r, y + r, fill='#ffd24a' if hot else '#ffffff', outline='#1a1a1a', width=2,
                      tags=('dock', 'dockpt'))
        # Hufeisen-Magnet im Punkt: rot, Oeffnung nach unten, silberne Pole
        k = r / 12.0
        arc = [(x - 4.6 * k, y + 4.8 * k), (x - 4.6 * k, y - 0.6 * k), (x - 3.4 * k, y - 4.0 * k), (x, y - 5.4 * k),
               (x + 3.4 * k, y - 4.0 * k), (x + 4.6 * k, y - 0.6 * k), (x + 4.6 * k, y + 4.8 * k)]
        c.create_line([v for p in arc for v in p], fill='#d9362b', width=max(2, int(round(3.4 * k))), smooth=True,
                      capstyle='butt', tags=('dock', 'dockpt'))
        for sx in (-1, 1):
            c.create_line(x + sx * 4.6 * k, y + 2.4 * k, x + sx * 4.6 * k, y + 5.2 * k, fill='#c9d3df',
                          width=max(2, int(round(3.4 * k))), capstyle='butt', tags=('dock', 'dockpt'))

    # ---- Maus
    def _dock_hit_point(self, x, y):
        pt = self._dock_point()
        return pt is not None and math.hypot(x - pt[0], y - pt[1]) <= PT_R + 5

    def _dock_hover(self, e):
        sh = bool(e.state & 0x1)
        if sh != bool(self.dock.get('shift')):         # Shift-Zustand auch aus der Mausbewegung (Taste ausserhalb des Fensters gedrueckt)
            self.dock['shift'] = sh
            self.request_redraw()
        hot = self._dock_hit_point(e.x, e.y)
        if hot != bool(self.dock.get('hover')):
            self.dock['hover'] = hot
            self.request_redraw()
        body = False
        if not hot:
            ro, rd = self.cam.ray(e.x, e.y)
            hit = dock.raycast(ro, rd, [q for q in self.objs if not q.hidden])
            body = hit is not None and hit['obj'] in self.sel
        self.canvas.configure(cursor='hand2' if hot else ('fleur' if body else 'arrow'))
        if hot:
            self.hint('Magnet-Punkt: ziehen = passgenau andocken (Ecken, Kanten, Mitten)')
        elif body and self.dock.get('said') != 'body':
            self.hint('Objekt ziehen = frei an eine Fläche heften (ohne Magnet)')
        self.dock['said'] = 'point' if hot else ('body' if body else None)

    def _dock_press(self, e):
        """True = vom Andocken erledigt."""
        if e.state & 0x5:                                  # Shift / Strg: Auswahl wie gewohnt erweitern
            return False
        if self.sel and self._dock_hit_point(e.x, e.y):
            return self._dock_start(e, True, self._dock_movers()[0] if self._dock_movers() else None)
        o = self._pick_obj(e.x, e.y)
        if o is None:
            self.sel = []
            self._selection_changed()                      # Klick ins Leere: Auswahl weg, Andocken aus
            return True
        if o not in self.sel:
            self.sel = [o]
            self._selection_changed()
        return self._dock_start(e, False, o)

    def _dock_start(self, e, magnet, lead):
        ms = self._dock_movers()
        if lead is None or lead not in ms:
            if lead is not None and lead.locked:
                self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)', selten=True)
            self.drag = None
            return True
        self._begin_interact()
        self.drag = dict(mode='dock', magnet=bool(magnet), x=e.x, y=e.y, pushed=False, objs=ms, lead=ms.index(lead),
                         frames=[self._dock_frame(q) for q in ms], info=None, t_panel=0.0)
        self.canvas.configure(cursor='fleur')
        return True

    def _dock_target(self, x, y, d):
        """Flaeche unter dem Zeiger: dict(P, n, obj, face, axes, lines) - auf der leeren Platte obj = None."""
        ro, rd = self.cam.ray(x, y)
        moving = set(id(q) for q in d['objs'])
        others = [q for q in self.objs if not q.hidden and id(q) not in moving]
        hit = dock.raycast(ro, rd, others)
        if hit is not None:
            fc = dock.face(hit['obj'], hit['k'])
            axes = dock.face_axes(hit['obj'], hit['n'], fc)
            lines = None
            if fc is not None:
                try:
                    fr = dock.frame_corners(*self._dock_frame(hit['obj']))
                except Exception:  # noqa
                    fr = None
                lines = dock.snap_lines(fc, axes[0], axes[1], fr)
            return dict(P=hit['P'], n=hit['n'], obj=hit['obj'], face=fc, axes=axes, lines=lines)
        p = ray_plane_z(ro, rd, 0.0)
        if p is None:
            return None
        return dict(P=np.asarray(p, dtype=np.float64), n=np.array([0.0, 0.0, 1.0]), obj=None, face=None,
                    axes=(np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])), lines=None)

    def _dock_thr(self, P, axes):
        """Fangweite des Magneten (mm entlang u und v) aus SNAP_PX Bildpunkten an der Stelle P."""
        cam = self.cam
        p0 = cam.project(tuple(P))
        out = []
        for ax in axes:
            p1 = cam.project(tuple(P + ax))
            ppmm = math.hypot(p1[0] - p0[0], p1[1] - p0[1]) if (p0 and p1) else 0.0
            out.append(min(THR_MAX, dock.SNAP_PX / ppmm) if ppmm > 1e-6 else 0.0)
        return tuple(out)

    def _dock_drag(self, e):
        d = self.drag
        if not d['pushed'] and math.hypot(e.x - d['x'], e.y - d['y']) < 3:
            return
        sink = bool(e.state & 0x1)
        if sink != bool(self.dock.get('shift')):
            self.dock['shift'] = sink
        self._dock_apply(e.x, e.y, sink)

    def _dock_apply(self, x, y, sink=False):
        """Auswahl an der Bildschirmstelle (x, y) andocken (beim Ziehen und wenn Shift sich aendert)."""
        d = self.drag
        d['last'] = (x, y)
        tg = self._dock_target(x, y, d)
        if tg is None:
            return
        magnet = d['magnet']
        thr = self._dock_thr(tg['P'], tg['axes']) if magnet else (0.0, 0.0)
        grid = float(self.snap or 0.0) if (magnet and tg['obj'] is None) else 0.0
        try:
            res, info = dock.place(d['frames'], d['lead'], tg['P'], tg['n'], magnet, tg['axes'], tg['lines'], thr, grid,
                                   sink=bool(sink) and tg['obj'] is not None)
        except Exception:  # noqa
            return
        if not d['pushed']:
            self.push_undo()
            d['pushed'] = True
        for q, (pos, R) in zip(d['objs'], res):
            q.pos = [round(float(v), 6) + 0.0 for v in pos]
            q.rot = list(euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R)))
            q.touch()
        info['face'] = tg['face']
        info['obj'] = tg['obj']
        if tg['lines'] is not None:
            info['bu'], info['bv'] = tg['lines']['bu'], tg['lines']['bv']
        d['info'] = info
        where = ('an „%s“' % tg['obj'].name) if tg['obj'] is not None else 'auf der Platte'
        if info.get('sink'):
            where = ('versenkt in „%s“' % tg['obj'].name)
        if magnet:
            parts = [_KIND_TXT.get(sn[1], sn[1]) for sn in (info.get('snap_u'), info.get('snap_v')) if sn]
            if len(parts) == 2:                            # (getrennte Texte statt ', '.join: so uebersetzt T jeden Teil)
                self.hint('Andocken mit Magnet %s: %s, %s - loslassen setzt ab' % (where, parts[0], parts[1]))
            else:
                self.hint('Andocken mit Magnet %s: %s - loslassen setzt ab' % (where, parts[0] if parts else 'frei (keine Kante in der Nähe)'))
        else:
            self.hint('Andocken frei %s - loslassen setzt ab' % where)
        now = time.perf_counter()
        if now - d.get('t_panel', 0.0) >= PANEL_DT:
            d['t_panel'] = now
            self._sync_panel()
        self.request_redraw()

    def _dock_release(self, d):
        self.canvas.configure(cursor='arrow')
        if d.get('pushed') and d.get('info') is not None:
            tgo = d['info'].get('obj')
            self.hint(('Angedockt an „%s“' % tgo.name) if tgo is not None else 'Auf die Platte gesetzt')
        self._sync_panel()
        self.request_redraw()
