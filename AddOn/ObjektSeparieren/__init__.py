# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Objekt separieren - HoneyCAD-Add-on: eine Figur in Koerperteile zerlegen, die genau an ihren natuerlichen Falten getrennt sind und sich mit
Zapfen und Loch wieder zusammenstecken lassen. Von Hand im grossen Fenster, automatisch oder durch eine KI (MCP).

Aufbau: voxel.py (Wuerfelgitter, Spitzen), seams.py (Uebergaenge finden), refine.py (Empfehlungen pruefen und ergaenzen), body.py (Koerper, feine Naht, Trennen), cut.py (Schnittflaeche,
Zapfen, Loch), near.py (oertlicher Ausschnitt), magic.py + marks.py + alike.py + inlay.py + many.py (Magischer Pinsel, gleiche Stellen, viele Stellen auf einmal), cavity.py (Hohlraum hinter Fenstern),
farm.py (Rechenfaeden), session.py (eine Sitzung), gl.py + view.py (Grafik), window.py + tools.py + magictool.py (Fenster), commit.py
(Uebernehmen), mcplist.py + mcp.py (KI-Werkzeuge), texts.py (Englisch). Verfahren und Recherche: Claude-Context/WISSEN/Objekt_separieren.md."""
import sys

_api = None
_win = None              # offenes Fenster


def register(api):
    global _api
    from . import mcplist
    from .texts import TEXTS
    _api = api
    api.add_translations(TEXTS)
    api.add_bar_button('Objekt separieren', open_selected,
                       hint='Objekt separieren (Add-on): die ausgewählte Figur in Körperteile zerlegen, die sich wieder zusammenstecken lassen')
    mcplist.register(api)
    api.on_quit(lambda: _leave(True))


def _mcp_stop():
    """Laufende Sitzung einer KI beenden (nur wenn mcp.py ueberhaupt schon geladen ist)"""
    m = sys.modules.get(__name__ + '.mcp')
    if m is not None:
        m.stop()


def _leave(may_stay):
    """Fenster verlassen, weil HoneyCAD beendet oder das Add-on ausgeschaltet wird: Getrenntes geht nie ungefragt verloren.
    may_stay: "Abbrechen" ist moeglich. -> False = der Nutzer will bleiben"""
    from tkinter import messagebox
    T = _api.tr
    w = current_window()
    if w is None:
        _mcp_stop()
        return True
    if w._work is not None and may_stay:                          # es wird gerade gerechnet
        w.say('Bitte noch einen Moment, es wird gerade gerechnet.')
        return False
    if w.changed():
        ask = messagebox.askyesnocancel if may_stay else messagebox.askyesno
        a = ask(T('Objekt separieren'), T('Die getrennten Teile von „%s“ sind noch nicht übernommen. Jetzt ins Projekt übernehmen?') % w.obj.name,
                icon='warning', parent=w.win)
        if a is None:
            return False
        if a:
            w.apply()
            return True
    w.close()
    return True


def unregister(_a):
    global _win
    _leave(False)
    if _win is not None:
        w, _win = _win, None
        w.close()
    _mcp_stop()


def current_window():
    """Offenes Fenster oder None"""
    return _win if _win is not None and not _win.closed else None


def open_window(o):
    global _win
    from .window import SepWin
    w = SepWin(_api, o)
    w.on_close = _closed
    _win = w
    return w


def _closed(w):
    global _win
    if _win is w:
        _win = None


def usable(o):
    """Grund, warum sich o nicht zerlegen laesst, oder ''"""
    if o.hole or o.kind == 'image':
        return 'Löcher und Bild-Ebenen lassen sich nicht zerlegen.'
    return ''


def open_selected():
    """Knopf: Fenster fuer das ausgewaehlte Objekt"""
    from tkinter import messagebox
    T = _api.tr
    w = current_window()
    if w is not None:                                             # schon offen: nach vorn holen
        w.win.deiconify()
        w.win.lift()
        w.win.focus_force()
        return w
    if getattr(_api.app, 'gpu', None) is None:
        messagebox.showerror(T('Objekt separieren'), T('Objekt separieren braucht die Grafikkarte (OpenGL 3.3).'), parent=_api.app)
        return None
    sel = [o for o in _api.selected() if not o.hidden]
    if len(sel) != 1:
        messagebox.showinfo(T('Objekt separieren'), T('Bitte genau ein Objekt auswählen.') + (
            '\n\n' + T('Mehrere Teile zusammen zerlegen: zuerst gruppieren (Strg+G).') if len(sel) > 1 else ''), parent=_api.app)
        return None
    t = usable(sel[0])
    if t:
        messagebox.showinfo(T('Objekt separieren'), T(t), parent=_api.app)
        return None
    return open_window(sel[0])
