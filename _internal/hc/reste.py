# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Reste frueherer Versionen neben der EXE wegraeumen (beim Start, nur Standardbibliothek). Bis 0.190.1 packte diese Datei auch die
llvmlite.dll der Fassung auf GitHub aus; seit HoneyCAD ohne numba auskommt, gibt es keine Datei ueber 100 MB mehr."""
import os
import sys


def old_files(base=None):
    """Nach einem Update: ChangeLog.txt heisst seit 0.179.0 ChangeLog_DE.txt / ChangeLog_EN.txt - die alte Datei bliebe sonst neben der EXE
    liegen. Geloescht wird nur HoneyCADs eigene, und nur, wenn beide neuen da sind. -> True, wenn sie weg ist"""
    base = base or (os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    p = os.path.join(base, 'ChangeLog.txt')
    try:
        if os.path.isfile(p) and all(os.path.isfile(os.path.join(base, 'ChangeLog_%s.txt' % k)) for k in ('DE', 'EN')):
            with open(p, encoding='utf-8', errors='replace') as f:
                own = f.read(11) == 'HoneyCAD - '
            if own:
                os.remove(p)
                return True
    except OSError:                                              # schreibgeschuetzt, gerade offen: bleibt liegen, schadet nicht
        pass
    return False
