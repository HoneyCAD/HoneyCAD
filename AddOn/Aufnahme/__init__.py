# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Aufnahme - HoneyCAD-Add-on: das HoneyCAD-Fenster als Video (MP4) aufnehmen.

Menueleiste oben: "Aufnahme ▾" (Aufnahme starten, Passendes Fenster aufnehmen …, Aufnahmeordner wählen …, Einstellungen …).
"Passendes Fenster aufnehmen" (seit 0.4.0): Format und Videogroesse waehlen (fitwin.py), HoneyCAD bleibt, wie es ist, und ein Ausschnitt
faehrt mit der Maus mit (follow.py). Waehrend der Aufnahme blinkt oben links
in der 3D-Ansicht ein roter Punkt (eigenes kleines Fenster, per SetWindowDisplayAffinity von der Aufnahme ausgenommen);
ein Klick darauf beendet sie. Bild: capture.py (GDI), Video: mfwriter.py (Media Foundation von Windows, keine Codecs dabei).
Auftrag, Recherche und Stand: Claude-Context/WISSEN/Recorder_Auftrag.md."""
import ctypes
import os
import time
from ctypes import wintypes as W

from . import follow

DEF = dict(size='keep', notitle=True, scale=100, fps=30, codec='H.264', cursor=True, clicks=True, folder='', audio='',
           maxmb=0, fit='16:9', fitsize='1920x1080', smooth=True)            # audio: '' = kein Ton, 'loop:<id>' Systemton, 'mic:<id>' Eingang; maxmb: Hoechstgroesse je Datei (0 = aus)
MAXMB = (0, 500, 1000, 2000, 4000)
SIZES = ('keep', '1280x720', '1600x900', '1920x1080', '2560x1440')
SCALES = (100, 75, 66, 50)
FPS = (25, 30, 60, 120)
OFFER = ('H.264', 'H.265 (HEVC)')       # AV1: Windows-Sink fuer MP4 lehnt den NVIDIA-Encoder ab (gemessen 2026-12-21)
RED, DARK = '#e01b24', '#6e0d12'
GWL_STYLE = -16
WS_CAPTION, WS_THICKFRAME, WS_MAXIMIZE = 0x00C00000, 0x00040000, 0x01000000
SWP = 0x0004 | 0x0010 | 0x0020          # NOZORDER | NOACTIVATE | FRAMECHANGED

_api = None
_btn = None
_rec = None             # laufende Aufnahme (capture.Recorder)
_last = None            # zuletzt beendete Aufnahme (fuer Tests und Meldung)
_dot = None             # der rote Punkt (Toplevel)
_winst = None           # Fensterzustand vor der Aufnahme
_dlg = None             # Einstellungen-Fenster
_fitdlg = None          # Fenster "Passendes Fenster aufnehmen"
_box = None             # sichtbarer Rahmen um den Ausschnitt (follow.Kasten)
_enc = None             # gefundene Encoder (einmal je Sitzung)


class RECT(ctypes.Structure):
    _fields_ = [('l', W.LONG), ('t', W.LONG), ('r', W.LONG), ('b', W.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', W.DWORD), ('mon', RECT), ('work', RECT), ('flags', W.DWORD)]


def _u32():
    u = ctypes.WinDLL('user32')
    for f, a, r in (('GetWindowLongPtrW', [W.HWND, ctypes.c_int], ctypes.c_ssize_t),
                    ('SetWindowLongPtrW', [W.HWND, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t),
                    ('GetWindowLongW', [W.HWND, ctypes.c_int], W.LONG),
                    ('SetWindowPos', [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT], W.BOOL),
                    ('AdjustWindowRectEx', [ctypes.POINTER(RECT), W.DWORD, W.BOOL, W.DWORD], W.BOOL),
                    ('MonitorFromWindow', [W.HWND, W.DWORD], W.HANDLE), ('IsIconic', [W.HWND], W.BOOL),
                    ('GetMonitorInfoW', [W.HANDLE, ctypes.POINTER(MONITORINFO)], W.BOOL),
                    ('GetClientRect', [W.HWND, ctypes.POINTER(RECT)], W.BOOL),
                    ('ClientToScreen', [W.HWND, ctypes.POINTER(W.POINT)], W.BOOL),
                    ('SetWindowDisplayAffinity', [W.HWND, W.DWORD], W.BOOL),
                    ('GetWindowDisplayAffinity', [W.HWND, ctypes.POINTER(W.DWORD)], W.BOOL),
                    ('LogicalToPhysicalPointForPerMonitorDPI', [W.HWND, ctypes.POINTER(W.POINT)], W.BOOL)):
        getattr(u, f).argtypes, getattr(u, f).restype = a, r
    return u


def _hwnd(win):
    return int(win.wm_frame(), 16)


def register(api):
    global _api, _btn
    from .texts import TEXTS
    _api = api
    api.add_translations(TEXTS)
    _btn = api.add_bar_button('Aufnahme', hint='Aufnahme (Add-on): das HoneyCAD-Fenster als Video aufnehmen (MP4)',
                              menu=[('Aufnahme starten', toggle), ('Passendes Fenster aufnehmen …', open_fit),
                                    ('Aufnahmeordner wählen …', choose_folder),
                                    ('Einstellungen …', open_settings)])
    api.on_quit(_on_quit)


def unregister(api):
    global _dlg, _fitdlg
    _cancel('start')
    stop(wait=True)
    for d in (_dlg, _fitdlg):
        if d is not None:
            try:
                d.destroy()
            except Exception:   # noqa
                pass
    _dlg = _fitdlg = None


def _on_quit():
    _cancel('start')
    stop(wait=True)
    return True


def tr(t):
    return _api.tr(t)


def cfg():
    """Einstellungen, geprueft (Unbekanntes faellt auf die Vorgabe zurueck)"""
    c = dict(DEF)
    c.update({k: v for k, v in _api.settings.items() if k in DEF})
    ok = dict(size=c['size'] in SIZES, scale=c['scale'] in SCALES, fps=c['fps'] in FPS, codec=c['codec'] in OFFER,
              folder=isinstance(c['folder'], str), audio=isinstance(c['audio'], str) and c['audio'][:5] in ('', 'loop:', 'mic:'),
              maxmb=isinstance(c['maxmb'], (int, float)) and c['maxmb'] >= 0)
    for k, good in ok.items():
        if not good:
            c[k] = DEF[k]
    if not isinstance(c['fit'], str) or c['fit'] not in follow.FORMATS:
        c['fit'] = DEF['fit']
    if c['fitsize'] not in [follow.size_text(s) for s in follow.FORMATS[c['fit']][1]]:
        c['fitsize'] = follow.size_text(follow.FORMATS[c['fit']][2])
    return c


def phys(hw, x, y):
    """Punkt in Bildschirm-Koordinaten des Fensters -> echte Bildpunkte (anders nur, wenn HoneyCAD DPI-unaware laeuft)"""
    pt = W.POINT(int(x), int(y))
    try:
        if _u32().LogicalToPhysicalPointForPerMonitorDPI(hw, ctypes.byref(pt)):
            return pt.x, pt.y
    except AttributeError:
        pass
    return int(x), int(y)


def _client(win):
    """(x, y, b, h) des Fensterinhalts in echten Bildpunkten und der Faktor echt/logisch"""
    u = _u32()
    hw = _hwnd(win)
    rc, pt = RECT(), W.POINT(0, 0)
    u.GetClientRect(hw, ctypes.byref(rc))
    u.ClientToScreen(hw, ctypes.byref(pt))
    x0, y0 = phys(hw, pt.x, pt.y)
    x1, y1 = phys(hw, pt.x + rc.r, pt.y + rc.b)
    return (x0, y0, x1 - x0, y1 - y0), ((x1 - x0) / rc.r if rc.r else 1.0)


def folder():
    """Aufnahmeordner: gewaehlt oder neu im HoneyCAD-Ordner (neben dem Ordner AddOn)"""
    f = cfg()['folder']
    if not f:
        f = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(_api.folder))), 'Aufnahmen')
    return f


def recording():
    return _rec is not None


# ------------------------------------------------------------------ Menue
def choose_folder():
    from tkinter import filedialog
    f = filedialog.askdirectory(parent=_api.app, title=tr('Aufnahmeordner wählen'), initialdir=folder(), mustexist=False)
    if f:
        _api.settings['folder'] = os.path.normpath(f)
        _api.save_settings()
        _api.message(tr('Aufnahmeordner: %s') % os.path.normpath(f))
    return f


def toggle():
    if _rec is not None:
        stop()
    else:
        start()


def _label(on):
    try:
        _btn._menu.entryconfig(0, label=tr('Aufnahme beenden' if on else 'Aufnahme starten'))
        _btn._menu.entryconfig(1, state='disabled' if on else 'normal')
    except Exception:   # noqa
        pass


def start():
    """Fenster auf die gewaehlte Groesse bringen, kurz warten (Neuaufbau), dann aufnehmen"""
    c = cfg()
    if not _ready(c):
        return False
    _close_fit()
    _prepare(c)
    _jobs['start'] = _api.app.after(400, lambda: _begin(c))
    return True


def _ready(c):
    """kann es losgehen? (keine Aufnahme laeuft oder startet gerade, Encoder da)"""
    if _rec is not None or 'start' in _jobs or os.name != 'nt':
        return False
    if c['codec'] not in encoders():
        _api.error(tr('Windows bietet keinen Encoder für %s an.') % c['codec'] + '\n' +
                   tr('Bei Windows „N“-Ausgaben fehlt das Media Feature Pack.'))
        return False
    return True


# ------------------------------------------------------------------ Passendes Fenster aufnehmen (seit 0.4.0)
def fit_area():
    """(x, y, b, h) des HoneyCAD-Fensters in echten Bildpunkten, soweit es auf dem Bildschirm liegt"""
    return follow.visible(_client(_api.app)[0])


def _fit_info():
    """eine Zeile zu den Einstellungen, die auch hier gelten"""
    c = cfg()
    return ' · '.join((tr('%d Bilder je Sekunde') % c['fps'], tr('mit Ton') if c['audio'] else tr('ohne Ton')))


def open_fit():
    """Fenster „Passendes Fenster aufnehmen“ -> das Toplevel (fuer Tests)"""
    global _fitdlg
    if _rec is not None or 'start' in _jobs:
        return None
    from . import fitwin
    _close_fit()
    c = cfg()
    _fitdlg = fitwin.FitWindow(_api.app, tr, _api.colors(), c['fit'], tuple(int(v) for v in c['fitsize'].split('x')), c['smooth'],
                               lambda: fit_area()[2:], start_fit, _fit_info, open_settings, _fit_closed)
    return _fitdlg


def _fit_closed():
    global _fitdlg
    _fitdlg = None


def _close_fit():
    if _fitdlg is not None:
        try:
            _fitdlg.close()
        except Exception:   # noqa
            _fit_closed()


def start_fit(fmt, size, smooth=True):
    """Aufnahme eines Ausschnitts im Format fmt, Videogroesse size = (b, h); das HoneyCAD-Fenster bleibt, wie es ist"""
    s = _api.settings
    s['fit'], s['fitsize'], s['smooth'] = fmt, follow.size_text(size), bool(smooth)
    _api.save_settings()
    c = cfg()
    if not _ready(c):
        return False
    fit = tuple(int(v) for v in c['fitsize'].split('x'))
    _jobs['start'] = _api.app.after(400, lambda: _begin(c, fit))         # das Auswahlfenster ist dann vom Bildschirm verschwunden
    return True


def _begin(c, fit=None):
    global _rec
    from . import capture
    _jobs.pop('start', None)
    app = _api.app
    app.update_idletasks()
    (x, y, w, h), _f = _client(app)
    fol = None
    if fit:
        area = follow.visible((x, y, w, h))
        w, h = follow.crop(fit, area[2:])
        fol = follow.Follow((w, h), area, c['smooth'])
        x, y = fol.now()
    if _winst and c['size'] in SIZES[1:]:                 # gewaehlte Groesse genau (bei 150 % rundet die Umrechnung um 1 px)
        W_, H_ = (int(v) for v in c['size'].split('x'))
        if abs(w - W_) <= 2 and abs(h - H_) <= 2:
            w, h = W_, H_
    w, h = w // 2 * 2, h // 2 * 2
    sc = int(c['scale']) / 100.0
    lim = 4096 if c['codec'] == 'H.264' else 8192          # groesste Breite/Hoehe des Encoders (Microsoft und NVIDIA: 4096)
    sc = min(sc, lim / max(w, 1), lim / max(h, 1))
    ow, oh = (w, h) if sc >= 1 else (max(64, int(w * sc) // 2 * 2), max(64, int(h * sc) // 2 * 2))
    if fol is not None:
        ow, oh = fit                                       # genau die gewaehlte Videogroesse („Ausgabegröße“ gilt hier nicht)
    d = folder()
    try:
        os.makedirs(d, exist_ok=True)
    except OSError as ex:
        _restore()
        _api.error(tr('Der Aufnahmeordner lässt sich nicht anlegen:') + '\n%s\n%s' % (d, ex))
        return
    path = capture.unique(os.path.join(d, time.strftime('HoneyCAD_%Y-%m-%d_%H-%M-%S.mp4')))
    au = None
    if c['audio']:
        kind, _s, did = c['audio'].partition(':')
        au = (did, kind == 'loop')
        if not any(a[0] == c['audio'] for a in audio_devices()):
            au = ('', kind == 'loop')           # Geraet abgesteckt: Standardgeraet dieser Art
            _api.message(tr('Tongerät nicht gefunden – das Standardgerät wird aufgenommen.'))
    rec = capture.Recorder((x, y, w, h), (ow, oh), int(c['fps']), path, c['codec'], bool(c['cursor']), bool(c['clicks']), audio=au,
                           max_bytes=int(float(c['maxmb']) * 1e6), hwnd=_hwnd(app), follow=fol)
    if _dot is not None:
        rec.no_click = _dot_rect(_dot)
    _show_dot()
    if fol is not None:
        _show_box(fol)
    err = rec.start()
    if err:
        _hide_box()
        _hide_dot()
        _restore()
        _api.error(tr('Die Aufnahme konnte nicht starten:') + '\n' + err)
        return
    _rec = rec
    _label(True)
    _api.message(tr('Aufnahme läuft – der gelbe Rahmen folgt der Maus, Klick auf den roten Punkt beendet sie.') if fol is not None
                 else tr('Aufnahme läuft – Klick auf den roten Punkt beendet sie.'))
    _jobs['watch'] = app.after(500, _watch)


def _show_box(fol):
    """sichtbarer Rahmen um den Ausschnitt (nicht im Video); klappt es nicht, geht es ohne weiter"""
    global _box
    _hide_box()
    b = follow.Kasten(fol.now, fol.size, _hwnd(_api.app), _dpi_scale())
    if b.start():
        _box = b


def _hide_box():
    global _box
    b, _box = _box, None
    if b is not None:
        b.stop()


def _dpi_scale():
    return _api.app.winfo_fpixels('1i') / 96.0 * max(1.0, _client(_api.app)[1])


_jobs = {}


def _cancel(key):
    j = _jobs.pop(key, None)
    if j:
        try:
            _api.app.after_cancel(j)
        except Exception:   # noqa
            pass


def _watch():
    _jobs.pop('watch', None)
    if _rec is None:
        return
    if _rec.done:                    # Encoder ist ausgestiegen
        stop()
        return
    try:
        (x, y, w, h), _f = _client(_api.app)              # Fenster verschoben: Ausschnitt wandert mit (Groesse bleibt)
        if not _u32().IsIconic(_hwnd(_api.app)):
            if _rec.follow is not None:
                _rec.follow.area = follow.visible((x, y, w, h))
            else:
                _rec.rect = (x, y) + _rec.rect[2:]
        if _dot is not None:
            _rec.no_click = _dot_rect(_dot)
    except Exception:   # noqa
        pass
    _jobs['watch'] = _api.app.after(500 if _rec.follow is None else 100, _watch)


def _dot_rect(d):
    hw = _hwnd(d)
    x0, y0 = phys(hw, d.winfo_rootx(), d.winfo_rooty())
    x1, y1 = phys(hw, d.winfo_rootx() + d.winfo_width(), d.winfo_rooty() + d.winfo_height())
    return (x0 - 4, y0 - 4, x1 + 4, y1 + 4)


def stop(wait=False):
    global _rec
    rec = _rec
    if rec is None:
        return None
    _rec = None
    rec.stop()
    _cancel('watch')
    _hide_box()
    _hide_dot()
    _restore()
    _label(False)
    _api.message(tr('Aufnahme wird gespeichert …'))
    if wait:
        rec.join(60)
        _done(rec)
    else:
        _api.app.after(150, lambda: _wait_done(rec))
    return rec


def _wait_done(rec):
    if not rec.done:
        _api.app.after(150, lambda: _wait_done(rec))
        return
    _done(rec)


def _done(rec):
    global _last
    _last = rec
    if rec.error:
        _api.error(tr('Die Aufnahme ist fehlgeschlagen:') + '\n' + rec.error)
    else:
        n = len(rec.paths)
        if n > 1:
            msg = tr('Aufnahme gespeichert: %s (%.1f s, %d Teile)') % (rec.path, rec.seconds, n)
        else:
            msg = tr('Aufnahme gespeichert: %s (%.1f s)') % (rec.path, rec.seconds)
        tot = rec.frames + rec.dropped                 # zu langsamer Rechner: Hinweis statt stiller Ruckler (0.3.0)
        if rec.seconds >= 2 and tot and rec.dropped > 0.1 * tot:
            msg += '  ' + tr('Achtung: nur %d von %d Bildern je Sekunde geschafft – kleinere Fenstergröße, Ausgabegröße oder weniger '
                             'Bilder je Sekunde wählen.') % (round(rec.fps * rec.frames / tot), rec.fps)
        _api.message(msg)


# ------------------------------------------------------------------ Fenstergroesse ohne Titelleiste
def _prepare(c):
    global _winst
    _winst = None
    if c['size'] == 'keep':
        return
    app = _api.app
    W_, H_ = (int(v) for v in c['size'].split('x'))
    f = _client(app)[1]                                    # 1,5 bei 150 %, wenn HoneyCAD selbst nicht DPI-bewusst ist
    if abs(f - 1.0) > 0.01:
        W_, H_ = round(W_ / f), round(H_ / f)
    u = _u32()
    hw = _hwnd(app)
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    u.GetMonitorInfoW(u.MonitorFromWindow(hw, 2), ctypes.byref(mi))
    mw, mh = mi.mon.r - mi.mon.l, mi.mon.b - mi.mon.t
    if W_ > mw or H_ > mh:
        _api.message(tr('%d × %d ist größer als der Bildschirm (%d × %d) – das Fenster bleibt, wie es ist.')
                     % (round(W_ * f), round(H_ * f), round(mw * f), round(mh * f)))
        return
    st = dict(state=app.state(), minsize=app.minsize())
    app.minsize(1, 1)       # Tk rechnet die Mindestgroesse mit der alten Titelleiste nach aussen (720 wurde sonst 736 hoch)
    if st['state'] == 'zoomed':
        app.state('normal')
        app.update_idletasks()
    st['geo'] = app.geometry()                                   # Groesse "nicht maximiert"
    st['style'] = u.GetWindowLongPtrW(hw, GWL_STYLE) & ~WS_MAXIMIZE  # sonst glaubt Windows spaeter, es sei schon maximiert
    style = st['style'] & ~(WS_CAPTION | WS_THICKFRAME) if c['notitle'] else st['style']
    u.SetWindowLongPtrW(hw, GWL_STYLE, style)
    r = RECT(0, 0, W_, H_)
    u.AdjustWindowRectEx(ctypes.byref(r), style & 0xFFFFFFFF, False, u.GetWindowLongW(hw, -20) & 0xFFFFFFFF)
    ow, oh = r.r - r.l, r.b - r.t
    wk = mi.work if (ow <= mi.work.r - mi.work.l and oh <= mi.work.b - mi.work.t) else mi.mon
    x = wk.l + max(0, (wk.r - wk.l - ow) // 2)
    y = wk.t + max(0, (wk.b - wk.t - oh) // 2)
    u.SetWindowPos(hw, None, x, y, ow, oh, SWP)
    _winst = st
    app.update_idletasks()


def _restore():
    global _winst
    st, _winst = _winst, None
    if not st:
        return
    app = _api.app
    u = _u32()
    hw = _hwnd(app)
    u.SetWindowLongPtrW(hw, GWL_STYLE, st['style'])
    u.SetWindowPos(hw, None, 0, 0, 0, 0, SWP | 0x0001 | 0x0002)      # + NOSIZE | NOMOVE: Rahmen neu
    app.minsize(*st['minsize'])
    app.geometry(st['geo'])
    if st['state'] == 'zoomed':
        app.state('zoomed')
    app.update_idletasks()


# ------------------------------------------------------------------ roter Punkt
def _show_dot():
    global _dot
    import tkinter as tk
    _hide_dot()
    app = _api.app
    d = tk.Toplevel(app)
    d.overrideredirect(True)
    key = '#010203'
    d.configure(bg=key)
    try:
        d.attributes('-topmost', True)
        d.attributes('-transparentcolor', key)
    except tk.TclError:
        pass
    n = max(16, round(20 * app.winfo_fpixels('1i') / 96.0))       # waechst mit der Bildschirm-Skalierung
    cv = tk.Canvas(d, width=n, height=n, highlightthickness=0, bd=0, bg=key, cursor='hand2')
    cv.pack()
    m = max(2, n // 7)
    d.oval = cv.create_oval(m, m, n - m, n - m, fill=RED, outline=DARK)
    d.n = n
    cv.bind('<Button-1>', lambda e: stop())
    cv.bind('<Enter>', lambda e: _api.message(tr('Aufnahme beenden')))
    d.cv = cv
    d.on = True
    _place_dot(d)
    d.update_idletasks()
    d.hidden = _exclude(d)
    _dot = d
    _jobs['blink'] = app.after(500, _blink)


def _exclude(win):
    """Fenster aus Bildschirmaufnahmen herausnehmen (WDA_EXCLUDEFROMCAPTURE, ab Windows 10 2004) -> True, wenn es geklappt hat"""
    try:
        u = _u32()
        hw = _hwnd(win)
        if not u.SetWindowDisplayAffinity(hw, 0x11):
            return False
        v = W.DWORD()
        return bool(u.GetWindowDisplayAffinity(hw, ctypes.byref(v))) and v.value == 0x11
    except (OSError, AttributeError, ValueError):
        return False


def _place_dot(d):
    """oben links in der 3D-Ansicht (Nutzer: dort jederzeit erreichbar - die Leiste kann sich mit vielen Add-ons fuellen)"""
    view = getattr(_api.app, 'canvas', None) or _api.app
    n = getattr(d, 'n', 20)
    m = max(8, n // 2)
    d.geometry('%dx%d+%d+%d' % (n, n, view.winfo_rootx() + m, view.winfo_rooty() + m))


def _blink():
    _jobs.pop('blink', None)
    d = _dot
    if d is None:
        return
    try:
        d.on = not d.on
        d.cv.itemconfigure(d.oval, fill=RED if d.on else DARK)
        _place_dot(d)
        d.lift()
    except Exception:   # noqa
        return
    _jobs['blink'] = _api.app.after(500, _blink)


def _hide_dot():
    global _dot
    d, _dot = _dot, None
    _cancel('blink')
    if d is not None:
        try:
            d.destroy()
        except Exception:   # noqa
            pass


# ------------------------------------------------------------------ Einstellungen
def encoders():
    global _enc
    if _enc is None:
        from . import mfwriter
        try:
            found = mfwriter.encoders()
        except Exception:   # noqa
            found = {}
        _enc = {k: v for k, v in found.items() if k in OFFER}
    return _enc


def audio_devices():
    """[(Wert fuer die Einstellung, Anzeigetext)] - im eigenen Faden (COM als MTA darf den Tk-Faden nicht festlegen)"""
    import threading
    res = []

    def run():
        try:
            from . import wasapi
            res.extend(wasapi.devices())
        except Exception:   # noqa
            pass
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(10)
    out = []
    for d in res:
        txt = (tr('Systemton: %s') if d['kind'] == 'loop' else tr('Eingang: %s')) % d['name']
        out.append(('%s:%s' % (d['kind'], d['id']), txt + (tr(' (Standard)') if d['default'] else '')))
    return out


def parse_mb(t):
    """'unbegrenzt' -> 0, '750' / '750 MB' -> 750, '1,5 GB' -> 1500; Unsinn -> None"""
    t = t.strip().lower().replace(',', '.')
    if not t or t in (tr('unbegrenzt').lower(), 'unbegrenzt', 'unlimited', '0'):
        return 0
    m = 1000.0 if t.endswith('gb') else 1.0
    try:
        v = float(t.rstrip('gmbGMB ').strip()) * m
    except ValueError:
        return None
    return int(round(v)) if v >= 1 else None


def mb_text(v):
    v = int(v or 0)
    if not v:
        return tr('unbegrenzt')
    return ('%g GB' % (v / 1000.0)).replace('.', ',') if v % 1000 == 0 or v >= 10000 else '%d MB' % v


def open_settings():
    """Fenster „Aufnahme – Einstellungen“ -> das Toplevel (fuer Tests: .vars, .ok())"""
    global _dlg
    import tkinter as tk
    from tkinter import ttk
    if _dlg is not None:
        try:
            _dlg.destroy()
        except Exception:   # noqa
            pass
    app = _api.app
    c = cfg()
    d = tk.Toplevel(app)
    d.title(tr('Aufnahme – Einstellungen'))
    d.transient(app)
    d.resizable(False, False)
    F = _api.colors()                       # Fenster in den Farben des Designs (vorher grau), Umbruch waechst mit der UI-Groesse
    d.configure(bg=F['panel'])
    stl = ttk.Style(d)
    for s_ in ('TFrame', 'TLabel', 'TCheckbutton'):
        stl.configure('Aufnahme.' + s_, background=F['panel'], foreground=F['fg'], font=F['font'])
    stl.map('Aufnahme.TCheckbutton', background=[('active', F['panel'])], foreground=[('active', F['fg'])])
    f = ttk.Frame(d, padding=12, style='Aufnahme.TFrame')
    f.pack(fill='both', expand=True)
    keep = tr('Unverändert (Fensterinhalt)')
    size_txt = [keep] + ['%s × %s' % tuple(s.split('x')) for s in SIZES[1:]]
    enc = encoders()
    codecs = [k for k in OFFER if k in enc] or ['H.264']
    v = dict(size=tk.StringVar(value=size_txt[SIZES.index(c['size'])] if c['size'] in SIZES else keep),
             notitle=tk.BooleanVar(value=bool(c['notitle'])), scale=tk.StringVar(value='%d %%' % int(c['scale'])),
             fps=tk.StringVar(value=str(int(c['fps']))), codec=tk.StringVar(value=c['codec'] if c['codec'] in codecs else codecs[0]),
             cursor=tk.BooleanVar(value=bool(c['cursor'])), clicks=tk.BooleanVar(value=bool(c['clicks'])),
             folder=tk.StringVar(value=folder()), maxmb=tk.StringVar(value=mb_text(c['maxmb'])))
    auds = [('', tr('Kein Ton'))] + audio_devices()
    if c['audio'] and c['audio'] not in [a[0] for a in auds]:
        auds.append((c['audio'], tr('Gerät nicht gefunden – Standard wird genommen')))
    v['audio'] = tk.StringVar(value=next(a[1] for a in auds if a[0] == c['audio']) if c['audio'] in [a[0] for a in auds] else auds[0][1])
    rows = ((tr('Fenstergröße beim Start'), ttk.Combobox(f, textvariable=v['size'], values=size_txt, state='readonly', width=26)),
            ('', ttk.Checkbutton(f, style='Aufnahme.TCheckbutton', text=tr('Titelleiste während der Aufnahme ausblenden'),
                                 variable=v['notitle'])),
            (tr('Ausgabegröße'), ttk.Combobox(f, textvariable=v['scale'], values=['%d %%' % s for s in SCALES], state='readonly',
                                               width=8)),
            (tr('Bilder je Sekunde'), ttk.Combobox(f, textvariable=v['fps'], values=[str(s) for s in FPS], state='readonly', width=8)),
            (tr('Codec (MP4)'), ttk.Combobox(f, textvariable=v['codec'], values=codecs, state='readonly', width=16)),
            (tr('Ton'), ttk.Combobox(f, textvariable=v['audio'], values=[a[1] for a in auds], state='readonly', width=44)),
            (tr('Höchstgröße je Video'), ttk.Combobox(f, textvariable=v['maxmb'], width=12,
                                                       values=[mb_text(m) for m in MAXMB])),
            ('', ttk.Checkbutton(f, style='Aufnahme.TCheckbutton', text=tr('Mauszeiger aufnehmen'), variable=v['cursor'])),
            ('', ttk.Checkbutton(f, style='Aufnahme.TCheckbutton', text=tr('Mausklicks zeigen (gelber Kreis)'), variable=v['clicks'])))
    for i, (lab, w) in enumerate(rows):
        ttk.Label(f, style='Aufnahme.TLabel', text=lab).grid(row=i, column=0, sticky='w', padx=(0, 10), pady=3)
        w.grid(row=i, column=1, columnspan=2, sticky='w', pady=3)
    n = len(rows)
    ttk.Label(f, style='Aufnahme.TLabel', text=tr('Aufnahmeordner')).grid(row=n, column=0, sticky='w', padx=(0, 10), pady=3)
    ttk.Label(f, style='Aufnahme.TLabel', textvariable=v['folder'], width=40).grid(row=n, column=1, sticky='w', pady=3)

    def pick():
        from tkinter import filedialog
        p = filedialog.askdirectory(parent=d, title=tr('Aufnahmeordner wählen'), initialdir=v['folder'].get(), mustexist=False)
        if p:
            v['folder'].set(os.path.normpath(p))
    ttk.Button(f, text=tr('Ändern …'), command=pick).grid(row=n, column=2, sticky='e', padx=(6, 0))
    note = tr('Der rote Punkt oben links in der 3D-Ansicht beendet die Aufnahme und ist im Video nicht zu sehen. Gespeichert wird als MP4 mit dem '
              'Encoder von Windows.') + ' ' + tr('Größere Videos werden in mehrere Dateien geteilt („… (Teil 2).mp4“).') + ' ' + tr(
        'Fenstergröße und Ausgabegröße gelten nur für „Aufnahme starten“.')
    ttk.Label(f, style='Aufnahme.TLabel', text=note, wraplength=F['px'](560), justify='left').grid(
        row=n + 1, column=0, columnspan=3, sticky='w', pady=(8, 4))

    def ok():
        mb = parse_mb(v['maxmb'].get())
        if mb is None:
            from tkinter import messagebox
            messagebox.showerror(tr('Aufnahme – Einstellungen'), tr('Höchstgröße bitte als Zahl in MB oder GB eingeben, z. B. '
                                                                   '„750 MB“ oder „2 GB“ (leer = unbegrenzt).'), parent=d)
            return False
        s = _api.settings
        s['maxmb'] = mb
        at = v['audio'].get()
        s['audio'] = next((a[0] for a in auds if a[1] == at), '')
        st = v['size'].get()
        s['size'] = SIZES[size_txt.index(st)] if st in size_txt else 'keep'
        s['notitle'] = bool(v['notitle'].get())
        s['scale'] = int(v['scale'].get().split()[0])
        s['fps'] = int(v['fps'].get())
        s['codec'] = v['codec'].get()
        s['cursor'] = bool(v['cursor'].get())
        s['clicks'] = bool(v['clicks'].get())
        fo = v['folder'].get()
        default = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(_api.folder))), 'Aufnahmen')
        s['folder'] = '' if os.path.normcase(os.path.normpath(fo)) == os.path.normcase(os.path.normpath(default)) else fo
        _api.save_settings()
        close()
        if _fitdlg is not None:
            _fitdlg.refresh_info()
        return True

    def close():
        global _dlg
        _dlg = None
        d.destroy()
    b = ttk.Frame(f, style='Aufnahme.TFrame')
    b.grid(row=n + 2, column=0, columnspan=3, sticky='e', pady=(8, 0))
    ttk.Button(b, text=tr('OK'), command=ok).pack(side='left', padx=4)
    ttk.Button(b, text=tr('Abbrechen'), command=close).pack(side='left')
    d.protocol('WM_DELETE_WINDOW', close)
    d.vars, d.ok, d.size_txt, d.auds = v, ok, size_txt, auds
    _dlg = d
    return d
