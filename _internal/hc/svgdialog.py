# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""SVG-Import-Dialog: 3D-Vorschau (frei drehbar), Detail 1-12, Hoehe, Groesse (mm), Skalierung (%), Anzahl der Objekte."""
import os
import tkinter as tk
from tkinter import ttk

from . import scene as sc
from . import svgimport as sv
from .i18n import T

PREV_W, PREV_H = 520, 480


class SvgImportDialog:
    def __init__(self, app, path, doc, defaults):
        from . import ui as U
        from .render import Camera
        self.U, self.app, self.path, self.doc = U, app, path, doc
        self.result = None
        self.orig = sv.original_size(doc)
        if self.orig[0] <= 0 or self.orig[1] <= 0:
            raise ValueError('Keine Flächen in der SVG-Datei gefunden')
        win = self.win = tk.Toplevel(app)
        win.title(T('SVG importieren'))
        win.configure(bg=U.PANEL)
        win.transient(app)
        win.resizable(False, False)
        left = tk.Frame(win, bg=U.PANEL)
        left.grid(row=0, column=0, padx=(12, 6), pady=12, sticky='n')
        _x0, _y0, aw, ah = U.work_area(app)                       # Vorschau nach dem Bildschirm (0.163.0; vorher fest 520 x 480)
        self.ph = int(max(PREV_H * U.ui_factor(app), min(ah * 0.6, ah - 260)))
        self.pw = int(max(PREV_W * U.ui_factor(app), min(self.ph * 1.08, aw * 0.6)))
        self.cv = tk.Canvas(left, width=self.pw, height=self.ph, bg=U.PANEL2, highlightthickness=1,
                            highlightbackground=U.LINE, cursor='fleur')
        self.cv.pack()
        tk.Label(left, text=T('Vorschau: ziehen = drehen, Mausrad = Zoom'), bg=U.PANEL, fg=U.MUTED, font=U.FONT).pack(
            anchor='w', pady=(4, 0))
        right = tk.Frame(win, bg=U.PANEL)
        right.grid(row=0, column=1, padx=(6, 12), pady=12, sticky='n')
        tk.Label(right, text=os.path.basename(path), bg=U.PANEL, fg=U.FG, font=U.FONT_H).pack(anchor='w')
        names = [s['name'] for s in doc.shapes]
        info = T('Objekte in der SVG: %d') % len(names)
        if doc.ignored:
            info += '   ' + (T('(%d ohne Fläche ignoriert)') % doc.ignored)
        tk.Label(right, text=info, bg=U.PANEL, fg=U.FG, font=U.FONT).pack(anchor='w', pady=(2, 0))
        shown = ', '.join(names[:12]) + (' ...' if len(names) > 12 else '')
        tk.Label(right, text=shown, bg=U.PANEL, fg=U.MUTED, font=U.FONT, wraplength=U.px(app, 300), justify='left').pack(anchor='w')
        tk.Label(right, text=T('Originalgröße: %.1f x %.1f mm') % self.orig, bg=U.PANEL, fg=U.MUTED, font=U.FONT).pack(
            anchor='w', pady=(2, 8))
        g = tk.Frame(right, bg=U.PANEL)
        g.pack(anchor='w')
        fmtv = lambda v: ('%.3f' % v).rstrip('0').rstrip('.')
        self.fmtv = fmtv
        self.v_detail = tk.StringVar(value=str(int(defaults.get('detail', 6))))
        self.v_h = tk.StringVar(value=fmtv(float(defaults.get('height', 1.0))))
        self.v_w = tk.StringVar(value=fmtv(self.orig[0]))
        self.v_d = tk.StringVar(value=fmtv(self.orig[1]))
        self.v_pct = tk.StringVar(value='100')
        self.lock = tk.BooleanVar(value=True)
        rows = (('Detail (Glätte 1-12)', self.v_detail), ('Höhe Z (mm)', self.v_h), ('Breite X (mm)', self.v_w),
                ('Länge Y (mm)', self.v_d), ('Skalierung (%)', self.v_pct))
        self.ents = {}
        for i, (lab, var) in enumerate(rows):
            tk.Label(g, text=T(lab), bg=U.PANEL, fg=U.FG, font=U.FONT).grid(row=i, column=0, padx=(0, 8), pady=3, sticky='w')
            e = ttk.Entry(g, textvariable=var, width=12)
            e.grid(row=i, column=1, pady=3, sticky='w')
            e.bind('<KeyRelease>', lambda ev, k=lab: self._edited(k))
            self.ents[lab] = e
        tk.Checkbutton(right, text=T('Proportional'), variable=self.lock, bg=U.PANEL, fg=U.FG, selectcolor=U.PANEL2,
                       activebackground=U.PANEL, activeforeground=U.FG, font=U.FONT).pack(anchor='w', pady=(6, 0))
        self.stat = tk.Label(right, text='', bg=U.PANEL, fg=U.MUTED, font=U.FONT, justify='left')
        self.stat.pack(anchor='w', pady=(8, 0))
        bf = tk.Frame(right, bg=U.PANEL)
        bf.pack(anchor='e', pady=(14, 0))
        U.Btn(bf, 'Abbrechen', self.close, '', app, padx=8).pack(side='left', padx=4)
        U.Btn(bf, 'Importieren', self.ok, '', app, padx=8, bg=U.HONEY, fg='#1b1b1b').pack(side='left', padx=4)
        win.bind('<Return>', lambda e: self.ok())
        win.bind('<Escape>', lambda e: self.close())
        self.cam = Camera()
        self.cam.set_size(self.pw, self.ph)
        self.cam.yaw, self.cam.pitch = -35.0, 48.0
        self.cam.ortho = False
        self.cv.bind('<ButtonPress-1>', self._down)
        self.cv.bind('<B1-Motion>', self._drag)
        self.cv.bind('<MouseWheel>', self._wheel)
        self._job = None
        self._photo = None
        self._drag0 = None
        self._objs = []
        win.update_idletasks()
        U.place_on_screen(win, app, 120, 60)
        self._fit = True
        self._schedule(0)
        win.protocol('WM_DELETE_WINDOW', self.close)

    # ------------------------------------------------------------------ Eingaben
    def _num(self, var, lo=1e-6):
        try:
            v = float(var.get().replace(',', '.'))
            return v if v > lo else None
        except ValueError:
            return None

    def _edited(self, which):
        o0, o1 = self.orig
        if which == 'Breite X (mm)' and self.lock.get():
            w = self._num(self.v_w)
            if w:
                self.v_d.set(self.fmtv(w / o0 * o1))
                self.v_pct.set(self.fmtv(w / o0 * 100))
        elif which == 'Länge Y (mm)' and self.lock.get():
            d = self._num(self.v_d)
            if d:
                self.v_w.set(self.fmtv(d / o1 * o0))
                self.v_pct.set(self.fmtv(d / o1 * 100))
        elif which == 'Skalierung (%)':
            p = self._num(self.v_pct)
            if p:
                self.v_w.set(self.fmtv(o0 * p / 100.0))
                self.v_d.set(self.fmtv(o1 * p / 100.0))
        elif which in ('Breite X (mm)', 'Länge Y (mm)'):
            w, d = self._num(self.v_w), self._num(self.v_d)
            if w and d:
                self.v_pct.set(self.fmtv(w / o0 * 100))
        self._schedule()

    def values(self):
        det = self._num(self.v_detail)
        h, w, d = self._num(self.v_h), self._num(self.v_w), self._num(self.v_d)
        if None in (det, h, w, d):
            return None
        return dict(detail=int(max(1, min(12, round(det)))), height=h, size=(w, d))

    # ------------------------------------------------------------------ Vorschau
    def _schedule(self, delay=220):
        if self._job:
            self.win.after_cancel(self._job)
        self._job = self.win.after(delay, self._render)

    def _render(self):
        self._job = None
        v = self.values()
        if v is None:
            self.stat.configure(text=T('Bitte gültige Werte größer 0 eingeben.'))
            return
        try:
            parts = sv.build_parts(self.doc, v['detail'], v['height'], v['size'])
        except Exception as ex:  # noqa
            self.stat.configure(text=str(ex))
            return
        self._objs = [sc.mesh_from_array(A, col, name) for name, col, A in parts]
        tri = sum(len(A) for _n, _c, A in parts)
        self.stat.configure(text=T('%d Teile, %d Dreiecke') % (len(parts), tri))
        if self._fit and self._objs:
            mn = [min(o.aabb()[0][i] for o in self._objs) for i in range(3)]
            mx = [max(o.aabb()[1][i] for o in self._objs) for i in range(3)]
            self.cam.fit(mn, mx)
            self._fit = False
        self._draw()

    def _draw(self):
        from . import render
        if not self._objs:
            return
        app = self.app
        self.cam.update()
        img = None
        if app.gpu is not None:
            try:
                img = app.gpu.render(self.cam, self._objs, set(), None, 10, grid=False, gizmo=False,
                                     bg=self.U.PANEL2)
            except Exception:  # noqa
                img = None
        if img is None:
            app.renderer.hole_alpha = 255
            img = app.renderer.render_pil(self.cam, self._objs, set(), 0, 10, ss=1, grid=False, gizmo=False,
                                          bg=self.U.PANEL2)
        self._photo = render.ImageTk.PhotoImage(img)
        self.cv.delete('all')
        self.cv.create_image(0, 0, anchor='nw', image=self._photo)

    def _down(self, e):
        self._drag0 = (e.x, e.y)

    def _drag(self, e):
        if self._drag0 is None:
            return
        self.cam.yaw -= (e.x - self._drag0[0]) * 0.5
        self.cam.pitch += (e.y - self._drag0[1]) * 0.5
        self._drag0 = (e.x, e.y)
        self._draw()

    def _wheel(self, e):
        self.cam.dist *= 0.9 ** (e.delta / 120.0)
        self._draw()

    # ------------------------------------------------------------------ Ende
    def ok(self):
        v = self.values()
        if v is None:
            from tkinter import messagebox
            messagebox.showerror(T('SVG importieren'), T('Bitte gültige Werte größer 0 eingeben.'), parent=self.win)
            return
        self.result = v
        self.close()

    def close(self):
        if self._job:
            try:
                self.win.after_cancel(self._job)
            except Exception:  # noqa
                pass
        try:
            self.win.destroy()
        except Exception:  # noqa
            pass


def ask(app, path, doc, defaults):
    d = SvgImportDialog(app, path, doc, defaults)
    d.win.grab_set()
    app.wait_window(d.win)
    return d.result
