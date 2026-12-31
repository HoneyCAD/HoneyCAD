# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - Fenster: Vorschau (Vorlage / Druckbild / Schicht / 3D) links, Einstellungen rechts - aufgebaut wie der SVG
Generator. Rechnet mit mixer.py, schreibt den Druckplan mit pdfplan.py."""
import math
import os
import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from hc.i18n import T

from . import mixer as mx

ADDON_VERSION = '0.5.1'
VIEWS = (('src', 'Vorlage'), ('pred', 'Druckbild'), ('layer', 'Schicht'), ('3d', '3D'))
TIPS = {'src': 'Farben des Objekts. Mausrad: zoomen, rechte Taste: verschieben.',
        'pred': 'So soll der Druck von oben aussehen (Vorhersage). Mausrad: zoomen, rechte Taste: verschieben.',
        'layer': 'Welches Filament in der gewählten Druckschicht wo liegt. Schicht mit dem Zahlenfeld wählen.',
        '3d': 'Linke Taste: drehen, Mausrad: zoomen. Oberseiten in der vorhergesagten Farbe, Seiten in Filamentfarbe.'}
DEFAULTS = dict(nozzle=0.4, lh=0.08, h1=0.20, set='bambu_pla', fourth='W', order='CMYW', N=8, save=5, flat=False,
                base_min=1.0, edits={}, brands={}, picks={}, fifth=False, solid=True)
CAM_YAW, CAM_PITCH = -90.0, 50.0


class _Stale(Exception):
    """Rechnung überholt (neue Eingabe oder Fenster zu) - im Hintergrund-Faden abbrechen"""


def _fmt(v, d=2):
    return ('%.*f' % (d, v)).rstrip('0').rstrip('.') if d else '%d' % v


def _num(s):
    try:
        return float(str(s).strip().replace(',', '.'))
    except ValueError:
        return None


class CymkDialog:
    TITLE = 'CYMK Mischer (experimentell)'
    VIEWS, TIPS, DEFAULTS = VIEWS, TIPS, DEFAULTS
    KEY = 'last'                      # unter diesem Namen bleiben die eigenen Filamente gemerkt; alles andere oeffnet mit den Vorgaben (0.190.0)
    OWN = ('set', 'brands', 'picks', 'edits')
    COLORS_TITLE = 'Farben: Vorlage → Druck (Stapel von oben)'

    def __init__(self, api, objs, plate=False):
        from hc import ui as U
        from hc.render import Camera
        self.api, self.app, self.U = api, api.app, U
        self.objs = list(objs)
        self.plate = bool(plate)      # Farbtest-Platte (0.3.0): Bereiche aus plate.py statt aus Objekten
        st = dict(self.DEFAULTS)
        st.update({k: v for k, v in (api.settings.get(self.KEY) or {}).items() if k in self.OWN})
        # 0.4.0: eigene Farben (Farbwähler) entfallen - Farbe kommt aus dem Sortiment; eigene TD bleibt
        st['edits'] = {k: {'td': float(v['td'])} for k, v in dict(st.get('edits') or {}).items()
                       if k in mx.ROLES and isinstance(v, dict) and v.get('td')}
        st['set'], st['brands'], st['picks'] = mx.migrate(st.get('set'), st.get('brands'), st.get('picks'))
        want = mx.roles_of(st['fourth'], st.get('fifth'))
        if sorted(str(st.get('order') or '')) != sorted(want):     # gemerkte Reihenfolge passt nicht zu den Rollen: Vorgabe
            st['order'] = ''.join(want)
        self.st = st
        self.info = None              # Bereiche (mixer.regions_from_objects)
        self.plan = None
        self.before = (0, 0)
        self.view = 'pred'
        self.zoom, self.center = 1.0, (0.5, 0.5)
        self._job = None              # etwas steht aus (Wartezeit nach Eingabe oder Rechnung) - Tests warten darauf
        self._timer = None            # Wartezeit nach einer Eingabe (after-ID)
        self._busy = None             # laufende Rechnung im Hintergrund (Faden, Ergebnis, Nummer, Bereiche)
        self._gen = 0                 # Nummer der neuesten Rechnung: ältere brechen ab bzw. werden verworfen
        self._again = False           # während der Rechnung geändert: danach mit den neuesten Werten neu
        self._closed = False
        self._poll_id = None          # after-ID der Abfrage (beim Schließen abbrechen, sonst Tk-Fehler „invalid command name“)
        self._plan_gen = -1           # Nummer der Rechnung, zu der self.plan gehört
        self._settling = False        # wartet vor Übernehmen/PDF (zweiter Klick währenddessen: nichts tun)
        self._bodies = None           # (Plan, {Filament: Manifold})
        self._objs3d = None
        self._fit3d = True
        self._polys = {}
        self._photo = None
        self._drag0 = self._pan0 = None
        self.result = None
        P, F, M = U.PANEL, U.FG, U.MUTED
        win = self.win = tk.Toplevel(self.app)
        win.title(T('CYMK Mischer – Farbtest-Platte') if self.plate else T(self.TITLE))
        win.configure(bg=P)
        win.transient(self.app)
        win.resizable(False, False)
        # ---------------------------------------------------------- links: Vorschau
        left = tk.Frame(win, bg=P)
        left.grid(row=0, column=0, padx=(12, 6), pady=10, sticky='n')
        bar = tk.Frame(left, bg=P)
        bar.pack(fill='x', pady=(0, 6))
        self.vbtn = {}
        for key, lab_ in self.VIEWS:
            b = U.Btn(bar, T(lab_), lambda k=key: self.set_view(k), '', None, padx=12)
            b.pack(side='left', padx=(0, 4))
            self.vbtn[key] = b
        self.v_layer = tk.StringVar(value='1')
        self.sp_layer = ttk.Spinbox(bar, from_=1, to=1, textvariable=self.v_layer, width=5, command=self._layer_changed)
        self.sp_layer.pack(side='left', padx=(8, 0))
        self.sp_layer.bind('<KeyRelease>', lambda _e: self._layer_changed())
        self.l_layer = tk.Label(bar, text='', bg=P, fg=M, font=U.FONT)
        self.l_layer.pack(side='left', padx=6)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        self.ph = int(max(420, min(sh - U.px(self.app, 330), 0.68 * sh)))
        self.pw = int(max(480, min(self.ph * 1.0, sw - U.px(self.app, 660))))
        self.cv = tk.Canvas(left, width=self.pw, height=self.ph, bg=U.PANEL2, highlightthickness=1, highlightbackground=U.LINE)
        self.cv.pack()
        self.tip = tk.Label(left, text='', bg=P, fg=M, font=U.FONT, anchor='w', justify='left', wraplength=self.pw)
        self.tip.pack(fill='x', pady=(4, 0))
        self.cam = Camera()
        self.cam.set_size(self.pw, self.ph)
        self.cam.yaw, self.cam.pitch = CAM_YAW, CAM_PITCH
        self.cam.ortho = False
        self.cv.bind('<ButtonPress-1>', self._down)
        self.cv.bind('<B1-Motion>', self._drag)
        self.cv.bind('<ButtonPress-3>', self._pan_down)
        self.cv.bind('<B3-Motion>', self._pan_drag)
        self.cv.bind('<MouseWheel>', lambda e: (self._wheel(e), 'break')[1])
        # ---------------------------------------------------------- rechts: Einstellungen
        right = tk.Frame(win, bg=P)
        right.grid(row=0, column=1, padx=(6, 12), pady=10, sticky='n')
        self.l_name = tk.Label(right, text='', bg=P, fg=F, font=U.FONT_H, anchor='w')
        self.l_name.pack(fill='x')
        self.l_info = tk.Label(right, text=T('Bereite vor …'), bg=P, fg=M, font=U.FONT, anchor='w', justify='left')
        self.l_info.pack(fill='x')
        scroll = tk.Frame(right, bg=U.LINE)
        scroll.pack(fill='x', pady=(4, 0))
        self.oc = tk.Canvas(scroll, bg=P, highlightthickness=0, width=U.px(self.app, 470), height=self.ph - 40)
        from hc import aero as _aero
        osb = ttk.Scrollbar(scroll, orient='vertical', command=_aero.scroll_cmd(self.oc), style=U.wide_sb(win))
        self.oc.configure(yscrollcommand=osb.set)
        self.oc.pack(side='left', fill='both', expand=True, padx=(1, 0), pady=1)
        osb.pack(side='right', fill='y')
        body = self.body = tk.Frame(self.oc, bg=P, padx=8, pady=2)
        self.oc.create_window(0, 0, anchor='nw', window=body)
        # so breit wie der Inhalt: bei großer UI-Größe verschwand sonst das Ende der Zeilen unter der Bildlaufleiste (0.171.0)
        body.bind('<Configure>', lambda _e: self.oc.configure(scrollregion=self.oc.bbox('all'), width=max(
            U.px(self.app, 470), body.winfo_reqwidth())))
        self.oc.bind('<MouseWheel>', self._list_wheel)
        body.bind('<MouseWheel>', self._list_wheel)
        self.w = {}

        self._build_options(body)
        # --- Ergebnis
        sec = self._section(body, 'Ergebnis')
        self.l_res = tk.Label(sec, text='', bg=P, fg=F, font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 440))
        self.l_res.pack(fill='x')
        self.l_warn = tk.Label(sec, text='', bg=P, fg='#e8833a', font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 440))
        self.l_warn.pack(fill='x', pady=(2, 0))
        # --- Farben
        sec = self._section(body, self.COLORS_TITLE)
        self.colors = tk.Canvas(sec, bg=P, highlightthickness=0, height=10)     # eine Zeichenfläche (0.4.0, schneller)
        self.colors.pack(fill='x')
        self.colors.bind('<MouseWheel>', self._list_wheel)
        # ---------------------------------------------------------- Fuss
        foot = tk.Frame(right, bg=P)
        foot.pack(fill='x', pady=(8, 0))
        self._build_foot(foot)
        self.stat = tk.Label(right, text='', bg=P, fg=M, font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 470))
        self.stat.pack(fill='x', pady=(4, 0))
        win.protocol('WM_DELETE_WINDOW', self.close)
        win.bind('<Escape>', lambda _e: self.close())
        self._apply_settings(st)
        if hasattr(self, 'sc_save'):
            self.sc_save.set(st['save'])
        win.update_idletasks()
        U.place_on_screen(win, self.app, 40, 10)
        self.set_view('pred')
        win.after(30, self._prepare)

    # ------------------------------------------------------------------ Aufbau
    def _lab(self, row, text, width=18):
        tk.Label(row, text=T(text), bg=self.U.PANEL, fg=self.U.FG, font=self.U.FONT, width=width, anchor='w').pack(side='left')

    def _row(self, parent):
        r = tk.Frame(parent, bg=self.U.PANEL)
        r.pack(fill='x', pady=1)
        return r

    def _note(self, parent, text):
        lb = tk.Label(parent, text=text, bg=self.U.PANEL, fg=self.U.MUTED, font=self.U.FONT, anchor='w', justify='left', wraplength=self.U.px(self.app, 440))
        lb.pack(fill='x', pady=(2, 0))
        return lb

    def _spin(self, row, var, lo, hi, inc=1, width=7):
        sp = ttk.Spinbox(row, from_=lo, to=hi, increment=inc, textvariable=var, width=width, command=self._changed)
        sp.pack(side='left', padx=(6, 0))
        sp.bind('<KeyRelease>', lambda _e: self._changed())
        return sp

    def _build_foot(self, foot):
        U = self.U
        U.Btn(foot, T('Standard'), self.cmd_defaults, '', None, padx=8).pack(side='left')
        U.Btn(foot, T('Ins Projekt übernehmen'), self.ok, '', None, padx=8, bg=U.HONEY, fg='#1b1b1b').pack(side='right', padx=(4, 0))
        U.Btn(foot, T('PDF speichern …'), self.cmd_pdf, '', None, padx=8).pack(side='right', padx=4)
        U.Btn(foot, T('Abbrechen'), self.close, '', None, padx=8).pack(side='right', padx=4)

    def _build_ams(self, body):
        U = self.U
        P, M = U.PANEL, U.MUTED
        # --- AMS
        sec = self._section(body, 'AMS-Reihenfolge (wie im Drucker eingelegt)')
        self.ams = tk.Frame(sec, bg=P)
        self.ams.pack(fill='x')
        tk.Label(sec, text=T('Farbe aus dem Sortiment des Herstellers wählen – Farbe und TD stellen sich passend ein. TD = Lichtdurchlass: '
                             'größer = durchscheinender.'),
                 bg=P, fg=M, font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 440)).pack(fill='x', pady=(2, 0))

    def _build_options(self, body):
        U, st = self.U, self.st
        P, F, M = U.PANEL, U.FG, U.MUTED
        lab, row_of = self._lab, self._row
        # --- Drucker
        sec = self._section(body, 'Drucker')
        r = row_of(sec)
        lab(r, 'Düse (mm)')
        self.cb_noz = ttk.Combobox(r, state='readonly', width=8, values=[_fmt(n[0]) for n in mx.NOZZLES])
        self.cb_noz.pack(side='left', padx=(6, 0))
        self.cb_noz.bind('<<ComboboxSelected>>', lambda _e: self._nozzle_changed())
        self.l_noz = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_noz.pack(side='left', padx=6)
        r = row_of(sec)
        lab(r, 'Schichthöhe (mm)')
        self.v_lh = tk.StringVar()
        self.sp_lh = ttk.Spinbox(r, from_=0.02, to=1.0, increment=0.01, textvariable=self.v_lh, width=7, command=self._changed)
        self.sp_lh.pack(side='left', padx=(6, 0))
        self.sp_lh.bind('<KeyRelease>', lambda _e: self._changed())
        self.l_lh = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_lh.pack(side='left', padx=6)
        r = row_of(sec)
        lab(r, 'Erste Schicht (mm)')
        self.v_h1 = tk.StringVar()
        sp = ttk.Spinbox(r, from_=0.05, to=1.0, increment=0.01, textvariable=self.v_h1, width=7, command=self._changed)
        sp.pack(side='left', padx=(6, 0))
        sp.bind('<KeyRelease>', lambda _e: self._changed())
        # --- Filament
        sec = self._section(body, 'Filament')
        r = row_of(sec)
        lab(r, 'Hersteller / Material')
        self.cb_set = ttk.Combobox(r, state='readonly', width=22, values=[s['label'] for s in mx.SETS])
        self.cb_set.pack(side='left', padx=(6, 0))
        self.cb_set.bind('<<ComboboxSelected>>', lambda _e: self._set_changed())
        r = row_of(sec)
        lab(r, '4. Filament')
        self.v_fourth = tk.StringVar(value=st['fourth'])
        for val, text in (('W', 'Weiß'), ('K', 'Schwarz')):
            tk.Radiobutton(r, text=T(text), value=val, variable=self.v_fourth, command=self._fourth_changed, bg=P, fg=F,
                           selectcolor=U.PANEL2, activebackground=P, activeforeground=F, font=U.FONT).pack(side='left', padx=(6, 4))
        # 0.5.0 (Nutzer: „Die option 5. rolle hinzufügen sollten wir ergänzen … Danach wird echtes schwarz gedruckt und nicht gemischt“)
        self.v_fifth = tk.BooleanVar(value=bool(st['fifth']))
        self.cb_fifth = tk.Checkbutton(sec, text='', variable=self.v_fifth, command=self._fifth_changed, bg=P, fg=F, selectcolor=U.PANEL2,
                                       activebackground=P, activeforeground=F, font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 440))
        self.cb_fifth.pack(fill='x')
        self.v_solid = tk.BooleanVar(value=bool(st['solid']))     # 0.5.1: Schwarz bis unten, auch die Seiten
        self.cb_solid = tk.Checkbutton(sec, text=T('Schwarz durchgehend drucken (auch Seiten und Unterbau, etwas mehr Wechsel)'),
                                       variable=self.v_solid, command=self._changed, bg=P, fg=F, selectcolor=U.PANEL2, activebackground=P,
                                       activeforeground=F, font=U.FONT, anchor='w', justify='left', wraplength=U.px(self.app, 420))
        self._build_ams(body)
        # --- Mischung
        sec = self._section(body, 'Mischung')
        r = row_of(sec)
        lab(r, 'Farbschichten')
        self.v_N = tk.StringVar(value=str(st['N']))
        self.sp_N = ttk.Spinbox(r, from_=3, to=mx.NMAX, textvariable=self.v_N, width=5, command=self._changed)
        self.sp_N.pack(side='left', padx=(6, 0))
        self.sp_N.bind('<KeyRelease>', lambda _e: self._changed())
        self.l_N = tk.Label(r, text='', bg=P, fg=M, font=U.FONT)
        self.l_N.pack(side='left', padx=6)
        r = row_of(sec)
        lab(r, 'Wechsel sparen')
        self.l_save = tk.Label(r, text='', bg=P, fg=M, font=U.FONT_B, width=3, anchor='e')
        self.l_save.pack(side='right')
        self.sc_save = ttk.Scale(r, from_=0, to=10, orient='horizontal', command=self._save_slid)
        self.sc_save.pack(side='left', fill='x', expand=True, padx=(6, 0))
        tk.Label(sec, text=T('0 = Farbe so genau wie möglich, 10 = möglichst wenige Filamentwechsel'), bg=P, fg=M, font=U.FONT,
                 anchor='w', justify='left', wraplength=U.px(self.app, 440)).pack(fill='x')
        self.v_flat = tk.BooleanVar(value=bool(st['flat']))
        tk.Checkbutton(sec, text=T('Oberseite eben (weniger Wechsel, Höhen gehen verloren)'), variable=self.v_flat,
                       command=self._changed, bg=P, fg=F, selectcolor=U.PANEL2, activebackground=P, activeforeground=F,
                       font=U.FONT, anchor='w').pack(fill='x')
        r = row_of(sec)
        lab(r, 'Unterlage mind. (mm)')
        self.v_base = tk.StringVar(value=_fmt(st['base_min']))
        sp = ttk.Spinbox(r, from_=0.2, to=10, increment=0.1, textvariable=self.v_base, width=7, command=self._changed)
        sp.pack(side='left', padx=(6, 0))
        sp.bind('<KeyRelease>', lambda _e: self._changed())

    def _section(self, parent, title):
        U = self.U
        try:
            from hc import aero
            from hc.hollowmode import aero_head
        except ImportError:                                      # aeltere HoneyCAD-Version: ohne Aero-Design
            aero = aero_head = None
        if aero is not None and getattr(aero, 'ACTIVE', False):  # Aero (0.140.0): Aqua-Band wie im SVG Generator (Honig auf
            aero_head(parent, T(title), U, pady=(7, 1), flat_fg='HONEY')   # hellem Blau war kaum lesbar)
        else:
            tk.Label(parent, text=T(title), bg=U.PANEL, fg=U.HONEY, font=U.FONT_B, anchor='w').pack(fill='x', pady=(7, 1))
        f = tk.Frame(parent, bg=U.PANEL)
        f.pack(fill='x')
        return f

    def _apply_settings(self, st):
        n = mx.nozzle(st['nozzle'])
        self.cb_noz.current(mx.NOZZLES.index(n))
        self.v_lh.set(_fmt(st['lh']))
        self.v_h1.set(_fmt(st['h1']))
        keys = [s['key'] for s in mx.SETS]
        self.cb_set.current(keys.index(st['set']) if st['set'] in keys else 0)
        self.v_fourth.set(st['fourth'])
        self.v_fifth.set(bool(st['fifth']))
        self.v_solid.set(bool(st['solid']))
        self.v_N.set(str(min(int(st['N']), mx.nmax(5 if st['fifth'] else 4))))
        self._fifth_label()
        self.v_flat.set(bool(st['flat']))
        self.v_base.set(_fmt(st['base_min']))
        self._nozzle_labels()
        self._fill_ams()

    def _nozzle_labels(self):
        n = mx.nozzle(_num(self.cb_noz.get()) or 0.4)
        self.l_noz.configure(text=T('Linie %s mm (%s)') % (_fmt(n[6]), T(n[7])))
        self.l_lh.configure(text=T('%s–%s, Vorschlag %s') % (_fmt(n[1]), _fmt(n[2]), _fmt(n[3])))
        self.sp_lh.configure(from_=n[1], to=n[2])

    def _fill_ams(self):
        U = self.U
        P, F, M = U.PANEL, U.FG, U.MUTED
        for wd in self.ams.winfo_children():
            wd.destroy()
        fils = self.fils()
        self.v_td = {}
        self.ams_rows = []
        self.ams_cols = []                               # Farb-Auswahl je Platz (0.4.0)
        for i, f in enumerate(fils):
            r = tk.Frame(self.ams, bg=P)
            r.pack(fill='x', pady=1)
            tk.Label(r, text=T('Platz %d') % f['slot'], bg=P, fg=F, font=U.FONT_B, width=7, anchor='w').pack(side='left')
            sw = tk.Label(r, text='  ', bg=f['hex'], width=3, relief='solid', bd=1)      # nur Anzeige (0.4.0: kein Farbwähler)
            sw.pack(side='left', padx=(2, 6))
            tk.Label(r, text=T(mx.ROLE_DE[f['role']]), bg=P, fg=F, font=U.FONT_B, width=9, anchor='w').pack(side='left')
            tk.Label(r, text='TD', bg=P, fg=F, font=U.FONT).pack(side='left')
            v = tk.StringVar(value=_fmt(f['td'], 1))
            e = ttk.Entry(r, textvariable=v, width=5)
            e.pack(side='left', padx=(3, 4))
            e.bind('<KeyRelease>', lambda _e, role=f['role']: self._td_edited(role))
            self.v_td[f['role']] = v
            up = U.Btn(r, '▲', lambda k=i: self.move_slot(k, -1), '', None, padx=4, pady=0)
            up.pack(side='left')
            dn = U.Btn(r, '▼', lambda k=i: self.move_slot(k, 1), '', None, padx=4, pady=0)
            dn.pack(side='left', padx=(2, 0))
            # 0.2.0: Hersteller je Platz (Nutzer: „Generic PETG cyan und weiß sind von geeetech“, Magenta/Gelb von SUNLU)
            cb = ttk.Combobox(r, state='readonly', width=14, values=[s.get('short', s['label']) for s in mx.SETS])
            keys = [s['key'] for s in mx.SETS]
            cb.current(keys.index(f['set']) if f.get('set') in keys else 0)
            cb.pack(side='left', padx=(6, 0))
            cb.bind('<<ComboboxSelected>>', lambda _e, role=f['role'], c=cb: self._brand_changed(role, c))
            cb.bind('<MouseWheel>', lambda _e: 'break')
            # 0.4.0: Farbe aus dem Sortiment dieses Herstellers (Nutzer: „statt dem farb picker einfach nur die passenden filamente
            # des herstellers als dropdown anzeigen“) - Hex und TD stellen sich mit der Wahl ein
            r2 = tk.Frame(self.ams, bg=P)
            r2.pack(fill='x', padx=(84, 0))
            sk = f.get('set') or self.st['set']
            opts = mx.choices(sk, f['role'])
            names = [o[0] for o in opts]
            cc = ttk.Combobox(r2, state='readonly', width=26, values=[mx.short_name(sk, o[0]) for o in opts])
            cc.current(names.index(f['name']) if f['name'] in names else 0)
            cc.pack(side='left')
            cc.bind('<<ComboboxSelected>>', lambda _e, role=f['role'], c=cc, ns=names: self._pick_changed(role, ns[c.current()]))
            cc.bind('<MouseWheel>', lambda _e: 'break')
            if f.get('est'):
                tk.Label(r2, text='≈ ' + T('Schätzwert'), bg=P, fg=M, font=U.FONT, anchor='w').pack(side='left', padx=(6, 0))
            self.ams_rows.append(r)
            self.ams_cols.append(cc)

    # ------------------------------------------------------------------ Werte
    def fils(self):
        return mx.filaments(self.st['set'], self.st['fourth'], self.st['order'], self.st['edits'], self.st.get('brands'),
                            self.st.get('picks'), self.st.get('fifth'))

    def values(self):
        """aktuelle Einstellungen oder None (ungueltig)"""
        n = mx.nozzle(_num(self.cb_noz.get()) or 0.4)
        lh, h1, base = _num(self.v_lh.get()), _num(self.v_h1.get()), _num(self.v_base.get())
        try:
            N = int(float(self.v_N.get()))
        except ValueError:
            return None
        if lh is None or h1 is None or base is None or not (0.01 <= lh <= 2) or not (0.01 <= h1 <= 2) or not (0 <= base <= 50):
            return None
        if not 2 <= N <= mx.nmax(5 if self.st.get('fifth') else 4):
            return None
        save = int(round(float(self.sc_save.get())))
        return dict(nozzle=n[0], lh=lh, h1=h1, set=self.st['set'], fourth=self.st['fourth'], order=self.st['order'], N=N,
                    save=save, flat=bool(self.v_flat.get()), base_min=base, edits=self.st['edits'],
                    brands=dict(self.st.get('brands') or {}), picks=dict(self.st.get('picks') or {}), fifth=bool(self.st.get('fifth')),
                    solid=bool(self.v_solid.get()))

    @staticmethod
    def lam_of(save):
        """Regler 0..10 -> Strafe je Wechsel in dE (gemessen an Frieren: 0 -> 33, 5 -> 20, 10 -> 17 Wechsel)"""
        return 0.02 * float(save) ** 1.5

    def _nozzle_changed(self):
        n = mx.nozzle(_num(self.cb_noz.get()) or 0.4)
        self.v_lh.set(_fmt(n[3]))
        self.v_h1.set(_fmt(n[4]))
        self._nozzle_labels()
        self._changed()

    def _set_changed(self):
        self.st['set'] = mx.SETS[self.cb_set.current()]['key']
        self.st['edits'] = {}
        self.st['brands'] = {}                          # alle Plätze wieder dieser Hersteller
        self.st['picks'] = {}                           # und seine Vorgabe-Farben
        self._fill_ams()
        self._changed()

    def _brand_changed(self, role, cb):
        """Hersteller nur für diesen Platz (eigene TD/Farbe dieses Platzes galten dem bisherigen Filament: zurückgesetzt)."""
        key = mx.SETS[cb.current()]['key']
        b = self.st.setdefault('brands', {})
        if key == self.st['set']:
            b.pop(role, None)
        else:
            b[role] = key
        self.st['edits'].pop(role, None)
        self.st.setdefault('picks', {}).pop(role, None)  # neuer Hersteller: seine Vorgabe-Farbe für diesen Platz
        self._fill_ams()
        self._changed()

    def _pick_changed(self, role, name):
        """Farbe dieses Platzes aus dem Sortiment: Hex und TD aus den hinterlegten Werten (eine eigene TD galt der bisherigen Farbe)."""
        sk = (self.st.get('brands') or {}).get(role) or self.st['set']
        p = self.st.setdefault('picks', {})
        if name == mx.choices(sk, role)[0][0]:
            p.pop(role, None)
        else:
            p[role] = name
        self.st['edits'].pop(role, None)
        self._fill_ams()
        self._changed()

    def _fourth_changed(self):
        new = self.v_fourth.get()
        old = self.st['fourth']
        if new != old:
            if self.st.get('fifth'):                    # beide liegen drin: Weiß und Schwarz tauschen die Plätze
                self.st['order'] = self.st['order'].translate(str.maketrans('WK', 'KW'))
            else:
                self.st['order'] = self.st['order'].replace(old, new)
            self.st['fourth'] = new
            self._fifth_label()
            self._fill_ams()
            self._changed()

    def _fifth_label(self):
        other = mx.ROLE_DE['K' if self.st['fourth'] == 'W' else 'W']
        self.cb_fifth.configure(text=T('5. Rolle hinzufügen: Platz 5 = %s (Drucker mit 5 und mehr Plätzen)') % T(other))
        self.sp_N.configure(to=mx.nmax(5 if self.st.get('fifth') else 4))
        if self.st.get('fifth'):
            self.cb_solid.pack(fill='x', padx=(18, 0), after=self.cb_fifth)
        else:
            self.cb_solid.pack_forget()

    def _fifth_changed(self):
        on = bool(self.v_fifth.get())
        if on == bool(self.st.get('fifth')):
            return
        other = 'K' if self.st['fourth'] == 'W' else 'W'
        self.st['fifth'] = on
        self.st['order'] = self.st['order'].replace(other, '') + (other if on else '')
        N = _num(self.v_N.get())
        if N is not None and N > mx.nmax(5 if on else 4):
            self.v_N.set(str(mx.nmax(5)))
        self._fifth_label()
        self._fill_ams()
        self._changed()

    def move_slot(self, i, d):
        o = list(self.st['order'])
        j = i + d
        if 0 <= j < len(o):
            o[i], o[j] = o[j], o[i]
            self.st['order'] = ''.join(o)
            self._fill_ams()
            self._changed()

    def _td_edited(self, role):
        v = _num(self.v_td[role].get())
        if v is None or not (0.05 <= v <= 100):
            self.stat.configure(text=T('TD bitte zwischen 0.05 und 100 eingeben.'))
            return
        self.st['edits'].setdefault(role, {})['td'] = v
        self._changed()

    def _save_slid(self, v):
        k = int(round(float(v)))
        self.l_save.configure(text=str(k))
        if abs(float(v) - k) > 1e-6:
            self.sc_save.set(k)
            return
        self._changed()

    def cmd_defaults(self):
        self.st = dict(self.DEFAULTS)
        self.st['edits'] = {}
        self.st['brands'] = {}
        self.st['picks'] = {}
        self._apply_settings(self.st)
        self.sc_save.set(self.st['save'])
        self._changed()

    def _cancel_timer(self):
        t, self._timer = self._timer, None
        if t:
            try:
                self.win.after_cancel(t)
            except Exception:   # noqa
                pass

    def _changed(self):
        self._cancel_timer()
        self._timer = self.win.after(250, self.recompute)
        self._job = 'wartet'

    def _layer_changed(self):
        if self.view == 'layer':
            self.draw()

    # ------------------------------------------------------------------ Rechnen
    def _title(self):
        if self.plate:
            return T('Farbtest-Platte')
        return ' + '.join(o.name for o in self.objs if o.name) or T('Objekt')

    def _plate_info(self, v=None):
        from . import plate as pl
        v = v or self.values() or self.st
        fils = self.fils()
        return pl.regions(fils, v['lh'], v['h1'], int(v['N']), v['base_min'], tr=T)

    def _prepare(self):
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            self.info = self._plate_info() if self.plate else mx.regions_from_objects(self.objs)
        except Exception as ex:   # noqa
            self.win.configure(cursor='')
            self.l_info.configure(text=T('Das Objekt lässt sich nicht verwenden: %s') % ex)
            return
        finally:
            self.win.configure(cursor='')
        self.l_name.configure(text=self._title()[:60])
        (x0, y0, z0), (x1, y1, z1) = self.info['box']
        if self.plate:
            self.l_info.configure(text=T('%d Felder · %s × %s mm (Regenbogen, Treppen je Filament, Grau, Alltagsfarben)') % (
                len(self.info['cells']), _fmt(x1 - x0, 0), _fmt(y1 - y0, 0)))
        else:
            self.l_info.configure(text=T('%d Farbbereiche · %s × %s × %s mm') % (
                len(self.info['regions']), _fmt(x1 - x0, 1), _fmt(y1 - y0, 1), _fmt(z1 - z0, 2)))
        self.recompute()

    def recompute(self):
        """Neu rechnen - im Hintergrund (0.4.0; Nutzer: „es läd aber sehr langsam“): das Fenster bleibt bedienbar, eine neue
        Eingabe bricht die laufende Rechnung ab und rechnet mit den neuesten Werten."""
        self._cancel_timer()                            # auch direkt gerufen (z. B. _prepare): ausstehende Wartezeit nicht verlieren
        if self.info is None or self._closed:
            self._job = 'rechnet' if self._busy else None
            return
        v = self.values()
        if v is None:
            self.stat.configure(text=T('Bitte gültige Werte eingeben.'))
            if self._busy is not None:                  # laufende Rechnung gehört zu alten Werten
                self._gen += 1
                self._again = False
            self._job = 'rechnet' if self._busy else None
            return
        self.st.update({k: v[k] for k in ('nozzle', 'lh', 'h1', 'N', 'save', 'flat', 'base_min', 'solid') if k in v})
        if self._busy is not None:                      # läuft noch: abbrechen lassen, danach neu
            self._again = True
            self._gen += 1
            self._job = 'rechnet'
            return
        self._start(v)

    def _job_fn(self, v):
        """-> (Bereiche, Rechnung(stop) -> (Plan, (Wechsel vorher, Filamente vorher))) - die Rechnung läuft im Hintergrund-Faden"""
        info = self._plate_info(v) if self.plate else self.info    # Platte: feste Felder hängen an Filamenten/Schichten
        fils, lam, n, plate = self.fils(), self.lam_of(v['save']), mx.nozzle(v['nozzle']), self.plate

        def job(stop):
            p = mx.plan(info['regions'], fils, v['lh'], v['h1'], N=v['N'], lam=lam, flat=v['flat'],
                        base_min=v['base_min'], progress=stop, solid=bool(v['solid']) and not plate, low=info.get('low'))
            return p, (0, 0) if plate else mx.original_swaps(info['parts'], n[5], n[4])
        return info, job

    def _start(self, v):
        self._gen += 1
        gen = self._gen
        try:
            info, job = self._job_fn(v)
        except Exception as ex:   # noqa
            self.stat.configure(text=T('Berechnung fehlgeschlagen: %s') % ex)
            self._job = None
            return
        box = {}

        def stop(_it):
            if gen != self._gen or self._closed:
                raise _Stale()

        def work():
            try:
                box['res'] = job(stop)
            except _Stale:
                pass
            except Exception as ex:   # noqa
                box['err'] = ex
        th = threading.Thread(target=work, name='cymk-plan', daemon=True)
        self._busy = (th, box, info, gen)
        self._job = 'rechnet'
        self.stat.configure(text=T('Rechne …'))
        try:
            self.win.configure(cursor='watch')
        except tk.TclError:
            pass
        th.start()
        self._poll_id = self.win.after(15, self._poll)

    def _poll(self):
        self._poll_id = None
        if self._closed or self._busy is None:
            return
        th, box, info, gen = self._busy
        if th.is_alive():
            self._poll_id = self.win.after(15, self._poll)
            return
        self._busy = None
        try:
            self.win.configure(cursor='')
        except tk.TclError:
            return
        if self._again:                                 # inzwischen geändert: mit den neuesten Werten
            self._again = False
            v = self.values()
            if v is not None:
                self._start(v)
                return
            self.stat.configure(text=T('Bitte gültige Werte eingeben.'))
        self._job = 'wartet' if self._timer else None
        if 'err' in box:
            self.stat.configure(text=T('Berechnung fehlgeschlagen: %s') % box['err'])
            return
        if 'res' not in box:
            return
        self.plan, self.before = box['res']
        self.info = info
        self._plan_gen = gen
        self.stat.configure(text='' if self.values() is not None else T('Bitte gültige Werte eingeben.'))
        self._bodies, self._objs3d = None, None
        self._refresh()
        self.draw()

    def _settle(self, t=600.0):
        """anstehende Rechnung abwarten (vor „Ins Projekt übernehmen“ / „PDF speichern …“). True nur, wenn der Plan zu den
        aktuellen, gültigen Eingaben gehört (eine gescheiterte Rechnung übernimmt nicht still den älteren Plan)."""
        self._settling = True
        try:
            end = time.time() + t
            while time.time() < end and not self._closed:
                if self._timer:                         # Eingabe wartet noch (auch eine während des Wartens): gleich rechnen
                    self.recompute()
                if self._busy is None and not self._again:
                    break
                self.win.update()
                time.sleep(0.02)
        finally:
            self._settling = False
        return (not self._closed and self._busy is None and self.plan is not None and self._plan_gen == self._gen
                and self.values() is not None)

    def _refresh(self):
        U, p = self.U, self.plan
        g0, g1 = mx.G_PER_SWAP
        self.l_N.configure(text=T('= %s mm') % _fmt(p.N * p.lh, 2))
        res = [T('Filamentwechsel (Schätzung): %d') % p.swaps if self.plate else
               T('Filamentwechsel (Schätzung): %d – vorher %d mit %d Filamenten') % (p.swaps, self.before[0], self.before[1]),
               T('Spülabfall etwa %s–%s g') % (_fmt(p.swaps * g0, 0), _fmt(p.swaps * g1, 0)),
               T('Höhe %s mm · %d Schichten · Farbe ab Schicht %d') % (_fmt(p.height, 2), p.Z, min(t - p.N + 1 for t in p.T)),
               T('Farbabweichung dE: im Mittel %s, höchstens %s') % (_fmt(p.de_mean, 1), _fmt(p.de_max, 1))]
        self.l_res.configure(text='\n'.join(res))
        self.l_warn.configure(text='\n'.join(mx.warning_text(w, T) for w in p.warnings))
        zc0 = p.first
        self.sp_layer.configure(from_=zc0, to=p.Z)
        z = _num(self.v_layer.get())
        if z is None or not zc0 <= z <= p.Z:
            self.v_layer.set(str(p.Z))
        self._draw_colors()
        self.body.update_idletasks()
        self.oc.configure(scrollregion=self.oc.bbox('all'))

    def _draw_colors(self):
        """Farbliste (Vorlage -> Druck, Abweichung, Stapel) auf EINER Zeichenfläche: vorher etwa 14 Bedienelemente je Zeile -
        die Farbtest-Platte hatte 145 Zeilen = 2000 Labels und 1,25 s je Neurechnen."""
        U, p = self.U, self.plan
        M, F = U.MUTED, U.FG
        cv = self.colors
        cv.delete('all')
        regs = self.info['regions']
        fnt = tkfont.Font(root=self.win, font=U.FONT)
        lh = fnt.metrics('linespace') + 6
        sw = max(16, fnt.measure('00') + 4)
        names = [r['name'] if len(r['name']) <= 16 else r['name'][:15] + '…' for r in regs]
        nw = max([fnt.measure(t) for t in names] + [fnt.measure('0' * 10)])
        xa = sw + 4
        xp = xa + fnt.measure('→') + 4
        xn = xp + sw + 8
        xd = xn + nw + 6 + fnt.measure('00.0')
        xc = xd + 10
        cw = max(6, sw // 2 - 1)
        line = '#3a3a3a'
        for i, r in enumerate(regs):
            y0 = i * lh + 1
            ym = y0 + lh / 2.0
            cv.create_rectangle(1, y0 + 2, 1 + sw, y0 + lh - 3, fill=r['color'], outline=line)
            cv.create_text(xa, ym, text='→', fill=M, font=U.FONT, anchor='w')
            cv.create_rectangle(xp, y0 + 2, xp + sw, y0 + lh - 3, fill=p.pred[i], outline=line)
            cv.create_text(xn, ym, text=names[i], fill=F, font=U.FONT, anchor='w')
            cv.create_text(xd, ym, text=_fmt(p.de[i], 1), fill=('#e8833a' if p.de[i] > 10 else M), font=U.FONT, anchor='e')
            for k, f in enumerate(p.stacks[i]):
                x = xc + k * (cw + 1)
                cv.create_rectangle(x, y0 + 3, x + cw, y0 + lh - 4, fill=p.fils[f]['hex'], outline=line)
        cv.configure(height=len(regs) * lh + 2)

    # ------------------------------------------------------------------ Vorschau
    def set_view(self, view):
        self.view = view
        for k, b in self.vbtn.items():
            b.set_active(k == view)
        self.tip.configure(text=T(self.TIPS[view]))
        if view == 'layer':
            self.sp_layer.state(['!disabled'])
        else:
            self.sp_layer.state(['disabled'])
        self.draw()

    def _box(self):
        foot = self.info['foot']
        b = foot.bounds() if not foot.is_empty() else (0, 0, 1, 1)
        return (b[0], b[1]), (b[2], b[3])

    def _mapping(self):
        (x0, y0), (x1, y1) = self._box()
        W, H = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        f = min((self.pw - 20) / W, (self.ph - 20) / H) * self.zoom
        cx, cy = x0 + self.center[0] * W, y0 + self.center[1] * H
        return f, cx, cy

    def _poly_list(self, tol):
        key = round(tol, 3)
        if key not in self._polys:
            self._polys = {key: [[[(float(a), float(b)) for a, b in ring] for ring in
                                  (r['cs'].simplify(tol) if tol > 0 else r['cs']).to_polygons()]
                                 for r in self.info['regions']]}
        return self._polys[key]

    def image2d(self, colors):
        from PIL import Image, ImageDraw, ImageChops
        U = self.U
        bg = mx.hex_rgb(U.PANEL2) if str(U.PANEL2).startswith('#') else (54, 57, 63)
        im = Image.new('RGB', (self.pw, self.ph), bg)
        f, cx, cy = self._mapping()
        polys = self._poly_list(max(0.0, 0.5 / f))

        def tf(x, y):
            return (self.pw / 2 + (x - cx) * f, self.ph / 2 - (y - cy) * f)

        for rings, col in zip(polys, colors):
            if col is None:
                continue
            pts = [[tf(x, y) for x, y in ring] for ring in rings]
            xs = [p[0] for r in pts for p in r]
            ys = [p[1] for r in pts for p in r]
            x0, y0 = max(0, int(min(xs)) - 1), max(0, int(min(ys)) - 1)
            x1, y1 = min(self.pw, int(max(xs)) + 2), min(self.ph, int(max(ys)) + 2)
            if x1 - x0 < 1 or y1 - y0 < 1:
                continue
            mask = Image.new('1', (x1 - x0, y1 - y0), 0)
            for r in pts:
                if len(r) < 3:
                    continue
                m2 = Image.new('1', mask.size, 0)
                ImageDraw.Draw(m2).polygon([(px - x0, py - y0) for px, py in r], fill=1)
                mask = ImageChops.logical_xor(mask, m2)
            im.paste(mx.hex_rgb(col), (x0, y0, x1, y1), mask)
        return im

    def _build3d(self):
        from hc import scene as sc
        import numpy as np
        p = self.plan
        if self._bodies is None or self._bodies[0] is not p:
            self._bodies = (p, mx.bodies(p, self.info['regions'], self.info['cav']))
        objs = []
        for f, M in self._bodies[1].items():
            A = mx.tri_array(M)
            if len(A):
                objs.append(sc.mesh_from_array(A, p.fils[f]['hex'], p.fils[f]['name']))
        A, cols = mx.caps(p, self.info['regions'])
        if len(A):
            objs.append(sc.mesh_from_array(np.asarray(A), '#ffffff', 'caps', cols=cols))
        return objs

    def draw(self):
        from hc import render
        if self.info is None or self.plan is None:
            return
        p = self.plan
        img = None
        if self.view == '3d':
            if self._objs3d is None:
                self.win.configure(cursor='watch')
                self.win.update_idletasks()
                try:
                    self._objs3d = self._build3d()
                finally:
                    self.win.configure(cursor='')
                self._fit3d = True
            objs = self._objs3d
            if objs:
                if self._fit3d:
                    mn = [min(o.aabb()[0][i] for o in objs) for i in range(3)]
                    mxx = [max(o.aabb()[1][i] for o in objs) for i in range(3)]
                    self.cam.fit(mn, mxx)
                    self._fit3d = False
                self.cam.update()
                app = self.app
                if getattr(app, 'gpu', None) is not None:
                    try:
                        img = app.gpu.render(self.cam, objs, set(), None, 10, grid=False, gizmo=False, bg=self.U.PANEL2)
                    except Exception:   # noqa
                        img = None
                if img is None:
                    app.renderer.hole_alpha = 255
                    img = app.renderer.render_pil(self.cam, objs, set(), 0, 10, ss=1, grid=False, gizmo=False, bg=self.U.PANEL2)
            self.l_layer.configure(text='')
        else:
            if self.view == 'src':
                cols = [r['color'] for r in self.info['regions']]
                self.l_layer.configure(text='')
            elif self.view == 'pred':
                cols = list(p.pred)
                self.l_layer.configure(text='')
            else:
                z = _num(self.v_layer.get())
                z = int(z) if z is not None else p.Z
                z = max(1, min(p.Z, z))
                cols = []
                for i in range(len(self.info['regions'])):
                    f = mx.layer_filament(p, i, z)
                    cols.append(p.fils[f]['hex'] if f is not None else None)
                order = p.orders[z - 1]
                self.l_layer.configure(text=T('%s–%s mm: %s') % (
                    _fmt(mx.grid_top(z - 1, p.h1, p.lh), 2), _fmt(mx.grid_top(z, p.h1, p.lh), 2),
                    ' › '.join(T(mx.ROLE_DE[p.fils[f]['role']]) for f in order)))
            img = self.image2d(cols)
        self.cv.delete('all')
        if img is not None:
            self._photo = render.ImageTk.PhotoImage(img)
            self.cv.create_image(0, 0, anchor='nw', image=self._photo)

    def _down(self, e):
        self._drag0 = (e.x, e.y)

    def _drag(self, e):
        if self.view != '3d' or self._drag0 is None:
            return
        self.cam.yaw -= (e.x - self._drag0[0]) * 0.5
        self.cam.pitch = max(-89.0, min(89.0, self.cam.pitch + (e.y - self._drag0[1]) * 0.5))
        self._drag0 = (e.x, e.y)
        self.draw()

    def _pan_down(self, e):
        self._pan0 = (e.x, e.y)

    def _pan_drag(self, e):
        if self.view == '3d' or self._pan0 is None or self.info is None:
            return
        f, _cx, _cy = self._mapping()
        (x0, y0), (x1, y1) = self._box()
        W, H = max(x1 - x0, 1e-6), max(y1 - y0, 1e-6)
        self.center = (min(1.2, max(-0.2, self.center[0] - (e.x - self._pan0[0]) / (f * W))),
                       min(1.2, max(-0.2, self.center[1] + (e.y - self._pan0[1]) / (f * H))))
        self._pan0 = (e.x, e.y)
        self.draw()

    def _wheel(self, e):
        if self.view == '3d':
            self.cam.dist *= 0.9 ** (e.delta / 120.0)
            self.draw()
            return
        z = min(40.0, max(1.0, self.zoom * 1.25 ** (e.delta / 120.0)))
        if z <= 1.0 + 1e-9:
            self.center = (0.5, 0.5)
        self.zoom = z
        self.draw()

    def _list_wheel(self, e):
        if self.oc.yview() != (0.0, 1.0):
            from hc import aero as _aero
            _aero.scroll_units(self.oc, -1 if e.delta > 0 else 1)
        return 'break'

    # ------------------------------------------------------------------ Ergebnis
    def _remember(self):
        v = self.values()
        if v is not None:
            self.api.settings[self.KEY] = {k: v[k] for k in self.OWN if k in v}
            try:
                self.api.save_settings()
            except Exception:   # noqa
                pass

    def pdf_data(self):
        from hc.version import VERSION
        v = self.values() or self.st
        labs = []
        for f in self.plan.fils:
            lab_ = mx.set_by_key(f.get('set') or self.st['set'])['label']
            if lab_ not in labs:
                labs.append(lab_)
        set_label = labs[0] if len(labs) == 1 else T('gemischt – siehe rechts')     # Hersteller je Platz stehen in der AMS-Belegung
        return dict(name=self._title(), plan=self.plan, regions=self.info['regions'], fils=self.plan.fils,
                    settings=dict(nozzle=v['nozzle'], set_label=set_label),
                    plate=dict(cells=self.info['cells']) if self.plate else None,
                    before=self.before, version=VERSION, addon_version=ADDON_VERSION)

    def save_pdf(self, path):
        from . import pdfplan
        return pdfplan.save(path, self.pdf_data(), T)

    def cmd_pdf(self):
        from tkinter import filedialog, messagebox
        if self._settling or not self._settle():        # zweiter Klick während des Wartens: nichts tun
            return
        names = [o.name for o in self.objs if o.name]
        base = (T('Farbtest-Platte') if self.plate else (names[0] if names else 'Objekt')).replace('/', '_').replace('\\', '_')
        try:
            start = self.app._work_dir()
        except Exception:   # noqa
            start = None
        path = filedialog.asksaveasfilename(parent=self.win, title=T('Druckplan als PDF speichern'), initialdir=start,
                                            initialfile=base + '_CYMK_Druckplan.pdf', defaultextension='.pdf',
                                            filetypes=[(T('PDF-Dokument'), '*.pdf')])
        if not path:
            return
        try:
            n, size = self.save_pdf(path)
        except Exception as ex:   # noqa
            messagebox.showerror(T('CYMK Mischer'), T('PDF konnte nicht gespeichert werden:\n%s') % ex, parent=self.win)
            return
        self.stat.configure(text=T('Gespeichert: %s (%d Seiten)') % (path, n))
        self._remember()

    def build_group(self):
        """Ergebnis als Gruppe: je Filament ein Teil (Name "1 Cyan" ...), mit festem AMS-Steckplatz fuer den 3MF-Export"""
        from hc import scene as sc
        p = self.plan
        if self._bodies is None or self._bodies[0] is not p:
            self._bodies = (p, mx.bodies(p, self.info['regions'], self.info['cav']))
        parts = []
        for f in sorted(self._bodies[1], key=lambda k: p.fils[k]['slot']):
            M = self._bodies[1][f]
            fil = p.fils[f]
            o = sc.mesh_from_array(mx.tri_array(M), fil['hex'], '%d %s' % (fil['slot'], T(mx.ROLE_DE[fil['role']])))
            o.params['ams'] = int(fil['slot'])
            o.params['ams_hex'] = fil['hex']
            parts.append(o)
        if not parts:
            raise ValueError(T('Es bleibt kein Körper übrig.'))
        g = sc.make_group(parts) if len(parts) > 1 else parts[0]
        g.name = self._title() + ' ' + T('CYMK')
        # nur als Text (params-Werte muessen hashbar sein: das Hauptfenster bildet daraus Cache-Schluessel - ein dict schaltete
        # die Grafikkarte ab, gefunden 0.138.0)
        g.params['cymk'] = 'v%s set=%s order=%s lh=%g h1=%g N=%d swaps=%d brands=%s picks=%s' % (
            ADDON_VERSION, self.st['set'], self.st['order'], p.lh, p.h1, p.N, p.swaps,
            ','.join('%s:%s' % kv for kv in sorted((self.st.get('brands') or {}).items())) or '-',
            ','.join('%s:%s' % kv for kv in sorted((self.st.get('picks') or {}).items())) or '-')
        # neben das Original legen (rechts davon, gleiche Hoehe der Unterkante wie die Platte); die Farbtest-Platte rechts neben
        # alles, was schon im Projekt liegt (leeres Projekt: mitten auf der Plane)
        (x0, y0, z0), (x1, y1, z1) = self.info['box']
        mn, mxx = g.aabb()
        if self.plate:
            xs = []
            for o in getattr(self.app, 'objs', ()) or ():
                try:
                    xs.append(float(o.aabb()[1][0]))
                except Exception:   # noqa
                    pass
            x1 = max(xs) if xs else mn[0] - 10.0 - (mxx[0] - mn[0]) / 2.0
            if not xs:
                g.pos[1] += -(mn[1] + mxx[1]) / 2.0
        dx = (x1 - mn[0]) + 10.0
        g.pos[0] += dx
        g.pos[2] += -mn[2]
        g.touch()
        return g

    def ok(self):
        from tkinter import messagebox
        if self._settling or not self._settle():        # zweiter Klick während des Wartens: nichts tun
            return
        self.win.configure(cursor='watch')
        self.win.update_idletasks()
        try:
            g = self.build_group()
        except Exception as ex:   # noqa
            messagebox.showerror(T('CYMK Mischer'), T('Berechnung fehlgeschlagen:\n%s') % ex, parent=self.win)
            return
        finally:
            self.win.configure(cursor='')
        self._remember()
        self.result = g
        self.api.add_object(g)
        self.api.message(T('CYMK Mischer: %d Filamentwechsel (Schätzung) – Export: Datei > Export als 3MF') % self.plan.swaps)
        self.close()

    def close(self):
        self._closed = True                             # laufende Rechnung bricht beim nächsten Schritt ab
        self._cancel_timer()
        if self._poll_id:                               # sonst ruft Tk nach dem Schließen einen gelöschten Befehl (Fehlerfenster)
            try:
                self.win.after_cancel(self._poll_id)
            except Exception:   # noqa
                pass
            self._poll_id = None
        self._job = None
        self._bodies, self._objs3d = None, None
        try:
            self.win.grab_release()
        except Exception:   # noqa
            pass
        try:
            self.win.destroy()
        except Exception:   # noqa
            pass


def open_dialog(api, objs, plate=False):
    d = CymkDialog(api, objs, plate=plate)
    try:
        d.win.grab_set()
    except tk.TclError:
        pass
    return d
