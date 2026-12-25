# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Die Biene sagt Bescheid, wenn es eine neuere Version gibt (seit 0.181.0).

Nutzer: „Schön wäre so ein infobild mit der biene, die einen freundlich darauf hinweist, dass es eine neuere version gibt. Natürlich nur
wenn eine internet verbindung besteht.“ - abschaltbar auf der Karte selbst und unter Optionen (einstellungen.json 'update_check').

Einmal je Programmstart, im Hintergrund: Der Start wartet nie darauf. Ohne Internet, bei Fehlern und wenn alles aktuell ist, passiert
nichts Sichtbares. Übertragen wird nur die Anfrage selbst (hc/updater.py, Kennung "HoneyCAD"); geladen und eingespielt wird nichts, das
macht erst das Fenster "Update" nach einem Klick. Nach "Später" meldet sich die Biene für dieselbe Version erst am nächsten Tag wieder.

Die Karte ist ein Feld IM Hauptfenster (unten rechts), kein eigenes Fenster: Sie nimmt niemandem die Tastatur weg, wandert mit und liegt
nie über anderen Programmen.
"""
import os
import queue
import threading
import time
import tkinter as tk

from .i18n import T
from .version import VERSION

START_MS = 1500                    # so lange nach dem Programmstart wird gefragt
RUHE_MS = 700                      # Abstand, in dem auf die Antwort bzw. einen ruhigen Moment gewartet wird
ZU_MS = 25000                      # ohne Startmenü geht die Karte nach dieser Zeit von selbst zu (nicht, solange die Maus darauf steht)
BREITE = 330                       # Umbruch des Texts (144 dpi, UI-Größe 100 %; wächst mit)
RAND = 18


def an(app):
    """Soll beim Start nachgesehen werden? (Voreinstellung: ja)"""
    return bool(app.settings.get('update_check', True)) and not os.environ.get('HC_NOUPDATE')


def schalten(app):
    """Häkchen (Optionen oder Karte) geändert: merken"""
    from . import ui
    v = bool(app.upd_var.get())
    app.settings['update_check'] = v
    ui.save_settings(app.settings)
    app.hint('Beim Start sieht HoneyCAD nach, ob es eine neuere Version gibt' if v else
             'HoneyCAD fragt nicht mehr von selbst nach neuen Versionen - „Update …“ geht weiterhin')


def start(app):
    """Beim Programmstart aufrufen: fragt nach START_MS im Hintergrund nach"""
    if an(app):
        app.after(START_MS, lambda: _fragen(app))


def _heute():
    return time.strftime('%Y-%m-%d')


def _fragen(app):
    if not an(app):                                      # inzwischen abgeschaltet
        return
    q = queue.Queue()

    def go():
        from . import updater as up
        try:
            i = up.latest()
            q.put(i['version'] if i.get('url') and up.vkey(i['version']) > up.vkey(VERSION) else None)
        except Exception:  # noqa - kein Internet, GitHub nicht erreichbar ...: still
            q.put(None)
    threading.Thread(target=go, daemon=True, name='hc-update-check').start()
    _warten(app, q)


def _warten(app, q):
    try:
        v = q.get_nowait()
    except queue.Empty:
        app.after(RUHE_MS, lambda: _warten(app, q))
        return
    if v and list(app.settings.get('update_later') or ()) != [v, _heute()]:
        _ruhig(app, v)


def _ruhig(app, version):
    """Zeigen, sobald gerade nichts läuft: kein Dialog offen, keine Maustaste gedrückt, Fenster sichtbar"""
    if not an(app):
        return
    try:
        w = getattr(app, '_update_win', None)
        if w is not None and w.win.winfo_exists():       # der Nutzer sieht schon selbst nach
            return
        frei = app.grab_current() is None and app.drag is None and app.winfo_viewable()
    except (tk.TclError, KeyError):                      # KeyError: grab_current bei Fenstern, die Tk selbst anlegt
        frei = False
    if frei:
        zeige(app, version)
    else:
        app.after(RUHE_MS, lambda: _ruhig(app, version))


def offen(app):
    """Die offene Karte (Frame) oder None"""
    w = app.__dict__.get('_updkarte')
    try:
        return w if w is not None and w.winfo_exists() else None
    except tk.TclError:
        return None


def zu(app):
    w = app.__dict__.pop('_updkarte', None)
    if w is None:
        return
    try:
        if w.job is not None:
            app.after_cancel(w.job)
        w.destroy()
    except tk.TclError:
        pass


def oben(app):
    """Nach dem Öffnen des Startmenüs (es legt sich über alles): die Karte wieder nach vorn"""
    w = offen(app)
    if w is not None:
        w.tkraise()


def zeige(app, version):
    """Karte mit der Biene zeigen -> Frame"""
    from . import ui
    zu(app)
    px = lambda n: ui.px(app, n)                                                   # noqa: E731
    G, F = ui.PANEL2, ui.FG
    w = tk.Frame(app, bg=ui.HONEY)
    w.job, w.version = None, version
    box = tk.Frame(w, bg=G, padx=px(14), pady=px(12))
    box.pack(padx=px(2), pady=px(2))
    w.bild = ui.asset_image('biene_hinweis.png', height=px(112))
    if w.bild is not None:
        tk.Label(box, image=w.bild, bg=G, bd=0).pack(side='left', anchor='n', padx=(0, px(14)))
    r = tk.Frame(box, bg=G)
    r.pack(side='left', anchor='n')
    tk.Label(r, text=T('Es gibt eine neue Version!'), bg=G, fg=ui.ACCTXT, font=('Segoe UI', 12, 'bold'), anchor='w', justify='left',
             wraplength=px(BREITE)).pack(fill='x')
    tk.Label(r, text=T('HoneyCAD %s ist da, du benutzt gerade %s. Magst du sie dir ansehen? Deine Projekte und Einstellungen bleiben erhalten.')
             % (version, VERSION), bg=G, fg=F, font=ui.FONT, anchor='w', justify='left', wraplength=px(BREITE)).pack(fill='x', pady=(px(3), 0))
    z = tk.Frame(r, bg=G)
    z.pack(fill='x', pady=(px(10), 0))

    def ansehen():
        zu(app)
        app.cmd_update()

    def spaeter():
        app.settings['update_later'] = [version, _heute()]
        ui.save_settings(app.settings)
        zu(app)
    w.b_ja = ui.Btn(z, T('Ansehen …'), ansehen, 'Zeigt, was neu ist - geladen wird erst nach einem weiteren Klick', app, bg=ui.HONEY, fg='#1b1d23',
                    font=('Segoe UI', 10, 'bold'), padx=14, pady=5)
    w.b_ja.pack(side='left')
    w.b_nein = ui.Btn(z, T('Später'), spaeter, 'Karte schließen - die Biene erinnert dich morgen wieder', app, padx=12, pady=5)
    w.b_nein.pack(side='left', padx=(px(8), 0))
    w.cb = tk.Checkbutton(r, text=T('Beim Start nach neuen Versionen sehen'), variable=app.upd_var, command=lambda: schalten(app), bg=G, fg=ui.MUTED,
                          selectcolor=ui.PANEL, activebackground=G, activeforeground=F, font=ui.FONT, bd=0, highlightthickness=0, anchor='w', padx=0)
    w.cb.pack(fill='x', pady=(px(8), 0))
    w.place(relx=1.0, rely=1.0, x=-px(RAND), y=-px(RAND + 22), anchor='se')
    w.tkraise()
    app._updkarte = w

    def uhr(rest):
        """Im Startmenü bleibt die Karte stehen, im Projekt geht sie nach ZU_MS zu"""
        w.job = None
        if offen(app) is not w:
            return
        if getattr(app, '_sm', None) is None:
            x, y = app.winfo_pointerxy()
            drauf = 0 <= x - w.winfo_rootx() < w.winfo_width() and 0 <= y - w.winfo_rooty() < w.winfo_height()
            rest = max(rest, 3000) if drauf else rest - 500
            if rest <= 0:
                zu(app)
                return
        w.job = app.after(500, lambda: uhr(rest))
    uhr(ZU_MS)
    return w
