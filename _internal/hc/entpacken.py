# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Gepackte Programmdateien beim ersten Start auspacken (seit 0.166.2).

GitHub nimmt keine Datei ueber 100 MB an; llvmlite.dll (numba) hat 120 MB. Im Repo liegt sie deshalb gepackt als llvmlite.dll.zip
(41 MB) am selben Platz. Wer das Repo herunterlaedt und HoneyCAD.exe startet, bekommt sie hier in etwa einer halben Sekunde ausgepackt.
Im Release-ZIP ist die Datei schon fertig - dann passiert nichts. Nur Standardbibliothek, laeuft vor allem anderen."""
import os
import shutil
import sys
import zipfile

PACKED = ('llvmlite/binding/llvmlite.dll',)


def unpack(base=None):
    """-> Liste der frisch ausgepackten Dateien. Wirft nie: klappt es nicht (Ordner schreibgeschuetzt, Platte voll, Datei beschaedigt),
    startet HoneyCAD trotzdem, nur ohne den schnellen Rechenteil."""
    base = base or getattr(sys, '_MEIPASS', None)
    done = []
    for rel in PACKED if base else ():
        dst = os.path.join(base, *rel.split('/'))
        if os.path.exists(dst) or not os.path.exists(dst + '.zip'):
            continue
        tmp = '%s.%d.tmp' % (dst, os.getpid())
        try:
            with zipfile.ZipFile(dst + '.zip') as z, z.open(os.path.basename(dst)) as a, open(tmp, 'wb') as b:
                shutil.copyfileobj(a, b, 1 << 20)               # prueft am Ende die Pruefsumme (sonst BadZipFile)
            os.replace(tmp, dst)                                # erst fertig an seinen Platz: nie eine halbe Datei
            done.append(rel)
        except Exception:   # noqa - auch: ein zweites HoneyCAD war schneller und benutzt die Datei schon
            pass
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
    return done
