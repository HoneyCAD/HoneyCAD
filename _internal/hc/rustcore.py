# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Anbindung des Rust-Moduls hc_rust (schnelle Rechenkerne, Quelle in rust/hc_rust, bauen mit python rust/build_rust.py).

Fehlt das Modul (nicht gebaut, falsche Python-Version) oder ist die Umgebungsvariable HC_NO_RUST=1 gesetzt, rechnen die
Python-Fassungen wie bisher - HoneyCAD laeuft immer, nur langsamer. Die Tests vergleichen beide Wege."""
import os
import sys

_libs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs')
if os.path.isdir(_libs) and _libs not in sys.path:
    sys.path.append(_libs)

R = None
ERROR = ''
if os.environ.get('HC_NO_RUST', '') not in ('1', 'true', 'ja'):
    try:
        import hc_rust as R          # noqa: N812
    except Exception as e:           # noqa
        R = None
        ERROR = repr(e)
else:
    ERROR = 'HC_NO_RUST gesetzt'


def available():
    return R is not None


def info():
    return ('Rust-Kerne aktiv (hc_rust %s)' % R.version()) if R is not None else ('Rust-Kerne aus (%s)' % (ERROR or 'nicht gebaut'))
