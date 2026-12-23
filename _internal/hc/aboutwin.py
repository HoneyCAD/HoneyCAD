# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fenster "Über HoneyCAD" (seit 0.174.2 ein eigenes Fenster statt der Windows-Meldung, damit die Links anklickbar sind): Version,
Copyright, keine Gewährleistung, Lizenz (GPL 3 § 5 d), darunter Issues und Projektseite. Ein Klick öffnet den Browser."""
import tkinter as tk
import webbrowser

from .i18n import T
from .version import ISSUES_URL, PROJECT_URL

BREITE = 480


class AboutWin:
    def __init__(self, app, text):
        from . import ui as U
        self.app = app
        w = self.win = tk.Toplevel(app)
        w.title(T('Über HoneyCAD'))
        w.configure(bg=U.PANEL)
        w.transient(app)
        w.resizable(False, False)
        w.protocol('WM_DELETE_WINDOW', self.close)
        w.bind('<Escape>', lambda _e: self.close())
        w.bind('<Return>', lambda _e: self.close())
        wrap = int(BREITE * U.ui_factor(app))
        body = tk.Frame(w, bg=U.PANEL)
        body.pack(fill='both', expand=True, padx=18, pady=(16, 4))
        kopf, _, rest = text.partition('\n')
        self.head = tk.Label(body, text=kopf, bg=U.PANEL, fg=U.FG, font=('Segoe UI', 13, 'bold'), justify='left')
        self.head.pack(anchor='w')
        self.text = tk.Label(body, text=rest, bg=U.PANEL, fg=U.FG, font=('Segoe UI', 10), justify='left', wraplength=wrap)
        self.text.pack(anchor='w', pady=(2, 0))
        self.links = {}
        for key, titel, url in (('issues', T('Fragen, Fehler, Ideen:'), ISSUES_URL), ('page', T('Projektseite:'), PROJECT_URL)):
            tk.Label(body, text=titel, bg=U.PANEL, fg=U.MUTED, font=('Segoe UI', 10), justify='left').pack(anchor='w', pady=(10, 0))
            li = self.links[key] = tk.Label(body, text=url, bg=U.PANEL, fg=U.ACCTXT, font=('Segoe UI', 10, 'underline'), cursor='hand2')
            li.pack(anchor='w')
            li.bind('<Button-1>', lambda _e, u=url: webbrowser.open(u))
        foot = tk.Frame(w, bg=U.PANEL)
        foot.pack(side='bottom', fill='x', padx=18, pady=(8, 14))
        self.ok = U.Btn(foot, 'OK', self.close, '', app, bg=U.HONEY, fg='#1b1d23', font=('Segoe UI', 10, 'bold'), padx=20, pady=6)
        self.ok.pack(side='right')
        U.place_on_screen(w, app, 120, 90)
        w.focus_set()

    def close(self):
        self.win.destroy()
        self.app._about_win = None
