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


def _run(L):
    from PIL import Image
    h, w = L.shape
    k = (PIXELS / float(w * h)) ** 0.5
    W, H = (min(148, max(8, int(round(v * k / 14.0)))) * 14 for v in (w, h))
    a = np.asarray(Image.fromarray(np.uint8(np.clip(L, 0.0, 1.0) * 255.0 + 0.5)).resize((W, H), Image.BICUBIC), np.float32) / 255.0
    a = ((np.stack([a] * 3, -1) - _MEAN) / _STD).transpose(2, 0, 1)
    s = _session()
    name = s.get_inputs()[0].name
    D = [np.asarray(s.run(None, {name: q[None]})[0][0], np.float64) for q in (a, a[:, :, ::-1].copy())]
    return (D[0] + D[1][:, ::-1]) / 2.0                          # Bild und Spiegelbild: gleicht Schieflagen aus


def depth(L):
    """Helligkeit 0..1 (Zeile 0 = oben) -> Naehe als Feld (gross = nah, Einheit beliebig). RuntimeError, wenn es hier nicht geht."""
    L = np.asarray(L, np.float32)
    key = hashlib.sha1(np.uint8(np.clip(L, 0.0, 1.0) * 255.0 + 0.5).tobytes() + repr(L.shape).encode()).hexdigest()
    with _LOCK:
        if key not in _CACHE:
            st = status()
            if not st['ok']:
                raise RuntimeError(st['why'])
            t = time.time()
            try:
                D = _run(L)
            finally:
                _S['sess'] = None                                # gibt rund 0,5 GB wieder frei; laden dauert nur 0,2 s
            _S['secs'] = time.time() - t
            if len(_CACHE) > 5:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = D
        return _CACHE[key]
