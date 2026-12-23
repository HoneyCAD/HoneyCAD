# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Schriftauswahl-Fenster: alle installierten Schriften untereinander, jede mit dem Text des Objekts in ihrer eigenen Schrift
als Vorschau. Klick auf eine Zeile waehlt die Schrift. Die Vorschauen werden nur fuer die sichtbaren Zeilen berechnet
(schnell auch bei hunderten Schriften); oben ein Suchfeld."""
import tkinter as tk
from tkinter import ttk

from . import textgen
from .i18n import T

ROW = 66                                         # Zeilenhoehe und Schriftgroesse der Vorschau bei 144 dpi/UI-Groesse 100 %
PREVIEW_PX = 30


class FontPicker:
    def __init__(self, app, text, current, on_pick):
        from . import ui as U
        self.U = U
        self.app = app
        self.text = (text or 'Honey').strip() or 'Honey'
        self.current = current
        self.on_pick = on_pick
        self.all = textgen.font_names()
        self.names = list(self.all)
        self.hover = None
        self.imgs = {}
        self.win = win = tk.Toplevel(app)
        win.title(T('Schriftauswahl'))
        win.configure(bg=U.PANEL)
        win.transient(app)
        self.k = U.ui_factor(app)                                # Zeilen und Vorschau wachsen mit DPI und UI-Groesse (0.171.0)
        self.row = int(round(ROW * self.k))
        win.geometry('%dx%d+%d+%d' % (U.px(app, 640), min(U.px(app, 640), app.winfo_screenheight() - 120), app.winfo_rootx() + 80,
                                      app.winfo_rooty() + 40))
        top = tk.Frame(win, bg=U.PANEL)
        top.pack(fill='x', padx=10, pady=(10, 4))
        tk.Label(top, text=T('Suchen:'), bg=U.PANEL, fg=U.MUTED, font=U.FONT).pack(side='left')
        self.q = tk.StringVar()
        e = tk.Entry(top, textvariable=self.q, bg=U.PANEL2, fg=U.FG, insertbackground=U.FG, relief='flat',
                     highlightthickness=1, highlightbackground=U.LINE, highlightcolor=U.HONEY, font=U.FONT)
        e.pack(side='left', fill='x', expand=True, padx=(6, 8))
        self.count = tk.Label(top, text='', bg=U.PANEL, fg=U.MUTED, font=U.FONT)
        self.count.pack(side='right')
        self.q.trace_add('write', lambda *a: self._filter())
        body = tk.Frame(win, bg=U.PANEL)
        body.pack(fill='both', expand=True, padx=10, pady=(0, 6))
        self.cv = tk.Canvas(body, bg=U.PANEL2, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(body, orient='vertical', command=self._yview)
        self.sb = sb
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')
        tk.Label(win, text=T('Klick auf eine Schriftart wählt sie aus (Esc = abbrechen)'), bg=U.PANEL, fg=U.MUTED,
                 font=U.FONT, anchor='w').pack(fill='x', padx=12, pady=(0, 8))
        self.cv.bind('<Configure>', lambda ev: self._draw())
        self.cv.bind('<MouseWheel>', self._wheel)
        self.cv.bind('<Motion>', self._motion)
        self.cv.bind('<Leave>', lambda ev: self._set_hover(None))
        self.cv.bind('<Button-1>', self._click)
        win.bind('<Escape>', lambda ev: self.close())
        win.bind('<Up>', lambda ev: self.cv.yview_scroll(-1, 'units'))
        win.bind('<Down>', lambda ev: self.cv.yview_scroll(1, 'units'))
        win.protocol('WM_DELETE_WINDOW', self.close)
        self._layout()
        self._scroll_to_current()
        e.focus_set()

    # ------------------------------------------------------------------ Liste
    def _filter(self):
        s = self.q.get().strip().lower()
        self.names = [n for n in self.all if s in n.lower()] if s else list(self.all)
        self._layout()
        self.cv.yview_moveto(0)
        self._draw()

    def _layout(self):
        self.cv.configure(scrollregion=(0, 0, 1, max(1, len(self.names) * self.row)))
        self.count.configure(text=T('%d Schriften') % len(self.names))
        self._draw()

    def _scroll_to_current(self):
        try:
            i = self.names.index(self.current)
        except ValueError:
            return
        tot = max(1, len(self.names) * self.row)
        self.cv.yview_moveto(max(0.0, (i * self.row - 2 * self.row) / tot))
        self._draw()

    def _yview(self, *a):
        self.cv.yview(*a)
        self._draw()

    def _wheel(self, e):
        self.cv.yview_scroll(-3 if e.delta > 0 else 3, 'units')
        self._draw()

    def _preview(self, name):
        img = self.imgs.get(name)
        if img is not None:
            return img
        from PIL import Image, ImageDraw, ImageFont, ImageTk
        U = self.U
        try:
            f = textgen._load_font(name, int(round(PREVIEW_PX * self.k)))
            txt = self.text[:40]
            l, t, r, b = f.getbbox(txt)
            w, h = max(8, min(int(560 * self.k), int(r - l) + 6)), max(8, min(self.row - int(22 * self.k), int(b - t) + 6))
            im = Image.new('RGB', (w, h), self._rgb(U.PANEL2))
            ImageDraw.Draw(im).text((3 - l, 3 - t), txt, fill=self._rgb(U.FG), font=f)
            ph = ImageTk.PhotoImage(im)
        except Exception:  # noqa
            ph = None
        if len(self.imgs) > 400:
            self.imgs.clear()
        self.imgs[name] = ph
        return ph

    @staticmethod
    def _rgb(c):
        return (int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16))

    def _draw(self):
        U = self.U
        cv = self.cv
        cv.delete('row')
        n = len(self.names)
        if not n:
            cv.create_text(20, 20, anchor='nw', text=T('Keine Schrift gefunden'), fill=U.MUTED, font=U.FONT, tags='row')
            return
        y0 = cv.canvasy(0)
        h = cv.winfo_height()
        first = max(0, int(y0 // self.row) - 1)
        last = min(n - 1, int((y0 + h) // self.row) + 1)
        w = max(100, cv.winfo_width())
        for i in range(first, last + 1):
            name = self.names[i]
            y = i * self.row
            cur = name == self.current
            bg = U.HONEY if cur else (U.PANEL3 if i == self.hover else U.PANEL2)
            cv.create_rectangle(0, y, w, y + self.row - 2, fill=bg, outline='', tags='row')
            cv.create_text(10, y + int(5 * self.k), anchor='nw', text=name, fill='#1b1d23' if cur else U.MUTED,
                           font=('Segoe UI', 8), tags='row')
            ph = self._preview(name)
            if ph is not None:
                cv.create_image(10, y + int(22 * self.k), anchor='nw', image=ph, tags='row')
            else:
                cv.create_text(10, y + int(26 * self.k), anchor='nw', text=self.text[:40], fill=U.MUTED, font=U.FONT, tags='row')

    # ------------------------------------------------------------------ Maus
    def _index_at(self, y):
        i = int(self.cv.canvasy(y) // self.row)
        return i if 0 <= i < len(self.names) else None

    def _set_hover(self, i):
        if i != self.hover:
            self.hover = i
            self._draw()

    def _motion(self, e):
        self._set_hover(self._index_at(e.y))

    def _click(self, e):
        i = self._index_at(e.y)
        if i is not None:
            self.pick(self.names[i])

    def pick(self, name):
        self.close()
        self.on_pick(name)

    def close(self):
        try:
            self.win.destroy()
        except Exception:  # noqa
            pass
