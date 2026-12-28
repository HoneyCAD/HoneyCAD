# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Raeumliche Tiefe aus einem einzelnen Bild (ohne Tk), seit 0.184.0: was ist vorn, was ist hinten?

Modell: Depth Anything V2 Small (Apache-2.0, assets/tiefe, 50 MB), gerechnet mit ONNX Runtime (MIT) auf dem PROZESSOR - eine Grafikkarte
ist nicht noetig. Alles laeuft auf diesem PC, das Bild verlaesst ihn nicht. Die groesseren Modelle der Reihe duerfen nicht verwendet werden
(CC-BY-NC, nur nicht gewerblich: vertraegt sich nicht mit der GPL)."""
import ctypes
import hashlib
import os
import threading
import time

import numpy as np

from .i18n import T

FILE = 'depth_anything_v2_small_fp16.onnx'
PIXELS = 392000                                   # so viele Bildpunkte sieht das Modell (518 x 756): rund 0,5 GB Speicher, unabhaengig vom Bild
NEED_MB = 700                                     # so viel freier Arbeitsspeicher muss da sein
CROP_MIN = 280                                    # Ausschnitte mit weniger Bildpunkten zeigen nichts Neues
MANY_MB = 3500                                    # ab so viel freiem Speicher rechnen drei Ausschnitte gleichzeitig (je rund 0,5 GB)
GPU_MIN_GB = 4                                    # darunter gilt der Grafikspeicher als klein (nur fuer die Auskunft)
_MEAN, _STD = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)
_LOCK = threading.Lock()
_S = {'sess': None, 'err': None, 'secs': None, 'gpu': 0}
_CACHE = {}


def model_path():
    from . import aero
    return os.path.join(aero._asset_dir(), 'tiefe', FILE)


def _session():
    """Das Modell, einmal geladen. Fehler merken wir uns, damit nicht jeder Reglerzug neu versucht."""
    if _S['sess'] is None:
        if _S['err'] is not None:
            raise RuntimeError(_S['err'])
        try:
            if not os.path.isfile(model_path()):
                raise RuntimeError(T('%s fehlt') % FILE)
            import onnxruntime as ort
            try:
                ort.disable_telemetry_events()                   # die Bibliothek soll nichts melden
            except Exception:   # noqa
                pass
            so = ort.SessionOptions()
            so.log_severity_level = 4
            so.intra_op_num_threads = max(1, min(8, os.cpu_count() or 4))        # mehr Faeden je Bild bremsen eher; dafuer mehrere Ausschnitte zugleich
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC     # die hoehere Stufe stolpert ueber die 16-Bit-Zahlen des Modells
            _S['sess'] = ort.InferenceSession(model_path(), so, providers=['CPUExecutionProvider'])
        except Exception as ex:   # noqa
            _S['err'] = (str(ex).strip().splitlines() or [repr(ex)])[0][:120]
            raise RuntimeError(_S['err'])
    return _S['sess']


class _Mem(ctypes.Structure):
    _fields_ = [('n', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ('total', 'free', 'pt', 'pf', 'vt', 'vf', 'x')]


def memory():
    """-> (freier Arbeitsspeicher, vorhandener) in MB, (None, None) wenn unbekannt"""
    try:
        m = _Mem()
        m.n = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            return m.free / 1048576.0, m.total / 1048576.0
    except Exception:   # noqa
        pass
    return None, None


def cuda_card():
    """Groesste Grafikkarte mit CUDA -> (Name, Speicher in GB) oder None. Fragt nur den Treiber von NVIDIA (nvml.dll), startet nichts."""
    if _S['gpu'] == 0:
        best = None
        try:
            lib = ctypes.WinDLL(os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'nvml.dll'))
            if lib.nvmlInit_v2() == 0:
                try:
                    n = ctypes.c_uint()
                    lib.nvmlDeviceGetCount_v2(ctypes.byref(n))
                    for i in range(n.value):
                        h, nm, mem = ctypes.c_void_p(), ctypes.create_string_buffer(96), (ctypes.c_ulonglong * 3)()
                        if lib.nvmlDeviceGetHandleByIndex_v2(i, ctypes.byref(h)) == 0 and lib.nvmlDeviceGetMemoryInfo(h, mem) == 0:
                            lib.nvmlDeviceGetName(h, nm, 96)
                            if best is None or mem[0] / 1073741824.0 > best[1]:
                                best = (nm.value.decode('utf-8', 'replace'), mem[0] / 1073741824.0)
                finally:
                    lib.nvmlShutdown()
        except Exception:   # noqa
            pass
        _S['gpu'] = best
    return _S['gpu']


def status():
    """Was dieser PC kann -> dict(ok, why = 'ram' / 'start' / '', err, free (MB), secs = gemessene Dauer oder None, card)"""
    free, _total = memory()
    why = ''
    if _S['err'] is None and _S['sess'] is None and not os.path.isfile(model_path()):
        _S['err'] = T('%s fehlt') % FILE
    if _S['err'] is not None:
        why = 'start'
    elif free is not None and free < NEED_MB:
        why = 'ram'
    return dict(ok=not why, why=why, err=_S['err'], free=free, secs=_S['secs'], card=cuda_card())


def _run(L, mirror=True):
    from PIL import Image
    h, w = L.shape
    k = (PIXELS / float(w * h)) ** 0.5
    W, H = (min(148, max(8, int(round(v * k / 14.0)))) * 14 for v in (w, h))
    a = np.asarray(Image.fromarray(np.uint8(np.clip(L, 0.0, 1.0) * 255.0 + 0.5)).resize((W, H), Image.BICUBIC), np.float32) / 255.0
    a = ((np.stack([a] * 3, -1) - _MEAN) / _STD).transpose(2, 0, 1)
    s = _session()
    name = s.get_inputs()[0].name
    D = [np.asarray(s.run(None, {name: q[None]})[0][0], np.float64) for q in ((a, a[:, :, ::-1].copy()) if mirror else (a,))]
    return (D[0] + D[1][:, ::-1]) / 2.0 if mirror else D[0]      # Bild und Spiegelbild: gleicht Schieflagen aus


def levels(shape):
    """In wie viele Ausschnitte je Richtung das Bild nacheinander geteilt wird (sie ueberlappen zur Haelfte) -> z. B. [3, 5]"""
    return [n for n in (3, 5) if 2.0 * min(shape) / (n + 1) >= CROP_MIN]


def _closer(L, G, n):
    """Feine Formen nachtragen: Das Modell sieht das ganze Bild nur mit rund 500 x 750 Punkten, Augen und Haare sind darin winzig. Darum schaut es
    n x n vergroesserte Ausschnitte an. Aus jedem zaehlt nur, was fein ist - die grosse Form bleibt die des ganzen Bildes, so entstehen keine Naehte."""
    from concurrent.futures import ThreadPoolExecutor
    from scipy import ndimage as nd
    h, w = L.shape
    ph, pw = int(np.ceil(2.0 * h / (n + 1))), int(np.ceil(2.0 * w / (n + 1)))
    s = 0.06 * max(ph, pw)
    win = np.sin(np.pi * (np.arange(ph) + 0.5) / ph)[:, None] ** 2 * np.sin(np.pi * (np.arange(pw) + 0.5) / pw) ** 2
    cut = [np.s_[y:y + ph, x:x + pw] for y in np.linspace(0, h - ph, n).astype(int) for x in np.linspace(0, w - pw, n).astype(int)]

    def one(q):
        p = _resize(_run(L[q], False), pw, ph)
        a, b = nd.gaussian_filter(p, 0.5 * s), nd.gaussian_filter(G[q], 0.5 * s)
        k = max(0.0, float(np.mean((a - a.mean()) * (b - b.mean()))) / (float(a.var()) + 1e-9))        # auf das Mass des ganzen Bildes bringen
        return k * (p - nd.gaussian_filter(p, s)) * win
    free = memory()[0]
    acc, ww = np.zeros(L.shape), np.full(L.shape, 1e-9)
    with ThreadPoolExecutor(3 if free is None or free > MANY_MB else 1) as pool:
        for q, r in zip(cut, pool.map(one, cut)):
            acc[q] += r
            ww[q] += win
    return nd.gaussian_filter(G, s) + acc / ww


def _resize(D, w, h):
    from PIL import Image
    return np.asarray(Image.fromarray(np.float32(D)).resize((w, h), Image.BICUBIC), np.float64)


def depth(L, close=False):
    """Helligkeit 0..1 (Zeile 0 = oben) -> Naehe als Feld (gross = nah, Einheit beliebig). RuntimeError, wenn es hier nicht geht.
    close = auch in vergroesserten Ausschnitten hinsehen (_closer)."""
    L = np.asarray(L, np.float32)
    close = bool(close and levels(L.shape))
    key = hashlib.sha1(np.uint8(np.clip(L, 0.0, 1.0) * 255.0 + 0.5).tobytes() + repr((L.shape, close)).encode()).hexdigest()
    with _LOCK:
        if key not in _CACHE:
            st = status()
            if not st['ok']:
                raise RuntimeError(st['why'])
            t = time.time()
            try:
                _session()
                D = _run(L)
                if close:
                    D = _resize(D, L.shape[1], L.shape[0])
                    for n in levels(L.shape):
                        D = _closer(L, D, n)
            finally:
                _S['sess'] = None                                # gibt rund 0,5 GB wieder frei; laden dauert nur 0,2 s
            _S['secs'] = time.time() - t
            if len(_CACHE) > 5:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = D
        return _CACHE[key]
