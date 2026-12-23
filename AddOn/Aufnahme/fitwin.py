# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - Fenster "Passendes Fenster aufnehmen" (seit Add-on 0.4.0): Format mit Symbol, Videogroesse, Vorschau, Starten.

Die Vorschau zeigt das HoneyCAD-Fenster verkleinert und darin den Ausschnitt; er folgt dort schon der Maus, damit man sieht,
was bei der Aufnahme passiert."""
import tkinter as tk

from . import follow

SYM = 46                   # Kantenlaenge eines Format-Symbols (bei 100 %)
KIND = {'16:9': 'screen', '21:9': 'screen', '4:3': 'screen', '9:16': 'phone'}      # sonst: Bild mit Berg und Sonne


def symbol(key, n, line, fill, bg):
    """Symbol eines Formats als PIL-Bild n x n: Rechteck im richtigen Seitenverhaeltnis - Bildschirm, Handy oder Bild"""
    from PIL import Image, ImageDraw
    q = 4
    N = n * q
    im = Image.new('RGB', (N, N), bg)
    d = ImageDraw.Draw(im)
    a, b = (int(v) for v in key.split(':'))
    kind = KIND.get(key, 'picture')
    t = max(q, round(N * 0.045))
    top = N * 0.80 if kind == 'screen' else N * 0.94                       # unter dem Bildschirm bleibt Platz fuer den Fuss
    s = min(N * 0.96 / a, top / b)
    w, h = a * s, b * s
    x0, y0 = (N - w) / 2, (N * 0.86 - h) / 2 if kind == 'screen' else (N - h) / 2
    x1, y1 = x0 + w, y0 + h
    r = N * (0.09 if kind == 'phone' else 0.05)
    if kind == 'screen':
        cx, fy = N / 2, min(N * 0.985, y1 + N * 0.13)
        d.rectangle((cx - t, y1 - t, cx + t, fy), fill=line)
        d.rounded_rectangle((cx - N * 0.17, fy - t, cx + N * 0.17, fy), t / 2, fill=line)
    d.rounded_rectangle((x0, y0, x1, y1), r, fill=fill, outline=line, width=t)
    if kind == 'phone':
        d.rounded_rectangle(((x0 + x1) / 2 - w * 0.14, y0 + t * 1.9, (x0 + x1) / 2 + w * 0.14, y0 + t * 2.8), t / 2, fill=line)
        d.rounded_rectangle(((x0 + x1) / 2 - w * 0.2, y1 - t * 2.6, (x0 + x1) / 2 + w * 0.2, y1 - t * 1.9), t / 2, fill=line)
    elif kind == 'picture':
        m = t * 1.6
        f = min(w, h)
        d.ellipse((x1 - m - f * 0.30, y0 + m + f * 0.04, x1 - m - f * 0.10, y0 + m + f * 0.24), fill=line)
        yb = y1 - t
        d.polygon([(x0 + t, yb), (x0 + w * 0.36, y1 - f * 0.46), (x0 + w * 0.60, y1 - f * 0.18), (x0 + w * 0.72, y1 - f * 0.32),
                   (x1 - t, yb)], fill=line)
    return im.resize((n, n), Image.LANCZOS)


class FitWindow(tk.Toplevel):
    """area() -> (b, h) des HoneyCAD-Fensters in echten Bildpunkten; start(fmt, (b, h), weich) startet; info() -> Text zu den
    uebrigen Einstellungen; settings() oeffnet sie"""

    def __init__(self, app, tr, colors, fmt, size, smooth, area, start, info, settings, on_close):
        super().__init__(app)
        from hc import ui
        self.app, self.tr, self.U, self.F = app, tr, ui, colors
        self._area, self._start, self._info, self._on_close = area, start, info, on_close
        self.fmt = fmt if fmt in follow.FORMATS else '16:9'
        sizes = follow.FORMATS[self.fmt][1]
        self.size = tuple(size) if tuple(size) in sizes else follow.FORMATS[self.fmt][2]
        self.smooth = tk.BooleanVar(self, value=bool(smooth))
        self.title(tr('Passendes Fenster aufnehmen'))
        self.transient(app)
        self.resizable(False, False)
        self.configure(bg=ui.PANEL)
        px = self.px = colors['px']
        self.pad = px(14)
        root = tk.Frame(self, bg=ui.PANEL)
        root.pack(fill='both', expand=True, padx=self.pad, pady=(px(10), self.pad))
        self.wrap = px(620)
        intro = self._text(root, tr('Das HoneyCAD-Fenster bleibt, wie es ist. Aufgenommen wird ein Ausschnitt um den Mauszeiger – er fährt mit der Maus '
                            'mit, höchstens bis an den Rand des Fensters.'), ui.MUTED)
        intro.pack(anchor='w')
        # ---- Formate
        self._head(root, tr('Format'))
        row = tk.Frame(root, bg=ui.PANEL)
        row.pack(fill='x')
        self.tiles, self._img = {}, {}
        for i, key in enumerate(follow.FORMATS):
            t = tk.Frame(row, bg=ui.PANEL2, highlightthickness=max(1, px(2)), cursor='hand2')
            t.grid(row=0, column=i, padx=(0 if i == 0 else px(6), 0), sticky='nsew')
            row.columnconfigure(i, weight=1, uniform='f')
            pic = tk.Label(t, bd=0)
            pic.pack(padx=px(9), pady=(px(8), px(3)))
            a = tk.Label(t, text=key, font=ui.FONT_B)
            a.pack()
            b = tk.Label(t, text=tr(follow.FORMATS[key][0]), font=ui.FONT)
            b.pack(padx=px(4), pady=(0, px(6)))
            for w in (t, pic, a, b):
                w.bind('<Button-1>', lambda e, k=key: self.set_format(k))
            pic.configure(image=self._pic(key, False))
            self.tiles[key] = (t, pic, a, b)
        row.update_idletasks()
        self.wrap = max(self.wrap, row.winfo_reqwidth())                  # Texte und Vorschau so breit wie die Formate
        intro.configure(wraplength=self.wrap)
        # ---- Videogroesse
        self._head(root, tr('Größe des Videos'))
        self.size_row = tk.Frame(root, bg=ui.PANEL)
        self.size_row.pack(fill='x')
        # ---- Vorschau
        self._head(root, tr('Vorschau (Maus hineinbewegen)'))
        self.cv = tk.Canvas(root, width=self.wrap, height=px(190), bg=ui.PANEL2, highlightthickness=1, highlightbackground=ui.LINE)
        self.cv.pack(fill='x')
        self.cv.bind('<Motion>', lambda e: self._draw((e.x, e.y)))
        self.cv.bind('<Leave>', lambda e: self._draw())
        self.note = self._text(root, '', ui.FG)
        self.note.pack(anchor='w', pady=(px(6), 0))
        self.chk = tk.Checkbutton(root, text=tr('Ausschnitt sanft mitfahren lassen (ruhigeres Bild)'), variable=self.smooth, bg=ui.PANEL,
                                  fg=ui.FG, selectcolor=ui.PANEL2, activebackground=ui.PANEL, activeforeground=ui.FG, font=ui.FONT,
                                  bd=0, highlightthickness=0, anchor='w')
        self.chk.pack(anchor='w', pady=(px(6), 0))
        # ---- uebrige Einstellungen und Knoepfe
        foot = tk.Frame(root, bg=ui.PANEL)
        foot.pack(fill='x', pady=(px(10), 0))
        self.start_btn = ui.Btn(foot, tr('Starten'), self.go, '', app, bg=ui.HONEY, fg='#1b1d23', font=ui.FONT_B, padx=px(16))
        self.start_btn.pack(side='right')
        ui.Btn(foot, tr('Abbrechen'), self.close, '', app).pack(side='right', padx=px(8))
        ui.Btn(foot, tr('Einstellungen …'), settings, '', app).pack(side='left')
        self.info = tk.Label(foot, bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT, anchor='w', justify='left')
        self.info.pack(side='left', padx=px(8))
        self.bind('<Return>', lambda e: self.go())
        self.bind('<Escape>', lambda e: self.close())
        self.bind('<FocusIn>', lambda e: self.refresh_info() if e.widget is self else None)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self._fix_heights()
        self.set_format(self.fmt, self.size)
        self.refresh_info()
        self.update_idletasks()
        x = app.winfo_rootx() + max(0, (app.winfo_width() - self.winfo_reqwidth()) // 2)
        y = app.winfo_rooty() + max(0, (app.winfo_height() - self.winfo_reqheight()) // 3)
        self.geometry('+%d+%d' % (x, y))
        self.focus_set()

    # ------------------------------------------------------------ Aufbau
    def _text(self, parent, text, fg):
        return tk.Label(parent, text=text, bg=self.U.PANEL, fg=fg, font=self.U.FONT, wraplength=self.wrap, justify='left', anchor='w')

    def _head(self, parent, text):
        tk.Label(parent, text=text, bg=self.U.PANEL, fg=self.U.ACCTXT, font=self.U.FONT_B).pack(anchor='w', pady=(self.px(12), self.px(4)))

    def _fix_heights(self):
        """Platz fuer den laengsten Hinweis freihalten: das Fenster springt beim Umschalten nicht"""
        self.note.configure(text=self._note_text((2560, 1440), (1000, 562)))
        self.update_idletasks()
        h = self.note.winfo_reqheight()
        self.note.configure(text='X')
        self.update_idletasks()
        self._lines = max(1, round(h / max(1, self.note.winfo_reqheight())))
        self.note.configure(height=self._lines, anchor='nw')

    def _note_text(self, out, cut):
        aw, ah = self._area()
        if cut == tuple(out):
            return self.tr('Aufgenommen wird ein Ausschnitt von %d × %d Bildpunkten aus deinem Fenster (%d × %d), in voller Schärfe.') % (
                cut + (aw, ah))
        return self.tr('Dein Fenster (%d × %d) ist dafür zu klein: aufgenommen wird der größte passende Ausschnitt (%d × %d) und auf %d × %d '
                       'vergrößert. Eine kleinere Videogröße wird schärfer.') % ((aw, ah) + cut + tuple(out))

    # ------------------------------------------------------------ Auswahl
    def _pic(self, k, on):
        if (k, on) not in self._img:
            from PIL import ImageTk
            U = self.U
            self._img[k, on] = ImageTk.PhotoImage(symbol(k, self.px(SYM), U.ACCTXT if on else U.MUTED, U.PANEL if on else U.PANEL3,
                                                         U.SEL if on else U.PANEL2), master=self)
        return self._img[k, on]

    def set_format(self, key, size=None):
        U = self.U
        self.fmt = key
        self.size = tuple(size or follow.FORMATS[key][2])
        for k, (t, pic, a, b) in self.tiles.items():
            on = k == key
            bg = U.SEL if on else U.PANEL2
            t.configure(bg=bg, highlightbackground=U.HONEY if on else U.LINE, highlightcolor=U.HONEY if on else U.LINE)
            pic.configure(image=self._pic(k, on), bg=bg)
            a.configure(bg=bg, fg=U.FG)
            b.configure(bg=bg, fg=U.FG if on else U.MUTED)
        for w in self.size_row.winfo_children():
            w.destroy()
        self.size_btns = {}
        for s in follow.FORMATS[key][1]:
            b = U.Btn(self.size_row, '%d × %d' % s, lambda s=s: self.set_size(s), '', self.app)
            b.pack(side='left', padx=(0, self.px(6)))
            self.size_btns[s] = b
        self.set_size(self.size)

    def set_size(self, s):
        U = self.U
        self.size = tuple(s)
        for k, b in self.size_btns.items():
            on = k == self.size
            b._bg = U.HONEY if on else U.PANEL2
            b.configure(bg=b._bg, fg='#1b1d23' if on else U.FG)
        self._draw()

    def refresh_info(self):
        self.info.configure(text=self._info())
        self._draw()

    def _draw(self, mouse=None):
        """Vorschau: HoneyCAD-Fenster verkleinert, darin der Ausschnitt um die Maus"""
        U, cv, px = self.U, self.cv, self.px
        aw, ah = self._area()
        cut = follow.crop(self.size, (aw, ah))
        self.note.configure(text=self._note_text(self.size, cut))
        W = max(cv.winfo_width(), cv.winfo_reqwidth())
        H = max(cv.winfo_height(), cv.winfo_reqheight())
        m = px(10)
        f = min((W - 2 * m) / aw, (H - 2 * m) / ah)
        w, h = aw * f, ah * f
        x0, y0 = (W - w) / 2, (H - h) / 2
        cv.delete('all')
        cv.create_rectangle(x0, y0, x0 + w, y0 + h, fill=U.BG, outline=U.LINE)
        bar, side = h * 0.055, w * 0.13                                      # Leiste oben, Felder links und rechts
        cv.create_rectangle(x0, y0, x0 + w, y0 + bar, fill=U.PANEL3, outline='')
        cv.create_rectangle(x0, y0 + bar, x0 + side, y0 + h, fill=U.PANEL, outline='')
        cv.create_rectangle(x0 + w - side, y0 + bar, x0 + w, y0 + h, fill=U.PANEL, outline='')
        ga, gb = h * 0.42, h * 0.19                                          # Bodenraster in der Mitte (schraeg von oben)
        at = lambda p, q: (x0 + w / 2 + (p - q) * ga, y0 + h * 0.60 + (p + q) * gb)      # noqa: E731
        for i in range(-3, 4):
            cv.create_line(*at(i / 3.0, -1), *at(i / 3.0, 1), fill=U.LINE)
            cv.create_line(*at(-1, i / 3.0), *at(1, i / 3.0), fill=U.LINE)
        if mouse is None:
            mouse = (x0 + w * 0.5, y0 + h * 0.52)
        mx, my = min(max(mouse[0], x0), x0 + w), min(max(mouse[1], y0), y0 + h)
        cw, ch = cut[0] * f, cut[1] * f
        cx = min(max(mx - cw / 2, x0), x0 + w - cw)
        cy = min(max(my - ch / 2, y0), y0 + h - ch)
        t = max(2, px(2))
        self.box = cv.create_rectangle(cx, cy, cx + cw, cy + ch, outline=U.HONEY, width=t)
        k = min(cw, ch) * 0.16
        for ax, ay, sx, sy in ((cx, cy, 1, 1), (cx + cw, cy, -1, 1), (cx, cy + ch, 1, -1), (cx + cw, cy + ch, -1, -1)):
            cv.create_line(ax + sx * k, ay, ax, ay, ax, ay + sy * k, fill=U.HONEY, width=2 * t)
        z = px(13) / 16.0                                                    # Mauszeiger
        pts = [(0, 0), (0, 15), (3.6, 11.6), (6.2, 17.4), (8.6, 16.3), (6.1, 10.7), (11, 10.7)]
        cv.create_polygon([c for p in pts for c in (mx + p[0] * z, my + p[1] * z)], fill='#ffffff', outline='#202020')

    # ------------------------------------------------------------ Knoepfe
    def go(self):
        fmt, size, smooth = self.fmt, self.size, bool(self.smooth.get())
        self.close()
        self._start(fmt, size, smooth)

    def close(self):
        self._on_close()
        self.destroy()
