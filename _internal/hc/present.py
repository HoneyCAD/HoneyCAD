# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bild der 3D-Ansicht ins Fenster bringen - so sparsam wie moeglich (seit 0.99.2).

Anlass (Nutzer 2026-11-19): beim Bewegen von Teilen "ruckelt es noch etwas, bzw. es kommt mir ein wenig langsam/zaeh vor". Gemessen bei
2738 x 1255 Bildpunkten (Ansicht auf einem Bildschirm mit 3440 x 1440): ein Bild beim Ziehen brauchte rund 40 ms, davon 36 ms allein fuer
die Uebergabe an Tk - unabhaengig davon, wie viele Dreiecke die Teile haben. Zwei Dinge sparen diese Zeit:

  1. EIN Tk-Bild wird wiederverwendet (paste) statt je Bild ein neues anzulegen; das Bild der Grafikkarte wird beim Entpacken gleich
     richtig herum gedreht (statt entpacken + spiegeln).
  2. Aendert sich nur ein Teil des Bildes (ein Objekt wird bewegt oder vergroessert, die Kamera steht), geht nur dieser Ausschnitt an
     Tk: das zuletzt ganz uebertragene Bild bleibt liegen ("Grundbild"), darueber liegt ein kleines zweites Bild mit dem Rechteck, in
     dem sich das neue Bild vom Grundbild unterscheidet. Der Vergleich ist bildpunktgenau (numpy, etwa 3 ms) - es kann also nichts
     stehen bleiben, was sich geaendert hat. Wird das Rechteck gross (Kamera dreht, Objekt weit gezogen), wird wieder das ganze Bild
     uebertragen und zum neuen Grundbild.

Presenter kennt nur ein Canvas und Roh-Bilder (RGBA, Zeilen von unten nach oben, so wie die Grafikkarte sie liefert)."""
import numpy as np
from PIL import Image, ImageTk

PATCH_MAX = 0.40          # ab diesem Anteil der Bildflaeche lohnt der Ausschnitt nicht mehr


class Presenter:
    def __init__(self, canvas):
        self.c = canvas
        self.size = None
        self.photo = None          # Grundbild (ganze Ansicht)
        self.base = None           # dessen Bildpunkte als H x W uint32 (Zeile 0 = unten)
        self.patch = None          # (Tk-Bild, x, y) des Ausschnitts oder None
        self._pphoto = None
        self.stats = dict(full=0, patch=0, same=0)

    def reset(self):
        self.base = None
        self.patch = None

    def show(self, raw, w, h, moved=False):
        """Roh-Bild uebernehmen und die Bild-Eintraege auf dem (vorher geleerten) Canvas anlegen. moved: die Kamera hat sich bewegt -
        dann aendert sich ohnehin fast alles, der bildpunktgenaue Vergleich wird uebersprungen (0.163.0)."""
        arr = np.frombuffer(raw, dtype=np.uint32).reshape(h, w)
        full = moved or self.base is None or self.size != (w, h) or self.photo is None
        if not full:
            d = arr != self.base
            rows = np.flatnonzero(d.any(axis=1))
            if rows.size == 0:
                self.patch = None                                   # genau das Grundbild
                self.stats['same'] += 1
            else:
                r0, r1 = int(rows[0]), int(rows[-1]) + 1
                cols = np.flatnonzero(d[r0:r1].any(axis=0))
                c0, c1 = int(cols[0]), int(cols[-1]) + 1
                if (r1 - r0) * (c1 - c0) > PATCH_MAX * w * h:
                    full = True
                else:
                    sub = np.ascontiguousarray(arr[r0:r1, c0:c1][::-1])          # Zeilen umdrehen: oben zuerst
                    im = Image.frombuffer('RGB', (c1 - c0, r1 - r0), sub.tobytes(), 'raw', 'RGBX', 0, 1)
                    pp = self._pphoto
                    if pp is not None and (pp.width(), pp.height()) == im.size:
                        pp.paste(im)
                    else:
                        pp = self._pphoto = ImageTk.PhotoImage(im)
                    self.patch = (pp, c0, h - r1)
                    self.stats['patch'] += 1
        if full:
            im = Image.frombuffer('RGB', (w, h), raw, 'raw', 'RGBX', 0, -1)      # von unten nach oben gelesen: beim Entpacken umdrehen
            if self.photo is not None and self.size == (w, h):
                self.photo.paste(im)
            else:
                self.photo = ImageTk.PhotoImage(im)
            self.size = (w, h)
            self.base = arr
            self.patch = None
            self.stats['full'] += 1
        c = self.c
        c.create_image(0, 0, anchor='nw', image=self.photo)
        if self.patch is not None:
            c.create_image(self.patch[1], self.patch[2], anchor='nw', image=self.patch[0])
