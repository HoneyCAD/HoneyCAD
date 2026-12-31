# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - 3D-Ansicht des Malmodus: Drehen, Schieben, Zoomen, Ansichtswuerfel und Bodennetz sind DIESELBEN wie im Hauptfenster (gleiche
Funktionen, gleiche Einstellungen fuer sanfte Kamera und Nachlauf). Linke Taste gehoert dem Werkzeug."""
import math
import tkinter as tk

from hc import direct, render, smoothcam, viewcube
from hc import ui as U


class View3D(viewcube.ViewCubeMixin, smoothcam.SmoothCamMixin):
    # unveraendert vom Hauptfenster
    _pivot_clamp = U.App._pivot_clamp
    _orbit_begin = U.App._orbit_begin
    _wheel_zoom = U.App._wheel_zoom

    def __init__(self, app, parent, pgl, mesh, plane):
        self.app, self.pgl, self.mesh, self.plane = app, pgl, mesh, plane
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
        lo, hi = self.mesh.box()
        return [min(float(v), 0.0) if i == 2 else float(v) for i, v in enumerate(lo)], [float(v) for v in hi]

    def _zoom_hit(self, o, d):
        h = self.mesh.ray(o, d)
        return None if h is None else tuple(float(v) for v in h[1])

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
        fit_camera(self.cam, *self.mesh.box())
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


def fit_camera(cam, mn, mx, fill=0.92):
    """Kamera so, dass der Kasten mn..mx aus der jetzigen Richtung das Bild fuellt (auch bei breiten oder hohen Fenstern)"""
    cam.target = [(float(mn[i]) + float(mx[i])) / 2 for i in range(3)]
    cam.update()
    pts = [(x, y, z) for x in (mn[0], mx[0]) for y in (mn[1], mx[1]) for z in (mn[2], mx[2])]
    tx, ty = cam.w / 2.0 * fill, cam.h / 2.0 * fill
    t = cam.target
    if cam.ortho:
        k = max(max(abs(sum((p[i] - t[i]) * cam.r[i] for i in range(3))) / tx, abs(sum((p[i] - t[i]) * cam.u[i] for i in range(3))) / ty) for p in pts)
        cam.dist = max(2.0, cam.k * k)
    else:
        d = 2.0
        for p in pts:
            v = [p[i] - t[i] for i in range(3)]
            x, y, z = (abs(sum(v[i] * a[i] for i in range(3))) for a in (cam.r, cam.u, (0, 0, 0)))
            z = sum(v[i] * cam.f[i] for i in range(3))
            d = max(d, cam.k * x / tx - z, cam.k * y / ty - z)
        cam.dist = d
    cam.update()
    return math.isfinite(cam.dist)
