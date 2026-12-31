# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bild der 3D-Ansicht auf dem kuerzesten Weg ins Fenster (0.190.0, Nachfolger von present.Presenter).

Anlass (Nutzer 2026-12-30): „Schon beim raus oder reinzoomen harkt es ... Auf meinem rechner muss sowas butterweich laufen“. Gemessen bei
2653 x 1187: von 28 ms je Bild gingen rund 15 ms in ein Tk-Bild (umrechnen, hineinlegen, noch einmal umrechnen, malen).

Hier ist das Bild ein eigener Tk-Bildtyp („hcbild“). Die Grafikkarte schreibt ihre Bildpunkte (BGRA, unterste Zeile zuerst - genau so, wie
Windows sie mag) in einen festen Speicher, und wenn Tk die Leinwand malt, kopiert Windows sie von dort geradewegs in den Zeichenpuffer der
Leinwand. Alles andere bleibt: Griffe, Masse, Wuerfel und Biene sind weiter gewoehnliche Eintraege der Leinwand darueber.

Geht das nicht (anderes System, anderes Tk, HC_TK_BILD=1), sagt ready() Nein und present.Presenter uebernimmt wie bisher."""
import ctypes as ct
import itertools
import os
import sys

import numpy as np

_S = None                     # die Tk-Funktionen, einmal je Programm; False: geht hier nicht
_LIVE = {}                    # Nummer -> Direct
_NR = itertools.count(1)
_NEW = []                     # Direct, das gerade sein Tk-Bild anlegt
_KEEP = []                    # Rueckrufe je Anmeldung, nie wieder frei: Tk kennt den Bildtyp bis zum Programmende und ruft sie noch beim Schliessen


class _Type(ct.Structure):
    _fields_ = [('name', ct.c_char_p)] + [(k, ct.c_void_p) for k in ('create', 'get', 'display', 'free', 'delete', 'postscript', 'next', 'reserved')]


class _Info(ct.Structure):    # BITMAPINFOHEADER
    _fields_ = [('size', ct.c_uint32), ('w', ct.c_int32), ('h', ct.c_int32), ('planes', ct.c_uint16), ('bits', ct.c_uint16), ('comp', ct.c_uint32), ('bytes', ct.c_uint32),
                ('px', ct.c_int32), ('py', ct.c_int32), ('used', ct.c_uint32), ('important', ct.c_uint32)]


def _create(_interp, _name, _n, _args, _type, master, data):
    d = _NEW[-1]
    d.master = master
    data[0] = d.nr
    return 0


def _display(nr, disp, drawable, ix, iy, w, h, x, y):
    d = _LIVE.get(nr)
    if d is None or d.buf is None:
        return
    try:
        d.paint(disp, drawable, ix, iy, w, h, x, y)
    except Exception as ex:   # noqa - aus einem Rueckruf von Tk darf nichts herausfliegen
        d.bad = ex


def _delete(nr):
    _LIVE.pop(nr, None)


def _setup(tk):
    """Tk-Funktionen holen und den Bildtyp anmelden -> Funktionen oder False"""
    if sys.platform != 'win32' or os.environ.get('HC_TK_BILD') or str(tk.call('info', 'patchlevel'))[:4] != '8.6.':
        return False
    k = ct.WinDLL('kernel32')
    k.GetModuleHandleW.restype, k.GetModuleHandleW.argtypes = ct.c_void_p, [ct.c_wchar_p]
    at = k.GetModuleHandleW('tk86t.dll') or k.GetModuleHandleW('tk86.dll')
    if not at:
        return False
    lib = ct.PyDLL('tk', handle=at)                               # PyDLL: haelt die Python-Sperre, kein anderer Faden kommt dazwischen
    I, P = ct.c_int, ct.c_void_p                                  # noqa: E741
    make = ct.CFUNCTYPE(I, P, ct.c_char_p, I, P, P, P, ct.POINTER(P))
    get = ct.CFUNCTYPE(P, P, P)
    show = ct.CFUNCTYPE(None, P, P, P, I, I, I, I, I, I)
    free, gone = ct.CFUNCTYPE(None, P, P), ct.CFUNCTYPE(None, P)
    keep = make(_create), get(lambda _win, data: data), show(_display), free(lambda _i, _d: None), gone(_delete)
    t = _Type(b'hcbild', *(ct.cast(f, P).value for f in keep), None, None, None)
    lib.Tk_CreateImageType.restype, lib.Tk_CreateImageType.argtypes = None, [P]
    lib.Tk_ImageChanged.restype, lib.Tk_ImageChanged.argtypes = None, [P] + [I] * 6
    lib.TkWinGetDrawableDC.restype, lib.TkWinGetDrawableDC.argtypes = P, [P, P, P]
    lib.TkWinReleaseDrawableDC.restype, lib.TkWinReleaseDrawableDC.argtypes = None, [P, P, P]
    gdi = ct.WinDLL('gdi32')
    gdi.SetDIBitsToDevice.argtypes = [P, I, I, ct.c_uint32, ct.c_uint32, I, I, ct.c_uint, ct.c_uint, P, P, ct.c_uint]
    _KEEP.append((keep, t))                                       # (bis 0.190.1 gab off() sie frei: Absturz beim Schliessen)
    lib.Tk_CreateImageType(ct.byref(t))
    return dict(lib=lib, gdi=gdi)


def ready(widget):
    """Geht der kurze Weg hier?"""
    global _S
    if _S is None:
        try:
            _S = _setup(widget.tk)
        except Exception as ex:   # noqa
            print('Schnelle Bildausgabe aus:', ex, file=sys.stderr)
            _S = False
    return bool(_S)


class Direct:
    """Zeigt Roh-Bilder auf einer Leinwand. buffer(w, h) gibt den Speicher, in den die Grafikkarte schreibt; show() legt das Bild an"""
    bgra = True

    def __init__(self, canvas):
        if not ready(canvas):
            raise RuntimeError('nicht verfuegbar')
        self.c, self.nr, self.master, self.bad = canvas, next(_NR), None, None
        self.buf, self.size, self.info, self._none = None, None, None, 0
        self.stats = dict(full=0, paint=0)
        self._state = ct.create_string_buffer(64)
        _NEW.append(self)
        try:
            self.name = canvas.tk.call('image', 'create', 'hcbild', 'hcbild%d' % self.nr)
        finally:
            _NEW.pop()
        _LIVE[self.nr] = self

    def buffer(self, w, h):
        """Speicher fuer das naechste Bild: h Zeilen (unterste zuerst) mit w Punkten BGRA"""
        if self.size != (w, h):
            self.buf, self.size = np.zeros((h, w, 4), np.uint8), (w, h)
            self.info = _Info(40, w, h, 1, 32, 0, 0, 0, 0, 0, 0)
            _S['lib'].Tk_ImageChanged(self.master, 0, 0, w, h, w, h)
        return self.buf

    def show(self, _raw=None, _w=None, _h=None, moved=False):   # noqa: ARG002 - Aufruf wie present.Presenter.show
        if self.bad is not None:
            raise RuntimeError(self.bad)
        self.stats['full'] += 1
        self.c.create_image(0, 0, anchor='nw', image=self.name)

    def paint(self, disp, drawable, ix, iy, w, h, x, y):
        """Tk malt den Ausschnitt (ix, iy, w, h) an die Stelle (x, y) seines Zeichenpuffers"""
        lib, H = _S['lib'], self.size[1]
        dc = lib.TkWinGetDrawableDC(disp, drawable, self._state)
        try:
            n = _S['gdi'].SetDIBitsToDevice(dc, x, y, w, h, ix, H - iy - h, 0, H, self.buf.ctypes.data, ct.byref(self.info), 0)
        finally:
            lib.TkWinReleaseDrawableDC(drawable, dc, self._state)
        self.stats['paint'] += 1
        self._none = 0 if n else self._none + 1
        if self._none > 3:                                        # Windows malt nichts: lieber der alte Weg als ein leeres Fenster
            raise RuntimeError('SetDIBitsToDevice')

    def close(self):
        try:
            self.c.tk.call('image', 'delete', self.name)
        except Exception:   # noqa
            pass
        _LIVE.pop(self.nr, None)


def off(why=''):
    """Hat nicht geklappt: ab jetzt der alte Weg"""
    global _S
    print('Schnelle Bildausgabe aus:', why, file=sys.stderr)
    _S = False


def make(canvas):
    """Der schnellste Weg, der hier geht: Direct, sonst present.Presenter"""
    if ready(canvas):
        try:
            return Direct(canvas)
        except Exception as ex:   # noqa
            off(ex)
    from . import present
    return present.Presenter(canvas)
