# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - das Fenster, Teil 1: Aufbau. 90 % des Bildschirms, mittig. Links Werkzeuge und Automatik, Mitte die 3D-Ansicht
(view.View3D, Steuerung wie im Hauptfenster), rechts Teile, Verbinder und Groesse der Figur. Bedienung: tools.py (SepTools)."""
import math
import os
import tkinter as tk
from tkinter import ttk

from hc.i18n import T

from . import session as ss
from .body import SepError
from .magictool import MagicTool
from .seamtool import SeamTool
from .tools import SepTools

WARN = {'dark': '#e8833a'}                  # Hinweisfarbe je Design (hell und Aero: dunkler, lesbar)
WARN_LIGHT = '#b4540a'
TOOLS = (('part', 'Körperteil', 'k', 'Findet Arm, Bein, Kopf … samt dem natürlichen Übergang: darüberfahren, klicken, „Trennen“.'),
         ('brush', 'Pinsel', 'p', 'Auswahl von Hand malen. Umschalt = wegnehmen, Strg + Mausrad = Größe.'),
         ('line', 'Linie', 'l', 'Mit gedrückter linker Taste eine Linie quer über ein Teil ziehen: dort wird gerade geschnitten. Umschalt = waagerecht oder senkrecht.'),
         ('seam', 'Naht', 'n', 'Punkte entlang der gewünschten Naht setzen: Dazwischen rastet die Linie in Falten und auf Farbgrenzen ein.'),
         ('magic', 'Magischer Pinsel', 'm', 'Auf ein Detail klicken oder es kurz übermalen: Augen, Fenster, Embleme, Schnallen. Alles Markierte wird ein einziges Teil. Umschalt = gehört nicht dazu.'))
KINDS = (('part', 'Zapfen am Teil, Loch im Körper'), ('body', 'Zapfen am Körper, Loch im Teil'), ('pin', 'Loser Stift, Loch in beiden'),
         ('fil', 'Stück Filament (1.75 mm) als Stift'), ('none', 'Ohne Verbinder (nur kleben)'))
SHAPES = (('square', 'Vierkant'), ('round', 'Rund'), ('hex', 'Sechskant'))
NOTES = {'thin': 'Für einen gedruckten Zapfen ist es hier zu schmal: Beide Seiten bekommen ein Loch für ein Stück Filament (1.75 mm).',
         'small': 'Der Zapfen passt, er oder die Wand darum ist hier aber dünn.',
         'flip': 'Hier sitzt der Zapfen auf der anderen Seite, weil dort zu wenig Platz für das Loch ist.',
         'none': 'Hier ist kein Platz für einen Verbinder: bitte kleben.',
         'stuck': 'Beim Zusammenstecken könnte dieses Teil anstoßen.',
         'tiny': 'Dieses Detail ist sehr fein: Mit einer 0.4-mm-Düse wird es kaum sauber. Eine größere Figur oder eine feinere Düse hilft.',
         'flat': 'Tiefer geht es hier nicht: Dieses Detail liegt nur glatt auf und wird geklebt.',
         'shallow': 'Hier ist die Figur zu dünn oder zu stark gewölbt: Das Detail reicht nicht so tief hinein wie gewünscht.',
         'behind': 'Was hinter anderen Stellen der Figur liegt, bleibt an ihr. So lässt sich das Detail gerade herausziehen.'}
TROUBLE = {'open': 'Das Teil ist nicht geschlossen. Bitte „Zurück“ und die Stelle etwas anders trennen.',
           'fit': 'Zusammengesteckt stößt das Teil an seinen Nachbarn. Mehr Toleranz oder ein kleinerer Verbinder hilft.',
           'pull': 'Das Teil lässt sich nicht gerade herausziehen. Bitte die Naht etwas anders legen.',
           'scrap': 'An der Naht hängt nach der Farbe noch ein Rest der anderen Seite (eingekreist).',
           'bare': 'Passt und hält, aber hier ist keine deutliche Falte: Die Naht läuft über glatte Fläche und kann sichtbar bleiben (eingekreist). Mit „Naht“ kannst du sie selbst ziehen.'}
DEFAULTS = dict(tool='part', brush=4.0, brush_mode='add', snap=True, snap_line=False, snap_seam=True, far=1.0, kind='part', shape='square', tol=0.2, size=1.0,
                depth=1.0, gap=0.15, spread=False, paint=True, texture=True, pairs=True, hues=True, own=True, edges='auto',
                deep=2.0, dtol=0.15, wall=2.0)               # so oeffnet das Fenster immer, nichts wird von letztem Mal uebernommen
SHARE = 0.9                  # Anteil des Bildschirms


def fmt(v, nd=2):
    from hc import i18n
    s = ('%%.%df' % nd % v).rstrip('0').rstrip('.') if nd else '%d' % round(v)
    return s


def num(s):
    try:
        v = float(str(s).strip().replace('%', '').replace(',', '.'))
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def change(a, b):
    """Aenderung in Prozent, mit Vorzeichen"""
    p = round(100 * (a / b - 1)) if b > 1e-9 else 0
    return ('+%d %%' if p > 0 else '\u2212%d %%' if p < 0 else '%d %%') % abs(p)


class SepWin(SepTools, SeamTool, MagicTool):
    def __init__(self, api, obj):
        from hc import ui as U
        self.api, self.app, self.U = api, api.app, U
        self.obj, self.oid, self.project = obj, obj.id, api.project
        st = self.st = dict(DEFAULTS)
        self.closed = False
        self.result = None
        self._conn_job = None
        self._init_tools()
        win = self.win = tk.Toplevel(self.app)
        win.title(T('Objekt separieren') + ' – ' + (obj.name or T('Objekt')))
        win.configure(bg=U.PANEL)
        from tkinter import font as tkfont
        self.k = max(1.0, tkfont.Font(root=win, font=U.FONT).metrics('linespace') / 15.0)      # grosse Schrift (Windows-Skalierung)
        try:
            from hc import ui as _u
            ic = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(_u.__file__))), 'icon.ico')
            if os.path.isfile(ic):
                win.iconbitmap(ic)
        except tk.TclError:
            pass
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = int(sw * SHARE), int(sh * SHARE)
        win.minsize(min(900, sw), min(560, sh - 80))
        fr = max(0, win.winfo_rooty() - win.winfo_y()) or 30       # Titelleiste mitrechnen: das ganze Fenster steht mittig
        win.geometry('%dx%d+%d+%d' % (w, h - fr, (sw - w) // 2, max(0, (sh - h) // 2)))
        self._build()
        win.protocol('WM_DELETE_WINDOW', self.cancel)
        win.bind('<Key>', self._key)
        win.bind('<MouseWheel>', self._wheel)
        self.say('Das Modell wird vorbereitet …')
        win.update_idletasks()
        self._prep_job = win.after(30, self.prepare)

    def say(self, text):
        if not self.closed:
            self.l_say.configure(text=T(text or ''))

    def warn_col(self):
        return WARN.get(self.U.THEME_NAME, WARN_LIGHT)

    # ------------------------------------------------------------------ Aufbau
    def _column(self, col, padx):
        """Spalte, die rollt, wenn das Fenster zu niedrig ist -> (Canvas, Rahmen, Leiste)"""
        from hc import aero as _aero
        P = self.U.PANEL
        b = tk.Frame(self.win, bg=P)
        b.grid(row=0, column=col, sticky='ns', padx=padx, pady=(8, 4))
        c = tk.Canvas(b, bg=P, highlightthickness=0, width=10, height=100)
        sb = ttk.Scrollbar(b, orient='vertical', command=_aero.scroll_cmd(c), style=self.U.wide_sb(self.win))
        c.configure(yscrollcommand=sb.set)
        c.pack(side='left', fill='both', expand=True)
        f = tk.Frame(c, bg=P)
        c.create_window(0, 0, anchor='nw', window=f)
        for w in (f, c):
            w.bind('<Configure>', lambda _e: self._region(c, f, sb), add='+')
        return c, f, sb

    @staticmethod
    def _region(c, f, sb):
        w, h = f.winfo_reqwidth(), f.winfo_reqheight()
        if int(c.cget('width')) != w:
            c.configure(width=w)
        c.configure(scrollregion=(0, 0, w, max(h, c.winfo_height())))
        if h <= c.winfo_height():
            c.yview_moveto(0)
            if sb.winfo_manager():
                sb.pack_forget()
        elif not sb.winfo_manager() and c.winfo_height() > 1:
            sb.pack(side='right', fill='y', before=c)

    def _build(self):
        U = self.U
        P = U.PANEL
        win = self.win
        win.rowconfigure(0, weight=1)
        win.columnconfigure(1, weight=1)
        self.lc, self.left, self.lsb = self._column(0, (8, 6))
        self.mid = tk.Frame(win, bg=U.LINE)
        self.mid.grid(row=0, column=1, sticky='nsew', pady=(8, 4))
        self.rc, self.right, self.rsb = self._column(2, (6, 8))
        foot = self.foot = tk.Frame(win, bg=P)
        foot.grid(row=1, column=0, columnspan=3, sticky='ew', padx=8, pady=(2, 8))
        self.b_ok = U.Btn(foot, T('Übernehmen'), self.apply, '', None, padx=14, bg=U.HONEY, fg='#1b1b1b')
        self.b_ok.pack(side='right')
        U.Btn(foot, T('Abbrechen'), self.cancel, '', None, padx=12).pack(side='right', padx=6)
        self.l_say = tk.Label(foot, text='', bg=P, fg=U.FG, font=U.FONT, anchor='w', justify='left')
        self.l_say.pack(side='left', fill='x', expand=True)
        self._build_left()
        self._build_right()
        self._build_grow()
        try:
            from hc.hollowmode import theme_follow
            theme_follow(self.app, self.left, self._theme)
        except ImportError:
            pass

    def _theme(self):
        """Designwechsel bei offenem Fenster: neu aufbauen, was die Farbtabellen nicht erreichen"""
        for f in (self.left, self.right):
            for w in f.winfo_children():
                w.destroy()
        self.f_grow.destroy()
        if self.f_magic is not None:
            self.f_magic.destroy()
            self.f_magic = None
        self._build_left()
        self._build_right()
        self._build_grow()
        self.refresh()
        self.redraw()                                             # auch der Hintergrund der Ansicht wechselt gleich mit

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

    def _btn(self, parent, text, cmd, tip='', side=None, main=False, **pack):
        U = self.U
        kw = dict(bg=U.HONEY, fg='#1b1b1b') if main else {}
        b = U.Btn(parent, T(text), cmd, '', None, padx=6, pady=4, **kw)
        if side:
            b.pack(side=side, **dict(dict(fill='x', expand=True, padx=1), **pack))
        else:
            b.pack(**dict(dict(fill='x', padx=1, pady=1), **pack))
        if tip:
            b.bind('<Enter>', lambda _e: self.say(tip), add='+')
        return b

    def _label(self, parent, text='', width=None, col=None, height=0, **pack):
        U = self.U
        lb = tk.Label(parent, text=T(text), bg=U.PANEL, fg=col or U.FG, font=U.FONT, anchor='w', justify='left', wraplength=width or self.lw, height=height)
        lb.pack(**dict(dict(fill='x'), **pack))
        return lb

    def _check(self, parent, text, var, cmd, width=None):
        U = self.U
        c = tk.Checkbutton(parent, text=T(text), variable=var, command=cmd, bg=U.PANEL, fg=U.FG, selectcolor=U.PANEL2, activebackground=U.PANEL,
                           activeforeground=U.FG, font=U.FONT, anchor='w', justify='left', wraplength=(width or self.lw) - int(26 * self.k))
        c.pack(fill='x')
        return c

    def _radio(self, parent, text, var, val, cmd, side='left', wrap=0):
        U = self.U
        r = tk.Radiobutton(parent, text=T(text), variable=var, value=val, command=cmd, bg=U.PANEL, fg=U.FG, selectcolor=U.PANEL2,
                           activebackground=U.PANEL, activeforeground=U.FG, font=U.FONT, anchor='w', justify='left', wraplength=wrap, padx=0)
        r.pack(side=side, padx=(0, 5), fill='x' if side == 'top' else 'none')
        return r

    def _slider(self, parent, label, lo, hi, get, put, unit='mm', step=0.01, k=1.0, top=None):
        """Regler mit Feld: getippte Werte gelten genau, nur der Regler rastet auf step. k: Anzeige = Wert * k (Prozent), top: groesster
        getippter Wert -> Funktion zum Auffrischen"""
        U = self.U
        r = tk.Frame(parent, bg=U.PANEL)
        r.pack(fill='x', pady=(2, 0))
        tk.Label(r, text=T(label), bg=U.PANEL, fg=U.FG, font=U.FONT, anchor='w').pack(side='left')
        tk.Label(r, text=unit, bg=U.PANEL, fg=U.MUTED, font=U.FONT).pack(side='right')
        v = tk.StringVar()
        e = tk.Entry(r, textvariable=v, width=6, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat', font=U.FONT, justify='right')
        e.pack(side='right', padx=4)
        sc = ttk.Scale(parent, from_=lo, to=hi, orient='horizontal')
        sc.pack(fill='x', pady=(1, 2))
        busy = [False]

        def show():
            busy[0] = True
            x = get() * k
            sc.set(min(hi, max(lo, x)))
            v.set(fmt(x, 3))
            busy[0] = False

        def slid(_v):
            if not busy[0]:
                put(round(round(float(sc.get()) / step) * step, 6) / k)
                v.set(fmt(get() * k, 3))

        def typed(_e=None):
            x = num(v.get())
            if x is not None and abs(x - get() * k) > 1e-9:
                put(min(top if top is not None else hi, max(lo, x)) / k)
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
        self.lw = int(230 * self.k)
        tk.Frame(L, bg=P, width=self.lw, height=1).pack()         # Mindestbreite
        self._head(L, 'Werkzeug')
        self.tbtn = {}
        for key, text, hot, tip in TOOLS:
            self.tbtn[key] = self._btn(L, text, lambda k=key: self.set_tool(k), T(tip) + '  [' + hot.upper() + ']')
        self.opt = tk.Frame(L, bg=P)
        self.opt.pack(fill='x', pady=(4, 0))
        self.b_cut = self._btn(L, 'Trennen', self.cut, T('Schneidet die Auswahl ab und setzt den Verbinder.') + '  [' + T('Eingabetaste') + ']', main=True, pady=(6, 1))
        self.b_clear = self._btn(L, 'Auswahl aufheben', self.clear, T('Auswahl aufheben') + '  [Esc]')
        self._head(L, 'Automatisch')
        self.l_auto = self._label(L)
        self.f_pairs = tk.Frame(L, bg=P)                          # nur zu sehen, wenn es ein Paar gibt
        self.f_pairs.pack(fill='x')
        self.v_pairs = tk.BooleanVar(value=self.st['pairs'])
        self.v_hues = tk.BooleanVar(value=self.st['hues'])
        self.c_hues = self._check(self.f_pairs, 'Farben des Modells als Hilfe nutzen (die Form entscheidet)', self.v_hues, lambda: self.set_hues(self.v_hues.get()))
        self.c_pairs = self._check(self.f_pairs, 'Paare zusammen lassen, zum Beispiel beide Beine (ein Verbinder statt zwei)', self.v_pairs, self._pairs_changed)
        r = tk.Frame(L, bg=P)
        r.pack(fill='x')
        self.b_less = self._btn(r, '–', lambda: self.set_auto(-1), 'Ein Teil weniger', side='left')
        self.l_n = tk.Label(r, text='', bg=P, fg=U.FG, font=U.FONT_B, width=4)
        self.l_n.pack(side='left')
        self.b_more = self._btn(r, '+', lambda: self.set_auto(1), 'Ein Teil mehr', side='left')
        self.b_prev = self._btn(L, 'Vorschau', lambda: self.set_preview(not self.preview), 'Zeigt die Teile farbig auf der Figur, ohne zu schneiden.')
        self.b_auto = self._btn(L, 'Automatisch trennen', self.auto, 'Trennt alle vorgeschlagenen Teile auf einmal. Strg+Z nimmt es zurück.')
        self._head(L, 'Schritte')
        r = tk.Frame(L, bg=P)
        r.pack(fill='x')
        self.b_undo = self._btn(r, 'Zurück', self.undo, T('Letzten Schritt zurücknehmen') + '  [Strg+Z]', side='left')
        self.b_redo = self._btn(r, 'Vor', self.redo, T('Zurückgenommenen Schritt wiederholen') + '  [Strg+Y]', side='left')
        self._head(L, 'Für den Druck')
        self.b_lay = self._btn(L, 'Teile ausrichten', self.lay, 'Dreht jedes Teil mit der Verbindungsstelle zur Platte und so, dass möglichst wenig Stützen nötig sind.')
        self.b_other = self._btn(L, 'Andere Lage', self.other_lay, 'Nächste gute Lage für das gewählte Teil')
        self.v_guard = tk.BooleanVar(value=self.s is None or self.s.guard)
        self._check(L, 'Nie Stützen im Gesicht', self.v_guard, lambda: self.set_guard(self.v_guard.get()) if self.s is not None else None)
        self.b_face = self._btn(L, 'Gesicht zeigen', self.point_face, 'Stimmt die rosa Stelle nicht? Hier klicken und dann auf die Nase der Figur.')
        self.l_thin = self._label(L, col=self.warn_col())
        self.l_thin.pack_forget()                                 # nur da, wenn es etwas zu warnen gibt
        self.l_lay = self._label(L, col=U.MUTED)
        self._head(L, 'Ansicht')

        def far(v):
            self.st['far'] = v
            if self.s is not None:
                self.spread()
        self.far_show = self._slider(L, 'Auseinanderziehen', 0, 300, lambda: self.st['far'], far, '%', 1, 100.0)
        self.f_own = tk.Frame(L, bg=P)
        self.f_own.pack(fill='x')
        self.v_own = tk.BooleanVar(value=self.st['own'])
        self.c_own = self._check(self.f_own, 'Farben des Modells zeigen', self.v_own, lambda: self.show_own(self.v_own.get()))
        self._btn(L, 'Einpassen', lambda: self.view and self.view.fit(), T('Zeigt alles') + '  [' + T('Leertaste') + ']')
        self._tool_opts()

    def _tool_opts(self):
        """Einstellungen des gewaehlten Werkzeugs"""
        U, o = self.U, self.opt
        for w in o.winfo_children():
            w.destroy()
        t = self.st['tool']
        for k, b in self.tbtn.items():
            self._lit(b, k == t)
        self.brush_show = self.b_small = self.b_big = None
        if t == 'magic':                                          # er hat sein eigenes Feld neben dem Menue
            self.b_cut.pack_forget()
            self.b_clear.pack_forget()
            tk.Frame(o, bg=U.PANEL, height=1).pack()              # sonst behaelt der leere Rahmen seine alte Hoehe
        elif not self.b_cut.winfo_manager():
            self.b_cut.pack(fill='x', padx=1, pady=(6, 1), after=o)
            self.b_clear.pack(fill='x', padx=1, pady=1, after=self.b_cut)
        self._magic_panel()
        if t == 'part':
            r = tk.Frame(o, bg=U.PANEL)
            r.pack(fill='x')
            self.b_small = self._btn(r, 'Kleiner', lambda: self.bigger(-1), T('Kleinerer Teil an dieser Stelle, zum Beispiel nur die Hand') + '  [–]', side='left')
            self.b_big = self._btn(r, 'Größer', lambda: self.bigger(1), T('Größerer Teil an dieser Stelle, zum Beispiel der ganze Arm') + '  [+]', side='left')
        elif t == 'brush':
            self.brush_show = self._slider(o, 'Pinselgröße', 0.2, 30.0, lambda: self.st['brush'], lambda v: self.set_brush(v, False), 'mm', 0.1, 1.0, 200.0)
            r = tk.Frame(o, bg=U.PANEL)
            r.pack(fill='x')
            self.v_mode = tk.StringVar(value=self.st['brush_mode'])
            for val, text in (('add', 'dazu'), ('sub', 'wegnehmen')):
                self._radio(r, text, self.v_mode, val, lambda: self.st.update(brush_mode=self.v_mode.get()))
            self.v_snap = tk.BooleanVar(value=bool(self.st['snap']))
            self._check(o, 'Naht in die nächste Falte legen', self.v_snap, lambda: self.st.update(snap=self.v_snap.get()))
        elif t == 'seam':
            r = tk.Frame(o, bg=U.PANEL)
            r.pack(fill='x')
            self._btn(r, 'Schließen', self.close_path, T('Naht schließen, wenn nötig hinten herum') + '  [' + T('Eingabetaste') + ']', side='left')
            self._btn(r, 'Punkt weg', self.path_back, T('Letzten Punkt wegnehmen') + '  [' + T('Rücktaste') + ']', side='left')
            self.v_snap = tk.BooleanVar(value=bool(self.st['snap_seam']))
            self._check(o, 'In Falten und Farbgrenzen einrasten', self.v_snap, lambda: self._snap_seam(self.v_snap.get()))
        elif t == 'line':
            self.v_snap = tk.BooleanVar(value=bool(self.st['snap_line']))
            self._check(o, 'Naht in die nächste Falte legen (sonst gerade)', self.v_snap, lambda: self.st.update(snap_line=self.v_snap.get()))

    def set_tool(self, k):
        self.st['tool'] = k
        if k == 'magic' and self.s is not None:
            self.s.choice = None
        if k != 'seam':
            self.drop_path()                                      # die Auswahl bleibt
        if self.hot is not None or self.preview:
            self.hot = self._node = None
            self.set_preview(False)
        self._tool_opts()
        if self.s is not None:
            self._show()
            self.view.canvas.configure(cursor='crosshair' if k in ('line', 'seam', 'magic') else 'arrow')
        self.say(next(t[3] for t in TOOLS if t[0] == k))

    def set_brush(self, v, show=True):
        self.st['brush'] = min(200.0, max(0.05, v))
        if show and self.brush_show:
            self.brush_show()
        self.redraw()

    def _build_right(self):
        U, st, R = self.U, self.st, self.right
        P = U.PANEL
        self.rw = int(290 * self.k)
        tk.Frame(R, bg=P, width=self.rw, height=1).pack()
        self._head(R, 'Teile')
        self.f_list = tk.Frame(R, bg=P)
        self.f_list.pack(fill='x')
        r = tk.Frame(R, bg=P)
        r.pack(fill='x', pady=(3, 0))
        self.b_join = self._btn(r, 'Wieder verbinden', self.join, T('Fügt das gewählte Teil wieder fest an.') + '  [' + T('Entf') + ']', side='left')
        self.b_name = self._btn(r, 'Umbenennen', self.rename, 'Name des gewählten Teils ändern', side='left')
        self.b_verify = self._btn(R, 'Trennung prüfen', self.verify, 'Prüft jedes Teil noch einmal: geschlossen, passt zusammen, lässt sich herausziehen, Naht sauber.')
        self._head(R, 'Verbinder')
        self.l_for = self._label(R, width=self.rw)
        self.f_kind = tk.Frame(R, bg=P)                           # hier steht je nach Teil: Verbinder oder Fuss eines Details
        self.f_kind.pack(fill='x')
        self.f_plug, self.f_foot = tk.Frame(self.f_kind, bg=P), tk.Frame(self.f_kind, bg=P)
        self.f_plug.pack(fill='x')
        all_, R = R, self.f_plug
        self.v_kind, self.v_shape = tk.StringVar(), tk.StringVar()
        for val, text in KINDS:
            self._radio(R, text, self.v_kind, val, lambda: self.set_conn('kind', self.v_kind.get()), 'top', self.rw - int(26 * self.k))
        r = tk.Frame(R, bg=P)
        r.pack(fill='x', pady=(2, 0))
        for val, text in SHAPES:
            self._radio(r, text, self.v_shape, val, lambda: self.set_conn('shape', self.v_shape.get()))
        c = self._conn
        self.conn_show = [
            self._slider(R, 'Toleranz (Spiel)', 0.0, 0.6, lambda: c('tol'), lambda v: self.set_conn('tol', v), 'mm', 0.01, 1.0, 2.0),
            self._slider(R, 'Dicke', 40, 150, lambda: c('size'), lambda v: self.set_conn('size', v), '%', 1, 100.0),
            self._slider(R, 'Länge', 40, 200, lambda: c('depth'), lambda v: self.set_conn('depth', v), '%', 1, 100.0),
            self._slider(R, 'Spiel der Schnittflächen', 0.0, 0.5, lambda: c('gap'), lambda v: self.set_conn('gap', v), 'mm', 0.01, 1.0, 1.0)]
        self.b_all = self._btn(R, 'Für alle Teile übernehmen', self.conn_all, 'Alle Teile bekommen diese Verbinder-Einstellungen.')
        self.foot_show = [self._slider(self.f_foot, 'Tiefe in der Figur', 0.4, 8.0, lambda: c('deep'), lambda v: self.set_conn('deep', v), 'mm', 0.1, 1.0, 50.0),
                          self._slider(self.f_foot, 'Spiel rundum', 0.0, 0.6, lambda: c('tol'), lambda v: self.set_conn('tol', v), 'mm', 0.01, 1.0, 2.0)]
        R = all_
        self.l_note = self._label(R, width=self.rw, col=self.warn_col())
        self._head(R, 'Größe der ganzen Figur')
        self.l_size = self._label(R, width=self.rw)
        r = tk.Frame(R, bg=P)
        r.pack(fill='x')
        tk.Label(r, text=T('Größe'), bg=P, fg=U.FG, font=U.FONT).pack(side='left')
        tk.Label(r, text='%', bg=P, fg=U.MUTED, font=U.FONT).pack(side='right')
        self.v_scale = tk.StringVar(value='100')
        e = self.e_scale = tk.Entry(r, textvariable=self.v_scale, width=7, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat', font=U.FONT, justify='right')
        e.pack(side='right', padx=4)
        e.bind('<Return>', lambda _e: (self._scale_typed(), self.view.canvas.focus_set() if self.view else None))
        e.bind('<FocusOut>', self._scale_typed)
        self._head(R, 'Beim Übernehmen')
        self.v_spread, self.v_paint = tk.BooleanVar(value=bool(st['spread'])), tk.BooleanVar(value=bool(st['paint']))
        self._check(R, 'Teile nebeneinander auf die Platte stellen', self.v_spread, lambda: self.st.update(spread=self.v_spread.get()), self.rw)
        self.c_paint = self._check(R, 'Teile in ihren Farben (sonst wie vorher)', self.v_paint, self._paint_set, self.rw)

    def _paint_set(self):
        self.st['texture' if self.s is not None and self.s.colorful else 'paint'] = self.v_paint.get()

    def _paint_show(self):
        """Figur mit eigenen Farben: der Haken fragt, ob sie bleiben (Vorgabe ja). Sonst: jedes Teil in seiner Farbe"""
        own = self.s.colorful
        self.c_paint.configure(text=T('Farben der Figur behalten (sonst je Teil eine Farbe)' if own else 'Teile in ihren Farben (sonst wie vorher)'))
        self.v_paint.set(bool(self.st['texture' if own else 'paint']))

    def keep_colors(self):
        return bool(self.st['texture']) if self.s.colorful else not self.st['paint']

    def set_keep(self, on):
        self.st.update({'texture': bool(on)} if self.s.colorful else {'paint': not on})
        self._paint_show()

    def _build_grow(self):
        """Groessenvorschlag: unten ueber der 3D-Ansicht, nur sichtbar, wenn es irgendwo eng ist"""
        U, P = self.U, self.U.PANEL
        self.f_grow = tk.Frame(self.mid, bg=U.HONEY)
        f = tk.Frame(self.f_grow, bg=P)
        f.pack(fill='x', padx=2, pady=2)
        self.l_grow = self._label(f, width=int(620 * self.k), padx=6, pady=(4, 2))
        r = self.f_grow_b = tk.Frame(f, bg=P)
        r.pack(fill='x', padx=5, pady=(0, 5))
        self.b_grow = {}
        self.mid.bind('<Configure>', lambda _e: self._grow_fit(), add='+')

    def _grow_fit(self):
        """Vorschlag an die Breite der Ansicht anpassen: Text umbrechen, Knoepfe notfalls untereinander"""
        if self.closed or not self.f_grow_b.winfo_exists():       # das Fenster geht gerade zu
            return
        B = self.f_grow_b.winfo_children()
        if not B:
            return
        room = max(200, self.mid.winfo_width() - int(30 * self.k))
        self.l_grow.configure(wraplength=min(int(620 * self.k), room - 16))
        side = 'left' if sum(b.winfo_reqwidth() + 2 for b in B) + 14 <= room else 'top'
        for b in B:
            b.pack_configure(side=side, pady=0 if side == 'left' else 1)

    # ------------------------------------------------------------------ Auffrischen
    def refresh(self):
        """Alles, was von den Teilen abhaengt"""
        if self.closed or self.s is None:
            return
        self._fill_list()
        self._conn_refresh()
        self._auto_label()
        self._size_refresh()
        self._lay_label()
        self._buttons()

    def _lit(self, b, on):
        """Knopf als eingeschaltet zeigen"""
        U = self.U
        b._bg = b._bg0 = U.HONEY if on else U.PANEL2
        b.configure(bg=b._bg0, fg='#1b1b1b' if on else U.FG)

    def _lay_label(self):
        """Bereich „Für den Druck“: Knoepfe und was die Ausrichtung bringt"""
        self._lit(self.b_lay, self.laid)
        self.b_lay.configure(text=T('Wieder zusammensetzen' if self.laid else 'Teile ausrichten'))
        self._lit(self.b_face, self.facing)
        self.v_guard.set(self.s.guard)
        self._on(self.b_other, self.laid and self.cur in self.s.laid)
        t, W = [], self.s.thin() if self.laid else {}
        for u, q in list(W.items())[:1]:
            t.append(T('Achtung, „%s“: Die orange Stelle ist nur %s mm dünn und trägt beim Drucken %s mm Höhe allein. Dort kann das Teil abbrechen. „Andere Lage“ probieren oder kräftige Stützen setzen.') %
                     (self.s.title(u), fmt(q['thick'], 1), fmt(q['height'], 0)))
        if len(W) > 1:
            t.append(T('So eine Stelle haben auch: %s.') % ', '.join(self.s.title(u) for u in list(W)[1:]))
        self.l_thin.configure(text='\n'.join(t))
        if t:
            self.l_thin.pack(fill='x', before=self.l_lay)
        else:
            self.l_thin.pack_forget()
        if not self.laid:
            self.l_lay.configure(text='')
            return
        r, t = self.s.lay_sum(), []
        if r['before'] > 1:
            t.append(T('Sichtbare Stützstellen %s, Stützen %s gegenüber der Haltung der Figur.') % (change(r['seen'], r['seen_before']), change(r['volume'], r['before'])))
        if r['hidden'] > 1:
            t.append(T('%d %% der gestützten Fläche liegen an den Verbindungen, dort sieht man später nichts.') % round(100 * r['hidden'] / (r['hidden'] + r['seen'])))
        if r['face'] >= 0.5:
            t.append(T('Im Gesicht hängen %s mm² leicht über (Haltung der Figur: %s). In der 3MF-Datei sind Stützen dort gesperrt.') % (fmt(r['face'], 0), fmt(r['face_before'], 0)))
        if any(j.main and j.plug.kind in ('part', 'body') for g in self.s.figs if g.body is not None for j in g.body.joints):
            t.append(T('Tipp: Mit „Loser Stift“ stehen die Teile direkt auf der Schnittfläche, das spart noch mehr Stützen.'))
        if not r['fits']:
            t.append(T('Zusammen sind die Teile größer als die Druckplatte: bitte auf mehrere Platten verteilen.'))
        self.l_lay.configure(text='\n'.join(t))

    def _on(self, b, on):
        """Knopf ausgrauen, wenn er gerade nichts tut"""
        if b is not None:
            U = self.U
            main = b._bg0 == U.HONEY
            b.configure(fg=('#1b1b1b' if main else U.FG) if on else U.MUTED)

    def _buttons(self):
        s = self.s
        if s is None:
            return
        magic = self.magic_on()
        if magic:
            self._magic_buttons()
        on = bool(s.marks) if magic else s.choice is not None or self.hot is not None         # leuchtet erst, wenn es etwas zu trennen gibt
        bg = self.U.HONEY if on else self.U.PANEL2
        if self.b_cut._bg0 != bg:
            self.b_cut._bg = self.b_cut._bg0 = bg
            self.b_cut.configure(bg=bg)
        self._on(self.b_cut, on)
        self._on(self.b_clear, s.marks if magic else s.choice is not None)
        self._on(self.b_undo, s.undo or magic and s.mundo)
        self._on(self.b_redo, s.redo or magic and s.mredo)
        if magic:
            return
        c = self.cand
        self._on(self.b_small, c is not None and c[3] > 0)
        self._on(self.b_big, c is not None and c[3] < len(c[2]) - 1)

    def _pairs_changed(self):
        self.st['pairs'] = self.s.together = bool(self.v_pairs.get())
        self.nauto = None
        if self.preview:
            self._fill_preview()
            self._show()
        self._auto_label()

    def _auto_label(self):
        if self.s is None or self.closed:
            return
        if self.s.busy() is None and any(self.s.pairs(i) for i, g in enumerate(self.s.figs) if g.state == 'ready'):
            self.c_pairs.pack(anchor='w', fill='x')
        else:
            self.c_pairs.pack_forget()
            self.f_pairs.configure(height=1)
        col = self.s.colored()                                    # nur bei Modellen mit mehreren Farben; die Suche aendert man vor dem Trennen
        for w, on, f in ((self.c_hues, col and not any(g.body is not None and g.body.joints for g in self.s.figs), self.f_pairs), (self.c_own, col, self.f_own)):
            if on:
                w.pack(anchor='w', fill='x')
            else:
                w.pack_forget()
                f.configure(height=1)
        k, n, m = self.auto_count()
        busy = self.s.busy() is not None
        self.l_n.configure(text='' if busy or not m else str(k))
        t = T('Die Übergänge werden noch gesucht.') if busy else T('Keine weiteren natürlichen Übergänge gefunden.') if not m else \
            T('Empfohlen: %d. Möglich: bis %d.') % (n, m) if n else T('Nichts mehr nötig. Möglich: bis %d.') % m
        self.l_auto.configure(text=t)
        self.b_prev.configure(text=T('Vorschau aus' if self.preview else 'Vorschau'))
        self._on(self.b_auto, k)
        self._on(self.b_prev, m)
        self._on(self.b_less, k > 1)
        self._on(self.b_more, k < m)

    def _fill_list(self):
        U, f = self.U, self.f_list
        for w in f.winfo_children():
            w.destroy()
        self.rows = {}
        home = self.s.small_home()
        for u, g, p in self.s.pieces():
            if u // ss.STEP in home or g.state == 'small':
                continue
            on = u == self.cur
            bg = U.HONEY if on else U.PANEL2
            fg = '#1b1b1b' if on else U.FG
            r = tk.Frame(f, bg=bg, cursor='hand2')
            r.pack(fill='x', pady=1)
            col = ss.hexc(p.color) if p is not None and p.color is not None else self.s.color
            c = tk.Label(r, bg=col, width=3, cursor='hand2')
            c.pack(side='left', padx=(4, 6), pady=4)
            n = tk.Label(r, text=self.s.title(u), bg=bg, fg=fg, font=U.FONT, anchor='w')
            n.pack(side='left', fill='x', expand=True)
            hid = u in self.pgl.hidden
            eye = tk.Label(r, text=T('aus') if hid else T('an'), bg=bg, fg=U.MUTED if hid and not on else fg, font=U.FONT, cursor='hand2', width=4)
            eye.pack(side='right', padx=(2, 4))
            warn, q = None, self.s.proved(u)
            if self.s.hints(u) or q and q['trouble']:
                warn = tk.Label(r, text='!', bg=bg, fg=fg if on else self.warn_col(), font=U.FONT_B)
                warn.pack(side='right')
            elif q:                                               # zweite Pruefung bestanden
                warn = tk.Label(r, text='✓', bg=bg, fg=fg if on else U.MUTED, font=U.FONT_B)
                warn.pack(side='right')
            c.bind('<Button-1>', lambda _e, u=u: self.recolor(u))
            eye.bind('<Button-1>', lambda _e, u=u: self.toggle(u))
            c.bind('<Enter>', lambda _e: self.say('Farbe dieses Teils ändern'))
            eye.bind('<Enter>', lambda _e: self.say('Teil ein- oder ausblenden (nur in dieser Ansicht)'))
            for w in (r, n) + ((warn,) if warn else ()):
                w.bind('<Button-1>', lambda _e, u=u: self.select(None if self.cur == u else u))
            n.bind('<Double-Button-1>', lambda _e, u=u: (self.select(u), self.rename()))
            r.bind('<Enter>', lambda _e, u=u: self._glow(u))
            r.bind('<Leave>', lambda _e: self._glow(None))
            self.rows[u] = r
        self._on(self.b_join, self.cur is not None and self.s.joint(self.cur) is not None)
        self._on(self.b_name, self.cur is not None)
        self._on(self.b_verify, any(u % ss.STEP for u in self.rows))

    def _glow(self, u):
        if self.pgl is not None and self.pgl.glow != u:
            self.pgl.glow = u
            self.redraw()

    def select(self, u):
        """Teil in der Liste waehlen (None: keins)"""
        if u != self.cur:
            self.cur = u
            if self.s is not None:
                self._fill_list()
                self._conn_refresh()
                self._on(self.b_other, self.laid and u in self.s.laid)
                self.redraw()                                     # Kreis um eine auffaellige Stelle

    def toggle(self, u):
        self.pgl.hidden ^= {u}
        self._fill_list()
        self.redraw()

    def recolor(self, u):
        from tkinter import colorchooser
        p = self.s.piece(u)
        old = ss.hexc(p.color) if p.color is not None else self.s.color
        c = colorchooser.askcolor(old, parent=self.win, title=T('Farbe von „%s“') % self.s.title(u))[1]
        if c:
            self.s.recolor(u, ss.rgb(c))
            self.after_change()

    def rename(self):
        """Name direkt in der Liste aendern"""
        u = self.cur
        if u is None or u not in self.rows or self._busy:
            return
        U, r = self.U, self.rows[u]
        n = r.winfo_children()[1]
        v = tk.StringVar(value=self.s.title(u))
        e = self.e_name = tk.Entry(r, textvariable=v, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat', font=U.FONT)
        n.pack_forget()
        e.pack(side='left', fill='x', expand=True, padx=2)
        e.select_range(0, 'end')
        e.focus_set()
        done = [False]

        def ok(keep):
            if done[0] or self.closed:
                return
            done[0] = True
            t = v.get().strip()
            if keep and t and t != self.s.title(u):
                self.s.rename(u, t)
            self.after_change()
        e.bind('<Return>', lambda _e: ok(True))
        e.bind('<Escape>', lambda _e: ok(False))
        e.bind('<FocusOut>', lambda _e: ok(True))

    # ------------------------------------------------------------------ Verbinder
    def _joint(self):
        return self.s.joint(self.cur) if self.s is not None and self.cur is not None and self.cur % ss.STEP else None

    def _conn(self, k):
        """Jetziger Wert: des gewaehlten Teils, sonst die Vorgabe fuer neue Teile"""
        if self._conn_new and k in self._conn_new:
            return self._conn_new[k]
        j = self._joint()
        return self.st[k] if j is None else j.want if k == 'deep' and j.detail else j.opt[k]

    _conn_new = None

    def set_conn(self, k, v):
        """Einstellung aendern: am gewaehlten Teil (kurz gewartet, bis der Regler ruht), sonst fuer neue Teile"""
        if self.s is None or self._joint() is None:
            self.st[k] = v
            if self.s is not None:
                self.s.opt[k] = v
            return
        self._conn_new = dict(self._conn_new or {}, **{k: v})
        if self._conn_job is not None:
            self.win.after_cancel(self._conn_job)
        self._conn_job = self.win.after(300, self.conn_now)

    def conn_now(self):
        """Wartende Aenderung jetzt ausfuehren"""
        if self._conn_job is not None:
            self.win.after_cancel(self._conn_job)
            self._conn_job = None
        if self._busy and self._conn_new:                         # es wird noch gerechnet: gleich danach
            self._conn_job = self.win.after(100, self.conn_now)
            return
        kw, self._conn_new = self._conn_new, None
        if not kw or self.cur is None or self.closed:
            return
        try:
            self._wait(lambda: self.s.connector(self.cur, **kw), 'Der Verbinder wird angepasst …')
        except (SepError, ValueError) as ex:
            self.say(str(ex))
        self.after_change()

    def conn_all(self):
        """Einstellungen fuer alle Teile und fuer neue uebernehmen"""
        if self.s is None:
            return
        self.conn_now()
        kw = {k: self._conn(k) for k in ('kind', 'shape', 'tol', 'size', 'depth', 'gap')}
        self.st.update(kw)
        self.s.opt.update(kw)
        n = self._wait(lambda: self.s.connector_all(**kw), 'Die Verbinder werden angepasst …')
        self.after_change()
        self.say(T('Verbinder von %d Teilen angepasst.') % n if n else 'Gilt jetzt für alle neuen Teile.')

    def _conn_refresh(self):
        j = self._joint()
        self.l_for.configure(text=T('von „%s“') % self.s.title(self.cur) if j is not None else T('für neue Teile'))
        foot = j is not None and j.detail
        if foot == bool(self.f_plug.winfo_manager()):             # Details haben keinen Verbinder, sondern einen Fuss
            (self.f_plug if foot else self.f_foot).pack_forget()
            (self.f_foot if foot else self.f_plug).pack(fill='x')
        self.v_kind.set(self._conn('kind'))
        self.v_shape.set(self._conn('shape'))
        for f in self.foot_show if foot else self.conn_show:
            f()
        h = self.s.hints(self.cur) if j is not None else []
        r = self.s.proved(self.cur) if j is not None else None
        bad = bool(r and r['trouble'])
        t = [self.note_text(h[0]) if h else self.plug_text(j), self.trouble_text(r) if bad else self.proof_text(j, r)]
        self.l_note.configure(text='\n'.join(x for x in t if x), fg=self.warn_col() if h or bad else self.U.MUTED)

    def plug_text(self, j):
        if j is not None and j.detail and j.move is not None:
            return T('Steckt %s mm tief in der Figur, %s mm Spiel rundum') % (fmt(j.plug.depth, 1), fmt(j.plug.tol, 2))
        if j is None or j.plug.kind == 'none':
            return ''
        q = j.plug
        if q.kind == 'fil':
            return T('Loch für Filament, %s mm tief') % fmt(q.depth, 1)
        return T('Zapfen %s mm dick, %s mm lang, Wand darum mindestens %s mm') % (fmt(2 * q.a, 1), fmt(q.depth, 1), fmt(q.wall, 1))

    @staticmethod
    def trouble_text(r):
        if r.get('stuck'):                                        # ein Teil aus vielen getrennten Stellen
            return T('An einer Stelle klemmt das Teil beim Herausziehen.') if r['stuck'] == 1 else T('An %d Stellen klemmt das Teil beim Herausziehen.') % r['stuck']
        return T(TROUBLE[r['trouble']])

    def proof_text(self, j, r):
        """Ergebnis der zweiten Pruefung eines guten Teils"""
        if j is None or r is None:
            return ''
        t = T('Geprüft: Das Teil ist geschlossen, passt und lässt sich herausziehen.')
        if j.flat or r['seam'] is None:
            return t
        k = 'Die Naht liegt zu %d %% in Falten oder auf Farbgrenzen.' if self.s.colored() and self.s.hues else 'Die Naht liegt zu %d %% in Falten.'
        return t + ' ' + T(k) % round(100 * r['seam']['on'])

    @staticmethod
    def note_text(h):
        k, z = h
        return T(NOTES[k]) + (' ' + T('Ab %d %% Größe der ganzen Figur passt der gewünschte Zapfen.') % z if z and k != 'stuck' else '')

    # ------------------------------------------------------------------ Groesse der ganzen Figur
    def _size_refresh(self):
        s = self.s
        self.l_size.configure(text=' × '.join(fmt(v, 1) for v in s.size()) + ' mm')
        if self.win.focus_get() is not self.e_scale:
            self.v_scale.set(fmt(100 * s.scale, 2))
        H = s.grow_hint()
        if not H or self._no_grow == [h['scale'] for h in H]:
            self.f_grow.place_forget()
            return
        n = H[0]['tight']
        if H[0]['wall'] < 2:
            t = T('An einer Verbindung ist es eng.') if n == 1 else T('An %d Verbindungen ist es eng.') % n
        else:
            t = T('An einer Verbindung ist die Wand dünner als 2 mm.') if n == 1 else T('An %d Verbindungen ist die Wand dünner als 2 mm.') % n
        t += ' ' + T('Vorschlag: die ganze Figur vergrößern, dann bleibt rings um die Verbinder genug Wand.')
        if H[-1]['solved'] < H[-1]['tight']:
            t += ' ' + T('Das hilft bei %d davon.') % H[-1]['solved']
        big = s.too_big(H[-1]['scale'])
        if big:
            t += ' ' + T('Bei %d %% ist „%s“ größer als die Druckplatte.') % (round(100 * H[-1]['scale']), big[0])
        self.l_grow.configure(text=t)
        for w in self.f_grow_b.winfo_children():
            w.destroy()
        self.b_grow = {}
        for h in H:
            dim = ' × '.join(fmt(v, 0) for v in h['size'])
            text = T('1 mm Wand: %d %% (%s mm)' if h['wall'] < 2 else 'Sicher, 2 mm Wand: %d %% (%s mm)') % (round(100 * h['scale']), dim)
            self.b_grow[h['wall']] = self._btn(self.f_grow_b, text, lambda z=h['scale']: self.set_scale(z),
                                               'Vergrößert die ganze Figur auf den vorgeschlagenen Wert. Strg+Z nimmt es zurück.', side='left', main=h is H[-1])
        self.b_keep = self._btn(self.f_grow_b, 'So lassen', self.no_grow, 'Die Figur bleibt, wie sie ist.', side='left')
        self._grow_fit()
        self.f_grow.place(relx=0.5, rely=1.0, y=-12, anchor='s')
        self.f_grow.lift()

    def no_grow(self):
        self._no_grow = [h['scale'] for h in self.s.grow_hint()]
        self._size_refresh()

    def set_scale(self, z):
        if self.closed or self.s is None or self._busy or abs(z - self.s.scale) < 1e-9:
            return
        try:
            self._wait(lambda: self.s.resize(z))
        except (SepError, ValueError) as ex:
            self.say(str(ex))
            self._size_refresh()
            return
        self.after_change()
        self.view.fit()
        self.say(T('Die ganze Figur ist jetzt %s mm groß.') % ' × '.join(fmt(v, 1) for v in self.s.size()))

    def _scale_typed(self, _e=None):
        z = num(self.v_scale.get())
        if self.closed or self.s is None:
            return
        if z is None:
            self.v_scale.set(fmt(100 * self.s.scale, 2))
        elif abs(z / 100 - self.s.scale) > 1e-6:
            self.set_scale(z / 100)
