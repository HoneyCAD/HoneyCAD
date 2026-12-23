# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - Bildschirmbild ueber die DXGI-Desktop-Duplizierung (Teil von Windows, per ctypes/COM, seit Add-on 0.3.0).

Viel schneller als GDI-BitBlt (das zwingt DWM, das ganze Bild von der Grafikkarte zurueckzulesen): die Grafikkarte kopiert nur den
Ausschnitt in eine Textur, die dann gelesen wird. Faehrt der Ausschnitt mit der Maus (wide, 0.4.0), bleibt der ganze
Bildschirm als Textur auf der Grafikkarte: so stimmt der Ausschnitt auch, wenn sich seit dem letzten Bild nur seine Lage geaendert hat. Fenster mit WDA_EXCLUDEFROMCAPTURE (der rote Punkt) fehlen auch hier; der Mauszeiger
ist nicht im Bild (wir zeichnen ihn selbst). Geht etwas nicht (anderer Grafikchip, gedrehter Bildschirm, Fernsitzung ...), wirft
Duplicator einen OSError - capture.py nimmt dann GDI."""
import ctypes
from ctypes import wintypes as W

from .mfwriter import GUID, guid, VP

PG = ctypes.POINTER(GUID)
IID_FACTORY1 = guid('770aae78-f26f-4dba-a829-253c83d1b387')
IID_OUTPUT1 = guid('00cddea8-939b-4b83-a340-a685226666cc')
IID_TEX2D = guid('6f15aaf2-d208-4e89-9ab4-489535d34f9c')
WAIT_TIMEOUT = -2005270489        # 0x887A0027 DXGI_ERROR_WAIT_TIMEOUT: kein neues Bild seit dem letzten
ACCESS_LOST = -2005270490         # 0x887A0026 DXGI_ERROR_ACCESS_LOST: Modus gewechselt, neu anfangen


class OUTPUT_DESC(ctypes.Structure):
    _fields_ = [('name', W.WCHAR * 32), ('l', W.LONG), ('t', W.LONG), ('r', W.LONG), ('b', W.LONG), ('attached', W.BOOL),
                ('rotation', W.UINT), ('monitor', VP)]


class TEX_DESC(ctypes.Structure):
    _fields_ = [('w', W.UINT), ('h', W.UINT), ('mips', W.UINT), ('arr', W.UINT), ('fmt', W.UINT), ('count', W.UINT),
                ('quality', W.UINT), ('usage', W.UINT), ('bind', W.UINT), ('cpu', W.UINT), ('misc', W.UINT)]


class MAPPED(ctypes.Structure):
    _fields_ = [('data', VP), ('pitch', W.UINT), ('depth', W.UINT)]


class BOX(ctypes.Structure):
    _fields_ = [('l', W.UINT), ('t', W.UINT), ('f', W.UINT), ('r', W.UINT), ('b', W.UINT), ('k', W.UINT)]


_protos = {}


def _fn(obj, idx, types, res):
    key = (types, res)
    p = _protos.get(key)
    if p is None:
        p = _protos[key] = ctypes.WINFUNCTYPE(res, VP, *types)
    return p(ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(VP)))[0][idx])


def _hr(obj, idx, types, *a):
    """Methode mit HRESULT -> int (kein Ausnahme-Wurf: manche Rueckgaben wie WAIT_TIMEOUT sind normal)"""
    return _fn(obj, idx, types, ctypes.c_long)(obj, *a)


def _void(obj, idx, types, *a):
    _fn(obj, idx, types, None)(obj, *a)


def _ok(hr, what):
    if hr < 0:
        raise OSError('%s: 0x%08X' % (what, hr & 0xFFFFFFFF))


def _rel(obj):
    if obj:
        _fn(obj, 2, (), ctypes.c_ulong)(obj)


class Duplicator:
    """Ausschnitt rect = (x, y, b, h) in echten Bildpunkten (aufrufender Faden DPI-bewusst!). grab(px) schreibt das Bild in das
    numpy-Feld px (h, b, 4, BGRX) - ohne neues Bild seit dem letzten Mal bleibt px, wie es ist. Nur in EINEM Faden benutzen.
    have: es kam schon ein echtes Bild (vorher ist px leer - das allererste Bild von Windows ist oft schwarz und zaehlt nicht)"""

    def __init__(self, rect, wide=False):
        self.dev = self.ctx = self.out = self.dup = self.stage = self.full = None
        self.rect = tuple(int(v) for v in rect)
        self.wide = bool(wide)
        self.have = self.moved = False
        self.fresh = 0                      # wie viele neue Bilder kamen (Messung)
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _open(self):
        x, y, w, h = self.rect
        dxgi, d3d = ctypes.WinDLL('dxgi'), ctypes.WinDLL('d3d11')
        dxgi.CreateDXGIFactory1.argtypes, dxgi.CreateDXGIFactory1.restype = [PG, ctypes.POINTER(VP)], ctypes.c_long
        d3d.D3D11CreateDevice.argtypes = [VP, W.UINT, VP, W.UINT, VP, W.UINT, W.UINT, ctypes.POINTER(VP), VP, ctypes.POINTER(VP)]
        d3d.D3D11CreateDevice.restype = ctypes.c_long
        fac = VP()
        _ok(dxgi.CreateDXGIFactory1(ctypes.byref(IID_FACTORY1), ctypes.byref(fac)), 'CreateDXGIFactory1')
        try:
            found = None
            i = 0
            while found is None:                           # Grafikchip und Bildschirm suchen, auf dem der Ausschnitt liegt
                ad = VP()
                if _hr(fac, 7, (W.UINT, ctypes.POINTER(VP)), i, ctypes.byref(ad)) < 0:
                    break
                j = 0
                while True:
                    op = VP()
                    if _hr(ad, 7, (W.UINT, ctypes.POINTER(VP)), j, ctypes.byref(op)) < 0:
                        break
                    dsc = OUTPUT_DESC()
                    _hr(op, 7, (ctypes.POINTER(OUTPUT_DESC),), ctypes.byref(dsc))
                    if dsc.l <= x and dsc.t <= y and x + w <= dsc.r and y + h <= dsc.b and dsc.attached:
                        found = (ad, op, dsc)
                        break
                    _rel(op)
                    j += 1
                if found is None:
                    _rel(ad)
                i += 1
        finally:
            _rel(fac)
        if found is None:
            raise OSError('Ausschnitt liegt nicht ganz auf einem Bildschirm')
        ad, op, dsc = found
        try:
            if dsc.rotation not in (0, 1):
                raise OSError('gedrehter Bildschirm')
            self.ox, self.oy = dsc.l, dsc.t
            self.ow, self.oh = dsc.r - dsc.l, dsc.b - dsc.t
            dev, ctx = VP(), VP()
            _ok(d3d.D3D11CreateDevice(ad, 0, None, 0, None, 0, 7, ctypes.byref(dev), None, ctypes.byref(ctx)), 'D3D11CreateDevice')
            self.dev, self.ctx = dev, ctx
            o1 = VP()
            _ok(_hr(op, 0, (PG, ctypes.POINTER(VP)), ctypes.byref(IID_OUTPUT1), ctypes.byref(o1)), 'IDXGIOutput1')
            self.out = o1
        finally:
            _rel(op)
            _rel(ad)
        self._dup()
        td = TEX_DESC(w, h, 1, 1, 87, 1, 0, 3, 0, 0x20000, 0)       # B8G8R8A8, STAGING, CPU lesen
        st = VP()
        _ok(_hr(self.dev, 5, (ctypes.POINTER(TEX_DESC), VP, ctypes.POINTER(VP)), ctypes.byref(td), None, ctypes.byref(st)),
            'CreateTexture2D')
        self.stage = st
        if self.wide:                                               # ganzer Bildschirm, bleibt auf der Grafikkarte (DEFAULT)
            td = TEX_DESC(self.ow, self.oh, 1, 1, 87, 1, 0, 0, 8, 0, 0)
            fu = VP()
            _ok(_hr(self.dev, 5, (ctypes.POINTER(TEX_DESC), VP, ctypes.POINTER(VP)), ctypes.byref(td), None, ctypes.byref(fu)),
                'CreateTexture2D')
            self.full = fu
        self.box = BOX(x - self.ox, y - self.oy, 0, x - self.ox + w, y - self.oy + h, 1)

    def _dup(self):
        if self.dup:
            _rel(self.dup)
            self.dup = None
        d = VP()
        _ok(_hr(self.out, 22, (VP, ctypes.POINTER(VP)), self.dev, ctypes.byref(d)), 'DuplicateOutput')
        self.dup = d
        mode = (W.UINT * 16)()                               # DXGI_OUTDUPL_DESC: beginnt mit Breite und Hoehe
        _void(d, 7, (VP,), ctypes.byref(mode))
        if (mode[0], mode[1]) != (self.ow, self.oh):
            raise OSError('Bildschirmaufloesung gewechselt')

    def move(self, x, y):
        """Ausschnitt verschoben (gleiche Groesse). Nicht mehr ganz auf demselben Bildschirm -> OSError"""
        w, h = self.rect[2], self.rect[3]
        if x < self.ox or y < self.oy or x + w > self.ox + self.ow or y + h > self.oy + self.oh:
            raise OSError('Ausschnitt liegt nicht mehr ganz auf dem Bildschirm')
        self.rect = (int(x), int(y), w, h)
        self.moved = True
        self.box = BOX(x - self.ox, y - self.oy, 0, x - self.ox + w, y - self.oy + h, 1)

    def grab(self, px, timeout_ms=0):
        """neues Bild (falls da) in px kopieren -> True, wenn es neu war"""
        new = self._next(timeout_ms)
        if self.full:
            if not self.have or not (new or self.moved):
                return False
            self._copy(self.full)                            # der Ausschnitt aus dem gemerkten ganzen Bild
        elif not new:
            return False
        self.moved = False
        m = MAPPED()
        _ok(_hr(self.ctx, 14, (VP, W.UINT, W.UINT, W.UINT, ctypes.POINTER(MAPPED)), self.stage, 0, 1, 0, ctypes.byref(m)), 'Map')
        try:
            import numpy as np
            h, w = px.shape[:2]
            src = np.ctypeslib.as_array((ctypes.c_ubyte * (m.pitch * h)).from_address(m.data)).reshape(h, m.pitch)
            px.reshape(h, w * 4)[:] = src[:, :w * 4]
        finally:
            _void(self.ctx, 15, (VP, W.UINT), self.stage, 0)
        self.fresh += 1
        return True

    def _copy(self, tex):
        _void(self.ctx, 46, (VP, W.UINT, W.UINT, W.UINT, W.UINT, VP, W.UINT, ctypes.POINTER(BOX)),
              self.stage, 0, 0, 0, 0, tex, 0, ctypes.byref(self.box))

    def _next(self, timeout_ms):
        """neues Bild des Bildschirms holen (wide: ganz merken, sonst gleich den Ausschnitt) -> True, wenn eins da war"""
        info = (ctypes.c_int64 * 8)()                        # [0] = LastPresentTime
        res = VP()
        hr = _hr(self.dup, 8, (W.UINT, VP, ctypes.POINTER(VP)), timeout_ms, ctypes.byref(info), ctypes.byref(res))
        if hr == WAIT_TIMEOUT:
            return False
        if hr == ACCESS_LOST:
            self._dup()
            return False
        _ok(hr, 'AcquireNextFrame')
        try:
            if not info[0]:                                  # nur der Mauszeiger hat sich bewegt; ganz am Anfang: noch schwarz
                return False
            tex = VP()
            _ok(_hr(res, 0, (PG, ctypes.POINTER(VP)), ctypes.byref(IID_TEX2D), ctypes.byref(tex)), 'ID3D11Texture2D')
            try:
                if self.full:
                    _void(self.ctx, 47, (VP, VP), self.full, tex)         # CopyResource
                else:
                    self._copy(tex)
            finally:
                _rel(tex)
            self.have = True
            return True
        finally:
            _rel(res)
            _hr(self.dup, 14, ())                            # ReleaseFrame

    def close(self):
        for a in ('stage', 'full', 'dup', 'out', 'ctx', 'dev'):
            o = getattr(self, a, None)
            if o:
                try:
                    _rel(o)
                except OSError:
                    pass
            setattr(self, a, None)
