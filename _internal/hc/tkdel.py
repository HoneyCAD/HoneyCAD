# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Tk-Variablen, -Bilder und -Schriften raeumt immer der Hauptfaden weg (0.190.0).

Pythons Speicherbereinigung laeuft in dem Faden, der gerade etwas anlegt. Findet sie in einem Rechenfaden die Reste eines geschlossenen
Fensters, ruft deren __del__ von dort Tk - und wartet, bis der Hauptfaden die Bitte bearbeitet. Wartet der gerade auf den Rechenfaden
(join, kerne.map_ordered), stehen beide fuer immer (nachgestellt in tests/test_speichern_nebenher.py). Darum werden solche Reste hier
nur vorgemerkt; clear() ruft das Programm alle 2 s (startmenu._auto_tick)."""
import collections
import threading
import tkinter
import tkinter.font

LATER = collections.deque()
FENSTER = []


def halten(app):
    """Den Tcl-Interpreter eines Hauptfensters nie freigeben: faende die Speicherbereinigung ihn nach dem Schliessen in einem Rechenfaden,
    bricht Tcl das ganze Programm ab ("Tcl_AsyncDelete: async handler deleted by the wrong thread", 0.191.0)"""
    FENSTER.append(app.tk)


def _guard(cls):
    old = cls.__del__
    if hasattr(old, '_hc_old'):
        return

    def __del__(self):
        try:
            haupt = threading.current_thread() is threading.main_thread()
        except AttributeError:                       # Programmende: Python hat seine Module schon geleert, Tk ist weg
            return
        if haupt:
            old(self)
        else:
            LATER.append((old, self))
    __del__._hc_old = old
    cls.__del__ = __del__


def install():
    for c in (tkinter.Variable, tkinter.Image, tkinter.font.Font):
        _guard(c)
    try:
        from PIL import ImageTk
    except ImportError:
        return
    for c in (ImageTk.PhotoImage, ImageTk.BitmapImage):
        _guard(c)


def clear():
    """Vorgemerktes wegraeumen (nur im Hauptfaden)"""
    while LATER:
        old, o = LATER.popleft()
        try:
            old(o)
        except Exception:   # noqa - Fenster schon zu
            pass
