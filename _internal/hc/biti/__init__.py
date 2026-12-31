# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee, kurz Biti - die kleine Rechensprache von HoneyCAD fuer Rechnungen ueber sehr viele Dreiecke, Punkte oder Kanten: klingt suess
und ist fleissig wie eine Biene.

Quellen: hc/biti/kerne/*.biti; uebersetzt von tools/biti/bauen.py nach libs/hc_biti.dll. Ohne DLL rechnet numpy dasselbe (bitgleich).
Beschreibung, Vergleichsmessungen und Plan: 00_Learning/."""
from .lauf import alle, dll, kern, laden          # noqa: F401
from .leser import BitiFehler                     # noqa: F401
