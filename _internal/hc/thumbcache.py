# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zwischenspeicher fuer die Kachelbilder der Bibliothek (seit 0.94.0).

Bis 0.93.0 wurden beim Start alle Formen der Bibliothek (auch die Generatoren in den Ordnern: Kettengeflecht, Zahnraeder ...) gebaut
und gezeichnet, nur um ihr Kachelbild zu bekommen - gemessen 13 s, davon 9 s fuer fuenf Kettengeflechte. Die Bilder aendern sich aber
nur, wenn sich das Programm aendert. Darum liegen sie jetzt als PNG in EINER Datei neben den Einstellungen (vorschaubilder.cache,
ein ZIP). Ein Bild gilt nur fuer genau diesen Stand des Programms (Pruefsumme ueber alle hc/*.py), diese Form, Farbe, Groesse und
diesen Hintergrund - aendert sich etwas davon, wird es neu gezeichnet. Fehlt die Datei oder ist sie kaputt, wird alles neu gebaut
(wie frueher); nichts haengt davon ab.
"""
import hashlib
import os
import zipfile

NAME = 'vorschaubilder.cache'
_STAND = None
THUMB_VERSION = 1          # hochzaehlen, wenn sich das Aussehen der Kacheln aendert, ohne dass sich eine Form-Datei aendert
#                            (ui._thumb_obj, Kamera und Zeichnen der Kacheln in ui._render_thumbs)

# Dateien, die keine Form bestimmen (Oberflaeche, Zeichnung, Verlauf, MCP, Texte, Versionsnummer ...). Aendern sie sich, bleiben
# Kachelbilder und zwischengespeicherte Gruppen-Netze gueltig (seit 0.112.6 - vorher machte JEDE Aenderung, schon die Versions-
# nummer, alle Bilder ungueltig: erster Start nach jedem Update 9 s statt 2,6 s). tests/test_startspeed.py verfolgt, welche
# Dateien beim Bau der Kacheln und beim Laden von Gruppen wirklich laufen, und meldet, wenn hier eine davon steht.
NOT_SHAPE = frozenset((
    'aboutwin.py', 'aero.py', 'alongmode.py', 'bendmode.py', 'bigtext.py', 'chainmode.py', 'deformmode.py', 'direct.py', 'dockmode.py', 'drawing.py', 'drawingmode.py', 'fontpicker.py',
    'glrender.py', 'historymode.py', 'histstore.py', 'hollowmode.py', 'i18n.py', 'i18n_en2.py', 'mascot.py', 'mcpserver.py',
    'mcptools.py', 'mcpui.py', 'mechmode.py', 'mirrormode.py', 'moldgen.py', 'moldmode.py', 'negmold.py', 'negmoldmode.py', 'negseal.py', 'stallrec.py', 'colorplate.py', 'colorplatemode.py', 'texcolor.py', 'paintguide.py', 'paints.py',
    'pick.py', 'present.py', 'preview3d.py', 'printers.py', 'ruler.py', 'selbox.py', 'setup_pakete.py', 'signmode.py',
    'smoothcam.py', 'splash.py', 'startmenu.py', 'svgdialog.py', 'svggendialog.py',
    'techdraw.py', 'textmode.py', 'ui.py', 'updatemode.py', 'updater.py', 'valvemode.py', 'vasemode.py', 'version.py', 'viewcube.py', 'worker.py'))


def stand():
    """Pruefsumme ueber die Form-Dateien des Programms (hc/*.py ohne NOT_SHAPE) und THUMB_VERSION. Laesst sich der Ordner nicht
    lesen: die Versionsnummer."""
    global _STAND
    if _STAND is None:
        h = hashlib.sha1(('THUMB_VERSION %d' % THUMB_VERSION).encode('utf-8'))
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            names = sorted(n for n in os.listdir(here) if n.endswith('.py') and n not in NOT_SHAPE)
            if not names:
                raise OSError('keine Quelltexte')
            for n in names:
                with open(os.path.join(here, n), 'rb') as f:
                    h.update(n.encode('utf-8'))
                    h.update(f.read().replace(b'\r\n', b'\n'))      # Zeilenenden duerfen nichts aendern (Kopie in die EXE)
        except OSError:
            from .version import VERSION
            h = hashlib.sha1(('Version ' + VERSION).encode('utf-8'))
        _STAND = h.hexdigest()[:16]
    return _STAND


def key(*parts):
    """Name eines Bildes aus allem, wovon es abhaengt (Form, Einstellungen, Farbe, Hintergrund, Groesse ...)."""
    return hashlib.sha1(repr(parts).encode('utf-8')).hexdigest()[:24]


_SHARED = {}


def _sig(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def shared(path):
    """EIN Zwischenspeicher je Datei (Kacheln und Startmenue-Bild schreiben in dieselbe Datei). Hat sich die Datei seit dem Lesen
    bzw. Schreiben auf der Platte geaendert (geloescht, beschaedigt, von anderswo geschrieben), wird sie neu gelesen."""
    c = _SHARED.get(path)
    if c is None or (not c.dirty and _sig(path) != c.sig):
        c = _SHARED[path] = Cache(path)
    return c


class Cache:
    """Bilder (PNG als Bytes) unter ihrem Namen. Nur Eintraege dieses Programmstands bleiben erhalten."""

    def __init__(self, path):
        self.path = path
        self.pre = stand() + '/'
        self.data = {}
        self.dirty = False
        self.sig = _sig(path)
        try:
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.startswith(self.pre):
                        self.data[n[len(self.pre):]] = z.read(n)
                    else:
                        self.dirty = True                           # Bilder eines aelteren Stands: beim Speichern wegwerfen
        except (OSError, zipfile.BadZipFile, KeyError, EOFError, ValueError):
            self.data = {}

    def get(self, k):
        return self.data.get(k)

    def put(self, k, png):
        self.data[k] = png
        self.dirty = True

    def save(self):
        """Nur schreiben, wenn sich etwas geaendert hat; erst in eine zweite Datei, dann austauschen (nie halb geschrieben)."""
        if not self.dirty:
            return False
        tmp = self.path + '.neu'
        try:
            with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_STORED) as z:
                for k in sorted(self.data):
                    z.writestr(self.pre + k, self.data[k])
            os.replace(tmp, self.path)
            self.dirty = False
            self.sig = _sig(self.path)
            return True
        except OSError:                                             # Ordner schreibgeschuetzt: dann eben ohne Zwischenspeicher
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
