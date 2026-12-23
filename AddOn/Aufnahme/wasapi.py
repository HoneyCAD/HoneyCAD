# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - Ton ueber WASAPI (Teil von Windows, per ctypes/COM): Mikrofone/Eingaenge und Systemton (Loopback eines
Wiedergabegeraets). Windows wandelt selbst in 48 kHz, 16 Bit, Stereo um (AUTOCONVERTPCM)."""
import ctypes
from ctypes import wintypes as W

from .mfwriter import GUID, guid, _call, _release, VP

RATE, CH = 48000, 2
CLSID_ENUM = guid('bcde0395-e52f-467c-8e3d-c4579291692e')
IID_ENUM = guid('a95664d2-9614-4f35-a746-de8db63617e6')
IID_CLIENT = guid('1cb9ad4c-dbfa-4c32-b178-c2f568a703b2')
IID_CAPTURE = guid('c8adbd64-e71e-48a0-a4de-185c395cd317')
PG = ctypes.POINTER(GUID)


class PROPERTYKEY(ctypes.Structure):
    _fields_ = [('fmtid', GUID), ('pid', W.DWORD)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [('vt', ctypes.c_ushort), ('r1', ctypes.c_ushort), ('r2', ctypes.c_ushort), ('r3', ctypes.c_ushort),
                ('p', VP), ('p2', VP)]


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [('tag', W.WORD), ('ch', W.WORD), ('rate', W.DWORD), ('bps', W.DWORD), ('align', W.WORD), ('bits', W.WORD),
                ('cb', W.WORD)]


NAME = PROPERTYKEY(guid('a45c254e-df1c-4efd-8020-67d146a850e0'), 14)
_ole = {}


def ole():
    if not _ole:
        o = ctypes.WinDLL('ole32')
        o.CoInitializeEx.argtypes, o.CoInitializeEx.restype = [VP, W.DWORD], ctypes.c_long
        o.CoCreateInstance.argtypes, o.CoCreateInstance.restype = [PG, VP, W.DWORD, PG, ctypes.POINTER(VP)], ctypes.HRESULT
        o.CoTaskMemFree.argtypes = [VP]
        o.PropVariantClear.argtypes = [ctypes.POINTER(PROPVARIANT)]
        _ole['o'] = o
    return _ole['o']


def _enum():
    e = VP()
    ole().CoCreateInstance(ctypes.byref(CLSID_ENUM), None, 0x17, ctypes.byref(IID_ENUM), ctypes.byref(e))
    return e


def _id(dev):
    s = VP()
    _call(dev, 5, (ctypes.POINTER(VP),), ctypes.byref(s))
    r = ctypes.wstring_at(s.value)
    ole().CoTaskMemFree(s)
    return r


def _name(dev):
    ps, pv = VP(), PROPVARIANT()
    try:
        _call(dev, 4, (W.DWORD, ctypes.POINTER(VP)), 0, ctypes.byref(ps))
        _call(ps, 5, (ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)), ctypes.byref(NAME), ctypes.byref(pv))
        return ctypes.wstring_at(pv.p) if pv.vt == 31 and pv.p else '?'
    except OSError:
        return '?'
    finally:
        ole().PropVariantClear(ctypes.byref(pv))
        _release(ps)


def devices():
    """[{'kind': 'loop'|'mic', 'id', 'name', 'default'}] - Systemton zuerst (Wiedergabegeraete), dann Eingaenge"""
    out = []
    ole().CoInitializeEx(None, 0)
    e = _enum()
    try:
        for flow, kind in ((0, 'loop'), (1, 'mic')):
            dflt = ''
            d = VP()
            try:
                _call(e, 4, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(VP)), flow, 0, ctypes.byref(d))
                dflt = _id(d)
            except OSError:
                pass
            finally:
                _release(d)
            col, n = VP(), ctypes.c_uint()
            _call(e, 3, (ctypes.c_int, W.DWORD, ctypes.POINTER(VP)), flow, 1, ctypes.byref(col))
            try:
                _call(col, 3, (ctypes.POINTER(ctypes.c_uint),), ctypes.byref(n))
                for i in range(n.value):
                    dev = VP()
                    _call(col, 4, (ctypes.c_uint, ctypes.POINTER(VP)), i, ctypes.byref(dev))
                    try:
                        i_d = _id(dev)
                        out.append(dict(kind=kind, id=i_d, name=_name(dev), default=i_d == dflt))
                    finally:
                        _release(dev)
            finally:
                _release(col)
    finally:
        _release(e)
    out.sort(key=lambda x: (x['kind'] != 'loop', not x['default'], x['name'].lower()))
    return out


class Capture:
    """Ton von einem Geraet (id; leer = Standardgeraet). loop=True: Systemton eines Wiedergabegeraets. Aufrufer hat COM (MTA)."""

    def __init__(self, dev_id='', loop=True):
        self.client = self.cap = None
        e = _enum()
        dev = VP()
        try:
            if dev_id:
                _call(e, 5, (W.LPCWSTR, ctypes.POINTER(VP)), dev_id, ctypes.byref(dev))
            else:
                _call(e, 4, (ctypes.c_int, ctypes.c_int, ctypes.POINTER(VP)), 0 if loop else 1, 0, ctypes.byref(dev))
            self.name = _name(dev)
            cl = VP()
            _call(dev, 3, (PG, W.DWORD, VP, ctypes.POINTER(VP)), ctypes.byref(IID_CLIENT), 0x17, None, ctypes.byref(cl))
            self.client = cl
        finally:
            _release(dev)
            _release(e)
        try:
            fmt = WAVEFORMATEX(1, CH, RATE, RATE * CH * 2, CH * 2, 16, 0)
            flags = 0x80000000 | 0x08000000 | (0x00020000 if loop else 0)   # AUTOCONVERTPCM | SRC_DEFAULT_QUALITY | LOOPBACK
            _call(cl, 3, (ctypes.c_int, W.DWORD, ctypes.c_longlong, ctypes.c_longlong, ctypes.POINTER(WAVEFORMATEX), VP),
                  0, flags, 2000000, 0, ctypes.byref(fmt), None)
            cp = VP()
            _call(cl, 14, (PG, ctypes.POINTER(VP)), ctypes.byref(IID_CAPTURE), ctypes.byref(cp))
            self.cap = cp
            _call(cl, 10, ())                     # Start
        except Exception:
            self.close()
            raise

    def read(self):
        """alles, was seit dem letzten Aufruf da ist -> bytes (16 Bit Stereo, 4 Bytes je Zeitpunkt)"""
        out = []
        n = ctypes.c_uint32()
        _call(self.cap, 5, (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(n))
        while n.value:
            data, fr, fl = VP(), ctypes.c_uint32(), W.DWORD()
            _call(self.cap, 3, (ctypes.POINTER(VP), ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(W.DWORD), VP, VP),
                  ctypes.byref(data), ctypes.byref(fr), ctypes.byref(fl), None, None)
            k = fr.value * CH * 2
            out.append(bytes(k) if (fl.value & 2) or not data.value else ctypes.string_at(data.value, k))
            _call(self.cap, 4, (ctypes.c_uint32,), fr.value)
            _call(self.cap, 5, (ctypes.POINTER(ctypes.c_uint32),), ctypes.byref(n))
        return b''.join(out)

    def close(self):
        if self.client:
            try:
                _call(self.client, 11, ())        # Stop
            except OSError:
                pass
        _release(self.cap)
        _release(self.client)
        self.cap = self.client = None
