# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Erststart-Pruefung: fehlende Pakete erklaeren und auf Wunsch in den Ordner libs installieren.

Es wird nichts systemweit installiert - alle Pakete landen in HoneyCAD\\libs (gleicher Laufwerk/Ordner).
"""
import importlib.util
import json
import os
import subprocess
import sys
import threading

from . import i18n

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIBS = os.path.join(APP_DIR, 'libs')
SETTINGS = os.environ.get('HC_SETTINGS') or os.path.join(APP_DIR, 'einstellungen.json')

# (Importname, pip-Name, Beschreibung, Pflicht)
PAKETE = [
    ('numpy', 'numpy', 'Schnelle Zahlenrechnung - Grundlage für alle Geometrie-Berechnungen.', True),
    ('PIL', 'pillow', 'Bilder und Text (Anzeige, Symbole, Textobjekte).', True),
    ('scipy', 'scipy', 'Mathe-Werkzeuge für Geometrie und Rundungen.', True),
    ('skimage', 'scikit-image', 'Erzeugt die glatten Oberflächen bei der Kantenabrundung.', True),
    ('numba', 'numba', 'Beschleunigt die Rundung um ein Vielfaches (sonst Minuten statt Sekunden).', True),
    ('manifold3d', 'manifold3d', 'Schnelle, saubere Boolesche Operationen (Gruppieren, Löcher, '
                                 'Zusammenfügen) - auch bei 50+ Objekten.', False),
    ('moderngl', 'moderngl', 'Grafikkarten-Anzeige (GPU): flüssiges Arbeiten mit sehr vielen Objekten.', False),
    ('OCP', 'cadquery-ocp-novtk', 'Exakte Kantenabrundung (OpenCascade): makellose Rundungen an Grundformen und '
                                  'zusammengefügten Körpern in Sekunden.', False),
]
LEICHT = ('OCP',)          # nur nachsehen, ob vorhanden - nicht laden (grosse Bibliothek; geladen wird sie im Hilfsprozess)


def _add_libs():
    if os.path.isdir(LIBS) and LIBS not in sys.path:
        sys.path.append(LIBS)


def _geht(name):
    """Paket muss sich wirklich importieren lassen (ein mitkopierter libs-Ordner fuer eine andere
    Python-Version ist zwar vorhanden, aber unbrauchbar)."""
    if importlib.util.find_spec(name) is None:
        return False
    if name in LEICHT:
        return True
    try:
        importlib.import_module(name)
        return True
    except Exception:  # noqa
        for k in [k for k in sys.modules if k == name or k.startswith(name + '.')]:
            sys.modules.pop(k, None)
        return False


def fehlend():
    _add_libs()
    return [p for p in PAKETE if not _geht(p[0])]


def _settings():
    try:
        with open(SETTINGS, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa
        return {}


def _remember(value):
    d = _settings()
    d['pakete_abgelehnt'] = value
    try:
        with open(SETTINGS, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=2)
    except Exception:  # noqa
        pass


def _install(namen, log):
    os.makedirs(LIBS, exist_ok=True)
    tmp = os.path.join(APP_DIR, '_pip_tmp')
    os.makedirs(tmp, exist_ok=True)
    env = dict(os.environ, TMP=tmp, TEMP=tmp, PIP_CACHE_DIR=os.path.join(tmp, 'cache'),
               PIP_DISABLE_PIP_VERSION_CHECK='1')
    cmd = [sys.executable, '-m', 'pip', 'install', '--target', LIBS, '--upgrade',
           '--no-warn-script-location'] + namen
    try:
        proc = subprocess.Popen(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for line in proc.stdout:
            log(line.rstrip())
        ok = proc.wait() == 0
    except Exception as e:  # noqa
        log('Fehler: %s' % e)
        ok = False
    try:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception:  # noqa
        pass
    return ok


def pruefe_pakete():
    """Beim Start aufrufen. Fragt nur, wenn Pakete fehlen (und nur einmal, wenn abgelehnt)."""
    i18n.init()
    T = i18n.T
    if getattr(sys, 'frozen', False):
        return
    miss = fehlend()
    if not miss:
        return
    pflicht = [p for p in miss if p[3]]
    if not pflicht and _settings().get('pakete_abgelehnt'):
        return
    import tkinter as tk
    from tkinter import messagebox, ttk
    root = tk.Tk()
    root.withdraw()
    text = T('HoneyCAD braucht für volle Leistung ein paar Zusatzpakete, die auf diesem Rechner fehlen:\n\n')
    for p in miss:
        text += '  • %s – %s\n' % (p[1], T(p[2]))
    text += T('\nWarum? Ohne diese Pakete ist HoneyCAD langsamer oder kann Funktionen nicht anbieten.\n'
              'Wohin? Die Pakete werden nur in den Ordner\n%s\ninstalliert - nichts am restlichen System '
              'wird verändert, und du kannst den Ordner jederzeit löschen.\n'
              'Dafür wird einmalig eine Internetverbindung benötigt (ca. 100-300 MB).\n\n'
              'Jetzt installieren?') % LIBS
    if not messagebox.askyesno('HoneyCAD – Pakete installieren?', text, parent=root):
        _remember(True)
        root.destroy()
        return
    win = tk.Toplevel(root)
    win.title('HoneyCAD – Installation')
    try:                                                          # 0.161.1: waechst mit der Bildschirm-DPI (wie ui.fit_window)
        f = max(1.0, float(win.tk.call('tk', 'scaling')) / 2.0)
    except Exception:   # noqa
        f = 1.0
    win.geometry('%dx%d' % (int(620 * f), int(300 * f)))
    ttk.Label(win, text='Pakete werden installiert - bitte warten ...').pack(anchor='w', padx=10, pady=(10, 4))
    box = tk.Text(win, height=12, font=('Consolas', 8))
    box.pack(fill='both', expand=True, padx=10, pady=6)
    result = {}

    def log(s):
        win.after(0, lambda: (box.insert('end', s + '\n'), box.see('end')))

    def work():
        result['ok'] = _install([p[1] for p in miss], log)
        win.after(0, win.quit)

    threading.Thread(target=work, daemon=True).start()
    win.protocol('WM_DELETE_WINDOW', lambda: None)
    win.mainloop()
    win.destroy()
    importlib.invalidate_caches()
    if result.get('ok') and not fehlend():
        _remember(False)
        messagebox.showinfo('HoneyCAD', 'Installation abgeschlossen.', parent=root)
    else:
        messagebox.showwarning('HoneyCAD', 'Nicht alles konnte installiert werden.\n'
                               'HoneyCAD startet trotzdem, ggf. mit eingeschränkten Funktionen.', parent=root)
    root.destroy()
