# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rechenkerne (0.143.0): EIN gemeinsamer Thread-Pool für numpy-lastige Rechenteile, die die Python-Sperre freigeben.

Nutzer 2026-12-15: „Grundsätzlich sollten wir alle rechenkerne nutzen die wir zur verfügung haben. Mit meinem i7 13700KF habe ich
genug kerne. Wäre schade nur einen oder wenige zu nutzen.“

Regeln: Ergebnisse bleiben bitgleich - jede Aufgabe rechnet ihren Teil genau wie vorher und schreibt nur in ihren eigenen
Ausschnitt, die Reihenfolge der Ergebnisse ist fest. Reine Python-Schleifen und OCP (hält die Sperre) gewinnen hier nichts; dafür
braucht es Prozesse. Aufrufe aus einer Pool-Aufgabe heraus laufen der Reihe nach (sonst könnten sich verschachtelte Aufgaben
gegenseitig blockieren, wenn alle Fäden auf Unteraufgaben warten)."""
import os
import threading

PREFIX = 'hc-kern'
_POOL = None
_LOCK = threading.Lock()


def anzahl():
    """Zahl der Fäden: alle logischen Kerne (i7-13700KF: 24)."""
    return max(1, os.cpu_count() or 1)


def pool():
    global _POOL
    if _POOL is None:
        with _LOCK:
            if _POOL is None:
                from concurrent.futures import ThreadPoolExecutor
                _POOL = ThreadPoolExecutor(max_workers=anzahl(), thread_name_prefix=PREFIX)
    return _POOL


def _inside():
    return threading.current_thread().name.startswith(PREFIX)


def map_ordered(fn, items):
    """fn auf jeden Eintrag, auf allen Kernen; Ergebnisse in der Reihenfolge der Einträge. Ein Fehler kommt beim Aufrufer an."""
    items = list(items)
    if len(items) <= 1 or anzahl() <= 1 or _inside():
        return [fn(x) for x in items]
    return list(pool().map(fn, items))


def rows(fn, n, min_rows=20000):
    """fn(a, b) für Zeilenblöcke [a, b) von n Zeilen auf allen Kernen - fn schreibt nur in seine eigenen Zeilen.
    Unter 2 * min_rows Zeilen der Reihe nach (der Pool kostet sonst mehr als er bringt)."""
    n = int(n)
    if n <= 0:
        return
    k = min(anzahl(), n // max(1, min_rows))
    if k < 2 or _inside():
        fn(0, n)
        return
    step = -(-n // k)
    map_ordered(lambda a: fn(a, min(n, a + step)), range(0, n, step))
