# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Ruckel-Rekorder (seit 0.147.0). Nutzer: „Es war eher ein fps einbruch ... markiere mal alle dateien im projekt dann merkst du
den unterschied sofort. Nach dem deselektieren hört das ruckeln auch nicht auf.“ Im Nachbau (Kopie von Projekt und Einstellungen,
maximiert, sanfte Kamera, Add-ons) blieb die Bildrate gleich - also misst das Programm beim Nutzer selbst:

* je Bild der 3D-Ansicht die Zeit (_redraw_main); alle 5 s, wenn der Median ueber BAD_MS liegt, eine Zeile mit Bildrate,
  Auswahl, Ansichtsgroesse, Canvas-Elementen, Speicherbereinigung (gc), Faeden - und dann hoechstens alle PROF_PAUSE Sekunden ein Profil
  der naechsten PROF_FRAMES Bilder (cProfile, die 18 teuersten Funktionen) - so steht da, wo die Zeit hingeht. Das Messen selbst verdoppelt
  die Zeit dieser Bilder: bis 0.190.1 traf es je Minute 30 Bilder, gerade auf langsamen Rechnern;
* hing der Tk-Faden laenger als STALL_S (Luecke im Herzschlag alle 50 ms), danach eine Zeile mit der Dauer. Seit 0.191.0 steht
  darunter auch, WO er hing: ein Faden im Rust-Modul (waechter.rs) schaut nur auf die Uhr und laesst den Tk-Faden waehrend des
  Haengers selbst aufschreiben, in welcher Zeile er steckt (probe). Ein Waechter in Python ging nicht: er loeste die
  Speicherbereinigung aus, die Tk-Variablen im falschen Faden abraeumte („main thread is not in main loop“), und
  faulthandler.dump_traceback_later liess Tests abstuerzen (0xC0000005) bzw. haengen.

Datei: ruckel_protokoll.txt neben einstellungen.json (hoechstens MAX_BYTES, dann neu begonnen). Kostet je Bild eine Zeitmessung."""
import gc
import os
import re
import sys
import threading
import time
from collections import Counter

BAD_MS = 28.0            # Median-Bildzeit, ab der protokolliert wird (35 Bilder/s)
PROF_FRAMES, PROF_PAUSE = 6, 600.0
STALL_S = 0.5
PROBE_AB_MS, PROBE_TAKT_MS = 250, 50     # ab dieser Pause fragt der Waechter nach, so oft (bei langen Haengern seltener)
MAX_BYTES = 2_000_000
EIGEN = re.compile(r'(?:^|[\\/])((?:hc|AddOn)[\\/].+)$')          # Dateien von HoneyCAD, im Quellordner wie in der EXE


class Recorder:
    letzter = None                          # dessen probe() ruft der Waechter

    def __init__(self, app, path):
        self.app, self.path = app, path
        self.times = []                     # (Zeitpunkt, Bildzeit)
        self.last_report = time.perf_counter()
        self.last_prof = 0.0
        self.prof = None
        self.prof_left = 0
        self.hb = time.perf_counter()
        self.stall_logged = False
        self.main_id = threading.get_ident()
        self.state_t = 0.0
        self.proben = []                    # waehrend eines Haengers: Aufrufketten [(Datei, Zeile, Funktion), ...], innen zuerst
        from . import rustcore
        self.R = rustcore.R if hasattr(rustcore.R, 'waechter') else None
        if self.R is not None:
            self.R.waechter(self.probe, PROBE_AB_MS, PROBE_TAKT_MS)
            Recorder.letzter = self

    # ---- Ausgabe
    def write(self, text):
        try:
            if os.path.isfile(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, self.path + '.alt')
            with open(self.path, 'a', encoding='utf-8') as f:
                f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + text.rstrip() + '\n')
        except Exception:   # noqa - der Rekorder darf nie stoeren
            pass

    def state(self):
        a = self.app
        try:
            from .hollowmode import _GC
            gcs = 'gc %s (gehalten %d)' % ('an' if gc.isenabled() else 'AUS', _GC.get('n', 0))
        except Exception:   # noqa
            gcs = 'gc %s' % ('an' if gc.isenabled() else 'AUS')
        try:
            c = a.canvas
            view = '%dx%d, %d Canvas-Elemente' % (c.winfo_width(), c.winfo_height(), len(c.find_all()))
        except Exception:   # noqa
            view = '?'
        return '%d Objekte, %d markiert, Ansicht %s, %s, %d Faeden' % (
            len(getattr(a, 'objs', [])), len(getattr(a, 'sel', [])), view, gcs, threading.active_count())

    # ---- je Bild
    def frame(self, orig):
        t0 = time.perf_counter()
        pr = self.prof
        if pr is not None:
            pr.enable()
        try:
            orig()
        finally:
            if pr is not None:
                pr.disable()
                self.prof_left -= 1
                if self.prof_left <= 0:
                    self.prof = None
                    self.report_prof(pr)
            t1 = time.perf_counter()
            self.times.append((t1, t1 - t0))
            if t1 - self.last_report > 5.0:
                self.evaluate(t1)

    def evaluate(self, now):
        self.last_report = now
        rec = [d for t, d in self.times if now - t <= 5.0]
        self.times = [(t, d) for t, d in self.times if now - t <= 5.0]
        if len(rec) < 10:
            return
        rec.sort()
        med = 1000.0 * rec[len(rec) // 2]
        if med < BAD_MS:
            return
        self.write('Bilder langsam: Median %.0f ms, langsamstes %.0f ms (%d Bilder in 5 s) | %s' % (
            med, 1000.0 * rec[-1], len(rec), self.state()))
        if self.prof is None and (now - self.last_prof > PROF_PAUSE or not self.last_prof):
            import cProfile
            self.last_prof = now
            self.prof, self.prof_left = cProfile.Profile(), PROF_FRAMES

    def report_prof(self, pr):
        import io
        import pstats
        s = io.StringIO()
        pstats.Stats(pr, stream=s).sort_stats('tottime').print_stats(18)
        lines = [l for l in s.getvalue().splitlines() if l.strip()][4:26]
        self.write('Profil von %d Bildern (Spalten: Aufrufe, eigene Zeit, ..., gesamt):\n    %s' % (
            PROF_FRAMES, '\n    '.join(l[:200] for l in lines)))

    # ---- Haenger
    def probe(self):
        """Laeuft mitten im Haenger im Tk-Faden, zwischen zwei Befehlen: nur ablesen, nichts anfassen"""
        f, k = sys._getframe(1), []
        while f is not None and len(k) < 60:
            k.append((f.f_code.co_filename, f.f_lineno, f.f_code.co_name))
            f = f.f_back
        self.proben.append(k)

    def ursache(self):
        """Haeufigste Stelle der Proben, vom Ausloeser bis zur Zeile, in der die Zeit verging -> Text oder ''"""
        def kurz(d, z, n):                                  # ohne Ordner des Rechners
            m = EIGEN.search(d)
            return '%s:%d %s' % (m.group(1) if m else os.path.basename(d), z, n)
        p = self.proben
        if not p:
            return ''
        eigen = [[e for e in k if EIGEN.search(e[0])] or k[:4] for k in p]
        orte, n = Counter(k[0] for k in eigen if k), len(p)
        text = '\n    Wo (%d Proben): %s' % (n, ', '.join('%d %% %s' % (100 * m // n, kurz(*o)) for o, m in orte.most_common(3)))
        k = next(k for k in eigen if k and k[0] == orte.most_common(1)[0][0])
        return text + '\n    Weg: ' + ' > '.join(kurz(*e) for e in k[:9][::-1])

    def beat(self):
        now = time.perf_counter()
        gap = now - self.hb
        self.hb = now
        if self.R is not None:
            self.R.herzschlag()
        if gap > STALL_S + 0.05:
            self.write('Tk-Faden hing %.2f s | %s%s' % (gap, self.state(), self.ursache()))
        if self.proben:
            self.proben = []
        try:
            self.app.after(50, self.beat)
        except Exception:   # noqa
            pass


def aus(app):
    """Fenster zu: der Waechter gehoert dem letzten Fenster"""
    r = getattr(app, '_stallrec', None)
    if r is not None and r.R is not None and Recorder.letzter is r:
        Recorder.letzter = None
        r.R.waechter_aus()


def install(app):
    """Am App-Start (ui.App): Rekorder anhaengen; Protokoll neben einstellungen.json (HC_SETTINGS in Tests)."""
    try:
        base = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else \
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sf = os.environ.get('HC_SETTINGS') or os.path.join(base, 'einstellungen.json')
        rec = Recorder(app, os.path.join(os.path.dirname(os.path.abspath(sf)), 'ruckel_protokoll.txt'))
        orig = app._redraw_main
        app._redraw_main = lambda: rec.frame(orig)
        app._stallrec = rec
        app.after(50, rec.beat)
        return rec
    except Exception:   # noqa
        return None
