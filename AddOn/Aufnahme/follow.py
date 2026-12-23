# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - "Passendes Fenster aufnehmen" (seit Add-on 0.4.0): ein Ausschnitt in einem festen Format faehrt mit der Maus mit.

FORMATS  Formate (16:9, 9:16 ...) mit ihren Videogroessen
crop()   Groesse des Ausschnitts: 1:1, oder das groesste passende Stueck, wenn das HoneyCAD-Fenster zu klein ist (dann wird vergroessert)
Follow   rechnet, wo der Ausschnitt liegt: um den Mauszeiger, nie ueber das HoneyCAD-Fenster hinaus, auf Wunsch weich
Kasten   der sichtbare Rahmen dazu: eigenes Windows-Fenster in eigenem Faden (bleibt fluessig, auch wenn HoneyCAD gerade rechnet),
         klickdurchlaessig und per SetWindowDisplayAffinity von der Aufnahme ausgenommen. Es ist ein ausgestanztes Fenster
         (SetWindowRgn): Fenster mit UpdateLayeredWindow laesst Windows NICHT ausnehmen (gemessen 2026-12-23)."""
import ctypes
import math
import threading
import time
from ctypes import wintypes as W

from .capture import VP, _Dib, win

# Schluessel: (Kurzwort, Videogroessen, Vorgabe)
FORMATS = {
    '16:9': ('Breitbild', ((1280, 720), (1600, 900), (1920, 1080), (2560, 1440)), (1920, 1080)),
    '9:16': ('Handy', ((720, 1280), (900, 1600), (1080, 1920)), (1080, 1920)),
    '4:3': ('Klassisch', ((1024, 768), (1280, 960), (1600, 1200)), (1280, 960)),
    '3:4': ('Hochformat', ((768, 1024), (960, 1280), (1200, 1600)), (960, 1280)),
    '1:1': ('Quadrat', ((720, 720), (1080, 1080), (1440, 1440)), (1080, 1080)),
    '4:5': ('Beitrag', ((720, 900), (1080, 1350)), (1080, 1350)),
    '21:9': ('Kino', ((1720, 720), (2560, 1080), (3440, 1440)), (2560, 1080)),
}
SPEED = 11.0               # Feder der weichen Fahrt (1/s): nach gut 0,3 s ist der Ausschnitt da
REST = 0.025               # so weit (Anteil der Groesse) darf die Maus zittern, ohne dass sich das Bild bewegt
EDGE = 0.08                # die Maus bleibt mindestens so weit (Anteil) vom Rand des Ausschnitts weg


def size_text(s):
    return '%dx%d' % tuple(s)


def crop(out, area):
    """Ausschnitt (b, h) fuer ein Video der Groesse out in einem Fenster der Groesse area: gleiches Seitenverhaeltnis, gerade
    Zahlen, 1:1 wenn es passt, sonst so gross wie moeglich"""
    w, h = out
    if w <= area[0] and h <= area[1]:
        return w, h
    g = math.gcd(w, h)
    a, b = w // g, h // g
    k = min(area[0] // a, area[1] // b)
    if a % 2 or b % 2:
        k -= k % 2
    k = max(k, 2)
    return a * k, b * k


def visible(rect):
    """Teil des Rechtecks (x, y, b, h) in echten Bildpunkten, der auf einem Bildschirm liegt"""
    u, _g = win()
    old = u.SetThreadDpiAwarenessContext(VP(-4))                               # Bildschirmmasse in echten Bildpunkten
    sx, sy, sw, sh = (u.GetSystemMetrics(i) for i in (76, 77, 78, 79))         # alle Bildschirme zusammen
    if old:
        u.SetThreadDpiAwarenessContext(VP(old))
    x0, y0 = max(rect[0], sx), max(rect[1], sy)
    x1, y1 = min(rect[0] + rect[2], sx + sw), min(rect[1] + rect[3], sy + sh)
    return (x0, y0, x1 - x0, y1 - y0) if x1 - x0 >= 16 and y1 - y0 >= 16 else tuple(rect)


def cursor():
    """Mauszeiger in echten Bildpunkten oder None (gesperrter Bildschirm)"""
    u, _g = win()
    pt = W.POINT()
    return (pt.x, pt.y) if u.GetCursorPos(ctypes.byref(pt)) else None


class Follow:
    """Lage des Ausschnitts size = (b, h) im Fenster area = (x, y, b, h). now() -> (x, y) linke obere Ecke zum jetzigen Mauszeiger
    (pointer() -> (x, y) oder None, in Tests ersetzbar), step(px, py, t) dasselbe fuer einen Zeiger und eine Zeit.
    Darf aus mehreren Faeden gerufen werden (Bild und Rahmen); area darf sich aendern (Fenster verschoben)."""

    def __init__(self, size, area, smooth=True):
        self.size = tuple(int(v) for v in size)
        self.area = tuple(int(v) for v in area)
        self.smooth = bool(smooth)
        self._lock = threading.Lock()
        self._x = self._goal = None
        self._v = [0.0, 0.0]
        self._t = 0.0
        self._area0 = self.area
        self.pointer = cursor
        self._p = (self.area[0] + self.area[2] // 2, self.area[1] + self.area[3] // 2)

    def now(self):
        p = self.pointer()
        if p:
            self._p = p                                # gesperrter Bildschirm: der letzte Zeiger gilt weiter
        return self.step(self._p[0], self._p[1], time.perf_counter())

    def limits(self, i):
        """erlaubter Bereich der Ecke auf Achse i; ist das Fenster kleiner als der Ausschnitt: mittig"""
        lo = self.area[i]
        hi = lo + self.area[2 + i] - self.size[i]
        if hi < lo:
            lo = hi = (lo + hi) / 2.0
        return float(lo), float(hi)

    def step(self, px, py, t):
        with self._lock:
            p = (px, py)
            lim = [self.limits(0), self.limits(1)]
            want = [min(max(p[i] - self.size[i] / 2.0, lim[i][0]), lim[i][1]) for i in (0, 1)]
            if self._x is None or not self.smooth:
                self._x, self._goal, self._v, self._t, self._area0 = list(want), list(want), [0.0, 0.0], t, self.area
                return round(want[0]), round(want[1])
            a, a0 = self.area, self._area0
            if a != a0:                                # Fenster verschoben: der Ausschnitt sitzt am Fenster fest
                self._area0 = a
                for i in (0, 1):
                    self._x[i] += a[i] - a0[i]
                    self._goal[i] += a[i] - a0[i]
            dt = min(max(0.0, t - self._t), 0.5)
            self._t = max(t, self._t)
            e = math.exp(-SPEED * dt)
            for i in (0, 1):
                s, (lo, hi) = self.size[i], lim[i]
                r = REST * s
                g = min(max(self._goal[i], want[i] - r), want[i] + r)            # kleine Bewegungen lassen das Bild ruhig
                self._goal[i] = g = min(max(g, lo), hi)
                x0 = self._x[i]
                d = x0 - g                             # kritisch gedaempfte Feder, geschlossen gerechnet (jede Schrittweite)
                c = self._v[i] + SPEED * d
                x = g + (d + c * dt) * e
                self._v[i] = (self._v[i] - SPEED * c * dt) * e
                n = min(max(min(max(x, p[i] - s * (1 - EDGE)), p[i] - s * EDGE), lo), hi)     # Maus bleibt im Bild, Rand bleibt Rand
                if n != x and dt > 0:
                    self._v[i] = (n - x0) / dt if lo < n < hi else 0.0
                self._x[i] = n
            return round(self._x[0]), round(self._x[1])


# ------------------------------------------------------------------ der sichtbare Rahmen
WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, VP, W.UINT, W.WPARAM, W.LPARAM)
LINE, DARK = (0x1c, 0xc2, 0xff), (0x12, 0x1a, 0x20)          # Honiggelb und dunkler Saum (BGR)


class WNDCLASS(ctypes.Structure):
    _fields_ = [('style', W.UINT), ('proc', WNDPROC), ('cx', ctypes.c_int), ('wx', ctypes.c_int), ('inst', VP), ('icon', VP),
                ('cur', VP), ('brush', VP), ('menu', W.LPCWSTR), ('name', W.LPCWSTR)]


def _api():
    u, g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
    I = ctypes.c_int
    for lib, f, a, r in ((u, 'RegisterClassW', [ctypes.POINTER(WNDCLASS)], W.ATOM), (u, 'UnregisterClassW', [W.LPCWSTR, VP], W.BOOL),
                         (u, 'CreateWindowExW', [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, I, I, I, I, VP, VP, VP, VP], VP),
                         (u, 'DefWindowProcW', [VP, W.UINT, W.WPARAM, W.LPARAM], ctypes.c_ssize_t),
                         (u, 'DestroyWindow', [VP], W.BOOL), (u, 'ShowWindow', [VP, I], W.BOOL), (u, 'IsIconic', [VP], W.BOOL),
                         (u, 'SetWindowPos', [VP, VP, I, I, I, I, W.UINT], W.BOOL),
                         (u, 'SetWindowRgn', [VP, VP, W.BOOL], I), (u, 'SetLayeredWindowAttributes', [VP, W.DWORD, W.BYTE, W.DWORD], W.BOOL),
                         (u, 'SetWindowDisplayAffinity', [VP, W.DWORD], W.BOOL),
                         (u, 'GetWindowDisplayAffinity', [VP, ctypes.POINTER(W.DWORD)], W.BOOL),
                         (u, 'PeekMessageW', [ctypes.POINTER(W.MSG), VP, W.UINT, W.UINT, W.UINT], W.BOOL),
                         (u, 'DispatchMessageW', [ctypes.POINTER(W.MSG)], ctypes.c_ssize_t),
                         (u, 'SetThreadDpiAwarenessContext', [VP], VP), (u, 'GetDC', [VP], VP), (u, 'ReleaseDC', [VP, VP], I),
                         (g, 'CreateRectRgn', [I, I, I, I], VP), (g, 'CombineRgn', [VP, VP, VP, I], I), (g, 'DeleteObject', [VP], W.BOOL),
                         (g, 'BitBlt', [VP, I, I, I, I, VP, I, I, W.DWORD], W.BOOL)):
        fn = getattr(lib, f)
        fn.argtypes, fn.restype = a, r
    return u, g


def shape(w, h, s=1.0):
    """Rechtecke (x0, y0, x1, y1) des Rahmens: (dunkler Saum, gelbe Linien) - duenne Linie rundum, kraeftige Ecken, innen am Rand"""
    e = max(1, round(s))                               # Saum
    t = max(2, round(2 * s))                           # Linie
    k = max(4, round(5 * s))                           # Ecken
    n = min(max(12, round(34 * s)), w // 3, h // 3)
    yel = [(e, e, w - e, e + t), (e, h - e - t, w - e, h - e), (e, e, e + t, h - e), (w - e - t, e, w - e, h - e)]
    for x, y in ((e, e), (w - e - n, e), (e, h - e - k), (w - e - n, h - e - k)):
        yel.append((x, y, x + n, y + k))
    for x, y in ((e, e), (w - e - k, e), (e, h - e - n), (w - e - k, h - e - n)):
        yel.append((x, y, x + k, y + n))
    dark = [(x0 - e, y0 - e, x1 + e, y1 + e) for x0, y0, x1, y1 in yel]
    return dark, yel


class Kasten:
    """Rahmen an der Stelle pos() -> (x, y), size = (b, h) in echten Bildpunkten, innen am Rand des Ausschnitts. hwnd: HoneyCAD
    (minimiert -> Rahmen weg). start() -> True, wenn er zu sehen und von der Aufnahme ausgenommen ist, sonst gibt es keinen."""

    def __init__(self, pos, size, hwnd=None, scale=1.0):
        self.pos, self.size, self.hwnd, self.scale = pos, tuple(size), hwnd, float(scale)
        self.ok = False
        self.hwnd_box = None
        self.at = None                     # zuletzt gesetzte Lage
        self.moves = 0
        self.error = ''
        self._stop, self._ready = threading.Event(), threading.Event()
        self._t = None

    def start(self, timeout=3.0):
        self._t = threading.Thread(target=self._run, name='Aufnahme-Kasten', daemon=True)
        self._t.start()
        self._ready.wait(timeout)
        return self.ok

    def stop(self, timeout=3.0):
        self._stop.set()
        if self._t is not None:
            self._t.join(timeout)

    def _run(self):
        try:
            self._loop()
        except Exception as ex:   # noqa - ohne Rahmen geht die Aufnahme auch
            self.error = '%s: %s' % (type(ex).__name__, ex)
        finally:
            self.ok = False
            self.hwnd_box = None
            self._ready.set()

    def _loop(self):
        u, g = _api()
        try:
            u.SetThreadDpiAwarenessContext(VP(-4))     # echte Bildpunkte
        except AttributeError:
            pass
        w, h = self.size
        scr = u.GetDC(None)
        dib = _Dib(scr, w, h)
        name = 'HoneyCADAufnahmeKasten%d' % threading.get_ident()
        hw = atom = None

        def proc(hwnd, msg, wp, lp):
            if msg == 0x14:                            # WM_ERASEBKGND: fertiges Bild hinein
                g.BitBlt(VP(wp), 0, 0, w, h, dib.dc, 0, 0, 0x00CC0020)
                return 1
            if msg == 0x84:                            # WM_NCHITTEST: Klicks gehen durch
                return -1
            return u.DefWindowProcW(hwnd, msg, wp, lp)
        cb = WNDPROC(proc)
        try:
            dark, yel = shape(w, h, self.scale)
            dib.px[:] = 0
            for rects, col in ((dark, DARK), (yel, LINE)):
                for x0, y0, x1, y1 in rects:
                    dib.px[y0:y1, x0:x1, :3] = col
            wc = WNDCLASS(0, cb, 0, 0, None, None, None, None, None, name)
            atom = u.RegisterClassW(ctypes.byref(wc))
            if not atom:
                raise OSError('RegisterClass')
            x, y = self.pos()
            # LAYERED | TRANSPARENT | TOPMOST | TOOLWINDOW | NOACTIVATE, WS_POPUP
            hw = u.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, name, 'HoneyCAD', 0x80000000, x, y, w, h, None, None, None,
                                   None)
            if not hw:
                raise OSError('CreateWindow')
            rgn = g.CreateRectRgn(0, 0, 0, 0)
            for r in dark:
                b = g.CreateRectRgn(*r)
                g.CombineRgn(rgn, rgn, b, 2)           # RGN_OR
                g.DeleteObject(b)
            u.SetWindowRgn(hw, rgn, False)             # gehoert ab jetzt dem Fenster
            u.SetLayeredWindowAttributes(hw, 0, 235, 2)
            v = W.DWORD()
            if not (u.SetWindowDisplayAffinity(hw, 0x11) and u.GetWindowDisplayAffinity(hw, ctypes.byref(v)) and v.value == 0x11):
                raise OSError('Rahmen laesst sich nicht von der Aufnahme ausnehmen')      # vor Windows 10 2004: lieber keiner
            u.SetWindowPos(hw, VP(-1), x, y, w, h, 0x10 | 0x40)           # TOPMOST, NOACTIVATE | SHOWWINDOW
            self.at, self.hwnd_box, self.ok = (x, y), hw, True
            self._ready.set()
            shown, m = True, W.MSG()
            while not self._stop.is_set():
                while u.PeekMessageW(ctypes.byref(m), None, 0, 0, 1):
                    u.DispatchMessageW(ctypes.byref(m))
                want = not (self.hwnd and u.IsIconic(self.hwnd))
                if want != shown:
                    shown = want
                    u.ShowWindow(hw, 8 if want else 0)                      # SW_SHOWNA / SW_HIDE
                if shown:
                    p = self.pos()
                    if p != self.at:
                        u.SetWindowPos(hw, None, p[0], p[1], 0, 0, 0x1 | 0x4 | 0x10)          # NOSIZE | NOZORDER | NOACTIVATE
                        self.at = p
                        self.moves += 1
                time.sleep(0.008)
        finally:
            if hw:
                u.DestroyWindow(hw)
            if atom:
                u.UnregisterClassW(name, None)
            dib.free()
            u.ReleaseDC(None, scr)
