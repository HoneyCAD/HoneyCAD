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
  * Strg gedrueckt halten = nicht drehen (0.180.0, Nutzerwunsch): die Auswahl behaelt ihre Lage und legt sich mit der Seite an, die
    zur Flaeche zeigt; blauer Ring. Strg + Shift = ungedreht versenken.
Neben dem Icon stehen die beiden Tasten mit einer kurzen Erklaerung, solange der Modus an ist; gedrueckte leuchten in der Farbe ihres
Rings. Die Tasten duerfen auch schon VOR dem Anfassen gedrueckt sein.
Loslassen setzt ab (ein Schritt Rueckgaengig); der Modus bleibt, bis S, Esc oder ein Klick ins Leere ihn beendet.
Rechnung: hc/dock.py. Als Mixin fuer die App (self.dock = None | dict)."""
import math
import time

import numpy as np

from . import aero, dock, render, scene as sc
from .geom import euler_from_matrix
from .i18n import T
from .render import ray_plane_z

PT_R = 12               # Radius des Magnet-Punkts (Bildpunkte)
GUIDE = '#ff8a4c'       # Hilfslinien des Magneten
FACE_COL = '#2f7de0'    # Rand der Zielflaeche
THR_MAX = 25.0          # (mm) groesste Fangweite des Magneten
PANEL_DT = 0.06         # (s) Eigenschaften-Feld beim Ziehen hoechstens so oft auffrischen
CLOSE_DRAG = 0.04       # (s) dauert die Beruehrung laenger, wird sie erst beim Loslassen gerechnet
SHIFT_COL, CTRL_COL = '#ffd400', '#35b4ff'         # Ringe um den Magnet-Punkt und gedrueckte Tasten neben dem Icon

_KIND_TXT = {'rand/rand': 'bündig', 'mitte/mitte': 'mittig', 'mitte/rand': 'Mitte auf Kante', 'rand/mitte': 'Kante auf Mitte',
             'rand/ecke': 'Kante an Ecke', 'mitte/ecke': 'Mitte an Ecke', 'raster': 'Raster'}


class DockMixin:
    def _dock_init(self):
        self.dock = None
        self._dk_box, self._dk_cache = None, {}
        for ks, nm in (('Shift_L', 'shift'), ('Shift_R', 'shift'), ('Control_L', 'ctrl'), ('Control_R', 'ctrl')):
            # die Taste allein (ohne Mausbewegung) schaltet sofort um
            self.bind_all('<KeyPress-%s>' % ks, lambda e, nm=nm: self._dock_mod(nm, True), add='+')
            self.bind_all('<KeyRelease-%s>' % ks, lambda e, nm=nm: self._dock_mod(nm, False), add='+')

    def _dock_mod(self, name, on):
        """Shift ('shift') = versenken, Strg ('ctrl') = nicht drehen: Taste gedrueckt / losgelassen."""
        if self.dock is None or bool(self.dock.get(name)) == bool(on):
            return
        self.dock[name] = bool(on)
        d = self.drag
        if d and d.get('mode') == 'dock' and d.get('pushed') and d.get('last'):
            self._dock_apply(*d['last'])                   # gleiche Stelle, jetzt (nicht) versenkt bzw. (nicht) gedreht
        else:
            self.request_redraw()

    def _dock_mods(self, state):
        """Tastenzustand aus einem Maus-Ereignis uebernehmen (Taste ausserhalb des Fensters gedrueckt/losgelassen). -> geaendert?"""
        new = (bool(state & 0x1), bool(state & 0x4))
        old = (bool(self.dock.get('shift')), bool(self.dock.get('ctrl')))
        self.dock['shift'], self.dock['ctrl'] = new
        return new != old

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
                for q, (pos0, _R0, _c, _e), rot0 in zip(d['objs'], d['frames'], d['rots']):
                    q.pos = [float(v) for v in pos0]
                    q.rot = list(rot0)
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
        self._dock_vergessen()

    def _dock_vergessen(self, ms=5000):
        """Zwischenspeicher des Andockens etwas spaeter freigeben, wenn es dann noch aus ist (0.191.0)"""
        self.after(ms, lambda: self.dock is None and dock.vergessen())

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
        q = r + 6
        for on, col, tag in ((self.dock.get('shift'), SHIFT_COL, 'docksink'),       # Shift: versenken - gelber Ring um den Punkt
                             (self.dock.get('ctrl'), CTRL_COL, 'dockkeep')):        # Strg: nicht drehen - blauer Ring (aussen)
            if on:
                c.create_oval(x - q, y - q, x + q, y + q, outline='#1a1a1a', width=5, tags=('dock', 'dockpt', tag))
                c.create_oval(x - q, y - q, x + q, y + q, outline=col, width=3, tags=('dock', 'dockpt', tag))
                q += 5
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

    # ---- Tasten-Hinweis neben dem Icon (0.180.0)
    def _dock_keys_layout(self):
        """Masse und Bilder des Hinweises, einmal je Sprache, Design und UI-Groesse."""
        from . import ui
        key = (T('Strg'), ui.THEME_NAME, round(float(self.tk.call('tk', 'scaling')), 3))
        lay = self._dk_cache.get(key)
        if lay is not None:
            return lay
        import tkinter.font as tkfont
        fkey, ftxt = ('Segoe UI', 8, 'bold'), ui.FONT
        fk, ft = tkfont.Font(root=self, font=fkey), tkfont.Font(root=self, font=ftxt)
        u = self._ui_scale()
        gap, pad = int(round(8 * u)), int(round(9 * u))
        rows = [('ctrl', T('Strg'), T('nicht drehen'), CTRL_COL), ('shift', T('Shift'), T('in das Objekt hinein'), SHIFT_COL)]
        head = T('Beim Ziehen gedrückt halten:')
        kw = max(fk.measure(r[1]) for r in rows) + 2 * int(round(7 * u))
        kh = fk.metrics('linespace') + int(round(5 * u))
        rh = max(kh, ft.metrics('linespace')) + int(round(5 * u))
        hh = ft.metrics('linespace') + int(round(4 * u))
        w = 2 * pad + max(ft.measure(head), kw + gap + max(ft.measure(r[2]) for r in rows))
        h = 2 * int(round(6 * u)) + hh + rh * len(rows)
        lay = dict(w=w, h=h, pad=pad, top=int(round(6 * u)), hh=hh, rh=rh, kw=kw, kh=kh, gap=gap, rows=rows, head=head, fkey=fkey,
                   ftxt=ftxt, img={})
        if render.HAVE_PIL and render.ImageTk:
            def box(w_, h_, fill, edge, r, alpha=255, lip=0):
                from PIL import Image
                im = Image.new('RGBA', (w_, h_), aero.hx(edge) + (0,))
                im.putalpha(aero.rmask(w_, h_, r))
                body = Image.new('RGBA', (w_, h_), aero.hx(fill) + (255,))
                m = Image.new('L', (w_, h_), 0)
                m.paste(aero.rmask(w_ - 2, h_ - 2 - lip, max(1.0, r - 1)), (1, 1))       # lip: dickere Unterkante wie an einer Taste
                im.paste(body, (0, 0), m)
                if alpha < 255:
                    im.putalpha(im.getchannel('A').point(lambda a: a * alpha // 255))
                return render.ImageTk.PhotoImage(im, master=self)
            lip = max(1, int(round(2 * u)))
            idle = ui.PANEL3 if ui.THEME_NAME == 'dark' else '#ffffff'
            lay['img'] = {'bg': box(w, h, ui.PANEL2, ui.LINE, 7 * u, 238), None: box(kw, kh, idle, ui.MUTED, 4 * u, lip=lip)}
            for name, _k, _t, col in rows:
                lay['img'][name] = box(kw, kh, col, '#1b1d23', 4 * u, lip=lip)
        self._dk_cache[key] = lay
        return lay

    def _draw_dock_keys(self):
        """Links neben dem Icon „Andocken“, solange der Modus an ist: die beiden Tasten und was sie tun."""
        self._dk_box = None
        ic = getattr(self, 'b_dock', None)
        if self.dock is None or ic is None or not ic.box:
            return
        from . import ui
        c, L = self.canvas, self._dock_keys_layout()
        x1 = ic.box[0] - 8
        x0 = x1 - L['w']
        y0 = 0.5 * (ic.box[1] + ic.box[3]) - 0.5 * L['h']
        y0 = min(y0, c.winfo_height() - L['h'] - 4)
        chip = getattr(self, '_chip_box', None)            # Projektname unten rechts: Hinweis darueber setzen, nicht darauf
        if chip and x0 < chip[2] and x1 > chip[0] and y0 < chip[3] and y0 + L['h'] > chip[1]:
            y0 = chip[1] - L['h'] - 4
        y0 = int(max(4, y0))
        if x0 < 4:
            return                                         # Ansicht zu schmal
        self._dk_box = (x0, y0, x1, y0 + L['h'])
        tg = ('toolicon', 'dockkeys')
        if 'bg' in L['img']:
            c.create_image(x0, y0, anchor='nw', image=L['img']['bg'], tags=tg)
        else:
            c.create_rectangle(x0, y0, x1, y0 + L['h'], fill=ui.PANEL2, outline=ui.LINE, tags=tg)
        x, y = x0 + L['pad'], y0 + L['top']
        c.create_text(x, y + 0.5 * L['hh'] - 1, anchor='w', text=L['head'], fill=ui.MUTED, font=L['ftxt'], tags=tg)
        y += L['hh']
        for name, key, txt, col in L['rows']:
            on = bool(self.dock.get(name))
            ym = y + 0.5 * L['rh']
            img = L['img'].get(name if on else None)
            if img is not None:
                c.create_image(x, int(ym - 0.5 * L['kh']), anchor='nw', image=img, tags=tg)
            elif on:
                c.create_rectangle(x, ym - 0.5 * L['kh'], x + L['kw'], ym + 0.5 * L['kh'], fill=col, outline='', tags=tg)
            c.create_text(x + 0.5 * L['kw'], int(ym - 0.5 * L['kh']) + 0.5 * L['kh'] - 1, text=key, fill='#1b1d23' if on else ui.FG,
                          font=L['fkey'], tags=tg)
            c.create_text(x + L['kw'] + L['gap'], ym, anchor='w', text=txt, fill=ui.FG, font=L['ftxt'], tags=tg)
            y += L['rh']
        pt = self._dock_point() if self.sel else None
        if pt is not None and self._dock_keys_hit(*pt[:2]):
            c.tag_raise('dockpt')                          # Magnet-Punkt genau dahinter: bleibt sichtbar und greifbar

    def _dock_keys_hit(self, x, y):
        b = self._dk_box
        return self.dock is not None and b is not None and b[0] <= x <= b[2] and b[1] <= y <= b[3]

    def _dock_keys_press(self, x, y):
        """Klick auf den Hinweis, der nichts ausloesen soll? (Der Magnet-Punkt davor bleibt greifbar.)"""
        return self._dock_keys_hit(x, y) and not (self.sel and self._dock_hit_point(x, y))

    # ---- Maus
    def _dock_hit_point(self, x, y):
        pt = self._dock_point()
        return pt is not None and math.hypot(x - pt[0], y - pt[1]) <= PT_R + 5

    def _dock_hover(self, e):
        if self._dock_mods(e.state):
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
        self._dock_mods(e.state)
        if self.sel and self._dock_hit_point(e.x, e.y):
            return self._dock_start(e, True, self._dock_movers()[0] if self._dock_movers() else None)
        o = self._pick_obj(e.x, e.y)
        if e.state & 0x5:
            # Taste schon vor dem Anfassen gedrueckt: gewaehltes Objekt ziehen = andocken; ohne Ziehen waehlt der Klick es wie
            # gewohnt ab (_dock_release). Auf einem anderen Objekt / im Leeren: Auswahl wie gewohnt erweitern
            if o is None or not any(q is o for q in self._dock_movers()):
                return False
            self._dock_start(e, False, o)
            self.drag['click'] = o
            return True
        if o is None:
            self.sel = []
            self._selection_changed()                      # Klick ins Leere: Auswahl weg, Andocken aus
            return True
        neu = o not in self.sel
        if neu:
            self.sel = [o]
            self._selection_changed()
        r = self._dock_start(e, False, o)
        if self.drag:
            self.drag['neu'] = neu                        # erst mit diesem Klick gewaehlt (hc.mauswache)
        return r

    def _dock_start(self, e, magnet, lead):
        ms = self._dock_movers()
        if lead is None or lead not in ms:
            if lead is not None and lead.locked:
                self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)', selten=True)
            self.drag = None
            return True
        self._begin_interact()
        self.drag = dict(mode='dock', magnet=bool(magnet), x=e.x, y=e.y, pushed=False, objs=ms, lead=ms.index(lead),
                         frames=[self._dock_frame(q) for q in ms], rots=[tuple(q.rot) for q in ms], info=None, t_panel=0.0)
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
        self._dock_mods(e.state)
        self._dock_apply(e.x, e.y)

    def _dock_start_tris(self, d):
        """Dreiecke der bewegten Teile (Welt) im Ausgangszustand, je Ziehen einmal: [(T, 3, 3)]."""
        if d.get('tris') is None:
            d['tris'] = []
            for q, (pos0, R0, _c, _e) in zip(d['objs'], d['frames']):
                A = np.asarray(sc.world_tri_array(q)[0], dtype=np.float64).reshape(-1, 3)
                loc = (A - np.asarray(q.pos, dtype=np.float64)) @ np.asarray(q.rot_mat(), dtype=np.float64)
                d['tris'].append((pos0 + loc @ R0.T).reshape(-1, 3, 3))
        return d['tris']

    def _dock_extents(self, d, tg):
        """dock.extents der Auswahl entlang der Zielflaeche (auf derselben Flaeche nur einmal gerechnet)."""
        key = np.round(np.concatenate([tg['axes'][0], tg['axes'][1], tg['n']]), 9).tobytes()
        if d.get('ext_key') != key:
            d['ext'] = dock.extents(np.concatenate(self._dock_start_tris(d)), tg['axes'][0], tg['axes'][1], tg['n'])
            d['ext_key'] = key
        return d['ext']

    def _dock_close(self, d, final=False):
        """Ungedreht (Strg) an einer schraegen oder runden Flaeche: bis zur wirklichen Beruehrung schieben (dock.close). Sehr feine
        Netze erst beim Loslassen (final)."""
        info = d.get('info')
        if not info or not info.get('keep') or info['sink'] or info.get('obj') is None or info.get('closed'):
            return
        n_tri = sum(len(a) for a in self._dock_start_tris(d)) + len(dock._entry(info['obj'])['A'])
        if n_tri > dock.SMALL and (info['touch'] or not final):
            return
        if not final and d.get('close_dt', 0.0) > CLOSE_DRAG:
            return
        if d.get('solids') is None:
            d['solids'] = [dock.solid(a) for a in self._dock_start_tris(d)]
        tgt = dock.solid_of(info['obj'])
        shift = np.asarray(d['objs'][0].pos, dtype=np.float64) - d['frames'][0][0]
        t0 = time.perf_counter()
        gap = dock.close(d['solids'], tgt, shift, info['n'], info['depth'], budget=2.0 if final else 0.2)
        d['close_dt'] = time.perf_counter() - t0
        info['closed'] = True
        if gap > 0.0:
            for q in d['objs']:
                q.pos = [round(float(v), 6) + 0.0 for v in np.asarray(q.pos, dtype=np.float64) - gap * info['n']]
                q.touch()

    def _dock_apply(self, x, y):
        """Auswahl an der Bildschirmstelle (x, y) andocken (beim Ziehen und wenn Shift oder Strg sich aendert)."""
        d = self.drag
        sink, keep = bool(self.dock.get('shift')), bool(self.dock.get('ctrl'))
        d['last'] = (x, y)
        tg = self._dock_target(x, y, d)
        if tg is None:
            return
        magnet = d['magnet']
        thr = self._dock_thr(tg['P'], tg['axes']) if magnet else (0.0, 0.0)
        grid = float(self.snap or 0.0) if (magnet and tg['obj'] is None) else 0.0
        try:
            res, info = dock.place(d['frames'], d['lead'], tg['P'], tg['n'], magnet, tg['axes'], tg['lines'], thr, grid,
                                   sink=sink and tg['obj'] is not None, keep=self._dock_extents(d, tg) if keep else None)
        except Exception:  # noqa
            return
        if not d['pushed']:
            self.push_undo()
            d['pushed'] = True
        for q, (pos, R), rot0 in zip(d['objs'], res, d['rots']):
            q.pos = [round(float(v), 6) + 0.0 for v in pos]
            q.rot = list(rot0) if keep else list(euler_from_matrix(tuple(tuple(float(x) for x in row) for row in R)))
            q.touch()
        info['face'] = tg['face']
        info['obj'] = tg['obj']
        if tg['lines'] is not None:
            info['bu'], info['bv'] = tg['lines']['bu'], tg['lines']['bv']
        d['info'] = info
        self._dock_close(d)
        if tg['obj'] is None:
            where = 'ungedreht auf der Platte' if keep else 'auf der Platte'
        elif info['sink']:
            where = ('ungedreht versenkt in „%s“' if keep else 'versenkt in „%s“') % tg['obj'].name
        else:
            where = ('ungedreht an „%s“' if keep else 'an „%s“') % tg['obj'].name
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
        if d.get('click') is not None and not d.get('pushed'):     # Shift / Strg + Klick ohne Ziehen: abwaehlen wie sonst auch
            self.sel = [q for q in self.sel if q is not d['click']]
            self._selection_changed()
            return
        if d.get('pushed') and d.get('info') is not None:
            self._dock_close(d, final=True)
            tgo = d['info'].get('obj')
            self.hint(('Angedockt an „%s“' % tgo.name) if tgo is not None else 'Auf die Platte gesetzt')
        self._sync_panel()
        self.request_redraw()
