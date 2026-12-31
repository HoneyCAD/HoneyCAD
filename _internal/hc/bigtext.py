# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Grosse Netze in Projektdatei und Verlauf (0.190.0): Der Text eines Netzes (base64) entsteht erst beim Schreiben, Stueck fuer Stueck.

Vorher wurde er in einem Zug gebaut, umkopiert und verpackt. Bei 2.5 Millionen Dreiecken sind das 120 MB, und jeder dieser Zuege haelt
Python an: Das automatische Speichern stand nach jeder Aenderung 2.8 s im Weg. Die Dateien sind Byte fuer Byte dieselben.

    with bigtext.collect():
        d = obj.to_dict()              # grosse Netze stehen als Big darin
    for b in bigtext.pieces(d): f.write(b)

Lesen (0.191.0): Die Netztexte gehen auch auf dem Rueckweg nicht mehr durch Python. lesen(datei) findet sie in der gelesenen Datei und
laesst sie dort stehen (Lang), feld() entschluesselt sie auf allen Kernen (rust/hc_rust/src/laden.rs). Gemessen an 405 MB: 0.14 statt
0.8 s, und statt dreier Kopien des Texts liegt nur noch die Datei selbst im Speicher."""
import base64
import binascii
import contextlib
import hashlib
import json
import os
import re
import threading

import numpy as np

from . import rustcore

STEP = 3 << 18                 # so viele Bytes je Stueck: haelt Python unter einer Millisekunde an (ohne Rust-Modul 5 ms)
FELDER = ('mesh_f32', 'mesh_ci', 'tris', 'ci')      # unter diesen Schluesseln stehen Netze als base64; gelesen werden sie mit feld()
LANG = 4096                    # ab so vielen Zeichen bleibt ein Netztext beim Lesen in der Datei stehen
GROSS = 1 << 20                # kleinere Dateien liest json allein
BLOCK = 4 << 20                # Fingerabdruck: so grosse Stuecke, jedes auf einem eigenen Kern
_ON = threading.local()
_MARK = re.compile(r'"\\u0000hcbig(\d+)\\u0000"')


class Big:
    """Feld (numpy, am Stueck), das in der Datei als base64-Text steht"""
    __slots__ = ('raw',)

    def __init__(self, A):
        self.raw = memoryview(A).cast('B')

    def __len__(self):
        return (len(self.raw) + 2) // 3 * 4

    def __str__(self):
        return b''.join(self.parts()).decode('ascii')

    def parts(self):
        R = rustcore.R
        if hasattr(R, 'b64_aus'):                               # (0.191.0) auf allen Kernen
            A = np.frombuffer(self.raw, dtype=np.uint8) if len(self.raw) else np.zeros(0, np.uint8)
            for i in range(0, len(A), 4 * STEP):
                yield R.b64_aus(A[i:i + 4 * STEP])
            return
        for i in range(0, len(self.raw), STEP):
            yield binascii.b2a_base64(self.raw[i:i + STEP], newline=False)


def wanted():
    """Sammelt dieser Faden gerade grosse Netze? (sonst liefert Obj.to_dict wie immer fertigen Text)"""
    return getattr(_ON, 'on', False)


@contextlib.contextmanager
def collect(on=True):
    old, _ON.on = wanted(), on
    try:
        yield
    finally:
        _ON.on = old


def pieces(d, **kw):
    """d als JSON, in Stuecken (bytes) - zusammengesetzt genau json.dumps(d, **kw) mit den fertigen Texten"""
    big = []

    def other(o):
        if not isinstance(o, Big):
            raise TypeError('nicht speicherbar: %r' % type(o))
        big.append(o)
        return '\x00hcbig%d\x00' % (len(big) - 1)
    text, a = json.dumps(d, default=other, **kw), 0
    for m in _MARK.finditer(text) if big else ():
        yield text[a:m.start()].encode('ascii') + b'"'
        yield from big[int(m.group(1))].parts()
        yield b'"'
        a = m.end()
    yield (text[a:] if a else text).encode('ascii')


# ---------------------------------------------------------------- lesen


class Lang:
    """Netztext, der noch in der gelesenen Datei steht (buf: ihre Bytes)"""
    __slots__ = ('buf', 'a', 'e', 'fp')

    def __init__(self, buf, a, e):
        self.buf, self.a, self.e, self.fp = buf, a, e, None

    def __len__(self):
        return self.e - self.a

    def __str__(self):
        return self.buf[self.a:self.e].tobytes().decode('ascii')


def feld(x, art='<f4'):
    """base64-Text (str oder Lang) -> numpy-Feld (nur lesen)"""
    R = rustcore.R
    r = None
    if hasattr(R, 'b64'):
        r = R.b64(x.buf, x.a, x.e) if isinstance(x, Lang) else R.b64_text(x)
    if r is None:                                               # ohne Rust-Modul, oder es steht etwas anderes darin: dann entscheidet Python
        return np.frombuffer(base64.b64decode(str(x)), dtype=art)
    A = r[0].view(np.uint8)[:r[1]].view(art)
    A.flags.writeable = False
    return A


def _echt(v):
    """Lang wieder zu Text machen, auch in Listen und dicts darin"""
    if type(v) is Lang:
        return str(v)
    if type(v) is dict:
        for k, x in v.items():
            if type(x) in (Lang, dict, list):
                v[k] = _echt(x)
    elif type(v) is list:
        for i, x in enumerate(v):
            if type(x) in (Lang, dict, list):
                v[i] = _echt(x)
    return v


def _nur_netze(d):
    """Lang nur dort lassen, wo Obj.from_dict sofort ein Feld daraus macht. Alles andere (Einstellungen, Gedaechtnis der Rundungen ...)
    behaelt das Objekt, wie es ist, und speichert es wieder: das bleibt Text"""
    for k, v in d.items():
        if k in ('children', 'merge') and type(v) is list:
            for c in v:
                _nur_netze(c)
        elif k == 'fil' and type(v) is dict and type(v.get('src')) is dict:
            _nur_netze(v['src'])
        elif not (k in ('wrap', 'rg', 'mesh') or k in FELDER) and type(v) in (Lang, dict, list):
            d[k] = _echt(v)


def lesen(path):
    """Projektdatei -> dict wie json.load; die Texte grosser Netze (nur die in den Objekten) sind Lang"""
    R = rustcore.R
    if not hasattr(R, 'json_lang') or os.path.getsize(path) < GROSS:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    buf = np.fromfile(path, dtype=np.uint8)
    r = R.json_lang(buf, LANG, list(FELDER))
    if r is None or not r[1]:
        return json.loads(buf.tobytes())
    rest, stellen = r

    def marken(d):
        for k in FELDER:
            v = d.get(k)
            if type(v) is str and v.startswith('\x00hclang'):
                d[k] = Lang(buf, *stellen[int(v[7:-1])])
        return d
    data = json.loads(rest, object_hook=marken)
    for d in data['objects']:
        _nur_netze(d)
    return data


def abdruck(x):
    """Fingerabdruck (Text) von Bytes, Text, Lang, Big oder Feld. Grosses in Stuecken auf mehreren Kernen; gleicher Inhalt = gleicher
    Abdruck, egal in welcher dieser Formen"""
    if type(x) is Lang and x.fp:
        return x.fp
    if type(x) is Big:                                          # (3 Bytes werden 4 Zeichen: jedes Stueck genau ein BLOCK Text)
        st = [x.raw[i:i + BLOCK // 4 * 3] for i in range(0, len(x.raw), BLOCK // 4 * 3)] or [b'']
    else:
        b = x.buf[x.a:x.e] if type(x) is Lang else x.encode('utf-8') if type(x) is str else np.ascontiguousarray(x) if isinstance(x, np.ndarray) else x
        b = memoryview(b).cast('B') if len(b) else b''
        st = [b[i:i + BLOCK] for i in range(0, len(b), BLOCK)] or [b'']

    def sha(s):
        return hashlib.sha1(s if type(x) is not Big else b''.join(Big(s).parts()) if len(s) else b'').digest()
    if len(st) > 1:
        from concurrent.futures import ThreadPoolExecutor        # (hashlib rechnet ohne die Python-Sperre)
        with ThreadPoolExecutor(min(len(st), 8, os.cpu_count() or 1)) as ex:
            teile = list(ex.map(sha, st))
    else:
        teile = [sha(st[0])]
    r = hashlib.sha1(b'%d ' % len(x if type(x) is Big else b) + b''.join(teile)).hexdigest()
    if type(x) is Lang:
        x.fp = r
    return r
