# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""PictureImport - the first HoneyCAD add-on / das erste HoneyCAD-Add-on.

File > Import picture ... loads a PNG, JPG or BMP picture as a plane: a reference to model things after it.
Datei > Bild importieren ... laedt ein PNG-, JPG- oder BMP-Bild als Ebene: eine Vorlage, um Dinge nachzubauen.

It is also an example for your own add-ons (see AddOn/00_TUT_ENG.txt / 00_TUT_GER.txt):
  register(api)    - HoneyCAD calls it when the add-on is switched on (also at program start)
  unregister(api)  - when it is switched off (menu entries made with api.add_menu_item are removed by HoneyCAD)
"""
import os
import tkinter as tk

# German text (as used in the code) -> English text. HoneyCAD shows the right one for the chosen language.
TEXTS = {
    'Bild importieren …': 'Import picture …',
    'Bild importieren': 'Import picture',
    'Bilder (PNG, JPG, BMP)': 'Pictures (PNG, JPG, BMP)',
    'Alle Dateien': 'All files',
    'Breite (mm)': 'Width (mm)',
    'Höhe: %s mm (Seitenverhältnis des Bilds)': 'Height: %s mm (aspect ratio of the picture)',
    'Ausrichtung': 'Orientation',
    'Liegend (von oben lesbar)': 'Lying flat (readable from above)',
    'Stehend (von vorne lesbar)': 'Standing (readable from the front)',
    'Stehend (von rechts lesbar)': 'Standing (readable from the right)',
    'Deckkraft (%)': 'Opacity (%)',
    'Importieren': 'Import',
    'Abbrechen': 'Cancel',
    '%s × %s Bildpunkte': '%s × %s pixels',
    'Das Bild lässt sich nicht öffnen:\n%s': 'The picture cannot be opened:\n%s',
    'Bitte eine Breite größer als 0 eingeben.': 'Please enter a width greater than 0.',
    'Bild importiert: %s (%s × %s mm) - eine Vorlage, sie wird nicht exportiert':
        'Picture imported: %s (%s × %s mm) - a reference, it is not exported',
}
ORIENTS = (('top', 'Liegend (von oben lesbar)'), ('front', 'Stehend (von vorne lesbar)'),
           ('side', 'Stehend (von rechts lesbar)'))
_dialog = None          # das offene Fenster (fuer Tests / for tests)


def register(api):
    api.add_translations(TEXTS)
    api.add_menu_item('file', 'Bild importieren …', lambda: import_picture(api), after='SVG importieren...')


def unregister(api):
    global _dialog
    if _dialog is not None:
        _dialog.close()


def _num(api, v, nd=1):
    """Zahl mit Komma (deutsch) oder Punkt (englisch) / number with comma (German) or point (English)"""
    s = ('%.' + str(nd) + 'f') % v
    return s.replace('.', ',') if api.lang == 'de' else s


def import_picture(api):
    path = api.ask_open_file(api.tr('Bild importieren'),
                             [(api.tr('Bilder (PNG, JPG, BMP)'), '*.png *.jpg *.jpeg *.bmp'), (api.tr('Alle Dateien'), '*.*')])
    if not path:
        return
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.load()
            img = im.copy()
            dpi = im.info.get('dpi')
    except Exception as ex:   # noqa
        api.error(api.tr('Das Bild lässt sich nicht öffnen:\n%s') % ex)
        return
    OptionsDialog(api, img, path, dpi)


class OptionsDialog:
    """Breite, Ausrichtung, Deckkraft - dann Importieren."""

    def __init__(self, api, img, path, dpi):
        global _dialog
        if _dialog is not None:
            _dialog.close()
        _dialog = self
        self.api, self.img, self.path = api, img, path
        c = api.colors()
        st = api.settings
        w_px, h_px = img.size
        width = float(st.get('width', 100.0))
        try:                                   # Bild mit Aufloesung (z. B. Scan 300 dpi): echte Groesse
            if dpi and float(dpi[0]) > 1.0:
                width = w_px / float(dpi[0]) * 25.4
        except Exception:   # noqa
            pass
        win = tk.Toplevel(api.app)
        self.win = win
        win.title(api.tr('Bild importieren'))
        win.configure(bg=c['panel'])
        win.transient(api.app)
        win.resizable(False, False)
        win.protocol('WM_DELETE_WINDOW', self.close)
        pad = dict(padx=14)
        tk.Label(win, text=os.path.basename(path), bg=c['panel'], fg=c['fg'], font=c['font_b']).pack(anchor='w', pady=(12, 0), **pad)
        tk.Label(win, text=api.tr('%s × %s Bildpunkte') % (w_px, h_px), bg=c['panel'], fg=c['muted'], font=c['font']
                 ).pack(anchor='w', **pad)
        row = tk.Frame(win, bg=c['panel'])
        row.pack(fill='x', pady=(10, 0), **pad)
        tk.Label(row, text=api.tr('Breite (mm)'), bg=c['panel'], fg=c['fg'], font=c['font']).pack(side='left')
        self.width_var = tk.StringVar(value=_num(api, width, 1))
        self.e_width = tk.Entry(row, textvariable=self.width_var, width=10)
        self.e_width.pack(side='left', padx=8)
        self.h_lab = tk.Label(win, text='', bg=c['panel'], fg=c['muted'], font=c['font'])
        self.h_lab.pack(anchor='w', **pad)
        self.width_var.trace_add('write', lambda *a: self._show_height())
        tk.Label(win, text=api.tr('Ausrichtung'), bg=c['panel'], fg=c['fg'], font=c['font_b']).pack(anchor='w', pady=(10, 0), **pad)
        self.orient_var = tk.StringVar(value=st.get('orient', 'top'))
        self.radios = {}
        for key, lab in ORIENTS:
            rb = tk.Radiobutton(win, text=lab, value=key, variable=self.orient_var, bg=c['panel'], fg=c['fg'],
                                selectcolor=c['panel2'], activebackground=c['panel'], activeforeground=c['fg'], font=c['font'])
            rb.pack(anchor='w', **pad)
            self.radios[key] = rb
        tk.Label(win, text=api.tr('Deckkraft (%)'), bg=c['panel'], fg=c['fg'], font=c['font_b']).pack(anchor='w', pady=(10, 0), **pad)
        self.op_scale = tk.Scale(win, from_=10, to=100, orient='horizontal', length=c['px'](260), resolution=5,
                                 width=c['px'](15), sliderlength=c['px'](30), bg=c['panel'], fg=c['fg'],
                                 highlightthickness=0, troughcolor=c['panel2'])
        self.op_scale.set(int(st.get('opacity', 100)))
        self.op_scale.pack(anchor='w', **pad)
        bot = tk.Frame(win, bg=c['panel'])
        bot.pack(fill='x', pady=(12, 12), **pad)
        self.b_ok = tk.Button(bot, text=api.tr('Importieren'), command=self.ok, width=12)
        self.b_ok.pack(side='left')
        tk.Button(bot, text=api.tr('Abbrechen'), command=self.close, width=12).pack(side='left', padx=8)
        self._show_height()
        win.bind('<Return>', lambda e: self.ok())
        win.bind('<Escape>', lambda e: self.close())
        self.e_width.focus_set()
        self.e_width.select_range(0, 'end')

    def _width(self):
        try:
            return float(self.width_var.get().replace(',', '.'))
        except ValueError:
            return None

    def _show_height(self):
        w = self._width()
        if w and w > 0:
            h = w * self.img.size[1] / float(self.img.size[0])
            self.h_lab.configure(text=self.api.tr('Höhe: %s mm (Seitenverhältnis des Bilds)') % _num(self.api, h, 1))
        else:
            self.h_lab.configure(text='')

    def ok(self):
        api = self.api
        w = self._width()
        if not w or w <= 0:
            api.error(api.tr('Bitte eine Breite größer als 0 eingeben.'))
            return
        orient = self.orient_var.get()
        opacity = float(self.op_scale.get()) / 100.0
        name = os.path.splitext(os.path.basename(self.path))[0]
        o = api.add_image_plane(self.img, w, orient, opacity, name=name)
        st = api.settings                    # naechstes Mal dieselben Werte
        st['width'], st['orient'], st['opacity'] = w, orient, int(round(opacity * 100))
        api.save_settings()
        api.message(api.tr('Bild importiert: %s (%s × %s mm) - eine Vorlage, sie wird nicht exportiert') % (
            name, _num(api, o.size[0], 1), _num(api, o.size[1], 1)))
        self.close()

    def close(self):
        global _dialog
        if _dialog is self:
            _dialog = None
        try:
            self.win.destroy()
        except Exception:   # noqa
            pass
