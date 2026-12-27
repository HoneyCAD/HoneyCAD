# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zwischendateien (seit 0.186.4): alle in EINEM Ordner im Programmordner, "_temp" - nicht mehr in %TEMP%, wo sie liegen blieben, wenn ein
Hilfsprozess abgebrochen wurde oder das Programm abstuerzte (beim Nutzer ueber 20 000 Ordner).

Jeder Programmlauf hat darin einen eigenen Ordner mit einer Datei "aktiv", die er offen haelt: Windows laesst sie erst loeschen, wenn das
Programm zu Ende ist, auch nach einem Absturz. Aufgeraeumt wird dreimal: sofort nach jeder Rechnung (weg), beim Beenden (ende) und beim naechsten
Start (raeume: Reste von Laeufen, die nicht mehr laufen, und was aeltere Fassungen in %TEMP% liegen liessen).

    p = tmpdir.neu('hc_brep_')     neuer Ordner        tmpdir.weg(p)     wieder entfernen (Datei oder Ordner)

Laesst sich der Programmordner nicht beschreiben, ist es %TEMP%\\HoneyCAD. HC_TEMP = anderer Ort (Tests)."""
import atexit
import os
import re
import shutil
import sys
import tempfile
import threading
import time

NAME = '_temp'
AKTIV = 'aktiv'
LANG = 150                   # laengerer Programmpfad: lieber %TEMP%, sonst wird der Pfad der Dateien zu lang fuer Windows
TAG = 86400.0
# Reste aelterer Fassungen in %TEMP%: genau diese Namen (tempfile haengt acht Zeichen an), nur Dateien dieser Arten darin
ALT = re.compile(r'hc_(brep|ball|roll|netz|side|recon|sep)_[a-z0-9_]{8}(\.stl)?')
ALT_ARTEN = ('.json', '.npz', '.npy', '.log', '.done', '.brep', '.stl', '.pickle', '.pkl', '.p', '.t', '.neu', '.bestes')

_SYSTEM = tempfile.gettempdir()                             # (vor start(), das den Ort fuer das ganze Programm umstellt)
_SCHUTZ = threading.RLock()
_STAND = dict(lauf=None, schloss=None, eigen=False)         # Ordner dieses Laufs, seine offene Datei, selbst angelegt?
_REST = []                                                  # noch gesperrt: spaeter noch einmal
_FADEN = [None]


def _orte():
    """Wo der Ordner liegen darf, der beste Ort zuerst"""
    if os.environ.get('HC_TEMP'):
        return [os.environ['HC_TEMP']]
    app = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return ([os.path.join(app, NAME)] if len(app) <= LANG else []) + [os.path.join(_SYSTEM, 'HoneyCAD')]


def _anlegen(wo, vorn):
    while True:
        p = os.path.join(wo, vorn + os.urandom(4).hex())
        try:
            os.mkdir(p)                                     # (nicht mkdtemp: das sperrt den Ordner fuer andere Windows-Konten)
            return p
        except FileExistsError:
            pass


def ordner():
    """Der Ordner dieses Programmlaufs (beim ersten Mal angelegt)"""
    with _SCHUTZ:
        p = _STAND['lauf']
        if p and os.path.isdir(p):
            return p
        for wo in _orte():
            for _ in range(3):                              # (ein anderes HoneyCAD, das gerade endet, darf den leeren Ordner entfernen)
                try:
                    os.makedirs(wo, exist_ok=True)
                    p = _anlegen(wo, '%d_' % os.getpid())
                    _STAND.update(lauf=p, schloss=open(os.path.join(p, AKTIV), 'w'), eigen=True)
                    os.environ['HC_TEMP_LAUF'] = p          # fuer die Hilfsprozesse (hilfe)
                    atexit.unregister(ende)
                    atexit.register(ende)
                    return p
                except OSError:
                    continue
        return _SYSTEM


def hilfe(fin='-'):
    """Im Hilfsprozess (hc.worker): Was hier entsteht, kommt in den Ordner des Auftrags. Den entfernt, wer den Auftrag gegeben hat - auch
    wenn dieser Prozess mitten in der Arbeit beendet wird."""
    p = os.path.dirname(os.path.abspath(fin)) if os.path.isfile(fin) else os.environ.get('HC_TEMP_LAUF')
    if p and os.path.isdir(p) and not _STAND['eigen']:
        _STAND['lauf'] = os.environ['HC_TEMP_LAUF'] = tempfile.tempdir = p


def neu(vorn):
    """Neuer leerer Ordner fuer Zwischendateien -> Pfad"""
    return _anlegen(ordner(), vorn)


def datei(vorn, art):
    """Pfad fuer eine neue Zwischendatei (noch nicht angelegt)"""
    return os.path.join(ordner(), vorn + os.urandom(4).hex() + art)


def _loesche(p):
    if os.path.isdir(p):
        shutil.rmtree(p, ignore_errors=True)
    else:
        try:
            os.remove(p)
        except OSError:
            pass
    return not os.path.lexists(p)


def weg(p):
    """Ordner oder Datei entfernen. Windows gibt Dateien eines eben beendeten Prozesses erst einen Moment spaeter frei: Dann wird es im
    Hintergrund wiederholt, das Fenster wartet nicht darauf."""
    if not p or _loesche(p):
        return
    with _SCHUTZ:
        _REST.append(p)
        if _FADEN[0] is None or not _FADEN[0].is_alive():
            _FADEN[0] = threading.Thread(target=_nachher, daemon=True)
            _FADEN[0].start()


def _nachher():
    for i in range(60):
        time.sleep(0.05 if i < 20 else 0.25)
        with _SCHUTZ:
            offen = list(_REST)
        fort = [p for p in offen if _loesche(p)]
        with _SCHUTZ:
            _REST[:] = [p for p in _REST if p not in fort]
            if not _REST:
                _FADEN[0] = None
                return


def start(warte=8.0):
    """Beim Programmstart: Auch was Pakete und Add-ons mit tempfile anlegen, landet im eigenen Ordner. Reste frueherer Laeufe werden etwas
    spaeter im Hintergrund entfernt."""
    try:
        p = ordner()
        if _STAND['eigen']:
            tempfile.tempdir = p
        t = threading.Timer(warte, raeume)
        t.daemon = True
        t.start()
    except Exception:  # noqa - ohne eigenen Ordner geht es auch
        pass


def ende():
    """Beim Programmende: Hilfsprozesse beenden, den eigenen Ordner entfernen"""
    p = _STAND['lauf']
    if not p or not _STAND['eigen']:
        return
    try:
        from . import worker
        worker.beenden()
    except Exception:  # noqa
        pass
    if tempfile.tempdir == p:
        tempfile.tempdir = _SYSTEM
    try:
        _STAND['schloss'].close()
    except OSError:
        pass
    _STAND.update(lauf=None, schloss=None, eigen=False)
    for _ in range(60):                                     # (hoechstens 3 s; was dann noch steht, entfernt der naechste Start)
        if _loesche(p):
            break
        time.sleep(0.05)
    _leer(os.path.dirname(p))


def _leer(wo):
    try:
        os.rmdir(wo)                                        # nur, wenn nichts mehr darin ist
    except OSError:
        pass


def _tot(p):
    """Gehoert dieser Ordner zu einem Lauf, der nicht mehr laeuft?"""
    a = os.path.join(p, AKTIV)
    try:
        os.remove(a)
        return True
    except FileNotFoundError:
        try:
            return time.time() - os.path.getmtime(p) > 60.0     # (sonst legt ihn vielleicht gerade jemand an)
        except OSError:
            return False
    except OSError:
        return False


def raeume(alt=True):
    """Reste entfernen: Laeufe, die nicht mehr laufen, und (alt) was Fassungen bis 0.186.3 in %TEMP% liegen liessen. -> Anzahl"""
    n = 0
    for wo in dict.fromkeys(_orte() + [os.path.join(_SYSTEM, 'HoneyCAD')]):
        try:
            z = [e.path for e in os.scandir(wo) if e.is_dir(follow_symlinks=False) and re.fullmatch(r'\d+_[0-9a-f]{8}', e.name)]
        except OSError:
            continue
        for p in z:
            if p != _STAND['lauf'] and _tot(p):
                n += _loesche(p)
        _leer(wo)
    if alt:
        try:
            z = [e for e in os.scandir(_SYSTEM) if ALT.fullmatch(e.name)]
        except OSError:
            z = []
        for e in z:
            try:
                if time.time() - e.stat(follow_symlinks=False).st_mtime > TAG and _nur_eigenes(e):
                    n += _loesche(e.path)
                    time.sleep(0.001)                       # (Zehntausende Ordner: das Programm soll nichts davon merken)
            except OSError:
                pass
    return n


def _nur_eigenes(e):
    if e.is_symlink() or not e.is_dir(follow_symlinks=False):
        return e.name.endswith('.stl') and not e.is_symlink()
    for x in os.scandir(e.path):
        if x.is_dir(follow_symlinks=False):
            if not ALT.fullmatch(x.name) or not _nur_eigenes(x):
                return False
        elif not x.name.endswith(ALT_ARTEN):
            return False
    return True
