# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Add-On Manager" (Optionen > Add-On Manager, seit 0.128.0): jeder Ordner in AddOn/ mit Name, Version, Autor,
Beschreibung, Ort im Programm, Berechtigungen und Zustand. Haken = aktiv (sofort und nach dem Neustart). Seit 0.152.0 zeigt jede
Zeile nur Name, Version und Zustand; das runde "i" rechts klappt Beschreibung, Autor, Ort und Rechte auf. Knoepfe: Ordner
oeffnen, Neu einlesen (auch: aktive Add-ons nach Aenderungen am Code neu laden), Anleitung. Laden und Schnittstelle:
hc/addons.py."""
import os
import tkinter as tk

from . import i18n

OK_COL, ERR_COL, WARN_COL = '#4caf50', '#e05a4f', '#e0a030'
AERO_COL = {OK_COL: '#237a43', WARN_COL: '#9a5b00'}         # Frutiger Aero (0.140.0): auf dem hellen Blau lesbar (Kontrast > 4,5)


def _col(c):
    """Statusfarbe fuer das aktuelle Design (nur Aero weicht ab)."""
    from . import aero
    return AERO_COL.get(c, c) if aero.ACTIVE else c


class InfoBtn(tk.Canvas):
    """Kleiner runder Knopf mit einem "i": offen = ausgefuellt"""

    def __init__(self, parent, cmd, app, bg):
        from tkinter import font as tkfont
        from . import ui as U
        self.U, self.cmd, self.app, self.on, self.hot = U, cmd, app, False, False
        s = self.s = max(20, int(tkfont.Font(root=app, font=U.FONT).metrics('linespace') * 1.3))
        super().__init__(parent, width=s, height=s, bg=bg, highlightthickness=0, cursor='hand2')
        self.bind('<Button-1>', lambda _e: self.invoke())
        self.bind('<Enter>', lambda _e: self._hot(True))
        self.bind('<Leave>', lambda _e: self._hot(False))
        self.draw()

    def invoke(self):
        self.cmd()

    def _hot(self, on):
        self.hot = on
        self.draw()
        if on:
            self.app.hint('Beschreibung schließen' if self.on else 'Beschreibung zeigen: was das Add-on macht, wo es zu finden ist')

    def set(self, on):
        self.on = bool(on)
        self.draw()

    def draw(self):
        from PIL import Image, ImageDraw, ImageTk
        U, s = self.U, self.s
        q = 4 * s
        im = Image.new('RGBA', (q, q), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        col = U.ACCTXT
        fill = U.HONEY if self.on else (U.PANEL3 if self.hot else None)
        d.ellipse((6, 6, q - 7, q - 7), outline=col, width=max(5, q // 16), fill=fill)
        ink = '#1b1b1b' if self.on else col
        w = q * 0.055
        d.ellipse((q / 2 - w * 1.35, q * 0.27 - w * 1.35, q / 2 + w * 1.35, q * 0.27 + w * 1.35), fill=ink)
        d.rounded_rectangle((q / 2 - w, q * 0.42, q / 2 + w, q * 0.74), radius=w, fill=ink)
        self._im = ImageTk.PhotoImage(im.resize((s, s), Image.LANCZOS), master=self)
        self.delete('all')
        self.create_image(0, 0, anchor='nw', image=self._im)


class AddonWin:
    def __init__(self, app):
        from . import ui as U
        self.app, self.U = app, U
        self.open = set()                                       # Add-ons mit aufgeklappter Beschreibung
        self.info_btn, self.details = {}, {}
        self.man = app._addons
        w = tk.Toplevel(app)
        self.win = w
        w.title('Add-On Manager')
        w.configure(bg=U.PANEL)
        w.transient(app)
        w.minsize(600, 420)
        w.protocol('WM_DELETE_WINDOW', self.close)
        top = tk.Frame(w, bg=U.PANEL)
        top.pack(fill='x', padx=14, pady=(12, 4))
        tk.Label(top, text='Add-ons erweitern HoneyCAD um eigene Funktionen. Jeder Ordner im Ordner „AddOn“ ist ein Add-on. '
                           'Haken = aktiv – gilt sofort und auch nach dem Neustart.',
                 bg=U.PANEL, fg=U.FG, font=U.FONT, justify='left', wraplength=U.px(self.app, 640)).pack(anchor='w')
        tk.Label(top, text=self.man.base, bg=U.PANEL, fg=U.MUTED, font=U.FONT, justify='left', wraplength=U.px(self.app, 640)
                 ).pack(anchor='w', pady=(2, 0))
        self.l_warn = tk.Label(top, text='Achtung: Add-ons sind Python-Programme und laufen mit allen Rechten von HoneyCAD. Aktiviere '
                                         'nur Add-ons aus Quellen, denen du vertraust.',
                               bg=U.PANEL, fg=_col(WARN_COL), font=U.FONT, justify='left', wraplength=U.px(self.app, 640))
        self.l_warn.pack(anchor='w', pady=(6, 0))
        mid = self.mid = tk.Frame(w, bg=U.PANEL)
        mid.pack(fill='both', expand=True, padx=14, pady=8)
        self.cv = tk.Canvas(mid, bg=U.PANEL, highlightthickness=0, width=640, height=330)
        from .hollowmode import aero_sb, theme_follow
        sb = aero_sb(mid, [(self.cv, 'y')], orient='vertical', command=self.cv.yview)   # Aero: ttk (hell), sonst wie bisher
        self.cv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        self.inner = tk.Frame(self.cv, bg=U.PANEL)
        self.cv.create_window(0, 0, window=self.inner, anchor='nw', tags='inner')
        self.inner.bind('<Configure>', self._region)
        self.cv.bind('<Configure>', self._cv_conf)
        # Mausrad nur in DIESEM Fenster (seit 0.129.0): bind_all/unbind_all ersetzte und loeschte die Belegung des
        # Hauptfensters - danach ging dort das Zoomen nicht mehr
        w.bind('<MouseWheel>', self._wheel)
        bot = tk.Frame(w, bg=U.PANEL)
        bot.pack(fill='x', padx=14, pady=(0, 12))
        self.b_folder = U.Btn(bot, 'Ordner öffnen', self.open_folder, 'Den Ordner „AddOn“ im Explorer öffnen', app)
        self.b_folder.pack(side='left')
        self.b_rescan = U.Btn(bot, 'Neu einlesen', self.refresh,
                              'Ordner neu durchsuchen und aktive Add-ons neu laden (nach Änderungen am Code)', app)
        self.b_rescan.pack(side='left', padx=6)
        self.b_tut = U.Btn(bot, 'Anleitung', self.open_tut, 'Wie man ein eigenes Add-on schreibt (Text-Datei im Ordner „AddOn“)',
                           app)
        self.b_tut.pack(side='left')
        U.Btn(bot, 'Schließen', self.close, '', app).pack(side='right')
        self.rows = {}
        self.build_list()
        theme_follow(app, top, self._theme)                     # Designwechsel bei offenem Fenster (fenster-0)

    def _theme(self):
        """Nach einem Designwechsel (ui.App.theme_hook): Warnzeile und Zustaende in den Farben des neuen Designs (Aero weicht ab,
        apply_theme erreicht diese festen Farben nicht), Bildlaufleiste passend zum Design."""
        from .hollowmode import aero_sb_follow
        self.l_warn.configure(fg=_col(WARN_COL))
        for key in list(self.rows):
            self.update_status(key)
            self.info_btn[key].configure(bg=self.U.PANEL2)
            self.info_btn[key].draw()
        aero_sb_follow(self.mid)

    def _fits(self):
        return self.inner.winfo_reqheight() <= self.cv.winfo_height()

    def _region(self, _e=None):
        """Rollbereich mindestens so hoch wie das Fenster: Ist er kleiner, verschiebt Tk den Inhalt beim Rollen innerhalb
        des Fensters (die Liste wanderte zur Mitte)."""
        self.cv.configure(scrollregion=(0, 0, max(1, self.cv.winfo_width()),
                                        max(self.inner.winfo_reqheight(), self.cv.winfo_height())))
        if self._fits():
            self.cv.yview_moveto(0)

    def _cv_conf(self, e):
        self.cv.itemconfigure('inner', width=e.width)
        self._region()

    def _wheel(self, e):
        if not self._fits():                                    # nur rollen, wenn die Liste hoeher ist als das Fenster
            from . import aero
            aero.scroll_units(self.cv, -1 if e.delta > 0 else 1)
        return 'break'                                          # das Hauptfenster bekommt dieses Mausrad nicht

    # ------------------------------------------------------------ Liste
    def build_list(self):
        U = self.U
        for c in self.inner.winfo_children():
            c.destroy()
        self.rows, self.info_btn, self.details = {}, {}, {}
        infos = self.man.rescan()
        if not infos:
            tk.Label(self.inner, text='Noch keine Add-ons. Lege im Ordner „AddOn“ einen Ordner mit addon.toml und __init__.py an '
                                      '(siehe Anleitung).',
                     bg=U.PANEL, fg=U.MUTED, font=U.FONT, justify='left', wraplength=U.px(self.app, 600)).pack(anchor='w', pady=8)
            return
        lang = i18n.LANG
        for info in infos:
            row = tk.Frame(self.inner, bg=U.PANEL2, padx=10, pady=8)
            row.pack(fill='x', pady=3)
            var = tk.BooleanVar(value=self.man.is_on(info.key))
            head = info.name + (('   ' + info.version) if info.version else '')
            top = tk.Frame(row, bg=U.PANEL2)
            top.pack(fill='x')
            cb = tk.Checkbutton(top, text=head, variable=var, command=lambda k=info.key: self.toggle(k),
                                bg=U.PANEL2, fg=U.FG, selectcolor=U.PANEL, activebackground=U.PANEL2, activeforeground=U.FG,
                                font=U.FONT_B, anchor='w')
            cb.pack(side='left')
            ib = InfoBtn(top, lambda k=info.key: self.toggle_info(k), self.app, U.PANEL2)
            ib.pack(side='right')
            st = tk.Label(top, text='', bg=U.PANEL2, fg=U.MUTED, font=U.FONT, anchor='e')
            st.pack(side='right', padx=(6, 10))
            er = tk.Label(row, text='', bg=U.PANEL2, fg=_col(ERR_COL), font=U.FONT, justify='left', wraplength=U.px(self.app, 580))
            det = tk.Frame(row, bg=U.PANEL2)
            lines = []
            if info.author:
                lines.append(i18n.T('von %s') % info.author)
            desc = info.text('description', lang)
            if desc:
                lines.append(desc)
            loc = info.text('location', lang)
            if loc:
                lines.append(i18n.T('Ort im Programm: %s') % loc)
            perms = info.permissions(lang)
            if perms:
                lines.append(i18n.T('Darf: %s') % '; '.join('%s (%s)' % (k, v) for k, v in perms.items()))
            if info.requires:
                lines.append(i18n.T('Braucht: %s (geht von selbst mit an)') % ', '.join(self.man.infos[k].name if k in self.man.infos else k
                                                                                      for k in info.requires))
            if info.key != info.name:
                lines.append(i18n.T('Ordner: %s') % info.key)
            for ln in lines:
                tk.Label(det, text=ln, bg=U.PANEL2, fg=U.FG, font=U.FONT, justify='left', wraplength=U.px(self.app, 580)
                         ).pack(anchor='w', padx=(24, 0), pady=(2, 0))
            self.rows[info.key] = (var, cb, st, er)
            self.info_btn[info.key], self.details[info.key] = ib, det
            self.update_status(info.key)
            if info.key in self.open:
                self.toggle_info(info.key, True)

    def toggle_info(self, key, on=None):
        """Beschreibung eines Add-ons auf- oder zuklappen (das runde "i")"""
        on = (key not in self.open) if on is None else bool(on)
        (self.open.add if on else self.open.discard)(key)
        det = self.details[key]
        if on:
            det.pack(fill='x', pady=(4, 0))
        else:
            det.pack_forget()
        self.info_btn[key].set(on)
        self.win.update_idletasks()
        self._region()
        if on:                                                  # aufgeklappte Zeile ganz ins Bild holen
            row = det.master
            y0, y1 = row.winfo_y(), row.winfo_y() + row.winfo_reqheight()
            h, tot = self.cv.winfo_height(), max(1, self.inner.winfo_reqheight())
            a = self.cv.canvasy(0)
            if y1 > a + h and tot > h:
                self.cv.yview_moveto(min(y0, y1 - h + 6) / tot)

    def update_status(self, key):
        U = self.U
        r = self.rows.get(key)
        if r is None:
            return
        var, cb, st, er = r
        info = self.man.infos.get(key)
        err = self.man.errors.get(key)
        on = self.man.is_on(key)
        var.set(on)
        if on:
            txt, col = i18n.T('aktiv'), OK_COL
        elif err:
            txt, col = i18n.T('Fehler: %s') % err, ERR_COL
        elif info is not None and not info.usable:
            txt, col = i18n.T('nicht ladbar: %s') % i18n.T(info.problem), ERR_COL
        else:
            txt, col = i18n.T('aus'), U.MUTED
        if col == ERR_COL:                                      # Fehler bleiben auch zugeklappt sichtbar, in voller Laenge darunter
            st.configure(text=i18n.T('Fehler'), fg=_col(col))
            er.configure(text=txt, fg=_col(col))
            er.pack(anchor='w', padx=(24, 0), pady=(2, 0), after=cb.master)
        else:
            st.configure(text=txt, fg=_col(col))
            er.pack_forget()

    # ------------------------------------------------------------ Aktionen
    def toggle(self, key):
        var = self.rows[key][0]
        if var.get():
            self.man.enable(key)
            hint = 'Add-on „%s“ aktiviert' if self.man.is_on(key) else 'Add-on „%s“ konnte nicht geladen werden'
        else:
            self.man.disable(key)
            hint = 'Add-on „%s“ deaktiviert'
        for k in [key] + self.man.also:
            self.update_status(k)
        info = self.man.infos.get(key)
        txt = i18n.T(hint) % (info.name if info else key)
        if self.man.also:                                       # Add-ons, die zusammengehoeren (seit 0.193.0)
            txt += ' · ' + i18n.T('dazu: %s') % ', '.join(self.man.infos[k].name for k in self.man.also if k in self.man.infos)
        self.app.hint(txt)

    def refresh(self):
        for key in list(self.man.loaded):
            self.man.reload(key)
        self.build_list()
        self.app.hint(i18n.T('Add-ons neu eingelesen: %d') % len(self.man.infos))

    def open_folder(self):
        os.makedirs(self.man.base, exist_ok=True)
        self._open(self.man.base)

    def open_tut(self):
        nm = '00_TUT_GER.txt' if i18n.LANG == 'de' else '00_TUT_ENG.txt'
        p = os.path.join(self.man.base, nm)
        if os.path.isfile(p):
            self._open(p)
        else:
            self.app.hint(i18n.T('Anleitung fehlt: %s') % p)

    @staticmethod
    def _open(path):
        try:
            os.startfile(path)                      # Windows: Explorer / Editor
        except Exception:   # noqa - andere Systeme
            import webbrowser
            webbrowser.open('file:///' + path.replace('\\', '/'))

    def close(self):
        self.app._addon_win = None
        self.win.destroy()
