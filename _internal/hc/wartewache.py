# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Die Biene meldet sich, wenn eine Rechnung das Fenster laenger als 5 Sekunden anhaelt (seit 0.185.2).

Nutzer: „Vielleicht sollten wir bei einer etwas längeren wartezeit, so ab 5 sekunden, die biene aufploppen lassen die dem benutzer sagt,
es dauert einen moment da gerade berechnet wird. So denkt der nicht das programm sei abgestürzt.“

Zwei Wege: Laeuft unten links der Balken mit (App.progress), zeigt App._warte_biene die normale Karte (hc.blase). Haelt eine Rechnung das
Fenster ganz an (Import, Gruppieren, Aushoehlen ... an grossen Netzen), kann Tk nichts zeichnen. Dann hilft dieser Faden: Er fragt Windows,
ob das Hauptfenster seit 5 s keine Nachrichten abholt (IsHungAppWindow - Dateifenster und Meldungen zaehlen deshalb nicht), und zeigt
dieselbe Karte in einem eigenen kleinen Fenster (UpdateLayeredWindow). Klicks gehen hindurch, sie nimmt keinen Fokus, sie ist weg, sobald das
Fenster wieder antwortet oder ein anderes Programm vorn ist. Aus diesem Faden heraus NIE Tk rufen (es wartete auf den Hauptfaden).

Grenze: Laesst eine Bibliothek andere Faeden nicht zum Zug kommen (haelt den GIL), erscheint die Karte erst danach."""
import os
import threading
import time

from .i18n import T

TITEL = 'Einen Moment bitte, ich rechne noch'
TEXT = 'Das hier dauert etwas länger. Sobald ich fertig bin, geht es von selbst weiter.'
HAENGT_AB = 5.0                    # s: so lange braucht IsHungAppWindow (fest in Windows)


def platz(ecke, b, h, cb, ch):
    """Linke obere Ecke der Karte (b x h) in der Ansicht (cb x ch): neben dem Maskottchen, sonst in der Ecke ohne Ansichtswuerfel.
    ecke = App._bee_ecke()"""
    x, y = ecke['x'], ecke['y']
    if ecke['neben'] is not None and ecke['neben'] + b <= cb - ecke['rechts']:                    # (rechts stehen die Icons)
        x = ecke['neben']
    return x, max(y, ch - h - y) if ecke['unten'] else y


def _umbruch(text, font, breite):
    zeilen, z = [], ''
    for wort in text.split():
        if z and font.getlength(z + ' ' + wort) > breite:
            zeilen.append(z)
            z = wort
        else:
            z = (z + ' ' + wort).strip()
    return zeilen + [z]


def bild(ecke, sek):
    """Die Karte als Bild (PIL), aufgebaut wie hc.blase"""
    from PIL import Image, ImageDraw, ImageFont
    from . import ui
    f, em = ecke['f'], ecke['em']
    px = lambda n: int(round(n * f))                                               # noqa: E731
    ordner = os.path.join(os.environ.get('WINDIR', 'C:/Windows'), 'Fonts')
    normal, fett = (ImageFont.truetype(os.path.join(ordner, n), em) for n in ('segoeui.ttf', 'segoeuib.ttf'))
    zh = int(round(em * 1.36))
    bloecke = [(_umbruch(T(TITEL), fett, px(370)), fett, ui.ACCTXT, 0), (_umbruch(T(TEXT), normal, px(370)), normal, ui.FG, px(4)),
               ([T('Läuft seit %d s') % int(sek)], normal, ui.MUTED, px(6))]
    biene = Image.open(ui.asset_source('biene_hinweis.png')).convert('RGBA')
    box = biene.split()[3].point(lambda v: 255 if v > 10 else 0).getbbox()
    biene = biene.crop(box) if box else biene
    biene = biene.resize((max(1, round(biene.width * px(74) / biene.height)), px(74)), Image.LANCZOS)
    tb = max(int(fo.getlength(z)) + 1 for zz, fo, _c, _a in bloecke for z in zz)
    th = sum(a + zh * len(zz) for zz, _f, _c, a in bloecke)
    r, qx, qy = px(2), px(12), px(10)
    b, h = 2 * (r + qx) + biene.width + px(12) + tb, 2 * (r + qy) + max(biene.height, th)
    im = Image.new('RGBA', (b, h), ui.HONEY)
    d = ImageDraw.Draw(im)
    d.rectangle((r, r, b - r - 1, h - r - 1), fill=ui.PANEL2)
    im.alpha_composite(biene, (r + qx, r + qy))
    x, y = r + qx + biene.width + px(12), r + qy
    for zz, fo, farbe, a in bloecke:
        y += a
        for z in zz:
            d.text((x, y), z, font=fo, fill=farbe)
            y += zh
    return im


class Wache(threading.Thread):
    """Ein Faden je Hauptfenster. ecke: vom Hauptfaden jede Sekunde neu hineingeschrieben (App._wache_takt)"""

    def __init__(self, hwnd, ansicht, ecke):
        super().__init__(daemon=True, name='wartewache')
        self.hwnd, self.ansicht, self.ecke = int(hwnd), int(ansicht), ecke
        self.karte, self.sek, self.gezeigt = None, -1, 0                           # gezeigt: wie oft (Tests)

    def run(self):
        try:
            self._api()
        except Exception:  # noqa - ohne Windows-Funktionen eben keine Karte
            return
        u, t0 = self.u, None
        while u.IsWindow(self.hwnd):
            time.sleep(0.1 if self.karte else 0.4)
            try:
                if not u.IsHungAppWindow(self.hwnd):
                    t0 = None
                    self._zu()
                    continue
                from . import busy
                jetzt = time.perf_counter()
                t0 = t0 or jetzt - max(HAENGT_AB, busy.seit())
                if u.IsIconic(self.hwnd) or not u.IsWindowVisible(self.hwnd) or not self._vorn():
                    self._zu()
                elif int(jetzt - t0) != self.sek:
                    self._zeige(jetzt - t0)
                self._nachrichten()
            except Exception:  # noqa
                self._zu()
                return
        self._zu()

    # ---- Windows
    def _api(self):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.w = ctypes, w
        u, g = self.u, self.g = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32')
        H, P = w.HANDLE, ctypes.c_void_p
        for dll, name, erg, arg in (
                (u, 'IsWindow', w.BOOL, [H]), (u, 'IsHungAppWindow', w.BOOL, [H]), (u, 'IsIconic', w.BOOL, [H]), (u, 'IsWindowVisible', w.BOOL, [H]),
                (u, 'GetForegroundWindow', H, []), (u, 'GetWindowThreadProcessId', w.DWORD, [H, P]), (u, 'GetWindowRect', w.BOOL, [H, P]),
                (u, 'CreateWindowExW', H, [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD] + [ctypes.c_int] * 4 + [H, H, H, P]),
                (u, 'DestroyWindow', w.BOOL, [H]), (u, 'SetWindowPos', w.BOOL, [H, H] + [ctypes.c_int] * 4 + [w.UINT]),
                (u, 'PeekMessageW', w.BOOL, [P, H, w.UINT, w.UINT, w.UINT]), (u, 'DispatchMessageW', P, [P]),
                (u, 'GetDC', H, [H]), (u, 'ReleaseDC', ctypes.c_int, [H, H]),
                (u, 'UpdateLayeredWindow', w.BOOL, [H, H, P, P, H, P, w.DWORD, P, w.DWORD]),
                (g, 'CreateCompatibleDC', H, [H]), (g, 'DeleteDC', w.BOOL, [H]), (g, 'SelectObject', H, [H, H]), (g, 'DeleteObject', w.BOOL, [H]),
                (g, 'CreateDIBSection', H, [H, P, w.UINT, P, H, w.DWORD])):
            fn = getattr(dll, name)
            fn.restype, fn.argtypes = erg, arg

    def _vorn(self):
        """Ist gerade ein Fenster von HoneyCAD vorn?"""
        pid = self.w.DWORD()
        self.u.GetWindowThreadProcessId(self.u.GetForegroundWindow(), self.c.byref(pid))
        return pid.value == os.getpid()

    def _nachrichten(self):
        m = self.w.MSG()
        while self.karte and self.u.PeekMessageW(self.c.byref(m), None, 0, 0, 1):
            self.u.DispatchMessageW(self.c.byref(m))

    def _zeige(self, sek):
        c, w, u, g = self.c, self.w, self.u, self.g
        im = bild(self.ecke, sek)
        q = w.RECT()
        u.GetWindowRect(self.ansicht, c.byref(q))
        x, y = platz(self.ecke, im.width, im.height, q.right - q.left, q.bottom - q.top)
        neu = not self.karte
        if neu:                 # LAYERED | TRANSPARENT (Klicks gehen durch) | TOOLWINDOW (kein Eintrag in der Taskleiste) | TOPMOST | NOACTIVATE
            self.karte = u.CreateWindowExW(0x80000 | 0x20 | 0x80 | 0x8 | 0x8000000, 'Static', None, 0x80000000, 0, 0, im.width, im.height,
                                           None, None, None, None)
            if not self.karte:
                raise OSError('Karte')
        kopf = (c.c_int32 * 10)(40, im.width, -im.height, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)                 # BITMAPINFOHEADER, Zeilen von oben
        bits, dc = c.c_void_p(), u.GetDC(None)
        mem = g.CreateCompatibleDC(dc)
        bmp = g.CreateDIBSection(dc, kopf, 0, c.byref(bits), None, 0)
        try:
            roh = im.tobytes('raw', 'BGRA')
            c.memmove(bits, roh, len(roh))
            alt = g.SelectObject(mem, bmp)
            u.UpdateLayeredWindow(self.karte, dc, c.byref(w.POINT(q.left + x, q.top + y)), c.byref(w.SIZE(im.width, im.height)), mem,
                                  c.byref(w.POINT(0, 0)), 0, (c.c_ubyte * 4)(0, 0, 255, 1), 2)
            g.SelectObject(mem, alt)
        finally:
            g.DeleteObject(bmp)
            g.DeleteDC(mem)
            u.ReleaseDC(None, dc)
        self.sek = int(sek)
        if neu:
            u.SetWindowPos(self.karte, -1, 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)      # NOSIZE | NOMOVE | NOACTIVATE | SHOWWINDOW
            self.gezeigt += 1

    def _zu(self):
        if self.karte:
            self.u.DestroyWindow(self.karte)
        self.karte, self.sek = None, -1
