# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - MP4 schreiben ueber Media Foundation (Teil von Windows, per ctypes/COM).

Es wird KEIN Codec mitgeliefert: der Sink Writer nimmt den Encoder, den Windows (oder der Grafiktreiber) mitbringt; dessen
Patentlizenz traegt der Hersteller (Recherche: Claude-Context/WISSEN/Recorder_Auftrag.md). Eingabe: Bilder BGRX (RGB32), von oben
nach unten; der Sink Writer wandelt selbst nach NV12 um."""
import ctypes
import threading
import uuid
from ctypes import wintypes as W

HR = ctypes.HRESULT
VP = ctypes.c_void_p


class GUID(ctypes.Structure):
    _fields_ = [('d1', ctypes.c_uint32), ('d2', ctypes.c_uint16), ('d3', ctypes.c_uint16), ('d4', ctypes.c_ubyte * 8)]


def guid(s):
    g = GUID()
    ctypes.memmove(ctypes.byref(g), uuid.UUID(s).bytes_le, 16)
    return g


def _fourcc(s):
    return guid('%08x-0000-0010-8000-00aa00389b71' % int.from_bytes(s.encode('ascii'), 'little'))


class TYPEINFO(ctypes.Structure):
    _fields_ = [('major', GUID), ('sub', GUID)]


MF_VERSION = 0x00020070
MT_MAJOR = guid('48eba18e-f8c9-4687-bf11-0a74c9f96a8f')
MT_SUBTYPE = guid('f7e34c9a-42e8-4714-b74b-cb29d72c35e5')
MT_BITRATE = guid('20332624-fb0d-4d9e-bd0d-cbf6786c102e')
MT_INTERLACE = guid('e2724bb8-e676-4806-b4b2-a8d6efb44ccd')
MT_SIZE = guid('1652c33d-d6b2-4012-b834-72030849a37d')
MT_RATE = guid('c459a2e8-3d2c-4e44-b132-fee5156c7bb0')
MT_PAR = guid('c6376a1e-8d0a-4027-be45-6d9a0ad39bb6')
MT_STRIDE = guid('644b4e48-1e02-4516-b0eb-c01ca9d49ac6')
MT_PROFILE = guid('ad76a80b-2d5c-4e0b-b375-64e520137036')
VIDEO = guid('73646976-0000-0010-8000-00aa00389b71')
RGB32 = guid('00000016-0000-0010-8000-00aa00389b71')
HW = guid('a634a91c-822b-41b9-a494-4de4643612b0')            # MF_READWRITE_ENABLE_HARDWARE_TRANSFORMS
CONTAINER = guid('150ff23f-4abc-478b-ac4f-e1916fba1cca')     # MF_TRANSCODE_CONTAINERTYPE
MPEG4 = guid('dc6cd05d-b9d0-40ef-bd35-fa622c1ab28a')
ENCODER = guid('f79eac7d-e545-4387-bdee-d647d7bde42a')       # MFT_CATEGORY_VIDEO_ENCODER
FRIENDLY = guid('314ffbae-5b41-4c95-9c19-4e7d586face3')      # MFT_FRIENDLY_NAME_Attribute
AUDIO = guid('73647561-0000-0010-8000-00aa00389b71')
AAC = guid('00001610-0000-0010-8000-00aa00389b71')
PCM = guid('00000001-0000-0010-8000-00aa00389b71')
A_CH = guid('37e48bf5-645e-4c5b-89de-ada9e29b696a')
A_RATE = guid('5faeeae7-0290-4c31-9e8a-c534f68d9dba')
A_BYTES = guid('1aab75c8-cfef-451c-ab95-ac034b8e1731')
A_ALIGN = guid('322de230-9eeb-43bd-ab7a-ff412251541d')
A_BITS = guid('f2deb57f-40fa-4764-aa33-ed4f2d1ff669')
CODECS = {'H.264': _fourcc('H264'), 'H.265 (HEVC)': _fourcc('HEVC'), 'AV1': _fourcc('AV01')}

_dll = {}


def _lib():
    if not _dll:
        mp = ctypes.WinDLL('mfplat')
        rw = ctypes.WinDLL('mfreadwrite')
        ole = ctypes.WinDLL('ole32')
        for f, a in (('MFStartup', [W.ULONG, W.DWORD]), ('MFShutdown', []), ('MFCreateAttributes', [ctypes.POINTER(VP), ctypes.c_uint32]),
                     ('MFCreateMediaType', [ctypes.POINTER(VP)]), ('MFCreateSample', [ctypes.POINTER(VP)]),
                     ('MFCreateMemoryBuffer', [W.DWORD, ctypes.POINTER(VP)]),
                     ('MFTEnumEx', [GUID, ctypes.c_uint32, ctypes.POINTER(TYPEINFO), ctypes.POINTER(TYPEINFO),
                                    ctypes.POINTER(ctypes.POINTER(VP)), ctypes.POINTER(ctypes.c_uint32)])):
            getattr(mp, f).argtypes = a
            getattr(mp, f).restype = HR
        rw.MFCreateSinkWriterFromURL.argtypes = [W.LPCWSTR, VP, VP, ctypes.POINTER(VP)]
        rw.MFCreateSinkWriterFromURL.restype = HR
        ole.CoInitializeEx.argtypes = [VP, W.DWORD]
        ole.CoInitializeEx.restype = ctypes.c_long          # S_FALSE / anderer Modus: kein Fehler fuer uns
        ole.CoTaskMemFree.argtypes = [VP]
        _dll.update(mp=mp, rw=rw, ole=ole)
    return _dll


_protos = {}


def _call(obj, idx, types, *args):
    """COM-Methode Nummer idx der Vtable von obj aufrufen (HRESULT < 0 -> OSError)"""
    p = _protos.get(types)
    if p is None:
        p = _protos[types] = ctypes.WINFUNCTYPE(HR, VP, *types)
    vt = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(VP)))[0]
    return p(vt[idx])(obj, *args)


def _release(obj):
    if obj:
        _call(obj, 2, ())


PG = ctypes.POINTER(GUID)


def _u32(a, key, v):
    _call(a, 21, (PG, ctypes.c_uint32), ctypes.byref(key), v)


def _u64(a, key, v):
    _call(a, 22, (PG, ctypes.c_uint64), ctypes.byref(key), v)


def _guid(a, key, g):
    _call(a, 24, (PG, PG), ctypes.byref(key), ctypes.byref(g))


def _type(sub, w, h, fps):
    t = VP()
    _lib()['mp'].MFCreateMediaType(ctypes.byref(t))
    _guid(t, MT_MAJOR, VIDEO)
    _guid(t, MT_SUBTYPE, sub)
    _u32(t, MT_INTERLACE, 2)                    # progressiv
    _u64(t, MT_SIZE, (w << 32) | h)
    _u64(t, MT_RATE, (int(fps) << 32) | 1)
    _u64(t, MT_PAR, (1 << 32) | 1)
    return t


def _atype(sub, rate, ch, bps):
    t = VP()
    _lib()['mp'].MFCreateMediaType(ctypes.byref(t))
    _guid(t, MT_MAJOR, AUDIO)
    _guid(t, MT_SUBTYPE, sub)
    _u32(t, A_BITS, 16)
    _u32(t, A_RATE, rate)
    _u32(t, A_CH, ch)
    _u32(t, A_BYTES, bps)
    if sub is PCM:
        _u32(t, A_ALIGN, ch * 2)
    return t


def bitrate(w, h, fps):
    """Datenrate fuer Bildschirm-Inhalt: 0,12 Bit je Bildpunkt, 1,5 .. 80 MBit/s"""
    return int(min(80e6, max(1.5e6, w * h * fps * 0.12)))


class Writer:
    """MP4-Datei mit einer Videospur. Nur aus EINEM Faden benutzen (dort wird COM gestartet)."""

    def __init__(self, path, w, h, fps, codec='H.264', rate=None, hw=True, audio=False, src=None):
        """src = (b, h) der gelieferten Bilder, wenn sie groesser sind als das Video: dann verkleinert Media Foundation (0.3.0)"""
        d = _lib()
        self.w, self.h, self.fps = int(w), int(h), int(fps)
        self.sw = None
        self.sw_, self.sh_ = (int(src[0]), int(src[1])) if src else (self.w, self.h)
        self.n = self.sw_ * self.sh_ * 4
        d['ole'].CoInitializeEx(None, 0)
        d['mp'].MFStartup(MF_VERSION, 0)
        try:
            a = VP()
            d['mp'].MFCreateAttributes(ctypes.byref(a), 2)
            _u32(a, HW, 1 if hw else 0)
            _guid(a, CONTAINER, MPEG4)
            sw = VP()
            try:
                d['rw'].MFCreateSinkWriterFromURL(path, None, a, ctypes.byref(sw))
            finally:
                _release(a)
            self.sw = sw
            out = _type(CODECS[codec], self.w, self.h, fps)
            _u32(out, MT_BITRATE, rate or bitrate(self.w, self.h, fps))
            if codec == 'H.264':
                _u32(out, MT_PROFILE, 100)       # High-Profil (kleinere Dateien als Baseline)
            idx = W.DWORD()
            try:
                _call(sw, 3, (VP, ctypes.POINTER(W.DWORD)), out, ctypes.byref(idx))
            finally:
                _release(out)
            self.idx = idx.value
            inp = _type(RGB32, self.sw_, self.sh_, fps)
            _u32(inp, MT_STRIDE, self.sw_ * 4)   # positiv = von oben nach unten
            try:
                _call(sw, 4, (W.DWORD, VP, VP), self.idx, inp, None)
            finally:
                _release(inp)
            self.aidx = None
            if audio:                            # Ton: 48 kHz 16 Bit Stereo -> AAC 192 kBit/s
                ao = _atype(AAC, 48000, 2, 24000)
                try:
                    _call(sw, 3, (VP, ctypes.POINTER(W.DWORD)), ao, ctypes.byref(idx))
                finally:
                    _release(ao)
                self.aidx = idx.value
                ai = _atype(PCM, 48000, 2, 192000)
                try:
                    _call(sw, 4, (W.DWORD, VP, VP), self.aidx, ai, None)
                finally:
                    _release(ai)
            _call(sw, 5, ())                     # BeginWriting
        except Exception:
            self.close()
            raise

    def write(self, ptr, t100, d100, n=None, stream=None):
        """ein Bild (Zeiger auf w*h*4 Bytes BGRX) zur Zeit t100 (100 ns) mit Dauer d100; mit n/stream: Ton (n Bytes PCM)"""
        d = _lib()['mp']
        n = self.n if n is None else n
        buf, smp = VP(), VP()
        try:
            d.MFCreateMemoryBuffer(n, ctypes.byref(buf))
            p = VP()
            _call(buf, 3, (ctypes.POINTER(VP), VP, VP), ctypes.byref(p), None, None)
            ctypes.memmove(p, ptr, n)
            _call(buf, 4, ())
            _call(buf, 6, (W.DWORD,), n)
            d.MFCreateSample(ctypes.byref(smp))
            _call(smp, 42, (VP,), buf)
            _call(smp, 36, (ctypes.c_longlong,), int(t100))
            _call(smp, 38, (ctypes.c_longlong,), int(d100))
            _call(self.sw, 6, (W.DWORD, VP), self.idx if stream is None else stream, smp)
        finally:
            _release(smp)
            _release(buf)

    def write_audio(self, pcm, t100):
        """Ton (bytes, 16 Bit Stereo 48 kHz) ab Zeit t100"""
        if self.aidx is None or not pcm:
            return
        b = ctypes.create_string_buffer(pcm, len(pcm))
        self.write(b, t100, round(len(pcm) / 4 * 1e7 / 48000), len(pcm), self.aidx)

    def finish(self):
        """Datei abschliessen (Finalize) und freigeben"""
        try:
            if self.sw:
                _call(self.sw, 11, ())
        finally:
            self.close()

    def close(self):
        d = _lib()
        if self.sw:
            try:
                _release(self.sw)
            except OSError:
                pass
            self.sw = None
        d['mp'].MFShutdown()
        d['ole'].CoUninitialize()


def encoders():
    """{'H.264': [Namen der Encoder], ...} - nur Codecs, fuer die Windows/der Treiber einen Encoder hat (MFTEnumEx)"""
    res = {}

    def run():
        try:
            d = _lib()
        except OSError:
            return
        d['ole'].CoInitializeEx(None, 0)
        d['mp'].MFStartup(MF_VERSION, 0)
        try:
            for key, sub in CODECS.items():
                info = TYPEINFO(VIDEO, sub)
                arr, n = ctypes.POINTER(VP)(), ctypes.c_uint32()
                try:
                    d['mp'].MFTEnumEx(ENCODER, 0x47, None, ctypes.byref(info), ctypes.byref(arr), ctypes.byref(n))
                except OSError:
                    continue
                names = []
                for i in range(n.value):
                    act = arr[i]
                    s, ln = VP(), ctypes.c_uint32()
                    try:
                        _call(act, 13, (PG, ctypes.POINTER(VP), ctypes.POINTER(ctypes.c_uint32)), ctypes.byref(FRIENDLY),
                              ctypes.byref(s), ctypes.byref(ln))
                        names.append(ctypes.wstring_at(s.value))
                        d['ole'].CoTaskMemFree(s)
                    except OSError:
                        names.append('?')
                    _release(act)
                if n.value:
                    d['ole'].CoTaskMemFree(arr)
                if names:
                    res[key] = names
        finally:
            d['mp'].MFShutdown()
            d['ole'].CoUninitialize()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(15)
    return res
