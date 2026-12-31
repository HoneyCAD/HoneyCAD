# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rechen-Hilfsprozess: HoneyCAD startet sich selbst ohne Fenster, um eine lange Rechnung mit Zeitgrenze auszufuehren
(eine laufende Rechnung der Geometrie-Bibliothek laesst sich im selben Prozess nicht abbrechen).

Aufruf:  honeycad --hc-worker <Aufgabe> <Eingabedatei> <Ausgabedatei>     (als Skript: python honeycad.py --hc-worker ...)
Aufgaben: addon (Hilfsprozess eines Add-ons), ballround (Kantenabrundung zusammengefuegter Koerper, siehe hc.ballround), rollball (Rollkugel fuer einzelne Koerper, siehe
hc.rollball), netzrund / netzkette / netzalt (Kantenabrundung eines ganzen Netzes, siehe hc.netzrund), brep / brepd (exakte Rundung, siehe hc.brep), kacheln (Formen fuer
die Kachelbilder der Bibliothek, siehe hc.kachelbau), vorab (grosse Gruppen verschneiden, siehe hc.vorab), rechner (rechnet fuer ein offenes Fenster,
siehe hc.rechner).
Wer einen Hilfsprozess startet, ruft gleich danach binde(proc): Er endet dann mit dem Programm, auch wenn das abstuerzt. Zwischendateien: hc.tmpdir."""
import os
import sys

_JOB = [None]              # Windows-Job-Objekt mit allen Hilfsprozessen dieses Programms (None = noch keins, 0 = geht hier nicht)


def _job():
    """Ein Job-Objekt, das seine Prozesse beendet, sobald sein letzter Verweis zugeht (KILL_ON_JOB_CLOSE). Den haelt nur dieses Programm:
    Windows schliesst ihn, wenn es endet, auch nach einem Absturz oder dem Beenden im Task-Manager."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)

    class Basic(ctypes.Structure):
        _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
                    ('LimitFlags', wintypes.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
                    ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]

    class Ext(ctypes.Structure):
        _fields_ = [('Basic', Basic), ('Io', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = k32.CreateJobObjectW(None, None)                  # (nicht vererbbar: kein Hilfsprozess haelt ihn mit offen)
    inf = Ext()
    inf.Basic.LimitFlags = 0x2000                           # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not job or not k32.SetInformationJobObject(job, 9, ctypes.byref(inf), ctypes.sizeof(inf)):
        return 0
    return k32, job


def geduldig(f, *a, **k):
    """f(...) auf eine Datei, die eben ein anderer Prozess geschrieben hat. Ein Virenscanner haelt sie manchmal noch einen Augenblick fest,
    Windows meldet dann „Zugriff verweigert“ (gemessen: 4 von 597 Auftraegen, bis 10 ms): bis zu 3 s lang noch einmal versuchen"""
    import time
    ende = time.monotonic() + 3.0
    while True:
        try:
            return f(*a, **k)
        except PermissionError:
            if time.monotonic() > ende:
                raise
            time.sleep(0.004)


def binde(proc):
    """Den eben gestarteten Hilfsprozess (subprocess.Popen) an dieses Programm binden (0.171.1). -> True, wenn es ging. Nur Windows."""
    if os.name != 'nt' or proc is None:
        return False
    try:
        if _JOB[0] is None:
            _JOB[0] = _job()
        if not _JOB[0]:
            return False
        k32, job = _JOB[0]
        return bool(k32.AssignProcessToJobObject(job, int(proc._handle)))
    except Exception:  # noqa - dann laeuft er eben ungebunden wie frueher
        return False


def beenden():
    """Alle gebundenen Hilfsprozesse sofort beenden (Programmende, damit ihre Zwischendateien frei sind - hc.tmpdir)"""
    if _JOB[0]:
        import ctypes
        k32, job = _JOB[0]
        k32.TerminateJobObject(ctypes.c_void_p(job), 1)


def main(args):
    """args = [Aufgabe, Eingabe, Ausgabe] -> Rueckgabewert des Prozesses."""
    sys.setrecursionlimit(20000)
    libs = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'libs')
    if os.path.isdir(libs) and libs not in sys.path:        # Pakete neben dem Programm (wie hc.csg)
        sys.path.append(libs)
    if len(args) != 3:
        return 2
    job, fin, fout = args
    from . import tmpdir
    tmpdir.hilfe(fin)                                       # Zwischendateien in den Ordner des Auftrags (seit 0.186.4)
    try:
        if job == 'ballround':
            from . import ballround
            ballround._cli(fin, fout)
            return 0
        if job == 'rollball':
            from . import rollball
            rollball._cli(fin, fout)
            return 0
        if job == 'netzrund':                               # Kantenabrundung eines ganzen Netzes (seit 0.185.1)
            from . import netzrund
            netzrund._cli_suche(fin, fout)
            return 0
        if job == 'netzkette':
            from . import netzrund
            netzrund._cli(fin, fout)
            return 0
        if job == 'netzalt':
            from . import netzrund
            netzrund._cli_alt(fin, fout)
            return 0
        if job == 'kacheln':                                # Formen fuer die Kachelbilder (seit 0.191.0)
            from . import kachelbau
            kachelbau._cli(fin, fout)
            return 0
        if job == 'vorab':                                  # grosse Gruppen verschneiden, das Fenster wartet bedienbar (seit 0.191.0)
            from . import vorab
            vorab._cli(fin, fout)
            return 0
        if job == 'rechner':                                # rechnet fuer ein offenes Fenster, Auftraege von der Standardeingabe (seit 0.191.0)
            from . import rechner
            return rechner.serve(fin)
        if job == 'recon':                                  # parametrischer Import (seit 0.177.0)
            from . import reconstruct
            reconstruct._cli(fin, fout)
            return 0
        if job == 'brep':
            from . import brep
            brep._cli(fin, fout)
            return 0
        if job == 'addon':                                  # Dauer-Hilfsprozess eines Add-ons: farm.py im Ordner fin (seit 0.177.0)
            from . import addons
            return addons.serve(fin)
        if job == 'brepd':                                  # Dauer-Hilfsprozess: Auftraege von der Standardeingabe
            from . import brep
            return brep.serve()
    except Exception:  # noqa
        return 1
    return 2
