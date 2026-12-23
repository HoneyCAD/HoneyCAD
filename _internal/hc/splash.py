# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Startbild beim Programmstart: Logo (assets/splash_screen.png) auf einer dunklen Karte, darunter was gerade geladen wird und ein
Ladebalken in den Logofarben. Waehrenddessen werden schwere Module und alle Grundformen vorgeladen, damit die erste Form danach
ohne Wartezeit erscheint.

Seit 0.140.0: steht in den Einstellungen das Design Frutiger Aero, zeigt es das Aero-Startbild (assets/styles/frutiger_aero/
splash_screen.png) auf einer hellen Karte (Verlauf) mit Glanz-Ladebalken. Das Startbild entsteht, bevor die App ihre Einstellungen
laedt - das Design liest es darum selbst aus der Einstellungsdatei (jeder Fehler: Startbild wie bisher)."""
import os
import sys
import time
import tkinter as tk

CARD = '#1b1d23'
TRACK = '#2d313b'
HONEY = '#f5a623'
HONEY2 = '#ffc94a'
TEXT = '#e7e9ee'
MUTED = '#9aa1b0'
AERO_STOPS = ((0, '#ffffff'), (0.5, '#eef8ff'), (1, '#c8e6fa'))     # Frutiger Aero: Karte (Verlauf von oben nach unten)
AERO_EDGE = '#7fb6dc'
AERO_TEXT = '#0c2b4b'
AERO_MUTED = '#4b6f8f'


def settings_theme():
    """Design aus der Einstellungsdatei (gleicher Pfad wie ui.SETTINGS_FILE, also auch HC_SETTINGS) -> Name oder None."""
    try:
        import json
        ui = sys.modules.get((__package__ or 'hc') + '.ui')
        p = getattr(ui, 'SETTINGS_FILE', None)
        if not p:
            app = (os.path.dirname(sys.executable) if getattr(sys, 'frozen', False)
                   else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            p = os.environ.get('HC_SETTINGS') or os.path.join(app, 'einstellungen.json')
        with open(p, 'r', encoding='utf-8') as f:
            th = json.load(f).get('theme')
        return th if isinstance(th, str) else None
    except Exception:  # noqa
        return None


def _groove(w, h):
    """Rinne des Ladebalkens im Aero-Design: eingelassenes Glas (oben dunkler, unten hell), runde Enden -> PIL-RGBA"""
    from PIL import Image
    from . import aero
    r = h / 2.0 - 0.5
    out = Image.new('RGBA', (w, h), (128, 172, 206, 0))
    out.putalpha(aero.rmask(w, h, r))
    body = aero.rows_img(w, aero.vgrad(h, ((0, '#a9cbe3'), (0.4, '#d6e9f6'), (1, '#f7fcff')))).convert('RGBA')
    body.putalpha(aero.rmask(w, h, r, 1))
    out.alpha_composite(body)
    return out


class Splash:
    def __init__(self, root, asset_dir, version, width=520):
        self.root = root
        self.w = tk.Toplevel(root)
        self.w.overrideredirect(True)
        try:
            self.w.attributes('-topmost', True)
        except tk.TclError:
            pass
        self.aero = False
        if settings_theme() == 'aero':                   # seit 0.140.0
            try:
                self._build_aero(asset_dir, version, width)
                self.aero = True
            except Exception:  # noqa - ohne Bild/PIL: wie bisher
                for c in self.w.winfo_children():
                    c.destroy()
        if not self.aero:
            self._build(asset_dir, version, width)
        self.w.update_idletasks()
        sw, sh = self.w.winfo_screenwidth(), self.w.winfo_screenheight()
        ww, wh = self.w.winfo_reqwidth(), self.w.winfo_reqheight()
        self.w.geometry('+%d+%d' % ((sw - ww) // 2, (sh - wh) // 2))
        self.t0 = time.perf_counter()
        self.step('Wird gestartet ...', 0.02)

    def _build(self, asset_dir, version, width):
        """Startbild wie bisher: Logo auf der dunklen Karte, Ladebalken in Honig."""
        self.w.configure(bg=CARD, highlightthickness=1, highlightbackground='#3a3f4c')
        self._img = None
        try:
            from PIL import Image, ImageTk
            im = Image.open(asset_dir('splash_screen.png') if callable(asset_dir) else os.path.join(asset_dir, 'splash_screen.png')).convert('RGBA')
            box = im.split()[3].point(lambda v: 255 if v > 10 else 0).getbbox()
            if box:
                im = im.crop(box)
            f = width / float(im.width)
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
            bg = Image.new('RGBA', im.size, CARD)
            bg.alpha_composite(im)
            self._img = ImageTk.PhotoImage(bg.convert('RGB'))
        except Exception:  # noqa - ohne PIL/Bild: nur Schrift
            self._img = None
        if self._img is not None:
            tk.Label(self.w, image=self._img, bg=CARD, bd=0).pack(padx=28, pady=(24, 6))
        else:
            tk.Label(self.w, text='HoneyCAD', bg=CARD, fg=HONEY, font=('Segoe UI', 28, 'bold')).pack(padx=60, pady=(40, 10))
        tk.Label(self.w, text='Version %s' % version, bg=CARD, fg=MUTED, font=('Segoe UI', 9)).pack()
        self.msg = tk.Label(self.w, text='Wird gestartet ...', bg=CARD, fg=TEXT, font=('Segoe UI', 10), anchor='w')
        self.msg.pack(fill='x', padx=32, pady=(14, 4))
        self.bar_w, self.bar_h = width, 10
        self.bar = tk.Canvas(self.w, width=self.bar_w, height=self.bar_h, bg=CARD, highlightthickness=0)
        self.bar.pack(padx=32, pady=(0, 26))
        self.bar.create_rectangle(0, 0, self.bar_w, self.bar_h, fill=TRACK, outline='')
        self._fill = self.bar.create_rectangle(0, 0, 0, self.bar_h, fill=HONEY, outline='')
        self._shine = self.bar.create_rectangle(0, 0, 0, 3, fill=HONEY2, outline='')

    def _build_aero(self, asset_dir, version, width):
        """Frutiger Aero: Aero-Startbild auf einer hellen Karte (Verlauf Weiss -> Hellblau), Version und Meldung als Schrift auf der
        Karte, Ladebalken als Glasrinne mit gelbem Gel. Alles auf EINER Leinwand (Tk-Labels haben keinen durchsichtigen Grund);
        die Karte ist ein fertiges Bild, je Schritt wird nur das Gel neu zugeschnitten."""
        from PIL import Image, ImageTk
        from . import aero
        name = aero.SUB + '/' + aero.SPLASH
        im = Image.open(asset_dir(name) if callable(asset_dir) else os.path.join(asset_dir, *name.split('/'))).convert('RGBA')
        box = im.split()[3].point(lambda v: 255 if v > 10 else 0).getbbox()
        if box:
            im = im.crop(box)
        f = width / float(im.width)
        im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
        px = 32                                          # Rand links/rechts (wie der Ladebalken bisher)
        cw = width + 2 * px
        ty = 22 + im.height + 14                         # Version (Mitte der Zeile)
        my = ty + 25                                     # Meldung
        self.bar_w, self.bar_h = width, 14
        by = my + 17                                     # Ladebalken (Oberkante)
        ch = by + self.bar_h + 26
        card = aero.rows_img(cw, aero.vgrad(ch, AERO_STOPS)).convert('RGBA')
        card.alpha_composite(im, (px, 22))
        card.alpha_composite(_groove(width, self.bar_h), (px, by))
        gw, gh = width - 2, self.bar_h - 2               # Gel in der Rinne (1 px Luft)
        r = gh / 2.0 - 0.5
        gel = aero.button_img(gw, gh, 'honey', aero.hx(aero.STYLES['honey'][1]), r=r).convert('RGBA')
        gel.putalpha(aero.rmask(gw, gh, r))
        self._img = ImageTk.PhotoImage(card.convert('RGB'), master=self.w)
        self.w.configure(bg=AERO_STOPS[-1][1], highlightthickness=1, highlightbackground=AERO_EDGE)
        self.cv = tk.Canvas(self.w, width=cw, height=ch, bd=0, highlightthickness=0, bg=AERO_STOPS[-1][1])
        self.cv.pack()
        self.cv.create_image(0, 0, anchor='nw', image=self._img)
        self.cv.create_text(cw // 2, ty, text='Version %s' % version, fill=AERO_MUTED, font=('Segoe UI', 9))
        self._msg = self.cv.create_text(px, my, anchor='w', text='Wird gestartet ...', fill=AERO_TEXT, font=('Segoe UI', 10))
        self._gel, self._gel_w, self._gel_ph = gel, -1, None
        self._gel_item = self.cv.create_image(px + 1, by + 1, anchor='nw')

    def _aero_fill(self, frac):
        """Gel im Ladebalken bis frac (0..1); das rechte Ende ist rund (das Ende des vollen Balkens wird angesetzt)."""
        try:
            from PIL import ImageTk
            g = self._gel
            w = int(round(g.width * frac))
            if w == self._gel_w:
                return
            self._gel_w = w
            if w < 4:
                self.cv.itemconfigure(self._gel_item, image='')
                return
            cap = min(g.height // 2 + 1, w // 2)
            im = g.crop((0, 0, w, g.height))
            if w < g.width:
                im.paste(g.crop((g.width - cap, 0, g.width, g.height)), (w - cap, 0))
            ph = ImageTk.PhotoImage(im, master=self.w)
            self.cv.itemconfigure(self._gel_item, image=ph)
            self._gel_ph = ph
        except tk.TclError:
            raise
        except Exception:  # noqa - Ladebalken ist Schmuck
            pass

    def step(self, text, frac):
        """Statustext und Ladebalken (0..1) setzen und sofort anzeigen."""
        try:
            if self.aero:
                self.cv.itemconfigure(self._msg, text=text)
                self._aero_fill(max(0.0, min(1.0, frac)))
            else:
                self.msg.configure(text=text)
                x = int(self.bar_w * max(0.0, min(1.0, frac)))
                self.bar.coords(self._fill, 0, 0, x, self.bar_h)
                self.bar.coords(self._shine, 0, 0, x, 3)
            self.w.update()
        except tk.TclError:
            pass

    def close(self, min_time=0.6):
        """Schliessen (mindestens min_time Sekunden sichtbar, damit es nicht nur aufblitzt)."""
        try:
            rest = min_time - (time.perf_counter() - self.t0)
            if rest > 0:
                self.step('Fertig', 1.0)
                time.sleep(rest)
            self.w.destroy()
        except tk.TclError:
            pass


def wanted():
    """Startbild nur beim echten Programmstart (nicht in Tests/MCP-Hintergrund): HC_NOSPLASH=1 schaltet es ab."""
    return os.environ.get('HC_NOSPLASH') != '1' and 'pytest' not in sys.modules
