# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Lange Rechnungen mit Fortschritt und Abbrechen (seit 0.119.0, Nutzer: "Wäre schön, wenn man unten links sehen könnte, wie weit
das ganze ist. Evtl. sogar einen abbrechen button dort").

Die Rechnung selbst laeuft in einem Hilfsprozess (hc.brep / hc.ballround); das Programm wartet in einer Schleife auf ihn. In
dieser Schleife ruft es tick() auf: hoechstens alle 0,1 s wird dann die Anzeige erneuert (Ladebalken, Text) - und das Fenster
bleibt bedienbar, damit der Knopf "Abbrechen" wirkt. Wurde abgebrochen, liefert tick() True: der Wartende beendet den
Hilfsprozess und wirft Cancelled. Cancelled erbt NICHT von Exception, damit es durch die vielen "except Exception" der
Rechenwege (Rueckfall auf andere Verfahren) bis zum Aufrufer durchlaeuft, der den alten Stand wiederherstellt.

Ohne begin() (Tests, MCP, Hilfsprozess) tut tick() nichts und liefert False."""
import time


class Cancelled(BaseException):
    """Der Nutzer hat die Rechnung abgebrochen."""


_S = dict(active=False, can=False, cancel=False, last=0.0, fn=None, t0=0.0, frac=0.0, text='')


def begin(fn, cancellable=True):
    """Lange Rechnung beginnt. fn(frac 0..1 oder None, Text, Sekunden seit Beginn) erneuert die Anzeige."""
    _S.update(active=True, can=bool(cancellable), cancel=False, last=0.0, fn=fn, t0=time.perf_counter(), frac=0.0, text='')


def end():
    _S.update(active=False, can=False, cancel=False, fn=None)


def active():
    return bool(_S['active'])


def seit():
    """Sekunden seit Beginn der laufenden Rechnung (0, wenn keine laeuft)"""
    return time.perf_counter() - _S['t0'] if _S['active'] else 0.0


def cancellable():
    return bool(_S['active'] and _S['can'])


def request_cancel():
    """Knopf "Abbrechen" (oder Esc): die laufende Rechnung soll enden."""
    if _S['active'] and _S['can']:
        _S['cancel'] = True


def cancelled():
    return bool(_S['active'] and _S['cancel'])


def tick(frac=None, text=None, force=False):
    """Aus einer Warteschleife: Anzeige erneuern (hoechstens alle 0,1 s). frac/text None = wie zuletzt.
    -> True, wenn abgebrochen werden soll."""
    if not _S['active']:
        return False
    if frac is not None:
        _S['frac'] = max(_S['frac'], min(1.0, max(0.0, float(frac))))      # der Balken laeuft nie zurueck
    if text:
        _S['text'] = str(text)
    now = time.perf_counter()
    if force or now - _S['last'] >= 0.1:
        _S['last'] = now
        fn = _S['fn']
        if fn is not None:
            try:
                fn(_S['frac'], _S['text'], now - _S['t0'])
            except Cancelled:
                raise
            except Exception:  # noqa
                pass
    return bool(_S['cancel'])


def check():
    """Wie tick(), wirft aber gleich Cancelled, wenn abgebrochen wurde."""
    if tick():
        raise Cancelled()
