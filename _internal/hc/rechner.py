# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ein Hilfsprozess, der für ein offenes Fenster rechnet (seit 0.191.0).

Manifold hält beim Rechnen Pythons Sperre fest: Auch wenn ein Faden rechnet, steht das Fenster so lange. Darum rechnet ein zweiter Prozess.
Er startet mit dem Fenster und bleibt, bis es zugeht; ein Auftrag kostet dann nur die Rechnung und wenige ms für den Weg.

    r = Rechner('chainmail')            jeden Auftrag rechnet dort hc.chainmail.auftrag(*daten)
    r.rechne(*daten) -> Ergebnis        wartet darauf (dafür ist der Faden da). Geht es nicht: Keiner - dann rechnet das Fenster selbst
    r.zu()

Daten und Ergebnis dürfen alles enthalten, was sich ablegen lässt, auch Körper und Flächen von Manifold."""
import os
import pickle
import subprocess
import sys
import threading
import time

from . import worker

STARTS = 3                 # so oft wird ein ausgefallener Hilfsprozess neu gestartet, dann nicht mehr


class Keiner(Exception):
    """Der Hilfsprozess kann diesen Auftrag nicht rechnen"""


# ---------------------------------------------------------------- ablegen
def _koerper(V, F, von, zu):
    import manifold3d as mf
    return mf.Manifold(mf.Mesh64(vert_properties=V, tri_verts=F, merge_from_vert=von, merge_to_vert=zu))


def _zerlegt(M):
    """Dieselben Dreiecke. von -> zu: Ecken, die doppelt vorkommen und zusammengehoeren (Figuren aus Dateien; ohne diese Angabe kaeme der
    Koerper leer an). Die Toleranz geht nicht mit: Manifold nimmt sie beim Aufbau nicht an, spaeter gesetzt verschmoelze es Dreiecke."""
    import numpy as np
    m = M.to_mesh64()
    V, F, von, zu = [np.array(q, t, order='C') for q, t in ((m.vert_properties, np.float64), (m.tri_verts, np.uint64),
                                                            (m.merge_from_vert, np.uint64), (m.merge_to_vert, np.uint64))]
    return _koerper, (V[:, :3].copy(), F, von, zu)


def _flaeche(ringe):
    import manifold3d as mf
    return mf.CrossSection(ringe, mf.FillRule.Positive)


def _schreibe(pfad, was):
    """Erst unter anderem Namen, dann umbenannt: wer die Datei sieht, sieht sie ganz"""
    with open(pfad + '.neu', 'wb') as f:
        p = pickle.Pickler(f, 5)
        mf = sys.modules.get('manifold3d')
        if mf is not None:
            p.dispatch_table = {mf.Manifold: _zerlegt, mf.CrossSection: lambda c: (_flaeche, (c.to_polygons(),))}
        p.dump(was)
    worker.geduldig(os.replace, pfad + '.neu', pfad)


def _lies(pfad):
    with worker.geduldig(open, pfad, 'rb') as f:
        r = pickle.load(f)
    try:
        os.remove(pfad)
    except OSError:                                          # (Virenscanner: der Ordner geht am Ende ganz weg)
        pass
    return r


# ---------------------------------------------------------------- im Hilfsprozess
def serve(modul):
    """hc.worker, Aufgabe 'rechner': je Zeile der Standardeingabe die Nummer eines Auftrags, bis sie endet"""
    import importlib
    wo = os.environ['HC_TEMP_LAUF']
    rechne = importlib.import_module('hc.' + modul).auftrag
    for z in sys.stdin:
        nr = z.strip()
        if nr:
            try:
                r = True, rechne(*_lies(os.path.join(wo, nr + '.ein')))
            except Exception as ex:  # noqa - das Fenster rechnet es dann selbst und meldet, was nicht geht
                r = False, repr(ex)
            _schreibe(os.path.join(wo, nr + '.aus'), r)
    return 0


# ---------------------------------------------------------------- im Programm
class Rechner:
    def __init__(self, modul):
        self.modul, self.proc, self.dir = modul, None, None
        self.nr = self.starts = 0
        self.schloss = threading.Lock()                      # ein Auftrag nach dem anderen
        self._start()

    def _start(self):
        from . import tmpdir
        if self.starts >= STARTS:
            return None
        self.starts += 1
        tmpdir.weg(self.dir)
        try:
            self.dir = tmpdir.neu('hc_rechner_')
            cmd = [sys.executable] + ([] if getattr(sys, 'frozen', False) else [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'honeycad.py')])
            p = subprocess.Popen(cmd + ['--hc-worker', 'rechner', self.modul, '-'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=dict(os.environ, HC_TEMP_LAUF=self.dir),
                                 **({'creationflags': 0x08000000} if os.name == 'nt' else {}))
        except (OSError, ValueError):
            return None
        worker.binde(p)
        self.proc = p
        return p

    def rechne(self, *daten):
        with self.schloss:
            p = self.proc
            if p is None or p.poll() is not None:
                p = self._start()
            if p is None:
                raise Keiner('kein Hilfsprozess')
            self.nr += 1
            ort = os.path.join(self.dir, str(self.nr))
            try:
                _schreibe(ort + '.ein', daten)
                p.stdin.write(b'%d\n' % self.nr)
                p.stdin.flush()
                while not os.path.exists(ort + '.aus'):
                    if p.poll() is not None and not os.path.exists(ort + '.aus'):
                        raise Keiner('Hilfsprozess beendet')
                    time.sleep(0.003)
                ok, r = _lies(ort + '.aus')
            except (OSError, ValueError, EOFError, pickle.PickleError) as ex:
                raise Keiner(repr(ex))
            if not ok:
                raise Keiner(r)
            return r

    def zu(self):
        """Hilfsprozess beenden; ein laufender Auftrag endet mit Keiner"""
        from . import tmpdir
        self.starts = STARTS
        p, self.proc = self.proc, None
        if p is not None:
            p.kill()
            p.wait()
            p.stdin.close()
        tmpdir.weg(self.dir)
