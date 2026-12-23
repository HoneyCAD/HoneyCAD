# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""SVG-Generator, Fenster: Bild oeffnen, Farben / Hintergrund / Umrisse einstellen, Vorschau (Original, Flaechen, 3D),
Toleranz zwischen den Teilen, Grundplatte, Aussparungen fuer Magnete (setzen, verschieben, wegnehmen); als SVG speichern
oder direkt als benannte, gruppierte Teile ins Projekt uebernehmen. Rechenkern: svggen.
Die Einstellungen rechts laufen in einer Leiste mit Bildlauf; Meldung und die drei Knoepfe darunter bleiben sichtbar."""
import copy
import math
import os
import tkinter as tk
from tkinter import ttk

from . import scene as sc
from . import svggen as sg
from .i18n import T

MIN_W, MIN_H = 560, 480      # kleinste Vorschau
CAM_YAW, CAM_PITCH = -90.0, 55.0
MODES = (('rgb', 'RGB'), ('cmyk', 'CMYK'), ('gray', 'Graustufen'))
SORTS = (('similar', 'Ähnlichkeit'), ('area', 'Fläche'), ('light', 'Helligkeit'))
PLATE_FORMS = (('outline', 'Umriss des Motivs'), ('rect', 'Rechteck'))
MAG_FORMS = (('round', 'Rund'), ('square', 'Quadrat'), ('bar', 'Balken'))
KEEP = sg.PROFILE_KEYS       # Einstellungen des Fensters (seit 0.133.0 in Profilen, nicht mehr gemerkt)
RANGE = dict(colors=(2, 48), merge_strength=(0, 100), bg_tol=(0, 100), detail=(1, 10), smooth=(0, 10), corner=(0, 10))
# Zahlenfelder des Modells: erlaubter Bereich
MNUM = dict(fit=(0.0, 5.0), plate_h=(0.05, 200.0), plate_margin=(0.0, 200.0), plate_radius=(0.0, 1000.0),
            mag_a=(0.5, 300.0), mag_b=(0.5, 300.0), mag_h=(0.2, 100.0), mag_tol=(0.0, 3.0), mag_angle=(-360.0, 360.0),
            cont_d=sg.CONT_RANGE)
MAG_MAX = 24
MAG_SNAP = 0.8               # mm: beim Verschieben rastet ein Magnet auf die Mittelachsen und auf die Flucht der anderen
TIPS = {
    'src': 'Original: entfernter Hintergrund ist kariert.   Klick = Teil wählen   Entf = Teil weglassen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben',
    'flat': 'Flächen: so wird die SVG.   Klick = Teil wählen   Entf = Teil weglassen   Mausrad = Zoom   rechte Maustaste ziehen = verschieben',
    '3d': '3D-Vorschau: ziehen = drehen, Mausrad = Zoom',
    'bg': 'Hintergrund anklicken: nur die zusammenhängende Fläche unter dem Klick wird entfernt (gleiche Farben im Motiv bleiben)',
    'mag': 'Magnete: Klick auf die Grundplatte = setzen   Magnet ziehen = verschieben (rastet auf Mitte und Flucht)   Klick auf einen Magneten = wegnehmen',
}
TEXT_WIDGETS = ('TEntry', 'Entry', 'TSpinbox', 'Spinbox', 'TCombobox')


def clean_settings(st):
    """Einstellungen pruefen und ergaenzen (Vorgaben, Profil): -> (Bild-Einstellungen, Modell, Hoehe Z, Skalierung %)"""
    opts = {}
    for k in KEEP:
        v = st.get(k, sg.DEFAULTS[k])
        if k in RANGE:
            try:
                v = int(min(RANGE[k][1], max(RANGE[k][0], int(v))))
            except (TypeError, ValueError):
                v = sg.DEFAULTS[k]
        elif isinstance(sg.DEFAULTS[k], bool):
            v = bool(v)
        elif k == 'mode' and v not in dict(MODES):
            v = 'rgb'
        elif k == 'sort' and v not in dict(SORTS):
            v = 'similar'
        opts[k] = v
    mopts = dict(sg.MODEL_DEFAULTS)                     # Modell: Toleranz, Grundplatte, Magnete
    for k, dv in sg.MODEL_DEFAULTS.items():
        v = st.get(k, dv)
        try:
            if isinstance(dv, bool):
                v = bool(v)
            elif k in MNUM:
                v = float(min(MNUM[k][1], max(MNUM[k][0], float(v))))
            elif k == 'mag_n':
                v = int(min(MAG_MAX, max(0, int(v))))
            elif k == 'plate_form' and v not in dict(PLATE_FORMS):
                v = dv
            elif k == 'mag_form' and v not in dict(MAG_FORMS):
                v = dv
            elif k in ('plate_color', 'cont_color'):
                v = sg.hex_of(sg.rgb_of(str(v)))
        except (TypeError, ValueError):
            v = dv
        mopts[k] = v
    try:
        h0 = max(0.01, float(st.get('height', 1.0)))
    except (TypeError, ValueError):
        h0 = 1.0
    try:
        long0 = max(1.0, float(st.get('size', 100.0)))
    except (TypeError, ValueError):
        long0 = 100.0
    return opts, mopts, h0, long0


def image_types():
    pat = ' '.join('*' + e for e in sg.IMAGE_EXT)
    return [('Bilder', pat), ('Alle', '*.*')]


def magnet_groups():
    """Liste fuer die Auswahl: [(Form, Titel, [(Text, a, b, h)])]."""
    out = []
    for form, sizes in sg.MAGNETS:
        items = []
        for z in sizes:
            a, b, h = (z[0], z[0], z[1]) if form != 'bar' else z
            items.append((sg.magnet_text(form, a, b, h), float(a), float(b), float(h)))
        out.append((form, dict(MAG_FORMS)[form], items))
    return out


class MagnetPicker:
    """Liste gaengiger Magnete, nach Form gruppiert. result = (form, a, b, h) oder None."""

    def __init__(self, parent, U, current=None):
        self.result = None
        win = self.win = tk.Toplevel(parent)
        win.title(T('Magnet wählen'))
        win.configure(bg=U.PANEL)
        win.transient(parent)
        tk.Label(win, text=T('Gängige Neodym-Magnete (Maße in mm)'), bg=U.PANEL, fg=U.FG, font=U.FONT_B, anchor='w').pack(fill='x', padx=12, pady=(10, 4))
        box = tk.Frame(win, bg=U.PANEL)
        box.pack(fill='both', expand=True, padx=12)
        self.tv = ttk.Treeview(box, show='tree', height=16, selectmode='browse')
        sb = ttk.Scrollbar(box, orient='vertical', command=self.tv.yview)
        self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.items = {}
        for form, title, items in magnet_groups():
            gid = self.tv.insert('', 'end', text=T(title), open=True)
            for text, a, b, h in items:
                iid = self.tv.insert(gid, 'end', text=text)
                self.items[iid] = (form, a, b, h)
                if current and current[0] == form and abs(current[1] - a) < 1e-9 and abs(current[3] - h) < 1e-9 and (
                        form != 'bar' or abs(current[2] - b) < 1e-9):
                    self.tv.selection_set(iid)
                    self.tv.see(iid)
        tk.Label(win, text=T('Rund: Durchmesser x Höhe.  Quadrat und Balken: Länge x Breite x Höhe.\nAndere Maße lassen sich im Fenster von Hand eintragen.'),
                 bg=U.PANEL, fg=U.MUTED, font=U.FONT, justify='left', anchor='w').pack(fill='x', padx=12, pady=(6, 0))
        bf = tk.Frame(win, bg=U.PANEL)
        bf.pack(anchor='e', padx=12, pady=10)
        U.Btn(bf, 'Abbrechen', self.close, '', None, padx=8).pack(side='left', padx=4)
        U.Btn(bf, 'Übernehmen', self.ok, '', None, padx=8, bg=U.HONEY, fg='#1b1b1b').pack(side='left', padx=4)
        self.tv.bind('<Double-1>', lambda _e: self.ok())
        win.bind('<Return>', lambda _e: self.ok())
        win.bind('<Escape>', lambda _e: self.close())
        win.update_idletasks()
        win.geometry('+%d+%d' % (parent.winfo_rootx() + 80, parent.winfo_rooty() + 80))
        win.protocol('WM_DELETE_WINDOW', self.close)

    def choose(self, text):
        """Eintrag ueber seinen Text waehlen (fuer Tests)."""
        for iid, v in self.items.items():
            if self.tv.item(iid, 'text') == text:
                self.tv.selection_set(iid)
                return v
        return None

    def ok(self):
        sel = self.tv.selection()
        if sel and sel[0] in self.items:
            self.result = self.items[sel[0]]
            self.close()

    def close(self):
        try:
            self.win.destroy()
        except Exception:  # noqa
            pass


class SvgGenDialog:
    def __init__(self, app, path=None):
        from . import ui as U
        from .render import Camera
        self.U, self.app = U, app
        self.result = None
        self.gen = None
        self.path = None
        self.info = None
        # seit 0.133.0: jede neue SVG beginnt mit dem Standard (Nutzer: "Wenn ich eine neue SVG generieren möchte, sollte der
        # standart wiederhergestellt werden") - eigene Einstellungen kommen ueber "Profil wählen"
        st = sg.profile_defaults()
        self.opts, self.mopts, _h0, _p0 = clean_settings(st)
        self.seeds = []
        self.mag_pos = None                 # None = selbst verteilen, sonst Liste (u, v) in der Motiv-Huelle
        self.view = 'flat'
        self.tool = None                    # None = Teil waehlen, 'bg' = Hintergrund anklicken, 'mag' = Magnete setzen
        self.part = None                    # (fx, fy, Flaeche)
        self.sel_keys = []
        self.rows = {}
        self.zoom, self.center = 1.0, (0.5, 0.5)
        self.base = (100.0, 100.0)          # Groesse bei 100 %
        self._map = None
        self._job = None
        self._job_full = False
        self._photo = None
        self._drag0 = None
        self._pan0 = None
        self._mdrag = None                  # Magnet wird gezogen: dict(i, start, moved)
        self._objs, self._objs_key, self._objs_lay = [], None, None
        self._fit3d = True
        self._undo = []
        self._building = True
        self._cont_lock = False                         # Regler der Kontur wird gerade vom Programm gesetzt
        self.w = {}
        self.mv = {}
        P, F, M = U.PANEL, U.FG, U.MUTED

        win = self.win = tk.Toplevel(app)
        win.title(T('SVG Generator'))
        win.configure(bg=P)
        win.transient(app)
        win.resizable(False, False)
        # ---------------------------------------------------------- links: Vorschau
        left = tk.Frame(win, bg=P)
        left.grid(row=0, column=0, padx=(12, 6), pady=10, sticky='n')
        bar = tk.Frame(left, bg=P)
        bar.pack(fill='x', pady=(0, 6))
        self.vbtn = {}
        for key, lab in (('src', 'Original'), ('flat', 'Flächen (2D)'), ('3d', '3D')):
            b = U.Btn(bar, lab, lambda k=key: self.set_view(k), '', None, padx=12)
            b.pack(side='left', padx=(0, 4))
            self.vbtn[key] = b
        self.b_under = U.Btn(bar, 'Unterseite', self.toggle_underside, '', None, padx=12)
        self.b_under.pack(side='left', padx=(0, 4))
        self.b_bg = U.Btn(bar, 'Hintergrund anklicken', self.toggle_bg_tool, '', None, padx=12)
        self.b_bg.pack(side='right')
        # ---------------------------------------------------------- rechts: Kopf, Leiste mit Bildlauf, Fuss
        right = tk.Frame(win, bg=P)
        right.grid(row=0, column=1, padx=(6, 12), pady=10, sticky='n')
        head = self._head = tk.Frame(right, bg=P)
        head.pack(fill='x')
        self.l_name = tk.Label(head, text=T('Kein Bild geladen'), bg=P, fg=F, font=U.FONT_H, anchor='w')
        self.l_name.pack(side='left')
        U.Btn(head, 'Bild öffnen...', self.cmd_open, '', None, padx=8).pack(side='right', anchor='n')
        self.l_info = tk.Label(right, text='', bg=P, fg=M, font=U.FONT, anchor='w')
        self.l_info.pack(fill='x')
        scroll = tk.Frame(right, bg=U.LINE)
        scroll.pack(fill='x', pady=(4, 0))
        self.oc = tk.Canvas(scroll, bg=P, highlightthickness=0)
        from . import aero
        self.osb = ttk.Scrollbar(scroll, orient='vertical', command=aero.scroll_cmd(self.oc), style=U.wide_sb(win))
        self.oc.configure(yscrollcommand=self.osb.set)
        self.oc.pack(side='left', fill='both', expand=True, padx=(1, 0), pady=1)
        self.osb.pack(side='right', fill='y')
        body = self.of = tk.Frame(self.oc, bg=P, padx=8, pady=2)
        self.oc.create_window(0, 0, anchor='nw', window=body)
        body.bind('<Configure>', lambda _e: self.oc.configure(scrollregion=self.oc.bbox('all')))

        def nowheel(wd):                                   # Mausrad soll die Leiste rollen, nicht den Wert aendern
            wd.bind('<MouseWheel>', lambda e: (self._win_wheel(e), 'break')[1])
            return wd

        def check(parent, text, key, model=False, **pk):
            src = self.mopts if model else self.opts
            var = tk.BooleanVar(value=bool(src[key]))
            cmd = (lambda: self.set_model(key, bool(var.get()))) if model else (lambda: self.set_opt(key, bool(var.get())))
            cb = tk.Checkbutton(parent, text=T(text), variable=var, command=cmd, bg=P, fg=F,
                                selectcolor=U.PANEL2, activebackground=P, activeforeground=F, font=U.FONT, anchor='w')
            cb.pack(**(pk or dict(fill='x')))
            self.w[key] = var
            return cb

        def slider(parent, label, key):
            lo, hi = RANGE[key]
            row = tk.Frame(parent, bg=P)
            row.pack(fill='x', pady=1)
            tk.Label(row, text=T(label), bg=P, fg=F, font=U.FONT, width=17, anchor='w').pack(side='left')
            val = tk.Label(row, text=str(self.opts[key]), bg=P, fg=M, font=U.FONT_B, width=4, anchor='e')
            val.pack(side='right')
            s = nowheel(ttk.Scale(row, from_=lo, to=hi, orient='horizontal', command=lambda v, k=key: self._slid(k, v)))
            s.set(self.opts[key])
            s.pack(side='left', fill='x', expand=True, padx=(6, 0))
            self.w[key], self.w[key + '_val'] = s, val

        def combo(parent, label, key, items, model=False, width=16):
            src = self.mopts if model else self.opts
            row = tk.Frame(parent, bg=P)
            row.pack(fill='x', pady=1)
            tk.Label(row, text=T(label), bg=P, fg=F, font=U.FONT, width=17, anchor='w').pack(side='left')
            cb = nowheel(ttk.Combobox(row, state='readonly', values=[T(t) for _k, t in items], font=U.FONT, width=width))
            cb.current([k for k, _t in items].index(src[key]))
            cb.pack(side='left', padx=(6, 0))
            if model:
                cb.bind('<<ComboboxSelected>>', lambda _e: self.set_model(key, items[cb.current()][0]))
            else:
                cb.bind('<<ComboboxSelected>>', lambda _e: self.set_opt(key, items[cb.current()][0]))
            self.w[key] = cb
            return row

        def numrow(parent, cells):
            """Zeile aus Zahlenfeldern des Modells: cells = ((Beschriftung, Schluessel), ...)."""
            row = tk.Frame(parent, bg=P)
            row.pack(fill='x', pady=1)
            for i, (lab, key) in enumerate(cells):
                tk.Label(row, text=T(lab), bg=P, fg=F, font=U.FONT, width=17 if i == 0 else 0, anchor='w').pack(side='left', padx=(0 if i == 0 else 12, 0))
                var = tk.StringVar(value=self.fmtv(self.mopts[key]))
                e = ttk.Entry(row, textvariable=var, width=8)
                e.pack(side='left', padx=(6, 0))
                e.bind('<KeyRelease>', lambda _ev, k=key: self._model_edited(k))
                self.mv[key] = var
                self.w['e_' + key] = e
            return row

        self.fmtv = lambda v: ('%.3f' % v).rstrip('0').rstrip('.')
        # --- Farben
        sec = self._section(body, 'Farben')
        combo(sec, 'Farbmodus', 'mode', MODES)
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=1)
        tk.Label(row, text=T('Anzahl der Farben'), bg=P, fg=F, font=U.FONT, width=17, anchor='w').pack(side='left')
        self.v_colors = tk.StringVar(value=str(self.opts['colors']))
        sp = nowheel(ttk.Spinbox(row, from_=RANGE['colors'][0], to=RANGE['colors'][1], textvariable=self.v_colors, width=5,
                                 command=self._colors_changed))
        sp.pack(side='left', padx=(6, 0))
        sp.bind('<KeyRelease>', lambda _e: self._colors_changed())
        self.l_count = tk.Label(row, text='', bg=P, fg=M, font=U.FONT)
        self.l_count.pack(side='left', padx=8)
        check(sec, 'Ähnliche Farben verschmelzen', 'merge')
        slider(sec, 'Stärke', 'merge_strength')
        combo(sec, 'Sortieren nach', 'sort', SORTS)
        box = tk.Frame(sec, bg=U.LINE)
        box.pack(fill='x', pady=(4, 0))
        probe = ttk.Entry(sec, width=15)
        win.update_idletasks()
        self.row_h = probe.winfo_reqheight() + 4
        probe.destroy()
        self.lc = tk.Canvas(box, height=int(5.4 * self.row_h), width=U.px(box, 390), bg=U.PANEL2, highlightthickness=0, takefocus=1)
        sb = ttk.Scrollbar(box, orient='vertical', command=self.lc.yview)
        self.lc.configure(yscrollcommand=sb.set)
        self.lc.pack(side='left', fill='both', expand=True, padx=(1, 0), pady=1)
        sb.pack(side='right', fill='y')
        self.lf = tk.Frame(self.lc, bg=U.PANEL2)
        self.lc.create_window(0, 0, anchor='nw', window=self.lf)
        self.lf.bind('<Configure>', lambda _e: self.lc.configure(scrollregion=self.lc.bbox('all')))
        tk.Label(sec, text=T('Farbfeld = Farbe ändern   Name = umbenennen   Strg+Klick = mehrere wählen'), bg=P, fg=M,
                 font=U.FONT, anchor='w').pack(fill='x')
        tk.Label(sec, text=T('Entf = Gewähltes weglassen   Strg+Z = rückgängig'), bg=P, fg=M, font=U.FONT, anchor='w').pack(fill='x')
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=(3, 0))
        U.Btn(row, 'Zusammenführen', self.cmd_merge, '', None, padx=7, pady=3).pack(side='left', padx=(0, 4))
        U.Btn(row, 'Teil umfärben...', self.cmd_part_color, '', None, padx=7, pady=3).pack(side='left', padx=(0, 4))
        U.Btn(row, 'Teil weglassen', self.cmd_part_off, '', None, padx=7, pady=3).pack(side='left', padx=(0, 4))
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=(3, 0))
        U.Btn(row, 'Rückgängig', self.cmd_undo, '', None, padx=7, pady=3).pack(side='left', padx=(0, 4))
        U.Btn(row, 'Zurücksetzen', self.cmd_reset, '', None, padx=7, pady=3).pack(side='left')
        self.l_part = tk.Label(sec, text='', bg=P, fg=M, font=U.FONT, anchor='w')
        self.l_part.pack(fill='x')
        # --- Hintergrund
        sec = self._section(body, 'Hintergrund')
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x')
        check(row, 'Automatisch entfernen', 'bg_auto', side='left')
        U.Btn(row, 'Klicks zurücknehmen', self.cmd_seeds_clear, '', None, padx=7, pady=3).pack(side='right')
        slider(sec, 'Toleranz', 'bg_tol')
        self.l_bg = tk.Label(sec, text='', bg=P, fg=M, font=U.FONT, anchor='w')
        self.l_bg.pack(fill='x')
        # --- Umrisse
        sec = self._section(body, 'Umrisse')
        slider(sec, 'Detail', 'detail')
        slider(sec, 'Glättung', 'smooth')
        slider(sec, 'Ecken erhalten', 'corner')
        # --- Ausgabe
        sec = self._section(body, 'Ausgabe')
        check(sec, 'Gleiche Farben zu einem Teil zusammenfassen', 'combine')
        check(sec, 'Farbwert im Namen (Hex bzw. CMYK)', 'values')
        g = tk.Frame(sec, bg=P)
        g.pack(anchor='w', pady=(2, 0))
        try:
            h0 = max(0.01, float(st.get('height', 1.0)))
        except (TypeError, ValueError):
            h0 = 1.0
        try:
            self.long0 = max(1.0, float(st.get('size', 100.0)))
        except (TypeError, ValueError):
            self.long0 = 100.0
        self.v_h = tk.StringVar(value=self.fmtv(h0))
        self.v_w = tk.StringVar(value='')
        self.v_d = tk.StringVar(value='')
        self.v_pct = tk.StringVar(value=self.fmtv(self.long0))
        self.lock = tk.BooleanVar(value=True)
        cells = (('Breite X (mm)', self.v_w, 0, 0), ('Länge Y (mm)', self.v_d, 0, 2),
                 ('Höhe Z (mm)', self.v_h, 1, 0), ('Skalierung (%)', self.v_pct, 1, 2))
        self.ents = {}
        for lab, var, r, c in cells:
            tk.Label(g, text=T(lab), bg=P, fg=F, font=U.FONT).grid(row=r, column=c, padx=(0 if c == 0 else 12, 6), pady=2, sticky='w')
            e = ttk.Entry(g, textvariable=var, width=9)
            e.grid(row=r, column=c + 1, pady=2, sticky='w')
            e.bind('<KeyRelease>', lambda _ev, k=lab: self._edited(k))
            self.ents[lab] = e
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x')
        tk.Checkbutton(row, text=T('Proportional'), variable=self.lock, bg=P, fg=F, selectcolor=U.PANEL2, activebackground=P,
                       activeforeground=F, font=U.FONT).pack(side='left')
        tk.Label(row, text=T('100 % = längste Seite 100 mm'), bg=P, fg=M, font=U.FONT).pack(side='left', padx=8)
        # --- Passung
        sec = self._section(body, 'Passung (Teile einzeln drucken und zusammenstecken)')
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x')
        check(row, 'Toleranz zwischen den Teilen', 'fit_on', model=True, side='left')
        var = tk.StringVar(value=self.fmtv(self.mopts['fit']))
        e = ttk.Entry(row, textvariable=var, width=8)
        e.pack(side='left', padx=(8, 4))
        e.bind('<KeyRelease>', lambda _ev: self._model_edited('fit'))
        self.mv['fit'] = var
        tk.Label(row, text='mm', bg=P, fg=F, font=U.FONT).pack(side='left')
        tk.Label(sec, text=T('Jedes Teil wird ringsum um diesen Wert kleiner\n(Fuge zwischen zwei Teilen = doppelter Wert).\nAuch der Rand der Grundplatte geht um diesen Wert zurück\nund schließt so mit den Teilen ab.'),
                 bg=P, fg=M, font=U.FONT, anchor='w', justify='left').pack(fill='x')
        # --- Kontur (seit 0.137.0, Nutzer 2026-12-13: "Konturverstärkung ... mit 0,05mm schritten erweitert oder reduziert.
        # "+" und "-" button daneben ... die farbe wählen lassen, falls schwarz nicht die kontur sein sollte")
        sec = self._section(body, 'Kontur (feine Linien druckbar machen)')
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x')
        check(row, 'Konturverstärkung', 'cont_on', model=True, side='left')
        self.b_cont_minus = U.Btn(row, '−', lambda: self.cont_step(-1), '', None, padx=9, pady=1, font=U.FONT_B)
        self.b_cont_minus.pack(side='right')
        self.b_cont_plus = U.Btn(row, '+', lambda: self.cont_step(1), '', None, padx=9, pady=1, font=U.FONT_B)
        self.b_cont_plus.pack(side='right', padx=(4, 3))
        tk.Label(row, text='mm', bg=P, fg=F, font=U.FONT).pack(side='right', padx=(3, 6))
        var = tk.StringVar(value=self.fmtv(self.mopts['cont_d']))
        e = ttk.Entry(row, textvariable=var, width=6)
        e.pack(side='right')
        e.bind('<KeyRelease>', lambda _ev: self._cont_typed())
        self.mv['cont_d'] = var
        self.w['e_cont_d'] = e
        lo, hi = sg.CONT_RANGE
        # in Schritten zu 0,05 mm: Klick in die Rinne und Pfeiltasten gehen bei ttk.Scale um 1 (Pruefung 0.137.0: sonst 1 mm)
        s = nowheel(ttk.Scale(row, from_=round(lo / sg.CONT_STEP), to=round(hi / sg.CONT_STEP), orient='horizontal',
                              command=self._cont_slid))
        s.set(self.mopts['cont_d'] / sg.CONT_STEP)
        s.pack(side='left', fill='x', expand=True, padx=(8, 8))
        self.w['cont_scale'] = s
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=1)
        tk.Label(row, text=T('Farbe der Kontur'), bg=P, fg=F, font=U.FONT, width=17, anchor='w').pack(side='left')
        cb_ = nowheel(ttk.Combobox(row, state='readonly', width=22, values=()))
        cb_.pack(side='left', padx=(6, 0))
        cb_.bind('<<ComboboxSelected>>', lambda _e: self._cont_pick())
        self.w['cont_color'] = cb_
        self.sw_cont = tk.Label(row, bg=P, width=4, relief='solid', bd=1)
        self.sw_cont.pack(side='left', padx=(6, 0))
        self._cont_colors = []
        tk.Label(sec, text=T('Die Kontur wird ringsum um diesen Wert breiter (+) oder schmaler (−),\nLinien also um den doppelten Wert. Sie wächst nur in die Nachbarteile:\nUmriss und Löcher des Motivs bleiben. Danach gilt die Toleranz.'),
                 bg=P, fg=M, font=U.FONT, anchor='w', justify='left').pack(fill='x')
        self.l_cont = tk.Label(sec, text='', bg=P, fg=M, font=U.FONT, anchor='w', justify='left')
        self.l_cont.pack(fill='x')
        # --- Grundplatte
        sec = self._section(body, 'Grundplatte')
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x')
        check(row, 'Grundplatte hinzufügen', 'plate_on', model=True, side='left')
        self.sw_plate = tk.Label(row, bg=self.mopts['plate_color'], width=4, relief='solid', bd=1, cursor='hand2')
        self.sw_plate.pack(side='right', padx=(6, 0))
        self.sw_plate.bind('<Button-1>', lambda _e: self.cmd_plate_color())
        tk.Label(row, text=T('Farbe'), bg=P, fg=F, font=U.FONT).pack(side='right')
        combo(sec, 'Form', 'plate_form', PLATE_FORMS, model=True, width=20)
        numrow(sec, (('Höhe (mm)', 'plate_h'), ('Rand (mm)', 'plate_margin')))
        numrow(sec, (('Eckenradius (mm)', 'plate_radius'),))
        check(sec, 'Löcher in der Platte füllen', 'plate_fill', model=True)
        tk.Label(sec, text=T('Umriss: eine ausgefüllte Form wie das Motiv, ohne Hintergrund.\nRechteck: so groß wie das ganze Motiv (verbindet lose Teile).'), bg=P, fg=M,
                 font=U.FONT, anchor='w', justify='left').pack(fill='x')
        self.l_plate = tk.Label(sec, text='', bg=P, fg=M, font=U.FONT, anchor='w', justify='left')
        self.l_plate.pack(fill='x')
        # --- Magnete
        sec = self._section(body, 'Magnete (Aussparungen in der Grundplatte, von unten)')
        check(sec, 'Aussparungen für Magnete', 'mag_on', model=True)
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=1)
        self.l_mag = tk.Label(row, text='', bg=P, fg=F, font=U.FONT_B, anchor='w')
        self.l_mag.pack(side='left')
        U.Btn(row, 'Magnet wählen...', self.cmd_magnet_list, '', None, padx=7, pady=3).pack(side='right')
        combo(sec, 'Form', 'mag_form', MAG_FORMS, model=True)
        numrow(sec, (('Länge / Ø (mm)', 'mag_a'), ('Breite (mm)', 'mag_b')))
        numrow(sec, (('Höhe (mm)', 'mag_h'), ('Toleranz (mm)', 'mag_tol')))
        row = numrow(sec, (('Drehung (°)', 'mag_angle'),))
        tk.Label(row, text=T('Anzahl'), bg=P, fg=F, font=U.FONT).pack(side='left', padx=(12, 0))
        self.v_magn = tk.StringVar(value=str(self.mopts['mag_n']))
        sp = nowheel(ttk.Spinbox(row, from_=0, to=MAG_MAX, textvariable=self.v_magn, width=4, command=self._magn_changed))
        sp.pack(side='left', padx=(6, 0))
        sp.bind('<KeyRelease>', lambda _e: self._magn_changed())
        row = tk.Frame(sec, bg=P)
        row.pack(fill='x', pady=(3, 0))
        self.b_mag = U.Btn(row, 'Setzen / verschieben', self.toggle_mag_tool, '', None, padx=7, pady=3)
        self.b_mag.pack(side='left', padx=(0, 4))
        U.Btn(row, 'Automatisch verteilen', self.cmd_mag_auto, '', None, padx=7, pady=3).pack(side='left')
        self.l_magpos = tk.Label(sec, text='', bg=P, fg=M, font=U.FONT, anchor='w', justify='left')
        self.l_magpos.pack(fill='x', pady=(0, 6))
        # --- Fuss: bleibt sichtbar
        foot = tk.Frame(right, bg=P)
        foot.pack(fill='x')
        self.stat = tk.Label(foot, text=T('Bitte ein Bild öffnen.'), bg=P, fg=M, font=U.FONT, justify='left', anchor='nw', height=3)
        self.stat.pack(fill='x', pady=(6, 0))
        bf = tk.Frame(foot, bg=P)
        bf.pack(fill='x', pady=(4, 0))
        U.Btn(bf, 'Standard wiederherstellen', self.cmd_defaults, '', None, padx=8).pack(side='left')
        U.Btn(bf, 'Ins Projekt übernehmen', self.ok, '', None, padx=8, bg=U.HONEY, fg='#1b1b1b').pack(side='right', padx=(4, 0))
        U.Btn(bf, 'SVG speichern...', self.cmd_save, '', None, padx=8).pack(side='right', padx=4)
        U.Btn(bf, 'Abbrechen', self.close, '', None, padx=8).pack(side='right', padx=4)
        win.bind('<Escape>', lambda _e: self.close())
        win.bind('<Delete>', self._key_delete)
        win.bind('<Control-z>', self._key_undo)
        win.bind('<MouseWheel>', self._win_wheel)
        # Groessen: Vorschau nach dem Bildschirm, die Leiste fuellt die Hoehe daneben
        win.update_idletasks()
        sw, sh = U.work_area(app)[2:]                          # Bildschirm, auf dem HoneyCAD liegt, ohne Taskleiste (0.164.0)
        opt_w = body.winfo_reqwidth()
        self.stat.configure(wraplength=max(300, opt_w))
        # (lange Hinweise sonst breiter als die Leiste: body padx 2x8, dazu Rand und padx des Labels)
        self.l_cont.configure(wraplength=max(300, opt_w - 22))
        self.tip = tk.Label(left, text='\n', bg=P, fg=M, font=U.FONT, anchor='nw', justify='left', height=2)
        tip_h = self.tip.winfo_reqheight() + 6
        bar_h = bar.winfo_reqheight() + 6
        self.ph = int(max(MIN_H, min(sh - 300, 0.78 * sh)))
        self.pw = int(max(MIN_W, min(self.ph * 1.15, sw - opt_w - 140)))
        fixed = head.winfo_reqheight() + self.l_info.winfo_reqheight() + foot.winfo_reqheight() + 8
        self.oc.configure(width=opt_w, height=int(max(160, min(body.winfo_reqheight(), bar_h + self.ph + tip_h - fixed))))
        self.cv = tk.Canvas(left, width=self.pw, height=self.ph, bg=U.PANEL2, highlightthickness=1, highlightbackground=U.LINE, takefocus=1)
        self.cv.pack()
        self.tip.configure(wraplength=self.pw)
        self.tip.pack(fill='x', pady=(4, 0))
        self.cam = Camera()
        self.cam.set_size(self.pw, self.ph)
        self.cam.yaw, self.cam.pitch = CAM_YAW, CAM_PITCH
        self.cam.ortho = False
        self.cv.bind('<ButtonPress-1>', self._down)
        self.cv.bind('<B1-Motion>', self._drag)
        self.cv.bind('<ButtonRelease-1>', self._up)
        self.cv.bind('<ButtonPress-3>', self._pan_down)
        self.cv.bind('<B3-Motion>', self._pan_drag)
        self.cv.bind('<ButtonPress-2>', self._pan_down)
        self.cv.bind('<B2-Motion>', self._pan_drag)
        # Profile (seit 0.133.0, Nutzer: "neben dem button "Bild öffnen..." einen button ... "Profil Wählen"? Darunter dann das
        # gewählte profil anzeigen ... Wenn nicht gespiechert, dann "Individuell...""): erst jetzt, alle Felder stehen
        from .profilemode import ProfileBar
        self.profile = ProfileBar(self._head, app, 'SVG_Generator', 'SVG Generator', self.profile_get, self.apply_settings,
                                  sg.profile_defaults, owner=win)
        self.profile.frame.pack(side='right', padx=(0, 8), anchor='n')
        win.update_idletasks()
        U.place_on_screen(win, app, 60, 30)
        win.protocol('WM_DELETE_WINDOW', self.close)
        self._building = False
        self._model_labels()
        self.set_view('flat')
        if path:
            self.open(path)
        from . import aero
        from .hollowmode import theme_follow
        self._aero_was = aero.ACTIVE
        theme_follow(app, self.cv, self._theme)                  # Designwechsel bei offenem Fenster

    def _theme(self):
        """Nach einem Designwechsel von/zu Aero (ui.App.theme_hook): Vorschau neu zeichnen - ihr Bild hat den Hintergrund des
        Designs eingerechnet (die Ueberschriften schalten selbst um, aero_head). Hell <-> Dunkel bleibt wie bisher."""
        from . import aero
        from .hollowmode import aero_heads_follow
        if aero.ACTIVE != self._aero_was:
            self._aero_was = aero.ACTIVE
            aero_heads_follow(self.win)                          # nach Aero: in Hell/Dunkel gebaute Ueberschriften -> Glanzband
            self._draw()

    def _section(self, parent, title):
        U = self.U
        # flach wie bisher (Honig, gestreckt, pady (7, 1)); Aero (0.140.0): Aqua-Band (Honig auf hellem Blau war kaum lesbar) -
        # auch nach einem Designwechsel bei offenem Fenster (aero_head schaltet in beide Richtungen um)
        from .hollowmode import aero_head
        aero_head(parent, T(title), U, pady=(7, 1), flat_fg='HONEY', flat_pady=(7, 1))
        f = tk.Frame(parent, bg=U.PANEL)
        f.pack(fill='x')
        return f

    # ------------------------------------------------------------------ Bild
    def cmd_open(self):
        from tkinter import filedialog
        p = filedialog.askopenfilename(parent=self.win, initialdir=self.app._work_dir(), title='Bild öffnen', filetypes=image_types())
        if p:
            self.open(p)

    def open(self, path):
        """Bild laden und sofort rechnen. -> True, wenn es geklappt hat."""
        from tkinter import messagebox
        try:
            self.win.configure(cursor='watch')
            self.win.update_idletasks()
            gen = sg.Generator(sg.load_image(path), os.path.basename(path))
        except Exception as ex:  # noqa
            messagebox.showerror(T('SVG Generator'), T('Bild konnte nicht gelesen werden:\n%s') % ex, parent=self.win)
            return False
        finally:
            self.win.configure(cursor='')
        self.gen, self.path = gen, path
        self.rows = {}
        self.seeds, self.part, self.sel_keys, self.mag_pos = [], None, [], None
        self._undo = []
        self.zoom, self.center = 1.0, (0.5, 0.5)
        self._fit3d = True
        self.l_name.configure(text=os.path.basename(path))
        w0, h0 = gen.src_size
        txt = T('%d x %d Bildpunkte') % (w0, h0)
        if abs(gen.scale - 1.0) > 1e-6:
            txt += '   ' + (T('(gerechnet wird mit %d x %d)') % (gen.W, gen.H))
        self.l_info.configure(text=txt)
        self._recompute()
        return True

    # ------------------------------------------------------------------ Einstellungen
    def set_opt(self, key, value, now=False):
        if key in RANGE:
            value = int(min(RANGE[key][1], max(RANGE[key][0], int(round(float(value))))))
        if self.opts.get(key) == value:
            return
        self.opts[key] = value
        if key + '_val' in self.w:
            self.w[key + '_val'].configure(text=str(value))
        if now:
            self._recompute()
        else:
            self._schedule()

    def _slid(self, key, v):
        if self._building:
            return
        self.set_opt(key, v)

    def cmd_defaults(self):
        from tkinter import messagebox
        if messagebox.askyesno(T('SVG Generator'), T('Alle Einstellungen des SVG Generators auf Standard zurücksetzen?\n\n'
                                                     'Farbänderungen und Hintergrund-Klicks am Bild bleiben.'), parent=self.win):
            self.reset_defaults()

    def reset_defaults(self):
        """Alle Einstellungen (Farben, Hintergrund, Umrisse, Ausgabe, Groesse, Passung, Grundplatte, Magnete) auf die
        Standardwerte. Aenderungen am Bild (Farben, Teile, Hintergrund-Klicks) bleiben."""
        self.apply_settings(sg.profile_defaults())
        self.stat.configure(text=T('Einstellungen auf Standard zurückgesetzt.') + ('\n' + self.stat.cget('text') if self.gen is not None else ''))

    def profile_get(self):
        """Einstellungen fuer Profile (seit 0.133.0): Bild-Einstellungen, Modell, Hoehe Z, Skalierung - wie das Fenster sie zeigt"""
        st = {k: self.opts[k] for k in KEEP}
        o = self.model_opts() or self.mopts
        st.update({k: o[k] for k in sg.MODEL_DEFAULTS})
        st['height'] = self._num(self.v_h) or 1.0
        st['size'] = self._num(self.v_pct) or self.long0
        return st

    def apply_settings(self, st):
        """Einstellungen uebernehmen (Profil laden, Standard). Aenderungen am Bild (Farben, Teile, Hintergrund-Klicks) bleiben."""
        opts, mopts, h0, long0 = clean_settings(st)
        self._building = True
        try:
            self.opts = opts
            for k in RANGE:
                if k == 'colors':
                    self.v_colors.set(str(self.opts[k]))
                else:
                    self.w[k].set(self.opts[k])
                    self.w[k + '_val'].configure(text=str(self.opts[k]))
            self.w['mode'].current([k for k, _t in MODES].index(self.opts['mode']))
            self.w['sort'].current([k for k, _t in SORTS].index(self.opts['sort']))
            for k in ('merge', 'bg_auto', 'combine', 'values'):
                self.w[k].set(bool(self.opts[k]))
            self.mopts = mopts
            for k, dv in mopts.items():
                if k in self.mv:
                    self.mv[k].set(self.fmtv(dv))
                elif isinstance(dv, bool):
                    self.w[k].set(dv)
            self.w['plate_form'].current([k for k, _t in PLATE_FORMS].index(self.mopts['plate_form']))
            self.w['mag_form'].current([k for k, _t in MAG_FORMS].index(self.mopts['mag_form']))
            self.v_magn.set(str(self.mopts['mag_n']))
            self.sw_plate.configure(bg=self.mopts['plate_color'])
            self.w['cont_scale'].set(self.mopts['cont_d'] / sg.CONT_STEP)
            self.mag_pos = None
            self.long0 = long0
            self.v_h.set(self.fmtv(h0))
            self.v_pct.set(self.fmtv(long0))
            self.lock.set(True)
            self.v_w.set('')
            self.v_d.set('')
        finally:
            self._building = False
        if self._job:                                       # anstehendes Neuzeichnen wuerde die Meldung gleich wieder ersetzen
            self.win.after_cancel(self._job)
            self._job, self._job_full = None, False
        if self.tool == 'mag':
            self._set_tool(None)
        self._model_labels()
        if self.gen is not None:
            self._recompute()

    def _colors_changed(self):
        try:
            n = int(self.v_colors.get())
        except ValueError:
            return
        if RANGE['colors'][0] <= n <= RANGE['colors'][1]:
            self.set_opt('colors', n)

    def _num(self, var, lo=1e-6):
        try:
            v = float(var.get().replace(',', '.'))
            return v if v > lo else None
        except ValueError:
            return None

    def _edited(self, which):
        o0, o1 = self.base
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
                self.v_pct.set(self.fmtv(max(w / o0, d / o1) * 100))
        self._schedule(250, draw_only=True)

    def values(self):
        h, w, d = self._num(self.v_h), self._num(self.v_w), self._num(self.v_d)
        if None in (h, w, d):
            return None
        return dict(height=h, size=(w, d))

    def _set_base(self):
        """Groesse bei 100 % aus der Huelle der Flaechen; die Felder folgen der Skalierung."""
        bb = self.gen.bbox(T)
        if bb is None:
            return
        bw, bh = max(bb[2] - bb[0], 1e-9), max(bb[3] - bb[1], 1e-9)
        f = 100.0 / max(bw, bh)
        old = self.base
        self.base = (bw * f, bh * f)
        p = self._num(self.v_pct) or self.long0
        if not self.v_w.get() or self.lock.get() or old != self.base:
            self.v_w.set(self.fmtv(self.base[0] * p / 100.0))
            self.v_d.set(self.fmtv(self.base[1] * p / 100.0))

    # ------------------------------------------------------------------ Modell: Toleranz, Grundplatte, Magnete
    def set_model(self, key, value, draw=True):
        """Eine Einstellung des Modells setzen (auch aus Tests); Zahlenfelder und Haken folgen."""
        if key in MNUM:
            value = float(min(MNUM[key][1], max(MNUM[key][0], float(value))))
            if key in self.mv and self._mnum(key) != value:
                self.mv[key].set(self.fmtv(value))
        elif key == 'mag_n':
            value = int(min(MAG_MAX, max(0, int(value))))
            self.v_magn.set(str(value))
            self.mag_pos = None
        self.mopts[key] = value
        if key in self.w and isinstance(self.w[key], tk.BooleanVar):
            self.w[key].set(bool(value))
        if key in ('plate_form', 'mag_form') and key in self.w:
            items = PLATE_FORMS if key == 'plate_form' else MAG_FORMS
            self.w[key].current([k for k, _t in items].index(value))
        if key == 'mag_on' and value and not self.mopts['plate_on']:
            self.mopts['plate_on'] = True                   # ohne Platte keine Aussparung
            self.w['plate_on'].set(True)
        if key == 'plate_color':
            self.sw_plate.configure(bg=value)
        self._model_labels()
        if draw:
            self._schedule(120, draw_only=True)

    def _mnum(self, key):
        try:
            v = float(self.mv[key].get().replace(',', '.').replace('−', '-'))
        except (ValueError, KeyError):
            return None
        lo, hi = MNUM[key]
        return v if lo <= v <= hi else None

    def _model_edited(self, key):
        v = self._mnum(key)
        if v is None:
            return
        self.mopts[key] = v
        self._model_labels()
        self._schedule(250, draw_only=True)

    def model_opts(self):
        """Einstellungen des Modells; None, wenn ein Zahlenfeld nicht stimmt."""
        o = dict(self.mopts)
        for key in MNUM:
            v = self._mnum(key)
            if v is None:
                return None
            o[key] = v
        return o

    def _magn_changed(self):
        try:
            n = int(self.v_magn.get())
        except ValueError:
            return
        if 0 <= n <= MAG_MAX and (n != self.mopts['mag_n'] or self.mag_pos is not None):
            self._push()
            self.mopts['mag_n'] = n
            self.mag_pos = None
            self._schedule(120, draw_only=True)

    def _model_labels(self):
        o = self.mopts
        self.l_mag.configure(text=T(dict(MAG_FORMS)[o['mag_form']]) + '  ' + sg.magnet_text(o['mag_form'], o['mag_a'], o['mag_b'], o['mag_h']))
        try:
            self.w['e_mag_b'].configure(state='normal' if o['mag_form'] == 'bar' else 'disabled')
            self.w['e_plate_radius'].configure(state='normal' if o['plate_form'] == 'rect' else 'disabled')
        except (KeyError, tk.TclError):
            pass

    def cmd_plate_color(self):
        from tkinter import colorchooser
        c = colorchooser.askcolor(color=self.mopts['plate_color'], parent=self.win, title=T('Farbe der Grundplatte'))[1]
        if c:
            self.set_model('plate_color', sg.hex_of(sg.rgb_of(c)))

    # --- Konturverstaerkung (seit 0.137.0): Regler, Feld und +/- in Schritten von 0,05 mm, Farbe aus den Farben des Motivs.
    # Jede Bedienung daran setzt den Haken (sonst aendert sich in der Vorschau nichts).
    def _cont_value(self):
        v = self._mnum('cont_d')
        return self.mopts['cont_d'] if v is None else v

    def _cont_scale(self, value):
        self._cont_lock = True
        try:
            self.w['cont_scale'].set(value / sg.CONT_STEP)
        finally:
            self._cont_lock = False

    def _cont_set(self, value, scale=True):
        lo, hi = sg.CONT_RANGE
        value = round(min(hi, max(lo, float(value))), 3)               # (so viele Stellen, wie das Feld zeigt)
        if scale:
            self._cont_scale(value)
        if not self.mopts['cont_on']:
            self.set_model('cont_on', True, draw=False)
        self.set_model('cont_d', value)

    def cont_step(self, sign):
        """+ / -: Kontur um einen Schritt (0,05 mm ringsum) breiter / schmaler - ab dem Wert im Feld (getippte Werte bleiben genau)."""
        self._cont_set(self._cont_value() + sign * sg.CONT_STEP)

    def _cont_slid(self, v):
        if self._building or self._cont_lock:
            return
        # Regler rastet in 0,05-mm-Schritten ein - auch sichtbar: Pfeiltaste / Klick in die Rinne addieren 1 auf den Rohwert,
        # von einem getippten Zwischenwert (0,125 = 2,5) aus ging sonst jeder zweite Druck ins Leere, der naechste 2 Schritte.
        # Genau auf der Mitte geht es zum naechsten Schritt in Richtung des bisherigen Werts (0,125 -> 0,15 bzw. 0,1).
        x = float(v)
        k = math.floor(x + 0.5)
        if abs(abs(x - math.floor(x)) - 0.5) < 1e-9:
            k = math.floor(x) if x > self.mopts['cont_d'] / sg.CONT_STEP else math.ceil(x)
        d = round(k * sg.CONT_STEP, 4)
        if abs(x - k) > 1e-9:
            self._cont_scale(d)
        if abs(d - self.mopts['cont_d']) < 1e-9 and self.mopts['cont_on']:
            return
        self._cont_set(d, scale=False)

    def _cont_typed(self):
        v = self._mnum('cont_d')
        cur = self.mopts['cont_d']                                  # nur bei neuem Wert (Tab, Enter, Pfeile aendern nichts;
        if v is None or abs(v - cur) < 1e-12 or abs(v - float(self.fmtv(cur))) < 1e-12:   # Profil mit 4 Stellen zeigt 3)
            return
        self._cont_scale(v)
        if not self.mopts['cont_on']:
            self.set_model('cont_on', True, draw=False)
        self._model_edited('cont_d')

    def _cont_pick(self):
        i = self.w['cont_color'].current()
        if 0 <= i < len(self._cont_colors):
            if not self.mopts['cont_on']:
                self.set_model('cont_on', True, draw=False)
            self.set_model('cont_color', self._cont_colors[i])

    def _cont_refresh(self, ci):
        """Auswahl der Konturfarbe (die Farben des Motivs, wie sie gerade sind), Farbfeld und Hinweis zu den Stuecken."""
        if not hasattr(self, 'l_cont'):
            return
        items = [(x['full'], str(x['color']).lower()) for x in self.gen.groups(T) if not x['off']] if self.gen is not None else []
        self._cont_colors = [c for _n, c in items]
        cb = self.w['cont_color']
        cb.configure(values=[n for n, _c in items])
        eff = ci['color'] if ci else None
        name = ''
        if eff in self._cont_colors:
            k = self._cont_colors.index(eff)
            cb.current(k)
            name = items[k][0]
        else:
            cb.set('')
        self.sw_cont.configure(bg=eff or self.U.PANEL)
        t = ''
        if ci:
            t = T('Kontur: %s') % (name or ci['name'])
            if ci['lost'] is not None and ci['pieces']:
                if not ci['lost'] and not ci['thin']:
                    t += '  –  ' + T('%d Stücke, alle bleiben') % ci['pieces']
                else:
                    bits = []
                    if ci['thin']:
                        bits.append(T('%d zu schmal (weniger als die Hälfte bleibt)') % ci['thin'])
                    if ci['lost']:
                        bits.append(T('%d fallen weg') % ci['lost'])
                    t += '  –  ' + (T('%d Stücke:') % ci['pieces']) + ' ' + ', '.join(bits)
            if ci.get('eaten'):                 # (die Statuszeile zeigt nur zwei Hinweise - Platte/Magnete gehen vor)
                t += '  –  ' + T('%d Teile verschwinden unter der verstärkten Kontur') % ci['eaten']
        self.l_cont.configure(text=t)

    def pick_magnet(self, form, a, b, h):
        """Magnet uebernehmen (aus der Liste oder aus Tests)."""
        self.set_model('mag_form', form, draw=False)
        self.set_model('mag_a', a, draw=False)
        self.set_model('mag_b', b, draw=False)
        self.set_model('mag_h', h, draw=False)
        if not self.mopts['mag_on']:
            self.set_model('mag_on', True, draw=False)
        self._schedule(60, draw_only=True)

    def cmd_magnet_list(self):
        o = self.mopts
        pk = MagnetPicker(self.win, self.U, (o['mag_form'], o['mag_a'], o['mag_b'], o['mag_h']))
        pk.win.grab_set()
        self.win.wait_window(pk.win)
        try:
            self.win.grab_set()
        except tk.TclError:
            pass
        if pk.result:
            self.pick_magnet(*pk.result)

    def toggle_mag_tool(self):
        self._set_tool(None if self.tool == 'mag' else 'mag')

    def cmd_mag_auto(self):
        if self.mag_pos is not None:
            self._push()
            self.mag_pos = None
            self._draw()

    def _layout(self):
        v, o = self.values(), self.model_opts()
        if self.gen is None or self.info is None or v is None or o is None:
            return None
        return self.gen.layout(v['size'], o, T, self.mag_pos)

    # --- Magnete von Hand: setzen, verschieben, wegnehmen (Lage als Anteil der Motiv-Huelle, v nach unten)
    def _mag_uv(self, fx, fy):
        bb = self.gen.bbox(T)
        return ((fx * self.gen.W - bb[0]) / max(bb[2] - bb[0], 1e-9), (fy * self.gen.H - bb[1]) / max(bb[3] - bb[1], 1e-9))

    def _mag_ready(self):
        """-> (layout, Liste der Lagen) oder None, wenn Platte / Magnete nicht eingeschaltet sind."""
        try:
            lay = self._layout()
        except Exception:  # noqa
            lay = None
        if lay is None or lay['plate'] is None or not self.mopts['mag_on']:
            self.stat.configure(text=T('Erst „Grundplatte hinzufügen“ und „Aussparungen für Magnete“ einschalten.'))
            return None
        return lay, (list(lay['mag_uv']) if self.mag_pos is None else list(self.mag_pos))

    def mag_hit(self, u, v):
        """Nummer des Magneten an dieser Stelle oder None."""
        r = self._mag_ready()
        if r is None:
            return None
        lay, pos = r
        o = self.model_opts()
        reach = sg.magnet_reach(o['mag_form'], o['mag_a'], o['mag_b'], o['mag_tol'])
        best, bd = None, reach
        for i, (pu, pv) in enumerate(pos):
            d = math.hypot((pu - u) * lay['size'][0], (pv - v) * lay['size'][1])
            if d <= bd:
                best, bd = i, d
        return best

    def _mag_set(self, pos, draw=True):
        self.mag_pos = [(float(u), float(v)) for u, v in pos]
        self.mopts['mag_n'] = len(pos)
        self.v_magn.set(str(len(pos)))
        if draw:
            self._draw()

    def mag_add(self, u, v):
        """Magnet an der Stelle (u, v) setzen. -> seine Nummer oder None."""
        r = self._mag_ready()
        if r is None or len(r[1]) >= MAG_MAX:
            return None
        self._push()
        self._mag_set(r[1] + [(u, v)])
        return len(self.mag_pos) - 1

    def mag_remove(self, i):
        r = self._mag_ready()
        if r is None or not (0 <= i < len(r[1])):
            return False
        self._push()
        pos = r[1]
        del pos[i]
        self._mag_set(pos)
        return True

    def mag_move(self, i, u, v, snap=True, push=True):
        """Magnet i an die Stelle (u, v) schieben; snap: rastet auf die Mittelachsen und auf die Flucht der anderen."""
        r = self._mag_ready()
        if r is None or not (0 <= i < len(r[1])):
            return False
        lay, pos = r
        w, d = lay['size']
        if snap:                                            # zuerst die Mitte, dann die anderen Magnete; je Richtung nur einmal
            su = sv_ = False
            for pu, pv in [(0.5, 0.5)] + [q for j, q in enumerate(pos) if j != i]:
                if not su and abs(pu - u) * w <= MAG_SNAP:
                    u, su = pu, True
                if not sv_ and abs(pv - v) * d <= MAG_SNAP:
                    v, sv_ = pv, True
        if push:
            self._push()
        pos[i] = (u, v)
        self._mag_set(pos)
        return True

    # ------------------------------------------------------------------ Rechnen
    def _schedule(self, delay=280, draw_only=False):
        if self._job:
            self.win.after_cancel(self._job)
        full = (not draw_only) or self._job_full
        self._job_full = full
        self._job = self.win.after(delay, self._recompute if full else self._draw_job)

    def _draw_job(self):
        self._job = None
        self._job_full = False
        self._draw()

    def _recompute(self):
        self._job = None
        self._job_full = False
        g = self.gen
        if g is None:
            return False
        g.set(bg_seeds=tuple(self.seeds), **self.opts)
        try:
            self.win.configure(cursor='watch')
            self.win.update_idletasks()
            self.info = g.compute()
            g.shapes(T)
        except Exception as ex:  # noqa
            self.info = None
            self.stat.configure(text=T(str(ex)))
            self._objs, self._objs_key = [], None
            self.cv.delete('all')
            for ch in self.lf.winfo_children():
                ch.destroy()
            self.rows = {}
            return False
        finally:
            self.win.configure(cursor='')
        if self.part is not None:
            r = g.region_at(self.part[0], self.part[1])
            self.part = (self.part[0], self.part[1], r) if r >= 0 else None
        self._refresh()
        return True

    def _refresh(self):
        """Nach dem Rechnen oder einer Farbaenderung: Liste, Groesse, Meldungen, Bild."""
        g = self.gen
        if g is None or self.info is None:
            return
        self._commit_names()
        groups = g.groups(T)
        self.sel_keys = [k for k in self.sel_keys if any(k == x['key'] for x in groups)]
        self._fill_list(groups)
        self._set_base()
        bg = g.background()
        self.l_count.configure(text=T('ergibt %d') % len(groups))
        if bg['kind'] == 'alpha':
            t = T('Das Bild ist freigestellt (durchsichtiger Hintergrund).')
        elif bg['kind'] == 'color':
            t = T('Hintergrund erkannt: %s (%d %% des Bildes)') % (sg.hex_of(bg['color']).upper(), round(100 * bg['share']))
        elif self.opts['bg_auto']:
            t = T('Kein einheitlicher Hintergrund gefunden - bei Bedarf anklicken.')
        else:
            t = ''
        if self.seeds:
            t = (t + '   ' if t else '') + (T('%d Klick(s)') % len(self.seeds))
        self.l_bg.configure(text=t)
        self._part_label()
        self._draw()

    def _status(self, lay):
        """Meldung unten (bleibt sichtbar) und die Hinweise bei Grundplatte / Magneten."""
        g = self.gen
        shapes = g.shapes(T)
        if not shapes:
            self.stat.configure(text=T('Es bleibt keine Fläche übrig.'))
            return
        nseg = sum(len(x[1]) for s in shapes for x in s['subs'])
        nparts = (len(lay['parts']) + (1 if lay['plate'] is not None else 0)) if lay else len(shapes)
        txt = T('%d Farben, %d Teile, %d Flächen, %d Kurvenstücke') % (
            len([x for x in g.groups(T) if not x['off']]), nparts, self.info['regions'], nseg)
        v = self.values()
        pl = mg = ''
        if lay is None:
            txt += '\n' + T('Bitte gültige Werte eingeben.')
        else:
            if lay['plate'] is not None and v:
                import numpy as np
                ap = np.vstack(lay['plate']['polys'])
                pl = T('Platte %s x %s mm, Gesamthöhe %s mm') % (self.fmtv(round(float(ap[:, 0].max() - ap[:, 0].min()), 2)),
                                                                self.fmtv(round(float(ap[:, 1].max() - ap[:, 1].min()), 2)),
                                                                self.fmtv(lay['plate']['h'] + v['height']))
            if lay['pockets'] is not None:
                n = len(lay['pockets']['pos'])
                mg = (T('%d von Hand gesetzt') if self.mag_pos is not None else T('%d selbst verteilt')) % n
                mg += '   ' + (T('Aussparung %s mm tief') % self.fmtv(lay['pockets']['depth']))
                if self._mdrag is not None and 0 <= self._mdrag['i'] < n:
                    x, y = lay['pockets']['pos'][self._mdrag['i']]
                    mg += '\n' + (T('Magnet %d: X %s mm, Y %s mm (von der Mitte)') % (self._mdrag['i'] + 1, self.fmtv(round(x, 2)), self.fmtv(round(y, 2))))
            elif self.mopts['mag_on'] and lay['plate'] is not None:
                mg = T('Kein Magnet gesetzt')
            notes = [(T(f) % a) if a is not None else T(f) for f, a in lay['notes']]
            if notes:
                txt += '\n' + '  '.join(notes[:2])
        self.l_plate.configure(text=pl)
        self.l_magpos.configure(text=mg)
        self._cont_refresh(lay.get('contour') if lay else None)
        self.stat.configure(text=txt)

    def _part_label(self):
        t = ''
        if self.part is not None and self.gen is not None:
            inf = self.gen.region_info(self.part[2], T)
            if inf:
                t = T('Gewähltes Teil: %s (%.1f %% der Fläche)') % (inf['name'], 100.0 * inf['share'])
                if inf['off']:
                    t += '  ' + T('- wird weggelassen')
        self.l_part.configure(text=t)

    # ------------------------------------------------------------------ Rueckgaengig, Entf
    def _push(self):
        if self.gen is None:
            return
        g = self.gen
        self._undo.append((copy.deepcopy(g.color_edits), dict(g.merges), copy.deepcopy(g.region_edits), list(self.seeds),
                           None if self.mag_pos is None else list(self.mag_pos), self.mopts['mag_n']))
        del self._undo[:-60]

    def cmd_undo(self):
        """Letzte Aenderung an Farben, Teilen, Hintergrund-Klicks oder Magneten zuruecknehmen."""
        if self.gen is None or not self._undo:
            return False
        ce, me, re_, seeds, mp, mn = self._undo.pop()
        g = self.gen
        g.color_edits, g.merges, g.region_edits = ce, me, re_
        self.mag_pos = mp
        self.mopts['mag_n'] = mn
        self.v_magn.set(str(mn))
        self.rows = {}                                      # getippte Namen nicht als neue Aenderung werten
        if seeds != self.seeds:
            self.seeds = seeds
            self._recompute()
        else:
            self._refresh()
        return True

    def _key_undo(self, _e=None):
        self.cmd_undo()
        return 'break'

    def _key_delete(self, e=None):
        """Entf: gewaehltes Teil weglassen, sonst die gewaehlten Farben. In Eingabefeldern bleibt Entf beim Text."""
        try:
            if e is not None and e.widget.winfo_class() in TEXT_WIDGETS:
                return None
        except Exception:  # noqa
            pass
        if self.delete_selected():
            return 'break'
        return None

    def delete_selected(self):
        """Das gewaehlte Teil (sonst die gewaehlten Farben) weglassen. -> True, wenn etwas gewaehlt war."""
        if self.gen is None or self.info is None:
            return False
        if self.part is not None:
            inf = self.gen.region_info(self.part[2], T)
            if inf and not inf['off']:
                self._push()
                self.gen.edit_region(self.part[0], self.part[1], off=True)
            self.part = None
            self._refresh()
            return True
        if self.sel_keys:
            self._push()
            for k in self.sel_keys:
                self.gen.edit_color(k, off=True)
            self.sel_keys = []
            self._refresh()
            return True
        return False

    # ------------------------------------------------------------------ Farbliste
    def _fill_list(self, groups):
        U = self.U
        for ch in self.lf.winfo_children():
            ch.destroy()
        self.rows = {}
        for g in groups:
            key = g['key']
            bg = U.SEL if key in self.sel_keys else U.PANEL2
            row = tk.Frame(self.lf, bg=bg)
            row.pack(fill='x')
            var = tk.BooleanVar(value=not g['off'])
            cb = tk.Checkbutton(row, variable=var, command=lambda k=key, v=var: self.color_onoff(k, bool(v.get())), bg=bg,
                                activebackground=bg, selectcolor=U.PANEL2, fg=U.FG, activeforeground=U.FG)
            cb.pack(side='left')
            sw = tk.Label(row, bg=g['color'], width=3, relief='solid', bd=1, cursor='hand2')
            sw.pack(side='left', padx=(0, 6), pady=2)
            sw.bind('<Button-1>', lambda _e, k=key: self.cmd_color(k))
            ev = tk.StringVar(value=g['name'])
            en = ttk.Entry(row, textvariable=ev, width=15)
            en.pack(side='left')
            en.bind('<Return>', lambda _e, k=key, v=ev: self.color_name(k, v.get()))
            en.bind('<FocusOut>', lambda _e, k=key, v=ev: self.color_name(k, v.get()))
            lv = tk.Label(row, text=g['value'], bg=bg, fg=U.MUTED, font=U.FONT, width=19, anchor='w')
            lv.pack(side='left', padx=(6, 0))
            ls = tk.Label(row, text=('%.1f %%' % (100.0 * g['share'])), bg=bg, fg=U.FG, font=U.FONT, width=7, anchor='e')
            ls.pack(side='left')
            for wd in (row, lv, ls):
                wd.bind('<Button-1>', lambda e, k=key: self.row_click(k, bool(e.state & 0x0004)))
            self.rows[key] = dict(row=row, group=g, labels=(row, cb, lv, ls), var=ev)

    def _commit_names(self):
        """Getippte, noch nicht bestaetigte Namen uebernehmen (die Knoepfe nehmen dem Eingabefeld den Fokus nicht ab)."""
        changed = False
        for key, r in self.rows.items():
            try:
                text = r['var'].get().strip()
            except Exception:  # noqa
                continue
            if text != r['group']['name']:
                self.gen.edit_color(key, name=(text or None))
                r['group']['name'] = text or r['group']['auto']
                changed = True
        return changed

    def row_click(self, key, add=False):
        try:
            self.lc.focus_set()
        except tk.TclError:
            pass
        if add:
            if key in self.sel_keys:
                self.sel_keys.remove(key)
            else:
                self.sel_keys.append(key)
        else:
            self.sel_keys = [] if self.sel_keys == [key] else [key]
        self.part = None
        self._part_label()
        U = self.U
        for k, r in self.rows.items():
            bg = U.SEL if k in self.sel_keys else U.PANEL2
            for wd in r['labels']:
                wd.configure(bg=bg)
            r['labels'][1].configure(activebackground=bg)
        self._draw()

    def color_onoff(self, key, on):
        self._push()
        self.gen.edit_color(key, off=None if on else True)
        self._refresh()

    def color_name(self, key, text):
        r = self.rows.get(key)
        if r is None:
            return
        text = text.strip()
        g = r['group']
        if text == g['name']:
            return
        self._push()
        self.gen.edit_color(key, name=(text or None))
        g['name'] = text or g['auto']
        r['var'].set(g['name'])
        self._refresh()

    def set_color(self, key, hx):
        self._push()
        self.gen.edit_color(key, color=sg.hex_of(sg.rgb_of(hx)))
        self._refresh()

    def cmd_color(self, key):
        from tkinter import colorchooser
        r = self.rows.get(key)
        if r is None:
            return
        c = colorchooser.askcolor(color=r['group']['color'], parent=self.win, title=T('Farbe ändern'))[1]
        if c:
            self.set_color(key, c)

    def cmd_merge(self):
        if len(self.sel_keys) < 2:
            self.stat.configure(text=T('Zum Zusammenführen mindestens zwei Farben wählen (Strg+Klick auf die Zeilen).'))
            return
        self._push()
        self.gen.merge_colors(list(self.sel_keys))
        self.sel_keys = self.sel_keys[:1]
        self._refresh()

    def cmd_reset(self):
        if self.gen is None:
            return
        self._push()
        self.gen.reset_edits()
        self.rows = {}
        self.sel_keys = []
        self._refresh()

    def cmd_part_color(self):
        from tkinter import colorchooser
        if self.part is None:
            self.stat.configure(text=T('Erst in der Vorschau ein Teil anklicken.'))
            return
        inf = self.gen.region_info(self.part[2], T)
        c = colorchooser.askcolor(color=inf['color'] if inf else '#ffffff', parent=self.win, title=T('Farbe des Teils'))[1]
        if c:
            self.part_color(c)

    def part_color(self, hx):
        if self.part is None:
            return
        self._push()
        self.gen.edit_region(self.part[0], self.part[1], color=sg.hex_of(sg.rgb_of(hx)))
        self._refresh()

    def cmd_part_off(self):
        if self.part is None:
            self.stat.configure(text=T('Erst in der Vorschau ein Teil anklicken.'))
            return
        inf = self.gen.region_info(self.part[2], T)
        self._push()
        self.gen.edit_region(self.part[0], self.part[1], off=not (inf and inf['off']))
        self._refresh()

    # ------------------------------------------------------------------ Werkzeuge der Vorschau
    def _set_tool(self, tool):
        self.tool = tool
        self._mdrag = None
        self.b_bg.set_active(tool == 'bg')
        self.b_mag.set_active(tool == 'mag')
        self.cv.configure(cursor='crosshair' if tool else '')
        if tool == 'bg' and self.view == '3d':
            self.set_view('src')
        elif tool == 'mag' and self.view != 'flat':
            self.set_view('flat')
        else:
            self._tip()

    def toggle_bg_tool(self):
        self._set_tool(None if self.tool == 'bg' else 'bg')

    def cmd_seeds_clear(self):
        if self.seeds:
            self._push()
            self.seeds = []
            self._recompute()

    def click_image(self, fx, fy):
        """Klick auf das Bild (0..1): Hintergrund entfernen, Magnet setzen / wegnehmen bzw. Teil waehlen."""
        if self.gen is None or self.info is None:
            return
        if self.tool == 'mag':
            u, v = self._mag_uv(fx, fy)
            i = self.mag_hit(u, v)
            if i is None:
                self.mag_add(u, v)
            else:
                self.mag_remove(i)
            return
        if not (0.0 <= fx < 1.0 and 0.0 <= fy < 1.0):
            return
        if self.tool == 'bg':
            self._push()
            self.seeds.append((float(fx), float(fy)))
            self._recompute()
            return
        r = self.gen.region_at(fx, fy)
        self.part = (float(fx), float(fy), r) if r >= 0 else None
        if self.part is not None and self.sel_keys:
            self.sel_keys = []
            for rr in self.rows.values():
                for wd in rr['labels']:
                    wd.configure(bg=self.U.PANEL2)
        self._part_label()
        self._draw()

    # ------------------------------------------------------------------ Vorschau
    def set_view(self, view):
        self.view = view
        for k, b in self.vbtn.items():
            b.set_active(k == view)
        self.b_under.set_active(view == '3d' and self.cam.pitch < 0)
        if view == '3d' and self.tool:
            self._set_tool(None)
        self._tip()
        self._draw()

    def toggle_underside(self):
        """3D-Vorschau von unten (Aussparungen der Magnete) bzw. wieder von oben."""
        under = not (self.view == '3d' and self.cam.pitch < 0)
        self.cam.yaw, self.cam.pitch = CAM_YAW, (-CAM_PITCH if under else CAM_PITCH)
        self.b_under.set_active(under)
        self.set_view('3d')

    def _tip(self):
        if hasattr(self, 'tip'):
            self.tip.configure(text=T(TIPS[self.tool if self.tool else self.view]))

    def _mapping(self):
        g = self.gen
        f0 = g.fit(self.pw, self.ph)[0]
        f = f0 * self.zoom
        return f, self.pw / 2.0 - self.center[0] * g.W * f, self.ph / 2.0 - self.center[1] * g.H * f

    def _parts3d(self, lay):
        v = self.values()
        if v is None or lay is None:
            return None
        if self._objs_lay is not lay or self._objs_key != v['height']:
            parts = self.gen.build(lay, v['height'])
            self._objs = [sc.mesh_from_array(A, col, name) for name, col, A in parts]
            self._objs_key, self._objs_lay = v['height'], lay
        return self._objs

    def _draw(self):
        from . import render
        from PIL import ImageDraw
        g = self.gen
        if g is None or self.info is None or not hasattr(self, 'cv'):
            return
        U = self.U
        bg = sg.rgb_of(U.PANEL2) if str(U.PANEL2).startswith('#') else (54, 57, 63)
        try:
            lay = self._layout() if g.shapes(T) else None
        except Exception as ex:  # noqa
            lay = None
            self.stat.configure(text=T(str(ex)))
        else:
            self._status(lay)
        img = None
        if self.view == '3d':
            try:
                objs = self._parts3d(lay)
            except Exception as ex:  # noqa
                self.stat.configure(text=str(ex))
                objs = None
            if objs:
                if self._fit3d:
                    mn = [min(o.aabb()[0][i] for o in objs) for i in range(3)]
                    mx = [max(o.aabb()[1][i] for o in objs) for i in range(3)]
                    self.cam.fit(mn, mx)
                    self._fit3d = False
                self.cam.update()
                app = self.app
                if app.gpu is not None:
                    try:
                        img = app.gpu.render(self.cam, objs, set(), None, 10, grid=False, gizmo=False, bg=U.PANEL2)
                    except Exception:  # noqa
                        img = None
                if img is None:
                    app.renderer.hole_alpha = 255
                    img = app.renderer.render_pil(self.cam, objs, set(), 0, 10, ss=1, grid=False, gizmo=False, bg=U.PANEL2)
            self._map = None
        else:
            m = self._mapping()
            if self.view == 'src':
                img, self._map = g.render_source(self.pw, self.ph, bg=bg, mapping=m)
            else:
                sel = self.sel_keys[0] if len(self.sel_keys) == 1 else None
                img, self._map = g.render(self.pw, self.ph, tr=T, bg=bg, select=sel, mapping=m, layout=lay)
            if self.part is not None:
                f, ox, oy = self._map
                dr = ImageDraw.Draw(img)
                for a in g.region_outline(self.part[2]):
                    xy = [(float(x * f + ox), float(y * f + oy)) for x, y in a]
                    dr.line(xy + xy[:1], fill=(0, 0, 0), width=4)
                    dr.line(xy + xy[:1], fill=(255, 235, 60), width=2)
        self.cv.delete('all')
        if img is not None:
            self._photo = render.ImageTk.PhotoImage(img)
            self.cv.create_image(0, 0, anchor='nw', image=self._photo)

    def _img_xy(self, x, y):
        """Stelle der Vorschau -> Anteil des Bildes (0..1)."""
        f, ox, oy = self._map
        return (x - ox) / f / self.gen.W, (y - oy) / f / self.gen.H

    def _down(self, e):
        try:
            self.cv.focus_set()                             # damit Entf dem Teil gilt und nicht einem Eingabefeld
        except tk.TclError:
            pass
        if self.view == '3d':
            self._drag0 = (e.x, e.y)
            return
        if self._map is None or self.gen is None or self.info is None:
            return
        fx, fy = self._img_xy(e.x, e.y)
        if self.tool == 'mag':                              # Magnet: erst beim Loslassen entscheidet sich Klick oder Ziehen
            u, v = self._mag_uv(fx, fy)
            i = self.mag_hit(u, v)
            if i is None:
                i = self.mag_add(u, v)
                if i is not None:
                    self._mdrag = dict(i=i, start=(e.x, e.y), moved=True, pushed=True)
            else:
                self._mdrag = dict(i=i, start=(e.x, e.y), moved=False, pushed=False)
            return
        self.click_image(fx, fy)

    def _drag(self, e):
        if self.view == '3d':
            if self._drag0 is None:
                return
            self.cam.yaw -= (e.x - self._drag0[0]) * 0.5
            self.cam.pitch += (e.y - self._drag0[1]) * 0.5
            self._drag0 = (e.x, e.y)
            self.b_under.set_active(self.cam.pitch < 0)
            self._draw()
            return
        md = self._mdrag
        if md is None or self._map is None:
            return
        if not md['moved'] and math.hypot(e.x - md['start'][0], e.y - md['start'][1]) < 4:
            return
        md['moved'] = True
        u, v = self._mag_uv(*self._img_xy(e.x, e.y))
        self.mag_move(md['i'], u, v, snap=not (e.state & 0x0001), push=not md['pushed'])        # Umschalt = ohne Rasten
        md['pushed'] = True

    def _up(self, _e=None):
        md, self._mdrag = self._mdrag, None
        if md is None:
            return
        if not md['moved']:
            self.mag_remove(md['i'])                        # Klick ohne Ziehen auf einen Magneten: wegnehmen
        else:
            self._draw()

    def _pan_down(self, e):
        self._pan0 = (e.x, e.y)

    def _pan_drag(self, e):
        if self.view == '3d' or self._pan0 is None or self._map is None:
            return
        f = self._map[0]
        cx = self.center[0] - (e.x - self._pan0[0]) / (f * self.gen.W)
        cy = self.center[1] - (e.y - self._pan0[1]) / (f * self.gen.H)
        self.center = (min(1.2, max(-0.2, cx)), min(1.2, max(-0.2, cy)))
        self._pan0 = (e.x, e.y)
        self._draw()

    def _win_wheel(self, e):
        """Mausrad je nach Stelle: Vorschau = Zoom, Farbliste = Liste rollen, sonst rollt die Leiste der Einstellungen."""
        try:
            wd = self.win.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            wd = None
        step = -1 if e.delta > 0 else 1
        while wd is not None:
            if wd is self.cv:
                self._zoom_wheel(e.x_root - self.cv.winfo_rootx(), e.y_root - self.cv.winfo_rooty(), e.delta)
                return 'break'
            if wd is self.lc and self.lc.yview() != (0.0, 1.0):
                from . import aero
                aero.scroll_units(self.lc, step)
                return 'break'
            if wd is self.oc:
                if self.oc.yview() != (0.0, 1.0):
                    from . import aero
                    aero.scroll_units(self.oc, step * 2)
                return 'break'
            wd = getattr(wd, 'master', None)
        return None

    def _zoom_wheel(self, x, y, delta):
        if self.gen is None or self.info is None:
            return
        if self.view == '3d':
            self.cam.dist *= 0.9 ** (delta / 120.0)
            self._draw()
            return
        if self._map is None:
            return
        self.zoom_at(x, y, 1.25 ** (delta / 120.0))

    def zoom_at(self, x, y, factor):
        """Um den Punkt (x, y) der Vorschau vergroessern / verkleinern (bis auf die Haelfte: Platz fuer den Rand der Platte)."""
        g = self.gen
        f, ox, oy = self._mapping()
        ix, iy = (x - ox) / f, (y - oy) / f
        z = min(40.0, max(0.5, self.zoom * factor))
        if z <= 1.0 + 1e-9:
            self.zoom, self.center = z, (0.5, 0.5)
        else:
            f2 = g.fit(self.pw, self.ph)[0] * z
            self.zoom = z
            self.center = (min(1.2, max(-0.2, (self.pw / 2.0 - (x - ix * f2)) / (g.W * f2))),
                           min(1.2, max(-0.2, (self.ph / 2.0 - (y - iy * f2)) / (g.H * f2))))
        self._draw()

    # ------------------------------------------------------------------ Ergebnis
    def _ready(self):
        """Vor dem Speichern / Uebernehmen: alles aktuell und gueltig? -> (Werte, layout) oder None."""
        from tkinter import messagebox
        if self.gen is None:
            messagebox.showinfo(T('SVG Generator'), T('Bitte zuerst ein Bild öffnen.'), parent=self.win)
            return None
        if self._job:
            self.win.after_cancel(self._job)
            self._job = None
            if self._job_full and not self._recompute():
                return None
            self._job_full = False
        if self.info is None:
            messagebox.showinfo(T('SVG Generator'), T('Bitte zuerst ein Bild öffnen.'), parent=self.win)
            return None
        if self._commit_names():
            self._refresh()
        v = self.values()
        if v is None or self.model_opts() is None:
            messagebox.showerror(T('SVG Generator'), T('Bitte gültige Werte eingeben.'), parent=self.win)
            return None
        if not self.gen.shapes(T):
            messagebox.showerror(T('SVG Generator'), T('Es bleibt keine Fläche übrig.'), parent=self.win)
            return None
        try:
            lay = self._layout()
        except Exception as ex:  # noqa
            messagebox.showerror(T('SVG Generator'), str(ex), parent=self.win)
            return None
        if not lay['parts']:
            messagebox.showerror(T('SVG Generator'), T('Es bleibt keine Fläche übrig.'), parent=self.win)
            return None
        return v, lay

    def save_svg(self, path):
        """SVG-Datei schreiben (Groesse, Grundplatte, Magnete und Toleranz wie eingestellt)."""
        lay = self._layout()
        txt = self.gen.svg(tr=T, title=os.path.splitext(os.path.basename(self.path or ''))[0], layout=lay)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(txt)
        self.stat.configure(text=T('Gespeichert: %s') % path)
        return txt

    def cmd_save(self):
        from tkinter import filedialog, messagebox
        if self._ready() is None:
            return
        base = os.path.splitext(os.path.basename(self.path))[0]
        p = filedialog.asksaveasfilename(parent=self.win, initialdir=os.path.dirname(self.path) or self.app._work_dir(),
                                         initialfile=base + '.svg', title='SVG speichern', defaultextension='.svg',
                                         filetypes=[('SVG-Grafik', '*.svg')])
        if not p:
            return
        try:
            self.save_svg(p)
        except Exception as ex:  # noqa
            messagebox.showerror(T('SVG Generator'), T('Datei konnte nicht gespeichert werden:\n%s') % ex, parent=self.win)

    def ok(self):
        from tkinter import messagebox
        r = self._ready()
        if r is None:
            return
        v, lay = r
        try:
            self.win.configure(cursor='watch')
            self.win.update_idletasks()
            parts = self.gen.build(lay, v['height'])
        except Exception as ex:  # noqa
            messagebox.showerror(T('SVG Generator'), T('Berechnung fehlgeschlagen:\n%s') % ex, parent=self.win)
            return
        finally:
            self.win.configure(cursor='')
        self.result = dict(parts=parts, doc=self.gen.doc(T), height=v['height'], size=v['size'],
                           name=os.path.splitext(os.path.basename(self.path))[0])
        self.close()

    def close(self):
        if self._job:
            try:
                self.win.after_cancel(self._job)
            except Exception:  # noqa
                pass
            self._job = None
        # Flaechen der Geometrie-Bibliothek loslassen (sonst meldet sie beim Programmende offene Objekte)
        self._objs, self._objs_key, self._objs_lay = [], None, None
        if self.gen is not None:
            self.gen._st.pop('layout', None)
            self.gen._st.pop('layout_parts', None)
        try:
            self.win.destroy()
        except Exception:  # noqa
            pass


def ask(app, path=None):
    d = SvgGenDialog(app, path)
    d.win.grab_set()
    app.wait_window(d.win)
    return d.result
