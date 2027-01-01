# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""HoneyCAD-Add-on "Lithophane": Bilder, die im Gegenlicht erscheinen (seit HoneyCAD 0.193.0).

Dateien: gen.py (Generatoren: Einstellungen und Felder), bau.py (Teile), formen.py (Netze), halter.py (Fuß, Deckel, Licht, Kabel), bild.py (Bild laden und
auflegen), optik.py (Licht durch Kunststoff), farbe.py (farbige Schichten), fenster.py (Knöpfe, große Licht-Ansicht), texts.py (Englisch).
Bis auf fenster.py braucht nichts davon ein Fenster: gerechnet wird in einem Hilfsprozess von HoneyCAD."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def register(api):
    from . import gen, texts
    api.add_translations(texts.EN)
    api.add_generators(gen)
    kacheln, bilder = [], {}
    for name, werte, mass in gen.KACHELN:
        kacheln.append((name, 'mech', dict(werte), mass, '#f2b632'))
        p = os.path.join(HERE, 'kacheln', gen.datei(name) + '.png')
        if os.path.isfile(p):
            bilder[name] = p
    api.add_tiles('Lithophane', kacheln, images=bilder)


def unregister(api):
    pass
