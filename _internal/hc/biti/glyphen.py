# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee: Schmuckfassung - dieselbe Kartusche mit Hieroglyphen statt Schluesselwoertern und zurueck.

Wie Hieratisch und Hieroglyphen: zwei Schreibweisen desselben Textes. Geschrieben und gepflegt wird die Umschrift (jede Tastatur),
angesehen werden darf die Schmuckfassung; der Leser versteht beide und baut denselben Baum. Schneller wird dadurch nichts.

    python -m hc.biti.glyphen [Datei.biti]"""
import os
import sys

from .leser import _TOK, UMLAUT, ZEICHEN

ZU = {w: z for z, w in ZEICHEN.items() if w}
ENDE = '\U0001337A'


def schmuck(text):
    aus = []
    for zeile in text.split('\n'):
        kopf = zeile.split('#', 1)[0]
        if kopf.split()[:1] == ['titel']:
            aus.append(zeile.replace('titel', ZU['titel'], 1))
            continue
        pos, neu, ring = 0, [], False
        while pos < len(zeile):
            m = _TOK.match(zeile, pos)
            if m is None:
                neu.append(zeile[pos:])
                break
            w = m.group(0)
            if m.lastgroup == 'name' and w.translate(UMLAUT) in ZU:
                ring = ring or w == 'kartusche'
                w = ZU[w.translate(UMLAUT)]
            elif m.lastgroup == 'op' and w in ZU:
                w = ZU[w]
            neu.append(w)
            pos = m.end()
        aus.append(''.join(neu) + (' ' + ENDE if ring else ''))
    return '\n'.join(aus)


def umschrift(text):
    for z, w in ZEICHEN.items():
        text = text.replace(' ' + z if not w else z, w)
    return text


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    d = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kerne', 'netz.biti')
    print(schmuck(open(d, encoding='utf-8').read()))
