# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - 3D-Ansicht: Drehen, Schieben, Zoomen, Ansichtswuerfel und Bodennetz sind DIESELBEN wie im Hauptfenster (gleiche
Funktionen, gleiche Einstellungen fuer sanfte Kamera und Nachlauf). Linke Taste gehoert dem Werkzeug."""
import math
import tkinter as tk

import numpy as np

from hc import direct, render, smoothcam, viewcube
from hc import ui as U


class View3D(viewcube.ViewCubeMixin, smoothcam.SmoothCamMixin):
    # unveraendert vom Hauptfenster
    _pivot_clamp = U.App._pivot_clamp
    _orbit_begin = U.App._orbit_begin
    _zoom = U.App._wheel_zoom

    def __init__(self, app, parent, pgl, plane):
        self.app, self.pgl, self.plane = app, pgl, plane
        self.canvas = tk.Canvas(parent, bg=render.BG, highlightthickness=0, width=900, height=640, cursor='arrow')
        self.cam = render.Camera()
        self.cam.ortho = bool(app.cam.ortho)
        self.drag = None
        self.smooth_cam_var = getattr(app, 'smooth_cam_var', None)
        self.smooth_coast_var = getattr(app, 'smooth_coast_var', None)
        self._redraw_job = None
        self._photo = None
        self._pres, self._pres_ok = None, True
        self.grid = True
        self.others = []                                          # andere Objekte der Szene (Anzeige)
        self.on_hint = lambda _t: None
        self.overlay = None                                       # Funktion(canvas) nach jedem Bild (Lasso ...)
        self.before = None                                        # Funktion() vor jedem Bild (Farben hochladen)
        self.closed = False
        self.frames = 0
        self._at = None
        self._vc_init()
        self._sc_init()
        c = self.canvas
        c.bind('<Configure>', self._resize)
        c.bind('<ButtonPress-3>', lambda e: self._nav(e, 'orbit'))
        c.bind('<B3-Motion>', self._nav_move)
        c.bind('<ButtonRelease-3>', self._nav_end)
        c.bind('<ButtonPress-2>', lambda e: self._nav(e, 'pan'))
        c.bind('<B2-Motion>', self._nav_move)
        c.bind('<ButtonRelease-2>', self._nav_end)
        c.bind('<Leave>', lambda _e: self._vc_set_hot(None), add='+')

    # ------------------------------------------------------------------ was die geerbten Teile brauchen
    def after(self, ms, fn):
        return self.canvas.after(ms, fn)

    def after_cancel(self, j):
        self.canvas.after_cancel(j)

    def hint(self, t):
        self.on_hint(t)

    def _begin_interact(self):
        pass

    def _end_interact_later(self, _ms=250):
        pass

    def _pivot_box(self):
        lo, hi = self.pgl.box()
        return [min(float(v), 0.0) if i == 2 else float(v) for i, v in enumerate(lo)], [float(v) for v in hi]

    def _wheel_zoom(self, x, y, delta):
        self._at = (x, y)
        self._zoom(x, y, delta)

    def _zoom_hit(self, _o, _d):
        h = self.pgl.pick(self.cam, *self._at) if self._at else None
        return None if h is None else tuple(float(v) for v in h.pos)

    # ------------------------------------------------------------------ Kamera
    def _resize(self, e):
        self.cam.set_size(max(2, e.width), max(2, e.height))
        self.request_redraw()

    def _nav(self, e, mode):
        self.canvas.focus_set()
        if mode == 'orbit' and (e.state & 0x1):
            mode = 'pan'
        self.drag = dict(mode=mode, x=e.x, y=e.y)
        if mode == 'orbit':
            self.drag['piv'] = self._orbit_begin()
        self.canvas.configure(cursor='fleur')

    def _nav_move(self, e):
        d = self.drag
        if not d:
            return
        dx, dy = e.x - d['x'], e.y - d['y']
        if d['mode'] == 'orbit':
            if self._sc_enabled():
                self._sc_orbit(dx, dy)
            else:
                self.cam.yaw -= dx * 0.4
                self.cam.pitch += dy * 0.4
                self.cam.orbit_about(*d['piv'])
                self.request_redraw()
        elif self._sc_enabled():
            self._sc_apply(lambda: self.cam.pan(dx, dy))
        else:
            self.cam.pan(dx, dy)
            self.request_redraw()
        d['x'], d['y'] = e.x, e.y

    def _nav_end(self, _e):
        d, self.drag = self.drag, None
        self.canvas.configure(cursor='arrow')
        if d and d['mode'] == 'orbit' and self._sc_enabled():
            self._sc_release()

    def wheel(self, e):
        x, y = e.x_root - self.canvas.winfo_rootx(), e.y_root - self.canvas.winfo_rooty()
        if self._sc_enabled():
            self._sc_apply(lambda: self._wheel_zoom(x, y, e.delta))
        else:
            self._wheel_zoom(x, y, e.delta)
            d = self.drag
            if d and d.get('piv'):
                d['piv'] = (d['piv'][0], self.cam.to_view(d['piv'][0]))

    def fit(self, yaw=None, pitch=None):
        self._sc_stop()
        self._vc_stop()
        if yaw is not None:
            self.cam.yaw, self.cam.pitch = yaw, pitch
        self.cam.update()
        fit_camera(self.cam, self.pgl.points())
        self.request_redraw()

    # ------------------------------------------------------------------ Zeichnen
    def request_redraw(self):
        if self._redraw_job is None and not self.closed:
            self._redraw_job = self.canvas.after_idle(self.redraw)

    def grid_step(self):
        """Wie im Hauptfenster"""
        pm = max(self.plane)
        return self.app.grid_step or (5 if pm <= 50 else 10 if pm <= 400 else 50)

    def redraw(self):
        self._redraw_job = None
        if self.closed:
            return
        c = self.canvas
        if self.before is not None:
            self.before()
        if self._pres is None and self._pres_ok:
            self._pres = direct.make(c)
        img = self.pgl.render(self.cam, self.plane, self.grid_step(), grid=self.grid, raw=self._pres or False, others=self.others)
        self.frames += 1
        c.delete('all')
        if isinstance(img, tuple):
            try:
                self._pres.show(img[3], img[1], img[2])
            except Exception as ex:   # noqa
                if getattr(self._pres, 'bgra', False):
                    direct.off(ex)
                else:
                    self._pres_ok = False
                self._pres = None
                self.request_redraw()
                return
        else:
            self._photo = render.ImageTk.PhotoImage(img)
            c.create_image(0, 0, anchor='nw', image=self._photo)
        if self.overlay is not None:
            self.overlay(c)
        self._vc_draw()

    def close(self):
        self.closed = True
        self._sc_stop()
        self._vc_stop()
        if getattr(self._pres, 'bgra', False):
            self._pres.close()
        if self._redraw_job is not None:
            try:
                self.canvas.after_cancel(self._redraw_job)
            except tk.TclError:
                pass


def fit_camera(cam, P, fill=0.86):
    """Kamera so, dass die Punkte P (n, 3) aus der jetzigen Richtung das Bild fuellen"""
    P = np.asarray(P, float)
    r, u, f = (np.asarray(a, float) for a in (cam.r, cam.u, cam.f))
    a, b, c = P @ r, P @ u, P @ f
    mid = [(v.min() + v.max()) / 2 for v in (a, b, c)]
    tx, ty = cam.w / 2.0 * fill, cam.h / 2.0 * fill
    for _ in range(3):                                            # Mitte im Bild und Abstand haengen voneinander ab
        x, y, z = a - mid[0], b - mid[1], c - mid[2]
        if cam.ortho:
            d = max(2.0, cam.k * max(np.abs(x).max() / tx, np.abs(y).max() / ty))
            break
        d = max(2.0, float((cam.k * np.abs(x) / tx - z).max()), float((cam.k * np.abs(y) / ty - z).max()))
        px, py = x / (d + z), y / (d + z)
        mid[0] += (px.min() + px.max()) / 2 * d
        mid[1] += (py.min() + py.max()) / 2 * d
    cam.target = [float(v) for v in r * mid[0] + u * mid[1] + f * mid[2]]
    cam.dist = d
    cam.update()
    return math.isfinite(cam.dist)
