# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - der Malmodus (Fenster), Teil 1: Aufbau, Farben, Druck. Links Werkzeuge, Mitte die 3D-Ansicht (view.View3D, Steuerung wie im
Hauptfenster), rechts Farben und Druck. Maus und Malen stehen in tools.py (PaintTools), gemalt wird in session.Session - dieselbe Sitzung
benutzt die KI (mcp.py): Was sie malt, sieht man hier sofort."""
import math
import tkinter as tk
from tkinter import ttk

from hc.i18n import T

from . import colors as co
from . import glass
from . import icons
from . import session as ss
from .tools import PaintTools

WARN = {'dark': '#e8833a'}                  # Hinweisfarbe je Design (hell und Aero: dunkler, lesbar)
WARN_LIGHT = '#b4540a'
TOOLS = (('brush', 'Pinsel', 'b', 'Mit gedrückter linker Taste malen. Umschalt = radieren, Alt = Farbe aufnehmen, Strg + Mausrad = Größe.'),
         ('fill', 'Füllen', 'f', 'Füllt die hell hervorgehobene Teilfläche bis zur nächsten Rille oder Kante. Umschalt = radieren.'),
         ('same', 'Gleiche Farbe', 'g', 'Färbt die zusammenhängende Fläche gleicher Farbe um.'),
         ('lasso', 'Lasso', 'l', 'Mit gedrückter linker Taste umranden – beim Loslassen wird der Inhalt gefärbt. Umschalt = radieren.'),
         ('band', 'Höhe', 'h', 'Färbt alles in einem waagerechten Streifen um die Maus. Umschalt = radieren.'),
         ('erase', 'Radierer', 'e', 'Entfernt die Farbe unter dem Pinsel.'),
         ('pick', 'Pipette', 'p', 'Nimmt die Farbe unter der Maus auf.'))
LACKS = ('druckbare Mischfarben aus fünf Rollen', 'die Vorhersage, wie eine Farbe gedruckt aussieht',
         'der Export mit Mischfarben für Bambu Studio (sonst braucht jede Farbe eine eigene Rolle)')
DEFAULTS = dict(tool='brush', size=2.0, shape='sphere', color='#d7a12c', level=8.0, gap=0.6, inside=False, sym=False, sym_axis='x', apply='all',
                visible=True, snap=False, band=2.0, tidy=0.5, recent=[], zoomed=True, geom='', print='mix', proof=False)
KEPT = 'recent', 'zoomed', 'geom'      # nur zuletzt benutzte Farben und Lage des Fensters; Werkzeuge oeffnen immer mit den Vorgaben (0.190.0)
SIZE_MIN, SIZE_MAX = 0.1, 60.0
LEVEL_MIN, LEVEL_MAX = 3.0, 60.0
RW = 300                     # Breite der rechten Spalte bei Schrift in Normalgroesse (PaintWin.k = Vergroesserung)


def fmt(v, nd=2):
    from hc import i18n
    s = ('%%.%df' % nd % v).rstrip('0').rstrip('.') if nd else '%d' % round(v)
    return s


def num(s):
    try:
        v = float(str(s).strip().replace(',', '.'))
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def quality(de):
    return 'sehr gut druckbar' if de < 3 else 'gut druckbar' if de < 7 else 'wird sichtbar anders' if de < 14 else 'so nicht druckbar'


class PaintWin(PaintTools):
    def __init__(self, api, obj):
        from hc import ui as U
        self.api, self.app, self.U = api, api.app, U
        self.obj, self.oid, self.project = obj, obj.id, api.project
        st = dict(DEFAULTS)
        st.update({k: v for k, v in (api.settings.get('paint') or {}).items() if k in KEPT})
        if (obj.params or {}).get('painted'):                     # schon bemalt: seine Druckart zeigen, nicht die zuletzt benutzte
            st['print'] = 'mix' if obj.params.get('cymk_mix') else 'single'
        st['color'] = ss.hex_ok(st['color']) or DEFAULTS['color']
        st['recent'] = [c for c in (ss.hex_ok(x) for x in st['recent'] or []) if c][:12] or [st['color']]
        if st['tool'] not in [t[0] for t in TOOLS]:
            st['tool'] = 'brush'
        self.st = st
        self.s = self.view = self.pgl = None
        self.closed = False
        self.result = None
        self.printer, self.pstate = None, None
        self.usage, self._used, self._sw = [], [], []             # _sw: Farbfelder (Canvas, Kasten, Hinweis, Farbe)
        self._usage_key = None
        self._init_tools()
        win = self.win = tk.Toplevel(self.app)                    # kein transient: so laesst sich das Fenster maximieren
        win.title(T('Colorierer – Malmodus') + ' – ' + (obj.name or T('Objekt')))
        win.configure(bg=U.PANEL)
        from tkinter import font as tkfont
        self.k = max(1.0, tkfont.Font(root=win, font=U.FONT).metrics('linespace') / 15.0)      # grosse Schrift (Windows-Skalierung)
        self.rw = int(RW * self.k)
        try:
            import os
            from hc import ui as _u
            ic = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(_u.__file__))), 'icon.ico')
            if os.path.isfile(ic):
                win.iconbitmap(ic)
        except tk.TclError:
            pass
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.minsize(min(980, sw), min(620, sh - 80))
        w, h = min(1500, int(sw * 0.85)), min(950, int(sh * 0.85))
        try:
            win.geometry(st['geom'] or '%dx%d+%d+%d' % (w, h, max(0, self.app.winfo_rootx() + 30), max(0, self.app.winfo_rooty())))
        except tk.TclError:
            win.geometry('%dx%d+40+40' % (w, h))
        self._build()
        win.protocol('WM_DELETE_WINDOW', self.cancel)
        if st['zoomed']:
            try:
                win.state('zoomed')
            except tk.TclError:
                pass
        win.bind('<Key>', self._key)
        win.bind('<MouseWheel>', self._wheel)
        win.bind('<FocusIn>', self._focus_in, add='+')
        self.say('Das Modell wird vorbereitet …')
        win.update_idletasks()
        self._prep_job = win.after(30, self.prepare)

    def say(self, text):
        if not self.closed:
            self.l_say.configure(text=T(text or ''))

    def warn_col(self):
        return WARN.get(self.U.THEME_NAME, WARN_LIGHT)

    # ------------------------------------------------------------------ Aufbau
    def _build(self):
        U = self.U
        P = U.PANEL
        win = self.win
        win.rowconfigure(0, weight=1)
        win.columnconfigure(1, weight=1)
        lb = tk.Frame(win, bg=P)                                  # linke Spalte: rollt, wenn das Fenster zu niedrig ist
        lb.grid(row=0, column=0, sticky='ns', padx=(8, 6), pady=(8, 4))
        self.lc = tk.Canvas(lb, bg=P, highlightthickness=0, width=10, height=100)
        from hc import aero as _aero
        self.lsb = ttk.Scrollbar(lb, orient='vertical', command=_aero.scroll_cmd(self.lc), style=U.wide_sb(win))
        self.lc.configure(yscrollcommand=self.lsb.set)
        self.lc.pack(side='left', fill='both', expand=True)
        self.left = tk.Frame(self.lc, bg=P)
        self.lc.create_window(0, 0, anchor='nw', window=self.left)
        for w_ in (self.left, self.lc):
            w_.bind('<Configure>', self._region_left, add='+')
        self.mid = tk.Frame(win, bg=U.LINE)
        self.mid.grid(row=0, column=1, sticky='nsew', pady=(8, 4))
        self.right = tk.Frame(win, bg=P)
        self.right.grid(row=0, column=2, sticky='ns', padx=(6, 8), pady=(8, 4))
        foot = self.foot = tk.Frame(win, bg=P)
        foot.grid(row=1, column=0, columnspan=3, sticky='ew', padx=8, pady=(2, 8))
        self.b_ok = U.Btn(foot, T('Übernehmen'), self.apply, '', None, padx=14, bg=U.HONEY, fg='#1b1b1b')
        self.b_ok.pack(side='right')
        U.Btn(foot, T('Abbrechen'), self.cancel, '', None, padx=12).pack(side='right', padx=6)
        self.l_say = tk.Label(foot, text='', bg=P, fg=U.FG, font=U.FONT, anchor='w', justify='left')
        self.l_say.pack(side='left', fill='x', expand=True)
        self._build_left()
        self._build_right()
        try:
            from hc.hollowmode import theme_follow
            theme_follow(self.app, self.left, self._theme)
        except ImportError:
            pass

    def _theme(self):
        """Designwechsel bei offenem Fenster: was die Farbtabellen nicht erreichen"""
        self._build_tools()
        self._icon_set()
        self._tool_opts()
        self.refresh_palette()

    def _head(self, parent, title):
        U = self.U
        try:
            from hc import aero
            from hc.hollowmode import aero_head
            if aero.ACTIVE:
                aero_head(parent, T(title), U, pady=(8, 2), flat_fg='HONEY')
                return
        except ImportError:
            pass
        tk.Label(parent, text=T(title), bg=U.PANEL, fg=U.ACCTXT, font=U.FONT_B, anchor='w').pack(fill='x', pady=(8, 2))

    def _check(self, parent, text, var, cmd, wrap=0):
        U = self.U
        c = tk.Checkbutton(parent, text=T(text), variable=var, command=cmd, bg=U.PANEL, fg=U.FG, selectcolor=U.PANEL2, activebackground=U.PANEL,
                           activeforeground=U.FG, font=U.FONT, anchor='w', justify='left', wraplength=wrap or int(184 * self.k))
        c.pack(fill='x')
        return c

    def _radio(self, parent, text, var, val, cmd, side='left', wrap=0):
        U = self.U
        r = tk.Radiobutton(parent, text=T(text), variable=var, value=val, command=cmd, bg=U.PANEL, fg=U.FG, selectcolor=U.PANEL2,
                           activebackground=U.PANEL, activeforeground=U.FG, font=U.FONT, anchor='w', justify='left', wraplength=wrap, padx=0)
        r.pack(side=side, padx=(0, 5), fill='x' if side == 'top' else 'none')
        return r

    def _slider(self, parent, label, lo, hi, get, put, unit='mm'):
        """Regler mit logarithmischer Teilung und Feld (Werte auf 0,01 genau eingebbar) -> Funktion zum Auffrischen"""
        U = self.U
        r = tk.Frame(parent, bg=U.PANEL)
        r.pack(fill='x', pady=(2, 0))
        tk.Label(r, text=T(label), bg=U.PANEL, fg=U.FG, font=U.FONT, anchor='w').pack(side='left')
        tk.Label(r, text=unit, bg=U.PANEL, fg=U.MUTED, font=U.FONT).pack(side='right')
        v = tk.StringVar()
        e = tk.Entry(r, textvariable=v, width=6, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat', font=U.FONT, justify='right')
        e.pack(side='right', padx=4)
        sc = ttk.Scale(parent, from_=0.0, to=1.0, orient='horizontal')
        sc.pack(fill='x', pady=(1, 2))
        busy = [False]

        def show():
            busy[0] = True
            x = min(hi, max(lo, get()))
            sc.set(math.log(x / lo) / math.log(hi / lo))
            v.set(fmt(get()))
            busy[0] = False

        def slid(_v):
            if not busy[0]:
                x = lo * (hi / lo) ** float(sc.get())
                put(round(x, 2 if x < 1 else 1))
                v.set(fmt(get()))

        def typed(_e=None):
            x = num(v.get())
            if x is not None and abs(x - get()) > 1e-9:
                put(min(hi, max(lo, x)))
            show()
        sc.configure(command=slid)
        e.bind('<Return>', lambda _e: (typed(), self.view.canvas.focus_set() if self.view else None))
        e.bind('<FocusOut>', typed)
        show()
        show.entry, show.scale = e, sc                            # fuer Tests
        return show

    def _build_left(self):
        U, st, L = self.U, self.st, self.left
        P = U.PANEL
        self.f_width = tk.Frame(L, bg=P, width=int(208 * self.k), height=1)     # Mindestbreite
        self.f_width.pack()
        self._head(L, 'Werkzeug')
        self.f_tools = tk.Frame(L, bg=P)
        self.f_tools.pack(fill='x')
        self.tbtn, self._icons = {}, {}
        self._build_tools()
        self.opt = tk.Frame(L, bg=P)
        self.opt.pack(fill='x')
        self._head(L, 'Gilt für')
        r = tk.Frame(L, bg=P)
        r.pack(fill='x')
        self.v_apply = tk.StringVar(value=st['apply'])
        for val, text in (('all', 'alles'), ('raised', 'Erhabenes'), ('recessed', 'Vertieftes')):
            self._radio(r, text, self.v_apply, val, self._opts)
        self.v_sym = tk.BooleanVar(value=st['sym'])
        r = tk.Frame(L, bg=P)
        r.pack(fill='x')
        c = self._check(r, 'Symmetrisch malen', self.v_sym, self._opts)
        c.pack_configure(side='left', fill='none')
        self.v_axis = tk.StringVar(value=st['sym_axis'].upper())
        for a in 'XY':
            self._radio(r, a, self.v_axis, a, self._opts)
        self._head(L, 'Schritte')
        r = tk.Frame(L, bg=P)
        r.pack(fill='x')
        self.b_undo = U.Btn(r, ' ' + T('Zurück'), self.undo, '', None, padx=6, pady=4, compound='left')
        self.b_undo.pack(side='left', fill='x', expand=True, padx=1)
        self.b_redo = U.Btn(r, ' ' + T('Vor'), self.redo, '', None, padx=6, pady=4, compound='left')
        self.b_redo.pack(side='left', fill='x', expand=True, padx=1)
        self.b_undo.bind('<Enter>', lambda _e: self.say(T('Letzten Schritt zurücknehmen') + '  [Strg+Z]'), add='+')
        self.b_redo.bind('<Enter>', lambda _e: self.say(T('Zurückgenommenen Schritt wiederholen') + '  [Strg+Y]'), add='+')
        b = self.b_smooth = U.Btn(L, T('Farbränder glätten'), self.smooth, '', None, padx=6, pady=4)
        b.pack(fill='x', padx=1, pady=(2, 0))
        b.bind('<Enter>', lambda _e: self.say('Legt Farbgrenzen in die Mitte der Rille, in der sie liegen, und schneidet ausgefranste Farbränder glatt. Die Form bleibt gleich.'),
               add='+')
        b = self.b_tidy = U.Btn(L, T('Kleine Flecken aufräumen'), self.tidy, '', None, padx=6, pady=4)
        b.pack(fill='x', padx=1, pady=2)
        b.bind('<Enter>', lambda _e: self.say('Gibt Farbflecken, die kleiner sind als das Maß darunter, an die Nachbarfarbe. Das spart '
                                              'Filamentwechsel.'), add='+')
        self._slider(L, 'kleiner als', 0.05, 20.0, lambda: self.st['tidy'], lambda v: self.st.update(tidy=v), 'mm²')
        self._head(L, 'Ansicht')
        U.Btn(L, T('Einpassen'), lambda: self.view and self.view.fit(), '', None, padx=6, pady=4).pack(fill='x', padx=1, pady=1)
        self.v_segs = tk.BooleanVar(value=False)
        self._check(L, 'Teilflächen bunt zeigen', self.v_segs, self._segs_toggled)
        self._icon_set()
        self._tool_opts()

    def _build_tools(self):
        """Werkzeugknoepfe: Aero = Glasknoepfe mit grossem Symbol und Text darunter (3 je Reihe), sonst Symbol neben dem Text (2 je Reihe)"""
        U, g = self.U, self.f_tools
        for c in g.winfo_children():
            c.destroy()
        self.tbtn = {}
        for t in TOOLS:
            self._icons.pop(t[0], None)
        big = glass.available()
        n = 3 if big else 2
        for i in range(3):
            g.columnconfigure(i, weight=1 if i < n else 0, uniform='t' if i < n else '')
        cw = glass.cell_width(self.win, U.FONT_B, [T(t[1]) for t in TOOLS], self.k) if big else 0
        self.f_width.configure(width=max(int(208 * self.k), n * (cw + 4)))
        for i, (key, text, hot, tip) in enumerate(TOOLS):
            if big:
                b = glass.GlassTool(g, U, key, T(text), lambda k=key: self.set_tool(k), self.k, cw)
            else:
                b = U.Btn(g, ' ' + T(text), lambda k=key: self.set_tool(k), '', None, padx=6, pady=4, compound='left')
            b.grid(row=i // n, column=i % n, sticky='ew', padx=2 if big else 1, pady=2 if big else 1)
            b.bind('<Enter>', lambda _e, t=tip, h=hot: self.say(T(t) + '  [' + h.upper() + ']'), add='+')
            self.tbtn[key] = b

    def _icon_set(self):
        U = self.U
        from PIL import ImageTk
        try:
            from hc import aero
            glas = aero.ACTIVE
        except ImportError:
            glas = False
        for key in [t[0] for t in TOOLS] + ['undo', 'redo']:
            on = key == self.st['tool']
            if isinstance(self.tbtn.get(key), glass.GlassTool):
                self.tbtn[key].set(on)
                continue
            if glas:                                              # Aero: das Bild des Knopfs ist sein Glas - dort nur Text
                b = self.tbtn.get(key) or (self.b_undo if key == 'undo' else self.b_redo)
                if key in self._icons:
                    o = getattr(b, '_aero_orig', None)            # Grundwerte einzeln zuruecksetzen: in einem Aufruf nimmt Tk sie bei einem
                    for q in (o or ()):                           # Knopf mit eigenem Bild nicht an (Knopf wurde riesig)
                        b.tk.call(b._w, 'configure', '-' + q, o[q])
                    aero.unshow(b)                                # braucht das alte Bild noch - erst danach freigeben
                    tk.Label.configure(b, image='', compound='none')
                    del self._icons[key]
                if key in self.tbtn:
                    b._bg = U.HONEY if on else U.PANEL2
                    b.configure(bg=b._bg, fg='#1b1b1b' if on else U.FG)
                b._aero_update()
                continue
            im = ImageTk.PhotoImage(icons.icon(key, 20, '#1b1b1b' if on else U.FG, '#7a3c00' if on else U.ACCTXT), master=self.win)
            self._icons[key] = im
            b = self.tbtn.get(key) or (self.b_undo if key == 'undo' else self.b_redo)
            tk.Label.configure(b, image=im, compound='left')
            if key in self.tbtn:
                b._bg = U.HONEY if on else U.PANEL2
                b.configure(bg=b._bg, fg='#1b1b1b' if on else U.FG)

    def _tool_opts(self):
        """Einstellungen des gewaehlten Werkzeugs"""
        U, st, f = self.U, self.st, self.opt
        for c in f.winfo_children():
            c.destroy()
        f.configure(height=1)
        t = st['tool']
        self._size_show = self._level_show = self.l_segs = None
        self.v_shape = self.v_inside = self.v_vis = self.v_snap = None
        if t in ('brush', 'erase'):
            self._head(f, 'Pinsel')
            self._size_show = self._slider(f, 'Durchmesser', SIZE_MIN, SIZE_MAX, lambda: st['size'], self.set_size)
            r = tk.Frame(f, bg=U.PANEL)
            r.pack(fill='x')
            self.v_shape = tk.StringVar(value=st['shape'])
            self._radio(r, 'Kugel', self.v_shape, 'sphere', self._opts)
            self._radio(r, 'Kreis (Blickrichtung)', self.v_shape, 'circle', self._opts)
            self.v_inside = tk.BooleanVar(value=st['inside'])
            self._check(f, 'Nur in der Teilfläche, in der der Strich beginnt', self.v_inside, self._opts)
        if t == 'fill' or (t in ('brush', 'erase') and st['inside']):
            self._head(f, 'Grenzen erkennen')
            self._level_show = self._slider(f, 'Rille ab', LEVEL_MIN, LEVEL_MAX, lambda: st['level'], lambda v: self._seg_opt(level=v), '°')
            self._slider(f, 'Lücken schließen', 0.05, 5.0, lambda: st['gap'], lambda v: self._seg_opt(gap=v))
            self.l_segs = tk.Label(f, text='', bg=U.PANEL, fg=U.MUTED, font=U.FONT, anchor='w', justify='left', wraplength=int(204 * self.k))
            self.l_segs.pack(fill='x')
            self._seg_label()
        if t == 'lasso':
            self._head(f, 'Lasso')
            self.v_vis = tk.BooleanVar(value=st['visible'])
            self._check(f, 'Nur Sichtbares (sonst ganz hindurch)', self.v_vis, self._opts)
            self.v_snap = tk.BooleanVar(value=st['snap'])
            self._check(f, 'Auf ganze Teilflächen einrasten (grob umranden genügt)', self.v_snap, self._opts)
        if t == 'band':
            self._head(f, 'Streifen')
            self._size_show = self._slider(f, 'Höhe', 0.05, 200.0, lambda: st['band'], lambda v: (st.update(band=v), self._hover_again()))

    def _opts(self):
        st = self.st
        for k, v in (('shape', self.v_shape), ('inside', self.v_inside), ('visible', self.v_vis), ('snap', self.v_snap)):
            if v is not None:
                st[k] = v.get()
        st['apply'], st['sym'], st['sym_axis'] = self.v_apply.get(), bool(self.v_sym.get()), self.v_axis.get().lower()
        if st['tool'] in ('brush', 'erase') and (self.l_segs is not None) != bool(st['inside']):
            self._tool_opts()
        self._start_surface()
        self._hover_again()

    def set_tool(self, k):
        self.st['tool'] = k
        self._icon_set()
        self._tool_opts()
        self._set_hot(None)
        if self.pgl:
            self.pgl.brush = self.pgl.band = None
        self.say(next(t[3] for t in TOOLS if t[0] == k))
        self._hover_again()

    def set_size(self, v):
        self.st['size'] = float(min(SIZE_MAX, max(SIZE_MIN, v)))
        self._hover_again()

    # ------------------------------------------------------------------ rechts: Farben, Druck
    def _build_right(self):
        U, R = self.U, self.right
        P = U.PANEL
        self.rc = tk.Canvas(R, bg=P, highlightthickness=0, width=self.rw + 6, height=100)
        from hc import aero as _aero
        sb = self.sb = ttk.Scrollbar(R, orient='vertical', command=_aero.scroll_cmd(self.rc), style=U.wide_sb(self.win))
        self.rc.configure(yscrollcommand=sb.set)
        self.rc.pack(side='left', fill='both', expand=True)
        B = self.rb = tk.Frame(self.rc, bg=P)
        self.rc.create_window(0, 0, anchor='nw', window=B, width=self.rw + 2)
        for w in (B, self.rc):
            w.bind('<Configure>', self._region, add='+')
        self._head(B, 'Farbe')
        r = tk.Frame(B, bg=P)
        r.pack(fill='x')
        self.c_cur = tk.Canvas(r, width=int(100 * self.k), height=int(56 * self.k), bg=P, highlightthickness=0)
        self.c_cur.pack(side='left', anchor='n')
        q = tk.Frame(r, bg=P)
        q.pack(side='left', fill='both', expand=True, padx=(8, 0))
        rr = tk.Frame(q, bg=P)
        rr.pack(fill='x')
        self.v_hex = tk.StringVar()
        e = self.e_hex = tk.Entry(rr, textvariable=self.v_hex, width=9, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat', font=U.FONT)
        e.pack(side='left', ipady=2)
        e.bind('<Return>', self._hex_typed)
        e.bind('<FocusOut>', self._hex_typed)
        U.Btn(rr, T('Wählen …'), self.choose, '', None, padx=7, pady=2).pack(side='left', padx=5)
        self.l_col = tk.Label(q, text='', bg=P, fg=U.MUTED, font=U.FONT, anchor='nw', justify='left', wraplength=self.rw - int(112 * self.k))
        self.l_col.pack(fill='both', expand=True)
        self.f_note = tk.Frame(B, bg=P)                           # Hinweis, wenn der CYMK Mischer aus ist
        self.f_note.pack(fill='x')
        self.f_mix = tk.Frame(B, bg=P)
        self.f_mix.pack(fill='x')
        self._head(B, 'Vorschläge')
        self.c_named = self._swatches(B)
        self._head(B, 'Zuletzt benutzt')
        self.c_recent = self._swatches(B)
        self._head(B, 'Im Modell')
        self.c_used = tk.Canvas(B, bg=P, highlightthickness=0, width=self.rw, height=20)
        self.c_used.pack(fill='x')
        self.c_used.bind('<Button-1>', self._used_click)
        self.c_used.bind('<Motion>', self._used_move)
        self._head(B, 'Drucken')
        self.f_print = tk.Frame(B, bg=P)
        self.f_print.pack(fill='x')

    def _region_left(self, _e=None):
        w, h = self.left.winfo_reqwidth(), self.left.winfo_reqheight()
        if int(self.lc.cget('width')) != w:
            self.lc.configure(width=w)
        self.lc.configure(scrollregion=(0, 0, w, max(h, self.lc.winfo_height())))
        if h <= self.lc.winfo_height():
            self.lc.yview_moveto(0)
            if self.lsb.winfo_manager():
                self.lsb.pack_forget()
        elif not self.lsb.winfo_manager() and self.lc.winfo_height() > 1:
            self.lsb.pack(side='right', fill='y', before=self.lc)

    def _region(self, _e=None):
        h = max(self.rb.winfo_reqheight(), self.rc.winfo_height())
        self.rc.configure(scrollregion=(0, 0, self.rw, h))
        if self.rb.winfo_reqheight() <= self.rc.winfo_height():    # Leiste nur, wenn der Inhalt hoeher ist als das Fenster
            self.rc.yview_moveto(0)
            if self.sb.winfo_manager():
                self.sb.pack_forget()
        elif not self.sb.winfo_manager():
            self.sb.pack(side='right', fill='y', before=self.rc)

    def _swatches(self, parent):
        c = tk.Canvas(parent, bg=self.U.PANEL, highlightthickness=0, width=self.rw, height=4)
        c.pack(fill='x', pady=(0, 2))
        c.bind('<Button-1>', self._sw_click)
        c.bind('<Motion>', self._sw_move)
        return c

    def _fill_swatches(self, c, items, cols, h=20):
        """items = [(Farbe, Hinweis)]; cols je Zeile"""
        self._sw = [s for s in self._sw if s[0] is not c]
        w, h = float(self.rw) / cols, int(h * self.k)
        for i, (col, text) in enumerate(items):
            x, y = (i % cols) * w, (i // cols) * h
            self._sw.append((c, (x + 2, y + 2, x + w - 2, y + h - 2), text, col))
        c.configure(height=max(2, (len(items) + cols - 1) // cols * h))
        self._draw_swatches(c)

    def _draw_swatches(self, c):
        c.delete('all')
        for c_, b, _t, col in self._sw:
            if c_ is c:
                on = col == self.st['color']
                c.create_rectangle(b, fill=col, outline=self.U.HONEY if on else '#3a3a3a', width=3 if on else 1)

    def _sw_at(self, e):
        for c, b, text, col in self._sw:
            if c is e.widget and b[0] - 2 <= e.x <= b[2] + 1 and b[1] - 2 <= e.y <= b[3] + 1:
                return text, col
        return None

    def _sw_click(self, e):
        h = self._sw_at(e)
        if h:
            self.set_color(h[1])

    def _sw_move(self, e):
        h = self._sw_at(e)
        if h:
            self.say(h[0])

    def refresh_palette(self):
        """Druckfarben (CYMK Mischer an) oder Hinweis, was ohne ihn fehlt"""
        from hc import i18n
        U = self.U
        state = co.mixer_state(self.api)
        self.printer = None
        if state == 'on':
            try:
                self.printer = co.Printer(self.api)
            except Exception as ex:   # noqa - unpassende Fassung des anderen Add-ons: wie ausgeschaltet
                import sys
                print('Colorierer: CYMK Mischer nicht benutzbar:', ex, file=sys.stderr)
                state = 'error'
        self.pstate = state
        for f in (self.f_note, self.f_mix, self.f_print):
            for c in f.winfo_children():
                c.destroy()
            f.configure(height=1)
        self._sw = [s for s in self._sw if s[0].winfo_exists()]
        if self.printer is None:
            self._head(self.f_note, 'CYMK Mischer fehlt' if state == 'missing' else 'CYMK Mischer ist aus')
            why = {'off': 'Das Add-on „CYMK Mischer“ ist nicht eingeschaltet.', 'missing': 'Das Add-on „CYMK Mischer“ fehlt im Ordner „AddOn“.',
                   'error': 'Das Add-on „CYMK Mischer“ lässt sich nicht laden (siehe Add-On Manager).'}[state]
            self.l_note = tk.Label(self.f_note, text=T(why) + ' ' + T('Malen geht trotzdem, aber es fehlen:') + '\n'
                                   + '\n'.join('• ' + T(x) for x in LACKS),
                                   bg=U.PANEL, fg=self.warn_col(), font=U.FONT, anchor='w', justify='left', wraplength=self.rw - 4)
            self.l_note.pack(fill='x')
            if state == 'off':
                self.b_enable = U.Btn(self.f_note, T('CYMK Mischer einschalten'), self.enable_mixer, '', None, padx=8, pady=3)
                self.b_enable.pack(anchor='w', pady=(3, 0))
        else:
            pr = self.printer
            self._head(self.f_mix, 'Die fünf Rollen')
            self._fill_swatches(self._swatches(self.f_mix), [(x['hex'], x['text']) for x in pr.base()], 5, 24)
            self._head(self.f_mix, 'Mischfarben (genau so druckbar)')
            self._fill_swatches(self._swatches(self.f_mix), [(x['hex'], x['text']) for row in pr.chart() for x in row], 12, 22)
        self._fill_swatches(self.c_named, [(c, (de if i18n.LANG == 'de' else en) + '  ' + c) for de, en, c in co.NAMED], 12, 22)
        self._fill_recent()
        self._build_print()
        self._show_color()
        self._usage_key = self._colkey = None
        self.refresh_usage()
        self.redraw()

    def _fill_recent(self):
        self._fill_swatches(self.c_recent, [(c, T('Zuletzt benutzt') + '  ' + c) for c in self.st['recent']], 12, 22)

    def _build_print(self):
        U, f = self.U, self.f_print
        self.v_print = tk.StringVar(value=self.st['print'] if self.printer else 'single')
        self.v_proof = tk.BooleanVar(value=bool(self.st['proof'] and self.printer))
        if self.printer:
            self._radio(f, 'Aus 5 Rollen mischen (Cyan, Magenta, Gelb, Weiß, Schwarz)', self.v_print, 'mix', self._print_changed, 'top', self.rw - 40)
            self._radio(f, 'Eine Rolle je Farbe', self.v_print, 'single', self._print_changed, 'top', self.rw - 40)
            self._check(f, 'Ansicht in Druckfarben (Vorhersage)', self.v_proof, self._print_changed, self.rw - 40)
        self.l_print = tk.Label(f, text='', bg=U.PANEL, fg=U.MUTED, font=U.FONT, anchor='w', justify='left', wraplength=self.rw - 4)
        self.l_print.pack(fill='x', pady=(2, 4))

    def _print_changed(self):
        if self.printer:
            self.print_touched = self.print_touched or self.v_print.get() != self.st['print']
            self.st['print'], self.st['proof'] = self.v_print.get(), bool(self.v_proof.get())
        self._usage_key = self._colkey = None
        self._show_color()
        self.refresh_usage()
        self.redraw()

    def enable_mixer(self):
        self.api._manager.enable(co.ADDON)
        w = getattr(self.app, '_addon_win', None)
        if w is not None:
            try:
                w.update_status(co.ADDON)
            except Exception:   # noqa
                pass
        self.refresh_palette()
        self.say('CYMK Mischer ist eingeschaltet.' if self.printer else 'Der CYMK Mischer ließ sich nicht einschalten.')

    def _focus_in(self, e):
        if e.widget is self.win and self.s is not None and self.pstate is not None:
            st = co.mixer_state(self.api)
            if st != self.pstate and not (st == 'on' and self.pstate == 'error'):
                self.refresh_palette()                            # inzwischen im Add-On Manager umgeschaltet

    # ------------------------------------------------------------------ Farbe waehlen
    def set_color(self, c):
        h = ss.hex_ok(c)
        if h is None:
            return
        self.st['color'] = h
        self.st['recent'] = ([h] + [x for x in self.st['recent'] if x != h])[:12]
        if self.st['tool'] in ('erase', 'pick'):
            self.set_tool('brush')
        self._show_color()
        self._fill_recent()
        for c_ in {s[0] for s in self._sw}:
            self._draw_swatches(c_)
        self._hover_again()

    def _show_color(self):
        c = self.st['color']
        self.v_hex.set(c)
        cv = self.c_cur
        cv.delete('all')
        n = co.name_of(c)
        if self.printer:
            i = self.printer.nearest(c)
            q = self.k
            cv.create_rectangle(1, 1, 49 * q, 54 * q, fill=c, outline='#3a3a3a')
            cv.create_rectangle(49 * q, 1, 98 * q, 54 * q, fill=i['hex'], outline='#3a3a3a')
            for x, h, t in ((25, c, 'gewählt'), (74, i['hex'], 'gedruckt')):
                cv.create_text(x * q, 45 * q, text=T(t), font=('Segoe UI', 7), fill='#000000' if co.lum(h) > 0.45 else '#ffffff')
            self.l_col.configure(text=i['text'] + '\n' + T('Abweichung dE %s') % fmt(i['de'], 1) + ' – ' + T(quality(i['de'])))
        else:
            cv.create_rectangle(1, 1, 98 * self.k, 54 * self.k, fill=c, outline='#3a3a3a')
            self.l_col.configure(text=n or '')

    def _hex_typed(self, _e=None):
        h = co.lookup(self.v_hex.get())
        if h and h != self.st['color']:
            self.set_color(h)
        else:
            self.v_hex.set(self.st['color'])

    def choose(self):
        from tkinter import colorchooser
        r = colorchooser.askcolor(color=self.st['color'], parent=self.win, title=T('Farbe wählen'))
        if r and r[1]:
            self.set_color(r[1])

    # ------------------------------------------------------------------ Farben im Modell
    def refresh_usage(self):
        s = self.s
        if s is None:
            return
        key = (s.gen, self.pstate, self.st['print'], self.U.THEME_NAME)
        if key == self._usage_key:
            return
        self._usage_key = key
        self.usage = s.usage()
        U, cv = self.U, self.c_used
        cv.delete('all')
        tot = max(1e-9, sum(a for _c, a in self.usage))
        q = self.k
        h = int(22 * q)
        self._used = []
        for i, (c, a) in enumerate(self.usage[:100]):
            y = i * h
            cv.create_rectangle(2, y + 2, 27 * q, y + h - 3, fill=c or s.base_color, outline='#3a3a3a')
            if c is None:
                cv.create_line(2, y + h - 3, 27 * q, y + 2, fill='#3a3a3a')
            p = 100.0 * a / tot
            cv.create_text(35 * q, y + h / 2, text=T('nicht bemalt') if c is None else (co.name_of(c) or c), anchor='w', fill=U.FG, font=U.FONT)
            cv.create_text(258 * q, y + h / 2, text=(fmt(p, 1) if p >= 0.05 else '< ' + fmt(0.1, 1)) + ' %', anchor='e', fill=U.MUTED, font=U.FONT)
            cv.create_text(283 * q, y + h / 2, text='⇄', fill=U.ACCTXT, font=U.FONT_B)
            self._used.append((y, y + h, c))
        cv.configure(height=max(20, len(self._used) * h))
        self._print_info()

    def _used_at(self, e):
        for a, b, c in self._used:
            if a <= e.y < b:
                return c, e.x > 266 * self.k
        return None

    def _used_move(self, e):
        h = self._used_at(e)
        if h:
            self.say('Diese Farbe überall durch die gewählte Farbe ersetzen' if h[1] else 'Klick: mit dieser Farbe weitermalen')

    def _used_click(self, e):
        h = self._used_at(e)
        if h is None or self.s is None:
            return
        c, swap = h
        if not swap:
            if c is None:
                self.set_tool('erase')
            else:
                self.set_color(c)
            return
        s = self.s
        s.begin('Farbe ersetzen')
        if not s.recolor(0 if c is None else s.pal.index(c), s.color_index(self.st['color'])):
            s.cancel_begin()
        self.after_change()

    def _print_info(self):
        n = [(c or self.s.base_color, a) for c, a in self.usage if a >= 0.2] or [(c or self.s.base_color, a) for c, a in self.usage]
        warn = False
        if self.printer and self.st['print'] == 'mix':
            p = self.printer.plan(n)
            worst = max(range(len(n)), key=lambda i: p.de[i])
            t = T('Farben: %d, Mischungen: %d – aus 5 Rollen (Bambu Studio ab 2.9.2; am besten mit Werkzeugwechsler, z. B. Bambu Lab P3C oder H3C).') % (
                len(n), p.n_mix)
            t += ' ' + T('Größte Abweichung: dE %s bei %s.') % (fmt(p.de[worst], 1), co.name_of(n[worst][0]) or n[worst][0])
        else:
            t = T('Eine Farbe = eine Rolle im Drucker.') if len(n) == 1 else T('%d Farben = %d Rollen im Drucker.') % (len(n), len(n))
            t += ' ' + T('Jede Farbe bekommt einen eigenen Platz; welches Filament dort liegt (z. B. Silk Gold), wählst du in Bambu Studio.')
            if len(n) > 4:
                t += ' ' + T('Ein AMS fasst 4 Rollen, ein Bambu Lab P3C hat 5 bis 7 Werkzeuge.')
            if len(n) > 7:
                warn = True
                if self.printer:
                    t += ' ' + T('Besser aus 5 Rollen mischen.')
        self.l_print.configure(text=t, fg=self.warn_col() if warn else self.U.MUTED)
