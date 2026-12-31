# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Colorierer - HoneyCAD-Add-on: 3D-Modelle bemalen (fuer Mehrfarbdruck), von Hand im Malmodus oder durch eine KI (MCP).

Menueleiste oben: "Colorierer ▾" mit "Malmodus …" und "Gemaltes löschen …".
Aufbau: meshcore.py (Netz, Teilen, Strahl), surface.py (Rillen, Teilflaechen, Relief), session.py (Werkzeuge, Rueckgaengig), gl.py (Zeichnen),
view.py (3D-Ansicht wie im Hauptfenster), tools.py + window.py (Fenster), colors.py (Farben, CYMK Mischer), commit.py (Uebernehmen, Loeschen),
mcp.py (KI-Werkzeuge), texts.py (Englisch). Recherche und Verfahren: Claude-Context/WISSEN/Colorierer.md."""

_api = None
_win = None              # offenes Malmodus-Fenster


def register(api):
    global _api
    from . import mcp
    from .texts import TEXTS
    _api = api
    api.add_translations(TEXTS)
    api.add_bar_button('Colorierer', hint='Colorierer (Add-on): das ausgewählte Modell bemalen, für den Druck mit mehreren Farben',
                       menu=[('Malmodus …', paint_mode), ('Gemaltes löschen …', clear_paint)])
    mcp.register(api)
    api.on_quit(lambda: _leave(True))


def _leave(may_stay):
    """Malmodus verlassen, weil HoneyCAD beendet oder das Add-on ausgeschaltet wird: nicht uebernommenes Gemaltes geht nie ungefragt
    verloren. may_stay: "Abbrechen" ist moeglich. -> False = der Nutzer will bleiben"""
    from tkinter import messagebox
    T = _api.tr
    w = current_window()
    if w is None:
        return True
    if w.s is not None and w.s.dirty and w.s.undo_stack:
        ask = messagebox.askyesnocancel if may_stay else messagebox.askyesno
        a = ask(T('Colorierer'), T('Im Malmodus ist noch Gemaltes von „%s“, das nicht übernommen ist. Jetzt ins Projekt übernehmen?') % w.obj.name,
                icon='warning', parent=w.win)
        if a is None:
            return False
        if a:
            w.apply()
            return True
    w.close()
    return True


def unregister(api):
    global _win
    from . import mcp
    _leave(False)
    if _win is not None:
        w, _win = _win, None
        w.close()
    mcp.stop()


def current_window():
    """Offenes Malmodus-Fenster oder None"""
    return _win if _win is not None and not _win.closed else None


def open_window(o):
    global _win
    from .window import PaintWin
    w = PaintWin(_api, o)
    w.on_close = _closed
    _win = w
    return w


def _closed(w):
    global _win
    if _win is w:
        _win = None


def _one():
    """Genau ein bemalbares Objekt aus der Auswahl oder None (mit Meldung)"""
    from tkinter import messagebox
    T = _api.tr
    sel = [o for o in _api.selected() if not o.hidden]
    if len(sel) != 1:
        messagebox.showinfo(T('Colorierer'), T('Bitte genau ein Objekt auswählen.') + (
            '\n\n' + T('Mehrere Teile zusammen bemalen: zuerst gruppieren (Strg+G).') if len(sel) > 1 else ''), parent=_api.app)
        return None
    o = sel[0]
    if o.hole or o.kind == 'image':
        messagebox.showinfo(T('Colorierer'), T('Löcher und Bild-Ebenen lassen sich nicht bemalen.'), parent=_api.app)
        return None
    return o


def paint_mode():
    """Menue: Malmodus fuer das ausgewaehlte Objekt"""
    from tkinter import messagebox
    T = _api.tr
    w = current_window()
    if w is not None:                                             # schon offen: nach vorn holen
        w.win.deiconify()
        w.win.lift()
        w.win.focus_force()
        return w
    if getattr(_api.app, 'gpu', None) is None:
        messagebox.showerror(T('Colorierer'), T('Der Malmodus braucht die Grafikkarte (OpenGL 3.3).'), parent=_api.app)
        return None
    o = _one()
    return None if o is None else open_window(o)


def clear_paint():
    """Menue: Bemalung des ausgewaehlten Objekts loeschen (mit Rueckfrage)"""
    from tkinter import messagebox

    from . import commit
    T = _api.tr
    o = _one()
    if o is None:
        return False
    w = current_window()
    if w is not None and (w.oid, w.project) == (o.id, _api.project):
        messagebox.showinfo(T('Colorierer'), T('Dieses Objekt ist gerade im Malmodus offen. Bitte dort zuerst übernehmen oder abbrechen.'), parent=_api.app)
        return False
    if not commit.has_paint(o):
        messagebox.showinfo(T('Colorierer'), T('„%s“ ist nicht bemalt.') % o.name, parent=_api.app)
        return False
    if not messagebox.askyesno(T('Gemaltes löschen'), T('Soll die Bemalung von „%s“ wirklich gelöscht werden?') % o.name + '\n\n'
                               + T('Die Form bleibt. Mit Strg+Z kommt die Bemalung zurück.'), default='no', icon='warning', parent=_api.app):
        return False
    r = commit.clear(_api, o)
    _api.message(T({'form': 'Bemalung gelöscht, die ursprüngliche Form ist zurück.', 'farben': 'Bemalung gelöscht, die Farben von vorher sind zurück.',
                    'entfernt': 'Bemalung gelöscht.'}[r]))
    return True
