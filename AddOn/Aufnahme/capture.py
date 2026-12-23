# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - Bildschirmbereich aufnehmen (GDI BitBlt) und als MP4 schreiben (mfwriter).

Zwei Faeden, der Tk-Faden bleibt frei: der Aufnahme-Faden holt im festen Takt ein Bild (faellt eins aus, bekommt das naechste
seinen richtigen Zeitplatz), malt Klick-Kreise und Mauszeiger hinein und legt es in eine Schlange; der Encoder-Faden schreibt.
Fenster mit WDA_EXCLUDEFROMCAPTURE (der rote Punkt) liefert Windows hier gar nicht mit."""
import ctypes
import os
import queue
import threading
import time
from ctypes import wintypes as W

import numpy as np

from . import mfwriter

VP = ctypes.c_void_p
SRCCOPY = 0x00CC0020
HALFTONE = 4
CLICK_S = 0.5              # so lange waechst ein Klick-Kreis
_u = {}


class CURSORINFO(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('flags', W.DWORD), ('hCursor', VP), ('pt', W.POINT)]


class ICONINFO(ctypes.Structure):
    _fields_ = [('fIcon', W.BOOL), ('xHotspot', W.DWORD), ('yHotspot', W.DWORD), ('hbmMask', VP), ('hbmColor', VP)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', W.DWORD), ('biWidth', W.LONG), ('biHeight', W.LONG), ('biPlanes', W.WORD), ('biBitCount', W.WORD),
                ('biCompression', W.DWORD), ('biSizeImage', W.DWORD), ('biXPelsPerMeter', W.LONG), ('biYPelsPerMeter', W.LONG),
                ('biClrUsed', W.DWORD), ('biClrImportant', W.DWORD)]


def win():
    """user32/gdi32 mit festen Typen (Handles sind 64 Bit breit)"""
    if not _u:
        u, g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        for lib, f, a, r in ((u, 'GetDC', [VP], VP), (u, 'ReleaseDC', [VP, VP], ctypes.c_int),
                             (u, 'GetCursorInfo', [ctypes.POINTER(CURSORINFO)], W.BOOL),
                             (u, 'GetIconInfo', [VP, ctypes.POINTER(ICONINFO)], W.BOOL),
                             (u, 'DrawIconEx', [VP, ctypes.c_int, ctypes.c_int, VP, ctypes.c_int, ctypes.c_int, W.UINT, VP, W.UINT],
                              W.BOOL),
                             (u, 'GetAsyncKeyState', [ctypes.c_int], ctypes.c_short),
                             (u, 'GetCursorPos', [ctypes.POINTER(W.POINT)], W.BOOL), (u, 'IsIconic', [VP], W.BOOL),
                             (u, 'SetThreadDpiAwarenessContext', [VP], VP), (u, 'MonitorFromPoint', [W.POINT, W.DWORD], VP),
                             (u, 'GetSystemMetrics', [ctypes.c_int], ctypes.c_int),
                             (g, 'CreateCompatibleDC', [VP], VP), (g, 'DeleteDC', [VP], W.BOOL), (g, 'DeleteObject', [VP], W.BOOL),
                             (g, 'SelectObject', [VP, VP], VP),
                             (g, 'CreateDIBSection', [VP, VP, W.UINT, ctypes.POINTER(VP), VP, W.DWORD], VP),
                             (g, 'BitBlt', [VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, VP, ctypes.c_int,
                                            ctypes.c_int, W.DWORD], W.BOOL),
                             (g, 'StretchBlt', [VP, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, VP, ctypes.c_int,
                                                ctypes.c_int, ctypes.c_int, ctypes.c_int, W.DWORD], W.BOOL),
                             (g, 'SetStretchBltMode', [VP, ctypes.c_int], ctypes.c_int),
                             (g, 'SetBrushOrgEx', [VP, ctypes.c_int, ctypes.c_int, VP], W.BOOL), (g, 'GdiFlush', [], W.BOOL)):
            fn = getattr(lib, f)
            fn.argtypes, fn.restype = a, r
        _u.update(u=u, g=g)
    return _u['u'], _u['g']


class _Dib:
    """Speicher-Bild (32 Bit, von oben nach unten) mit numpy-Sicht auf die Bildpunkte"""

    def __init__(self, screen, w, h):
        u, g = win()
        self.dc = g.CreateCompatibleDC(screen)
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = VP()
        self.bmp = g.CreateDIBSection(screen, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        if not self.bmp or not bits.value:
            g.DeleteDC(self.dc)
            raise OSError('CreateDIBSection %dx%d' % (w, h))
        self.old = g.SelectObject(self.dc, self.bmp)
        self.px = np.ctypeslib.as_array((ctypes.c_ubyte * (w * h * 4)).from_address(bits.value)).reshape(h, w, 4)

    def free(self):
        u, g = win()
        g.SelectObject(self.dc, self.old)
        g.DeleteObject(self.bmp)
        g.DeleteDC(self.dc)


def ring(px, cx, cy, p, s=1.0):
    """gelber Klick-Kreis (weich, halb durchsichtig) in px (BGRX), p = 0..1 Alter: waechst von 7 auf 30 px (mal s = Skalierung
    des Bildschirms) und verblasst"""
    h, w = px.shape[:2]
    r = (7.0 + 23.0 * p) * s
    a0 = 0.85 * (1.0 - p)
    R = int(r + 4)
    x0, x1, y0, y1 = max(0, cx - R), min(w, cx + R + 1), max(0, cy - R), min(h, cy + R + 1)
    if x0 >= x1 or y0 >= y1 or a0 <= 0:
        return
    yy, xx = np.ogrid[y0:y1, x0:x1]
    d = np.sqrt((xx - cx) ** 2.0 + (yy - cy) ** 2.0)
    a = (np.maximum(np.clip(0.5 + 1.5 * s - np.abs(d - r), 0, 1), np.clip(r - d, 0, 1) * 0.22) * a0)[..., None]
    sub = px[y0:y1, x0:x1, :3].astype(np.float32)
    px[y0:y1, x0:x1, :3] = (sub + (np.array((0.0, 205.0, 255.0), np.float32) - sub) * a + 0.5).astype(np.uint8)


class Recorder:
    """rect = (x, y, b, h) Bildschirmbereich in ECHTEN Bildpunkten, size = (b, h) Ausgabe (kleiner = verkleinert).
    audio = None oder (Geraete-id, loop). max_bytes: ab dieser Groesse geht es in einer neuen Datei weiter (0 = nie).
    hwnd: Fenster (minimiert -> letztes Bild bleibt stehen). follow: follow.Follow - der Ausschnitt faehrt mit der Maus (0.4.0),
    size darf dann auch groesser als der Ausschnitt sein (Windows vergroessert). start() -> None oder Fehlertext."""

    def __init__(self, rect, size, fps, path, codec='H.264', cursor=True, clicks=True, audio=None, max_bytes=0, hwnd=None,
                 scale=1.0, use_dxgi=True, follow=None):
        self.rect = tuple(int(v) for v in rect)
        self.size = tuple(int(v) for v in size)
        self.fps = int(fps)
        self.path = path
        self.codec = codec
        self.cursor = cursor
        self.clicks = clicks
        self.audio = audio
        self.max_bytes = int(max_bytes or 0)
        self.hwnd = hwnd
        self.scale = float(scale)          # Bildschirm-Skalierung (Klick-Kreis waechst mit)
        self.no_click = None               # (x0, y0, x1, y1): dort keine Klick-Kreise (roter Punkt)
        self.use_dxgi = use_dxgi
        self.follow = follow
        self.track = []                    # (Zeit, x, y) des Ausschnitts je Bild (nur mit follow; Messung)
        self.method = ''                   # 'DXGI' oder 'GDI' (womit das Bild geholt wird)
        self.dxgi_error = ''
        self.paths = [path]                # alle Teile
        self.audio_name = ''
        self.audio_s = 0.0                 # aufgenommener Ton in Sekunden
        self.t0 = 0.0
        self.frames = 0            # geschrieben
        self.dropped = 0           # ausgefallene Zeitplaetze (Aufnahme zu langsam)
        self.full = 0              # Schlange voll (Encoder zu langsam)
        self.seconds = 0.0
        self.error = None
        self.done = False
        self.hw = None
        self.grab_ms = []          # Zeit je Bild im Aufnahme-Faden (Messung)
        self._clicks = []          # [t, x, y] in Bildschirm-Koordinaten
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._ready = threading.Event()
        w, h = self.rect[2], self.rect[3]                  # in der Schlange liegen Bilder in voller Groesse
        self._q = queue.Queue(max(4, min(2 * self.fps, int(6e8 / (w * h * 4)))))   # bis 2 s (Teil wechseln dauert)
        self._enc_t = self._cap_t = self._aud_t = None

    # ------------------------------------------------------------ Steuerung
    def start(self, timeout=15.0):
        self._enc_t = threading.Thread(target=self._enc, name='Aufnahme-Encoder', daemon=True)
        self._enc_t.start()
        self._ready.wait(timeout)
        if self.error:
            return self.error
        if not self._ready.is_set():
            self._stop.set()
            return 'Encoder antwortet nicht'
        return None

    def stop(self):
        self._stop.set()

    def join(self, timeout=60.0):
        for t in (self._cap_t, self._aud_t, self._enc_t):
            if t is not None:
                t.join(timeout)
        return self.done

    def add_click(self, x, y, t=None):
        n = self.no_click
        if n and n[0] <= x < n[2] and n[1] <= y < n[3]:
            return
        with self._lock:
            self._clicks.append([time.perf_counter() if t is None else t, int(x), int(y)])

    # ------------------------------------------------------------ Encoder-Faden
    def _open(self, path):
        err = None
        for hw in ((True, False) if self.hw is None else (self.hw,)):
            try:
                wr = mfwriter.Writer(path, self.size[0], self.size[1], self.fps, self.codec, hw=hw, audio=self.audio is not None,
                                     src=(self.rect[2], self.rect[3]))
                self.hw = hw
                return wr
            except OSError as ex:
                err = ex
        raise err

    def _enc(self):
        wr = cap = None
        try:
            mfwriter._lib()['ole'].CoInitializeEx(None, 0)      # COM (MTA) auch fuer die Ton-Quelle
            if self.audio is not None:
                from . import wasapi
                try:
                    cap = wasapi.Capture(self.audio[0], self.audio[1])
                except OSError as ex:
                    raise OSError('Ton: %s' % ex)
                self.audio_name = cap.name
            wr = self._open(self.path)
            n_prod = 1
            self.t0 = time.perf_counter() + 0.02
            self._cap_t = threading.Thread(target=self._cap, name='Aufnahme-Bild', daemon=True)
            self._cap_t.start()
            if cap is not None:
                n_prod = 2
                self._aud_t = threading.Thread(target=self._aud, args=(cap,), name='Aufnahme-Ton', daemon=True)
                self._aud_t.start()
            self._ready.set()
            per = 1e7 / self.fps
            off = 0.0                              # Beginn des aktuellen Teils (Sekunden)
            base, ext = os.path.splitext(self.path)
            while n_prod:
                it = self._q.get()
                if it is None:
                    n_prod -= 1
                    continue
                if it[0] == 'a':
                    t = it[1] - off
                    if t >= 0:
                        wr.write_audio(it[2], round(t * 1e7))
                    continue
                k, fr = it[1], it[2]
                t = k / self.fps
                if self.max_bytes and k % self.fps == 0 and t > off:      # einmal je Sekunde: Datei zu gross?
                    try:
                        big = os.path.getsize(self.paths[-1]) >= self.max_bytes * 0.97 - 200000
                    except OSError:
                        big = False
                    if big:
                        w2, wr = wr, None
                        w2.finish()
                        p = unique('%s (Teil %d)%s' % (base, len(self.paths) + 1, ext))
                        wr = self._open(p)
                        self.paths.append(p)
                        off = t
                wr.write(fr.ctypes.data, round(t * 1e7 - off * 1e7), round(per))
                self.frames += 1
                self.seconds = (k + 1) / self.fps
            w2, wr = wr, None
            w2.finish()
        except Exception as ex:   # noqa
            self.error = self.error or '%s: %s' % (type(ex).__name__, ex)
            self._stop.set()
            if wr is not None:
                try:
                    wr.close()
                except Exception:   # noqa
                    pass
        finally:
            end = time.time() + 5                  # Erzeuger zu Ende laufen lassen (Schlange leeren, falls hier ein Fehler war)
            while time.time() < end and any(t is not None and t.is_alive() for t in (self._cap_t, self._aud_t)):
                try:
                    self._q.get(timeout=0.1)
                except queue.Empty:
                    pass
            if cap is not None:
                cap.close()
            self._ready.set()
            self.done = True

    # ------------------------------------------------------------ Ton-Faden
    def _aud(self, cap):
        try:
            mfwriter._lib()['ole'].CoInitializeEx(None, 0)
            cap.read()                             # was vor dem Start lag, verwerfen
            ta0 = time.perf_counter()
            done = 0                               # geschriebene Zeitpunkte (48 kHz)
            while not self._stop.is_set():
                time.sleep(0.01)
                pcm = cap.read()
                now = time.perf_counter() - ta0
                if len(pcm) // 4 + done > (now + 0.25) * 48000:         # Geraet laeuft schneller als die Uhr: Rest weg
                    pcm = pcm[:max(0, int((now + 0.25) * 48000) - done) * 4]
                if not pcm and done < (now - 0.15) * 48000:              # keine Daten (Systemton still): Stille einfuegen
                    pcm = bytes((int((now - 0.05) * 48000) - done) * 4)
                if pcm:
                    t = ta0 - self.t0 + done / 48000.0
                    self._put(('a', t, pcm))
                    done += len(pcm) // 4
                    self.audio_s = done / 48000.0
        except Exception as ex:   # noqa
            self.error = self.error or 'Ton: %s: %s' % (type(ex).__name__, ex)
            self._stop.set()
        finally:
            self._put(None)

    def _put(self, it):
        """in die Schlange, notfalls warten (Ton und Ende gehen nie verloren)"""
        while True:
            try:
                self._q.put(it, timeout=0.5)
                return
            except queue.Full:
                if self._enc_t is None or not self._enc_t.is_alive():
                    return

    # ------------------------------------------------------------ Aufnahme-Faden
    def _poll(self, st):
        u, g = win()
        for i, vk in enumerate((1, 2)):           # linke, rechte Maustaste
            s = u.GetAsyncKeyState(vk)
            down = bool(s & 0x8000)
            if (down or (s & 1)) and not st[i]:
                pt = W.POINT()
                u.GetCursorPos(ctypes.byref(pt))
                self.add_click(pt.x, pt.y)
            st[i] = down

    def _draw_cursor(self, dc, cache):
        u, g = win()
        ci = CURSORINFO()
        ci.cbSize = ctypes.sizeof(CURSORINFO)
        if not u.GetCursorInfo(ctypes.byref(ci)) or not (ci.flags & 1) or not ci.hCursor:
            return
        hot = cache.get(ci.hCursor)
        if hot is None:
            ii = ICONINFO()
            if not u.GetIconInfo(ci.hCursor, ctypes.byref(ii)):
                return
            for b in (ii.hbmMask, ii.hbmColor):
                if b:
                    g.DeleteObject(b)
            hot = cache[ci.hCursor] = (ii.xHotspot, ii.yHotspot)
        u.DrawIconEx(dc, ci.pt.x - self.rect[0] - hot[0], ci.pt.y - self.rect[1] - hot[1], ci.hCursor, 0, 0, 0, None, 3)

    def _mask(self, px, x, y):
        """was ueber das HoneyCAD-Fenster hinausgeht, bleibt schwarz (nur wenn es waehrend der Aufnahme kleiner gemacht wurde)"""
        ax, ay, aw, ah = self.follow.area
        h, w = px.shape[:2]
        if ax > x:
            px[:, :min(w, ax - x)] = 0
        if ay > y:
            px[:min(h, ay - y)] = 0
        if ax + aw < x + w:
            px[:, max(0, ax + aw - x):] = 0
        if ay + ah < y + h:
            px[max(0, ay + ah - y):] = 0

    def _cap(self):
        u, g = win()
        x, y, w, h = self.rect
        try:                                       # echte Bildpunkte, auch wenn HoneyCAD selbst "DPI-unaware" laeuft (EXE)
            u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            dx, dy = ctypes.c_uint(), ctypes.c_uint()
            mon = u.MonitorFromPoint(W.POINT(x + w // 2, y + h // 2), 2)
            if ctypes.WinDLL('shcore').GetDpiForMonitor(ctypes.c_void_p(mon), 0, ctypes.byref(dx), ctypes.byref(dy)) == 0 and dx.value:
                self.scale = dx.value / 96.0       # Klick-Kreis waechst mit der Skalierung dieses Bildschirms
        except (AttributeError, OSError):
            pass
        scr = u.GetDC(None)
        big = dup = clean = None
        try:
            big = _Dib(scr, w, h)
            if self.use_dxgi:                      # schneller: DXGI-Desktop-Duplizierung (Grafikkarte), sonst GDI-BitBlt
                try:
                    from . import dxgi
                    dup = dxgi.Duplicator((x, y, w, h), wide=self.follow is not None)
                    clean = np.zeros_like(big.px)
                except Exception as ex:   # noqa
                    dup, self.dxgi_error = None, '%s: %s' % (type(ex).__name__, ex)
            self.method = 'DXGI' if dup is not None else 'GDI'
            st, cache = [True, True], {}
            self._poll(st)                         # gerade gedrueckte Tasten zaehlen nicht als Klick
            with self._lock:
                self._clicks.clear()
            t0 = self.t0
            k = 0
            fr = None
            while not self._stop.is_set():
                due = t0 + k / self.fps
                while True:
                    now = time.perf_counter()
                    if self.clicks:
                        self._poll(st)
                    if now >= due or self._stop.is_set():
                        break
                    time.sleep(min(0.004, due - now))
                if self._stop.is_set():
                    break
                slot = max(k, int((now - t0) * self.fps + 1e-6))
                self.dropped += slot - k
                k = slot
                if fr is not None and self.hwnd and u.IsIconic(self.hwnd):      # minimiert: Bild bleibt stehen
                    self._put_frame(k, fr)
                    k += 1
                    continue
                nx, ny = self.rect[0], self.rect[1]        # das Fenster darf wandern (_watch setzt rect)
                if self.follow is not None:                # der Ausschnitt faehrt mit der Maus
                    nx, ny = self.follow.now()
                    self.rect = (nx, ny, w, h)
                    self.track.append((now - t0, nx, ny))
                real = False
                if dup is not None:
                    try:
                        if (nx, ny) != (x, y):
                            dup.move(nx, ny)
                        dup.grab(clean, 0)             # ohne neues Bild bleibt das letzte (Bildschirm hat sich nicht geaendert)
                        real = dup.have                # ganz am Anfang liefert Windows Schwarz: dann GDI (0.4.0)
                        if real:
                            np.copyto(big.px, clean)
                    except Exception as ex:   # noqa - z. B. auf einen anderen Bildschirm geschoben: ab hier GDI
                        dup.close()
                        dup, self.method, self.dxgi_error = None, 'GDI', '%s: %s' % (type(ex).__name__, ex)
                x, y = nx, ny
                if not real:
                    g.BitBlt(big.dc, 0, 0, w, h, scr, x, y, SRCCOPY)
                    g.GdiFlush()
                if self.follow is not None:
                    self._mask(big.px, x, y)
                if self.clicks:
                    with self._lock:
                        self._clicks = [c for c in self._clicks if now - c[0] < CLICK_S]
                        cl = [list(c) for c in self._clicks]
                    for c in cl:
                        ring(big.px, c[1] - x, c[2] - y, max(0.0, now - c[0]) / CLICK_S, self.scale)
                if self.cursor:
                    self._draw_cursor(big.dc, cache)
                g.GdiFlush()
                fr = big.px.copy()                         # verkleinert wird beim Schreiben (Media Foundation, Grafikkarte)
                self.grab_ms.append((time.perf_counter() - now) * 1000.0)
                self._put_frame(k, fr)
                k += 1
        except Exception as ex:   # noqa
            self.error = self.error or '%s: %s' % (type(ex).__name__, ex)
        finally:
            if dup is not None:
                dup.close()
            if big is not None:
                big.free()
            u.ReleaseDC(None, scr)
            self._put(None)

    def _put_frame(self, k, fr):
        try:
            self._q.put_nowait(('v', k, fr))
        except queue.Full:
            self.full += 1


def unique(path):
    """Dateiname, den es noch nicht gibt (… (2).mp4)"""
    base, ext = os.path.splitext(path)
    n = 2
    while os.path.exists(path):
        path = '%s (%d)%s' % (base, n, ext)
        n += 1
    return path
