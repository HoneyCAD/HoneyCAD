# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Licht durch gedruckten Kunststoff (ohne Tk): wie viel kommt durch, und welche Schichten ergeben welche Farbe.

Jede Schicht schluckt einen festen Anteil (Beer-Lambert): Durchlass = exp(-k * Dicke), je Farbkanal. Streuung im Weiss weicht davon ab, darum ist alles
hier eine Naeherung; genau wird es mit dem Prüfstreifen (Kachel) und dem eigenen Filament.

Woher die Zahlen kommen: PIXEstL (MIT-Lizenz, github.com/gaugo87/PIXEstL) enthaelt gemessene Farben von Bambu PLA Basic im Durchlicht, 1 bis 5
Schichten zu 0.1 mm. Daraus ABSORB. Weiss desselben Herstellers: 95 % Helligkeit bei 0.1 bis 0.2 mm, 85 % bei 0.3 bis 0.5 mm, also k = 0.85 je mm bei
einem TD-Wert von 5 (HueForge-Bibliothek), allgemein k = 4.25 / TD. Andere Filamente derselben Farbe werden ueber ihren TD-Wert umgerechnet."""
import itertools

import numpy as np

from hc import filaments as fl

WHITE_K = 4.25                                   # k (1/mm) = WHITE_K / TD
# Lichtverlust -ln(Durchlass) in Rot, Gruen, Blau nach 1 .. 5 Schichten zu 0.1 mm
ABSORB = {
    'C': ((1.25, 0.40, 0.02), (2.71, 0.60, 0.02), (4.35, 0.86, 0.09), (5.80, 1.08, 0.16), (6.91, 1.35, 0.23)),
    'M': ((0.03, 1.04, 0.45), (0.03, 1.78, 0.66), (0.03, 2.50, 0.88), (0.03, 3.06, 1.14), (0.03, 3.60, 1.51)),
    'Y': ((0.12, 0.12, 1.45), (0.13, 0.18, 2.08), (0.15, 0.28, 2.62), (0.15, 0.35, 2.94), (0.18, 0.38, 3.14)),
}
TD_REF = {'C': 3.5, 'M': 3.0, 'Y': 6.0}          # TD dieser Filamente (HueForge-Bibliothek)
# weisses Filament einfarbiger Lithophane: (Schluessel, Name, TD, Herkunft)
WHITES = [('pla', 'PLA weiß', 5.0, 'Bambu PLA Basic Jade White'), ('petg', 'PETG weiß', 3.5, 'Bambu PETG Basic White'),
          ('asa', 'ASA weiß', 2.4, 'Prusament ASA Signal White'), ('abs', 'ABS natur', 14.9, 'Overture ABS Natural'), ('own', 'Eigener Wert', None, '')]
TD = {k: t for k, _n, t, _h in WHITES if k != 'own'}        # fester Lichtdurchlass der Filamente zur Auswahl
LAMPS = [('warm', 'Warm'), ('neutral', 'Neutral'), ('cold', 'Kalt')]
LAMP_RGB = {'warm': (1.0, 0.74, 0.46), 'neutral': (1.0, 0.90, 0.77), 'cold': (1.0, 1.0, 1.0)}      # lineares RGB, Auge zur Haelfte angepasst


def white_k(td):
    return WHITE_K / max(0.3, float(td))


def absorb(role, t, td):
    """Lichtverlust (3,) einer Farbschicht der Dicke t (mm) aus Filament mit diesem TD"""
    x = max(0.0, float(t)) * TD_REF[role] / max(0.3, float(td)) / 0.1
    tab = np.vstack([np.zeros(3), np.asarray(ABSORB[role], dtype=float)])
    if x >= 5.0:
        return tab[5] + (x - 5.0) * (tab[5] - tab[4])
    i = int(x)
    return tab[i] + (x - i) * (tab[i + 1] - tab[i])


def set_fils(key):
    """Die vier Filamente eines Sortiments -> {Rolle: dict(name, hex, td, est)}"""
    return {f['role']: f for f in fl.filaments(key, 'W')}


SETS = [(s['key'], s['label']) for s in fl.SETS]


def grey(rgb):
    """Helligkeit, wie das Auge sie sieht, 0 .. 1 (sRGB-kodiert) aus einem sRGB-Feld 0 .. 1"""
    y = fl.lin_of(np.asarray(rgb) * 255.0) @ fl.LUM
    return np.clip(fl.srgb_of(y) / 255.0, 0.0, 1.0)


class Stapel:
    """Alle Moeglichkeiten, hoechstens n Farbschichten zu stapeln, mit ihrer Farbe gegen Weiss derselben Dicke"""

    def __init__(self, key, n, lh):
        self.n, self.lh, self.fils = int(n), float(lh), set_fils(key)
        self.k = white_k(self.fils['W']['td'])
        self.combos = np.array([c for c in itertools.product(range(self.n + 1), repeat=3) if sum(c) <= self.n], dtype=np.int64)
        A = np.zeros((len(self.combos), 3))
        for i, r in enumerate('CMY'):
            je = np.array([absorb(r, q * self.lh, self.fils[r]['td']) for q in range(self.n + 1)])
            A += je[self.combos[:, i]]
        self.A = A - (self.k * self.lh * self.combos.sum(1))[:, None]          # Farbe ersetzt Weiss
        self.AY = -np.log(np.maximum(np.exp(-self.A) @ fl.LUM, 1e-9))         # ... und so viel Helligkeit kostet der Stapel

    def dunkel(self, span):
        """Lichtverlust an der dunkelsten Stelle: das dickste Weiss, dazu Farben uebereinander (Cyan, Magenta und Gelb zusammen sind fast schwarz)"""
        return self.k * span + min(1.2, 0.2 * self.n)

    def waehle(self, rgb, span, sat=1.0, chunk=4096):
        """Fuer jeden Bildpunkt (m, 3) sRGB 0 .. 1 den Stapel, der mit passend dickem Weiss am naechsten kommt -> Nummer (m,).
        span = so viel dicker darf das Weiss werden (mm)"""
        q = np.round(np.clip(rgb, 0.0, 1.0) * 31.0).astype(np.int64)
        u, inv = np.unique(q[:, 0] * 1024 + q[:, 1] * 32 + q[:, 2], return_inverse=True)
        c = np.stack([u // 1024, u // 32 % 32, u % 32], 1) / 31.0
        lin = fl.lin_of(c * 255.0)
        y = np.maximum(lin @ fl.LUM, 1e-5)
        ziel_y = np.exp(-self.dunkel(span) * (1.0 - grey(c)))
        t = lin / y[:, None]                                     # Farbton bei Helligkeit 1
        t = 1.0 + (t - 1.0) * sat
        t = np.maximum(t, 0.0) * ziel_y[:, None]
        zu = np.maximum(t.max(1), 1.0)                           # so hell und so bunt geht es nicht: blasser, der Ton bleibt
        f = np.where(zu > 1.0, (1.0 - ziel_y) / np.maximum(zu - ziel_y, 1e-9), 1.0)[:, None]
        t = ziel_y[:, None] + (t - ziel_y[:, None]) * f
        lab = fl.lab_of_lin(t)
        best = np.empty(len(u), dtype=np.int64)
        pen = 0.25 * self.combos.sum(1)                          # bei fast gleicher Farbe lieber weniger Schichten: ruhigeres Bild
        for a in range(0, len(u), chunk):
            ly = np.log(ziel_y[a:a + chunk])
            e = np.clip((-ly[:, None] - self.AY[None, :]) / self.k, 0.0, span)
            L = np.exp(-self.A[None, :, :] - (self.k * e)[:, :, None])
            d = fl.lab_of_lin(L) - lab[a:a + chunk][:, None, :]
            best[a:a + chunk] = np.argmin(np.sqrt((d * d).sum(2)) + pen, axis=1)
        return best[inv.ravel()]
