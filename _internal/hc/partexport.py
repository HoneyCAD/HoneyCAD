# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Export als STL/OBJ: mehrere Teile einzeln speichern (seit 0.179.0). Aus „werwolf“ werden werwolf_001.stl, werwolf_002.stl ...

Was ist EIN Teil? Ein Objekt der Szene; eine Gruppe zaehlt als eines. Koerper, die ineinander stecken (gemeinsames Volumen), gehoeren
zusammen und kommen in dieselbe Datei. Nur beruehren reicht nicht: Die Teile einer getrennten Figur liegen an der Naht aneinander an und
sollen trotzdem einzeln heraus. Das Fenster bietet immer auch „Alles in eine Datei“ an."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox

from . import csg, profiles
from .i18n import T

MIN_VOL, MIN_REL = 0.01, 1e-4        # so viel gemeinsames Volumen (mm³ bzw. Anteil am kleineren Teil) heisst „verbunden“
SHOW = 12                            # so viele Teile nennt das Fenster beim Namen


def _touch(a, b):
    """Huellquader ueberlappen sich wirklich (nicht nur Kante an Kante)"""
    return all(a[0][i] < b[1][i] - 1e-4 and b[0][i] < a[1][i] - 1e-4 for i in range(3))


def _solid(o):
    import numpy as np
    from . import textfit
    A = textfit.world_tris(o)
    m = csg.manifold_from_arrays(A, np.zeros(len(A), dtype=np.int64), repair=True)
    if m is None and len(A):                          # gespiegelt: Dreiecke andersherum
        m = csg.manifold_from_arrays(A[:, ::-1], np.zeros(len(A), dtype=np.int64))
    return m


def parts(objs):
    """Sichtbare Koerper -> Liste der Teile, jedes eine Liste von Objekten (Reihenfolge wie in der Szene)."""
    L = [o for o in objs if not o.hole and not o.hidden and o.kind != 'image']
    up = list(range(len(L)))

    def top(i):
        while up[i] != i:
            i = up[i]
        return i
    box = [o.aabb() for o in L]
    m = {}
    for i in range(len(L)):
        for j in range(i):
            a, b = top(i), top(j)
            if a == b or not _touch(box[i], box[j]):
                continue
            for k in (i, j):
                if k not in m:
                    try:
                        m[k] = _solid(L[k])
                    except Exception:   # noqa - offenes Netz: laesst sich nicht pruefen, zaehlt als eigenes Teil
                        m[k] = None
            if m[i] is None or m[j] is None:
                continue
            v = (m[i] ^ m[j]).volume()
            if v > MIN_VOL + MIN_REL * min(m[i].volume(), m[j].volume()):
                up[max(a, b)] = min(a, b)
    out = {}
    for i, o in enumerate(L):
        out.setdefault(top(i), []).append(o)
    return [out[k] for k in sorted(out)]


def file_name(base, i, ext):
    return '%s_%03d%s' % (base, i, ext)


def existing(folder, base, n, ext):
    """(Dateien, die ueberschrieben wuerden, aeltere Nummern dahinter)"""
    try:
        have = {f.lower(): f for f in os.listdir(folder)}
    except OSError:
        return [], []
    same = [have[k] for k in (file_name(base, i, ext).lower() for i in range(1, n + 1)) if k in have]
    more, i = [], n + 1
    while file_name(base, i, ext).lower() in have:
        more.append(have[file_name(base, i, ext).lower()])
        i += 1
    return same, more


def write(ps, holes, func, folder, base, ext, apply_holes=True, progress=None):
    """Jedes Teil in eine eigene Datei. -> [(Pfad, Dreiecke)]. Teile, von denen Loecher nichts uebrig lassen, bekommen keine Datei."""
    os.makedirs(folder, exist_ok=True)
    out = []
    for k, objs in enumerate(ps):
        if progress is not None:
            progress(k, len(ps))
        p = os.path.join(folder, file_name(base, len(out) + 1, ext))
        n = func(p, list(objs) + list(holes), apply_holes)
        if n:
            out.append((p, n))
        else:
            os.remove(p)
    return out


def start_name(app):
    return os.path.splitext(os.path.basename(app.path))[0] if app.path else 'HoneyCAD_Modell'


def ask(app, ps, ext):
    """Fenster „Mehrere Teile exportieren“ -> None (abgebrochen), 'one' (alles in eine Datei) oder (Ordner, Name)."""
    from . import ui
    last = getattr(app, '_parts_last', None)                     # im selben Projekt: Ordner und Name vom letzten Mal
    folder0, name0 = last[1:] if last and last[0] == app.path else (app._work_dir(), start_name(app))
    win = tk.Toplevel(app)
    app._parts_win = win
    win.title(T('Mehrere Teile exportieren'))
    win.configure(bg=ui.PANEL)
    win.transient(app)
    win.resizable(False, False)
    win.columnconfigure(1, weight=1)
    wrap = ui.px(app, 470)
    tk.Label(win, text=T('Jedes Teil als eigene Datei speichern?'), bg=ui.PANEL, fg=ui.FG, font=ui.FONT_H).grid(
        row=0, column=0, columnspan=3, padx=14, pady=(12, 2), sticky='w')
    tk.Label(win, text=T('Es sind %d einzelne Teile. Im Slicer lassen sie sich dann einzeln verschieben und drehen.') % len(ps), bg=ui.PANEL,
             fg=ui.MUTED, font=ui.FONT, justify='left', wraplength=wrap).grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 8), sticky='w')
    name, folder = tk.StringVar(value=name0), tk.StringVar(value=folder0)
    ents = []
    for r, (lab, var) in enumerate(((T('Name'), name), (T('Zielordner'), folder))):
        tk.Label(win, text=lab, bg=ui.PANEL, fg=ui.FG, font=ui.FONT).grid(row=2 + r, column=0, padx=(14, 6), pady=3, sticky='w')
        e = tk.Entry(win, textvariable=var, width=46, bg=ui.PANEL2, fg=ui.FG, insertbackground=ui.FG, relief='flat', font=ui.FONT)
        e.grid(row=2 + r, column=1, columnspan=2 if r == 0 else 1, padx=(0, 14 if r == 0 else 6), pady=3, ipady=3, sticky='ew')
        ents.append(e)

    def choose():
        f = filedialog.askdirectory(parent=win, title=T('Ordner für die Teile wählen'), initialdir=folder.get() or folder0, mustexist=False)
        if f:
            folder.set(os.path.normpath(f))
            ents[1].xview_moveto(1.0)
    ui.Btn(win, 'Ordner wählen …', choose, 'Ordner für die Teile wählen', app, padx=8).grid(row=3, column=2, padx=(0, 14), sticky='e')
    prev = tk.Label(win, bg=ui.PANEL, fg=ui.FG, font=ui.FONT, justify='left', wraplength=wrap)
    prev.grid(row=4, column=0, columnspan=3, padx=14, pady=(8, 0), sticky='w')
    lst = tk.Frame(win, bg=ui.PANEL)                             # welche Nummer welches Teil wird: Farbe, Nummer, Name (zwei Spalten)
    lst.grid(row=5, column=0, columnspan=3, padx=14, pady=(4, 4), sticky='w')
    rows = (min(len(ps), SHOW) + 1) // 2
    for i, q in enumerate(ps[:SHOW]):
        r, c = i % rows, i // rows * 2
        tk.Frame(lst, bg=q[0].color, width=ui.px(app, 14), height=ui.px(app, 14), highlightthickness=1, highlightbackground=ui.MUTED).grid(
            row=r, column=c, padx=(0 if c == 0 else 22, 6), pady=2)
        tk.Label(lst, text=label(i, q), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).grid(row=r, column=c + 1, sticky='w')
    if len(ps) > SHOW:
        tk.Label(lst, text=T('… und %d weitere') % (len(ps) - SHOW), bg=ui.PANEL, fg=ui.MUTED, font=ui.FONT).grid(
            row=rows, column=0, columnspan=4, sticky='w')

    def clean():
        return name.get().strip()

    def show(*_a):
        n, bad = clean(), profiles.check_name(clean(), allow_standard=True)
        prev.configure(text=T(bad[0]) % bad[1] if bad else '%s  …  %s' % (file_name(n, 1, ext), file_name(n, len(ps), ext)),
                       fg='#e06a5a' if bad else ui.FG)
    name.trace_add('write', show)
    show()
    res = {}

    def ok(_e=None):
        n, f = clean(), folder.get().strip()
        bad = profiles.check_name(n, allow_standard=True)
        if bad or not f or not os.path.isabs(f):
            messagebox.showinfo(T('Mehrere Teile exportieren'), T(bad[0]) % bad[1] if bad else T('Bitte einen Ordner wählen.'), parent=win)
            ents[0 if bad else 1].focus_set()
            return
        f = os.path.normpath(f)
        same, more = existing(f, n, len(ps), ext)
        if same:
            q = T('In diesem Ordner gibt es schon %d Dateien mit diesen Namen (%s). Überschreiben?') % (len(same), short(same))
            if more:
                q += '\n\n' + T('Von früher liegt dort außerdem %s. Das gehört nicht zu diesem Export und bleibt liegen.') % short(more)
            if not messagebox.askyesno(T('Mehrere Teile exportieren'), q, parent=win):
                return
        res['r'] = (f, n)
        win.destroy()

    def one():
        res['r'] = 'one'
        win.destroy()
    row = tk.Frame(win, bg=ui.PANEL)
    row.grid(row=6, column=0, columnspan=3, padx=14, pady=(8, 12), sticky='e')
    ui.Btn(row, 'Abbrechen', win.destroy, '', app, padx=12).pack(side='right')
    ui.Btn(row, 'Alles in eine Datei', one, 'Wie bisher: alle Teile zusammen in einer Datei', app, padx=12).pack(side='right', padx=(0, 8))
    ui.Btn(row, 'Einzeln speichern', ok, 'Je Teil eine Datei mit fortlaufender Nummer', app, bg=ui.HONEY, fg='#1b1d23', padx=12).pack(
        side='right', padx=(0, 8))
    win.x_ok, win.x_name, win.x_folder, win.x_prev = ok, name, folder, prev      # fuer Tests (nicht _name: so heisst es bei Tk)
    win.bind('<Return>', ok)
    win.bind('<Escape>', lambda e: win.destroy())
    win.update_idletasks()
    win.geometry('+%d+%d' % (app.winfo_rootx() + max(0, (app.winfo_width() - win.winfo_width()) // 2),
                             app.winfo_rooty() + max(0, (app.winfo_height() - win.winfo_height()) // 3)))
    ents[1].xview_moveto(1.0)
    ents[0].focus_set()
    ents[0].selection_range(0, 'end')
    win.grab_set()
    app.wait_window(win)
    r = res.get('r')
    if isinstance(r, tuple):
        app._parts_last = (app.path,) + r
    return r


def short(names):
    return names[0] if len(names) == 1 else '%s … %s' % (names[0], names[-1])


def label(i, q):
    """„001  Körper“; mehrere Objekte in einem Teil: „001  Quader + Zylinder …“"""
    s = ' + '.join(o.name for o in q[:2]) + (' …' if len(q) > 2 else '')
    return '%03d  %s' % (i + 1, s if len(s) <= 34 else s[:33] + '…')


def run(app, ps, holes, func, ext, apply_holes, folder, base):
    """Schreiben mit Balken unten links. -> [(Pfad, Dreiecke)] oder None bei einem Fehler (mit Meldung)."""
    def melde(k, n):
        app.progress(k / float(n), T('Teil %d von %d wird gespeichert ...') % (k + 1, n), eta=False)
        app.update_idletasks()
    try:
        app.configure(cursor='watch')
        app.update_idletasks()
        out = write(ps, holes, func, folder, base, ext, apply_holes, melde)
    except Exception as ex:  # noqa
        messagebox.showerror('Export', str(ex))
        return None
    finally:
        app.configure(cursor='')
        app.progress(None)
    if out:
        app.hint('%d Teile einzeln gespeichert: %s in %s' % (len(out), short([os.path.basename(p) for p, _n in out]), folder))
    else:
        app.nein('Nichts zu exportieren')
    return out
