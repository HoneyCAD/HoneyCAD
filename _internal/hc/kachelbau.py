# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Formen fuer die Kachelbilder der Bibliothek, gebaut in einem Hilfsprozess (seit 0.191.0).

Nach jedem Update entstehen die Kachelbilder neu (thumbcache). Eines zu zeichnen dauert 3 ms, die Form eines Generators zu bauen aber
bis 0.6 s am Stueck, und so lange stand das Fenster. Darum baut sie ein zweiter Prozess auf einem anderen Kern, mit niedriger
Prioritaet; das Fenster zeichnet nur noch. Geht der Hilfsprozess nicht, baut das Fenster sie wie frueher selbst (ui._thumb_lazy_step).

    b = Bau(items)       startet            b.hole(item) -> Objekt | None (noch nicht fertig) | False (kommt nicht)            b.zu()"""
import json
import os
import subprocess
import sys

from . import scene as sc

ARTEN = frozenset(('chain', 'mech', 'valvefig'))           # Kacheln mit Generator-Teilen: ihre Form rechnet lange, nicht das Bild


def form(item):
    """Die Form einer Kachel fuer ihr Bild: auf 20 mm gebracht, in der Mitte. Generatoren klein und grob (erkennbar, schnell)."""
    few = {}
    if item[1] == 'chain':                                   # Kettengeflecht: nur wenige Glieder, ohne die Abstands-Messung
        from . import chainmail
        few = dict(item[2], shape='rect', ny=3, nx=5 if item[2].get('style') == 'tri' else 3, fine=0)
        o = chainmail.make_obj(few, item[0], check=False)[0]
    elif item[1] == 'mech':                                  # Mechanik-Generator: grob
        few = dict(item[2], fine=0)
        if few.get('style') == 'belt':
            few['zb'] = 40
        elif few.get('style') == 'hirth':                    # eine Scheibe: das aufgesetzte Gegenstueck verdeckte die Zaehne
            few['mate'] = False
        elif few.get('style') == 'stir' and few.get('build') != 'split':      # Ruehrbesen: kurzer Stab, sonst nur ein duenner Strich
            few.update(shaft_l=46.0, end_l=14.0, foot=False)
        elif few.get('style') == 'braille':                  # Blindenschrift: volle Zellen statt des langen, flachen Streifens
            from . import braille
            few.update(braille.THUMB)
        elif few.get('style') == 'relief':                   # Relief aus Bild: das fertige Bild statt des Kastens, ohne die KI
            few.update(kind='plain', look='tone', depth=6.0, thick=4.0)
        o = sc.new_from_lib((item[0], 'mech', few, item[3], item[4]))
    else:
        o = sc.new_from_lib(item)
    o.hole = False
    k = (30.0 if item[1] in ARTEN else 20.0) / max(o.size)   # Generator-Teile groesser: sie sind feingliedrig
    stir, relief = few.get('style') == 'stir' and item[1] == 'mech', few.get('style') == 'relief' and item[1] == 'mech'
    if stir:                                                 # lang und duenn: groesser, der ganze Ruehrbesen liegt schraeg in der Kachel
        k *= 1.7
        if few.get('build') != 'split':
            o.rot = [90.0, 0.0, 0.0] if few.get('bottom') == 'flat' else [-90.0, 0.0, 0.0]
    if relief:                                               # aufgestellt: liegend sieht man vom Bild nichts
        o.rot = [68.0, 0.0, 30.0]
        k *= 1.15
    o.size = [s * k for s in o.size]
    o.pos = [0.0, 0.0, 0.0]
    return o


def _cli(fin, fout):
    """Hilfsprozess (hc.worker, Aufgabe 'kacheln'): Liste der Kacheln -> je Kachel eine Datei fout.<Nummer>, leer = ging nicht"""
    with open(fin, encoding='utf-8') as f:
        items = json.load(f)
    for i, item in enumerate(items):
        try:
            text = json.dumps(form(item).to_dict())
        except Exception:  # noqa - dann baut das Fenster sie selbst
            text = ''
        with open(fout + '.neu', 'w', encoding='utf-8') as f:
            f.write(text)
        os.replace(fout + '.neu', '%s.%d' % (fout, i))


class Bau:
    """Laufender Hilfsprozess; er baut die Formen in der Reihenfolge von items"""

    def __init__(self, items):
        from . import tmpdir, worker
        self.items, self.proc = items, None                  # (festgehalten: hole erkennt eine Kachel an ihrem Eintrag)
        self.nr = {id(x): i for i, x in enumerate(items)}
        self.dir = None
        try:
            self.dir = tmpdir.neu('hc_kachel_')
            self.aus = os.path.join(self.dir, 'form')
            fin = os.path.join(self.dir, 'in.json')
            with open(fin, 'w', encoding='utf-8') as f:
                json.dump(items, f)
            cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'honeycad.py')])
            kw = {'creationflags': 0x08000000 | 0x4000} if os.name == 'nt' else {}                 # ohne Fenster, niedrige Prioritaet
            self.proc = subprocess.Popen(cmd + ['--hc-worker', 'kacheln', fin, self.aus], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, **kw)
            worker.binde(self.proc)
        except (OSError, TypeError, ValueError):             # (TypeError: Einstellung, die nicht als Text geht)
            pass

    def hole(self, item):
        if self.dir is None:                                 # kein Platz fuer Zwischendateien: das Fenster baut die Kacheln selbst
            return False
        ende = self.proc is None or self.proc.poll() is not None              # (vor dem Nachsehen, sonst fehlte die letzte Form)
        try:
            with open('%s.%d' % (self.aus, self.nr[id(item)]), encoding='utf-8') as f:
                text = f.read()
        except OSError:
            return False if ende else None
        try:
            return sc.Obj.from_dict(json.loads(text)) if text else False
        except Exception:  # noqa
            return False

    def zu(self):
        from . import tmpdir
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
        self.proc = None
        tmpdir.weg(self.dir)
