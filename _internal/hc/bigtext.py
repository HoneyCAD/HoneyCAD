# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Grosse Netze in Projektdatei und Verlauf (0.190.0): Der Text eines Netzes (base64) entsteht erst beim Schreiben, Stueck fuer Stueck.

Vorher wurde er in einem Zug gebaut, umkopiert und verpackt. Bei 2.5 Millionen Dreiecken sind das 120 MB, und jeder dieser Zuege haelt
Python an: Das automatische Speichern stand nach jeder Aenderung 2.8 s im Weg. Die Dateien sind Byte fuer Byte dieselben.

    with bigtext.collect():
        d = obj.to_dict()              # grosse Netze stehen als Big darin
    for b in bigtext.pieces(d): f.write(b)"""
import binascii
import contextlib
import json
import re
import threading

STEP = 3 << 18                 # so viele Bytes je Stueck: haelt Python unter einer Millisekunde an
_ON = threading.local()
_MARK = re.compile(r'"\\u0000hcbig(\d+)\\u0000"')


class Big:
    """Feld (numpy, am Stueck), das in der Datei als base64-Text steht"""
    __slots__ = ('raw',)

    def __init__(self, A):
        self.raw = memoryview(A).cast('B')

    def parts(self):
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
