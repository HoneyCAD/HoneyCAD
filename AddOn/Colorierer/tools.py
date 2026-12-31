# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - der Malmodus, Teil 2: Maus, Tasten, Werkzeuge, Hintergrund-Rechnung der Teilflaechen, Uebernehmen (Basisklasse von
window.PaintWin)"""
import math
import threading
import tkinter as tk

import numpy as np

from hc.i18n import T

from . import colors as co
from . import gl as pg
from . import meshcore as mc
from . import session as ss
from .view import View3D

SHIFT, CTRL, ALT = 0x1, 0x4, 0x20000         # Tk unter Windows


def sym_set(n):
    """Deutlich verschiedene Farben zum Zeigen der Teilflaechen (feste Folge) -> (n, 3) uint8"""
    import colorsys
    out = np.empty((n, 3), np.uint8)
    for i in range(n):
        h = (i * 0.61803398875) % 1.0
        out[i] = [int(255 * v) for v in colorsys.hsv_to_rgb(h, (0.55, 0.8, 0.4)[i % 3], (0.95, 0.75, 0.85, 0.6)[i % 4])]
    return out


def snap_regions(s, tri, pts, visible, cam):
    """Teilflaechen, die im Bild (Dreieck je Bildpunkt) ueberwiegend in der Umrandung liegen"""
    H, W = tri.shape
    P = np.asarray(pts, dtype=np.float64)
    if not visible:                                               # ganz hindurch: ueber die Mitten aller Dreiecke
        C = s.mesh.centers()
        d = C - np.asarray(cam.eye)
        z = d @ np.asarray(cam.f)
        f = cam.ok if cam.ortho else cam.k / np.maximum(z, 1e-6)
        q = np.stack([cam.w / 2.0 + (d @ np.asarray(cam.r)) * f, cam.h / 2.0 - (d @ np.asarray(cam.u)) * f], 1)
        return s.snap(np.nonzero(ss.in_poly(q, P))[0])
    lb, ar = s.segments()
    on = tri >= 0
    y, x = np.nonzero(on)
    r = lb[tri[y, x]]
    ins = ss.in_poly(np.stack([x + 0.5, y + 0.5], 1) * [cam.w / W, cam.h / H], P)
    tot = np.bincount(r, minlength=len(ar))
    got = np.bincount(r[ins], minlength=len(ar))
    return np.nonzero((got >= 12) & (got >= 0.55 * tot))[0].tolist()


class PaintTools:
    def _init_tools(self):
        self._thread = None
        self._want = None
        self._box = None
        self._stroke = None
        self._lasso = None
        self._hot = None                     # hervorgehobene Teilflaechen (Tupel) oder None
        self._flag = None
        self._colkey = None
        self._poll_id = self._prep_job = None
        self._mouse = None
        self.print_touched = False           # Druckart in diesem Fenster geaendert

    # ------------------------------------------------------------------ Vorbereiten
    def prepare(self):
        self._prep_job = None
        if self.closed or self.s is not None:
            return
        app = self.app
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            s = ss.Session(self.obj)
            s.project = self.project
            s.level, s.gap = float(self.st['level']), float(self.st['gap'])
            self.pgl = pg.PaintGL(app.gpu, s.mesh)
            self.view = v = View3D(app, self.mid, self.pgl, s.mesh, app.plane)
            self.s = s
        finally:
            self.win.configure(cursor='')
        v.on_hint = self.say
        v.before = self.sync
        v.overlay = self._overlay
        c = v.canvas
        c.pack(fill='both', expand=True, padx=1, pady=1)
        c.bind('<ButtonPress-1>', self._press)
        c.bind('<B1-Motion>', self._drag)
        c.bind('<ButtonRelease-1>', self._release)
        c.bind('<Motion>', self._hover)
        c.bind('<Leave>', self._leave, add='+')
        self.win.update_idletasks()
        v.cam.set_size(max(2, c.winfo_width()), max(2, c.winfo_height()))
        v.fit(app.cam.yaw, app.cam.pitch)
        self.refresh_palette()
        self._buttons()
        c.focus_set()
        if self.obj.kind != 'mesh':
            self.say('Beim Übernehmen wird aus dem Objekt ein festes Netz. „Gemaltes löschen“ oder Strg+Z holt die alte Form zurück.')
        else:
            self.say('Werkzeug links, Farbe rechts. Rechte Maustaste dreht die Ansicht, Mausrad zoomt, mittlere Taste verschiebt.')
        self._start_surface()

    def _ensure(self):
        """Fenster gerade erst geoeffnet: sofort vorbereiten (KI, Tests)"""
        if self.s is None and not self.closed:
            if self._prep_job is not None:
                self.win.after_cancel(self._prep_job)
            self.prepare()

    # ---- Teilflaechen und Relief im Hintergrund
    def _seg_opt(self, **kw):
        self.st.update(kw)
        self._start_surface()

    def _start_surface(self):
        """Grenzen und Relief rechnen, ohne das Malen aufzuhalten"""
        s = self.s
        if s is None or self.closed:
            return
        want = (float(self.st['level']), float(self.st['gap']))
        if self._thread is not None:
            self._want = want                                     # laeuft schon: danach mit den neuesten Werten
            return
        if s.sf is not None and s.has_segments(*want) and s.sf._relief is not None:
            if (s.level, s.gap) != want:
                s.level, s.gap = want
                self._segs_changed()
            self._seg_label()
            return
        from hc.hollowmode import gc_hold
        frozen = mc.Frozen(s.mesh) if s.sf is None else None
        self._want = None
        self._box = box = dict(want=want)

        def stop():
            if self.closed:                                       # Fenster zu: nicht zu Ende rechnen
                raise RuntimeError('geschlossen')

        def work():
            try:
                s.surface(stop, frozen)
                s.segments(want[0], want[1], stop=stop, carry=False)
                s.sf.relief()
            except Exception as ex:   # noqa
                box['err'] = ex
        gc_hold()
        self._thread = threading.Thread(target=work, name='colorierer', daemon=True)
        self._thread.start()
        self._seg_label()
        self._poll_id = self.win.after(60, self._poll)

    def _poll(self):
        self._poll_id = None
        if self._thread is None:
            return
        if self._thread.is_alive():
            if not self.closed:
                self._poll_id = self.win.after(60, self._poll)
            return
        self._finish_thread()

    def _finish_thread(self):
        from hc.hollowmode import gc_release
        self._thread.join()
        self._thread = None
        gc_release()
        box, self._box = self._box, None
        if self.closed:
            return
        if 'err' in box:
            self.say(T('Die Teilflächen ließen sich nicht berechnen: %s') % box['err'])
            return
        self.s.level, self.s.gap = box['want']
        want, self._want = self._want, None
        if want is not None and want != box['want']:
            self._start_surface()
            return
        self._seg_label()
        self._segs_changed()

    def _segs_changed(self):
        if self.v_segs.get():
            self._colkey = None
        self._set_hot(None)
        self._hover_again()
        self.redraw()

    def ready(self):
        """Teilflaechen und Relief liegen vor (wartet, wenn die Rechnung noch laeuft)"""
        if self.s.sf is None or not self.s.has_segments() or self.s.sf._relief is None or self._thread is not None:
            self.win.configure(cursor='watch')
            self.say('Teilflächen werden erkannt …')
            self.win.update_idletasks()
            try:
                for _ in range(4):
                    self._start_surface()
                    if self._thread is None:
                        break
                    if self._poll_id is not None:
                        self.win.after_cancel(self._poll_id)
                        self._poll_id = None
                    self._finish_thread()
            finally:
                self.win.configure(cursor='')
                self.say('')
        return self.s.sf is not None

    def _seg_label(self):
        if self.l_segs is None:
            return
        if self._thread is not None:
            t = T('Teilflächen werden erkannt …')
        elif self.s is not None and self.s.sf is not None and self.s.has_segments():
            t = T('%d Teilflächen. Kleinerer Winkel = mehr und kleinere Flächen.') % len(self.s.segments()[1])
        else:
            t = ''
        self.l_segs.configure(text=t)

    def _segs_toggled(self):
        if self.v_segs.get() and self.s is not None:
            self.ready()
        self._colkey = None
        self.redraw()

    # ------------------------------------------------------------------ Anzeige
    def redraw(self):
        if self.view is not None and not self.closed:
            self.view.request_redraw()

    def _pal(self):
        s = self.s
        h = s.hexes()
        if self.printer and self.st['proof']:
            h = [self.printer.nearest(c)['hex'] for c in h]
        return np.array([ss.rgb(c) for c in h], np.uint8)

    def sync(self):
        """Vor jedem Bild: geaenderte Dreiecke, Farben und Hervorhebung in den Grafikspeicher"""
        s, g = self.s, self.pgl
        g.sync()
        segs = bool(self.v_segs.get()) and s.sf is not None and s.has_segments()
        key = (s.gen, s.mesh.n, segs, bool(self.printer and self.st['proof']), self._hot, len(s.pal), s.level if segs else 0, s.gap if segs else 0)
        if key == self._colkey:
            return
        self._colkey = key
        flag = None
        if self._hot:
            lb, ar = s.segments()
            t = np.zeros(len(ar), np.uint8)
            t[list(self._hot)] = 1
            flag = t[lb]
        if segs:
            lb, ar = s.segments()
            g.colors(lb, sym_set(len(ar)), flag)
        else:
            g.colors(s.ci, self._pal(), flag)

    def _set_hot(self, ids):
        ids = tuple(ids) if ids else None
        if ids != self._hot:
            self._hot = ids
            self.redraw()

    def _overlay(self, c):
        if self._lasso and len(self._lasso) > 1:
            c.create_line([v for p in self._lasso for v in p], fill='#000000', width=3)
            c.create_line([v for p in self._lasso for v in p], fill='#ffffff', width=1)
            c.create_line(self._lasso[-1] + self._lasso[0], fill='#ffffff', dash=(3, 3))

    def after_change(self):
        self.refresh_usage()
        self._buttons()
        self.redraw()

    def _buttons(self):
        s, U = self.s, self.U
        for b, on in ((self.b_undo, bool(s and s.undo_stack)), (self.b_redo, bool(s and s.redo_stack))):
            b.configure(fg=U.FG if on else U.MUTED)

    # ------------------------------------------------------------------ Maus
    def _tint(self, erase=False):
        c = self.s.base_color if erase else self.st['color']
        return tuple(v / 255.0 for v in ss.rgb(c))

    def _hit(self, x, y):
        o, d = self.view.cam.ray(x, y)
        h = self.s.mesh.ray(o, d)
        return None if h is None else (h[0], h[1], np.asarray(d, dtype=np.float64))

    def _hover_again(self):
        if self._mouse and self.s is not None and self._stroke is None and not self.closed:
            self._hover_at(*self._mouse)

    def _leave(self, _e):
        self._mouse = None
        if self.pgl and self._stroke is None:
            self.pgl.brush = self.pgl.band = None
            self._set_hot(None)
            self.redraw()

    def _hover(self, e):
        if self.s is None or self.view.drag:
            return
        if self.view._vc_hover(e):
            self._leave(None)
            return
        self._mouse = (e.x, e.y, bool(e.state & SHIFT))
        self._hover_at(*self._mouse)

    def _hover_at(self, x, y, erase=False):
        st, g, t = self.st, self.pgl, self.st['tool']
        old = (g.brush, g.band)
        g.brush = g.band = None
        h = self._hit(x, y) if t in ('brush', 'erase', 'fill', 'band') else None
        hot = None
        if h is not None:
            if t in ('brush', 'erase'):
                self._ring(h, erase or t == 'erase')
            elif t == 'band':
                z, b = float(h[1][2]), st['band'] / 2.0
                g.band = (2, z - b, z + b, self._tint(erase))
            elif t == 'fill' and self._thread is None and self.s.sf is not None and self.s.has_segments():
                r = self.s.region_of(h[0])
                hot = (r,)
                if self._hot and r in self._hot:
                    hot = self._hot                               # Spiegelbild nicht bei jeder Bewegung neu suchen
                elif st['sym']:
                    hot = tuple(sorted({r, *self.s.mirror_regions([r], st['sym_axis'])}))
        self._set_hot(hot)
        if (g.brush, g.band) != old or g.brush is not None or g.band is not None:
            self.redraw()

    def _ring(self, h, erase):
        st, r = self.st, self.st['size'] / 2.0
        circ = st['shape'] == 'circle'
        pts = [tuple(h[1]) + (r,)]
        if st['sym'] and not circ:
            pts.append(tuple(self.s.mirror_point(h[1], st['sym_axis'])) + (r,))
        self.pgl.brush = (pts, tuple(h[2]) if circ else None, self._tint(erase))

    def _press(self, e):
        if self.s is None:
            return
        v = self.view
        v.canvas.focus_set()
        if v._vc_press(e):
            return
        st, t = self.st, self.st['tool']
        if e.state & ALT and t != 'pick':
            self.pick_at(e.x, e.y)
            return
        erase = bool(e.state & SHIFT) or t == 'erase'
        if t == 'pick':
            self.pick_at(e.x, e.y)
        elif t in ('brush', 'erase'):
            if st['inside'] or st['apply'] != 'all':
                self.ready()
            self.s.begin('Radieren' if erase else 'Pinselstrich')
            self._stroke = dict(erase=erase, k=0 if erase else self.s.color_index(st['color']), last=None, n=0, xy=None, region=None)
            self._dab(e.x, e.y)
        elif t == 'lasso':
            self._lasso = [(e.x, e.y)]
            self._stroke = dict(erase=erase, lasso=True)
        else:
            h = self._hit(e.x, e.y)
            if h is not None:
                self._click_tool(t, h, erase)

    def _click_tool(self, t, h, erase):
        s, st = self.s, self.st
        if t == 'fill' or st['apply'] != 'all':
            self.ready()
        k = 0 if erase else s.color_index(st['color'])
        if t == 'fill':
            r = [s.region_of(h[0])]
            if st['sym']:
                r = sorted({*r, *s.mirror_regions(r, st['sym_axis'])})
            idx, name = s.region_tris(r), 'Füllen'
        elif t == 'same':
            idx, name = s.same_color(h[0]), 'Gleiche Farbe'
        else:
            z, b = float(h[1][2]), st['band'] / 2.0
            s.begin('Höhe')
            idx = s.band(z - b, z + b)
            self._put(idx, k)
            return
        s.begin(name)
        self._put(idx, k)

    def _put(self, idx, k):
        s = self.s
        rel = None if self.st['apply'] == 'all' else self.st['apply']
        if not s.put(s.mask(idx, relief=rel), k):
            s.cancel_begin()
            self.say('Hier ändert sich nichts.')
        self.after_change()

    def _drag(self, e):
        if self.s is None or self.view._vc_motion(e):
            return
        d = self._stroke
        if d is None:
            return
        if d.get('lasso'):
            x, y = self._lasso[-1]
            if abs(e.x - x) + abs(e.y - y) >= 3:
                self._lasso.append((e.x, e.y))
                self.redraw()
            return
        self._dab(e.x, e.y)

    def _dab(self, x, y):
        """Pinsel von der letzten zur jetzigen Mausstelle ziehen. Dazwischen wird am Bildschirm abgetastet: springt die Tiefe (vom Ohr
        auf den Kopf dahinter), beginnt ein neuer Tupfer, statt quer durch die Luft zu malen."""
        d, s, st = self._stroke, self.s, self.st
        r = st['size'] / 2.0
        cam = self.view.cam
        x0, y0 = d['xy'] or (x, y)
        h = self._hit(x, y)
        mmpx = 1.0 / cam.ok if h is None or cam.ortho else float((h[1] - np.asarray(cam.eye)) @ np.asarray(cam.f)) / cam.k
        step = max(3.0, 0.7 * r / max(mmpx, 1e-6))
        n = min(24, max(1, int(math.ceil(math.hypot(x - x0, y - y0) / step))))
        for i in range(1, n + 1):
            q = h if i == n else self._hit(x0 + (x - x0) * i / n, y0 + (y - y0) * i / n)
            if q is None:
                d['last'] = None
                continue
            last = d['last']
            if last is not None and np.linalg.norm(q[1] - last) > 3.0 * max(math.hypot(x - x0, y - y0) / n * mmpx, 0.05) + 1.5 * r:
                last = None
            self._dab_at(last if last is not None else q[1], q, r)
            d['last'] = q[1]
        d['xy'] = (x, y)
        if h is not None:
            self._ring(h, d['erase'])
        else:
            self.pgl.brush = None
        self.redraw()

    def _dab_at(self, p0, h, r):
        d, s, st = self._stroke, self.s, self.st
        tri, p1, ax = h
        circ = st['shape'] == 'circle'
        jobs = [(p0, p1, ax, tri)]
        if st['sym']:
            q0, q1 = s.mirror_point(p0, st['sym_axis']), s.mirror_point(p1, st['sym_axis'])
            a2 = ax.copy()
            a2['xyz'.index(st['sym_axis'])] *= -1.0
            m = s.mesh.closest(q1, max(r, 0.5))
            if m is not None:
                jobs.append((q0, q1, a2, m[0]))
        if st['inside'] and d['region'] is None:
            reg = [s.region_of(tri)]
            d['region'] = sorted({*reg, *(s.mirror_regions(reg, st['sym_axis']) if st['sym'] else ())})
        rel = None if st['apply'] == 'all' else st['apply']
        for a, b, axis, seed in jobs:
            idx = s.brush(a, b, r, st['shape'], axis if circ else None, seed)
            d['n'] += s.put(s.mask(idx, relief=rel, region=d['region']), d['k'])

    def _release(self, e):
        if self.s is None or self.view._vc_release(e):
            return
        d, self._stroke = self._stroke, None
        if d is None:
            return
        if d.get('lasso'):
            pts, self._lasso = self._lasso, None
            self.lasso(pts, d['erase'])
            return
        if not d['n']:
            self.s.cancel_begin()
        self.after_change()

    def lasso(self, pts, erase=False):
        s, st = self.s, self.st
        if len(pts) < 3:
            self.say('Zum Umranden die linke Taste gedrückt halten.')
            self.redraw()
            return
        if st['apply'] != 'all':
            self.ready()
        if st['snap']:
            self.ready()
        cam = self.view.cam
        s.begin('Lasso')
        tri, z = self.pgl.ids(cam) if st['visible'] or st['snap'] else (None, None)
        k = 0 if erase else s.color_index(st['color'])
        if st['snap']:                                            # ganze Teilflaechen: das Netz wird dafuer nicht geteilt
            reg = snap_regions(s, tri, pts, st['visible'], cam)
            if not reg:
                s.cancel_begin()
                self.say('Keine Teilfläche liegt überwiegend in der Umrandung.')
                self.redraw()
                return
            self._put(s.region_tris(reg), k)
            return
        self._put(s.polygon(cam, pts, z if st['visible'] else None), k)

    def pick_at(self, x, y):
        h = self._hit(x, y)
        if h is None:
            return
        c = self.s.pal[int(self.s.ci[h[0]])]
        if c is None:
            self.say('Diese Stelle ist nicht bemalt.')
        else:
            t = self.st['tool']
            self.set_color(c)
            self.say(T('Farbe aufgenommen: %s') % (co.name_of(c) or c))
            if t != 'pick' and self.st['tool'] != t:
                self.set_tool(t)

    def tidy(self):
        s = self.s
        if s is None:
            return
        s.begin('Aufräumen')
        n = s.tidy(float(self.st['tidy']))
        if n:
            self.say(T('%d Dreiecke an die Nachbarfarbe gegeben.') % n)
        else:
            s.cancel_begin()
            self.say('Keine Flecken unter diesem Maß gefunden.')
        self.after_change()

    def smooth(self):
        """Farbgrenzen in ihre Rille legen (seit 0.1.3) und Raender glatt schneiden (seit 0.1.4)"""
        s = self.s
        if s is None:
            return
        self.ready()
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            s.begin('Ränder glätten')
            old = s.ci.copy()
            s.settle_borders()
            s.smooth_borders()
            n = int((s.ci != old).sum())
            n += s.cut_borders()
        finally:
            self.win.configure(cursor='')
        if not n:
            s.cancel_begin()
        self.say(T('%d Dreiecke an den Farbrändern geglättet.') % n if n else 'Die Farbränder sind schon glatt.')
        self.after_change()

    def undo(self):
        n = self.s.undo() if self.s else None
        self.say(T('Zurückgenommen: %s') % T(n) if n else 'Nichts mehr zurückzunehmen.')
        self.after_change()

    def redo(self):
        n = self.s.redo() if self.s else None
        self.say(T('Wiederholt: %s') % T(n) if n else 'Nichts zu wiederholen.')
        self.after_change()

    # ------------------------------------------------------------------ Tasten, Mausrad
    def _typing(self, e):
        try:
            return e.widget.winfo_class() in ('Entry', 'TEntry', 'Spinbox', 'TSpinbox', 'TCombobox', 'Text')
        except (AttributeError, tk.TclError):
            return False

    def _key(self, e):
        k = (e.keysym or '').lower()
        if self._typing(e):
            return None
        if e.state & CTRL:
            if k == 'z' and not (e.state & SHIFT):
                self.undo()
            elif k == 'y' or k == 'z':
                self.redo()
            elif k == 's':
                self.say('Zum Speichern zuerst „Übernehmen“, dann im Hauptfenster speichern.')
            return 'break'
        if k == 'escape':
            if self._stroke and self._stroke.get('lasso'):
                self._stroke = self._lasso = None
                self.redraw()
            return 'break'                                        # Esc schliesst nicht: zu leicht ginge Gemaltes verloren
        from .window import TOOLS
        for t in TOOLS:
            if k == t[2]:
                self.set_tool(t[0])
                return 'break'
        if k in ('plus', 'kp_add', 'minus', 'kp_subtract'):
            self._resize_brush(1 if 'plus' in k or 'add' in k else -1)
        elif k in ('home', 'space'):
            if self.view:
                self.view.fit()
        elif k in ('shift_l', 'shift_r') and self._mouse:
            self._mouse = self._mouse[:2] + (True,)
            self._hover_again()
        return 'break'

    def _resize_brush(self, n):
        f = 1.12 ** n
        if self.st['tool'] == 'band':
            self.st['band'] = round(min(200.0, max(0.05, self.st['band'] * f)), 2)
        else:
            self.set_size(round(self.st['size'] * f, 2) if abs(self.st['size'] * (f - 1)) >= 0.01 else self.st['size'] + 0.01 * n)
        if self._size_show:
            self._size_show()
        self._hover_again()

    def _wheel(self, e):
        w = self.win.winfo_containing(e.x_root, e.y_root)
        if self.view is not None and w is self.view.canvas:
            if e.state & CTRL:
                self._resize_brush(1 if e.delta > 0 else -1)
            else:
                self.view.wheel(e)
        elif w is not None and str(w).startswith(str(self.right)):
            if self.rb.winfo_reqheight() > self.rc.winfo_height():
                from hc import aero as _aero
                _aero.scroll_units(self.rc, -1 if e.delta > 0 else 1)
        elif w is not None and str(w).startswith(str(self.lc.master)):
            if self.left.winfo_reqheight() > self.lc.winfo_height():
                from hc import aero as _aero
                _aero.scroll_units(self.lc, -1 if e.delta > 0 else 1)
        return 'break'

    # ------------------------------------------------------------------ Schluss
    def _remember(self):
        st = {k: self.st[k] for k in ('recent', 'zoomed', 'geom')}
        try:
            st['zoomed'] = self.win.state() == 'zoomed'
            if not st['zoomed'] and self.win.state() == 'normal':
                st['geom'] = self.win.geometry()
        except tk.TclError:
            pass
        self.api.settings['paint'] = st
        try:
            self.api.save_settings()
        except Exception:   # noqa
            pass

    def print_changed(self):
        """Schon bemaltes Objekt, nur die Druckart anders gewaehlt (5 Rollen mischen <-> eine Rolle je Farbe)?"""
        p = self.obj.params or {}
        want = bool(self.printer) and self.st['print'] == 'mix'
        return bool(p.get('painted')) and self.print_touched and bool(p.get('cymk_mix')) != want

    def apply(self):
        """Bemalung ins Projekt -> das Objekt"""
        from . import commit
        self._ensure()
        s = self.s
        if s is None:
            return None
        if not s.dirty and not self.print_changed():
            self.close()
            return None
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            o = commit.to_project(self.api, s, self.printer if self.printer and self.st['print'] == 'mix' else None)
        except Exception as ex:   # noqa
            from tkinter import messagebox
            import traceback
            traceback.print_exc()
            messagebox.showerror(T('Colorierer'), T('Übernehmen fehlgeschlagen:\n%s') % ex, parent=self.win)
            return None
        finally:
            if not self.closed:
                self.win.configure(cursor='')
        self.result = o
        n = len([1 for c, _a in s.usage() if c])
        self.close()
        self.api.message(T('Colorierer: %d Farben übernommen – Export: Datei > Export als 3MF') % n)
        return o

    def cancel(self):
        if self.s is not None and self.s.dirty and self.s.undo_stack:
            from tkinter import messagebox
            if not messagebox.askyesno(T('Colorierer'), T('Das Gemalte ist noch nicht übernommen. Malmodus trotzdem schließen und das Gemalte '
                                                          'verwerfen?'), default='no', icon='warning', parent=self.win):
                return False
        self.close()
        return True

    def close(self):
        if self.closed:
            return
        self._remember()
        self.closed = True
        for j in (self._poll_id, self._prep_job):
            if j is not None:
                try:
                    self.win.after_cancel(j)
                except tk.TclError:
                    pass
        if self._thread is not None:                              # laufende Rechnung: fertig werden lassen, dann freigeben
            self._finish_thread()
        if self.view is not None:
            self.view.close()
        if self.pgl is not None:
            self.pgl.release()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.on_close(self)
        try:
            self.app.request_redraw()
            self.app.focus_force()
        except Exception:   # noqa
            pass

    @staticmethod
    def on_close(_w):
        pass
