# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Biti-Bee: Laufzeit - ruft die uebersetzten Kerne auf (alle Rechenkerne, Fortschritt, Abbruch) oder rechnet mit numpy.

    from hc import biti
    e = biti.kern('netz_masse')(ecken=A, lage=M)      ->  e.flaeche, e.raum, e.unten, e.oben

Der Bereich wird in Kacheln zerlegt; jeder Faden holt sich die naechste Kachel, sobald er fertig ist (schnelle und langsame Kerne
teilen sich die Arbeit von selbst). Zusammengezaehlt wird immer in der Reihenfolge der Kacheln: Das Ergebnis haengt weder von der Zahl
der Kerne noch vom Prozessor ab."""
import ctypes
import math
import os
import sys

import numpy as np

from .. import kerne
from . import deutung, leser
from .leser import BitiFehler
from .ziel_numpy import ZielNumpy

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLEN = os.path.join(HIER, 'kerne')
FASSUNG = '1'                          # Aufbau von Aufruf und Akku; bei Aenderungen hochzaehlen (dann passt eine alte DLL nicht mehr)
KLEIN = 4096                           # bis hier rechnet der Aufrufer allein (Aufwecken der Faeden lohnt nicht)
_KERNE, _DLL = {}, [None, False]


def stand():
    """Pruefsumme aller Biti-Bee-Quellen: DLL und Quellen muessen zusammengehoeren."""
    import hashlib
    h = hashlib.sha1(FASSUNG.encode())
    for f in sorted(os.listdir(QUELLEN)):
        if f.endswith('.biti'):
            h.update(f.encode())
            with open(os.path.join(QUELLEN, f), 'rb') as d:
                h.update(d.read().replace(b'\r\n', b'\n'))
    return h.hexdigest()


def dll():
    """hc_biti.dll laden (einmal) -> (dll, Endung der Fassung) oder None (dann rechnet numpy)."""
    if not _DLL[1]:
        _DLL[1] = True
        art = os.environ.get('HC_BITI', '')
        if art != 'numpy':
            for p in [HIER, os.path.join(HIER, '..', '..', 'libs'), getattr(sys, '_MEIPASS', None)]:
                f = p and os.path.join(p, 'hc_biti.dll')
                if f and os.path.isfile(f):
                    try:
                        d = ctypes.CDLL(os.path.abspath(f))
                        if ctypes.string_at(ctypes.addressof(ctypes.c_char.in_dll(d, 'biti_stand'))).decode() != stand():
                            print('Biti-Bee: hc_biti.dll passt nicht zu den Quellen (python tools/biti/bauen.py) - rechne mit numpy', file=sys.stderr)
                            break
                        avx2 = art != 'sse2' and bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))        # PF_AVX2_INSTRUCTIONS_AVAILABLE
                        _DLL[0] = (d, '_v3' if avx2 else '_v1')
                        break
                    except Exception as e:  # noqa - keine DLL, kein Problem
                        print('Biti-Bee: hc_biti.dll nicht nutzbar (%s) - rechne mit numpy' % e, file=sys.stderr)
    return _DLL[0]


class Ergebnis:
    def __init__(self, **w):
        self.__dict__.update(w)

    def __repr__(self):
        return 'Ergebnis(%s)' % ', '.join('%s=%r' % x for x in self.__dict__.items())


def plaetze(k, plan):
    """Aufrufplan: name -> erster Platz im Argumentfeld (i64). 0 Anzahl, 1 Kachelgroesse, 2 Zahl der Kacheln; Feld: Zeiger, Zeilen."""
    p, i = {}, 3
    for n, t in k.daten:
        p[n] = i
        i += 2 if t['form'] is not None else 12 if t['deut'] == 'abbildung' else 3 if t['deut'] in ('ort', 'weg', 'richtung') else 1
    for e in plan:
        if e['art'] in ('reihe', 'satz', 'alle'):
            p['>' + e['name']] = i
            i += 1
    return p, i


class Kern:
    zwilling = None                    # derselbe Kern fuer die zweite Speicherform ("f32 oder f64"); der Aufruf waehlt nach den Daten

    def __init__(self, k, datei=None):
        self.k, self.datei = k, datei
        self.plan, self.breite = deutung.pruefen(k, datei)
        self.reihen = deutung.reihen(k)
        self.platz, self.anz = plaetze(k, self.plan)
        self.__doc__ = k.titel

    def _binden(self, daten):
        """Eingaben pruefen: Typ, Form, gleiche Laengen -> (Felder, Laenge je Tabelle)"""
        k, da, lang = self.k, {}, {}
        for n, t in k.daten:
            if n not in daten:
                raise BitiFehler('%s: die Angabe "%s" fehlt.' % (k.name, n))
            r = self.reihen.get(n)
            typ = deutung.DTYP[r['num'] if r else 'f64' if deutung.VOR[t['deut']][0] == 'f' else 'i64']
            x = np.ascontiguousarray(daten[n], dtype=typ)
            if r is None:
                soll = 12 if t['deut'] == 'abbildung' else 3 if t['deut'] in ('ort', 'weg', 'richtung') else 1
                if x.size != soll:
                    raise BitiFehler('%s: "%s" braucht %d Zahlen, bekommen: %d.' % (k.name, n, soll, x.size))
            else:
                if x.size % r['sp'] or (x.ndim > 1 and x.size // max(1, x.shape[0]) != r['sp'] and x.size):
                    raise BitiFehler('%s: "%s" hat die Form %s, erwartet sind %d Zahlen je Zeile.' % (k.name, n, x.shape, r['sp']))
                z = x.size // r['sp'] - r['plus']
                if lang.setdefault(r['n'], z) != z:
                    raise BitiFehler('%s: "%s" hat %d Zeilen fuer "%s", erwartet sind %d.' % (k.name, n, z, r['n'], lang[r['n']]))
            da[n] = x
        zuviel = set(daten) - set(da)
        if zuviel:
            raise BitiFehler('%s kennt keine Angabe "%s".' % (k.name, sorted(zuviel)[0]))
        return da, lang

    def __call__(self, _n=None, _fortschritt=None, _numpy=False, _faeden=None, _ziel=None, **daten):
        """_fortschritt(anteil) wird etwa alle 30 ms im aufrufenden Faden gerufen; gibt es True zurueck, bricht die Rechnung ab
        (Ergebnis None). _numpy=True: Gegenprobe mit dem numpy-Weg. _ziel={name: Feld}: Ergebnis-Reihen in vorhandenen Speicher schreiben
        (frisch angelegter kostet beim ersten Beschreiben oft mehr Zeit als die ganze Rechnung)."""
        k = self.k
        if self.zwilling is not None and any(getattr(daten.get(n), 'dtype', None) == deutung.DTYP[t['oder']] for n, t in k.daten if t.get('oder')):
            return self.zwilling(_n, _fortschritt, _numpy, _faeden, _ziel, **daten)
        da, lang = self._binden(daten)
        n = lang.get(k.raum, _n)
        if n is None:
            raise BitiFehler('%s: wie viele "%s"? (_n=...)' % (k.name, k.raum))
        kk = k.kachel
        anz = -(-n // kk)
        akku = np.empty((anz, max(1, self.breite)))
        aus = {}
        for e in self.plan:
            if e['art'] == 'reihe':
                aus[e['name']] = np.empty((n, e['teile']) if e['teile'] > 1 else n, dtype=deutung.DTYP[e['num']])
            elif e['art'] == 'satz':
                aus[e['name']] = np.empty((n, e['bytes']), dtype=np.uint8)
            elif e['art'] == 'alle':
                aus[e['name']] = np.empty(n + 1, dtype=np.int64)       # der Kern schreibt ohne Sprung: jede Spur an die naechste freie Stelle, auch eine hinter der letzten
        for name, x in (_ziel or {}).items():
            y = aus[name]
            if x.dtype != y.dtype or x.shape != y.shape or not x.flags.c_contiguous or not x.flags.writeable:
                raise BitiFehler('%s: der Zielspeicher fuer "%s" passt nicht (%s %s).' % (k.name, name, y.dtype, y.shape))
            aus[name] = x
        d = None if _numpy else dll()
        if anz and d is not None:
            fehler = self._dll(d, da, aus, akku, n, kk, anz, _fortschritt, _faeden)
        else:
            fehler = self._numpy(da, aus, akku, n, kk, anz, _fortschritt)
        if fehler is None:
            return None
        if fehler:
            raise BitiFehler('%s: eine Nummer zeigt hinter das Ende ihrer Tabelle (Eingabe passt nicht zusammen).' % k.name)
        return self._sammeln(akku, aus, kk)

    def _numpy(self, da, aus, akku, n, kk, anz, fortschritt):
        fehler = False
        with np.errstate(all='ignore'):
            for t in range(anz):
                z = ZielNumpy(self.k, self.reihen, da, aus, t * kk, min(n, t * kk + kk), akku[t])
                deutung.Deutung(self.k, z, self.datei).lauf()
                fehler = fehler or z.fehler
                if fortschritt is not None and fortschritt((t + 1) / anz):
                    return None
        return fehler

    def _dll(self, d, da, aus, akku, n, kk, anz, fortschritt, faeden):
        lib, art = d
        f = getattr(lib, self.k.name + art)
        f.argtypes, f.restype = [ctypes.c_void_p] * 3, None
        arg = np.zeros(self.anz, dtype=np.int64)
        fl = arg.view(np.float64)
        arg[:3] = n, kk, anz
        halt = []                                                      # am Leben halten, bis alle Faeden fertig sind
        for name, t in self.k.daten:
            p, x = self.platz[name], da[name]
            if name in self.reihen:
                z = x.size // self.reihen[name]['sp']
                if z == 0:
                    x = np.zeros(self.reihen[name]['sp'], dtype=x.dtype)  # nie ins Leere zeigen
                    halt.append(x)
                arg[p], arg[p + 1] = x.ctypes.data, z
            elif x.dtype == np.float64:
                fl[p:p + x.size] = x.reshape(-1)
            else:
                arg[p] = int(x.reshape(-1)[0])
        for name, x in aus.items():
            arg[self.platz['>' + name]] = x.ctypes.data
        zust = np.zeros(16, dtype=np.int64)                            # 0 naechste Kachel, 1 Abbruch, 2 Fehler, 8 fertige Kacheln
        pa, pz, pk = arg.ctypes.data, zust.ctypes.data, akku.ctypes.data
        m = min(faeden or kerne.anzahl(), anz)
        if fortschritt is None and (m < 2 or n <= KLEIN or kerne._inside()):
            f(pa, pz, pk)
        else:
            pool = kerne.pool()
            los = [pool.submit(f, pa, pz, pk) for _ in range(m if fortschritt is not None else m - 1)]
            if fortschritt is None:
                f(pa, pz, pk)
            else:
                from concurrent.futures import wait
                while wait(los, timeout=0.03).not_done:
                    if fortschritt(float(zust[8]) / anz):
                        zust[1] = 1
                fortschritt(1.0)
            for x in los:
                if not x.cancel():                                     # noch gar nicht begonnen: alle Kacheln sind schon vergeben
                    x.result()
        if zust[1]:
            return None
        return bool(zust[2])

    def _sammeln(self, akku, aus, kk):
        w = {}
        for e in self.plan:
            a, s, n = e['art'], e['slot'], e['name']
            t = akku[:, s:s + e['breite']]
            if a == 'summe':                                           # genau gerundete Summe der Teilsummen: Reihenfolge egal
                v = [math.fsum(t[:, 8 * i:8 * i + 8].ravel()) if np.isfinite(t).all() else float(t[:, 8 * i:8 * i + 8].sum()) for i in range(e['teile'])]
                w[n] = v[0] if e['teile'] == 1 else np.array(v)
            elif a in ('kleinstes', 'groesstes'):
                kl = a == 'kleinstes'
                if not len(t):
                    v = np.full(e['breite'], np.inf if kl else -np.inf)
                    v[1:] = -1 if e['bei'] else v[1:]
                elif e['bei']:
                    v = t[int(np.argmin(t[:, 0]) if kl else np.argmax(t[:, 0]))]
                else:
                    v = (t.min(0) if kl else t.max(0)) + 0.0
                if e['bei']:
                    w[n], w[n + '_bei'] = float(v[0]), int(v[1])
                else:
                    w[n] = float(v[0]) if e['teile'] == 1 else v.copy()
            elif a == 'anzahl':
                w[n] = int(t.sum())
            elif a == 'alle':
                x = aus[n]
                w[n] = np.concatenate([x[i * kk:i * kk + int(c)] for i, c in enumerate(t[:, 0])]) if len(t) else x[:0]
            else:
                w[n] = aus[n]
        return Ergebnis(**w)

    # ------------------------------------------------------------ Probe ("du wirst es richtig finden")
    def proben(self, _numpy=False):
        """rechnet alle Proben der Kartusche nach -> Zahl der Proben; stimmt eine nicht: BitiFehler"""
        for p in self.k.proben:
            e = self(_numpy=_numpy, **{n: np.array(v) for n, v in p['ein'].items() if n != 'n'}, **({'_n': p['ein']['n']} if 'n' in p['ein'] else {}))
            for n, soll in p['soll'].items():
                ist = np.asarray(getattr(e, n))
                if ist.dtype == np.uint8 and any(x['name'] == n and x['art'] == 'satz' for x in self.plan):
                    raise BitiFehler('ein gepackter Satz laesst sich nicht als Probe pruefen.', p['zeile'], self.datei)
                soll = np.asarray(soll, dtype=np.float64)
                if ist.shape != soll.shape or not np.allclose(ist, soll, rtol=1e-6, atol=1e-6):
                    raise BitiFehler('Probe von "%s" stimmt nicht: %s ist %s, soll %s.' % (self.k.name, n, ist.tolist(), soll.tolist()), p['zeile'], self.datei)
        return len(self.k.proben)


def aus_text(text, datei=None):
    ks = {k.name: Kern(k, datei) for k in leser.lesen(text, datei)}
    for k in ks.values():
        k.zwilling = ks.get(k.k.zwilling)
    return list(ks.values())


def laden(datei):
    with open(datei, encoding='utf-8') as f:
        return aus_text(f.read(), os.path.basename(datei))


def alle():
    """alle Kerne (Name -> Kern)"""
    if not _KERNE:
        neu = {}                                             # erst alle lesen: ein zweiter Faden darf die Liste nie halb gefuellt sehen
        for f in sorted(os.listdir(QUELLEN)):
            if f.endswith('.biti'):
                for k in laden(os.path.join(QUELLEN, f)):
                    if k.k.name in neu:
                        raise BitiFehler('die Kartusche "%s" gibt es zweimal.' % k.k.name)
                    neu[k.k.name] = k
        _KERNE.update(neu)
    return _KERNE


def kern(name):
    return alle()[name]
