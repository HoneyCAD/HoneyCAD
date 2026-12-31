# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Fertige Netze auf der Platte (Ordner gruppen.cache neben den Einstellungen): verschnittene Gruppen und Netze mit Toleranz.

Eine Gruppe steht in der Projektdatei nur mit ihren Teilen; ohne Zwischenspeicher wird sie bei jedem Oeffnen neu verschnitten (28 Lagen
eines Farbbilds mit 1.1 Mio. Dreiecken: 4 s auf 24 Kernen, 14 s auf 4). Der Speicher kennt darum zwei Schluessel (0.191.0):
  * kurz   = Beschreibung der Gruppe (Einstellungen, Netztexte) + Stand der Form-Dateien (thumbcache.stand). Er ist ohne Rechnen da,
             gilt aber nach einem Update nicht mehr. namen.json sagt, welches Netz dazugehoert.
  * Inhalt = Dreiecke und Farbnummern, die wirklich verschnitten werden + Stand der Rechnung selbst (csg.py, bigmesh.py, manifold3d).
             Er uebersteht jedes Update, das die Rechnung nicht aendert: dann werden nur die Teile gebaut, verschnitten wird nicht.
Bis 0.190.1 gab es nur den kurzen; nach jedem Update dauerte das erste Oeffnen grosser Projekte bis ueber eine Minute.

Dateien (HCN2): Kopf (JSON), Punkte float32, je Dreieck drei Nummern uint32, je Dreieck eine Farbnummer (nur bei mehreren Farben) - rund
19 Byte je Dreieck statt 40. Nichts haengt daran: fehlt eine Datei oder ist sie kaputt, wird neu gerechnet."""
import hashlib
import json
import os
import re
import struct
import sys
import threading

import numpy as np

GRENZE = 400 * 1024 * 1024         # Bytes; aelteste Eintraege fallen zuerst weg
NAMEN_MAX = 4000                   # so viele kurze Schluessel merkt sich namen.json
KENNUNG = b'HCN2'
_LOCK = threading.RLock()
_Z = {'dir': None, 'namen': None, 'neu': False, 'halt': 0, 'alt_weg': False, 'laufend': []}


def aus():
    return os.environ.get('HC_NO_GROUP_CACHE') == '1'


def ordner():
    if _Z['dir'] is None:
        app = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sf = os.environ.get('HC_SETTINGS') or os.path.join(app, 'einstellungen.json')
        _Z['dir'] = os.path.join(os.path.dirname(sf), 'gruppen.cache')
    return _Z['dir']


def _pfad(name):
    return os.path.join(ordner(), name + '.bin')


def _teile(hd):
    """Lage der drei Felder hinter dem Kopf -> (Bytes der Punkte, der Nummern, der Farben)"""
    return hd['k'] * 12, hd['n'] * 12, hd['n'] * hd.get('f', 0)


def get(name):
    """-> (Punkte (k,3) float32, Nummern (n,3) uint32, Farbnummer je Dreieck, Farben) oder None"""
    p = _pfad(name)
    try:
        raw = np.fromfile(p, dtype=np.uint8)
        if raw[:4].tobytes() != KENNUNG:
            r = _get_alt(raw)
            if r is not None:
                put(name, *r)                       # gleich in der halb so grossen Form ablegen
            return r
        o = struct.unpack('<I', raw[4:8].tobytes())[0]
        hd = json.loads(raw[8:o].tobytes().rstrip(b'\0').decode('utf-8'))
        a, b, c = _teile(hd)
        if len(raw) != o + a + b + c:
            return None
        V, T = raw[o:o + a].view('<f4').reshape(-1, 3), raw[o + a:o + a + b].view('<u4').reshape(-1, 3)
        ci = raw[o + a + b:].view('<u%d' % hd['f']).copy() if c else np.zeros(hd['n'], dtype=np.uint8)   # Kopie: sonst haelt ci die ganze Datei fest
        if hd['n'] and (int(T.max()) >= hd['k'] or int(ci.max()) >= len(hd['farben']) or not T[-1].any()):    # (hinten nur Nullen: Stromausfall)
            return None
        try:
            os.utime(p, None)                       # zuletzt benutzt (Aufraeumen nach Alter)
        except OSError:
            pass
        return V, T, ci, hd['farben']
    except (OSError, ValueError, KeyError, struct.error):
        return None


def _get_alt(raw):
    """Dateien bis 0.190.1 (HCG1: Dreiecke float32, Farbnummer int32) - Netze mit Toleranz gelten weiter"""
    from . import npmesh
    if raw[:4].tobytes() != b'HCG1':
        return None
    o = 8 + struct.unpack('<I', raw[4:8].tobytes())[0]
    hd = json.loads(raw[8:o].tobytes().decode('utf-8'))
    n = int(hd['n'])
    if len(raw) != o + n * 40:
        return None
    V, T = npmesh.indexed(np.frombuffer(raw[o:o + n * 36].tobytes(), dtype='<f4').reshape(-1, 3, 3))
    return V, T, np.frombuffer(raw[o + n * 36:].tobytes(), dtype='<i4').astype(np.int64), hd['colors']


def put(name, V, T, ci, farben):
    """Netz ablegen; Fehler sind egal (ohne Zwischenspeicher geht es auch)"""
    try:
        with _LOCK:
            d = ordner()
            os.makedirs(d, exist_ok=True)
            V, T = np.ascontiguousarray(V, dtype='<f4').reshape(-1, 3), np.ascontiguousarray(T, dtype='<u4').reshape(-1, 3)
            f = 0 if len(farben) < 2 else 1 if len(farben) <= 256 else 2 if len(farben) <= 65536 else 4
            hd = json.dumps({'n': len(T), 'k': len(V), 'f': f, 'farben': list(farben)}).encode('utf-8')
            o = (8 + len(hd) + 63) // 64 * 64
            p = _pfad(name)
            tmp = p + '.neu'
            with open(tmp, 'wb') as fh:
                fh.write(KENNUNG + struct.pack('<I', o) + hd.ljust(o - 8, b'\0'))
                fh.write(memoryview(V).cast('B') if len(V) else b'')
                fh.write(memoryview(T).cast('B') if len(T) else b'')
                if f and len(T):
                    fh.write(memoryview(np.ascontiguousarray(ci, dtype='<u%d' % f)).cast('B'))
            os.replace(tmp, p)
            _aufraeumen(p)
    except Exception:  # noqa
        pass


def reste():
    """Angefangene Dateien eines beendeten Hilfsprozesses entfernen (woran gerade jemand schreibt, gibt Windows nicht her)"""
    with _LOCK:
        try:
            for e in list(os.scandir(ordner())):
                if e.name.endswith('.neu'):
                    try:
                        os.remove(e.path)
                    except OSError:
                        pass
        except OSError:
            pass


def _aufraeumen(neu):
    d = ordner()
    if not _Z['alt_weg']:                           # Gruppen bis 0.190.1: ihr Schluessel kommt nie wieder vor
        _Z['alt_weg'] = True
        reste()
        for n in os.listdir(d):
            if re.fullmatch(r'[0-9a-f]{40}\.bin', n):
                os.remove(os.path.join(d, n))
    files = [e for e in os.scandir(d) if e.name.endswith('.bin')]
    total = sum(e.stat().st_size for e in files)
    if total > GRENZE:                              # aelteste zuerst weg
        for e in sorted(files, key=lambda e: e.stat().st_mtime):
            if total <= GRENZE * 0.8 or e.path == neu:
                break
            total -= e.stat().st_size
            os.remove(e.path)


# ---------------------------------------------------------------- kurzer Schluessel -> Name des Netzes und seine Farben
def _namen():
    if _Z['namen'] is None:
        try:
            with open(os.path.join(ordner(), 'namen.json'), encoding='utf-8') as f:
                d = json.load(f)
            _Z['namen'] = {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 2}
        except (OSError, ValueError, AttributeError):
            _Z['namen'] = {}
    return _Z['namen']


def kurz_get(k):
    """-> (Punkte, Nummern, Farbnummern, Farben) der Gruppe mit diesem kurzen Schluessel oder None"""
    with _LOCK:
        e = _namen().get(k)
    r = get(e[0]) if e is not None else None
    return None if r is None or len(e[1]) < len(r[3]) else (*r[:3], e[1])


def da(k):
    """Liegt das Netz zu diesem kurzen Schluessel auf der Platte? (ohne es zu lesen)"""
    with _LOCK:
        e = _namen().get(k)
    return e is not None and os.path.isfile(_pfad(e[0]))


def auffrischen():
    """Ein Hilfsprozess hat Netze abgelegt (hc.vorab): namen.json noch einmal lesen, eigene Eintraege behalten"""
    with _LOCK:
        alt, _Z['namen'] = _Z['namen'] or {}, None
        for k, v in alt.items():
            _namen().setdefault(k, v)


def laufend(name):
    """name = Netz aus der laufenden Arbeit (gruppieren, ein Teil versetzen): nur die letzten paar bleiben liegen. Zwanzig Versuche an einem grossen
    Modell verdraengten sonst die Netze aller anderen Projekte. Was inzwischen zu einem Projekt gehoert (namen.json), bleibt."""
    with _LOCK:
        L = _Z['laufend']
        if name in L:
            L.remove(name)
        L.append(name)
        try:
            n = [os.path.getsize(_pfad(x)) if os.path.isfile(_pfad(x)) else 0 for x in L]
            while len(L) > 1 and sum(n) > 0.4 * GRENZE:
                alt = L.pop(0)
                if n.pop(0) and not any(v[0] == alt for v in _namen().values()):
                    os.remove(_pfad(alt))
        except OSError:
            pass


def kurz_put(k, name, farben):
    with _LOCK:
        d = _namen()
        d.pop(k, None)
        d[k] = [name, list(farben)]
        while len(d) > NAMEN_MAX:
            d.pop(next(iter(d)))
        _Z['neu'] = True
    _schreiben()


def _schreiben():
    with _LOCK:
        if not _Z['neu'] or _Z['halt']:
            return
        try:
            os.makedirs(ordner(), exist_ok=True)
            p = os.path.join(ordner(), 'namen.json')
            with open(p + '.neu', 'w', encoding='utf-8') as f:
                json.dump(_Z['namen'], f, separators=(',', ':'))
            os.replace(p + '.neu', p)
            _Z['neu'] = False
        except OSError:
            pass


class sammeln:
    """with sammeln(): ... - namen.json erst am Ende schreiben (Laden eines Projekts mit vielen Gruppen)"""

    def __enter__(self):
        with _LOCK:
            _Z['halt'] += 1

    def __exit__(self, *a):
        with _LOCK:
            _Z['halt'] -= 1
        _schreiben()


# ---------------------------------------------------------------- Schluessel aus dem Inhalt
_STAND = []


def stand():
    """Stand der Rechnung selbst: die Dateien, durch die das Verschneiden laeuft, und die Bibliothek darunter"""
    if not _STAND:
        h = hashlib.sha1(b'netz1')
        hier = os.path.dirname(os.path.abspath(__file__))
        for n in ('csg.py', 'bigmesh.py', 'fleck.py'):
            try:
                with open(os.path.join(hier, n), 'rb') as f:
                    h.update(f.read().replace(b'\r\n', b'\n'))
            except OSError:
                from .version import VERSION
                h.update(VERSION.encode('utf-8'))
        try:
            import manifold3d
            h.update(b'%d' % os.path.getsize(manifold3d.__file__))
        except Exception:  # noqa
            pass
        _STAND.append(h.hexdigest())
    return _STAND[0]


def inhalt(koerper, loecher):
    """Name des Netzes aus dem, was verschnitten wird: Listen von (Dreiecke, Farbnummern)"""
    from . import bigtext
    h = hashlib.sha1(stand().encode('ascii'))
    for z, L in ((b'+', koerper), (b'-', loecher)):
        for A, ci in L:
            ein = len(ci) and int(ci.min()) == int(ci.max())
            h.update(b'%s%d %s %s' % (z, len(A), bigtext.abdruck(A).encode('ascii'),
                                      b'%d' % int(ci[0]) if ein else bigtext.abdruck(np.asarray(ci, dtype=np.int64)).encode('ascii')))
    return 'n_' + h.hexdigest()
