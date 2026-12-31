# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Zerschneider" (seit 0.134.0) - wie Blender "Bisect", aber auch mit Freihand; Rechnung: hc.cutter.

Nutzer: "Ein objekt selektiert und auf zerschneider gedrückt, öffnet den zerschneider editor", "Das vorschaufenster sollte wie
beim svg generator recht groß sein", "+ Mehr Fasetten / - Weniger Fasetten ... Darüber vielleicht eine anzeige wieviele
fasetten es schon gibt, evtl mit einer warnung", "einen 3d würfel wie in unserem editor", "Wir schneiden immer von der sicht
aus die wir gerade haben ... Alles wird durchgehend dann abgeschnitten ... freihand und linie. Bei freihand ... "Glätten"",
"entfernen der einen oder anderen hälfte", "Schnitt setzen" ... "Schnitt ausführen" ... "Wir verlassen dann aber nicht den
editor", "das ganze immer geschlossen".

Bedienung: links die grosse Vorschau (ziehen = drehen, Mausrad = Zoom, rechte Maustaste = verschieben, Wuerfel unten links:
Klick = gerade Ansicht). "Schnitt setzen" schaltet das Zeichnen ein: Linie = ziehen (Umschalt/Strg: 15-Grad-Schritte),
Freihand = mit gedrueckter Maustaste zeichnen (Ende am Anfang = Form ausstechen). Danach zeigt die Vorschau die beiden Seiten
blau und orange; "Schnitt ausführen" entfernt die gewaehlte Seite (oder behaelt beide als eigene Teile) und bleibt im Fenster.
"Übernehmen" ersetzt das Objekt im Entwurf (ein Rueckgaengig-Schritt), "Abbrechen" verwirft alles."""
import math
import time
import tkinter as tk
from types import SimpleNamespace

import numpy as np

from . import aero
from . import cutter as ct
from . import hollow as hw
from . import viewcube as vcube
from .i18n import T

CV_W, CV_H = 920, 680             # Vorschau (gross wie beim SVG Generator)
COL_A, COL_B = '#3b82f6', '#f08c2a'   # Seite A blau, Seite B orange
PART_COLS = ('#9aa0ab', '#6fb36a', '#c77dd6', '#d9b23c', '#4fb3b3', '#d0654f')
DRAG_DEG = 0.45                   # Grad je Bildpunkt beim Drehen
ZOOM_MIN, ZOOM_MAX = 0.15, 25.0
TURN_MS = 260                     # Schwenk nach einem Klick auf den Wuerfel
KEEPS = (('a', 'Orange entfernen'), ('b', 'Blau entfernen'), ('both', 'Beide behalten'))
EDIT_RING = 46.0                  # "Letzten Schnitt bearbeiten": Ring zum Drehen (Bildpunkte um die Mitte des Strichs)


def mf_union(parts):
    return parts[0] if len(parts) == 1 else hw.mf.Manifold.batch_boolean(parts, hw.mf.OpType.Add)


class CutterMixin:
    def _cut_init(self):
        self._cut_win = None

    def cmd_cutter(self):
        """Knopf "Zerschneider": Fenster fuer das gewaehlte Objekt (genau eins, kein Loch, geschlossen)."""
        if self._cut_win is not None:
            try:
                self._cut_win.win.lift()
                self._cut_win.win.focus_force()
            except tk.TclError:
                self._cut_win = None
            return self._cut_win
        if len(self.sel) != 1 or self.sel[0].hole:
            self.nein('Zerschneider: zuerst genau ein Objekt wählen (kein Loch)')
            return None
        o = self.sel[0]
        try:
            M = hw.manifold_of(o)
        except hw.HollowError as ex:
            self.hint('Zerschneider: ' + T(str(ex)))
            return None
        for closer in ('_hollow_close', '_lid_close', '_mold_close', '_negmold_close', '_flatbox_close', '_stamp_close', '_valve_close'):
            f = getattr(self, closer, None)                      # andere Werkzeug-Fenster schliessen (wie die Gussformen)
            if f is not None:
                try:
                    f()
                except Exception:   # noqa - Fenster schon zu
                    pass
        self._cut_win = CutterEditor(self, o, M)
        if getattr(self, 'b_cut', None) is not None:
            self.b_cut.set_active(True)
        return self._cut_win

    def _cut_closed(self):
        self._cut_win = None
        if getattr(self, 'b_cut', None) is not None:
            self.b_cut.set_active(False)

    def cut_replace(self, o, parts, color, pins=()):
        """Das Objekt durch die Teile ersetzen (ein Rueckgaengig-Schritt). Ein Teil: gleicher Name; mehrere: "Name 1", "Name 2"...
        -> neue Objekte"""
        from . import scene as sc
        if o not in self.objs:
            return []
        self.push_undo()
        i = self.objs.index(o)
        made = []
        for n, M in enumerate(parts):
            x = sc.mesh_from_array(hw.arrays_of(M), color, o.name if len(parts) == 1 else '%s %d' % (o.name, n + 1))
            x.hidden, x.locked = o.hidden, o.locked
            made.append(x)
        old = o.base_polys() if hasattr(o, 'base_polys') else None
        self.objs[i:i + 1] = made
        if old is not None and hasattr(self, '_gpu_forget'):
            try:
                self._gpu_forget(old)
            except Exception:   # noqa
                pass
        if pins:                                                 # Passstifte stehend neben den Teilen (zum Drucken)
            b = np.array([M.bounding_box() for M in parts], dtype=np.float64)
            x, y0, z0 = b[:, 3].max() + 8.0, b[:, 1].min(), b[:, 2].min()
            for n, p in enumerate(pins):
                S = ct.pin_solid(p['o'], p['half'])
                w = p['o']['size'] + 4.0
                S = S.translate((x + w / 2.0 + (n // 4) * w, y0 + w / 2.0 + (n % 4) * w, z0))
                x_ = sc.mesh_from_array(hw.arrays_of(S), '#2f9e8f', '%s Passstift %d' % (o.name, n + 1))
                self.objs.insert(i + len(made), x_)
                made.append(x_)
        self.sel = list(made)
        self._selection_changed()
        self.request_redraw()
        return made


class CutterEditor:
    def __init__(self, app, obj, M):
        from . import preview3d as p3
        from . import ui
        self.app, self.ui, self.obj = app, ui, obj
        self.color = obj.color if isinstance(obj.color, str) else PART_COLS[0]
        self.parts = [M]
        self.vol0 = M.volume()
        self.undo = []
        self.pending = None               # gesetzter Schnitt: dict(res=[(A, B)], cs, pts, closed)
        self.drawing = False              # "Schnitt setzen" an: linke Maus zeichnet
        self.stroke = []                  # Bildpunkte des Strichs, der gerade entsteht
        self.mode = 'line'
        self.keep = 'both'
        self.smooth_on = tk.BooleanVar(value=True)
        self.smooth_n = tk.IntVar(value=2)
        self.through_on = tk.BooleanVar(value=True)   # "Durchgehender Schnitt" (seit 0.134.3): aus = nur entlang des Gezeichneten
        self._floor_c = None
        self.simp = 0                     # wie oft "Weniger Facetten" (Fehlergrenze verdoppelt sich)
        self.changed = False
        self.pins = []                    # Passstifte (seit 0.134.0): dict(pos, n, u, v, half, o)
        self.editing = False              # "Letzten Schnitt bearbeiten": Linie verschieben, drehen, Enden ziehen
        self.pin_on = tk.BooleanVar(value=False)
        self.pin_opts = ct.pin_norm({})
        self._items = {}
        self._photo = None
        self._cube_photo = None
        self._job = None
        self._anim = None
        self._drag = None
        self._hot = None
        self.pv = p3.Preview(getattr(app, 'gpu', None))
        b = np.asarray(M.bounding_box(), dtype=np.float64)
        self.target = (b[:3] + b[3:]) / 2.0
        self.rad = max(1.0, float(np.linalg.norm(b[3:] - b[:3])) / 2.0)
        self.cw, self.ch = CV_W, CV_H                            # Vorschau: waechst mit dem Fenster (0.163.0)
        self.s0 = min(CV_W, CV_H) / (2.3 * self.rad)
        cam = getattr(app, 'cam', None)                          # "von der Sicht aus, die wir gerade haben": wie die Hauptansicht
        try:
            self.yaw, self.pitch = ct.preview_yaw(float(cam.yaw)), max(-90.0, min(90.0, float(cam.pitch)))
        except (AttributeError, TypeError, ValueError):
            self.yaw, self.pitch = ct.preview_yaw(-90.0), 0.0      # sonst von vorn (wie "VORN" am Wuerfel)
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        P, F, MU = ui.PANEL, ui.FG, ui.MUTED
        w = self.win = tk.Toplevel(app)
        w.title(T('Zerschneider'))
        w.configure(bg=P)
        w.transient(app)
        w.resizable(True, True)                                  # 0.163.0: veraenderbar, die Vorschau waechst mit
        w.grid_columnconfigure(0, weight=1)
        w.grid_rowconfigure(0, weight=1)
        self._rs_job = self._sz_job = None
        w.protocol('WM_DELETE_WINDOW', self.cmd_cancel)
        from .hollowmode import _aero_mapped
        w.bind('<Map>', _aero_mapped, add='+')                   # Aero: gestreckte Knoepfe beim Einblenden nachziehen
        w.bind('<Escape>', lambda e: self.cmd_escape())
        w.bind('<Return>', lambda e: self.cmd_execute())
        w.bind('<Control-z>', lambda e: self.cmd_undo())
        # ---- links: Vorschau
        self.cv = tk.Canvas(w, width=self.cw, height=self.ch, bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE,
                            takefocus=1, cursor='fleur')
        self.cv.grid(row=0, column=0, padx=(12, 6), pady=12, sticky='nsew')
        self.img_id = self.cv.create_image(0, 0, anchor='nw')
        self.cube_id = self.cv.create_image(vcube.MARGIN, self.ch - vcube.MARGIN - vcube.SIZE, anchor='nw')
        self.line_id = self.cv.create_line(0, 0, 0, 0, fill='#ffd24a', width=2, state='hidden', capstyle='round', joinstyle='round')
        self.tip_id = self.cv.create_text(12, 12, anchor='nw', fill=ui.FG, font=ui.FONT_B, text='')
        self.e_line = self.cv.create_line(0, 0, 0, 0, fill='#ffd24a', width=2, state='hidden', dash=(6, 3))
        self.e_ring = self.cv.create_oval(0, 0, 0, 0, outline='#ffd24a', width=2, state='hidden')
        self.e_move = self.cv.create_oval(0, 0, 0, 0, fill='#ffd24a', outline='#1b1d23', state='hidden')
        self.e_ends = [self.cv.create_rectangle(0, 0, 0, 0, fill='#ffd24a', outline='#1b1d23', state='hidden') for _ in range(2)]
        for ev, fn in (('<ButtonPress-1>', self._press), ('<B1-Motion>', self._motion1), ('<ButtonRelease-1>', self._release),
                       ('<ButtonPress-3>', self._pan_press), ('<B3-Motion>', self._pan_move), ('<MouseWheel>', self._wheel),
                       ('<Motion>', self._hover)):
            self.cv.bind(ev, fn)
        # ---- rechts: Einstellungen
        # rechts: Kopf und Fuss fest, dazwischen die Einstellungen mit Bildlauf (seit 0.134.1, Nutzer: "ich kann wenn ich Passstifte
        # aktiviert habe, nicht mehr übernehmen" - das Fenster ragte unter den Bildschirm)
        outer = self.right = tk.Frame(w, bg=P, width=452, height=self.ch + 2)
        outer.grid(row=0, column=1, padx=(6, 14), pady=12, sticky='ns')
        outer.pack_propagate(False)
        head = tk.Frame(outer, bg=P)
        head.pack(side='top', fill='x')
        tk.Label(head, text=T('Zerschneider'), bg=P, fg=F, font=('Segoe UI', 13, 'bold')).pack(side='left')
        ui.Btn(head, '✕', self.cmd_cancel, 'Schließen, ohne etwas zu ändern', app, padx=8, pady=2).pack(side='right')
        tk.Label(outer, text=obj.name, bg=P, fg=MU, font=ui.FONT, anchor='w').pack(side='top', fill='x', pady=(0, 4))
        self.foot = tk.Frame(outer, bg=P)
        self.foot.pack(side='bottom', fill='x', pady=(8, 0))
        mid = tk.Frame(outer, bg=P)
        mid.pack(side='top', fill='both', expand=True)
        self.set_cv = tk.Canvas(mid, bg=P, highlightthickness=0, bd=0, width=426)
        from .hollowmode import aero_head, aero_sb, aero_scale, theme_follow
        # Bildlaufleiste: Hell/Dunkel tk.Scrollbar wie bisher, Aero ttk (hell gestaltet); nach einem Designwechsel getauscht
        self.set_sb = aero_sb(mid, [(self.set_cv, 'y')], keep=lambda sb: setattr(self, 'set_sb', sb), orient='vertical',
                              command=self.set_cv.yview)
        self.set_cv.pack(side='left', fill='both', expand=True)
        right = self.body = tk.Frame(self.set_cv, bg=P)
        self._body_win = self.set_cv.create_window(0, 0, anchor='nw', window=right, width=420)
        right.bind('<Configure>', lambda e: self._body_fit())
        w.bind('<MouseWheel>', self._body_wheel)

        def section(title):
            # flach wie bisher (Honig, gestreckt, pady (10, 2)); Aero (0.140.0): Aqua-Band wie in den Generator-Fenstern - auch
            # nach einem Designwechsel bei offenem Fenster
            aero_head(right, T(title), ui, pady=(10, 2), flat_fg='HONEY', flat_pady=(10, 2))

        def hint(text):
            lab = tk.Label(right, text=T(text), bg=P, fg=MU, font=ui.FONT, anchor='w', justify='left', wraplength=int(320 * self.ui.ui_factor(self.app)))
            lab.pack(fill='x')
            return lab

        section('Ansicht')
        row = tk.Frame(right, bg=P)
        row.pack(fill='x')
        fv = getattr(app, 'floor_var', None)                     # wie im Hauptfenster (Ansicht > Bodengitter), Vorgabe an
        self.grid_on = tk.BooleanVar(value=bool(fv.get()) if fv is not None else True)
        self.facets_on = tk.BooleanVar(value=False)
        for var, lab in ((self.grid_on, 'Bodengitter'), (self.facets_on, 'Facetten sichtbar')):
            tk.Checkbutton(row, text=T(lab), variable=var, command=lambda: self.redraw(now=True), bg=P, fg=F, selectcolor=ui.PANEL2,
                           activebackground=P, activeforeground=F, font=ui.FONT, anchor='w').pack(side='left', padx=(0, 12))
        section('Facetten')
        self.l_tris = tk.Label(right, text='', bg=P, fg=F, font=ui.FONT_B, anchor='w')
        self.l_tris.pack(fill='x')
        self.l_warn = tk.Label(right, text='', bg=P, fg='#e05a4a', font=ui.FONT, anchor='w', justify='left', wraplength=int(320 * self.ui.ui_factor(self.app)))
        self.l_warn.pack(fill='x')
        row = tk.Frame(right, bg=P)
        row.pack(fill='x', pady=(4, 2))
        self.b_more = ui.Btn(row, '+ Mehr Facetten', self.cmd_more, 'Jedes Dreieck in vier teilen - die Form bleibt gleich', app,
                             padx=10, pady=4)
        self.b_more.pack(side='left')
        self.b_less = ui.Btn(row, '− Weniger Facetten', self.cmd_less, 'Ausdünnen, ohne die Form sichtbar zu ändern', app,
                             padx=10, pady=4)
        self.b_less.pack(side='left', padx=(6, 0))
        hint('Für den Schnitt nicht nötig: er rechnet exakt, auch bei groben Netzen.')
        section('Schnitt')
        row = tk.Frame(right, bg=P)
        row.pack(fill='x', pady=(2, 2))
        self.b_line = ui.Btn(row, 'Linie', lambda: self.set_mode('line'), 'Gerader Schnitt durch das ganze Objekt', app,
                             padx=12, pady=4)
        self.b_line.pack(side='left')
        self.b_free = ui.Btn(row, 'Freihand', lambda: self.set_mode('free'), 'Schnitt entlang einer frei gezeichneten Linie', app,
                             padx=12, pady=4)
        self.b_free.pack(side='left', padx=(6, 0))
        # Nutzer: "Durchgehender Schnitt = wäre genau das was wir jetzt haben. Ist es deaktiviert, wird nur da geschnitten, wo
        # sich die linie/das gezeichnete befindet, auf sicht aber durch" / "nach hinten durchgezogen ... nicht nach unten oder
        # zur seite"
        self.cb_through = tk.Checkbutton(right, text=T('Durchgehender Schnitt'), variable=self.through_on,
                                         command=self._through_changed, bg=P, fg=F, selectcolor=ui.PANEL2, activebackground=P,
                                         activeforeground=F, font=ui.FONT, anchor='w')
        self.cb_through.pack(fill='x', pady=(4, 0))
        row = tk.Frame(right, bg=P)
        row.pack(fill='x', pady=(4, 0))
        self.cb_smooth = tk.Checkbutton(row, text=T('Glätten'), variable=self.smooth_on, bg=P, fg=F, selectcolor=ui.PANEL2,
                                        activebackground=P, activeforeground=F, font=ui.FONT, anchor='w')
        self.cb_smooth.pack(side='left')
        tk.Label(row, text=T('Stärke'), bg=P, fg=MU, font=ui.FONT).pack(side='left', padx=(12, 4))
        self.sc_smooth = tk.Scale(row, from_=1, to=5, orient='horizontal', variable=self.smooth_n, showvalue=True, length=ui.px(app, 120),
                                  bg=P, fg=F, troughcolor=ui.PANEL2, highlightthickness=0, bd=0, font=ui.FONT)
        self.sc_smooth.pack(side='left')
        aero_scale(self.sc_smooth)                               # Aero: Glasrinne, heller Schieber (Hell/Dunkel: unveraendert)
        self.b_set = ui.Btn(right, 'Schnitt setzen', self.cmd_set, 'Zeichnen einschalten: der Schnitt kommt aus der aktuellen Sicht',
                            app, padx=12, pady=6, font=ui.FONT_B)
        self.b_set.pack(fill='x', pady=(8, 2))
        self.b_edit = ui.Btn(right, 'Letzten Schnitt bearbeiten', self.cmd_edit,
                             'Linie verschieben, drehen oder ihre Enden ziehen - auch nach „Schnitt ausführen“', app, padx=12, pady=4)
        self.b_edit.pack(fill='x', pady=(2, 2))
        self.l_how = hint('')
        section('Was soll weg?')
        row = tk.Frame(right, bg=P)
        row.pack(fill='x', pady=(2, 2))
        self.b_keep = {}
        for k, lab in KEEPS:
            b = ui.Btn(row, lab, lambda k=k: self.set_keep(k), '', app, padx=8, pady=4)
            b.pack(side='left', padx=(0, 6))
            self.b_keep[k] = b
        # Passstifte (seit 0.134.0, Nutzer: "standartmäßig ausgeblendet. Bei aktivierung ... form und größe ... Die länge auch,
        # sollte aber immer einen gewissen abstand zur außenwand haben") - nur bei "Beide behalten"
        self.f_pin = tk.Frame(right, bg=P)
        self.cb_pin = tk.Checkbutton(self.f_pin, text=T('Passstifte'), variable=self.pin_on, command=self._pin_toggle, bg=P, fg=F,
                                     selectcolor=ui.PANEL2, activebackground=P, activeforeground=F, font=ui.FONT, anchor='w')
        self.cb_pin.pack(fill='x')
        self.f_pinopt = tk.Frame(self.f_pin, bg=P)
        row = tk.Frame(self.f_pinopt, bg=P)
        row.pack(fill='x', pady=(0, 2))
        self.b_pshape = {}
        for k, lab in ct.PIN_SHAPES:
            b = ui.Btn(row, lab, lambda k=k: self._pin_set('shape', k), '', app, padx=8, pady=3)
            b.pack(side='left', padx=(0, 6))
            self.b_pshape[k] = b
        self.v_pin = {}
        for key, lab in (('size', 'Größe (mm)'), ('length', 'Länge (mm)'), ('clr', 'Spiel (mm)'), ('count', 'Anzahl'),
                         ('wall', 'Wand mindestens (mm)')):
            row = tk.Frame(self.f_pinopt, bg=P)
            row.pack(fill='x', pady=1)
            tk.Label(row, text=T(lab), bg=P, fg=F, font=ui.FONT, width=20, anchor='w').pack(side='left')
            var = tk.StringVar(value=self._pin_fmt(key))
            ent = tk.Entry(row, textvariable=var, width=8, bg=ui.PANEL2, fg=F, insertbackground=F, relief='flat', font=ui.FONT,
                           highlightthickness=1, highlightbackground=ui.LINE)
            ent.pack(side='left')
            ent.bind('<FocusOut>', lambda e, k=key: self._pin_entry(k))
            ent.bind('<Return>', lambda e, k=key: self._pin_entry(k))
            self.v_pin[key] = (var, ent)
        tk.Label(self.f_pinopt, text=T('Nur beim geraden Schnitt (Linie). Die Stifte druckt man einzeln stehend, beide Teile bekommen '
                                       'Löcher. Zu lange Stifte werden gekürzt, damit um jedes Loch überall die Wand bleibt.'),
                 bg=P, fg=MU, font=ui.FONT, anchor='w', justify='left', wraplength=int(320 * self.ui.ui_factor(self.app))).pack(fill='x')
        self.b_exec = ui.Btn(right, 'Schnitt ausführen', self.cmd_execute, 'Den gesetzten Schnitt ausführen - das Fenster bleibt offen',
                             app, bg=ui.HONEY, fg='#1b1d23', padx=12, pady=7, font=ui.FONT_B)
        self.b_exec.pack(fill='x', pady=(10, 2))
        self.b_undo = ui.Btn(right, 'Rückgängig', self.cmd_undo, 'Den letzten Schritt im Zerschneider zurücknehmen (Strg+Z)', app,
                             padx=12, pady=4)
        self.b_undo.pack(fill='x', pady=(2, 2))
        # Hinweise im festen Fuß (seit 0.134.3): vorher unten im Bildlauf - "kein Platz für den Passstift" sah man nicht
        foot = self.foot
        fmsg = tk.Frame(foot, bg=P)
        fmsg.pack(side='top', fill='x')
        self.l_err = tk.Label(fmsg, text='', bg=P, fg='#e05a4a', font=ui.FONT, anchor='w', justify='left', wraplength=ui.px(app, 340))
        self.l_err.pack(fill='x')
        self.l_info = tk.Label(fmsg, text='', bg=P, fg=F, font=ui.FONT, anchor='nw', justify='left', wraplength=ui.px(app, 340))
        self.l_info.pack(fill='x')
        self.b_shift = ui.Btn(fmsg, 'Schnitt verschieben', self.cmd_shift,
                              'Den gesetzten Schnitt parallel dorthin schieben, wo die Passstifte Platz haben', app, padx=10, pady=4)
        fb = tk.Frame(foot, bg=P)
        fb.pack(side='top', fill='x', pady=(6, 0))
        self.b_ok = ui.Btn(fb, '✓  Übernehmen', self.cmd_apply, 'Die geschnittenen Teile in den Entwurf übernehmen', app,
                           bg=ui.HONEY, fg='#1b1d23', padx=14, pady=7, font=('Segoe UI', 10, 'bold'))
        self.b_ok.pack(side='right')
        ui.Btn(fb, 'Abbrechen', self.cmd_cancel, 'Schließen, ohne etwas zu ändern', app, padx=12, pady=7).pack(side='right',
                                                                                                           padx=(0, 8))
        self.set_mode('line')
        self.set_keep('both')
        self._refresh()
        self._aero_was = aero.ACTIVE
        theme_follow(app, self.cv, self._theme)                  # Designwechsel bei offenem Fenster: Regler, Bildlaufleiste
        w.update_idletasks()
        try:                                                     # Groesse nach dem Bildschirm (oder die zuletzt gezogene, 0.163.0)
            f_ = ui.ui_factor(app)
            self._body_fit()                                     # Breite der Einstellungen steht vor der ersten Zeichnung fest
            w.update_idletasks()
            min_w = self.right.winfo_reqwidth() + int(420 * f_)
            Wd, Hd, x, y = ui.tool_geometry(app, 'Zerschneider', min_w, int(480 * f_), wf=0.6, hf=0.85, max_wh=1.6)
            w.minsize(min_w, int(480 * f_))
            w.geometry('%dx%d+%d+%d' % (Wd, Hd, x, y))
            w.update_idletasks()
            # die Leinwand meldet ihre neue Groesse erst mit den naechsten Ereignissen: Fenster minus alles andere (0.165.0)
            self._resize_view(now=True, size=(Wd - (w.winfo_reqwidth() - self.cv.winfo_reqwidth()),
                                              Hd - (w.winfo_reqheight() - self.cv.winfo_reqheight())))
        except tk.TclError:
            pass
        self.cv.bind('<Configure>', lambda e: self._resize_view(), add='+')
        w.bind('<Configure>', self._on_cfg, add='+')
        self.redraw()
        self.cv.focus_set()

    def _on_cfg(self, e):
        if e.widget is not self.win:
            return
        if self._sz_job is not None:
            self.win.after_cancel(self._sz_job)
        self._sz_job = self.win.after(900, self._remember_size)

    def _remember_size(self):
        self._sz_job = None
        try:
            if self.win.winfo_exists():
                self.ui.remember_tool_size(self.app, 'Zerschneider', self.win)
        except tk.TclError:
            pass

    def _resize_view(self, now=False, size=None):
        """Vorschau so gross wie die Leinwand: Massstab mit, Wuerfel unten links, neu zeichnen (kurz verzoegert beim Ziehen)"""
        if not now:
            if self._rs_job is not None:
                self.win.after_cancel(self._rs_job)
            self._rs_job = self.win.after(80, lambda: self._resize_view(True))
            return
        self._rs_job = None
        try:
            hl = int(float(str(self.cv.cget('highlightthickness'))))
            cw, ch = size or (self.cv.winfo_width(), self.cv.winfo_height())
            cw, ch = cw - 2 * hl, ch - 2 * hl
        except tk.TclError:
            return
        if cw < 80 or ch < 80 or (cw, ch) == (self.cw, self.ch):
            return
        self.s0 *= min(cw, ch) / float(min(self.cw, self.ch))
        self.cw, self.ch = cw, ch
        try:
            self.cv.coords(self.cube_id, vcube.MARGIN, ch - vcube.MARGIN - vcube.SIZE)
        except tk.TclError:
            pass
        self.redraw(now=True)

    def _theme(self):
        """Nach einem Designwechsel (ui.App.theme_hook): Regler „Stärke“ und Bildlaufleiste passend zum Design (die Ueberschriften
        schalten selbst um, aero_head)."""
        from .hollowmode import aero_heads_follow, aero_sb_follow, aero_scale
        aero_heads_follow(self.body)                             # nach Aero: in Hell/Dunkel gebaute Ueberschriften -> Glanzband
        aero_scale(self.sc_smooth)
        aero_sb_follow(self.right)
        if aero.ACTIVE != self._aero_was:                        # von/zu Aero: Vorschau mit Hintergrund und Wuerfel des Designs
            self._aero_was = aero.ACTIVE
            self.redraw(now=True)

    # ---------------------------------------------------------------- Ansicht
    def view(self):
        """(R, c, s) der aktuellen Ansicht - genau wie die Vorschau sie zeichnet (feste Mitte und Massstab)"""
        R = ct.view_matrix(self.yaw, self.pitch)
        s = self.s0 * self.zoom
        c = R @ self.target
        c = c - np.array([self.pan[0] / s, -self.pan[1] / s, 0.0])
        return R, c, s

    def cam(self):
        R = ct.view_matrix(self.yaw, self.pitch)
        return SimpleNamespace(r=tuple(R[0]), u=tuple(R[1]), f=tuple(-R[2]), w=self.cw, h=self.ch, vc_top=False)

    def _item(self, M, col, alpha=1.0):
        """Vorschau-Eintrag eines Teils - zwischengespeichert MIT dem Teil selbst (seit 0.134.1: nur nach id() kam nach
        "Rückgängig" ein neues Teil mit der Nummer eines alten an dessen Bild - Nutzer: der alte Schnitt erschien weiss)"""
        from . import preview3d as p3
        fac = bool(self.facets_on.get()) and alpha >= 1.0
        key = (id(M), col, alpha, fac)
        ent = self._items.get(key)
        if ent is None or ent[0] is not M:
            it = p3.items_of([(M, col, alpha)] if alpha < 1.0 else [(M, col)], M.num_tri() < 60000)
            if fac:                                              # alle Dreieckskanten statt nur der scharfen
                V, Tr = it[0][0], it[0][1]
                e = np.sort(np.concatenate([Tr[:, [0, 1]], Tr[:, [1, 2]], Tr[:, [2, 0]]]), axis=1)
                e = np.unique(e, axis=0)
                it = [(V, Tr, it[0][2], V[e])] + list(it[1:])
            ent = (M, it)
        self._used[key] = ent
        return ent[1]

    def _floor(self):
        """Bodengitter genau wie im Hauptfenster (seit 0.134.3; Nutzer: "dass das gitter auf dem boden unserem haupt editor gleich
        aussieht, das verwirrt weniger"): Druckplatte, feine und kraeftige Linien, rote x- / gruene y-Achse, Rand in Honig,
        gleicher Abstand und gleiche Farben - als Hintergrund (liegt immer hinter den Teilen)."""
        from . import preview3d as p3
        from . import render as rd
        app = self.app
        plane = getattr(app, 'plane', None) or 200
        pm = max(plane) if isinstance(plane, (list, tuple)) else float(plane)
        step = 10.0 if pm <= 400 else 50.0
        if pm <= 50:
            step = 5.0
        gs = float(getattr(app, 'grid_step', 0) or 0)
        if gs > 0:
            step = gs
        R, _c, s = self.view()
        minor = gs > 0 or s * step * max(float(np.hypot(*R[:2, 0])), float(np.hypot(*R[:2, 1]))) >= 4.0
        key = (tuple(plane) if isinstance(plane, (list, tuple)) else plane, step, minor, rd.PLANE_FILL, rd.GRID_MINOR,
               rd.GRID_MAJOR, rd.HONEY)
        if self._floor_c is None or self._floor_c[0] != key:
            wd, dd = rd.Renderer.plane_wd(plane)
            hx, hy = wd / 2.0, dd / 2.0
            tris = np.array([[(-hx, -hy, 0.0), (hx, -hy, 0.0), (hx, hy, 0.0)], [(-hx, -hy, 0.0), (hx, hy, 0.0), (-hx, hy, 0.0)]])
            cols = {'minor': p3.rgb(rd.GRID_MINOR), 'major': p3.rgb(rd.GRID_MAJOR), 'axx': (168 / 255., 72 / 255., 63 / 255.),
                    'axy': (63 / 255., 154 / 255., 88 / 255.), 'border': p3.rgb(rd.HONEY)}
            segs = {}
            for p0, p1, kind in rd.Renderer.grid_lines(plane, step, minor):
                segs.setdefault(kind, []).append((p0, p1))
            lines = [(np.array(segs[k], dtype=np.float64), cols[k]) for k in ('minor', 'major', 'axx', 'axy', 'border') if k in segs]
            self._floor_c = (key, dict(tris=[(tris, p3.rgb(rd.PLANE_FILL))], lines=lines))
        return self._floor_c[1]

    def scene_items(self):
        self._used = {}
        out = []
        for p in self.pins:                                      # Passstifte an ihrem Platz (gruen)
            if 'solid' not in p:
                p['solid'] = ct.pin_placed(p, p['o'])
            out += self._item(p['solid'], '#2f9e8f')
        if self.pending is not None:                             # die Seite, die weg soll, durchsichtig
            plan = self.pending.get('plan')
            ppins = plan['pins'] if plan and self.keep == 'both' and self.pin_on.get() else []
            for p in ppins:                                      # geplante Passstifte (gruen), Teile dann halb durchsichtig
                if 'solid' not in p:
                    p['solid'] = ct.pin_placed(p, p['o'])
                out += self._item(p['solid'], '#2f9e8f')
            aa = 0.5 if ppins else 1.0
            for A, B in self.pending['res']:
                if A is not None:
                    out += self._item(A, COL_A, 0.22 if self.keep == 'b' else aa)
                if B is not None:
                    out += self._item(B, COL_B, 0.22 if self.keep == 'a' else aa)
        else:
            for n, M in enumerate(self.parts):
                out += self._item(M, self.color if len(self.parts) == 1 else PART_COLS[n % len(PART_COLS)])
        self._items = self._used                                 # nur, was gerade gezeigt wird (alte Teile frei)
        return out

    def redraw(self, now=False):
        if now:
            self._draw()
            return
        if self._job is None:
            self._job = self.win.after(15, self._draw)

    def _draw(self):
        from PIL import ImageTk
        from . import preview3d as p3
        self._job = None
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        from . import render as rd
        R, c, s = self.view()
        bg = p3.rgb(rd.BG or self.ui.PANEL2)                     # Hintergrund wie im Hauptfenster
        img = self.pv.render(self.scene_items(), self.cw, self.ch, self.yaw, self.pitch, 1.0, bg, view=dict(c=(c[0], c[1]), s=s),
                             under=self._floor() if self.grid_on.get() else None)
        self.last_img = img                                      # (Tests: Bild der Vorschau ansehen, ohne Bildschirmfoto)
        self._photo = ImageTk.PhotoImage(img)
        self.cv.itemconfigure(self.img_id, image=self._photo)
        theme = getattr(self.ui, 'THEME_NAME', 'dark')
        theme = theme if theme in ('light', 'aero') else 'dark'  # Aero (0.140.0): heller Glaswuerfel wie im Hauptfenster
        cube = vcube.image(self.cam(), theme, self._hot, {f[0]: T(f[1]) for f in vcube.FACES})
        self._cube_photo = ImageTk.PhotoImage(cube)
        self.cv.itemconfigure(self.cube_id, image=self._cube_photo)
        self.cv.tag_raise(self.cube_id)
        self.cv.tag_raise(self.line_id)
        self.cv.tag_raise(self.tip_id)
        if self.editing:
            self._edit_show()

    def look(self, cube_dir, animate=True):
        """Gerade Ansicht aus Richtung cube_dir (wie der Wuerfel: Flaeche, Ecke oder schraege Flaeche)."""
        yv, pitch = vcube.dir_angles(cube_dir)
        y1 = ct.preview_yaw(yv)
        y0 = self.yaw
        dy = (y1 - y0 + 180.0) % 360.0 - 180.0                    # kuerzester Weg
        if not animate:
            self.yaw, self.pitch = y0 + dy, pitch
            self.redraw(now=True)
            return
        self._anim = (time.time(), y0, dy, self.pitch, pitch - self.pitch)
        self._anim_step()

    def _anim_step(self):
        if self._anim is None:
            return
        t0, y0, dy, p0, dp = self._anim
        f = min(1.0, (time.time() - t0) * 1000.0 / TURN_MS)
        e = vcube.ease(f)
        self.yaw, self.pitch = y0 + dy * e, p0 + dp * e
        self._draw()
        if f < 1.0:
            self.win.after(15, self._anim_step)
        else:
            self._anim = None

    # ---------------------------------------------------------------- Maus
    def _in_cube(self, x, y):
        return vcube.inside(self.cam(), x, y)

    def _press(self, e):
        self.cv.focus_set()
        self._anim = None
        if self.editing:                                         # Griffe des gesetzten Schnitts
            what = self._edit_hit(e.x, e.y)
            self._drag = ('edit', what, e.x, e.y, [tuple(q) for q in self._edit_px()]) if what else None
            return
        if self._in_cube(e.x, e.y) and not self.drawing:
            self._drag = ('cube', e.x, e.y, self.yaw, self.pitch, False)
            return
        if self.drawing:
            self.stroke = [(float(e.x), float(e.y))]
            self.cv.coords(self.line_id, e.x, e.y, e.x, e.y)
            self.cv.itemconfigure(self.line_id, state='normal')
            self._drag = ('draw',)
            return
        self._drag = ('turn', e.x, e.y, self.yaw, self.pitch, True)

    def _motion1(self, e):
        d = self._drag
        if d is None:
            return
        if d[0] == 'edit':
            self._edit_pts = self._edit_move(d, e)
            self._edit_draw(self._edit_pts)
            return
        if d[0] == 'draw':
            p = (float(e.x), float(e.y))
            if self.mode == 'line':
                if e.state & 0x0005:                              # Umschalt oder Strg: 15-Grad-Schritte (wie Blender)
                    p = ct.snap_line(self.stroke[0], p)
                self.stroke = [self.stroke[0], p]
            elif math.hypot(p[0] - self.stroke[-1][0], p[1] - self.stroke[-1][1]) >= 2.0:
                self.stroke.append(p)
            self.cv.coords(self.line_id, *[v for q in self.stroke for v in q] if len(self.stroke) > 1 else
                           (self.stroke[0] * 2))
            return
        kind, x0, y0, yaw0, pitch0, moved = d
        if kind == 'cube' and not moved and math.hypot(e.x - x0, e.y - y0) < vcube.DRAG_PX:
            return
        self._drag = (kind, x0, y0, yaw0, pitch0, True)
        self.yaw = yaw0 + (e.x - x0) * DRAG_DEG                  # wie die Hauptansicht (Winkel dort gegenlaeufig gezaehlt)
        self.pitch = max(-90.0, min(90.0, pitch0 + (e.y - y0) * DRAG_DEG))
        self.redraw()

    def _release(self, e):
        d, self._drag = self._drag, None
        if d is None:
            return
        if d[0] == 'edit':                                       # neu schneiden mit der verschobenen / gedrehten Linie
            pts = self._edit_move(d, e)
            if any(math.hypot(a[0] - b[0], a[1] - b[1]) > 0.5 for a, b in zip(pts, d[4])):
                self.set_cut(pts, self.pending['closed'] if self.pending else False)
            self._edit_show()
            return
        if d[0] == 'draw':
            self._finish_stroke(e)
            return
        if d[0] == 'cube' and not d[5]:                           # Klick auf den Wuerfel: gerade Ansicht
            to = vcube.target(self.cam(), e.x, e.y)
            if to is not None:
                self.look(to)

    def _hover(self, e):
        if self._drag is not None:
            return
        hot = vcube.target(self.cam(), e.x, e.y) if self._in_cube(e.x, e.y) else None
        if hot != self._hot:
            self._hot = hot
            self.redraw()

    def _pan_press(self, e):
        self._panp = (e.x, e.y, self.pan)

    def _pan_move(self, e):
        x0, y0, (px, py) = self._panp
        self.pan = (px + e.x - x0, py + e.y - y0)
        self.redraw()

    def _body_fit(self):
        """Bildlauf der Einstellungen: Leiste nur, wenn sie nicht ganz hineinpassen"""
        cv, body = self.set_cv, self.body
        h, bw = body.winfo_reqheight(), max(340, body.winfo_reqwidth())
        if int(float(cv.cget('width'))) != bw:                   # so breit, wie die Knoepfe brauchen
            cv.configure(width=bw)
            cv.itemconfigure(self._body_win, width=bw)
            self.right.configure(width=bw + max(26, self.set_sb.winfo_reqwidth() + 4))
            for lab in body.winfo_children():                    # Hinweise so breit wie die Spalte (0.165.0: brachen viel zu frueh um)
                if isinstance(lab, tk.Label) and int(float(str(lab.cget('wraplength')))) > 0:
                    lab.configure(wraplength=bw - 6)
        cv.configure(scrollregion=(0, 0, bw, h))
        for lab in (getattr(self, 'l_info', None), getattr(self, 'l_err', None)):
            if lab is not None and int(lab.cget('wraplength')) != bw + 10:
                lab.configure(wraplength=bw + 10)
        if h > cv.winfo_height() + 1:
            if not self.set_sb.winfo_ismapped():
                self.set_sb.pack(side='right', fill='y')
        else:
            if self.set_sb.winfo_ismapped():
                self.set_sb.pack_forget()
            cv.yview_moveto(0.0)

    def _body_wheel(self, e):
        if self.set_sb.winfo_ismapped():
            aero.scroll_units(self.set_cv, -1 if e.delta > 0 else 1)

    def _wheel(self, e):
        f = 1.15 if e.delta > 0 else 1.0 / 1.15
        z = max(ZOOM_MIN, min(ZOOM_MAX, self.zoom * f))
        f = z / self.zoom
        # um den Mauspunkt zoomen: der Punkt unter der Maus bleibt stehen
        cx, cy = e.x - self.cw / 2.0, e.y - self.ch / 2.0
        self.pan = (cx - (cx - self.pan[0]) * f, cy - (cy - self.pan[1]) * f)
        self.zoom = z
        self.redraw()
        return 'break'                                           # nicht auch noch die Einstellungen rollen

    # ---------------------------------------------------------------- Schnitt
    def set_mode(self, mode):
        self.mode = mode
        self.b_line.set_active(mode == 'line')
        self.b_free.set_active(mode == 'free')
        state = 'normal' if mode == 'free' else 'disabled'
        self.cb_smooth.configure(state=state)
        self.sc_smooth.configure(state=state)
        self._refresh()

    def set_keep(self, k):
        self.keep = k
        for key, b in self.b_keep.items():
            b.set_active(key == k)
        self._pin_vis()
        self._replan()

    def cmd_set(self):
        """Schnitt setzen: Zeichnen an/aus (aus der aktuellen Sicht)"""
        if self.editing:
            self._edit_off()
        self.drawing = not self.drawing
        self.b_set.set_active(self.drawing)
        self.cv.configure(cursor='crosshair' if self.drawing else 'fleur')
        if not self.drawing:
            self.stroke = []
            self.cv.itemconfigure(self.line_id, state='hidden')
        self._refresh()

    def _finish_stroke(self, e=None):
        pts = list(self.stroke)
        self.stroke = []
        self.cv.itemconfigure(self.line_id, state='hidden')
        if ct.stroke_length(pts) < ct.MIN_PX:
            self.l_err.configure(text=T('Der Strich ist zu kurz - bitte durch das Objekt ziehen.'))
            return None
        closed = self.mode == 'free' and ct.is_closed(pts)
        if self.mode == 'free' and self.smooth_on.get():
            pts = [tuple(p) for p in ct.smooth(pts, int(self.smooth_n.get()), closed)]
        return self.set_cut(pts, closed)

    def set_cut(self, pts, closed=False):
        """Schnitt aus Bildpunkten der aktuellen Ansicht setzen (auch aus Tests) -> True / False"""
        R, c, s = self.view()
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            res, cs = ct.cut(self.parts, pts, closed, R, c, s, self.cw, self.ch, (0.0, 0.0), self._circle(),
                             through=bool(self.through_on.get()))
        except ct.CutError as ex:
            self.l_err.configure(text=T(str(ex)))
            return False
        except Exception as ex:   # noqa - Rechenfehler: melden, nichts aendern
            self.l_err.configure(text=T('Der Schnitt ließ sich nicht rechnen (%s).') % repr(ex)[:100])
            return False
        finally:
            self.win.configure(cursor='')
        V = ct.to_view(pts, s, self.cw, self.ch)                          # Strich in Welt-Punkten (Ebene durch die Mitte des Objekts)
        z0 = float((R @ self.target - c)[2])
        world = (np.column_stack([V, np.full(len(V), z0)]) + c) @ R
        self.pending = dict(res=res, cs=cs, pts=pts, closed=closed, world=world, yaw=self.yaw, pitch=self.pitch, mode=self.mode,
                            through=bool(self.through_on.get()))
        self.l_err.configure(text='')
        self._pin_plan()
        if self.editing:
            self._edit_show()
        self._refresh()
        self.redraw(now=True)
        return True

    def _circle(self):
        """Kreis in der Bildebene, der alles umschliesst (Mitte der Ansicht, mm)"""
        R, c, s = self.view()
        corners = np.hypot(self.cw, self.ch) / s
        return 2.0 * (self.rad + float(np.hypot(*(R @ self.target - c)[:2]))) + corners

    def cmd_execute(self):
        """Schnitt ausführen: gewaehlte Seite entfernen (oder beide als eigene Teile behalten); das Fenster bleibt offen"""
        if self.pending is None:
            self.l_err.configure(text=T('Erst „Schnitt setzen“ und eine Linie durch das Objekt ziehen.'))
            return False
        new, pins, notes = [], [], []
        pend = self.pending
        if self.keep == 'both' and self.pin_on.get():            # Passstifte: der beim Setzen gerechnete Plan
            plan = pend.get('plan')
            if plan is None or plan['opts'] != self.pin_opts:
                self._pin_plan()
                plan = pend.get('plan')
            if plan is not None:
                notes += plan['notes']
                pins = [dict(q) for q in plan['pins']]
                if not pins and pend['mode'] == 'line' and not pend['closed']:
                    from tkinter import messagebox
                    msg = T('Für die eingestellten Passstifte ist an diesem Schnitt kein Platz.')
                    if plan.get('hint'):
                        msg += '\n' + self._hint_text(plan['hint']) + '\n' + T('„Schnitt verschieben“ legt ihn dorthin.')
                    if not messagebox.askyesno(T('Passstifte'), msg + '\n\n' + T('Trotzdem ohne Passstift schneiden?'),
                                               parent=self.win):
                        return False
        H = mf_union([h_ for q in pins for h_ in ct.pin_holes([q], q['o'])]) if pins else None
        for M, (A, B) in zip(self.parts, pend['res']):
            if H is not None and A is not None and B is not None:
                A, B = A - H, B - H
            if self.keep in ('a', 'both') and A is not None:
                new.append(A)
            if self.keep in ('b', 'both') and B is not None:
                new.append(B)
        if not new:
            self.l_err.configure(text=T('Dann bliebe nichts übrig - die andere Seite wählen.'))
            return False
        info = dict(world=pend['world'], yaw=pend['yaw'], pitch=pend['pitch'], mode=pend['mode'], closed=pend['closed'],
                    through=pend.get('through', True))
        self.undo.append(('cut', list(self.parts), list(self.pins), info))
        self.parts = new
        self.pins = self.pins + pins
        self.pin_notes = notes
        self.pending = None
        if self.editing:
            self._edit_off()
        self.changed = True
        if self.drawing:
            self.cmd_set()
        self._items = {}
        self.l_err.configure(text='')
        self._refresh()
        self.redraw(now=True)
        return True

    def cmd_escape(self):
        if self.editing:
            self._edit_off()
        elif self._drag is not None and self._drag[0] == 'draw':
            self._drag, self.stroke = None, []
            self.cv.itemconfigure(self.line_id, state='hidden')
        elif self.pending is not None:
            self.pending = None
            self._refresh()
            self.redraw()
        elif self.drawing:
            self.cmd_set()

    def cmd_undo(self):
        if self.pending is not None:
            self.pending = None
        elif self.undo:
            _what, self.parts, self.pins, _info = self.undo.pop()
            self.changed = bool(self.undo)
            self._items = {}
        else:
            self.l_err.configure(text=T('Nichts zum Zurücknehmen.'))
            return False
        self._refresh()
        self.redraw(now=True)
        return True

    # ---------------------------------------------------------------- Passstifte
    def _pin_fmt(self, key):
        v = self.pin_opts[key]
        return str(int(v)) if key == 'count' else ('%.2f' % v).rstrip('0').rstrip('.')

    def _pin_entry(self, key):
        var, _ent = self.v_pin[key]
        try:
            v = float(var.get().replace(',', '.'))
        except ValueError:
            var.set(self._pin_fmt(key))
            return
        self._pin_set(key, v)

    def _pin_set(self, key, value):
        self.pin_opts = ct.pin_norm(dict(self.pin_opts, **{key: value}))
        if key in self.v_pin:
            self.v_pin[key][0].set(self._pin_fmt(key))
        for k, b in self.b_pshape.items():
            b.set_active(k == self.pin_opts['shape'])
        self._replan()

    def _pin_toggle(self):
        self._pin_vis()
        self._replan()

    def _replan(self):
        """Gesetzter Schnitt: Passstifte neu planen (Seite, Haken oder Einstellungen geaendert)"""
        if self.pending is not None:
            self._pin_plan()
            self.redraw()
        self._refresh()

    def _pin_plane(self, pend):
        """Ebene des geraden Schnitts: Punkt, Normale (zeigt zur orangen Seite B), beim nicht durchgehenden Schnitt der Bereich
        der Linie (Richtung, Laenge)"""
        Rp = ct.view_matrix(pend['yaw'], pend['pitch'])
        t = np.asarray(pend['world'][-1] - pend['world'][0], dtype=np.float64)
        L = float(np.linalg.norm(t))
        span = None if pend.get('through', True) else (t / max(L, 1e-12), L)
        return np.asarray(pend['world'][0], dtype=np.float64), np.cross(t, Rp[2]), span

    def _pin_plan(self):
        """Passstifte zum gesetzten Schnitt vorab planen (seit 0.134.3): Vorschau, Hinweis und - wenn hier keiner Platz hat -
        die naechste Lage des Schnitts, an der sie passen. „Schnitt ausführen“ nimmt diesen Plan."""
        pend = self.pending
        if pend is None:
            return
        pend['plan'] = None
        if not (self.keep == 'both' and self.pin_on.get()):
            return
        plan = pend['plan'] = dict(opts=dict(self.pin_opts), pins=[], notes=[], hint=None)
        if pend['mode'] != 'line' or pend['closed']:
            plan['notes'].append(('Passstifte gibt es nur beim geraden Schnitt (Linie) - dieser Schnitt bleibt ohne.', ()))
            return
        X0, nrm, span = self._pin_plane(pend)
        if np.linalg.norm(nrm) < 1e-9:
            return
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            for M, (A, B) in zip(self.parts, pend['res']):
                if A is None or B is None:
                    continue
                pp, nn = ct.plan_pins(M, X0, nrm, self.pin_opts, span=span)
                plan['pins'] += [dict(q, o=dict(self.pin_opts)) for q in pp]
                plan['notes'] += nn
                if len(pp) < self.pin_opts['count'] and plan['hint'] is None:
                    plan['hint'] = ct.pin_shift(M, X0, nrm, self.pin_opts, span=span, need=self.pin_opts['count'] if pp else 1)
        finally:
            self.win.configure(cursor='')

    def _hint_text(self, hint):
        from .hollowmode import _num
        side = T('Blau') if hint['d'] < 0 else T('Orange')
        return T('%s mm weiter Richtung %s haben die Passstifte Platz (%s mm lang).') % (_num(abs(hint['d']), 1), side,
                                                                                        _num(hint['length'], 1))

    def cmd_shift(self):
        """Gesetzten Schnitt parallel dorthin schieben, wo die Passstifte Platz haben (Vorschlag aus dem Plan)"""
        pend = self.pending
        plan = pend.get('plan') if pend is not None else None
        if not plan or not plan.get('hint'):
            return False
        _X0, nrm, _span = self._pin_plane(pend)
        return self._reset_pending(pend['world'] + plan['hint']['d'] * nrm / np.linalg.norm(nrm))

    def _reset_pending(self, world):
        """Gesetzten Schnitt aus Welt-Punkten neu rechnen - aus der Ansicht, in der er gesetzt wurde (die eigene bleibt)"""
        pend = self.pending
        own = (self.yaw, self.pitch, self.mode)
        self.yaw, self.pitch, self.mode = pend['yaw'], pend['pitch'], pend['mode']
        try:
            ok = self.set_cut([tuple(q) for q in self._px_of(np.asarray(world, dtype=np.float64))], pend['closed'])
        finally:
            self.yaw, self.pitch, self.mode = own
        self.redraw(now=True)
        return ok

    def _through_changed(self):
        """Haken „Durchgehender Schnitt“: ein gesetzter offener Schnitt wird gleich neu gerechnet"""
        if self.pending is not None and not self.pending['closed']:
            self._reset_pending(self.pending['world'])
        self._refresh()

    def _pin_vis(self):
        """Passstifte nur bei "Beide behalten"; ihre Einstellungen nur, wenn der Haken an ist"""
        if self.keep == 'both':
            self.f_pin.pack(fill='x', pady=(4, 0), before=self.b_exec)
        else:
            self.f_pin.pack_forget()
        if self.pin_on.get():
            self.f_pinopt.pack(fill='x', padx=(18, 0))
        else:
            self.f_pinopt.pack_forget()
        for k, b in self.b_pshape.items():
            b.set_active(k == self.pin_opts['shape'])

    # ---------------------------------------------------------------- Letzten Schnitt bearbeiten
    def cmd_edit(self):
        """Gesetzten (oder zuletzt ausgefuehrten) Schnitt bearbeiten: Ansicht wie beim Zeichnen, Linie mit Griffen"""
        if self.editing:
            self._edit_off()
            return True
        if self.pending is None:
            last = self.undo[-1] if self.undo else None
            if last is None or last[0] != 'cut' or last[3] is None:
                self.l_err.configure(text=T('Noch kein Schnitt zum Bearbeiten.'))
                return False
            _w, self.parts, self.pins, info = self.undo.pop()
            self.changed = bool(self.undo)
            self._items = {}
            self.yaw, self.pitch = info['yaw'], info['pitch']
            self.set_mode(info['mode'])
            self.through_on.set(bool(info.get('through', True)))
            if not self.set_cut([tuple(q) for q in self._px_of(info['world'])], info['closed']):
                return False
        else:
            self.yaw, self.pitch = self.pending['yaw'], self.pending['pitch']
        if self.drawing:
            self.cmd_set()
        self.editing = True
        self.b_edit.set_active(True)
        self.cv.configure(cursor='hand2')
        self._refresh()
        self.redraw(now=True)
        return True

    def _edit_off(self):
        self.editing = False
        self.b_edit.set_active(False)
        self.cv.configure(cursor='fleur')
        for it in [self.e_line, self.e_ring, self.e_move] + self.e_ends:
            self.cv.itemconfigure(it, state='hidden')
        self._refresh()

    def _px_of(self, world):
        R, c, s = self.view()
        return ct.to_screen(world, R, c, s, self.cw, self.ch)

    def _edit_px(self):
        return self._px_of(self.pending['world']) if self.pending is not None else np.zeros((0, 2))

    def _edit_show(self):
        if self.pending is None:
            return
        self._edit_draw([tuple(q) for q in self._edit_px()])

    def _edit_draw(self, pts):
        """Linie (gestrichelt), Mitte (Punkt = verschieben), Ring (drehen), bei der Linie die Enden"""
        P = np.asarray(pts, dtype=np.float64)
        cx, cy = P.mean(0)
        self._edit_c = (cx, cy)
        flat = [v for q in P for v in q]
        if self.pending is not None and self.pending['closed']:
            flat += flat[:2]
        self.cv.coords(self.e_line, *flat)
        r = EDIT_RING
        self.cv.coords(self.e_ring, cx - r, cy - r, cx + r, cy + r)
        self.cv.coords(self.e_move, cx - 7, cy - 7, cx + 7, cy + 7)
        line = self.pending is not None and self.pending['mode'] == 'line'
        for it, q in zip(self.e_ends, (P[0], P[-1])):
            self.cv.coords(it, q[0] - 6, q[1] - 6, q[0] + 6, q[1] + 6)
            self.cv.itemconfigure(it, state='normal' if line else 'hidden')
        for it in (self.e_line, self.e_ring, self.e_move):
            self.cv.itemconfigure(it, state='normal')
            self.cv.tag_raise(it)
        for it in self.e_ends:
            self.cv.tag_raise(it)

    def _edit_hit(self, x, y):
        """Griff unter der Maus: 'end0', 'end1' (Linie), 'rot' (Ring), 'move' (Mitte oder Linie) - oder None"""
        P = self._edit_px()
        if not len(P):
            return None
        cx, cy = P.mean(0)
        if self.pending['mode'] == 'line':
            for name, q in (('end0', P[0]), ('end1', P[-1])):
                if math.hypot(x - q[0], y - q[1]) <= 9.0:
                    return name
        d = math.hypot(x - cx, y - cy)
        if abs(d - EDIT_RING) <= 7.0:
            return 'rot'
        if d <= 10.0:
            return 'move'
        a, b = P[:-1], P[1:]
        ab = b - a
        t = np.clip(((x - a[:, 0]) * ab[:, 0] + (y - a[:, 1]) * ab[:, 1]) / np.maximum((ab ** 2).sum(1), 1e-12), 0.0, 1.0)
        dist = np.hypot(a[:, 0] + t * ab[:, 0] - x, a[:, 1] + t * ab[:, 1] - y)
        return 'move' if len(dist) and dist.min() <= 7.0 else None

    def _edit_move(self, d, e):
        """Bildpunkte des Strichs nach dem Ziehen eines Griffs (Umschalt/Strg: 15-Grad-Schritte)"""
        _k, what, x0, y0, pts = d
        P = np.asarray(pts, dtype=np.float64)
        snap = bool(e.state & 0x0005)
        if what == 'move':
            return [tuple(q) for q in P + np.array([e.x - x0, e.y - y0])]
        if what in ('end0', 'end1'):
            i, j = (0, -1) if what == 'end0' else (-1, 0)
            q = (float(e.x), float(e.y))
            if snap:
                q = ct.snap_line(tuple(P[j]), q)
            P[i] = q
            return [tuple(q_) for q_ in P]
        cx, cy = P.mean(0)
        a = math.atan2(e.y - cy, e.x - cx) - math.atan2(y0 - cy, x0 - cx)
        if snap:
            a = math.radians(round(math.degrees(a) / ct.SNAP_DEG) * ct.SNAP_DEG)
        ca, sa = math.cos(a), math.sin(a)
        Q = P - (cx, cy)
        return [tuple(q) for q in np.column_stack([Q[:, 0] * ca - Q[:, 1] * sa, Q[:, 0] * sa + Q[:, 1] * ca]) + (cx, cy)]

    # ---------------------------------------------------------------- Facetten
    def cmd_more(self):
        n = ct.tri_count(self.parts)
        if n * 4 > ct.MAX_TRIS:
            self.l_err.configure(text=T('Mehr Facetten geht nicht: es wären über %s.') % self.ui.fmt_de(ct.MAX_TRIS)
                                 if hasattr(self.ui, 'fmt_de') else T('Mehr Facetten geht nicht - es wären zu viele.'))
            return False
        try:
            new = [ct.subdivide(M) for M in self.parts]
        except ct.CutError as ex:
            self.l_err.configure(text=T(str(ex)))
            return False
        self.undo.append(('more', list(self.parts), list(self.pins), None))
        self.parts, self.pending, self.changed, self.simp = new, None, True, 0
        self._items = {}
        self.l_err.configure(text='')
        self._refresh()
        self.redraw(now=True)
        return True

    def cmd_less(self):
        tol = ct.SIMPLIFY_TOL * (2 ** self.simp)
        new, done = [], False
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            for M in self.parts:
                L = ct.simplify(M, tol)
                done = done or L is not None
                new.append(L if L is not None else M)
        finally:
            self.win.configure(cursor='')
        if not done:
            self.l_err.configure(text=T('Weniger Facetten geht hier nicht, ohne die Form zu ändern.'))
            return False
        self.undo.append(('less', list(self.parts), list(self.pins), None))
        self.parts, self.pending, self.changed = new, None, True
        self.simp += 1
        self._items = {}
        self.l_err.configure(text='')
        self._refresh()
        self.redraw(now=True)
        return True

    # ---------------------------------------------------------------- Anzeige
    def _refresh(self):
        from .hollowmode import _num
        n = ct.tri_count(self.parts)
        self.l_tris.configure(text=T('Facetten: %s Dreiecke') % ('{:,}'.format(n).replace(',', '\u00a0')))
        self.l_warn.configure(text=T('Viele Facetten - Drehen und Schneiden werden langsamer. „− Weniger Facetten“ dünnt aus.')
                              if n >= ct.WARN_TRIS else '')
        if self.editing:
            how = ('Letzten Schnitt bearbeiten: an der Linie oder am Punkt ziehen = verschieben, am Ring ziehen = drehen (Umschalt: '
                   '15°-Schritte), bei der Linie die Enden ziehen. Danach „Schnitt ausführen“.')
            self.cv.itemconfigure(self.tip_id, text=T('Schnitt bearbeiten'))
        elif self.drawing:
            if self.through_on.get():
                how = ('Linie: von einem Rand zum anderen ziehen (Umschalt/Strg: 15°-Schritte). Sie wird bis über das Objekt '
                       'verlängert.' if self.mode == 'line' else
                       'Freihand: mit gedrückter Maustaste zeichnen. Die Enden laufen geradeaus weiter; Ende am Anfang = Form '
                       'ausstechen.')
            else:
                how = ('Linie: ganz über das Teil ziehen, das ab soll (Umschalt/Strg: 15°-Schritte). Geschnitten wird nur '
                       'entlang der Linie - in die Tiefe ganz durch.' if self.mode == 'line' else
                       'Freihand: mit gedrückter Maustaste zeichnen. Geschnitten wird nur entlang des Gezeichneten - in die Tiefe '
                       'ganz durch; Ende am Anfang = Form ausstechen.')
            self.cv.itemconfigure(self.tip_id, text=T('Schnitt setzen: ') + T('Linie ziehen') if self.mode == 'line'
                                  else T('Schnitt setzen: ') + T('Freihand zeichnen'))
        else:
            how = ('Zuerst ausrichten (ziehen = drehen, Mausrad = Zoom, rechte Maustaste = verschieben, Würfel = gerade Ansicht), '
                   'dann „Schnitt setzen“. Geschnitten wird durch das ganze Objekt, wie man es gerade sieht.')
            self.cv.itemconfigure(self.tip_id, text='')
        self.l_how.configure(text=T(how))
        if self.pending is not None:
            va = sum(A.volume() for A, _B in self.pending['res'] if A is not None)
            vb = sum(B.volume() for _A, B in self.pending['res'] if B is not None)
            info = T('Gesetzt: blau %s cm³, orange %s cm³ - „Schnitt ausführen“ oder neu zeichnen.') % (
                _num(va / 1000.0, 2), _num(vb / 1000.0, 2))
            plan = self.pending.get('plan')
            if plan is not None:
                if plan['pins']:
                    info += '\n' + T('Passstifte: %d Stück, %s mm lang (grün in der Vorschau).') % (
                        len(plan['pins']), _num(2.0 * plan['pins'][0]['half'], 1))
                for txt, args in plan['notes']:
                    info += '\n' + (T(txt) % args if args else T(txt))
                if plan.get('hint'):
                    info += '\n' + self._hint_text(plan['hint'])
        else:
            info = T('%d Teil(e), zusammen %s cm³') % (len(self.parts), _num(sum(M.volume() for M in self.parts) / 1000.0, 2))
            if self.pins:
                info += '\n' + T('%d Passstift(e) - beim Übernehmen stehen sie neben den Teilen') % len(self.pins)
            for txt, args in getattr(self, 'pin_notes', []):
                info += '\n' + (T(txt) % args if args else T(txt))
            if self.changed:
                info += '\n' + T('„Übernehmen“ setzt das Ergebnis in den Entwurf.')
        self.l_info.configure(text=info)
        plan = self.pending.get('plan') if self.pending is not None else None
        hint = plan.get('hint') if plan else None
        if hint:
            self.b_shift.configure(text=T('Schnitt %s mm Richtung %s verschieben') % (
                _num(abs(hint['d']), 1), T('Blau') if hint['d'] < 0 else T('Orange')))
            if not self.b_shift.winfo_manager():
                self.b_shift.pack(anchor='w', pady=(4, 0))
        elif self.b_shift.winfo_manager():
            self.b_shift.pack_forget()
        self.b_exec.configure(fg='#1b1d23' if self.pending is not None else self.ui.MUTED)

    # ---------------------------------------------------------------- Schluss
    def _close(self):
        self.pv.release()                                        # Grafikspeicher und fruehere Schnitte sofort frei (0.191.0)
        self._items, self.undo = {}, []
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.app._cut_closed()

    def cmd_cancel(self):
        from tkinter import messagebox
        if self.changed and not messagebox.askyesno(T('Zerschneider'), T('Die Schnitte verwerfen und das Fenster schließen?'),
                                                    parent=self.win):
            return False
        self._close()
        return True

    def cmd_apply(self):
        if not self.changed:
            self._close()
            return []
        made = self.app.cut_replace(self.obj, self.parts, self.color, self.pins)
        self._close()
        n = len(made)
        self.app.hint(T('Zerschneider: „%s“ ersetzt durch %d Teil(e)') % (self.obj.name, n))
        return made
