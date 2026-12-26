# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Freundlicher Hinweis, der direkt an der Klickstelle aufgeht (seit 0.171.0).

Nutzer: „Besser wäre evtl. eine freundliche Info die aufploppt damit der nutzer nicht erst durch zufall nach unten links schaut um den
fehler zu sehen.“ - Karte in den Farben des Designs mit der kleinen Biene, Überschrift, Text und Tipps. Sie hält nichts auf: kein
eigener Fokus, nichts zu bestätigen. Sie geht von selbst zu (je länger der Text, desto später; nicht, solange die Maus darauf steht),
außerdem bei jedem Klick, mit Esc und beim Verschieben oder Verkleinern des Hauptfensters.

    zeige(app, titel, text, tipps=(), x=None, y=None, ms=None)     x, y: Stelle auf dem Bildschirm (ohne: Mauszeiger)
        zeile='...': Karte einer laufenden Rechnung (0.185.2) - bleibt stehen, bis zu() kommt, wandert mit dem Fenster; w.zeile = Text darunter
    zu(app)                                                       schließen (auch, wenn keine offen ist)
"""
import sys
import time
import tkinter as tk

from .i18n import T

BREITE = 370                       # Umbruch des Texts (144 dpi, UI-Größe 100 %; wächst mit)
ABSTAND = 26                       # so weit neben der Klickstelle: die Kante selbst bleibt sichtbar
MS_MIN, MS_MAX, MS_ZEICHEN = 6000, 16000, 60
SCHUTZ = 0.35                      # s: der Klick, der die Karte öffnet, schließt sie nicht gleich wieder


def offen(app):
    """Die offene Karte (Toplevel) oder None"""
    w = app.__dict__.get('_blase')
    try:
        return w if w is not None and w.winfo_exists() else None
    except tk.TclError:
        return None


def zu(app):
    w = app.__dict__.pop('_blase', None)
    if w is None:
        return
    try:
        if w.job is not None:
            w.after_cancel(w.job)
        w.destroy()
    except tk.TclError:
        pass


def _wache(app):
    """Klick, Esc, Verschieben und Verkleinern des Hauptfensters schließen die Karte (einmal je Fenster angemeldet)."""
    if app.__dict__.get('_blase_wache'):
        return
    app._blase_wache = True

    def klick(_e):
        w = offen(app)
        if w is not None and w.zeile is None and time.perf_counter() - w.seit > SCHUTZ:
            zu(app)

    def lage(e):
        w = offen(app)
        if w is not None and e.widget is app and (app.winfo_rootx(), app.winfo_rooty()) != w.ort:
            if w.zeile is None:
                zu(app)
                return
            ort = app.winfo_rootx(), app.winfo_rooty()                             # laufende Rechnung: die Karte wandert mit
            w.geometry('+%d+%d' % (w.winfo_x() + ort[0] - w.ort[0], w.winfo_y() + ort[1] - w.ort[1]))
            w.ort = ort
    app.bind('<ButtonPress>', klick, add='+')
    app.bind('<MouseWheel>', klick, add='+')
    app.bind('<Escape>', lambda _e: zu(app) if getattr(offen(app), 'zeile', None) is None else None, add='+')
    app.bind('<Configure>', lage, add='+')
    app.bind('<Unmap>', lambda e: zu(app) if e.widget is app else None, add='+')


def _anbinden(app, w):
    """Die Karte dem Hauptfenster zuordnen: Sie liegt dann immer davor, auch wenn es nach vorn geholt wird. (Tk tut das bei Fenstern ohne
    Rahmen trotz transient() nicht: Ein Klick ins Hauptfenster legte die Karte dahinter, gemessen 0.185.2.)"""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        u = ctypes.WinDLL('user32')
        fn = getattr(u, 'SetWindowLongPtrW', u.SetWindowLongW)
        fn.restype, fn.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        fn(int(w.frame(), 16), -8, int(app.frame(), 16))                          # GWLP_HWNDPARENT
    except Exception:  # noqa
        pass


def zeige(app, titel, text, tipps=(), x=None, y=None, ms=None, zeile=None):
    """-> die Karte (Toplevel) oder None. titel, text, tipps: deutsch, werden übersetzt."""
    from . import ui
    zu(app)
    try:
        if x is None or y is None:
            x, y = app.winfo_pointerxy()
        px = lambda n: ui.px(app, n)                                               # noqa: E731
        titel, text, tipps = T(titel), T(text), [T(t) for t in tipps if t]
        G, F, MU = ui.PANEL2, ui.FG, ui.MUTED
        w = tk.Toplevel(app)
        w.withdraw()
        w.overrideredirect(True)
        w.transient(app)
        w.configure(bg=ui.HONEY)
        w.job, w.seit, w.ort, w.zeile = None, time.perf_counter(), (app.winfo_rootx(), app.winfo_rooty()), None
        w.titel, w.text, w.tipps = titel, text, tipps                              # (für Tests)
        r = px(2)
        box = tk.Frame(w, bg=G, padx=px(12), pady=px(10))
        box.pack(padx=r, pady=r)
        merk = app.__dict__.setdefault('_blase_bild', {})                          # (nur einmal laden)
        if px(74) not in merk:
            merk[px(74)] = ui.asset_image('biene_hinweis.png', height=px(74))
        bild = merk[px(74)]
        if bild is not None:
            lb = tk.Label(box, image=bild, bg=G, bd=0)
            lb.grid(row=0, column=0, rowspan=2, sticky='n', padx=(0, px(12)))
        rechts = tk.Frame(box, bg=G)
        rechts.grid(row=0, column=1, sticky='nw')
        tk.Label(rechts, text=titel, bg=G, fg=ui.ACCTXT, font=ui.FONT_B, anchor='w', justify='left', wraplength=px(BREITE)).pack(fill='x')
        if text:
            tk.Label(rechts, text=text, bg=G, fg=F, font=ui.FONT, anchor='w', justify='left', wraplength=px(BREITE)).pack(
                fill='x', pady=(px(2), 0))
        for t in tipps:
            z = tk.Frame(rechts, bg=G)
            z.pack(fill='x', pady=(px(5), 0))
            tk.Label(z, text='➜', bg=G, fg=MU, font=ui.FONT).pack(side='left', anchor='n')
            tk.Label(z, text=t, bg=G, fg=F, font=ui.FONT, anchor='w', justify='left', wraplength=px(BREITE - 24)).pack(
                side='left', fill='x', padx=(px(5), 0))
        if zeile is not None:
            w.zeile = tk.Label(rechts, text=zeile, bg=G, fg=MU, font=ui.FONT, anchor='w', justify='left')
            w.zeile.pack(fill='x', pady=(px(5), 0))
        w.update_idletasks()
        b, h = w.winfo_reqwidth(), w.winfo_reqheight()
        ax, ay, ab, ah = ui.work_area(app)
        d = px(ABSTAND)
        nx = x + d if x + d + b <= ax + ab else x - d - b                          # rechts daneben, sonst links
        ny = y + d if y + d + h <= ay + ah else y - d - h                          # darunter, sonst darüber
        w.geometry('+%d+%d' % (max(ax, min(nx, ax + ab - b)), max(ay, min(ny, ay + ah - h))))
        ms = int(ms or max(MS_MIN, min(MS_MAX, MS_ZEICHEN * (len(titel) + len(text) + sum(map(len, tipps))))))

        def warte(n):
            if w.job is not None:
                w.after_cancel(w.job)
            w.job = w.after(n, lambda: zu(app) if offen(app) is w else None) if n else None
        if w.zeile is None:
            w.bind('<Enter>', lambda _e: warte(0))
            w.bind('<Leave>', lambda _e: warte(2500))
            w.bind('<ButtonPress>', lambda _e: zu(app))
            warte(ms)
        w.deiconify()
        _anbinden(app, w)
        w.lift()
        app._blase = w
        _wache(app)
        return w
    except tk.TclError:
        return None
