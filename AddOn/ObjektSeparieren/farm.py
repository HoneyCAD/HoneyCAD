# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - Nahtsuche auf allen Kernen. Crew (seit 0.190.0, mit dem Rust-Modul): Faeden im selben Programm, denn die Rechenkerne
(hc/bigmesh.py) laufen ohne Python-Sperre; nichts wird kopiert, nichts muss erst starten. Farm (ohne das Modul): HoneyCAD startet sich ohne Fenster
mehrfach selbst (hc/worker.py, Aufgabe "addon"). Jeder Hilfsprozess liest Auftraege von der Standardeingabe (Datei mit der Arbeit, Datei fuer das
Ergebnis) und endet mit dem Programm. Geht das nicht, wird im Hauptprozess gerechnet - das Ergebnis ist ueberall dasselbe."""
import os
import pickle
import subprocess
import sys
import threading
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor

from hc import bigmesh, tmpdir

MOST = 14                    # mehr Prozesse bringen nichts mehr, kosten aber Speicher


def count():
    return max(1, min(MOST, (os.cpu_count() or 2) - 2))


def make():
    """Helfer fuer die Nahtsuche: Faeden, ohne das Rust-Modul Hilfsprozesse"""
    return Crew() if bigmesh.R is not None and count() > 1 else Farm()


def calm():
    """Dieser Faden rechnet mit niedriger Vorfahrt: Das Fenster geht vor"""
    if os.name == 'nt':
        import ctypes
        k = ctypes.WinDLL('kernel32')
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), -1)


class Crew:
    """Faeden statt Hilfsprozesse, gleiche Aufrufe wie Farm"""

    def __init__(self, n=None):
        self.n = n or count()
        self.pool = ThreadPoolExecutor(self.n, initializer=calm)
        self.procs = [None] * self.n
        self.closed = self.pause = False

    @staticmethod
    def hand(skin):
        return skin

    @staticmethod
    def share(**arrays):
        from . import body
        return body.Body.light(arrays)

    def map(self, shared, job, items, tick=None, stop=None):
        """job fuer jeden Eintrag; Ergebnisse in derselben Reihenfolge"""
        from . import body, seams

        def one(it):
            while self.pause and not self.closed:
                time.sleep(0.02)
            if self.closed or stop is not None and stop():
                raise InterruptedError()
            return body.job_trace(shared, *it) if job == 'trace' else seams.JOBS[job](shared, it)
        if self.closed:
            raise OSError('geschlossen')
        fs, out = [self.pool.submit(one, it) for it in items], []
        try:
            for i, f in enumerate(fs):
                out.append(f.result())
                if tick is not None:
                    tick((i + 1) / len(fs))
        except CancelledError:                                    # geschlossen, waehrend noch gerechnet wurde
            raise InterruptedError() from None
        finally:
            for f in fs:
                f.cancel()
        return out

    def close(self):
        self.closed = True
        self.pool.shutdown(wait=False, cancel_futures=True)


class Farm:
    def __init__(self, n=None):
        self.dir = tmpdir.neu('hc_sep_')
        self.procs, self.nr, self.shared = [], 0, None
        self.closed = self.pause = False
        n = n or count()
        here = os.path.dirname(os.path.abspath(__file__))
        if n < 2:
            return
        import hc
        root = os.path.dirname(os.path.dirname(os.path.abspath(hc.__file__)))
        cmd = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, os.path.join(root, 'honeycad.py')]
        kw = dict(creationflags=0x08000000) if os.name == 'nt' else {}
        env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', MKL_NUM_THREADS='1', HC_TEMP_LAUF=self.dir)
        try:
            from hc import worker
            for _ in range(n):
                p = subprocess.Popen(cmd + ['--hc-worker', 'addon', here, '-'], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, env=env, **kw)
                worker.binde(p)
                self.procs.append(p)
        except Exception:   # noqa - dann ohne Hilfsprozesse
            self._kill()

    def share(self, **arrays):
        """Gemeinsame Daten fuer die naechsten Auftraege -> Name der Datei"""
        self.nr += 1
        f = os.path.join(self.dir, 's%d.pkl' % self.nr)
        with open(f, 'wb') as h:
            pickle.dump(arrays, h, protocol=5)
        return f

    def hand(self, skin):
        return self.share(coarse=skin.state())

    def map(self, shared, job, items, tick=None, stop=None):
        """job fuer jeden Eintrag; Ergebnisse in derselben Reihenfolge. Faellt ein Hilfsprozess aus, uebernimmt ein anderer"""
        live = [p for p in self.procs if p.poll() is None]
        if not live or self.closed:
            raise OSError('keine Hilfsprozesse')
        out, wait, run = [None] * len(items), list(range(len(items)))[::-1], {}
        t0, tries, late = time.time(), {}, {}
        while wait or run:
            if self.closed or stop is not None and stop():
                raise InterruptedError()
            for p in live:
                if p not in run and wait and not self.pause and p.poll() is None:
                    i = wait.pop()
                    self.nr += 1
                    a, b = os.path.join(self.dir, 'a%d.pkl' % self.nr), os.path.join(self.dir, 'e%d.pkl' % self.nr)
                    with open(a, 'wb') as h:
                        pickle.dump((shared, job, items[i]), h, protocol=5)
                    try:
                        p.stdin.write(('%s\t%s\n' % (a, b)).encode('utf-8'))
                        p.stdin.flush()
                        run[p] = (i, a, b)
                    except (OSError, ValueError):                 # ValueError: gerade geschlossen
                        wait.append(i)
            got = False
            there = set(os.listdir(self.dir))
            for p in list(run):
                i, a, b = run[p]
                if os.path.basename(b) in there:
                    try:
                        with open(b, 'rb') as h:
                            ok, r = pickle.load(h)
                    except PermissionError:                       # der Virenschutz schaut gerade hinein: gleich noch einmal
                        late[b] = late.get(b, 0) + 1
                        if late[b] > 2000:
                            raise
                        continue
                    del run[p]
                    got = True
                    for f in (a, b):
                        try:
                            os.remove(f)
                        except OSError:
                            pass
                    if not ok:
                        raise RuntimeError(r)
                    out[i] = _open(r)
                    if tick is not None:
                        tick(1.0 - (len(wait) + len(run)) / len(items))
                elif p.poll() is not None:
                    del run[p]
                    tries[i] = tries.get(i, 0) + 1
                    if tries[i] > 2:
                        raise OSError('Hilfsprozess ausgefallen')
                    wait.append(i)
            live = [p for p in live if p.poll() is None]
            if not live:
                raise OSError('keine Hilfsprozesse')
            if not got:
                time.sleep(0.05 if self.pause and not run else 0.004 if time.time() - t0 < 60 else 0.02)
        return out

    def _kill(self):
        ps, self.procs = self.procs, []
        for p in ps:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.kill()
            except OSError:
                pass
        return ps

    def close(self):
        if self.closed:
            return
        self.closed = True
        ps = self._kill()

        def clear():
            for p in ps:
                try:
                    p.wait(5)
                except Exception:   # noqa
                    pass
            tmpdir.weg(self.dir)
        threading.Thread(target=clear, daemon=True).start()


def _pack(r):
    from . import seams
    return ('Part', {k: getattr(r, k) for k in r.__slots__}) if isinstance(r, seams.Part) else ('', r)


def _open(r):
    from . import seams
    if r[0] != 'Part':
        return r[1]
    p = seams.Part.__new__(seams.Part)
    for k, v in r[1].items():
        setattr(p, k, v)
    return p


def _load(f, cache):
    if f not in cache:
        from . import body, seams
        with open(f, 'rb') as h:
            d = pickle.load(h)
        cache.clear()
        cache[f] = seams.Coarse.load(d['coarse']) if 'coarse' in d else body.Body.light(d)
    return cache[f]


def serve(lines=None):
    """Hilfsprozess: Auftraege abarbeiten, bis die Eingabe endet"""
    import scipy.sparse.linalg  # noqa: F401 - gleich laden, waehrend das Fenster noch vorbereitet
    from . import body, many, seams
    cache = {}
    for line in lines if lines is not None else sys.stdin.buffer:
        q = line.decode('utf-8').rstrip('\r\n').split('\t')
        if len(q) != 2:
            continue
        try:
            with open(q[0], 'rb') as h:
                f, job, it = pickle.load(h)
            if job == 'spots':                                    # Stellen einer grossen Figur heraustrennen (many.py)
                r = (True, _pack(many.work(it)))
            else:
                d = _load(f, cache)
                r = (True, _pack(body.job_trace(d, *it) if job == 'trace' else seams.JOBS[job](d, it)))
        except Exception as ex:   # noqa
            r = (False, '%s: %s' % (type(ex).__name__, ex))
        with open(q[1] + '.t', 'wb') as h:
            pickle.dump(r, h, protocol=5)
        os.replace(q[1] + '.t', q[1])
    return 0

