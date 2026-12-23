# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - Werkzeugknoepfe im Design Frutiger Aero (0.1.2): Glasknopf mit dem Symbol des Nutzers oben und dem Text darunter. Symbole:
assets/styles/frutiger_aero/colorierer/*.png (aus werkzeuge_alle.png freigestellt). Hell und Dunkel behalten die gezeichneten Symbole
(icons.py) neben dem Text."""
import os
import tkinter as tk

FILES = dict(brush='pinsel', fill='fuellen', same='gleiche_farbe', lasso='lasso', band='hoehe', erase='radierer', pick='pipette')
ICON = 46                    # Kantenlaenge des Symbols bei normaler Schriftgroesse
GAP, EDGE = 3, 6             # Abstand Symbol-Text, Rand oben und unten


def available():
    """Aero aktiv und alle Symbole da? Sonst bleibt es bei Knoepfen nur mit Text"""
    try:
        from hc import aero
        return bool(aero.ACTIVE) and all(os.path.isfile(aero.path('colorierer/%s.png' % f)) for f in FILES.values())
    except ImportError:
        return False


def cell_width(root, font, texts, k):
    """Breite eines Knopfs: Platz fuer den laengsten Text und fuer das Symbol"""
    from tkinter import font as tkfont
    f = tkfont.Font(root=root, font=font)
    return int(max(max(f.measure(t) for t in texts) + 12 * k, (ICON + 14) * k))


class GlassTool(tk.Canvas):
    def __init__(self, parent, U, key, text, cmd, k, width):
        from tkinter import font as tkfont
        self.U, self.key, self.text, self.cmd = U, key, text, cmd
        self.on = self.hot = False
        self.ic = int(ICON * k)
        self.lh = tkfont.Font(root=parent, font=U.FONT).metrics('linespace')
        self.pad = int(EDGE * k)
        h = self.pad * 2 + self.ic + int(GAP * k) + self.lh
        super().__init__(parent, width=width, height=h, bg=U.PANEL, highlightthickness=0, bd=0, cursor='hand2')
        self._size = None
        self.bind('<Configure>', self._cfg)
        self.bind('<Enter>', lambda _e: self._hover(True))
        self.bind('<Leave>', lambda _e: self._hover(False))
        self.bind('<Button-1>', lambda _e: self.cmd())

    def set(self, on):
        if bool(on) != self.on:
            self.on = bool(on)
            self.draw()

    def _hover(self, on):
        self.hot = on
        self.draw()

    def _cfg(self, e):
        if (e.width, e.height) != self._size:
            self._size = (e.width, e.height)
            self.draw()

    def draw(self):
        from hc import aero
        if self._size is None or not aero.ACTIVE:
            return
        w, h = self._size
        st = 'honey' if self.on else 'normal'
        if self.hot:
            st = aero.HOT[st]
        back = aero.hx(self.U.PANEL)
        self._ph = aero.photo(self, ('colorierer', self.key, w, h, self.ic, st, back), lambda: self._image(w, h, st, back))
        self.delete('all')
        self.create_image(0, 0, anchor='nw', image=self._ph)
        self.create_text(w // 2, h - self.pad - self.lh // 2, text=self.text, font=self.U.FONT_B if self.on else self.U.FONT,
                         fill='#1b1b1b' if self.on else self.U.FG)

    def _image(self, w, h, st, back):
        from PIL import Image
        from hc import aero
        im = aero.button_img(w, h, st, back, r=min(w, h) * 0.13).convert('RGBA')
        src = aero.source('colorierer/' + FILES[self.key] + '.png', box=256)
        s = self.ic
        ic = src.copy()
        ic.thumbnail((s, s), Image.LANCZOS)
        sq = Image.new('RGBA', (s, s), (0, 0, 0, 0))
        sq.alpha_composite(ic, ((s - ic.width) // 2, (s - ic.height) // 2))
        # weicher Schatten: hebt das Symbol vom hellblauen und vom gelben Glas ab
        sh, p = aero.shadowed(sq, alpha=0.40, blur=max(1.2, s / 22.0), off=max(1, round(s / 26.0)), color=(10, 36, 74), halo=0.20, halo_blur=max(1.0, s / 36.0))
        x, y = (w - s) // 2 - p, self.pad - p
        box = (max(0, -x), max(0, -y), min(sh.width, w - x), min(sh.height, h - y))
        im.alpha_composite(sh.crop(box), (max(0, x), max(0, y)))
        return im.convert('RGB')
