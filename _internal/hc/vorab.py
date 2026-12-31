# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Große Gruppen verschneiden, ohne dass das Fenster steht (seit 0.191.0).

Ein Projekt mit vielen großen Farblagen wird beim allerersten Öffnen neu verschnitten: 10 s auf 24 Kernen, 40 s auf vier schwachen. Die Rechnung
hält Pythons Sperre fest, ein zweiter Faden hilft darum nicht. Ein Hilfsprozess rechnet dasselbe wie das Programm und legt die Netze in den
Zwischenspeicher (hc.netzcache); danach macht das Fenster ganz normal weiter und findet sie dort. Klappt etwas nicht, rechnet das Fenster
wie früher selbst - falsch werden kann hier also nichts.

    a = projekt(pfad, daten)  oder  schnitt(name, ...)     -> Auftrag, wenn es sich lohnt, sonst None
    while a.laeuft(): ... a.anteil()                       (die Schleife dazu: ui._vorab)
    a.zu()"""
import json
import math
import os
import subprocess
import sys
import time

import numpy as np

AB = 2.0                   # s: ab so viel geschätzter Rechenzeit; der Hilfsprozess selbst kostet rund eine Sekunde
AB_STILL = 0.3             # s: wenn niemand darauf wartet (Vorschaubilder im Startmenü)


class Spaeter(Exception):
    """Aus load_scene(vorher): Ein Hilfsprozess rechnet noch, danach noch einmal lesen"""


def sekunden(dreiecke, teile=9, toleranz=0):
    """Grobe Rechenzeit, gemessen auf 24 Kernen (auf vier dauert es gut dreimal so lang): 29 Farblagen mit 1.1 Mio. Dreiecken verschneiden 4.6 s,
    ein Körper mit Loch und 0.9 Mio. Dreiecken 0.4 s; Toleranz 30 bis 170 us je Dreieck. toleranz = Dreiecke der Teile, die eine haben"""
    from . import kerne
    return (dreiecke * (4e-6 if teile > 2 else 1e-6) + toleranz * 6e-5) * 16.0 / min(16, max(1, kerne.anzahl()))


# ---------------------------------------------------------------- was ist zu rechnen?
def _dreiecke(d):
    """Dreiecke eines Teils laut seiner Beschreibung (ohne es zu bauen)"""
    n = len(d['mesh_f32']) // 48 if 'mesh_f32' in d else len(d.get('mesh') or ())
    if d.get('kind') == 'group':
        n += sum(_dreiecke(c) for c in d.get('children') or ())
    return n


def offene(L):
    """Gruppen, deren Netz nicht im Zwischenspeicher liegt, innere zuerst -> [(Beschreibung, geschätzte Sekunden)]"""
    from . import netzcache, offset, scene as sc
    out = []
    for d in L:
        if d.get('kind') != 'group':
            continue
        k = None if (d.get('params') or {}).get('rndg') else sc.gruppen_schluessel(d)      # (vor den Teilen: siehe dort)
        out += offene(d['children'])
        if k and not netzcache.da(k):
            n = [_dreiecke(c) for c in d['children']]
            tol = sum(k for k, c in zip(n, d['children']) if k > offset.HEAVY and offset.clean((c.get('params') or {}).get('offs')) is not None)
            out.append((d, sekunden(sum(n), len(n), tol)))
    return out


def projekt(pfad, daten, ab=None):
    """Gelesene Projektdatei -> Auftrag oder None (ab: Sekunden, statt AB)"""
    s = sum(s for _d, s in offene(daten['objects']))
    return _start(dict(pfad=os.path.abspath(pfad)), s) if s and s >= (AB if ab is None else ab) else None


def schnitt(name, koerper, loecher, farben):
    """Dreiecke, die gleich verschnitten werden (scene._verschneide) -> Auftrag oder None. Das Netz liegt danach als name im Zwischenspeicher"""
    s = sekunden(sum(len(A) for A, _c in koerper + loecher), len(koerper) + len(loecher))
    if s < AB:
        return None

    def schreibe(p):
        with open(p, 'wb') as f:
            for A, ci in koerper + loecher:
                np.save(f, A)
                np.save(f, ci)
    return _start(dict(name=name, koerper=len(koerper), loecher=len(loecher), farben=list(farben)), s, schreibe)


# ---------------------------------------------------------------- der Hilfsprozess
class Auftrag:
    def __init__(self, proc, ordner, aus, gesamt):
        self.proc, self.ordner, self.aus, self.gesamt = proc, ordner, aus, gesamt
        self.t0 = self.t = time.perf_counter()
        self.fertig = self.gerade = 0.0                      # geschätzte Sekunden: fertige Gruppen, laufende Gruppe

    def laeuft(self):
        return self.proc.poll() is None

    def anteil(self):
        """Wie weit ist es (0..1)? Gemeldet wird nur jede fertige Gruppe; dazwischen läuft der Balken nach der Zeit weiter, immer langsamer"""
        try:
            with open(self.aus + '.p', encoding='utf-8') as f:
                fertig, gerade = json.load(f)
            if (fertig, gerade) != (self.fertig, self.gerade):
                self.fertig, self.gerade, self.t = fertig, gerade, time.perf_counter()
        except (OSError, ValueError):
            pass
        if not self.gerade:
            return 0.02
        soll = self.gerade * ((self.t - self.t0) / self.fertig if self.fertig else 1.0)      # (so genau war die Schätzung bisher)
        return min(0.98, (self.fertig + self.gerade * (1.0 - math.exp(-1.3 * (time.perf_counter() - self.t) / max(soll, 0.2)))) / self.gesamt)

    def zu(self):
        from . import csg, netzcache, tmpdir
        if self.laeuft():
            self.proc.kill()
            self.proc.wait()
            netzcache.reste()
        try:
            with open(self.aus + '.r', encoding='utf-8') as f:
                csg.REPAIRS.extend(json.load(f))             # dort geflickte Netzfehler: den Hinweis zeigt das Fenster
        except (OSError, ValueError):
            pass
        tmpdir.weg(self.ordner)
        netzcache.auffrischen()                              # (auch nach „Abbrechen“: was fertig war, bleibt)


def _start(auftrag, gesamt, schreibe=None):
    from . import tmpdir, worker
    d = None
    try:
        d = tmpdir.neu('hc_vorab_')
        if schreibe is not None:
            auftrag['pfad'] = os.path.join(d, 'teile.npy')
            schreibe(auftrag['pfad'])
        fin, fout = os.path.join(d, 'auftrag.json'), os.path.join(d, 'stand')
        with open(fin, 'w', encoding='utf-8') as f:
            json.dump(auftrag, f)
        cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'honeycad.py')])
        proc = subprocess.Popen(cmd + ['--hc-worker', 'vorab', fin, fout], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
        worker.binde(proc)
        return Auftrag(proc, d, fout, gesamt)
    except Exception:  # noqa - dann rechnet das Fenster selbst
        tmpdir.weg(d)
        return None


def _cli(fin, fout):
    """Hilfsprozess (hc.worker, Aufgabe 'vorab'): rechnen und in den Zwischenspeicher legen; fout.p = [fertig, gerade dran] in geschätzten Sekunden"""
    from . import bigtext, csg, netzcache, scene as sc
    with open(fin, encoding='utf-8') as f:
        auftrag = json.load(f)

    def melde(fertig, gerade):
        try:
            with open(fout + '.t', 'w', encoding='utf-8') as f:
                json.dump([fertig, gerade], f)
            os.replace(fout + '.t', fout + '.p')
        except OSError:                                      # wird gerade gelesen
            pass
    if 'name' in auftrag:
        with open(auftrag['pfad'], 'rb') as f:
            L = [(np.load(f), np.load(f)) for _i in range(auftrag['koerper'] + auftrag['loecher'])]
        k = auftrag['koerper']
        melde(0.0, sekunden(sum(len(A) for A, _c in L), len(L)))
        r = csg.netz_ganz(L[:k], L[k:])
        if r is not None:
            netzcache.put(auftrag['name'], r[0], r[1], np.clip(r[2], 0, len(auftrag['farben']) - 1), auftrag['farben'])
        if csg.REPAIRS:
            with open(fout + '.r', 'w', encoding='utf-8') as f:
                json.dump(csg.REPAIRS, f, default=float)
        return
    daten = bigtext.lesen(auftrag['pfad'])
    fertig = 0.0
    sc._SCHLUESSEL['liest'] = True                           # (daten lebt bis zum Ende)
    for d, s in offene(daten['objects']):
        melde(fertig, s)
        sc.Obj.from_dict(d)
        fertig += s
