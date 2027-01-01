# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Knöpfe des Generator-Fensters und die große Licht-Ansicht (braucht Tk, wird erst beim Drücken geladen)."""
import tkinter as tk

from hc import i18n, preview3d as p3
from hc import mechgen as mg
from hc.i18n import T
from hc.vasemode import IMG_TYPES

from . import gen


def bild_waehlen(app):
    """Ein Bild oder mehrere wählen; danach öffnet sich "Bild bearbeiten" nicht von selbst: Das Ergebnis steht ja schon in der Vorschau"""
    from tkinter import filedialog
    t = app._mech_win
    if t is None:
        return
    p = filedialog.askopenfilenames(parent=t.win, title=T('Bild für das Lithophan wählen'), initialdir=app._work_dir() if hasattr(app, '_work_dir') else None,
                                    filetypes=[(T('Bilder'), IMG_TYPES), (T('Alle Dateien'), '*.*')])
    if p:
        nimm(app, list(p))


def nimm(app, pfade):
    t = app._mech_win
    try:
        app._mech_def = mg.with_image(app._mech_def, pfade if len(pfade) > 1 else pfade[0])
    except mg.MechError as ex:
        t.error(i18n.T(str(ex)))
        return False
    if getattr(app, '_vimg_win', None) is not None:
        app._vimg_close(True)
    app._mech_touch(True)
    return True


def bild_bearbeiten(app):
    app.vase_img_edit()


# ------------------------------------------------------------------ große Ansicht
class Gross:
    """Das leuchtende Stück in einem eigenen, frei ziehbaren Fenster: Maus dreht, Rad zoomt. Folgt dem Generator-Fenster von selbst."""

    def __init__(self, app, t):
        from hc import ui
        self.app, self.t = app, t
        self.yaw, self.pitch, self.zoom = t.pv['yaw'], t.pv['pitch'], 1.0
        self.stand = self.job = self.drag = None
        w = self.win = tk.Toplevel(t.win)
        w.title(T('So sieht es mit Licht aus'))
        w.configure(bg=ui.PANEL)
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        b, h = min(1100, sw - 120), min(820, sh - 160)
        w.geometry('%dx%d+%d+%d' % (b, h, (sw - b) // 2, (sh - h) // 3))
        w.minsize(360, 300)
        w.transient(t.win)
        zeile = tk.Frame(w, bg=ui.PANEL)
        zeile.pack(side='bottom', fill='x', padx=10, pady=8)
        self.kn = {}
        for i, (k, v, text) in enumerate([('room', 'dark', 'Dunkel'), ('room', 'dusk', 'Abend'), ('room', 'day', 'Tag'), ('lamp', 'warm', 'Warm'), ('lamp', 'neutral', 'Neutral'), ('lamp', 'cold', 'Kalt')]):
            kn = ui.Btn(zeile, text, lambda k=k, v=v: self.setze(k, v), text, app, bg=ui.PANEL2, pady=4, font=('Segoe UI', 10), highlightthickness=1, highlightbackground=ui.LINE)
            kn.pack(side='left', padx=(18 if i == 3 else 2, 2))
            self.kn[k, v] = kn
        ui.Btn(zeile, 'Schließen', self.zu, 'Schließen', app, bg=ui.PANEL2, pady=4, font=('Segoe UI', 10), highlightthickness=1, highlightbackground=ui.LINE).pack(side='right', padx=2)
        tk.Label(zeile, text=T('Maus: drehen · Rad: näher'), bg=ui.PANEL, fg=ui.MUTED, font=('Segoe UI', 9)).pack(side='right', padx=12)
        self.bild = tk.Label(w, bg='#0b0d11', bd=0, cursor='fleur')
        self.bild.pack(fill='both', expand=True)
        self.r = p3.Preview(getattr(app, 'gpu', None))
        self.bild.bind('<Button-1>', lambda e: setattr(self, 'drag', (e.x, e.y, self.yaw, self.pitch)))
        self.bild.bind('<B1-Motion>', self.dreh)
        self.bild.bind('<MouseWheel>', self.rad)
        w.bind('<MouseWheel>', self.rad)
        w.bind('<Escape>', lambda e: self.zu())
        w.protocol('WM_DELETE_WINDOW', self.zu)
        w.bind('<Destroy>', lambda e: self.zu() if e.widget is w else None)     # geht mit dem Generator-Fenster zu
        self.folgen()

    def setze(self, k, v):
        if self.app._mech_win is self.t:
            self.app._mech_set(k, v, True)
            self.folgen(False)

    def dreh(self, e):
        if self.drag:
            x, y, a, b = self.drag
            self.yaw = a + (e.x - x) * 0.4
            self.pitch = max(-89.0, min(89.0, b + (e.y - y) * 0.4))
            self.male()

    def rad(self, e):
        self.zoom = max(0.4, min(8.0, self.zoom * (1.12 if e.delta > 0 else 1 / 1.12)))
        self.male()
        return 'break'

    def folgen(self, weiter=True):
        """Fünfmal in der Sekunde nachsehen, ob sich am Stück, am Licht oder an der Fenstergröße etwas geändert hat"""
        if self.app._mech_win is not self.t:
            return self.zu()
        d = self.app._mech_def
        L = (self.t.pv['scene'] or {}).get('leuchten')
        neu = (id(L), d['lamp'], d['room'], d['power'], self.bild.winfo_width(), self.bild.winfo_height())
        if neu != self.stand and L is not None:
            self.stand = neu
            for (k, v), b in self.kn.items():
                b.set_active(d[k] == v)
            self.male()
        if weiter and self.win is not None:
            self.job = self.win.after(200, self.folgen)

    def male(self):
        from PIL import ImageTk
        L = (self.t.pv['scene'] or {}).get('leuchten')
        w, h = self.bild.winfo_width(), self.bild.winfo_height()
        if L is None or w < 20 or h < 20:
            return
        self.pil = self.r.glow(L, w, h, self.yaw, self.pitch, self.zoom, **gen.licht(self.app._mech_def))
        self.tk = ImageTk.PhotoImage(self.pil)
        self.bild.configure(image=self.tk)

    def zu(self):
        if self.win is None:
            return
        w, self.win = self.win, None
        try:
            if self.job is not None:
                w.after_cancel(self.job)
        except tk.TclError:
            pass
        self.r.release()
        try:
            w.destroy()
        except tk.TclError:
            pass
        if getattr(self.app, '_lt_gross', None) is self:
            self.app._lt_gross = None


def gross_zeigen(app):
    t = app._mech_win
    if t is None or t.pv is None:
        return
    g = getattr(app, '_lt_gross', None)
    if g is not None and g.win is not None:
        g.win.lift()
        return
    app._lt_gross = Gross(app, t)
