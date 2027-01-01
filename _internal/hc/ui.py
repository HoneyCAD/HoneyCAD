# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""HoneyCAD - Benutzeroberflaeche (Tkinter, dunkles Design)."""
import json
import math
import os
import re
import sys
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

import numpy as np

from . import csg
from . import pick
from . import scene as sc
from .geom import (DEFAULT_PARAMS, IDENT, PARAM_SPECS, axis_matrix, euler_from_matrix, mat_T, mat_mul, mat_vec,
                   snap_val)
from . import busy, render
from .npmesh import kennung as _kennung
from . import mauswache
from . import aero
from . import tkdel
from .historymode import HistoryMixin
from .hollowmode import HollowMixin
from .signmode import SignMixin
from .chainmode import ChainMixin
from .mechmode import MechMixin
from .moldmode import MoldMixin
from .negmoldmode import NegMoldMixin
from .flatboxmode import FlatBoxMixin
from .stampmode import StampMixin
from .cuttermode import CutterMixin
from .valvemode import ValveMixin
from .vasemode import VaseMixin
from .viewcube import ViewCubeMixin
from .mascot import MascotMixin
from .startmenu import ProjectMixin
from .drawingmode import DrawingMixin
from .version import VERSION
from .ruler import RulerMixin
from .smoothcam import SmoothCamMixin
from .mauswache import MausWacheMixin
from .selbox import SelBoxMixin, is_size_handle
from .alongmode import AlongMixin
from .mirrormode import MirrorMixin
from .dockmode import DockMixin
from .duplmode import DuplMixin
from .mcpui import McpUiMixin
from .textmode import TextModeMixin
from .deformmode import DeformModeMixin
from .bendmode import BendMixin
from .render import (HONEY, Camera, Renderer, closest_on_line, ray_plane_z)
from . import i18n

tkdel.install()      # Reste geschlossener Fenster raeumt nur der Hauptfaden weg
i18n.init()          # Sprache aus einstellungen.json (Deutsch/English); muss vor dem Aufbau der Oberflaeche laufen
T = i18n.T

THEMES = {
    'dark': dict(BG='#1b1d23', PANEL='#23262e', PANEL2='#2d313b', PANEL3='#383d49', FG='#e7e9ee',
                 MUTED='#9aa1b0', LINE='#3a3f4c', SEL='#8a5d10', ACCTXT='#f5a623', TINT='#514637'),
    'light': dict(BG='#e4e7ec', PANEL='#f3f4f7', PANEL2='#ffffff', PANEL3='#dde1e8', FG='#1f2430',
                  MUTED='#5f6878', LINE='#c3c9d4', SEL='#f7c873', ACCTXT='#a85d00', TINT='#fdebcf'),
}
THEMES[aero.NAME] = dict(aero.UI)          # seit 0.140.0: Frutiger Aero (Farben + Glanzbilder, hc/aero.py)
render.THEMES.setdefault(aero.NAME, dict(aero.RENDER))
THEME_LABELS = (('light', 'Hell'), ('dark', 'Dunkel'), (aero.NAME, 'Honigglas'))
BG = PANEL = PANEL2 = PANEL3 = FG = MUTED = LINE = SEL = ACCTXT = TINT = ''   # TINT (0.139.0): dezent Honig, Optionen/Update
THEME_NAME = 'dark'
_SKIN_HOLD = False                              # waehrend apply_theme umfaerbt: Knoepfe nicht einzeln neu zeichnen


_GL_STAND = None


def gl_stand():
    """Pruefsumme von glrender.py: die Kachelbilder des Aero-Designs zeichnet die Grafikkarte - aendert sich das Zeichnen dort,
    werden sie neu gebaut (glrender.py steht in thumbcache.NOT_SHAPE und erneuert die Kacheln sonst nicht)."""
    global _GL_STAND
    if _GL_STAND is None:
        import hashlib
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'glrender.py'), 'rb') as f:
                _GL_STAND = hashlib.sha1(f.read().replace(b'\r\n', b'\n')).hexdigest()[:12]
        except OSError:
            _GL_STAND = VERSION
    return _GL_STAND


def set_theme_globals(name):
    global THEME_NAME
    THEME_NAME = name
    globals().update(THEMES[name])
    render.set_theme(name)
    aero.set_active(name == aero.NAME)


set_theme_globals('dark')
FONT = ('Segoe UI', 9)
FONT_B = ('Segoe UI', 9, 'bold')
FONT_H = ('Segoe UI', 10, 'bold')
_TK_BASE = None                                 # tk scaling ohne UI-Groesse (erstes Fenster im Prozess)
_TK_SET = None                                  # zuletzt von HoneyCAD gesetzter Wert
OV = 1.0                                        # Groesse von Griffen, Pfeilen, Masslinien in der 3D-Ansicht (= ui_factor, 0.161.1)
LIB_W = 268                                     # Breite der Kachel-Leiste rechts ohne ihre Scrollleiste
LIB_PADX = 3                                    # Abstand der Kacheln (je Seite)
LIB_MARGIN = 3                                  # so viel Luft bleibt links und rechts neben der Kachel-Beschriftung
AERO_AXIS_FG = '#2f5373'                        # Aero: Beschriftung auf Achsentoenung (App._axis_fg)
_SHORT = {'mit', 'für', 'in', 'im', 'an', 'am', 'auf', 'aus', 'und', 'oder', 'von', 'zum', 'zur', 'der', 'die', 'das', 'ohne',
          'with', 'for', 'in', 'on', 'of', 'and', 'or', 'the', 'a', 'an', 'to', 'from', 'without'}


def fit_lines(text, measure, avail, force=False):
    """Beschriftung auf hoechstens zwei Zeilen verteilen, die jede hoechstens avail breit sind (measure: Text -> Pixel).
    Gebrochen wird nur an Leerzeichen und nach Bindestrichen. Unter den passenden Teilungen gewinnt die, bei der kein kurzes
    Bindewort (mit, für, with ...) am Zeilenende haengt, dann die mit der kuerzeren laengeren Zeile (ausgewogen, steht mittig
    am schoensten). -> Liste der Zeilen oder None, wenn es nicht passt. force (Notfall): passt keine Teilung, trotzdem die
    ausgewogenste nehmen (ein einzelnes Wort bleibt eine Zeile)."""
    if measure(text) <= avail:
        return [text]
    best = None
    for i, ch in enumerate(text):
        if ch == ' ':
            a, b = text[:i].rstrip(), text[i + 1:].lstrip()
        elif ch == '-' and 0 < i < len(text) - 1 and text[i + 1] != ' ':
            a, b = text[:i + 1], text[i + 1:]
        else:
            continue
        if not a or not b:
            continue
        wa, wb = measure(a), measure(b)
        if not force and (wa > avail or wb > avail):
            continue
        last = a.split()[-1] if a.split() else a
        key = (max(wa, wb),) if force else (1 if last.lower() in _SHORT else 0, max(wa, wb))
        if best is None or key < best[0]:
            best = (key, [a, b])
    if best is None:
        return [text] if force else None
    return best[1]


APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSET_DIR = os.path.join(getattr(sys, '_MEIPASS', APP_DIR), 'assets')   # Icons, Logo (Ordner assets/)


def asset_source(name):
    """Pfad eines Bildes im Ordner assets/ (in der EXE: _internal/assets)."""
    return os.path.join(ASSET_DIR, name)


def asset_photo(name):
    """Bild unveraendert als tk.PhotoImage (ohne PIL)."""
    src = asset_source(name)
    if isinstance(src, str):
        return tk.PhotoImage(file=src)
    import base64
    return tk.PhotoImage(data=base64.b64encode(src.getvalue()))


def asset_image(name, height=None, width=None):
    """Bild aus assets/ als tk.PhotoImage, leerer Rand abgeschnitten und auf Hoehe/Breite skaliert (PIL, sonst ungeskaliert)."""
    path = name
    try:
        from PIL import Image, ImageTk
        im = Image.open(asset_source(name)).convert('RGBA')
        box = im.split()[3].point(lambda v: 255 if v > 10 else 0).getbbox()
        if box:
            im = im.crop(box)
        if height or width:
            f = min((height / im.height) if height else 1e9, (width / im.width) if width else 1e9)
            im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS)
        return ImageTk.PhotoImage(im)
    except Exception:  # noqa - ohne PIL: Originalgroesse
        return asset_photo(path)
if getattr(sys, 'frozen', False):          # als EXE: Einstellungen/Modelle neben der EXE
    APP_DIR = os.path.dirname(sys.executable)
MODEL_DIR = os.path.join(APP_DIR, 'Modelle')
ADDON_DIR = os.environ.get('HC_ADDONS') or os.path.join(APP_DIR, 'AddOn')      # Add-ons (seit 0.128.0); HC_ADDONS: nur Tests
IMPORT_REDUCE_MIN = 100000      # ab so vielen Dreiecken bietet der Import an, das Netz auszuduennen (seit 0.112.7)
IMPORT_TINY = 3.0               # laengste Seite darunter (mm): die Datei hat wohl keine Einheit (KI-Seiten, Blender) - Groesse vorschlagen
IMPORT_HUGE = 1000.0            # darueber: groesser als jeder Drucker, darauf hinweisen
IMPORT_FIT = 100.0              # Vorschlag fuer Modelle ohne Einheit: laengste Seite (mm)
IMPORT_UNITS = (('mm', 'Millimeter', 1.0), ('cm', 'Zentimeter', 10.0), ('m', 'Meter', 1000.0), ('in', 'Zoll', 25.4),
                ('fit', 'Ohne Einheit', None))
IMPORT_REGULAR_MIN = 0.15       # Anteil technischer Flaechen, unter dem der parametrische Import nichts bringt (reconstruct.regular_share)
IMPORT_REDUCE = (('none', 'Original - alle Dreiecke', 0.0), ('fine', 'Fein', 0.05), ('mid', 'Mittel', 0.1), ('coarse', 'Grob', 0.2))
IMPORT_VIEL = (30000, 3000000)  # ab so vielen Dreiecken fragt der Import nach, weil die Darstellung langsam wird: ohne und mit Grafikkarte
SETTINGS_FILE = os.environ.get('HC_SETTINGS') or os.path.join(APP_DIR, 'einstellungen.json')      # HC_SETTINGS: nur fuer Tests


GLIDE_MS = 12                # Takt des weichen Scrollens auf einem schnellen Rechner
GLIDE_K = 0.26               # Anteil des Restwegs je Takt
GLIDE_JUMP_MS = 60.0         # kostet ein Schritt samt Neumalen mehr, springt die Ansicht gleich ans Ziel


def glide_step(st, cur, tgt, h):
    """Naechste Lage beim weichen Scrollen (0.155.1). Dauert ein Schritt samt Neumalen laenger als der Takt (langsamer Rechner,
    Design Honigglas), gibt es weniger, dafuer groessere Schritte - gleich schnell am Ziel, jeder Schritt fertig gemalt. Ist schon
    ein Schritt sehr teuer oder der Rest kleiner als 1,6 Pixel: gleich ans Ziel. -> neue Lage (gleich tgt am Ende)"""
    cost = float(st.get('cost', 0.0))
    if abs(tgt - cur) * h < 1.6 or cost > GLIDE_JUMP_MS:
        return tgt
    n = max(1.0, (cost + glide_wait(st)) / GLIDE_MS)              # so viele schnelle Takte passen in einen langsamen
    k = 1.0 - (1.0 - GLIDE_K) ** n
    return cur + (tgt - cur) * k


def glide_wait(st):
    """Pause bis zum naechsten Schritt (ms): Rest des Takts nach dem Neumalen; dauert das laenger, eine kurze Pause (andere
    Ereignisse kommen dran)"""
    cost = float(st.get('cost', 0.0))
    return int(max(2.0, GLIDE_MS - cost)) if cost < GLIDE_MS - 2.0 else 4


UI_PCTS = (75, 90, 100, 110, 125, 150)     # Optionen > UI-Größe (0.160.0)


def ui_pct(v):
    """gespeicherte UI-Groesse -> eine der Stufen (Unsinn -> 100)"""
    try:
        v = int(round(float(v)))
    except (TypeError, ValueError):
        return 100
    return v if v in UI_PCTS else 100


def ui_factor(w):
    """Faktor fuer feste Pixelmasse, die bei 144 dpi und UI-Groesse 100 % abgestimmt wurden (Hauptrechner): waechst mit hoeherer
    Bildschirm-DPI (z. B. 4K mit 200 %) und groesserer UI-Groesse, nie kleiner als 1 (0.161.1 - seit die EXE DPI-bewusst ist,
    vergroessert Windows sie nicht mehr als Bild; feste Masse blieben auf dem zweiten Rechner sonst zu klein)"""
    try:
        return max(1.0, float(w.tk.call('tk', 'scaling')) / 2.0)
    except Exception:   # noqa
        return 1.0


def px(w, n):
    """Festes Pixelmass n (Umbruchbreite, Reglerlaenge ...) mit DPI und UI-Groesse mitgewachsen (0.171.0, ui_factor)"""
    return int(round(n * ui_factor(w)))


def fit_window(win, w, h):
    """Fenster w x h (abgestimmt bei 144 dpi und UI-Groesse 100 %): waechst mit DPI und UI-Groesse, ist mindestens so gross wie
    sein Inhalt und hoechstens so gross wie der Bildschirm (0.161.1 - feste Groessen schnitten bei 4K/200 % den Inhalt ab)"""
    try:
        f = ui_factor(win)
        win.update_idletasks()
        W = max(int(w * f), win.winfo_reqwidth())
        H = max(int(h * f), win.winfo_reqheight())
        win.geometry('%dx%d' % (min(W, win.winfo_screenwidth() - 40), min(H, win.winfo_screenheight() - 90)))
    except Exception:   # noqa
        pass


def work_area(win):
    """(x, y, b, h) der Arbeitsflaeche (ohne Taskleiste) des Bildschirms, auf dem das Fenster win liegt - in echten Bildpunkten"""
    try:
        import ctypes
        from ctypes import wintypes as W_

        class _MI(ctypes.Structure):
            _fields_ = [('cb', W_.DWORD), ('mon', W_.RECT), ('work', W_.RECT), ('flags', W_.DWORD)]
        u = ctypes.windll.user32
        u.MonitorFromWindow.restype, u.MonitorFromWindow.argtypes = ctypes.c_void_p, [W_.HWND, W_.DWORD]
        u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MI)]
        mi = _MI()
        mi.cb = ctypes.sizeof(_MI)
        if u.GetMonitorInfoW(u.MonitorFromWindow(int(win.winfo_toplevel().wm_frame(), 16), 2), ctypes.byref(mi)):
            r = mi.work
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:   # noqa
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight() - 60


def place_on_screen(win, app, dx=60, dy=30):
    """Fenster win um (dx, dy) versetzt zum Hauptfenster oeffnen, aber immer ganz auf dem Bildschirm (0.164.0): lag das
    Hauptfenster tiefer, ragten die Knoepfe unten im SVG Generator aus dem Bild"""
    win.update_idletasks()
    x0, y0, aw, ah = work_area(app)
    title = max(24, app.winfo_rooty() - app.winfo_y())           # Titelleiste (mit Rahmen) wie beim Hauptfenster
    w, h = win.winfo_reqwidth() + 16, win.winfo_reqheight() + title + 8
    x = max(x0, min(app.winfo_rootx() + dx, x0 + aw - w))
    y = max(y0, min(app.winfo_rooty() + dy, y0 + ah - h))
    win.geometry('+%d+%d' % (x, y))                               # auch '+-5+-9': Bildschirm links/oberhalb


def wide_sb(w):
    """Stil der senkrechten Rollbalken in Werkzeug-Fenstern: gut greifbar breit, waechst mit DPI und UI-Groesse (0.165.0, Nutzer: „der
    ist etwas schmal“). Farben erbt er von Vertical.TScrollbar."""
    ttk.Style(w).configure('Wide.Vertical.TScrollbar', arrowsize=int(round(21 * ui_factor(w))))
    return 'Wide.Vertical.TScrollbar'


def tool_geometry(app, key, min_w, min_h, wf=0.62, hf=0.80, max_wh=1.52):
    """Startgroesse eines Werkzeug-Fensters (0.163.0, Nutzer: „sollte es prozentual zum bildschirm wo honeycad gerade läuft
    aufgebaut werden“): gemerkte Groesse (Anteil der Arbeitsflaeche) oder wf x hf davon - Breite hoechstens max_wh x Hoehe (sehr
    breite Bildschirme), nie kleiner als der Inhalt (min_w, min_h), nie groesser als der Bildschirm. -> (b, h, x, y)"""
    x0, y0, aw, ah = work_area(app)
    rem = (getattr(app, 'settings', {}) or {}).get('win_tool_sizes', {}).get(key)
    if isinstance(rem, (list, tuple)) and len(rem) == 2:
        try:
            wf, hf, max_wh = float(rem[0]), float(rem[1]), 99.0
        except (TypeError, ValueError):
            pass
    H = int(min(ah - 8, max(min_h, ah * hf)))
    W = int(min(aw - 8, max(min_w, min(aw * wf, H * max_wh))))
    try:                                                   # neben der linken Kante des Hauptfensters, ganz auf dem Bildschirm
        x = app.winfo_rootx() + 70
        y = app.winfo_rooty() + 40
    except Exception:   # noqa
        x, y = x0 + 40, y0 + 40
    x = max(x0, min(x, x0 + aw - W - 8))
    y = max(y0, min(y, y0 + ah - H - 40))
    return W, H, x, y


def remember_tool_size(app, key, win):
    """Groesse, die der Nutzer einem Werkzeug-Fenster gibt, als Anteil der Arbeitsflaeche merken (gilt beim naechsten Oeffnen)"""
    try:
        _x0, _y0, aw, ah = work_area(win)
        v = [round(win.winfo_width() / float(aw), 4), round(win.winfo_height() / float(ah), 4)]
        d = app.settings.setdefault('win_tool_sizes', {})
        if d.get(key) != v:
            d[key] = v
            save_settings(app.settings)
    except Exception:   # noqa
        pass


def load_settings():
    try:
        with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:  # noqa
        return {}


def save_settings(data):
    try:
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
    except Exception:  # noqa
        pass

# Drehraster abhaengig vom Mausabstand zum Drehpunkt (Verhaeltnis zum Pfeilradius)
ROT_ARC = 0.2        # halbe Laenge der Drehpfeile (Bogenmass); kleiner = kuerzere Pfeile
SHADOW_BLUR_MM = 1.1        # Weichheit des Schattenrands (mm)
SHADOW_MAX_TRIS = 1500000   # bis dahin echte Draufsicht als Schatten, darueber die konvexe Huelle
SHADOW_MAX_PX = 2 ** 26      # groesste Maske eines Teils (Bildpunkte): 2.7 x 2.7 m bei der ueblichen Platte. Groesseres wirft keinen Schatten
SHADOW_GPU_MIN = 300        # ab so vielen Flaechen zeichnet die Grafikkarte die Draufsicht fuer den Schatten (siehe _sil_mask)
SHADOW_FAST_TRIS = 120000   # beim Ziehen an einem Groessen- / Dreh-Griff: bis dahin echte Draufsicht je Bild, darueber die Huelle
SHADOW_ALPHA = 0.46         # Staerke des Schattens (hell)
SHADOW_ALPHA_DARK = 0.55
AX_HYST = 1.6
WHEEL_SEGMENTS = 16          # inneres Rad: feste Grad-Stufen (360 / 16 = 22.5 Grad)
WHEEL_BAND = 1.22           # Aussenkante des inneren Rads (x Radius); darueber hinaus = aeusseres Rad (fein)
WHEEL_FINE = 2.0            # ab diesem Abstand (x Radius) noch feiner (0.1 Grad)
DRAG_MODES = ('move', 'handle', 'bend', 'tbend', 'tfit', 'dock', 'dupl')     # waehrend dieser Zieh-Arten: schnelle Darstellung
PANEL_DRAG_DT = 0.06        # (s) beim Drehen am Drehrad das Eigenschaften-Feld hoechstens so oft auffrischen (es kostet je Mal
#                             etwa 3 ms und zwingt Tk, wartende Arbeit sofort zu erledigen); beim Loslassen immer
ROT_STEPS = [(1.15, 22.5), (1.5, 10.0), (2.0, 5.0), (2.7, 1.0), (3.6, 0.5), (1e9, 0.1)]

SNAPS = ['0.1', '0.25', '0.5', '1', '2', '5', '10', T('Aus')]
PLANES = ['50', '100', '150', '200', '300', '400', '600', '1000']

HELP = (
    "BEDIENUNG\n\n"
    "Formen: rechts anklicken oder auf die Arbeitsfläche ziehen\n\n"
    "Linke Maus\n"
    "  Klick: auswählen, ziehen: verschieben\n"
    "  Shift+Klick: Mehrfachauswahl\n"
    "  Leere Fläche ziehen: Rahmenauswahl\n"
    "  Doppelklick: auf Objekt zoomen\n\n"
    "Rechte Maus ziehen: Ansicht drehen\n"
    "Mittlere Maus (oder Shift+Rechts): schieben\n"
    "Mausrad: Zoom\n\n"
    "Griffe am gewählten Objekt\n"
    "  Maßzahlen anklicken: Wert eintippen\n"
    "  Farbige Pfeile: um X/Y/Z drehen\n"
    "     (nah am Pfeil grob, weiter weg feiner,\n"
    "      Pfeil anklicken = Grad eintippen)\n"
    "  □ weiße Quadrate: Größe\n"
    "     (Shift = proportional, Alt = von der Mitte)\n"
    "  ▼ schwarzer Pfeil: nach oben/unten heben\n"
    "  ● gelber Punkt: um Z drehen (Shift = frei)\n\n"
    "Ausrichten: Objekte wählen, 'Ausrichten',\n"
    "  Basisobjekt anklicken, Punkt wählen\n"
    "Kantenabrundung: Feld links (mm)\n\n"
    "Loch: macht Form zum Ausschnitt. Mit\n"
    "'Gruppieren' wird das Loch abgezogen.\n\n"
    "Tasten\n"
    "  Entf  löschen        Strg+D  duplizieren\n"
    "  Strg+G  gruppieren   Strg+Shift+G  trennen\n"
    "  D  auf Plane         F  alles einpassen\n"
    "  R  Selektives Glätten an/aus\n"
    "  L  Lineal an/aus (Zahl anklicken = tippen)\n"
    "  M  Spiegeln an/aus (Pfeil anklicken)\n"
    "  B  Röhre biegen an/aus\n"
    "  T  Röhre verdrehen an/aus\n"
    "  Pfeile  schieben (Shift = x10)\n"
    "  Bild ↑/↓  hoch/runter\n"
    "  Strg+Z / Strg+Y  Undo / Redo\n"
    "  Strg+H  verstecken   Strg+L  sperren\n"
    "  Strg+D, verschieben, Strg+D: Bewegung\n"
    "    wiederholen (Reihen/Kreise bauen)\n"
)


# Kurzhilfe im leeren Eigenschaften-Feld: (Abschnitt, [(Taste/Griff, Erklaerung), ...]) - als Karten mit "Tasten-Chips" gezeichnet
HELP_ITEMS = {
    'de': dict(title='KURZHILFE', intro='Form rechts anklicken oder auf die Plane ziehen.', sections=(
        ('Maus', (('Linksklick', 'auswählen · ziehen = verschieben'), ('Shift + Klick', 'mehrere auswählen'),
                  ('Leere Fläche', 'ziehen = Rahmenauswahl'), ('Doppelklick', 'auf das Objekt zoomen'),
                  ('Rechte Taste', 'ziehen = Ansicht drehen'), ('Mitte · Rad', 'Ansicht schieben · Zoom'))),
        ('Griffe am Objekt', (('Maßzahl', 'anklicken, Wert eintippen'), ('Farbige Pfeile', 'um X / Y / Z drehen'),
                              ('□', 'Größe · Shift proportional'), ('▼   ●', 'heben · um Z drehen'))),
        ('Tasten', (('Entf', 'löschen'), ('Strg + D', 'duplizieren'), ('Strg + G', 'gruppieren · +Shift trennen'),
                    ('D   F', 'auf Plane · alles einpassen'), ('R', 'Selektives Glätten'), ('L   M', 'Lineal · Spiegeln'),
                    ('S', 'Andocken · Punkt = Magnet'), ('O', 'Duplikation · Shift = erweitern'),
                    ('B   T', 'Röhre biegen · verdrehen'), ('Pfeile', 'schieben · Shift = ×10'),
                    ('Strg + Z / Y', 'rückgängig / wiederholen'), ('Strg + H / L', 'verstecken / sperren'))),
    ), tips=('Loch + Gruppieren = Ausschnitt.', 'Strg+D, verschieben, Strg+D = Bewegung wiederholen.')),
    'en': dict(title='QUICK HELP', intro='Click a shape on the right or drag it onto the plane.', sections=(
        ('Mouse', (('Left click', 'select · drag = move'), ('Shift + click', 'select several'),
                   ('Empty area', 'drag = box select'), ('Double click', 'zoom to the object'),
                   ('Right button', 'drag = rotate view'), ('Middle · wheel', 'pan view · zoom'))),
        ('Handles', (('Dimension', 'click and type a value'), ('Coloured arrows', 'rotate about X / Y / Z'),
                     ('□', 'size · Shift proportional'), ('▼   ●', 'lift · rotate about Z'))),
        ('Keys', (('Del', 'delete'), ('Ctrl + D', 'duplicate'), ('Ctrl + G', 'group · +Shift ungroup'),
                  ('D   F', 'drop to plane · fit all'), ('R', 'selective smoothing'), ('L   M', 'ruler · mirror'),
                  ('S', 'snap to object · dot = magnet'), ('O', 'duplicate · Shift = extend'),
                  ('B   T', 'bend · twist tube'), ('Arrows', 'nudge · Shift = ×10'),
                  ('Ctrl + Z / Y', 'undo / redo'), ('Ctrl + H / L', 'hide / lock'))),
    ), tips=('Hole + Group = cut-out.', 'Ctrl+D, move, Ctrl+D = repeat the move.')),
}

AXIS_COL = ('#e0584f', '#2fb35a', '#3b82f0')       # X rot, Y gruen, Z blau
TOL_COL = '#9b5de5'                                # Toleranz-Zeile lila hinterlegt (seit 0.136.1, Wunsch des Nutzers)
TOL_AXIS = 4                                       # axis_tint(TOL_AXIS) = Hintergrund der Toleranz-Zeile


def blend(c1, c2, t):
    """Mischt zwei Farben (#rrggbb): t = Anteil von c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#%02x%02x%02x' % tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def axis_tint(axis, base=None, t=None):
    """Dezenter Hintergrund in Achsenfarbe (passend zum Design hell/dunkel)."""
    base = base or PANEL
    col = AXIS_COL[axis] if axis < 3 else (TOL_COL if axis == TOL_AXIS else HONEY)   # 3 = Skalierung (Honig), 4 = Toleranz (lila)
    return blend(base, col, t if t is not None else (0.26 if THEME_NAME == 'dark' else 0.17))


def fmt(v):
    """Zahl fuer die Anzeige: hoechstens drei Stellen, in jeder Sprache mit Punkt (Nutzer 2026-12-26; vorher auf Deutsch mit Komma).
    Damit „1.405“ nie wie 1405 aussieht, trennt fmt_n Tausender mit einem Leerzeichen. Eingaben gehen mit Punkt und Komma."""
    s = ('%.3f' % v).rstrip('0').rstrip('.')
    s = '0' if s in ('-0', '') else s
    return s


fmt_de = fmt


def fmt_n(n):
    """Ganze Zahl mit Tausendertrennung: 1 954 004 (festes Leerzeichen; der Punkt ist das Dezimalzeichen)"""
    s = '{:,}'.format(int(n))
    return s.replace(',', '\u00a0')


# Abschnitte des Eigenschaften-Felds: (Titel, Farbe, Zeichen) - dezente Toenung von Kopf und Rand
SECTIONS_OPEN = ('obj', 'props', 'more')       # beim Programmstart aufgeklappt, alle anderen zu (Uebersicht)
SECTIONS = {
    'obj': ('Objekt', '#f5a623', '\u25c6'),
    'props': ('Eigenschaften', '#e8862a', '\u2261'),
    'pos': ('Position', '#4a90e2', '\u2725'),
    'rot': ('Drehung', '#2fbf8f', '\u27f3'),
    'taper': ('Verj\u00fcngung', '#a58bf0', '\u25b3'),
    'twist': ('Verdrehung & Neigung', '#e0607a', '\u223f'),
    'slope': ('Gef\u00e4lle in der L\u00e4nge', '#8fbf3f', '\u2198'),
    'narrow': ('Zulaufen in der L\u00e4nge', '#d4a72c', '\u25b7'),
    'surf': ('Oberfl\u00e4che', '#c79a55', '\u25a6'),
    'round': ('Kantenabrundung', '#3fb8c9', '\u25e0'),
    'more': ('Aktionen & Teile', '#8a93a6', '\u22ef'),
}


class Section(tk.Frame):
    """Klappbarer Abschnitt im Eigenschaften-Feld: getoenter Kopf (Zeichen, Titel, Pfeil) mit farbigem Rand, darunter der
    Inhalt (self.body). Zustand auf/zu wird in den Einstellungen gemerkt (settings['sections'])."""

    def __init__(self, parent, app, key, open_=True):
        super().__init__(parent, bg=PANEL, highlightthickness=1, bd=0)
        self.app, self.key = app, key
        title, self.color, icon = SECTIONS[key]
        self.head = tk.Frame(self, cursor='hand2', padx=8, pady=5)
        self.head.pack(fill='x')
        self.ico = tk.Label(self.head, text=icon, font=('Segoe UI Symbol', 10), cursor='hand2')
        self.ico.pack(side='left')
        self.lab = tk.Label(self.head, text=T(title), font=FONT_B, anchor='w', cursor='hand2')
        self.lab.pack(side='left', padx=(6, 0), fill='x', expand=True)
        self.chev = tk.Label(self.head, text='', font=('Segoe UI Symbol', 9), cursor='hand2')
        self.chev.pack(side='right')
        # Aero (0.140.0): Kopf als Glanzband, Zeichen/Titel/Pfeil durchsichtig darauf; Klick/Maus auch auf dem Band selbst
        aero.bar(self.head, 'head', tint=self.color)
        for w_ in (self.ico, self.lab, self.chev):
            aero.label_through(w_)
        aero.bind_bg(self.head, '<Button-1>', lambda e: self.toggle())
        aero.bind_bg(self.head, '<Enter>', lambda e: self._hover(True))
        aero.bind_bg(self.head, '<Leave>', lambda e: self._hover(False))
        self.body = tk.Frame(self, bg=PANEL, padx=8, pady=6)
        self.is_open = key in SECTIONS_OPEN        # jeder Start beginnt gleich; auf/zu gilt fuer die laufende Sitzung
        self.shown = True
        self._before = None
        self._hot = False
        for w in (self.head, self.ico, self.lab, self.chev):
            w.bind('<Button-1>', lambda e: self.toggle())
            w.bind('<Enter>', lambda e: self._hover(True))
            w.bind('<Leave>', lambda e: self._hover(False))
        self.retint()
        self._apply()

    def _cols(self):
        dark = THEME_NAME == 'dark'
        if aero.ACTIVE:                          # Aero: Glanzband in der Abschnittsfarbe (_aero_head), Rand farbig wie in Hell
            return PANEL3, blend(PANEL, self.color, 0.5), blend(FG, self.color, 0.3)
        head = blend(PANEL, self.color, (0.30 if self._hot else 0.22) if dark else (0.24 if self._hot else 0.16))
        return head, blend(PANEL, self.color, 0.55 if dark else 0.5), blend(FG, self.color, 0.6 if dark else 0.45)

    def retint(self):
        head, border, fg = self._cols()
        try:
            self.configure(highlightbackground=border, highlightcolor=border)
            for w in (self.head, self.ico, self.lab, self.chev):
                w.configure(bg=head)
            for w in (self.ico, self.lab, self.chev):
                w.configure(fg=fg)
            if aero.ACTIVE:                      # Zeichen in der Abschnittsfarbe, kraeftig genug fuer das Glanzband (>= 3,6:1)
                self.ico.configure(fg=blend(FG, self.color, 0.45))
        except tk.TclError:
            pass
        self._aero_head()

    def _aero_head(self):
        """Aero: Titel nicht gestreckt (sonst stuende er mittig auf seinem Glanzbild), Band hell unter der Maus."""
        on = aero.ACTIVE
        if getattr(self, '_aero_l', None) != on:
            self._aero_l = on
            try:
                self.lab.pack_configure(fill='none' if on else 'x', expand=not on)
            except tk.TclError:
                pass
        if on:
            aero.bar(self.head, 'head_hot' if self._hot else 'head', tint=self.color)
            aero.schedule(self.head)

    def _hover(self, on):
        self._hot = on
        self.retint()

    def _apply(self):
        self.chev.configure(text='\u25b4' if self.is_open else '\u25be')
        if self.is_open:
            self.body.pack(fill='x')
        else:
            self.body.pack_forget()

    def toggle(self, open_=None):
        self.is_open = (not self.is_open) if open_ is None else bool(open_)
        self._apply()
        try:
            self.app.update_idletasks()
            self.app._prop_resized()
        except Exception:   # noqa
            pass
        st = dict(self.app.settings.get('sections', {}))
        st[self.key] = self.is_open
        self.app.settings['sections'] = st
        try:
            save_settings(self.app.settings)
        except Exception:   # noqa
            pass

    def show(self, on):
        """Abschnitt ein-/ausblenden (z. B. Kantenabrundung bei Schrauben)."""
        if bool(on) == self.shown:
            return
        self.shown = bool(on)
        if on:
            kw = dict(fill='x', pady=(0, 6))
            nxt = self._before
            while nxt is not None and not nxt.winfo_manager():      # naechster SICHTBARER Abschnitt (mehrere koennen aus sein)
                nxt = nxt._before
            if nxt is not None:
                kw['before'] = nxt
            self.pack(**kw)
        else:
            self.pack_forget()
        self.app._prop_dirty = True                       # Hoehe des Felds neu bestimmen (am Ende von _sync_panel)


class Btn(tk.Label):
    """Knopf (tk.Label). Im Design Frutiger Aero (0.140.0) zeigt er ein Glanzbild in genau der Groesse des flachen Knopfs
    (aero.pill) - die Rolle folgt aus der Grundfarbe: HONEY (Hauptaktion, aktiv) = gelbes Gel, TINT = Honig-Glas, auf einer
    Glanzleiste mit deren Farbe = durchsichtig bis die Maus kommt, sonst Glasknopf, jede andere Farbe = Gel in dieser Farbe.
    Optionen (bg, Text ...) und Verhalten bleiben wie bisher; das Bild wird bei jeder Aenderung nachgezogen."""
    _AERO_KEYS = frozenset(('text', 'font', 'bg', 'background', 'padx', 'pady', 'width', 'height', 'bd', 'borderwidth',
                            'highlightthickness', 'textvariable', 'justify', 'wraplength', 'anchor'))
    _AERO_ORIG = {'padx': 'padx', 'pady': 'pady', 'width': 'width', 'height': 'height', 'bd': 'borderwidth',
                  'borderwidth': 'borderwidth', 'highlightthickness': 'highlightthickness'}
    _AERO_REMEASURE = ('wraplength', 'justify')         # aendern die flache Groesse, stehen aber nicht im Schluessel von aero.flat_size

    def __init__(self, parent, text, cmd, hint='', app=None, bg=None, fg=None, **kw):
        bg = bg or PANEL2
        fg = fg or FG
        self._aero_busy = True
        super().__init__(parent, text=text, bg=bg, fg=fg, padx=kw.pop('padx', 9),
                         pady=kw.pop('pady', 5), cursor='hand2', font=kw.pop('font', FONT), **kw)
        self._bg = bg
        self._bg0 = bg
        self._cmd = cmd
        self._hint = hint
        self._app = app
        self._hot = False
        self._aero_busy = False
        self.bind('<Enter>', self._enter)
        self.bind('<Leave>', self._leave)
        self.bind('<Button-1>', self._click)
        self.bind('<Configure>', self._aero_cfg, add='+')
        if aero.ACTIVE:
            self._aero_update()

    def configure(self, cnf=None, **kw):
        if not (cnf or kw) or self._aero_busy:
            return super().configure(cnf, **kw)
        allv = dict(cnf) if isinstance(cnf, dict) else {}
        allv.update(kw)
        keys = set(allv) & self._AERO_KEYS
        o = getattr(self, '_aero_orig', None)
        same, old = False, ()
        if o is not None:
            # Aero, Glanzbild gezeigt: aendert sich gar nichts (set_active mit gleichem Zustand), auch Tk nicht bemuehen - das
            # ersparte Neuzeichnen des Bildes kostet sonst mehr als ein flacher Knopf in Hell
            try:
                if all((o[self._AERO_ORIG[k]] if k in self._AERO_ORIG else str(self.cget(k))) == str(v) for k, v in allv.items()):
                    return None
            except (tk.TclError, KeyError, TypeError):
                pass
        if keys and o is not None:
            # Aero: nur nachziehen, was sich wirklich aendert - set_active und configure(bg=...) laufen bei jeder Mausbewegung
            # (_sync_panel beim Ziehen, ~24 Knoepfe) und vermassen sonst jedes Mal jeden Knopf neu (Pruefung 0.140.0: Ziehen 17 %
            # langsamer als in Hell). Groessen stehen im Schluessel von aero.flat_size und werden dort ohnehin verglichen.
            try:
                same = all((o[self._AERO_ORIG[k]] if k in self._AERO_ORIG else str(self.cget(k))) == str(allv[k]) for k in keys)
                old = [(k, str(self.cget(k))) for k in self._AERO_REMEASURE if k in keys]
            except (tk.TclError, KeyError):
                same, old = False, ()
        r = super().configure(cnf, **kw)
        if not keys:
            return r
        if o is not None:                              # Groessen, die der Aufrufer setzt, gelten fuer den flachen Knopf
            sized = False
            for k in keys:
                ok_ = self._AERO_ORIG.get(k)
                if ok_:
                    o[ok_] = str(allv[k])
                    sized = True
            if sized:
                self._aero_shown = None                # die Option steht jetzt am Widget selbst: Bild samt Groesse neu setzen
            elif same:
                return r                               # nichts geaendert (z. B. set_active mit gleicher Farbe): Bild bleibt
            if any(str(self.cget(k)) != v for k, v in old):
                self._aero_fsk = None                  # Umbruch/Ausrichtung geaendert: flache Groesse neu messen
        if not _SKIN_HOLD and (aero.ACTIVE or o is not None):
            self._aero_update()
        return r

    config = configure

    def _aero_style(self):
        bg = str(self._bg).lower()
        if bg == HONEY.lower():
            return 'honey'
        if bg == TINT.lower():
            return 'tint'
        if bg == aero._flat_parent(self).lower() and aero.rows_behind(self) is not None:
            return 'flat'
        if bg in (PANEL.lower(), PANEL2.lower(), PANEL3.lower(), BG.lower()) or aero.hx(bg) is None:
            return 'normal'
        return ('color', bg)

    def _aero_skin_ok(self):
        """Glanzbild moeglich? Nur fuer mittig beschriftete Knoepfe - andere (z. B. Abschnittskoepfe mit anchor='w' im Add-on
        Wandloecher) bleiben auch im Aero-Design flach und werden wie in Hell/Dunkel unter der Maus PANEL3."""
        return aero.ACTIVE and render.HAVE_PIL and render.ImageTk and str(self.cget('anchor')) == 'center'

    def _aero_update(self):
        """Glanzbild setzen (Aero) bzw. entfernen (Hell/Dunkel)."""
        if self._aero_busy:
            return
        self._aero_busy = True
        try:
            if self._aero_skin_ok():
                aero.pill(self, self._aero_style(), self._hot)
            elif getattr(self, '_aero_orig', None) is not None:
                aero.unshow(self)
                tk.Label.configure(self, bg=PANEL3 if self._hot else self._bg)
        except tk.TclError:
            pass
        finally:
            self._aero_busy = False

    def _aero_cfg(self, _e):
        if aero.ACTIVE and not self._aero_busy and not _SKIN_HOLD:
            self._aero_update()

    def _enter(self, _):
        self._hot = True
        if self._aero_skin_ok():
            self._aero_update()
        else:
            self.configure(bg=PANEL3)
        if self._app and self._hint:
            self._app.hint(self._hint)

    def _leave(self, _):
        self._hot = False
        if self._aero_skin_ok():
            self._aero_update()
        else:
            self.configure(bg=self._bg)
        if self._app:
            self._app.hint('')

    def _click(self, _):
        if self._cmd:
            self._cmd()

    def set_active(self, on):
        self._bg, fg = (HONEY, '#1b1d23') if on else (self._bg0, FG)
        if str(self.cget('bg')) != self._bg or str(self.cget('fg')) != fg:     # Tk zeichnet sonst auch ohne Aenderung neu
            self.configure(bg=self._bg, fg=fg)


class CanvasIcon:
    """Icon direkt auf der 3D-Ansicht (Canvas-Bild, transparenter Hintergrund wie die PNG-Datei, keine Leiste).
    Verhaelt sich nach aussen wie ein Btn: cget('text') = Name, set_active(), _bg (HONEY wenn aktiv)."""

    def __init__(self, app, image, image_hover, name, cmd, hint):
        self.app = app
        self.img = image
        self.img_hover = image_hover
        self.name = name
        self.cmd = cmd
        self.hint = hint
        self._bg0 = None
        self._bg = None
        self.box = None                     # (x0, y0, x1, y1) auf dem Canvas, beim Zeichnen gesetzt
        self.pad = 0                        # Aero: Schattenrand des Bildes (das Icon selbst liegt bei pad, pad)

    def cget(self, key):
        return self.name if key == 'text' else None

    def set_active(self, on):
        self._bg = HONEY if on else self._bg0
        try:
            self.app._draw_toolicons()
        except Exception:  # noqa
            pass


class App(HistoryMixin, HollowMixin, MoldMixin, NegMoldMixin, FlatBoxMixin, StampMixin, CutterMixin, ValveMixin, SignMixin, ChainMixin, MechMixin, VaseMixin, ViewCubeMixin, MascotMixin, ProjectMixin, DrawingMixin, DeformModeMixin, TextModeMixin, McpUiMixin, MirrorMixin, DockMixin, DuplMixin, SmoothCamMixin, MausWacheMixin, SelBoxMixin, AlongMixin, RulerMixin, BendMixin, tk.Tk):
    def __init__(self, splash=False, projects=False):
        super().__init__()
        tkdel.halten(self)
        sys.setrecursionlimit(20000)
        self._splash = None
        if splash:
            # Startbild mit Ladebalken; Hauptfenster erst zeigen, wenn alles geladen ist
            self.withdraw()
            try:
                from .splash import Splash
                self._splash = Splash(self, asset_source, VERSION)
            except Exception:  # noqa
                self._splash = None
        self._sp('Einstellungen laden ...', 0.05)
        self.settings = load_settings()
        # 0.160.0 Optionen > UI-Größe (Nutzer: „UI-Größe anpassen … genau dafür verwenden um sämtliche menüs und umrandungen auch das
        # startmenü, anzupassen“): Schriften in Punkt und alles, was mit tk scaling rechnet, waechst mit - gilt ab dem Start
        self._ui_pct = ui_pct(self.settings.get('ui_scale_pct', 100))
        self._tk_scaling0 = 1.3333
        try:
            cur = base = float(self.tk.call('tk', 'scaling'))
            g = globals()
            # Tk merkt sich eine geaenderte Skalierung prozessweit: steht noch genau unser letzter Wert da, ist der Grundwert der
            # gemerkte - einen von aussen gesetzten Wert (Tests mit 96 dpi) aber nie ueberschreiben (0.162.0)
            if g['_TK_SET'] is not None and g['_TK_BASE'] and abs(cur - g['_TK_SET']) < 1e-3 * g['_TK_SET']:
                base = g['_TK_BASE']
            g['_TK_BASE'] = base
            self._tk_scaling0 = base
            want = base * self._ui_pct / 100.0
            if abs(want - cur) > 1e-6:
                self.tk.call('tk', 'scaling', want)
            g['_TK_SET'] = want
        except tk.TclError:
            pass
        globals()['OV'] = ui_factor(self)         # Griffe/Pfeile/Masslinien wachsen mit (bei 144 dpi und 100 % genau 1)
        # 0.141.0: Hintergrund 06 ist die neue Vorgabe (Nutzer: „Zum testen habe ich mal "background_06.png" erstellt in 21:9, bitte
        # dies als standart testen und verwenden.“) - einmalig auch bei gespeicherter alter Vorgabe 05; danach gilt die eigene Wahl
        if not self.settings.get('aero_bg_06'):
            if str(self.settings.get('aero_bg', '5')) == '5':
                self.settings['aero_bg'] = '6'
            self.settings['aero_bg_06'] = True
        set_theme_globals(self.settings.get('theme') if self.settings.get('theme') in THEMES
                          else 'light')
        self.title('HoneyCAD v%s' % VERSION)
        try:
            self._icon_img = asset_photo('icon.png')
            self.iconphoto(True, self._icon_img)
        except Exception:  # noqa
            pass
        self.geometry('1480x880')
        self.minsize(1100, 680)
        self.configure(bg=BG)

        self.objs = []
        self.sel = []
        self.byid = {}
        self.cam = Camera()
        self.renderer = Renderer()
        self.gpu = None
        self.wire = False
        self._gpu_problem = None
        self._sp('Grafik (GPU) starten ...', 0.12)
        if os.environ.get('HC_NOGPU') != '1':
            try:
                from . import glrender
                if glrender.HAVE_GL:
                    self.gpu = glrender.GPURenderer()
                    self.gpu.smooth = bool(self.settings.get('smooth_shade', False))
                else:
                    self._gpu_problem = 'Das Paket "moderngl" (GPU-Anzeige) konnte nicht geladen werden.'
            except Exception as ex:  # noqa
                print('GPU nicht verfügbar:', ex, file=sys.stderr)
                self._gpu_problem = 'Es konnte kein OpenGL-3.3-Kontext erstellt werden (%s).' % str(ex)[:150]
        if not csg.HAVE_MANIFOLD:
            self._gpu_problem = (self._gpu_problem + '\n' if self._gpu_problem else '') + \
                'Das Paket "manifold3d" (schnelle Gruppierung/Löcher) konnte nicht geladen werden.'
        self.snap = 1.0
        self.plane = 200
        self.place = None
        self.align = None
        self._ruler_init()
        self._sc_init()
        self._mw_init()
        self._sb_init()
        self._mirror_init()
        self._dock_init()
        self._dupl_init()
        self._mcp_init()
        self._text_init()
        self._deform_init()
        self._hollow_init()
        self._mold_init()
        self._negmold_init()
        self._flatbox_init()
        self._stamp_init()
        self._cut_init()
        self._valve_init()
        self._sign_init()
        self._chain_init()
        self._mech_init()
        self._vase_init()
        self._vc_init()
        self._bee_init()
        self._interacting = False
        self._union_offen, self._union_job, self._union_bild, self._union_frist = [], None, 0.0, 0.05      # siehe _union_weiter
        self._int_job = None
        self._band = None
        self._ang_entry = None
        self._ring_pos = {}
        self._fil_job = None
        self._fil_gesture = True
        self._syncing = False
        # Feinheit: Grob 4 (Standard) / Fein 10 / Sehr fein 16. Seit 0.120.0 beginnt JEDE neue Rundung mit Grob (Nutzer 2026-12-02:
        # "Standart sollte immer Grob sein ... sollte dann etwas schneller gehen") - die gewaehlte Feinheit gilt nur fuer die
        # aktuelle Auswahl und wird nicht mehr ueber den Programmstart hinaus gemerkt (bis 0.119: einstellungen.json 'fillet_steps')
        self.fil_steps_pref = 4
        self._dim_entry = None
        self._dim_pos = {}
        self._dim_seg = {}                                # Kante zu jeder Masszahl im Bild (auch wenn die Zahl daneben liegt)
        self._presenter = None            # schnelle Bilduebergabe an Tk (direct.py, sonst present.py), wird beim ersten Bild angelegt
        self._presenter_ok = True
        self._photo = None
        self._thumbs = {}                                        # Kachel -> Bild (Tk haelt es nicht selbst)
        self._thumb_items = []
        self._lib_entry = None
        gs = self.settings.get('grid_step', 1.0)          # Vorgabe 1 mm (Nutzer 2026-12-22: „standart auf 1mm setzen“; vorher automatisch 10 mm)
        self.grid_step = float(gs) if isinstance(gs, (int, float)) and gs > 0 else 0.0
        self.hole_transparent = bool(self.settings.get('hole_transparent', True))
        self.aa = bool(self.settings.get('aa', True) and render.HAVE_PIL and render.ImageTk)
        self.plane = self._norm_plane(self.settings.get('plane', 200))
        self.cam.home(self.plane)         # Startansicht passt zur Platte (0.161.1)
        self.undo_stack = []
        self._hist_init()                 # Verlauf (siehe historymode)
        self._move_dim = None             # zuletzt mit den Verschiebe-Pfeilen verschobene Strecke (siehe _draw_selection)
        self.redo_stack = []
        self.clip = []
        self.path = None
        self.dirty = False
        self._dirty_n = 0
        self.drag = None
        self._redraw_job = None
        self._param_kind = None
        self.var = {}
        self.ent = {}

        self._sp('Oberfläche und Vorschaubilder aufbauen ...', 0.25)
        self._style()
        self._build()
        self._menu_checks()
        self._setup_events()
        self.protocol('WM_DELETE_WINDOW', self.on_quit)
        from . import stallrec                    # Ruckel-Rekorder (seit 0.147.0): langsame Bilder/Haenger -> ruckel_protokoll.txt
        stallrec.install(self)
        from . import addons                      # Add-ons: die aktiven laden (Fehler je Add-on abgefangen, hc/addons.py)
        self._addons = addons.Manager(self, ADDON_DIR)
        self._addon_win = None
        self._proj_init(projects)                 # Namens-Feld, automatisches Speichern
        try:
            self._addons.startup()                # erst jetzt (seit 0.139.1): die Ansicht ist fertig (Projektname, Speichern)
        except Exception as ex:  # noqa - Add-ons duerfen den Start nie verhindern
            print('Add-ons:', ex, file=sys.stderr)
        if projects:
            # Programmstart: das Startmenue liegt schon ueber dem Editor, BEVOR das Fenster erscheint - sonst blitzt der Editor
            # kurz auf (war so in 0.78.0 bis 0.80.0: das Menue kam erst 80 ms nach dem Fenster)
            try:
                self.start_menu_show()
            except Exception as ex:  # noqa - ohne Startmenue geht es auch
                print('Startmenue:', ex, file=sys.stderr)
            from . import updatehinweis
            updatehinweis.start(self)             # im Hintergrund, der Start wartet nicht darauf
        if self._splash is not None:
            # Hauptfenster unsichtbar (ganz durchsichtig) hinter dem Startbild fertig aufbauen: richtige Groesse (maximiert),
            # Startmenue mit Hintergrund und Honig gezeichnet, erste Ansicht gerechnet. Erst dann verschwindet das Startbild -
            # das Fenster steht sofort fertig da.
            self._sp('Startmenü vorbereiten ...' if projects else 'Fenster vorbereiten ...', 0.97)
            hidden = False
            try:
                self.attributes('-alpha', 0.0)
                hidden = True
            except tk.TclError:
                pass
            self._win_restore()                   # Fenster wie beim letzten Mal (maximiert)
            self.deiconify()
            if hidden:
                try:
                    t_end = time.time() + 0.25    # auch die kurz verzoegerten Schritte (erste Ansicht, Felder) abwarten
                    self.update()
                    while time.time() < t_end and not self.canvas.find_all():
                        time.sleep(0.005)
                        self.update()
                    self.update()
                except tk.TclError:
                    pass
            self._splash.close()
            self._splash = None
            if hidden:
                try:
                    self.attributes('-alpha', 1.0)
                except tk.TclError:
                    pass
            self.lift()
            self.after(400, self._preload)
        else:
            self._win_restore()
        self.after(50, self.redraw)
        self.after(60, self._sync_panel)
        self.after(1500, self._wache_takt)
        if self._gpu_problem:
            self.after(900, self._show_gpu_problem)
        self._update_title()

    def _sp(self, text, frac):
        if self._splash is not None:
            self._splash.step(text, frac)

    def _preload(self):
        """Nach dem Oeffnen im Hintergrund vorladen, was sonst beim ersten Benutzen kurz einfriert: Rechen-Module (Schatten, Rundung) und die
        Formen der Bibliothek, vor allem der Generatoren. Bis 0.190.1 geschah das bei jedem Start VOR dem ersten Fenster (1 s)."""
        import importlib
        import threading
        from .geom import get_mesh
        halt = self._preload_halt = threading.Event()

        def form(e):
            o = self._lib_obj(e)
            o.world_polys()
            get_mesh(o.kind, o.params)
        todo = [(importlib.import_module, m) for m in ('scipy.spatial', 'scipy.sparse', 'scipy.ndimage', 'hc.fillet', 'hc.fillet2', 'hc.bevel2',
                                                       'hc.roundfeat', 'hc.rollball', 'hc.deform', 'hc.svgimport', 'hc.textgen')]
        todo += [(form, e) for _c, es in sc.CATEGORIES for e in es if isinstance(e, tuple) and len(e) >= 3 and isinstance(e[1], str)
                 and e[1] not in ('text', 'screw', 'gear', 'spring')]

        def lauf():
            for f, a in todo:
                try:
                    f(a)
                except Exception:  # noqa - fehlendes Modul: beim Benutzen gemeldet
                    pass
                if halt.wait(0.03):                       # kleine Pause: Fenster und Biene haben Vorrang
                    return
        self._preload_thread = threading.Thread(target=lauf, name='vorladen', daemon=True)
        self._preload_thread.start()

    # ================================================================= Aufbau
    def _style(self):
        st = ttk.Style(self)
        st.theme_use('clam')
        st.configure('TCombobox', fieldbackground=PANEL2, background=PANEL3, foreground=FG,
                     arrowcolor=FG, bordercolor=LINE, lightcolor=PANEL2, darkcolor=PANEL2,
                     selectbackground=PANEL2, selectforeground=FG)
        st.map('TCombobox', fieldbackground=[('readonly', PANEL2)],
               foreground=[('readonly', FG)], selectbackground=[('readonly', PANEL2)],
               selectforeground=[('readonly', FG)])
        # Zeilenhoehe, Regler und Bildlaufleisten wachsen mit DPI und UI-Groesse (0.171.0, Nutzer: „die schrift überlappt und passt
        # sich nicht mit an“ - die Zeilen waren fest 20 Pixel hoch, die Schrift nicht)
        import tkinter.font as tkfont
        f_ = ui_factor(self)
        try:
            zeile = max(tkfont.Font(root=self, font=w_).metrics('linespace') for w_ in (st.lookup('Treeview', 'font') or 'TkDefaultFont', FONT))
        except tk.TclError:
            zeile = int(24 * f_)
        st.configure('Treeview', background=PANEL2, fieldbackground=PANEL2, foreground=FG, bordercolor=LINE,
                     lightcolor=PANEL2, darkcolor=PANEL2, rowheight=zeile + max(2, int(round(3 * f_))), borderwidth=0,
                     indent=int(round(20 * f_)))
        st.configure('Treeview.Item', indicatorsize=int(round(12 * f_)))
        st.configure('TScale', arrowsize=int(round(14 * f_)), sliderlength=int(round(30 * f_)))
        st.configure('TScrollbar', arrowsize=int(round(14 * f_)))
        for w_ in ('TCheckbutton', 'TRadiobutton'):
            st.configure(w_, indicatorsize=int(round(10 * f_)))
        st.map('Treeview', background=[('selected', '#f5a623')], foreground=[('selected', '#000000')])
        st.configure('Horizontal.TScale', background=HONEY, troughcolor=PANEL3, bordercolor=LINE,
                     lightcolor=HONEY, darkcolor=HONEY, gripcount=0)
        st.map('Horizontal.TScale', background=[('active', '#ffc457')])
        self.option_add('*TCombobox*Listbox.background', PANEL2)
        self.option_add('*TCombobox*Listbox.foreground', FG)
        self.option_add('*TCombobox*Listbox.selectBackground', aero.MENU_ACTIVE if aero.ACTIVE else HONEY)
        self.option_add('*TCombobox*Listbox.selectForeground', FG if aero.ACTIVE else '#1b1d23')
        self.option_add('*Menu.background', PANEL2)
        self.option_add('*Menu.foreground', FG)
        self.option_add('*Menu.activeBackground', aero.MENU_ACTIVE if aero.ACTIVE else HONEY)
        self.option_add('*Menu.activeForeground', FG if aero.ACTIVE else '#1b1d23')
        self.option_add('*Menu.selectColor', ACCTXT)        # Haken/Punkte in Menues orange (im dunklen Design gut sichtbar)
        try:                                                # Aero: Regler mit Glasrinne und gelber Perle, helle Bildlaufleisten
            aero.ttk_apply(self, st, aero.ACTIVE)
        except Exception as ex:  # noqa
            print('Aero-Stile:', ex, file=sys.stderr)

    def _menu_checks(self):
        """Haken und Auswahlpunkte aller Menues in HoneyCAD-Orange (auch nach dem Umschalten des Designs); die hervorgehobene
        Zeile in Honig bzw. im Aero-Design hellblau."""
        act = (aero.MENU_ACTIVE, FG) if aero.ACTIVE else (HONEY, '#1b1d23')

        def walk(w):
            if isinstance(w, tk.Menu):
                try:
                    w.configure(selectcolor=ACCTXT, activebackground=act[0], activeforeground=act[1])
                except tk.TclError:
                    pass
            for c in w.winfo_children():
                walk(c)
        walk(self)

    def _tbar_layout(self):
        """Werkzeugleiste: passen "Drehen" ... "Lineal" hinein, stehen sie wie bisher hinter "Verlauf"; sonst blaettern sie zwischen
        zwei Pfeilen direkt daneben. Logo ... Verlauf und MCP bleiben fest."""
        cv, mid, outer = getattr(self, '_tbar_cv', None), getattr(self, '_tbar', None), getattr(self, '_tbar_outer', None)
        if cv is None or mid is None or outer is None or getattr(self, 'b_mcp', None) is None:
            return
        need, h = mid.winfo_reqwidth(), mid.winfo_reqheight()
        if int(cv.cget('height')) != h:
            cv.configure(height=h)
        W = outer.winfo_width()
        if W <= 1:
            return
        avail = W - self._tbar_fixed.winfo_reqwidth() - self.b_mcp.winfo_reqwidth() - 14
        show = self._tbar_left.winfo_ismapped()
        if need <= avail:
            if show:
                self._tbar_left.pack_forget()
                self._tbar_right.pack_forget()
            if int(cv.cget('width')) != need:
                cv.configure(width=need)
            cv.itemconfigure(self._tbar_win, width=need)
            cv.configure(scrollregion=(0, 0, need, h))
            cv.xview_moveto(0.0)
        else:
            if not show:
                self._tbar_left.pack(side='left', before=cv)
                self._tbar_right.pack(side='left', after=cv)
            arrows = self._tbar_left.winfo_reqwidth() + self._tbar_right.winfo_reqwidth()
            w = max(40, avail - arrows)
            if int(cv.cget('width')) != w:
                cv.configure(width=w)
            cv.itemconfigure(self._tbar_win, width=need)
            cv.configure(scrollregion=(0, 0, need, h))

    def _tbar_scroll(self, d, px=260):
        """Leiste um px Bildpunkte blaettern (d = -1 links, +1 rechts)"""
        self._tbar_cv.xview_scroll(int(d * px), 'units')

    def _build(self):
        # ---- Werkzeugleiste
        # seit 0.134.0 blaetterbar (Nutzer: "links und rechts zwei pfeile ... sobald das honeycad fenster zu klein ist") - nur die
        # Werkzeuge von "Drehen" bis "Lineal" (Nutzer: "Die beiden pfeile sollten nur neben drehen und lineal stehen ... Zwischen
        # dem honeycad logo und verlauf darf sich nichts bewegen"): Logo ... Verlauf fest links, MCP fest rechts
        tbo = self._tbar_outer = tk.Frame(self, bg=PANEL)
        tbo.pack(side='top', fill='x')
        aero.bar(tbo, 'top')                            # Aero (0.140.0): Glanzleiste, alles darauf durchsichtig
        self._mcp_build_button(tbo, Btn, PANEL)         # zuerst packen: bleibt rechts oben auch in schmalen Fenstern sichtbar
        tb = self._tbar_fixed = tk.Frame(tbo, bg=PANEL)
        tb.pack(side='left')
        aero.through(tb)
        self._tbar_left = Btn(tbo, '◀', lambda: self._tbar_scroll(-1), 'Leiste nach links blättern', self, bg=PANEL, padx=5, pady=4)
        self._tbar_cv = tk.Canvas(tbo, bg=PANEL, highlightthickness=0, bd=0, height=44, width=10, xscrollincrement=1)
        self._tbar_cv.pack(side='left')
        aero.through(self._tbar_cv)
        self._tbar_right = Btn(tbo, '▶', lambda: self._tbar_scroll(1), 'Leiste nach rechts blättern', self, bg=PANEL, padx=5, pady=4)
        self._tbar = tk.Frame(self._tbar_cv, bg=PANEL)
        self._tbar_win = self._tbar_cv.create_window(0, 0, anchor='nw', window=self._tbar)
        aero.through(self._tbar)
        tbo.bind('<Configure>', lambda e: self._tbar_layout())
        self._tbar.bind('<Configure>', lambda e: self._tbar_layout())
        try:                                            # Logo aus assets/ (Hoehe passend zur Leiste, waechst mit der DPI)
            self._logo_img = asset_image('honeycad_logo_breit.png', height=int(40 * self._ui_scale()))
            logo = tk.Label(tb, image=self._logo_img, bg=PANEL, padx=10, pady=2)
        except Exception:  # noqa
            logo = tk.Label(tb, text='HoneyCAD', bg=PANEL, fg=ACCTXT, font=('Segoe UI', 12, 'bold'), padx=12)
        logo.pack(side='left')
        self._logo_lbl = logo
        aero.label_through(logo)                        # Aero: eigenes Logo auf dem Leistenverlauf (_logo_update)
        self._logo_update()
        self._file_menu = tk.Menu(self, tearoff=0)
        self._file_menu.add_command(label='Startmenü (Projekte) …', command=self.start_menu_show)
        self._file_menu.add_separator()
        for lab, cmd, acc in (('Neu', self.cmd_new, 'Strg+N'), ('Öffnen...', self.cmd_open, 'Strg+O'),
                              ('Speichern', self.cmd_save, 'Strg+S'),
                              ('Speichern unter...', self.cmd_save_as, '')):
            self._file_menu.add_command(label=lab, command=cmd, accelerator=acc)
        self._file_menu.add_separator()
        self._file_menu.add_command(label='Importieren (STL/OBJ/GLB)...', command=self.cmd_import)
        self._file_menu.add_command(label='SVG importieren...', command=self.cmd_import_svg)
        self._file_menu.add_command(label='SVG Generator...', command=self.cmd_svg_generator)
        self._file_menu.add_command(label='Farbplatte erstellen...', command=self.cmd_color_plate)
        self._file_menu.add_separator()
        self._file_menu.add_command(label='Export als STL (3D-Druck)...', command=self.cmd_export_stl)
        self._file_menu.add_command(label='Export als OBJ...', command=self.cmd_export_obj)
        self._file_menu.add_command(label='Export als 3MF (Teile und Farben, z. B. Bambu Studio)...', command=self.cmd_export_3mf)
        self._file_menu.add_command(label='Technische Zeichnung als PDF...', command=self.cmd_export_drawing)
        self._file_menu.add_separator()
        self._file_menu.add_command(label='Beenden', command=self.on_quit)
        # Menue "Bearbeiten": Kopieren / Einfuegen / Duplizieren / Loeschen mit Tastenkuerzel (spart Platz in der Leiste)
        self._edit_menu = tk.Menu(self, tearoff=0)
        for lab, cmd, acc in (('Kopieren', self.cmd_copy, 'Strg+C'), ('Einfügen', self.cmd_paste, 'Strg+V'),
                              ('Duplizieren', self.cmd_duplicate, 'Strg+D'), ('Löschen', self.cmd_delete, 'Entf')):
            self._edit_menu.add_command(label=lab, command=cmd, accelerator=acc)
        # Menue "Ansicht": Darstellungsart (Volumen, Drahtgitter, X-Ray, einfarbig, Ueberhang, Rueckseiten) + Kanten
        self._view_menu = tk.Menu(self, tearoff=0)
        self.view_mode = 'solid'
        self.view_mode_var = tk.StringVar(value='solid')
        for val, lab in (('solid', 'Volumenmodell'), ('wire', 'Drahtgittermodell'), ('xray', 'X-Ray (durchsichtig)'),
                         ('clay', 'Einfarbig (Ton-Ansicht)'), ('overhang', 'Überhang-Analyse (3D-Druck)'),
                         ('backface', 'Rückseiten prüfen (rot)')):
            self._view_menu.add_radiobutton(label=lab, variable=self.view_mode_var, value=val,
                                            command=lambda v=val: self.set_view_mode(v))
        self._view_menu.add_separator()
        self.edges_var = tk.BooleanVar(value=bool(self.settings.get('show_edges', True)))
        self._view_menu.add_checkbutton(label='Kanten anzeigen', variable=self.edges_var, command=self._toggle_edges)
        self.floor_var = tk.BooleanVar(value=bool(self.settings.get('show_grid', True)))     # seit 0.134.3, Vorgabe an
        self._view_menu.add_checkbutton(label='Bodengitter', variable=self.floor_var, command=self._toggle_grid)
        self.smooth_var = tk.BooleanVar(value=bool(self.settings.get('smooth_shade', False)))
        self._view_menu.add_checkbutton(label='Glatte Schattierung (rund, Facetten unsichtbar)', variable=self.smooth_var,
                                        command=self._toggle_smooth)
        self.shadow_var = tk.BooleanVar(value=bool(self.settings.get('show_shadow', False)))
        self._view_menu.add_checkbutton(label='Schatten von Objekten', variable=self.shadow_var, command=self._toggle_shadow)
        self.exact_foot_var = tk.BooleanVar(value=bool(self.settings.get('exact_foot', False)))
        self._view_menu.add_checkbutton(label='Genaue Umrisse bei Erhöhung', variable=self.exact_foot_var,
                                        command=self._toggle_exact_foot)
        self.smooth_cam_var = tk.BooleanVar(value=bool(self.settings.get('smooth_cam', True)))
        self._view_menu.add_separator()
        self._view_menu.add_checkbutton(label='Sanfte Kamera (weiches Drehen und Zoomen)', variable=self.smooth_cam_var,
                                        command=self._toggle_smooth_cam)
        self.smooth_coast_var = tk.BooleanVar(value=bool(self.settings.get('smooth_coast', False)))
        self._view_menu.add_checkbutton(label='Kamera gleitet nach dem Loslassen aus', variable=self.smooth_coast_var,
                                        command=self._toggle_smooth_coast)
        self._align_menu = tk.Menu(self, tearoff=0)
        for ax, an in enumerate('XYZ'):
            for mode, mn in (('min', 'Minimum'), ('mid', 'Mitte'), ('max', 'Maximum')):
                self._align_menu.add_command(label='%s  %s' % (an, mn),
                                             command=lambda a=ax, m=mode: self.cmd_align(a, m))
            if ax < 2:
                self._align_menu.add_separator()
        self._rot_menu = tk.Menu(self, tearoff=0)
        for ax, an in enumerate('XYZ'):
            self._rot_menu.add_command(label='90° um %s' % an,
                                       command=lambda a=ax: self.cmd_rotate90(a, 90))
            self._rot_menu.add_command(label='-90° um %s' % an,
                                       command=lambda a=ax: self.cmd_rotate90(a, -90))

        def sep():
            tk.Frame(tb, bg=LINE, width=1).pack(side='left', fill='y', padx=6, pady=6)

        def add(text, cmd, hint, **kw):
            b = Btn(tb, text, cmd, hint, self, bg=PANEL, **kw)
            b.pack(side='left', padx=1, pady=4)
            return b

        self.b_file = add('Datei ▾', lambda: self._popup(self._file_menu, self.b_file), 'Datei-Menü')
        self.b_edit = add('Bearbeiten ▾', lambda: self._popup(self._edit_menu, self.b_edit),
                          'Bearbeiten-Menü: Kopieren, Einfügen, Duplizieren, Löschen (mit Tastenkürzeln)')
        self._func_menu = tk.Menu(self, tearoff=0)      # Funktionen: wie die Icon-Leiste neben der Formen-Palette
        for it in (('Gruppieren', self.cmd_group, 'Strg+G'), ('Zusammenfügen', self.cmd_merge, 'Strg+M'),
                              ('Trennen', self.cmd_ungroup, 'Strg+Shift+G'), None,
                              ('Ausrichten', self.cmd_align_mode, ''), ('Spiegeln', self.cmd_mirror_toggle, 'M'),
                              ('Auf Plane', self.cmd_drop, 'D'), ('Andocken', self.cmd_dock_toggle, 'S'), None,
                              ('Duplikation', self.cmd_dupl_toggle, 'O')):
            if it is None:
                self._func_menu.add_separator()
            else:
                self._func_menu.add_command(label=it[0], command=it[1], accelerator=it[2])
        self.b_func = add('Funktionen ▾', lambda: self._popup(self._func_menu, self.b_func),
                          'Funktionen: Gruppieren, Zusammenfügen, Trennen, Ausrichten, Spiegeln, Auf Plane, Andocken, Duplikation')
        self.b_view = add('Ansicht ▾', lambda: self._popup(self._view_menu, self.b_view),
                          'Ansicht-Menü: Volumen, Drahtgitter, X-Ray, einfarbig, Überhang-Analyse, Rückseiten prüfen')
        sep()
        add('↶', self.cmd_undo, 'Rückgängig (Strg+Z)')
        add('↷', self.cmd_redo, 'Wiederholen (Strg+Y)')
        add('Verlauf', self.cmd_history, 'Verlauf: alle bisherigen Stände ansehen, abspielen, etwas zurückholen - ohne den Entwurf zu ändern')
        sep()
        tb = self._tbar                                 # ab hier blaetterbar (Drehen ... Lineal)
        self.b_rot = add('Drehen ▾', lambda: self._popup(self._rot_menu, self.b_rot),
                         'Objekt um 90° drehen')
        self.b_cut = add('Zerschneider', self.cmd_cutter,
                         'Zerschneider: erst ein Objekt wählen - aus der aktuellen Sicht mit einer Linie oder freihand durch das '
                         'ganze Objekt schneiden, eine Seite entfernen oder beide behalten')
        self.selr = None
        self._bend_init()
        self._rot_hover = None
        self._axr = None
        self._lift_show = False
        self._lift_foot = None
        self._lift_entry = None
        self._lift_val_pos = None
        self._pct_ref = None
        self._pct_ids = None
        self._wheel_label = None
        self.selr_r, self.selr_steps, self.selr_mode = 1.0, 6, 'edge'      # bei jedem Programmstart die Vorgaben (Nutzer, 0.190.0)
        self.selr_mode_var = tk.StringVar(value=self.selr_mode)
        self._selr_menu = tk.Menu(self, tearoff=0)
        self.selr_on_var = tk.BooleanVar(value=False)
        self._selr_menu.add_checkbutton(label='Selektives Glätten einschalten (R)', variable=self.selr_on_var,
                                        command=self._selr_menu_toggle)
        self._selr_menu.add_separator()
        for val, lab in (('edge', 'Kante wählen'), ('corner', 'Ecke wählen')):
            self._selr_menu.add_radiobutton(label=lab, variable=self.selr_mode_var, value=val,
                                            command=self._selr_mode_changed)
        self._selr_menu.add_separator()
        # Art (seit 0.109.0): Abrundung oder Fase - die Fase steht in jeder Auswahl als "Schritte 0" (wie bei der Kantenabrundung)
        self.selr_kind = 'r'
        self.selr_kind_var = tk.StringVar(value=self.selr_kind)
        for val, lab in (('r', 'Abrundung (Fillet)'), ('c', 'Fase (Chamfer)')):
            self._selr_menu.add_radiobutton(label=lab, variable=self.selr_kind_var, value=val,
                                            command=self._selr_kind_changed)
        self._selr_menu.add_separator()
        self.selr_r_var = tk.StringVar(value=('%g' % self.selr_r))
        self._selr_r_idx, self._selr_st_idx = [], []
        for rv in ('0.5', '1', '2', '3', '5'):
            self._selr_menu.add_radiobutton(label='Radius %s mm' % rv, variable=self.selr_r_var, value=rv,
                                            command=lambda v=rv: self._selr_set_radius(float(v)))
            self._selr_r_idx.append((self._selr_menu.index('end'), rv))
        self._selr_menu.add_command(label='Radius: Eigene Angabe …', command=self._selr_custom_radius)
        self._selr_r_own = self._selr_menu.index('end')
        self._selr_menu.add_separator()
        self.selr_steps_var = tk.StringVar(value=str(self.selr_steps))
        for sv, sl in (('4', 'grob'), ('6', 'Standard'), ('8', 'mittel'), ('12', 'fein'), ('20', 'sehr fein'), ('32', 'maximal (Resin)')):
            self._selr_menu.add_radiobutton(label='Feinheit: %s Schritte (%s)' % (sv, sl), variable=self.selr_steps_var,
                                            value=sv, command=lambda v=sv: self._selr_set_steps(int(v)))
            self._selr_st_idx.append(self._selr_menu.index('end'))
        self._selr_menu.add_command(label='Feinheit: Eigene Angabe …', command=self._selr_custom_steps)
        self._selr_st_idx.append(self._selr_menu.index('end'))
        self._selr_kind_show()
        self._selr_menu.add_separator()
        det = 'gebogen'                                           # Kantenerkennung: drei Modi statt Prozentwerten (Nutzerwunsch)
        self.selr_detect = det
        self.selr_thr = self.SELR_DETECT[det][0] / 1.8
        self.selr_detect_var = tk.StringVar(value=det)
        for key in ('gerade', 'gebogen', 'rund'):
            self._selr_menu.add_radiobutton(label='Kantenerkennung: ' + self.SELR_DETECT[key][1], variable=self.selr_detect_var,
                                            value=key, command=lambda v=key: self._selr_set_detect(v))
        self.b_selr = add('Selektives Glätten ▾', lambda: self._popup(self._selr_menu, self.b_selr),
                          'Menü (Taste R = Ein/Aus): Ein-/Ausschalten, Kante/Ecke, Abrundung oder Fase, Radius, Feinheit (Schritte) für einzelne Kanten')
        self.b_deform = add('Deformer ▾', self._deform_panel_toggle,
                            'Deformer: ein Objekt (Former) drückt seine Form in Echtzeit in ein anderes - Menü mit Ein/Aus, Stärke und Schärfe')
        self.bind('<Configure>', lambda e: self._deform_panel_place() if self._df_panel is not None else None, add='+')
        self.b_hollow = add('Aushöhlen', self.cmd_hollow,
                            'Aushöhlen: erst einen Körper wählen - Wände gleicher Stärke, offene Seiten, stapelbar (Fenster mit allen Einstellungen)')
        self.b_lid = add('Deckel', self.cmd_lid,
                         'Deckel: erst einen oben offenen Körper wählen - eingesteckt, übergestülpt, beidseitig, flach oder geschraubt')
        self._mold_menu = tk.Menu(self, tearoff=0)
        self._mold_menu.add_command(label='Positive Gussform', command=self.cmd_mold)
        self._mold_menu.add_command(label='Negative Gussform', command=self.cmd_negmold)
        self._mold_menu.add_command(label='Flache Gussform (Hochrelief)', command=self.cmd_flatbox)
        self._mold_menu.add_separator()
        self._mold_menu.add_command(label='Relief aus Bild …', command=self.cmd_relief)
        self.b_mold = add('Gussform ▾', lambda: self._popup(self._mold_menu, self.b_mold),
                          'Gussform: erst ein Objekt wählen - positiv: geteilter Block mit Rand, Steckern und Gießlöchern zum '
                          'Ausgießen; negativ: Silikonhaut um eine Figur mit zwei Formhälften, Grundplatte, Klemmen und Klammern '
                          '(Fenster mit Vorschau und X-Ray); flach: eine oder mehrere Figuren mit flacher Rückseite in einer Wanne für Silikon; '
                          'Relief aus Bild: Gussform für ein Wandbild, dafür muss nichts gewählt sein')
        self.b_stamp = add('Stempel', self.cmd_stamp,
                           'Stempel: erst Schrift, Logo oder SVG wählen - Silikon-Stempel mit Gießkasten, Motivplatte, Knopf '
                           'und Stiften (Fenster mit Vorschau und X-Ray)')
        self._ruler_menu = tk.Menu(self, tearoff=0)
        self.ruler_on_var = tk.BooleanVar(value=False)
        self._ruler_menu.add_checkbutton(label='Lineal aktivieren (L)', variable=self.ruler_on_var,
                                         command=self.cmd_ruler_toggle)
        self._ruler_menu.add_command(label='Nullpunkt entfernen', command=self.cmd_ruler_clear)
        self.b_ruler = add('Lineal ▾', lambda: self._popup(self._ruler_menu, self.b_ruler),
                           'Menü (Taste L = Ein/Aus): Nullpunkt setzen, Abstände des gewählten Objekts ablesen und eintippen')
        self._opt_menu = tk.Menu(self, tearoff=0)
        self.theme_var = tk.StringVar(value=THEME_NAME)
        self.aa_var = tk.BooleanVar(value=self.aa)
        for val, lab in (('light', 'Design: Hell'), ('dark', 'Design: Dunkel'), (aero.NAME, 'Design: Honigglas')):
            self._opt_menu.add_radiobutton(label=lab, variable=self.theme_var, value=val,
                                           command=lambda v=val: self.apply_theme(v))
        # Hintergrund der 3D-Ansicht im Aero-Design (Nutzer: „hintergrund wahlweise aus, background_02.png bis background_05.png“)
        self._aero_bg_menu = tk.Menu(self._opt_menu, tearoff=0, postcommand=self._aero_bg_menu_post)
        self.aero_bg_var = tk.StringVar(value=self._aero_bg_key())
        for key, lab, _fn in aero.BACKGROUNDS:
            self._aero_bg_menu.add_radiobutton(label=lab, variable=self.aero_bg_var, value=key,
                                               command=lambda k=key: self.aero_bg_set(k))
        # 0.141.0 Nutzer: „bitte einen haken hinzufügen wenn frutiger aero aktiv ist das wir es wahlweise umstellen können mit dem
        # hintergrund, dass dieser nicht über eigenschaften und kacheln geht sondern so bleibt wie jetzt“
        self._aero_bg_menu.add_separator()
        self.aero_full_var = tk.BooleanVar(value=bool(self.settings.get('aero_bg_full', True)))
        self._aero_bg_menu.add_checkbutton(label='Bild auch hinter Eigenschaften und Kacheln', variable=self.aero_full_var,
                                           command=self.aero_full_set)
        self._aero_bg_entry()                            # nur im Aero-Design (Hell/Dunkel: Optionen-Menue wie vor 0.140.0)
        self._opt_menu.add_separator()
        gm = tk.Menu(self._opt_menu, tearoff=0)
        self.grid_var = tk.StringVar(value=str(int(self.grid_step)) if self.grid_step else 'auto')
        for val, lab in (('auto', 'Automatisch (10 mm)'), ('1', '1 mm'), ('2', '2 mm'), ('5', '5 mm'),
                         ('10', '10 mm'), ('20', '20 mm')):
            gm.add_radiobutton(label=lab, variable=self.grid_var, value=val, command=self._set_grid)
        self._opt_menu.add_cascade(label='Plane-Raster anzeigen', menu=gm)
        self._opt_menu.add_checkbutton(
            label='Kantengl\u00e4ttung (Anti-Aliasing)', variable=self.aa_var, command=self._toggle_aa,
            state='normal' if render.HAVE_PIL and render.ImageTk else 'disabled')
        self.hole_var = tk.BooleanVar(value=self.hole_transparent)
        self._opt_menu.add_checkbutton(label='L\u00f6cher durchsichtig anzeigen', variable=self.hole_var,
                                       command=self._toggle_hole)
        # dieselbe Einstellung wie Ansicht > "Kanten anzeigen" (eine Variable, beide Haken laufen mit)
        self._opt_menu.add_checkbutton(label='Umrisse der Objekte immer dezent zeigen', variable=self.edges_var,
                                       command=self._toggle_edges)
        self.pscroll_var = tk.BooleanVar(value=bool(self.settings.get('smooth_scroll', True)))
        self._opt_menu.add_checkbutton(label='Weich scrollen (Eigenschaften und Kacheln)', variable=self.pscroll_var,
                                       command=self._toggle_pscroll)
        self._opt_menu.add_command(label='Icon-Größe anpassen …', command=self.cmd_ui_size)      # hiess bis 0.159.0 „UI-Größe anpassen …“
        self._ui_pct_var = tk.IntVar(value=self._ui_pct)
        self._ui_pct_menu = tk.Menu(self._opt_menu, tearoff=0)
        for p in UI_PCTS:
            self._ui_pct_menu.add_radiobutton(label='%d %%' % p, value=p, variable=self._ui_pct_var,
                                              command=lambda p=p: self.cmd_ui_pct(p))
        self._opt_menu.add_cascade(label='UI-Größe', menu=self._ui_pct_menu)
        self.autosave_var = tk.BooleanVar(value=bool(self.settings.get('autosave', True)))
        self._opt_menu.add_checkbutton(label='Automatisch speichern', variable=self.autosave_var,
                                       command=lambda: self.autosave_set(self.autosave_var.get()))
        self.histsave_var = tk.BooleanVar(value=bool(self.settings.get('hist_save', True)))
        self._opt_menu.add_checkbutton(label='Verlauf speichern', variable=self.histsave_var,
                                       command=lambda: self.hist_save_set(self.histsave_var.get()))
        self._opt_menu.add_separator()
        self.bee_var = tk.BooleanVar(value=bool(self.settings.get('mascot_on', True)))
        self._opt_menu.add_checkbutton(label='Biene anzeigen (Maskottchen)', variable=self.bee_var,
                                       command=lambda: self.bee_set_on(self.bee_var.get()))
        self.bee_swap_var = tk.BooleanVar(value=bool(self.settings.get('mascot_swap', False)))
        self._opt_menu.add_checkbutton(label='Biene und Ansichtswürfel tauschen', variable=self.bee_swap_var,
                                       command=lambda: self.bee_set_swap(self.bee_swap_var.get()))
        self._opt_menu.add_command(label='Größe der Biene …', command=self.cmd_bee_size)
        self._opt_menu.add_command(label='Größe des Ansichtswürfels …', command=self.cmd_vc_size)   # seit 0.159.0
        self._opt_menu.add_separator()
        self._opt_menu.add_command(label='Add-On Manager …', command=self.cmd_addons)
        self._opt_menu.add_separator()
        lm = tk.Menu(self._opt_menu, tearoff=0)
        self.lang_var = tk.StringVar(value=i18n.LANG)
        for code, nm in i18n.LANGS.items():
            lm.add_radiobutton(label=nm, variable=self.lang_var, value=code,
                               command=lambda c=code: self.cmd_set_lang(c))
        self._opt_menu.add_cascade(label='Language / Sprache', menu=lm)
        self._opt_menu.add_separator()
        self._opt_menu.add_command(label='Über HoneyCAD …', command=self.cmd_about)
        self._opt_menu.add_command(label='Update …', command=self.cmd_update)     # 0.170.0: unter „Über HoneyCAD“ (vorher Leiste)
        from . import updatehinweis               # 0.181.0: die Biene sagt Bescheid, wenn es eine neuere Version gibt (abschaltbar)
        self.upd_var = tk.BooleanVar(value=bool(self.settings.get('update_check', True)))
        self._opt_menu.add_checkbutton(label='Beim Start nach neuen Versionen sehen', variable=self.upd_var, command=lambda: updatehinweis.schalten(self))
        # rechts: Ansichten
        vb = self._vbar = tk.Frame(self, bg=BG)
        vb.pack(side='top', fill='x')
        aero.bar(vb, 'bar2')
        # "Update ..." steht seit 0.170.0 unter "Über HoneyCAD" (Startmenue und Optionen, Nutzerwunsch), nicht mehr hier
        # seit 0.139.0 dezent honigfarben (Nutzer: "optionen und update links ... ihren festen platz ... farblich etwas
        # hervorheben, dezent, damit es sich von AddOns abhebt"); Add-on-Knoepfe kommen immer rechts daneben
        self.b_opt = Btn(vb, 'Optionen ▾', lambda: self._popup(self._opt_menu, self.b_opt),
                         'Optionen: Design, Raster, Sprache …', self, bg=TINT, pady=2)
        self.b_opt.pack(side='left', padx=(6, 1), pady=2)
        # seit 0.138.0: Platz fuer Knoepfe von Add-ons (api.add_bar_button, z. B. "CYMK Mischer ▾")
        self._addon_bar = tk.Frame(vb, bg=BG)
        self._addon_bar.pack(side='left', padx=(8, 0))
        aero.through(self._addon_bar)
        right = tk.Frame(vb, bg=BG)
        right.pack(side='right', padx=6)
        aero.through(right)
        for text, cmd, hint in (('⌂ Home', self.view_home, 'Standardansicht (H)'),
                                ('Einpassen', self.view_fit, 'Alles einpassen (F)'),
                                ('Oben', lambda: self.view_set(-90, 89.9), 'Ansicht von oben'),
                                ('Vorne', lambda: self.view_set(-90, 0), 'Ansicht von vorne'),
                                ('Rechts', lambda: self.view_set(0, 0), 'Ansicht von rechts')):
            Btn(right, text, cmd, hint, self, bg=PANEL2, pady=2).pack(side='left', padx=1, pady=2)
        self.b_ortho = Btn(right, 'Perspektive', self.toggle_ortho, 'Perspektive / Orthogonal (P)', self,
                           bg=PANEL2, pady=2)
        self.b_ortho.pack(side='left', padx=(6, 1), pady=2)

        # ---- Statusleiste
        sb = self._sbar = tk.Frame(self, bg=PANEL)
        sb.pack(side='bottom', fill='x')
        # Aero: feine Glanzkante oben (blaue Linie + weisses Licht); die Leiste selbst bleibt einfarbig, damit Hinweis und
        # Koordinaten links/rechtsbuendig bleiben (Tk-Labels mit Bild stellen den Text mittig)
        self._sb_edges = (tk.Frame(sb, height=1, bg='#8cc3e6', highlightthickness=0, bd=0),
                          tk.Frame(sb, height=1, bg='#ffffff', highlightthickness=0, bd=0))
        self._aero_edges()
        self.hint_var = tk.StringVar(value=T('Bereit') + '  (HoneyCAD v%s)' % VERSION)
        # Ladebalken unten links (nur waehrend langer Berechnungen sichtbar: parametrischer Import, Kantenabrundung)
        self._prog_box = tk.Frame(sb, bg=PANEL)
        self._prog_box.pack(side='left', padx=(10, 0))
        self._prog_cv = tk.Canvas(self._prog_box, width=px(self, 170), height=px(self, 12), bg=PANEL, highlightthickness=0)
        self._prog_txt = tk.Label(self._prog_box, text='', bg=PANEL, fg=ACCTXT, font=FONT_B, width=5, anchor='e')
        # waehrend einer Rundung: abbrechen (seit 0.119.0, Nutzer: "Evtl. sogar einen abbrechen button dort")
        # (ohne app: Ueberfahren aendert die Statuszeile nicht - beim Ausblenden setzte "Maus verlaesst Knopf" sonst die Meldung
        #  "Rundung abgebrochen" sofort auf "Bereit" zurueck)
        self._prog_cancel = Btn(self._prog_box, 'Abbrechen', self._busy_cancel, 'Rechnung abbrechen - alles bleibt wie vor dem Klick (Esc)',
                                None, padx=8, pady=1)
        self._prog_t0 = None
        tk.Label(sb, textvariable=self.hint_var, bg=PANEL, fg=MUTED, font=FONT, anchor='w',
                 padx=10).pack(side='left')
        self.plane_d_cb = ttk.Combobox(sb, values=PLANES, width=6)
        self.plane_w_cb = ttk.Combobox(sb, values=PLANES, width=6)
        self.plane_w_cb.set(fmt(self.plane[0]))
        self.plane_d_cb.set(fmt(self.plane[1]))
        for cb in (self.plane_w_cb, self.plane_d_cb):
            cb.bind('<<ComboboxSelected>>', self._on_plane)
            cb.bind('<Return>', self._on_plane)
            cb.bind('<KP_Enter>', self._on_plane)
            cb.bind('<FocusOut>', self._on_plane)
        Btn(sb, 'Speichern', self.cmd_save_plane, 'Plane-Größe in den Einstellungen speichern',
            self, padx=7).pack(side='right', padx=(0, 10), pady=3)
        self.plane_d_cb.pack(side='right', padx=(4, 10), pady=3)
        tk.Label(sb, text='L\u00e4nge Y:', bg=PANEL, fg=MUTED, font=FONT).pack(side='right')
        self.plane_w_cb.pack(side='right', padx=(4, 8), pady=3)
        tk.Label(sb, text='Plane (mm)  Breite X:', bg=PANEL, fg=MUTED, font=FONT).pack(side='right')
        self.snap_cb = ttk.Combobox(sb, values=SNAPS, width=5, state='readonly')
        self.snap_cb.set('1')
        self.snap_cb.bind('<<ComboboxSelected>>', self._on_snap)
        self.snap_cb.pack(side='right', padx=(4, 14), pady=3)
        tk.Label(sb, text='Raster (mm):', bg=PANEL, fg=MUTED, font=FONT).pack(side='right')
        self.coord_var = tk.StringVar()
        tk.Label(sb, textvariable=self.coord_var, bg=PANEL, fg=FG, font=FONT, width=26,
                 anchor='e').pack(side='right', padx=10)

        # ---- Hauptbereich
        main = tk.Frame(self, bg=BG)
        main.pack(fill='both', expand=True)
        self._main = main                               # Aero-Milchglas (0.141.0): ein Bild über linkes Feld, Ansicht und Kacheln
        aero.glass_area(main)
        main.bind('<Configure>', self._aero_glass_later, add='+')
        # Breite der linken Spalte waechst mit der Bildschirmskalierung (Schrift wird bei hoher DPI groesser, 4 Felder muessen passen)
        try:
            lw = int(290 * max(1.0, float(self.tk.call('tk', 'scaling')) / 1.3333))
        except tk.TclError:
            lw = 290
        self.left = tk.Frame(main, bg=PANEL, width=lw)
        self.left.pack(side='left', fill='y')
        self.left.pack_propagate(False)
        # Kachel-Leiste: 268 px fuer die Kacheln + Platz fuer die Scrollleiste (seit 0.118.1, Nutzer: „dazu erweitern wir das seitliche
        # menü rechts für den scrollbalken“) - so bleiben die Kacheln gleich breit, ob die Leiste gerade zu sehen ist oder nicht
        try:
            _sb = ttk.Scrollbar(self, orient='vertical')
            self._lib_sbw = max(10, int(_sb.winfo_reqwidth()))
            _sb.destroy()
        except tk.TclError:
            self._lib_sbw = 17
        # die Kachel-Leiste waechst mit DPI und UI-Groesse (0.160.0/0.161.1: sonst schnitt sie den Reiter „Objekte“ ab)
        self.rightp = tk.Frame(main, bg=PANEL, width=int(LIB_W * ui_factor(self)) + self._lib_sbw)
        self.rightp.pack(side='right', fill='y')
        self.rightp.pack_propagate(False)
        self.canvas = tk.Canvas(main, bg='#14161b', highlightthickness=0, cursor='arrow')
        self.canvas.pack(side='left', fill='both', expand=True)
        self._build_toolicons()

        self._build_inspector()
        self._build_library()
        self._aero_glass_scan()
        aero.on_glass(self, self._tiles_glass)

    def _ui_scale(self):
        try:
            return max(1.0, float(self.tk.call('tk', 'scaling')) / 1.3333)
        except tk.TclError:
            return 1.0

    def _ti_fit(self):
        """Groesse der Seiten-Icons: wie in den Optionen gewaehlt, in niedrigen Fenstern so viel kleiner, dass alle zu sehen sind"""
        want = sz = int(34 * self._ui_scale() * self._icon_factor())
        ics, chip, h = getattr(self, 'toolicons', None) or (), getattr(self, '_chip_box', None), self.canvas.winfo_height()
        if h < 100 or not ics:
            return want
        n, g = sum(ic is not None for ic in ics), sum(ic is None for ic in ics)
        h = min(h - 4, chip[1] - 4 if chip else h)              # der Projektname unten rechts bleibt frei
        while sz > 18 and 8 + n * (sz + 2 * max(3, sz // 10) + 2) - max(3, sz // 10) + g * (sz // 2) > h:
            sz -= 1
        return sz

    def _build_toolicons(self, sz=None):
        """Icons rechts oben in der 3D-Ansicht, direkt neben der Formen-Palette, untereinander: Gruppieren/Zusammenfuegen/
        Trennen, etwas abgesetzt Ausrichten/Spiegeln/Auf Plane/Andocken. Ohne Leiste, transparenter Hintergrund; Name als Tooltip."""
        sz = self._ti_size = sz or self._ti_fit()
        old_bg = {ic.name: ic._bg for ic in (getattr(self, 'toolicons', None) or ()) if ic is not None}   # aktiver Modus bleibt
        self._ti_hover = None
        self._ti_tip_job = None
        self._ti_tip_on = None
        self._ti_down = False
        self._ti_cursor = None

        def mk(img, name, cmd, hint):
            if aero.ACTIVE and render.HAVE_PIL and render.ImageTk:
                # Aero (0.140.0): Icons aus assets/styles/frutiger_aero/icons mit weichem Schatten (Nutzer: „mit einem dezenten
                # schatten und ein wenig gaussscher unschärfe versehen damit diese sich etwas abheben vom hintergrund“) - das Icon
                # selbst bleibt scharf; einmal je Groesse gerechnet (Quelle vorab verkleinert), pro Bild nur create_image
                try:
                    a, pad = aero.icon(img, sz)
                    ah, _p = aero.icon(img, sz, hover=True)
                    ic = CanvasIcon(self, render.ImageTk.PhotoImage(a, master=self), render.ImageTk.PhotoImage(ah, master=self),
                                    name, cmd, hint)
                    ic.pad = pad
                    return ic
                except Exception as ex:  # noqa
                    print('Aero-Icon %s:' % img, ex, file=sys.stderr)
            ph = asset_image(img, height=sz, width=sz)
            try:                                       # Hover: etwas heller
                from PIL import Image, ImageEnhance, ImageTk
                im = ImageTk.getimage(ph).convert('RGBA')
                r, g, b, a = im.split()
                lit = ImageEnhance.Brightness(Image.merge('RGB', (r, g, b))).enhance(1.18).convert('RGBA')
                lit.putalpha(a)
                phh = ImageTk.PhotoImage(lit)
            except Exception:  # noqa
                phh = ph
            return CanvasIcon(self, ph, phh, name, cmd, hint)

        self.toolicons = [
            mk('gruppieren.png', 'Gruppieren (Strg+G)', self.cmd_group, 'Zu einem Körper vereinen, Löcher abziehen (Strg+G)'),
            mk('zusammenfuegen.png', 'Zusammenfügen (Strg+M)', self.cmd_merge,
               'Mehrere Objekte zu EINEM Objekt mit einer Farbe verschmelzen (Strg+M)'),
            mk('trennen.png', 'Trennen (Strg+Shift+G)', self.cmd_ungroup,
               'Gruppe / zusammengefügtes Objekt wieder trennen (Strg+Shift+G)'),
            None,                                        # kleiner Abstand zwischen den Gruppen
            mk('ausrichten.png', 'Ausrichten', self.cmd_align_mode,
               'Ausrichten: Objekte w\u00e4hlen, dann Basisobjekt anklicken und einen Punkt w\u00e4hlen'),
            mk('spiegeln.png', 'Spiegeln (M)', self.cmd_mirror_toggle,
               'Spiegeln (M): drei Pfeile am Objekt - Pfeil anklicken spiegelt das Objekt an dieser Achse (gelbe Vorschau)'),
            mk('aufplatte.png', 'Auf Plane (D)', self.cmd_drop, 'Objekt auf die Arbeitsfläche setzen (D)'),
            mk('andocken.png', 'Andocken (S)', self.cmd_dock_toggle,       # Nutzerwunsch: als viertes Icon ganz unten
               'Andocken (S): Objekt an ein anderes heften - Magnet-Punkt in der Mitte ziehen = passgenau an Ecken, Kanten und '
               'Mitten, Objekt ziehen = frei'),
            None,                                        # Nutzerwunsch: mit etwas Abstand unter „Andocken“
            mk('duplikation.png', 'Duplikation (O)', self.cmd_dupl_toggle,
               'Duplikation (O): Pfeil ziehen = Kopien in einer Reihe, Ring ziehen = Kopien im Kreis um den Drehpunkt, mit Shift = '
               'Teil durchgehend erweitern')]
        self.b_align = self.toolicons[4]
        self.b_mirror = self.toolicons[5]
        self.b_dock = self.toolicons[7]
        self.b_dupli = self.toolicons[9]
        for ic in self.toolicons:
            if ic is not None and old_bg.get(ic.name):
                ic._bg = old_bg[ic.name]

    def _icon_factor(self):
        try:
            return max(0.5, min(2.5, float(self.settings.get('ui_icon_size', 130)) / 100.0))
        except (TypeError, ValueError):
            return 1.3

    def cmd_about(self):
        """Optionen > Über HoneyCAD (seit 0.155.0): Version, Copyright, keine Gewährleistung, Lizenz - wie es die GPL 3 (§ 5 d)
        für Programme mit Bedienoberfläche vorsieht. Fenster mit anklickbaren Links: hc/aboutwin.py."""
        w = getattr(self, '_about_win', None)
        if w is not None and w.win.winfo_exists():
            w.win.lift()
            return
        from .aboutwin import AboutWin
        self._about_win = AboutWin(self, T('HoneyCAD %s\nCopyright (C) 2026 Die HoneyCAD-Autoren\n\n'
                  'HoneyCAD ist freie Software: Du kannst es unter der GNU General Public License, Version 3 oder (nach deiner '
                  'Wahl) jeder späteren Version, weitergeben und verändern; für Add-ons gilt eine zusätzliche Ausnahme. HoneyCAD '
                  'wird OHNE JEDE GEWÄHRLEISTUNG verbreitet.\n\nDie Lizenztexte liegen im Programmordner: LICENSE, '
                  'ADDON-EXCEPTION.md und THIRD_PARTY_LICENSES.md (fremde Bausteine). HoneyCAD nutzt Open CASCADE Technology.\n\n%s') % (VERSION, APP_DIR))

    def cmd_addons(self):
        """Optionen > Add-On Manager: Add-ons aus dem Ordner AddOn aktivieren/deaktivieren (hc/addonmode.py, hc/addons.py)."""
        w = getattr(self, '_addon_win', None)
        if w is not None and w.win.winfo_exists():
            w.win.lift()
            return
        from .addonmode import AddonWin
        self._addon_win = AddonWin(self)

    def cmd_ui_pct(self, p, ask=True):
        """Optionen > UI-Größe: Menues, Schriften, Raender und Startmenue groesser/kleiner - gilt nach dem Neustart (0.160.0)"""
        p = ui_pct(p)
        self._ui_pct_var.set(p)
        if p == ui_pct(self.settings.get('ui_scale_pct', 100)):
            return False
        self.settings['ui_scale_pct'] = p
        save_settings(self.settings)
        if ask and messagebox.askyesno(i18n.T('UI-Größe'), i18n.T('Die neue UI-Größe gilt nach einem Neustart. Jetzt neu starten?'),
                                       parent=self):
            self.app_restart()
        return True

    def cmd_ui_size(self):
        """Optionen -> Icon-Groesse anpassen (bis 0.159.0 „UI-Größe anpassen“): Schieberegler fuer die Groesse der Icons auf der
        3D-Ansicht."""
        if getattr(self, '_ui_size_win', None) is not None and self._ui_size_win.winfo_exists():
            self._ui_size_win.lift()
            return
        win = tk.Toplevel(self)
        self._ui_size_win = win
        win.title('Icon-Größe anpassen')
        win.configure(bg=PANEL)
        win.resizable(False, False)
        win.transient(self)
        tk.Label(win, text='Größe der Icons (Gruppieren, Ausrichten, Spiegeln ...)', bg=PANEL, fg=FG, font=FONT
                 ).pack(anchor='w', padx=14, pady=(12, 4))
        row = tk.Frame(win, bg=PANEL)
        row.pack(fill='x', padx=14)
        val = tk.Label(row, text='', bg=PANEL, fg=ACCTXT, font=FONT_B, width=6)

        def show(v):
            v = int(round(float(v) / 5.0) * 5)
            val.configure(text='%d %%' % v)
            return v

        def changed(v):
            v = show(v)
            if v != int(self.settings.get('ui_icon_size', 130)):
                self.settings['ui_icon_size'] = v
                self._build_toolicons()
                self._draw_toolicons()

        sc_ = ttk.Scale(row, from_=60, to=220, orient='horizontal', length=px(self, 260), command=changed)
        sc_.set(int(self.settings.get('ui_icon_size', 130)))
        sc_.pack(side='left', fill='x', expand=True)
        val.pack(side='left', padx=(8, 0))
        show(sc_.get())

        def close():
            save_settings(self.settings)
            self._ui_size_win = None
            win.destroy()
        bf = tk.Frame(win, bg=PANEL)
        bf.pack(fill='x', padx=14, pady=12)
        Btn(bf, 'Standard (130 %)', lambda: sc_.set(130), 'Icons auf Standardgröße zurücksetzen', self, padx=7).pack(side='left')
        Btn(bf, 'Schließen', close, '', self, padx=7).pack(side='right')
        win.protocol('WM_DELETE_WINDOW', close)
        self._ui_size_scale = sc_

    def _draw_toolicons(self):
        c = self.canvas
        c.delete('toolicon')
        sz = self._ti_fit()
        if sz != self._ti_size:
            self._build_toolicons(sz)
        pad = max(3, sz // 10)
        x1 = max(sz + 20, c.winfo_width()) - 10
        y = 10
        for ic in self.toolicons:
            if ic is None:
                y += sz // 2
                continue
            ic.box = (x1 - sz - pad, y - pad, x1 + pad, y + sz + pad)
            if ic._bg:                                  # aktiver Modus (Ausrichten, Spiegeln): Honig-Hintergrund
                x0b, y0b, x1b, y1b = ic.box
                hl = self._ti_highlight(x1b - x0b, y1b - y0b) if aero.ACTIVE else None
                if hl is not None:                      # Aero: gelbes Gel mit runden Ecken (fertiges Bild)
                    c.create_image(x0b, y0b, anchor='nw', image=hl, tags='toolicon')
                else:
                    c.create_rectangle(x0b, y0b, x1b, y1b, fill=ic._bg, outline='', tags='toolicon')
            c.create_image(x1 - sz - ic.pad, y - ic.pad, anchor='nw', image=ic.img_hover if ic is self._ti_hover else ic.img,
                           tags='toolicon')
            y += sz + 2 * pad + 2
        self._draw_dock_keys()                          # Andocken an: Strg / Shift neben dem Icon
        if self.dupl is not None:
            self._dupl_panel_place()                    # Duplikation an: Feld mit den Zahlen neben dem Icon
        if (self._ti_tip_on is not None and self._ti_tip_on.box and not (self._ti_tip_on is self.b_dock and self.dock is not None)
                and not (self._ti_tip_on is self.b_dupli and self.dupl is not None)):
            ic = self._ti_tip_on
            x0b, y0b, x1b, y1b = ic.box
            t = c.create_text(x0b - 10, (y0b + y1b) / 2, text=ic.name, anchor='e', fill=FG, font=FONT, tags='toolicon')
            bx = c.bbox(t)
            r = c.create_rectangle(bx[0] - 7, bx[1] - 3, bx[2] + 7, bx[3] + 3, fill=PANEL2, outline=LINE, tags='toolicon')
            c.tag_lower(r, t)

    def _ti_highlight(self, w, h):
        """Aero: Hervorhebung hinter einem aktiven Seiten-Icon (einmal je Groesse gebaut)."""
        cache = self.__dict__.setdefault('_ti_hl', {})
        ph = cache.get((w, h))
        if ph is None:
            try:
                ph = render.ImageTk.PhotoImage(aero.glass_icon_bg(int(w), int(h)), master=self)
            except Exception:  # noqa
                return None
            cache[(w, h)] = ph
        return ph

    def _toolicon_at(self, x, y):
        for ic in getattr(self, 'toolicons', ()):
            if ic is not None and ic.box and ic.box[0] <= x <= ic.box[2] and ic.box[1] <= y <= ic.box[3]:
                return ic
        return None

    def _ti_set_hover(self, ic):
        if ic is self._ti_hover:
            return
        self._ti_hover = ic
        if self._ti_tip_job:
            self.after_cancel(self._ti_tip_job)
            self._ti_tip_job = None
        self._ti_tip_on = None
        if ic is not None:
            self._ti_tip_job = self.after(350, self._ti_show_tip)
            self.hint(ic.hint)
            if self._ti_cursor is None:
                self._ti_cursor = self.canvas.cget('cursor')
            self.canvas.configure(cursor='hand2')
        else:
            self.hint('')
            if self._ti_cursor is not None:
                self.canvas.configure(cursor=self._ti_cursor)
                self._ti_cursor = None
        self._draw_toolicons()

    def _ti_show_tip(self):
        self._ti_tip_job = None
        self._ti_tip_on = self._ti_hover
        self._draw_toolicons()

    def _ti_press(self, e):
        """Klick auf ein Icon: Befehl ausfuehren, Ereignis nicht an die 3D-Ansicht weitergeben."""
        ic = self._toolicon_at(e.x, e.y)
        if ic is None and self._dock_keys_press(e.x, e.y) and not self.drag:      # Klick auf den Tasten-Hinweis: nichts tun
            self._ti_down = True
            return
        if ic is None:
            if self.chip_hit(e.x, e.y) and not self.drag:      # Projektname unten rechts: umbenennen
                self._ti_down = True
                self.chip_edit()
                return
            self._feld_fertig()                # angefangene Zahl gehoert noch zur bisherigen Auswahl
            self._mw_druck()                   # Kamera steht, Taste merken (hc.mauswache)
            if not self._vc_press(e):          # Ansichtswuerfel unten links
                self._press(e)
            self._mw_fertig(e)
            return
        self._ti_down = True
        self._ti_tip_on = None
        if ic.cmd:
            ic.cmd()
        self._draw_toolicons()

    def _ti_motion(self, e):
        if self._ti_down or self._mw_spaet():      # (kommt erst nach dem wirklichen Loslassen an: zurueckgestellt, hc.mauswache)
            return
        if self._vc_motion(e):
            return
        return self._motion(e)

    def _ti_release(self, e):
        if self._ti_down:
            self._ti_down = False
            return
        if self._mw_los() and not self._vc_motion(e):
            self._motion(e)                       # schnelles Ziehen waehrend eines Haengers: es endet, wo losgelassen wurde
        if self._vc_release(e):
            return
        return self._release(e)

    def _nav_motion(self, e):
        """Drehen/Schieben der Ansicht mit rechter oder mittlerer Taste (mit derselben Pruefung wie links)"""
        if not self._mw_spaet():
            self._motion(e)

    def _nav_release(self, e):
        if self._mw_los():
            self._motion(e)
        self._release(e)

    def _ti_dblclick(self, e):
        if self._toolicon_at(e.x, e.y) is not None:
            return
        from . import viewcube
        if self._vc_on and viewcube.inside(self.cam, e.x, e.y):
            return
        return self._dblclick(e)

    def _ti_hover_ev(self, e):
        ic = self._toolicon_at(e.x, e.y) if not self.drag else None
        self._ti_set_hover(ic)
        if ic is None:
            if self._vc_down is None and not self.drag and self.chip_hover(e.x, e.y):
                return
            if self._vc_down is not None or self._vc_hover(e):
                return
            return self._hover(e)
        self._vc_set_hot(None)

    def _label(self, parent, text, **kw):
        return tk.Label(parent, text=text, bg=kw.pop('bg', PANEL), fg=kw.pop('fg', MUTED),
                        font=kw.pop('font', FONT), anchor='w', **kw)

    # ---------------------------------------------------------------- Toleranz (hc.offset, seit 0.136.0)
    # Nutzer 2026-12-12: "Tolleranz:", Textfeld "0,12mm" (Vorgabe), Knoepfe "+" "-" zwischen den Groessen und den Form-Parametern.
    # + / -: jedes Mass des gewaehlten Objekts um den Wert groesser/kleiner (Quader 20 -> 20,12 mm), jede Flaeche um die Haelfte;
    # Text und komplexe Formen: der Rand waechst bzw. schrumpft. Der getippte Wert gilt genau (nie gerundet), aber nur bis zum Beenden:
    # bei jedem Start steht wieder 0,15 mm da (Nutzer 2026-12-23).
    # Darunter "Block: X Y Z" (0.181.0, Nutzer: "Ist eines angekreuzt, wird bei X, Y oder Z keine toleranz angewendet") - gilt wie der Wert
    # nur bis zum Beenden; gemeint sind die Achsen der Arbeitsflaeche (hc.offset.own_block).
    _tol_wert = None                                   # getippter Wert dieser Sitzung
    TOL_TIP_PLUS = ('Objekt um die Toleranz vergrößern: jedes Maß wird um den Wert größer, die Oberfläche wandert rundum um die '
                    'Hälfte nach außen (Löcher im Objekt werden kleiner). Bei einem Loch-Objekt wird das Loch größer.')
    TOL_TIP_MINUS = ('Objekt um die Toleranz verkleinern: jedes Maß wird um den Wert kleiner, die Oberfläche wandert rundum um die '
                     'Hälfte nach innen (Löcher im Objekt werden größer). Bei einem Loch-Objekt wird das Loch kleiner.')
    TOL_TIP_FIELD = ('Toleranz in mm (genau auf 0.01 mm, z. B. 0.12 oder 0.15): um so viel ändert ein Druck auf + oder − jedes '
                     'Maß. Pfeiltasten: ±0.01 mm')
    TOL_TIP_BLOCK = ('Block: angekreuzte Achsen bekommen beim Druck auf + oder − keine Toleranz (z. B. Z ankreuzen: nur Breite und '
                     'Tiefe ändern sich, die Höhe bleibt genau gleich)')
    TOL_TIP_RESET = 'Toleranz des gewählten Objekts ganz entfernen: es bekommt genau die Maße zurück, die es ohne Toleranz hatte'

    def _tol_build(self, parent):
        # lila hinterlegt wie B/T/H/% in ihren Farben (Nutzer 2026-12-13: "Können wir bei Toleranz das ganze lila hinterlegen? Dann
        # steht es nicht so verloren da.") - Innenrand wie die Felder darueber, rechte Kante buendig mit dem Feld "%"
        tint = axis_tint(TOL_AXIS)
        box = tk.Frame(parent, bg=tint)
        box.pack(fill='x', padx=(0, 3), pady=(0, 6))
        row = tk.Frame(box, bg=tint, padx=3, pady=3)
        row.pack(fill='x')
        lb = self._label(row, 'Toleranz:', bg=tint, fg=self._axis_fg())
        lb.pack(side='left')
        lb.bind('<Enter>', lambda e: self.hint(self.TOL_TIP_FIELD))
        lb.bind('<Leave>', lambda e: self.hint(''))
        self.b_tol_minus = Btn(row, '−', lambda: self.cmd_tolerance(-1), self.TOL_TIP_MINUS, self, padx=10, pady=1,
                               font=FONT_B)
        self.b_tol_minus.pack(side='right')
        self.b_tol_plus = Btn(row, '+', lambda: self.cmd_tolerance(1), self.TOL_TIP_PLUS, self, padx=10, pady=1, font=FONT_B)
        self.b_tol_plus.pack(side='right', padx=(4, 3))
        self.tol_var = tk.StringVar(value=self._tol_text(self._tol_step()))
        e = tk.Entry(row, textvariable=self.tol_var, width=9, bg=PANEL2, fg=FG, insertbackground=FG, relief='flat',
                     highlightthickness=1, highlightbackground=LINE, highlightcolor=HONEY, font=FONT, justify='right')
        e.pack(side='right')
        e.bind('<Return>', lambda ev: (self._tol_commit(), self.canvas.focus_set()))
        e.bind('<KP_Enter>', lambda ev: (self._tol_commit(), self.canvas.focus_set()))
        e.bind('<FocusOut>', lambda ev: self._tol_commit())
        e.bind('<Escape>', lambda ev: (self.tol_var.set(self._tol_text(self._tol_step())), self.canvas.focus_set()))
        e.bind('<Up>', lambda ev: self._tol_nudge(1))
        e.bind('<Down>', lambda ev: self._tol_nudge(-1))
        e.bind('<Enter>', lambda ev: self.hint(self.TOL_TIP_FIELD))
        e.bind('<Leave>', lambda ev: self.hint(''))
        self.tol_entry = e
        row2 = tk.Frame(box, bg=tint, padx=3)
        row2.pack(fill='x', pady=(0, 3))
        lb2 = self._label(row2, 'Block:', bg=tint, fg=self._axis_fg())
        lb2.pack(side='left')
        self.tol_block, self.tol_block_cb = [], []
        for ax in (2, 1, 0):                                        # (rechtsbuendig wie das Feld und die Knoepfe darueber)
            v = tk.BooleanVar(value=False)
            cb = tk.Checkbutton(row2, text='XYZ'[ax], variable=v, bg=tint, fg=self._axis_fg(), selectcolor=PANEL2, activebackground=tint,
                                activeforeground=FG, font=FONT, anchor='w', bd=0, highlightthickness=0, padx=2, pady=0)
            cb.pack(side='right', padx=(10, 0))
            self.tol_block.insert(0, v)
            self.tol_block_cb.insert(0, cb)
        for w_ in [lb2] + self.tol_block_cb:
            w_.bind('<Enter>', lambda ev: self.hint(self.TOL_TIP_BLOCK))
            w_.bind('<Leave>', lambda ev: self.hint(''))
        row3 = tk.Frame(box, bg=tint, padx=3)
        row3.pack(fill='x', pady=(0, 3))
        self.b_tol_reset = Btn(row3, 'Zurücksetzen', self.cmd_tol_reset, self.TOL_TIP_RESET, self, padx=10, pady=1)
        self.b_tol_reset.pack(side='right')
        self.tol_total = self._label(row3, '', bg=tint, fg=self._axis_fg())       # ganze Toleranz des gewaehlten Objekts
        self.tol_total.pack(side='left')
        self._tol_tint = (row, lb, box, row2, lb2, row3, self.tol_total) + tuple(self.tol_block_cb)       # Design hell/dunkel: _retint faerbt mit um
        self._tol_show()

    def _tol_show(self):
        """Zeile unter den Kreuzen: wie viel Toleranz das gewaehlte Objekt insgesamt hat; der Knopf ist blass, wenn es nichts zurueckzusetzen gibt"""
        from . import offset as _of
        t = [_of.total(o) for o in self.sel if o.kind != 'image']
        has = [q for q in t if any(q)]

        def z(v):
            return ('+' if v > 0 else '−' if v < 0 else '') + _of._de(abs(v), 3 if abs(v * 100 - round(v * 100)) > 1e-4 else 2)
        if not has:
            txt = ''
        elif len(t) > 1 and any(max(abs(a - b) for a, b in zip(q, t[0])) > 1e-6 for q in t):
            txt = 'Gesamt: verschieden'
        elif max(t[0]) - min(t[0]) < 1e-6:
            txt = T('Gesamt: %s mm') % z(t[0][0])
        else:
            txt = T('Gesamt: %s') % ' / '.join(z(v) for v in t[0])
        self.tol_total.configure(text=txt)
        self.b_tol_reset.configure(fg=FG if has else blend(FG, axis_tint(TOL_AXIS), 0.6))

    def cmd_tol_reset(self):
        """Knopf "Zuruecksetzen" (0.181.0, Nutzer: "dann müsste man nicht kompliziert zurückrechnen"): Toleranz der Auswahl ganz entfernen"""
        from . import offset as _of
        if not self.sel:
            self.nein('Erst ein Objekt wählen')
            return
        objs = [o for o in self.sel if not o.locked and any(_of.total(o))]
        if not objs:
            self.nein('Gesperrte Objekte werden nicht geändert' if any(o.locked and any(_of.total(o)) for o in self.sel) else
                      'Hier gibt es keine Toleranz zum Zurücksetzen')
            return
        self.push_undo()
        for o in objs:
            _of.reset(o)
        self._sync_panel()
        self.request_redraw()
        if len(objs) == 1:
            self.hint(T('Toleranz zurückgesetzt: wieder %s mm') % ' × '.join(_of._de(round(v, 3)) for v in _of.actual_size(objs[0])))
        else:
            self.hint(T('Toleranz von %d Objekten zurückgesetzt') % len(objs))

    def _tol_step(self):
        from . import offset as _of
        return _of.DEFAULT_STEP if self._tol_wert is None else self._tol_wert

    def _tol_text(self, v):
        from . import offset as _of
        return '%s mm' % _of._de(v)

    @staticmethod
    def _tol_parse(txt):
        t = (txt or '').strip().lower().replace('mm', '').replace(' ', '').replace(',', '.')
        return float(t)

    def _tol_commit(self, quiet=False):
        """Wert aus dem Feld uebernehmen (genau wie getippt, nur auf 1e-6 mm), bis zum Beenden merken und schoen anzeigen. -> Wert; None:
        zu klein (die Biene erklaert es, der alte Wert steht wieder im Feld - angewendet wird dann nichts)"""
        from . import offset as _of
        old = self._tol_step()
        try:
            v = self._tol_parse(self.tol_var.get())
        except ValueError:
            if not quiet:
                self.nein('Toleranz: bitte eine Zahl in mm eingeben, z. B. 0.12')
            self.tol_var.set(self._tol_text(old))
            return old
        v = round(v, 6)
        if not v >= _of.STEP_MIN - 1e-9:
            self.tol_var.set(self._tol_text(old))
            self._tol_zu_klein(v, old)
            return None
        if v > _of.STEP_MAX:
            v = _of.STEP_MAX
            self.hint(T('Größte Toleranz: %s mm') % _of._de(_of.STEP_MAX))
        self._tol_wert = v
        self.tol_var.set(self._tol_text(v))
        return v

    def _tol_zu_klein(self, v, old):
        """Nutzer 2026-12-25: "zu kleine toleranzen blockieren mit einem freundlichen hinweis" - Karte mit der Biene direkt am Feld"""
        from . import offset as _of, blase
        mi = _of._de(_of.STEP_MIN)
        self.hint(T('Kleinste Toleranz: %s mm') % mi)
        e = self.tol_entry
        blase.zeige(self, 'Diese Toleranz ist zu klein' if v > 0 else 'Die Toleranz muss größer als 0 sein',
                    T('So feine Unterschiede kann kein 3D-Drucker drucken. Möglich ist alles ab %s mm.') % mi if v > 0 else
                    T('Möglich ist alles ab %s mm. Kleiner machen geht mit dem Knopf −.') % mi,
                    (T('Im Feld steht jetzt wieder %s mm, am Objekt hat sich nichts geändert.') % _of._de(old),
                     'Damit Teile gut ineinander passen, haben sich 0.15 mm bewährt.'),
                    e.winfo_rootx(), e.winfo_rooty() + e.winfo_height() // 2)

    def _tol_nudge(self, direction):
        from . import offset as _of
        try:
            v = self._tol_parse(self.tol_var.get())
        except ValueError:
            v = self._tol_step()
        v = round(max(_of.STEP_MIN, min(_of.STEP_MAX, v + 0.01 * direction)), 6)
        self.tol_var.set(self._tol_text(v))
        self._tol_commit()
        return 'break'

    def cmd_tolerance(self, sign):
        """Knopf + (sign 1) oder - (sign -1): Toleranz auf alle gewaehlten Objekte (hc.offset.apply). Erst an Kopien gerechnet
        (grosse Netze mit Fortschritt und Abbrechen) - schlaegt etwas fehl, bleibt das Objekt unveraendert."""
        from . import offset as _of, busy
        step = self._tol_commit(quiet=True)
        if step is None:                                          # zu klein: Hinweis steht schon da, nichts anwenden
            return
        step *= 1 if sign > 0 else -1
        if not self.sel:
            self.nein('Erst ein Objekt wählen, dann + oder − drücken')
            return
        objs = [o for o in self.sel if not o.locked and o.kind != 'image']
        if not objs:
            self.nein('Gesperrte Objekte und Bild-Ebenen bekommen keine Toleranz')
            return
        block = tuple(bool(v.get()) for v in self.tol_block)
        if all(block):
            self.nein('X, Y und Z sind alle angekreuzt - so ändert die Toleranz nichts')
            return
        heavy = sum(len(o._base_unoffset() or ()) for o in objs if not _of.exact_size_kind(o, _of.own_block(o, block))) > _of.HEAVY
        ok, failed = [], []
        if heavy:
            self._busy_begin()
            busy.tick(0.0, 'Toleranz wird berechnet ...', force=True)
        else:
            self.configure(cursor='watch')
            self.update_idletasks()
        try:
            for o in objs:
                c = o.clone()                                  # erst an einer Kopie (teilt das Netz: das Ergebnis bleibt im Speicher)
                try:
                    _of.apply(c, step, block)
                    ok.append(o)
                except _of.OffsetError as ex:
                    failed.append('%s: %s' % (o.name, T(str(ex))))
        except busy.Cancelled:
            self.hint('Toleranz abgebrochen - nichts geändert')
            return
        finally:
            if heavy:
                self._busy_end()
            else:
                self.configure(cursor='')
        res = None
        if ok:
            self.push_undo()
            for o in ok:
                r = _of.apply(o, step, block)
                res = res or r
        if failed:
            messagebox.showwarning(T('Toleranz'), '\n'.join(failed), parent=self)
        if not ok:
            self.hint('Toleranz nicht geändert')
            return
        self._sync_panel()
        self.request_redraw()
        if len(ok) == 1:
            self.hint(_of.note(res))
        else:
            self.hint(T('Toleranz %s mm auf %d Objekte') % (('+' if step > 0 else '−') + _of._de(abs(step)), len(ok)))

    def _tol_prepare(self, objs, cancellable=True):
        """Nach einer Aenderung: Toleranz-Netze gleich hier rechnen - kleine sofort (Fehler als Hinweis), grosse mit Fortschritt
        (sonst rechnet die Ansicht ohne Anzeige, Evoli ~10 s). cancellable: mit "Abbrechen", das die letzte Aenderung
        zuruecknimmt (Groesse eingetippt, Griff losgelassen ...). -> False, wenn abgebrochen wurde."""
        from . import offset as _of, busy
        if busy.active():
            return True
        for o in objs:
            if _of.offs(o) and not _of.cached(o) and not _of.pending(o):
                try:
                    _of._strict(o)
                    o.touch()
                except _of.OffsetError as ex:
                    self.hint(T(str(ex)))
        todo = [o for o in objs if _of.pending(o)]
        if not todo:
            return True
        if cancellable:
            self._busy_begin()
        else:
            busy.begin(self._busy_show, cancellable=False)
            self._busy_show(0.0, 'Toleranz wird berechnet ...', 0.0)
        busy.tick(0.0, 'Toleranz wird berechnet ...', force=True)
        try:
            for o in todo:
                try:
                    _of._strict(o)
                except _of.OffsetError as ex:
                    self.hint(T(str(ex)))
        except busy.Cancelled:
            self._busy_end()
            if not cancellable:
                return True
            self.cmd_undo()
            if len(self.sel) == 1:
                # auch das Feld mit dem Fokus zuruecksetzen - sonst schreibt "Fokus verlassen" den getippten Wert gleich wieder
                # hinein und die Rechnung beginnt von vorn (im Test gefunden)
                o_ = self.sel[0]
                for k_, v_ in zip(('w', 'd', 'h'), _of.actual_size(o_)):
                    self.var[k_].set(fmt(v_))
                self.var['pct'].set(fmt(round(self._pct_now(o_), 2)))
            self.hint('Toleranz abgebrochen - Größe zurückgenommen')
            return False
        self._busy_end()
        for o in todo:
            o.touch()                               # (waehrend der Rechnung ohne Toleranz gezeichnet: Huelle/Anzeige neu)
        return True

    def _entry(self, parent, key, width=7):
        v = tk.StringVar()
        e = tk.Entry(parent, textvariable=v, width=width, bg=PANEL2, fg=FG, insertbackground=FG,
                     relief='flat', highlightthickness=1, highlightbackground=LINE,
                     highlightcolor=HONEY, font=FONT, disabledbackground=PANEL,
                     disabledforeground=MUTED, justify='right')
        e.bind('<Return>', lambda ev, k=key: (self._commit_field(k), self.canvas.focus_set()))
        e.bind('<KP_Enter>', lambda ev, k=key: (self._commit_field(k), self.canvas.focus_set()))
        e.bind('<FocusOut>', lambda ev, k=key: self._commit_field(k))
        e.bind('<Escape>', lambda ev: (self._sync_panel(), self.canvas.focus_set()))
        if key != 'name':
            e.bind('<Up>', lambda ev, k=key: self._nudge_field(k, 1))
            e.bind('<Down>', lambda ev, k=key: self._nudge_field(k, -1))
        self.var[key] = v
        self.ent[key] = e
        return e

    def _rot_wheel_axis(self):
        """(Achse, Delta in Grad oder None, Startwinkel) des Drehrads: beim Ziehen eines Drehpfeils oder beim Darueberfahren."""
        dr = self.drag
        if dr and dr.get('mode') == 'handle' and dr.get('name') in ('rx', 'ry', 'rz') and 'ax' in dr:
            return dr['ax'], dr.get('delta', 0.0), dr.get('a0', 0.0)
        if self._ang_entry and not dr:
            return self._ang_entry[1], None, None            # beim Eintippen der Gradzahl bleibt das Rad sichtbar
        if self._rot_hover is not None and not dr:
            return self._rot_hover, None, None
        return None

    def _wheel_top(self, ax, o):
        """Winkel im Drehrad der Achse ax, der auf dem Bildschirm oben liegt (dort steht 0 Grad)."""
        cx, cy, cz = o.pos
        R = self._wheel_R0(o)
        best, by = 0.0, None
        for k in range(144):
            a = 2 * math.pi * k / 144.0
            ca, sa = math.cos(a), math.sin(a)
            q = (cx, cy + R * ca, cz + R * sa) if ax == 0 else ((cx + R * sa, cy, cz + R * ca) if ax == 1 else (cx + R * ca, cy + R * sa, cz))
            pr = self.cam.project(q)
            if pr is not None and (by is None or pr[1] < by):
                best, by = a, pr[1]
        return best

    def _wheel_target(self):
        """Das Objekt, dessen Drehrad in diesem Bild zu sehen ist (dieselben Bedingungen wie in _draw_selection), sonst None."""
        if self._rot_wheel_axis() is None:
            return None
        if (self.mirror is not None and not self._mirror_busy()) or self.align or self.selr or self.bend or self.dock is not None or self.dupl is not None:
            return None
        if self.tbend is not None or self.tfit is not None or self.place:
            return None
        sel = self.sel
        if len(sel) != 1 or sel[0].locked:
            return None
        return sel[0]

    def _rot_wheel_geo(self, o):
        """Drehrad wie in Tinkercad als Bildpunkt-Geometrie: durchsichtiger, segmentierter Ring (inneres Rad = feste Grad-Stufen)
        mit duenner Aussenlinie (aeusseres Rad = feine Einstellung) in der Drehebene um das Objekt; beim Ziehen Winkelkeil und
        Skala. -> dict oder None. Gerechnet VOR dem Zeichnen der Ansicht: die Grafikkarte zeichnet das Rad mit ins Bild."""
        info = self._rot_wheel_axis()
        if info is None:
            return None
        ax, delta, a0 = info
        cam = self.cam
        cx, cy, cz = o.pos
        dr = self.drag
        # 0 Grad ist IMMER oben am Rad (wie Tinkercad/layerling) - Segmente, Skala, Winkelkeil und Gradzahl beginnen dort
        a0 = self._wheel_top(ax, o)
        R0 = dr['R0'] if (dr and dr.get('mode') == 'handle' and 'R0' in dr) else self._wheel_R0(o)
        r_in, r_out, r_thin = R0, R0 * WHEEL_BAND, R0 * 1.34
        col = tuple(int(AXIS_COL[ax][k:k + 2], 16) for k in (1, 3, 5))

        def pt(a, r):
            ca, sa = math.cos(a), math.sin(a)
            if ax == 0:
                return (cx, cy + r * ca, cz + r * sa)
            if ax == 1:
                return (cx + r * sa, cy, cz + r * ca)
            return (cx + r * ca, cy + r * sa, cz)

        def proj(a, r):
            q = cam.project(pt(a, r))
            return None if q is None else (q[0], q[1])

        n = WHEEL_SEGMENTS
        sub_ = 4
        bands = []
        for k in range(n):
            arc_in = [proj(a0 + 2 * math.pi * (k + s_ / sub_) / n, r_in) for s_ in range(sub_ + 1)]
            arc_out = [proj(a0 + 2 * math.pi * (k + s_ / sub_) / n, r_out) for s_ in range(sub_, -1, -1)]
            poly = arc_in + arc_out
            if None not in poly:
                bands.append(poly)
        ring_in = [proj(a0 + 2 * math.pi * k / (n * sub_), r_in) for k in range(n * sub_)]
        ring_out = [proj(a0 + 2 * math.pi * k / (n * sub_), r_out) for k in range(n * sub_)]
        radial = [(proj(a0 + 2 * math.pi * k / n, r_in), proj(a0 + 2 * math.pi * k / n, r_out)) for k in range(n)]
        thin = [proj(2 * math.pi * k / 96, r_thin) for k in range(97)]
        thin = thin if None not in thin else None
        fan = None
        lines = []
        ticks = []
        step = dr.get('step', 0.0) if (dr and dr.get('mode') == 'handle') else 0.0
        if dr and dr.get('mode') == 'handle' and delta is not None:
            # Skala: feste Stufen -> Striche an der Aussenkante des Bands (alle 22.5 Grad, laenger bei 90 Grad);
            # feines Rad -> Teilstriche um den aktuellen Winkel (je 1 Grad, laenger bei 5 und 10 Grad, bei 0.1 Grad-Zone je 0.5)
            disp_ = dr.get('disp', 0.0)
            sg = dr.get('sgn', 1)
            if step and step >= 22.0:
                for k in range(n):
                    ang = a0 + 2 * math.pi * k / n
                    q0, q1 = proj(ang, r_out), proj(ang, r_out + (r_thin - r_out) * (1.0 if k % 4 == 0 else 0.55))
                    if q0 and q1:
                        ticks.append((q0, q1, 2 if k % 4 == 0 else 1))
            else:
                fine = step < 0.5 and step > 0
                unit = 0.5 if fine else 1.0
                cnt = int(45 / unit)
                base = round(disp_ / unit) * unit
                for j in range(-cnt, cnt + 1):
                    deg = base + j * unit                      # angezeigter Winkel (0 = Stelle, an der angefasst wurde)
                    major = abs(deg / 10.0 - round(deg / 10.0)) < 1e-6
                    mid = abs(deg / 5.0 - round(deg / 5.0)) < 1e-6
                    ln = 1.0 if major else (0.7 if mid else 0.4)
                    ap = a0 + math.radians(sg * deg)
                    q0, q1 = proj(ap, r_out), proj(ap, r_out + (r_thin - r_out) * ln)
                    if q0 and q1:
                        ticks.append((q0, q1, 2 if major else 1))
        if delta is not None and abs(delta) > 1e-9:
            steps = max(2, int(abs(delta) / 3) + 1)
            f = [proj(a0, 0.0)] + [proj(a0 + math.radians(delta) * k / steps, r_out) for k in range(steps + 1)]
            fan = f if None not in f else None
            for a in (a0, a0 + math.radians(delta)):
                p0, p1 = proj(a, 0.0), proj(a, r_thin)
                if p0 and p1:
                    lines.append((p0, p1))
        top = min((proj(2 * math.pi * k / 72, r_thin) for k in range(72)), key=lambda q: q[1] if q else 1e18)
        return dict(ax=ax, col=col, bands=bands, thin=thin, ticks=ticks, fan=fan, lines=lines, top=top,
                    ring_in=ring_in if None not in ring_in else None, ring_out=ring_out if None not in ring_out else None,
                    radial=[q for q in radial if None not in q])

    @staticmethod
    def _wheel_tris(geo):
        """Drehrad (aus _rot_wheel_geo) als Dreiecke in Bildpunkten mit Farbe und Deckkraft fuer die Grafikkarte
        (GPURenderer.overlay). Linien werden zu schmalen Streifen; Kreise und Bogen ohne Ueberlappung an den Knicken (Gehrung),
        damit durchsichtige Linien dort nicht dunkler werden. Gleiche Farben und Deckkraft wie der fruehere Weg ueber PIL."""
        import numpy as _np
        tri, colr = [], []

        def add(T, rgba):
            if T is not None and len(T):
                tri.append(_np.asarray(T, dtype=_np.float32).reshape(-1, 3, 2))
                colr.append(_np.repeat(_np.asarray([rgba], dtype=_np.float32), len(tri[-1]), axis=0))

        def strip(pts, w, closed):
            P = _np.asarray(pts, dtype=_np.float64).reshape(-1, 2)
            if len(P) > 1:
                keep = _np.ones(len(P), dtype=bool)
                keep[1:] = _np.linalg.norm(_np.diff(P, axis=0), axis=1) > 1e-6
                P = P[keep]
            if closed and len(P) > 2 and _np.linalg.norm(P[0] - P[-1]) < 1e-6:
                P = P[:-1]
            m = len(P)
            if m < 2:
                return None
            if closed:
                d_in, d_out = P - _np.roll(P, 1, axis=0), _np.roll(P, -1, axis=0) - P
            else:
                d_out = _np.vstack([P[1:] - P[:-1], P[-1:] - P[-2:-1]])
                d_in = _np.vstack([P[1:2] - P[0:1], P[1:] - P[:-1]])

            def unit(v):
                ln = _np.linalg.norm(v, axis=1, keepdims=True)
                return v / _np.where(ln > 1e-12, ln, 1.0)
            n1 = unit(d_in)[:, ::-1] * _np.array([-1.0, 1.0])
            n2 = unit(d_out)[:, ::-1] * _np.array([-1.0, 1.0])
            mt = unit(n1 + n2)
            c = _np.maximum((mt * n2).sum(1), 0.35)
            off = mt * (0.5 * w / c)[:, None]
            L_, R_ = P + off, P - off
            idx = _np.arange(m if closed else m - 1)
            j = (idx + 1) % m
            return _np.concatenate([_np.stack([L_[idx], R_[idx], R_[j]], axis=1), _np.stack([L_[idx], R_[j], L_[j]], axis=1)])

        def seg(p0, p1, w):
            return strip([p0, p1], w, False)

        col = geo['col']
        cf = tuple(v / 255.0 for v in col)
        sub_ = 4
        for poly in geo['bands']:                                # inneres Rad: durchsichtige Flaechen
            k = len(poly) // 2
            A_, B_ = poly[:k], poly[k:][::-1]
            T = []
            for s_ in range(min(sub_, k - 1)):
                T.append((A_[s_], A_[s_ + 1], B_[s_ + 1]))
                T.append((A_[s_], B_[s_ + 1], B_[s_]))
            add(T, cf + (70 / 255.0,))
        if geo['ring_in'] is not None and geo['ring_out'] is not None:
            add(strip(geo['ring_in'], 1.0, True), cf + (190 / 255.0,))      # Rand und Segmentlinien je einmal
            add(strip(geo['ring_out'], 1.0, True), cf + (190 / 255.0,))
            rd_ = geo['radial']
            if rd_:
                A_ = _np.asarray([q[0] for q in rd_], dtype=_np.float64)
                B_ = _np.asarray([q[1] for q in rd_], dtype=_np.float64)
                d_ = B_ - A_
                ln_ = _np.linalg.norm(d_, axis=1, keepdims=True)
                ok_ = ln_[:, 0] > 1e-9
                if ok_.any():
                    A_, B_, d_, ln_ = A_[ok_], B_[ok_], d_[ok_], ln_[ok_]
                    nrm = (d_ / ln_)[:, ::-1] * _np.array([-0.5, 0.5])
                    add(_np.concatenate([_np.stack([A_ + nrm, A_ - nrm, B_ - nrm], 1), _np.stack([A_ + nrm, B_ - nrm, B_ + nrm], 1)]),
                        cf + (190 / 255.0,))
        else:
            for poly in geo['bands']:
                add(strip(poly, 1.0, True), cf + (190 / 255.0,))
        if geo['thin']:
            add(strip(geo['thin'], 1.0, True), cf + (200 / 255.0,))         # aeusseres Rad
        tk_ = geo['ticks']                                                # Skala: alle Striche in einem Zug
        if tk_:
            A_ = _np.asarray([q[0] for q in tk_], dtype=_np.float64)
            B_ = _np.asarray([q[1] for q in tk_], dtype=_np.float64)
            hw = 0.5 * _np.asarray([q[2] for q in tk_], dtype=_np.float64)[:, None]
            d_ = B_ - A_
            ln_ = _np.linalg.norm(d_, axis=1, keepdims=True)
            ok_ = ln_[:, 0] > 1e-9
            if ok_.any():
                A_, B_, hw, d_, ln_ = A_[ok_], B_[ok_], hw[ok_], d_[ok_], ln_[ok_]
                nrm = (d_ / ln_)[:, ::-1] * _np.array([-1.0, 1.0]) * hw
                add(_np.concatenate([_np.stack([A_ + nrm, A_ - nrm, B_ - nrm], 1), _np.stack([A_ + nrm, B_ - nrm, B_ + nrm], 1)]),
                    cf + (230 / 255.0,))
        if geo['fan']:
            f = geo['fan']
            add([(f[0], f[i], f[i + 1]) for i in range(1, len(f) - 1)], (1.0, 138 / 255.0, 76 / 255.0, 150 / 255.0))
        for p0, p1 in geo['lines']:
            add(seg(p0, p1, 2.0), (1.0, 138 / 255.0, 76 / 255.0, 1.0))
        if not tri:
            return None
        return _np.concatenate(tri), _np.concatenate(colr)

    def _wheel_pil(self, geo):
        """Ersatzweg ohne Grafikkarte: Drehrad als durchsichtiges Tk-Bild (PIL, doppelt aufgeloest und verkleinert)."""
        from PIL import Image, ImageDraw
        c = self.canvas
        col = geo['col']
        bands, thin, fan, lines, ticks = geo['bands'], geo['thin'], geo['fan'], geo['lines'], geo['ticks']
        W, H = max(2, c.winfo_width()), max(2, c.winfo_height())
        pts_all = ([q for poly in bands for q in poly] + (thin or []) + (fan or []) + [q for ln in lines for q in ln] +
                   [q for t in ticks for q in t[:2]])
        if not pts_all:
            return
        x0 = max(0, int(min(q[0] for q in pts_all)) - 4)
        y0 = max(0, int(min(q[1] for q in pts_all)) - 4)
        x1 = min(W, int(max(q[0] for q in pts_all)) + 5)
        y1 = min(H, int(max(q[1] for q in pts_all)) + 5)
        if x1 <= x0 or y1 <= y0:
            return
        SS = 2
        layer = Image.new('RGBA', ((x1 - x0) * SS, (y1 - y0) * SS), (0, 0, 0, 0))
        dw = ImageDraw.Draw(layer)

        def T_(poly):
            return [((q[0] - x0) * SS, (q[1] - y0) * SS) for q in poly]
        for poly in bands:                       # inneres Rad: durchsichtig, Segmentlinien
            tp = T_(poly)
            dw.polygon(tp, fill=col + (70,))
            dw.line(tp + [tp[0]], fill=col + (190,), width=SS)
        if thin:
            dw.line(T_(thin), fill=col + (200,), width=SS)       # aeusseres Rad
        for q0, q1, wd in ticks:                                   # Skala
            dw.line(T_([q0, q1]), fill=col + (230,), width=wd * SS)
        if fan:
            dw.polygon(T_(fan), fill=(255, 138, 76, 150))
        for p0, p1 in lines:
            dw.line(T_([p0, p1]), fill=(255, 138, 76, 255), width=2 * SS)
        layer = layer.resize((x1 - x0, y1 - y0), Image.LANCZOS)
        self._wheel_photo = render.ImageTk.PhotoImage(layer)
        c.create_image(x0, y0, anchor='nw', image=self._wheel_photo, tags='rotwheel')

    def _draw_rot_wheel(self, o):
        """Drehrad: Ring (normalerweise schon von der Grafikkarte ins Bild gezeichnet, siehe _redraw_main) und Gradzahl oben.
        Seit 0.109.1: frueher wurde der Ring je Bild als durchsichtiges Tk-Bild angelegt - gemessen 45 bis 150 ms je Bild beim
        Drehen (bei schraeg gesehenem Ring am meisten), das Programm hakte. Ohne Grafikkarte bleibt dieser Weg (_wheel_pil)."""
        wg = getattr(self, '_wheel_gpu', None)
        on_gpu = wg is not None and wg[0] is o
        geo = wg[1] if on_gpu else self._rot_wheel_geo(o)
        if geo is None:
            return
        c = self.canvas
        dr = self.drag
        if not on_gpu:
            self._wheel_pil(geo)
        # Gradzahl oben am Ring
        top = geo['top']
        if top:
            self._wheel_label = (top[0], top[1] - 22)
            shown = dr.get('disp', 0.0) if (dr and dr.get('mode') == 'handle') else 0.0
            if not self._ang_entry or dr:
                txt = '%s°' % ('%+g' % round(shown, 2) if shown else '0')
                t = c.create_text(top[0], top[1] - 22, text=txt, fill='#1f2430', font=FONT_B, tags=('rotwheel', 'rotlabel'))
                bx0, by0, bx1, by1 = c.bbox(t)
                r_ = c.create_rectangle(bx0 - 8, by0 - 3, bx1 + 8, by1 + 3, fill='#ffffff', outline='#9aa3b2', tags=('rotwheel', 'rotlabel'))
                c.tag_lower(r_, t)
        for nm in ('h:rx', 'h:ry', 'h:rz'):                  # Pfeile liegen ueber dem Rad (Rad ueber dem Modell)
            c.tag_raise(nm)

    def _font_combo(self, parent, key):
        """Schrift: aktueller Name + Knopf "Schriftauswahl ..." (Fenster mit allen installierten Schriften als Vorschau)."""
        fr = tk.Frame(parent, bg=PANEL)
        v = tk.StringVar()
        lab = tk.Label(fr, textvariable=v, bg=PANEL2, fg=FG, font=FONT, anchor='w', padx=6, pady=3,
                       highlightthickness=1, highlightbackground=LINE)
        lab.pack(fill='x')
        Btn(fr, 'Schriftauswahl ...', self.cmd_font_picker,
            'Fenster mit allen installierten Schriften öffnen (Vorschau mit deinem Text), Klick wählt die Schrift', self,
            padx=7).pack(fill='x', pady=(3, 0))
        self.var[key] = v
        self.ent[key] = lab
        return fr

    def cmd_font_picker(self):
        if len(self.sel) != 1 or self.sel[0].kind != 'text':
            return
        from . import textgen
        from .fontpicker import FontPicker
        o = self.sel[0]
        cur = textgen.display_name(o.params.get('font', 'arial'))

        def pick(name):
            self.var['p_font'].set(name)
            self._commit_field('p_font')
        FontPicker(self, o.params.get('text', 'Honey'), cur, pick)

    @staticmethod
    def _axis_fg():
        """Schrift der Beschriftungen auf Achsentoenung (X/Y/Z, B/T/H, %, Toleranz): wie bisher MUTED, im Aero-Design dunkler
        (#2f5373, >= 4,5:1 auf allen Toenungen - MUTED lag dort bei 3,8-4,2:1)."""
        return AERO_AXIS_FG if aero.ACTIVE else MUTED

    def _retint(self):
        """Achsenfarben-Hintergruende der X/Y/Z-Felder neu setzen (Design gewechselt)."""
        for cell, lab, i in getattr(self, '_axis_cells', []):
            try:
                cell.configure(bg=axis_tint(i))
                lab.configure(bg=axis_tint(i), fg=self._axis_fg())
            except tk.TclError:
                pass
        tt = getattr(self, '_tol_tint', ())
        for w_ in tt:                                                # Toleranz-Zeile (lila): Rahmen und Beschriftung
            try:
                w_.configure(bg=axis_tint(TOL_AXIS))
            except tk.TclError:
                pass
        for w_ in tt:
            try:
                if isinstance(w_, tk.Checkbutton):
                    w_.configure(fg=self._axis_fg(), activeforeground=FG, activebackground=axis_tint(TOL_AXIS), selectcolor=PANEL2)
                elif isinstance(w_, tk.Label):
                    w_.configure(fg=self._axis_fg())
            except tk.TclError:
                pass
        if tt:
            self._tol_show()                                         # Schrift auf "Zuruecksetzen" (blass oder nicht) passend zum Design
        for sec_ in getattr(self, 'sec', {}).values():
            sec_.retint()
        chip_bg = '#f5a623' if THEME_NAME == 'dark' else '#f7c873'
        for w, kind in getattr(self, '_help_tint', []):          # Kurzhilfe: Chips, Balken, Punkte im Honig des Designs
            try:
                if kind == 'chip':
                    w.configure(bg=chip_bg, fg='#1b1d23')
                    if aero.ACTIVE:
                        aero.pill(w, 'honey')
                    else:
                        aero.unshow(w)
                elif kind == 'bar':
                    w.configure(bg=chip_bg)
                else:
                    w.configure(fg=chip_bg)
            except tk.TclError:
                pass

    def _build_help(self, parent):
        """Kurzhilfe (leeres Eigenschaften-Feld): Abschnitte als Karten, Tasten/Griffe als honigfarbene Chips, knapper Text."""
        h = HELP_ITEMS['en' if i18n.LANG == 'en' else 'de']
        chip_bg = '#f5a623' if THEME_NAME == 'dark' else '#f7c873'
        chip_fg = '#1b1d23'
        tint = self._help_tint = []                      # (Widget, 'chip' | 'bar' | 'dot'): Farben haengen am Design (_retint)
        box = tk.Frame(parent, bg=PANEL)
        box.pack(fill='x', anchor='n', padx=10)
        wraps = []                                       # (Label, Abzug in px): Umbruch folgt der Feldbreite (UI-Groesse!)
        rowl = []                                        # (Text, Taste): Zeilen der Karten brechen um statt abgeschnitten (0.162.0)
        lb = tk.Label(box, text=h['intro'], bg=PANEL, fg=MUTED, font=FONT, anchor='w', justify='left')
        lb.pack(fill='x', pady=(0, 5))
        wraps.append((lb, 4))
        for title, rows in h['sections']:
            card = tk.Frame(box, bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
            card.pack(fill='x', pady=(0, 6))
            head = tk.Frame(card, bg=PANEL2)
            head.pack(fill='x', padx=8, pady=(5, 2))
            bar = tk.Frame(head, bg=chip_bg, width=px(self, 4), height=px(self, 14))
            bar.pack(side='left', padx=(0, 6))
            tint.append((bar, 'bar'))
            tk.Label(head, text=title, bg=PANEL2, fg=ACCTXT, font=FONT_B, anchor='w').pack(side='left')
            grid = tk.Frame(card, bg=PANEL2)
            grid.pack(fill='x', padx=8, pady=(0, 5))
            grid.columnconfigure(1, weight=1)
            for i, (key, txt) in enumerate(rows):
                kl = tk.Label(grid, text=key, bg=chip_bg, fg=chip_fg, font=('Segoe UI', 8, 'bold'), padx=5, pady=0, bd=0)
                kl.grid(row=i, column=0, sticky='w', pady=1)
                tint.append((kl, 'chip'))
                if aero.ACTIVE:                          # Aero: Tasten als kleines gelbes Gel
                    aero.pill(kl, 'honey')
                tl = tk.Label(grid, text=txt, bg=PANEL2, fg=FG, font=FONT, anchor='w', justify='left', pady=0, bd=0)
                tl.grid(row=i, column=1, sticky='w', padx=(8, 0), pady=1)
                rowl.append((tl, grid))
        for t_ in h['tips']:
            row = tk.Frame(box, bg=PANEL)
            row.pack(fill='x', pady=1)
            dot = tk.Label(row, text='●', bg=PANEL, fg=chip_bg, font=('Segoe UI', 7))
            dot.pack(side='left', anchor='n', pady=(3, 0))
            tint.append((dot, 'dot'))
            lb = tk.Label(row, text=t_, bg=PANEL, fg=MUTED, font=FONT, anchor='w', justify='left')
            lb.pack(side='left', padx=(6, 0))
            wraps.append((lb, 26))

        def fit(e):
            for lb_, sub in wraps:
                try:
                    lb_.configure(wraplength=max(120, e.width - sub))
                except tk.TclError:
                    pass
            for tl_, gr_ in rowl:                        # Karte: 2 x 8 px Rand, 1 px Linie, 8 px Abstand zur breitesten Taste
                try:
                    keyw = max(c_.winfo_reqwidth() for c_ in gr_.grid_slaves(column=0))
                    tl_.configure(wraplength=max(80, e.width - keyw - 30))
                except (tk.TclError, ValueError):
                    pass
        box.bind('<Configure>', fit)

    # ---- Schieberegler der Eigenschaften-Felder
    SLIDE_STEP = {'f_tw': 1.0, 's_sp': 0.1, 's_dp': 0.05, 'sl_cur': 1.0, 'sl_sc': 1.0, 'na_cur': 1.0, 'na_st': 1.0, 'sl_end': 0.1, 'sl_sd': 0.1, 'na_end': 0.1}
    SLIDE_ON_RELEASE = ('s_sp', 's_dp')                 # Relief: erst beim Loslassen rechnen (dauert bis ~1 s)

    def _slide_begin(self, key):
        self._slide_drag = dict(key=key, pushed=False, after=None, dirty=False)
        from . import offset as _of, roundfeat
        if any(_of.offs(o) for o in self.sel):
            # Toleranz (hc.offset): grosse Netze waehrend des Ziehens ohne Toleranz zeigen (jeder Schritt muesste sie sonst neu
            # rechnen, Evoli: 8 s je Schritt) - beim Loslassen einmal mit Fortschritt (_slide_end)
            roundfeat.PREVIEW = True
            self._slide_drag['tol'] = True

    def _slide(self, key, v):
        if getattr(self, '_slide_sync', False) or key not in self.var:
            return
        st = self.SLIDE_STEP.get(key, 0.5)
        val = round(float(v) / st) * st
        txt = fmt(round(val, 3))
        if self.var[key].get() == txt:
            return
        self.var[key].set(txt)
        d = getattr(self, '_slide_drag', None)
        if d is None or d['key'] != key:
            d = self._slide_drag = dict(key=key, pushed=False, after=None, dirty=False)
        d['dirty'] = True
        if key in self.SLIDE_ON_RELEASE:
            return
        if d['after'] is None:
            d['after'] = self.after(30, self._slide_apply)

    def _slide_apply(self):
        d = getattr(self, '_slide_drag', None)
        if d is None:
            return
        d['after'] = None
        if not d['dirty']:
            return
        d['dirty'] = False
        n0 = len(self.undo_stack)
        self._no_undo = d['pushed']
        try:
            self._commit_field(d['key'])
        finally:
            self._no_undo = False
        if len(self.undo_stack) > n0:
            d['pushed'] = True

    def _slide_end(self, key):
        d = getattr(self, '_slide_drag', None)
        if d is None:
            return
        if d['after'] is not None:
            try:
                self.after_cancel(d['after'])
            except Exception:   # noqa
                pass
            d['after'] = None
        self._slide_apply()
        tol_ = d.get('tol')
        self._slide_drag = None
        if tol_:
            from . import roundfeat
            roundfeat.PREVIEW = False
            from . import offset
            offset.drop_previews(self.objs)
            self._tol_prepare(list(self.sel), cancellable=False)
            self.request_redraw()
        if self.deform is not None:
            self.request_redraw()                        # Deformer: nach dem Loslassen des Reglers wieder volle Details

    # ---- Oberflaeche: Musterauswahl mit Bildern, Flaechen anklicken, Bereich zeichnen
    def _surf_img(self, pat):
        im = self._surf_imgs.get(pat)
        if im is None:
            from . import surface as _sf
            from PIL import ImageTk
            im = self._surf_imgs[pat] = ImageTk.PhotoImage(_sf.preview_image(pat, 66, 44))
        return im

    def _surf_btn_show(self, pat):
        from . import surface as _sf
        try:
            if pat:
                self.surf_pat_btn.configure(image=self._surf_img(pat), text='  %s  \u25be' % _sf.PATTERNS[pat][0])
            else:
                self.surf_pat_btn.configure(image='', text='  Keine  \u25be')
        except Exception:   # noqa
            self.surf_pat_btn.configure(image='', text='  %s  \u25be' % (_sf.PATTERNS[pat][0] if pat else 'Keine'))
        if getattr(self, '_surf_btn_cv', None) is not None:
            self._surf_btn_draw()

    # ---- Aero (0.140.0): Knopf „Muster ▾“ und die Zellen der Musterauswahl als Glas. Beide zeigen links ein Vorschaubild und
    # daneben den Namen - ein Glanzbild als Label-Bild (aero.pill) setzte den Namen in die Mitte. Darum liegt im Aero-Design eine
    # Zeichenflaeche ueber dem flachen Widget (gleiche Groesse, Lage und Klicks): Glasbild, Vorschaubild und Name (Tk-Schrift)
    # genau dort, wo Tk sie im flachen Widget zeigt. In Hell/Dunkel gibt es sie nicht.
    def _surf_btn_skin(self):
        b = getattr(self, 'surf_pat_btn', None)
        if b is None:
            return
        cv = getattr(self, '_surf_btn_cv', None)
        if not (aero.ACTIVE and render.HAVE_PIL and render.ImageTk):
            if cv is not None:
                self._surf_btn_cv = None
                try:
                    cv.destroy()
                except tk.TclError:
                    pass
            return
        try:
            if cv is None or not cv.winfo_exists():
                cv = self._surf_btn_cv = tk.Canvas(b, highlightthickness=0, bd=0, bg=PANEL, cursor='hand2')
                cv._hot = False
                cv.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')
                cv.bind('<Configure>', lambda e: self._surf_btn_draw())
                cv.bind('<Enter>', lambda e: self._surf_btn_hot(True))
                cv.bind('<Leave>', lambda e: self._surf_btn_hot(False))
                cv.bind('<Button-1>', lambda e: self._surf_picker())
        except tk.TclError:
            return
        self._surf_btn_draw()

    def _surf_btn_hot(self, on):
        cv = getattr(self, '_surf_btn_cv', None)
        if cv is not None:
            cv._hot = on
            self._surf_btn_draw()

    def _surf_btn_draw(self):
        cv, b = getattr(self, '_surf_btn_cv', None), getattr(self, 'surf_pat_btn', None)
        if cv is None or b is None:
            return
        try:
            W, H = b.winfo_width(), b.winfo_height()
            if W < 8 or H < 8:
                return
            st = 'hover' if cv._hot else 'normal'
            back = aero.hx(aero._flat_parent(b)) or aero.hx(PANEL)
            ph = aero.photo(cv, ('pill', W, H, st, back), lambda: aero.button_img(W, H, st, back))
            cv._ph = ph
            cv.delete('all')
            cv.create_image(0, 0, anchor='nw', image=ph)
            x = int(b.cget('highlightthickness')) + int(b.cget('borderwidth')) + int(b.cget('padx'))
            img = str(b.cget('image'))
            if img:
                cv.create_image(x, H // 2, anchor='w', image=img)
                x += int(self.tk.call('image', 'width', img))
            # Text schon uebersetzt (cget) - direkt an Tk, ohne zweite Uebersetzung
            cv.tk.call(cv._w, 'create', 'text', x, H // 2, '-anchor', 'w', '-text', b.cget('text'), '-font', b.cget('font'),
                       '-fill', str(b.cget('foreground')))
        except tk.TclError:
            pass

    def _surf_cell_skin(self, f, il, tl, pat, on, choose):
        """Aero: Zelle der Musterauswahl als Glaskarte, die gewaehlte als gelbes Gel, heller unter der Maus."""
        cv = tk.Canvas(f, highlightthickness=0, bd=0, bg=PANEL, cursor='hand2')
        cv._hot = False

        def draw(_e=None):
            try:
                W, H = f.winfo_width(), f.winfo_height()
                if W < 8 or H < 8:
                    return
                st = ('honey_hot' if cv._hot else 'honey') if on else ('hover' if cv._hot else 'normal')
                back = aero.hx(PANEL)
                ph = aero.photo(cv, ('pill', W, H, st, back), lambda: aero.button_img(W, H, st, back))
                cv._ph = ph
                cv.delete('all')
                cv.create_image(0, 0, anchor='nw', image=ph)
                if pat:
                    cv.create_image(il.winfo_x() + il.winfo_width() // 2, il.winfo_y() + il.winfo_height() // 2,
                                    image=self._surf_img(pat))
                x = tl.winfo_x() + int(tl.cget('borderwidth')) + int(tl.cget('padx'))
                cv.tk.call(cv._w, 'create', 'text', x, tl.winfo_y() + tl.winfo_height() // 2, '-anchor', 'w',
                           '-text', tl.cget('text'), '-font', tl.cget('font'), '-fill', '#1b1d23' if on else FG)
            except tk.TclError:
                pass

        def hot(v):
            cv._hot = v
            draw()
        cv.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')
        cv.bind('<Configure>', draw)
        cv.bind('<Enter>', lambda e: hot(True))
        cv.bind('<Leave>', lambda e: hot(False))
        cv.bind('<Button-1>', lambda e, p_=pat: choose(p_))
        return cv

    def _surf_picker(self):
        """Auswahl aller Muster mit Vorschaubild (zweispaltig, mit Suche)."""
        from . import surface as _sf
        if len(self.sel) != 1:
            return
        old = getattr(self, '_surf_pop', None)
        if old is not None:
            try:
                old.destroy()
            except tk.TclError:
                pass
        cur = (_sf.get(self.sel[0].params) or {}).get('pattern')
        w = tk.Toplevel(self)
        self._surf_pop = w
        w.overrideredirect(True)
        w.configure(bg=LINE)
        box = tk.Frame(w, bg=PANEL, padx=6, pady=6)
        box.pack(padx=1, pady=1)
        qv = tk.StringVar()
        q = tk.Entry(box, textvariable=qv, bg=PANEL2, fg=FG, insertbackground=FG, relief='flat', font=FONT, highlightthickness=1,
                     highlightbackground=LINE, highlightcolor=HONEY)
        q.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 6))
        grid = tk.Frame(box, bg=PANEL)
        grid.grid(row=1, column=0, columnspan=2)

        def close():
            self._surf_pop = None
            try:
                w.destroy()
            except tk.TclError:
                pass

        def choose(pat):
            close()
            self._surf_set(pattern=pat)

        def cell(parent, r, c, pat):
            name = _sf.PATTERNS[pat][0] if pat else 'Keine (glatt)'
            on = pat == cur
            f = tk.Frame(parent, bg=SEL if on else PANEL2, highlightthickness=1, highlightbackground=HONEY if on else LINE, cursor='hand2')
            f.grid(row=r, column=c, sticky='ew', padx=2, pady=2)
            kw = dict(bg=f.cget('bg'), cursor='hand2')
            if pat:
                il = tk.Label(f, image=self._surf_img(pat), **kw)
                il.pack(side='left', padx=3, pady=3)
            else:
                il = tk.Label(f, text='', width=9, **kw)
                il.pack(side='left', padx=3, pady=3)
            tl = tk.Label(f, text=name, fg=FG, font=FONT_B if on else FONT, anchor='w', width=15, **kw)
            tl.pack(side='left', padx=(4, 6))
            for x in (f, il, tl):
                x.bind('<Button-1>', lambda e, p_=pat: choose(p_))
            if aero.ACTIVE and render.HAVE_PIL and render.ImageTk:
                self._surf_cell_skin(f, il, tl, pat, on, choose)

        def fill(*_a):
            for ch in grid.winfo_children():
                ch.destroy()
            t = qv.get().strip().lower()
            items = [None] + [k for k in _sf.ORDER]
            items = [k for k in items if not t or t in T(_sf.PATTERNS[k][0] if k else 'Keine (glatt)').lower()]
            for i, pat in enumerate(items):
                cell(grid, i // 2, i % 2, pat)
            if not items:
                tk.Label(grid, text='kein Muster gefunden', bg=PANEL, fg=MUTED, font=FONT).grid(row=0, column=0, padx=8, pady=8)
        qv.trace_add('write', fill)
        fill()
        w.bind('<Escape>', lambda e: close())
        w.bind('<FocusOut>', lambda e: self.after(120, lambda: (self._surf_pop is w and self.focus_get() is None) and close()))
        w.update_idletasks()
        bx, by = self.surf_pat_btn.winfo_rootx(), self.surf_pat_btn.winfo_rooty() + self.surf_pat_btn.winfo_height() + 2
        hh, sh = w.winfo_reqheight(), self.winfo_screenheight()
        by = max(4, min(by, sh - hh - 50))
        w.geometry('+%d+%d' % (bx, by))
        q.focus_set()
        self._surf_pop_choose = choose                       # (fuer Tests)

    def _surf_mode_set(self, mode):
        """Modus 'pick' (Flaechen anklicken) / 'area' (Bereich zeichnen) ein- oder ausschalten."""
        from . import surface as _sf
        if mode and (len(self.sel) != 1 or not self._surf_cur(self.sel[0])):
            self.nein('Erst ein Muster w\u00e4hlen - dann Fl\u00e4chen anklicken oder einen Bereich zeichnen')
            mode = None
        self._surf_mode = None if (mode is None or self._surf_mode == mode) else mode
        self.surf_pick_btn.set_active(self._surf_mode == 'pick')
        self.surf_area_btn.set_active(self._surf_mode == 'area')
        self.canvas.configure(cursor='crosshair' if self._surf_mode else 'arrow')
        if self._surf_mode == 'pick':
            self.hint('Fl\u00e4chen anklicken: Klick w\u00e4hlt eine Fl\u00e4che f\u00fcr das Muster, nochmal Klick w\u00e4hlt sie ab - Esc oder Knopf beendet')
        elif self._surf_mode == 'area':
            self.hint('Bereich zeichnen: mit gedr\u00fcckter Maustaste auf dem Objekt einen Bereich umfahren - das Muster kommt nur hinein')
        elif mode is not None or True:
            if self.hint_var.get().startswith(('Fl\u00e4chen anklicken', 'Bereich zeichnen')):
                self.hint('')

    def _surf_hit(self, x, y):
        """Treffer der Maus auf dem gewaehlten Objekt -> (Punkt in Einheitskoordinaten, Normale im Objektsystem) oder None."""
        o = self.sel[0]
        ro, rd = self.cam.ray(x, y)
        hit = pick.raycast(ro, rd, [o])
        if not hit:
            return None
        pw, nw = hit[2], hit[3]
        Rt = mat_T(o.rot_mat())
        pl = mat_vec(Rt, tuple(pw[i] - o.pos[i] for i in range(3)))
        nl = mat_vec(Rt, tuple(nw))
        unit = tuple(pl[i] / (o.size[i] * o.flip[i]) for i in range(3))
        return unit, tuple(nl[i] * o.flip[i] for i in range(3))

    def _surf_press(self, e):
        from . import surface as _sf
        if len(self.sel) != 1 or not self._surf_cur(self.sel[0]) or self.sel[0].locked:
            self._surf_mode_set(None)
            return False
        h = self._surf_hit(e.x, e.y)
        if h is None:
            return False                                     # daneben geklickt: normale Bedienung (Ansicht drehen ...)
        if self._surf_mode == 'pick':
            self.configure(cursor='watch')
            self.update_idletasks()
            try:
                tmp_ = self.sel[0].clone()
                tmp_.params = dict(self.sel[0].params)
                tmp_.params['surf'] = _sf.norm(self._surf_cur(self.sel[0]))
                picks, on = _sf.toggle_pick(tmp_, h[0], h[1], apply=False)
            finally:
                self.configure(cursor='')
            self._surf_set(pick=picks, faces='pick' if picks else 'all')
            self.hint('Fl\u00e4che %s - %d gew\u00e4hlt' % ('gew\u00e4hlt' if on else 'abgew\u00e4hlt', len(picks)))
            return True
        self.drag = dict(mode='surfarea', pts=[h], scr=[(e.x, e.y)])
        return True

    def _surf_area_move(self, e, d):
        if math.hypot(e.x - d['scr'][-1][0], e.y - d['scr'][-1][1]) < 5:
            return
        h = self._surf_hit(e.x, e.y)
        if h is None:
            return
        d['pts'].append(h)
        self.canvas.create_line(d['scr'][-1][0], d['scr'][-1][1], e.x, e.y, fill=HONEY, width=3, capstyle='round', tags=('surfdraw',))
        d['scr'].append((e.x, e.y))

    def _surf_area_done(self, d):
        self.canvas.delete('surfdraw')
        pts = d['pts']
        if len(pts) < 6:
            self.hint('Bereich zu klein - mit gedr\u00fcckter Maustaste einen Bereich auf dem Objekt umfahren')
            return
        step = max(1, len(pts) // 48)
        pts = pts[::step]
        n = [sum(q[1][i] for q in pts) / len(pts) for i in range(3)]
        ln = math.sqrt(sum(v * v for v in n)) or 1.0
        o = self.sel[0]
        Rt = mat_T(o.rot_mat())
        el = mat_vec(Rt, tuple(self.cam.eye[i] - o.pos[i] for i in range(3)))
        eye = tuple(el[i] / (o.size[i] * o.flip[i]) for i in range(3))       # Auge beim Zeichnen: der Bereich gilt, wie er zu sehen war
        self._surf_mode_set(None)
        self._surf_set(area=tuple(q[0] for q in pts), area_eye=eye, area_n=())
        _ = (n, ln)
        self.hint('Bereich gezeichnet (%d Punkte) - mit "Oberfl\u00e4che aufbringen" anwenden' % len(pts))

    def _surf_cur(self, o):
        """Einstellungen der Oberflaeche, wie sie im Feld stehen: der noch nicht angewendete Entwurf, sonst die des Objekts."""
        from . import surface as _sf
        d = getattr(self, '_surf_draft', None)
        if d and d[0] == o.id:
            return dict(d[1])
        return _sf.get(o.params)

    def _surf_pending(self):
        d = getattr(self, '_surf_draft', None)
        return bool(d and len(self.sel) == 1 and d[0] == self.sel[0].id)

    def _surf_layer_pick(self, i):
        self._surf_layer = i
        self._sync_panel()

    def _surf_layer_add(self):
        from . import surface as _sf
        if len(self.sel) != 1:
            return
        sv = self._surf_cur(self.sel[0])
        if not sv:
            return
        n = len(sv.get('layers', ())) + 1
        if n > _sf.MAX_LAYERS:
            return
        self._surf_layer = n
        self._surf_set(pattern='grooves' if sv['pattern'] != 'grooves' else 'rings')

    def _surf_set(self, **kw):
        """Einstellung der Oberflaeche aendern - NUR im Feld (Entwurf). Gerechnet wird erst mit "Oberflaeche aufbringen"
        (_surf_apply): so laesst sich alles in Ruhe einstellen. pattern=None entfernt die Oberflaeche (bzw. die Ebene) sofort."""
        from . import surface as _sf
        if len(self.sel) != 1 or self.sel[0].locked:
            self._sync_panel()
            return
        o = self.sel[0]
        layer = kw.pop('_layer', self._surf_layer)
        cur = self._surf_cur(o)
        if cur is None and kw.get('pattern') is None:
            self._sync_panel()
            return
        if kw.get('pattern') == _sf.IMAGE_KEY and not kw.get('img'):
            if layer > 0:
                self.hint('Das Muster "Bild" gibt es nur in der ersten Ebene')
                return
            pth = filedialog.askopenfilename(parent=self, title='Bild f\u00fcr das Relief w\u00e4hlen (hell = hoch)',
                                             filetypes=[('Bilder', '*.png *.jpg *.jpeg *.bmp *.gif *.webp'), ('Alle Dateien', '*.*')])
            if not pth:
                self._sync_panel()
                return
            kw['img'] = pth
        try:
            new = _sf.merge(cur, layer=layer, **kw)
        except Exception as ex:   # noqa
            self.hint('Oberfl\u00e4che: %s' % ex)
            self._sync_panel()
            return
        if new is None:
            self._surf_draft = None
            self._surf_layer = 0
            if self._surf_mode:
                self._surf_mode_set(None)
            if _sf.get(o.params):
                self._surf_commit(o, None)
            else:
                self._sync_panel()
                self.request_redraw()
            return
        self._surf_draft = None if o.params.get('surf') == new else (o.id, new)
        self._sync_panel()
        self.request_redraw()
        if self._surf_draft is not None and not self._surf_mode:
            self.hint('Oberfl\u00e4che eingestellt - mit "Oberfl\u00e4che aufbringen" anwenden')

    def _surf_apply(self):
        """Die eingestellte Oberflaeche berechnen und auf das Objekt bringen (auf Wunsch das Muster als eigenes Teil)."""
        from . import surface as _sf
        want_part = bool(self.surf_part_var.get())
        if not self._surf_pending():
            if want_part and len(self.sel) == 1 and _sf.get(self.sel[0].params) and not self.sel[0].locked:
                self.push_undo()
                self._surf_part(self.sel[0])
                return
            self.nein('Oberfl\u00e4che: nichts Neues einzustellen - erst Muster, Abstand, Tiefe ... w\u00e4hlen')
            return
        o = self.sel[0]
        new = self._surf_draft[1]
        if self._surf_mode:
            self._surf_mode_set(None)
        self._surf_draft = None
        self._surf_commit(o, new)
        if want_part and _sf.get(o.params) and not _sf.LAST.get('error'):
            self._surf_part(o)

    def _surf_part(self, o):
        """Das aufgebrachte Muster als eigenes Objekt in einer zweiten Farbe neben den Koerper legen (zweites Filament).
        Nach aussen: der Koerper wird wieder glatt, das Teil ist, was herausragte. Nach innen: der Koerper behaelt die
        Vertiefung, das Teil fuellt sie. (Rueckgaengig-Schritt setzt der Aufrufer.)"""
        from . import surface as _sf
        self.configure(cursor='watch')
        self.update_idletasks()
        try:
            A, how = _sf.part_arrays(o)
        except Exception as ex:   # noqa
            A, how = None, repr(ex)
        finally:
            self.configure(cursor='')
        if A is None:
            self.hint('Muster bleibt eins mit dem K\u00f6rper: %s' % how)
            return None
        sv = _sf.get(o.params)
        col = _sf.PART_COLORS.get(sv['pattern'], _sf.PART_COLOR)
        part = sc.mesh_from_array(A, col, 'Muster von %s' % o.name)
        if how == 'out':
            old = o.base_polys()
            o.params.pop('surf', None)
            o.touch()
            if hasattr(self, '_gpu_forget'):
                self._gpu_forget(old)
        self.objs.append(part)
        self.sel = [o, part]
        self.surf_part_var.set(False)
        self._selection_changed()
        self.request_redraw()
        self.hint('Das Muster ist ein eigenes Teil (%s) - K\u00f6rper und Muster sind gew\u00e4hlt: mit "Gruppieren" zusammenhalten'
                  % ('ragt heraus, der K\u00f6rper ist wieder glatt' if how == 'out' else 'f\u00fcllt die Vertiefung'))
        return part

    def _surf_commit(self, o, new):
        """Oberflaeche des Objekts setzen (new = Einstellungen oder None = entfernen) und neu berechnen (ein Rueckgaengig-Schritt)."""
        import time
        from . import surface as _sf
        self.push_undo()
        old = o.base_polys()
        if new is None:
            o.params.pop('surf', None)
        else:
            o.params['surf'] = new
        o.touch()
        self.configure(cursor='watch')
        self.update_idletasks()
        t0 = time.perf_counter()
        try:
            _sf.LAST.pop('error', None)
            newb = o.base_polys()
        finally:
            self.configure(cursor='')
        if hasattr(self, '_gpu_forget') and old is not newb:
            self._gpu_forget(old)
        self._sync_panel()
        sv = _sf.get(o.params)
        if sv and _sf.LAST.get('error'):
            self.surf_info.configure(text='Muster konnte nicht berechnet werden')
            self.nein('Oberfl\u00e4che: Berechnung fehlgeschlagen (%s)' % _sf.LAST.get('error'))
        elif sv:
            n_ = len(newb)
            how = {'cyl': 'um die Achse', 'all': 'rundum', 'flat': 'Stempel'}.get(_sf.LAST.get('proj'), '')
            self.surf_info.configure(text='%s Dreiecke, %s%s' % (fmt_n(n_), how,
                                                               (', %d Muster am Umfang' % _sf.LAST['count']) if _sf.LAST.get('proj') == 'cyl' and _sf.LAST.get('count') else ''))
            self.hint('Oberfl\u00e4che aufgebracht: %s (%.1f s)' % (_sf.PATTERNS[sv['pattern']][0], time.perf_counter() - t0))
        else:
            self.hint('Oberfl\u00e4che entfernt')
        self.request_redraw()

    def _draw_surf_marks(self, o):
        """Im Feld eingestellte, noch nicht angewendete Flaechen (Punkt) und den gezeichneten Bereich (Linie) am Objekt zeigen."""
        sv = self._surf_cur(o)
        if not sv or not (self._surf_pending() or self._surf_mode):
            return
        R = o.rot_mat()
        c, cam = self.canvas, self.cam

        def W_(u):
            v = mat_vec(R, tuple(u[i] * o.size[i] * o.flip[i] for i in range(3)))
            return (o.pos[0] + v[0], o.pos[1] + v[1], o.pos[2] + v[2])
        if sv.get('faces') == 'pick':
            for it in sv.get('pick', ()):
                pr = cam.project(W_(it[:3]))
                if pr:
                    c.create_polygon(pr[0], pr[1] - 8, pr[0] + 8, pr[1], pr[0], pr[1] + 8, pr[0] - 8, pr[1], fill=HONEY, outline='#1a1a1a', width=1.5, tags=('surfmark',))
        if sv.get('area'):
            pts = [cam.project(W_(q)) for q in sv['area']]
            pts = [q for q in pts if q]
            if len(pts) >= 3:
                flat = [v for q in pts + [pts[0]] for v in (q[0], q[1])]
                c.create_line(flat, fill='#1a1a1a', width=4, tags=('surfmark',))
                c.create_line(flat, fill=HONEY, width=2, dash=(6, 3), tags=('surfmark',))

    def _form_base(self, o):
        """(Laenge X, Breite Y, Hoehe) der geraden Grundform in mm - bei gebogenen Formen die Masse vor dem Biegen."""
        from . import formdeform as _fd
        return tuple(float(v) for v in (o.params['d0'] if _fd._bent(o) else o.size))

    def _form_apply(self, o, taper=None, twist=None, shear=None):
        """Verjuengung/Verdrehung/Neigung setzen; bei gebogenen Formen bleibt die Grundflaeche an ihrem Platz."""
        from . import formdeform as _fd
        old = o.base_polys()
        _fd.set_params(o, taper=taper, twist=twist, shear=shear)
        self._gpu_forget(old) if hasattr(self, '_gpu_forget') else None

    def cmd_form_reset(self, which):
        """Verjuengung ('taper') bzw. Verdrehung & Neigung ('twist') der gewaehlten Form entfernen."""
        from . import formdeform as _fd
        if len(self.sel) != 1 or not _fd.supports(self.sel[0]) or self.sel[0].locked:
            return
        o = self.sel[0]
        if which in ('slope', 'narrow'):
            if self._along_reset(which):
                self._sync_panel()
                self.request_redraw()
                self.hint('Gef\u00e4lle entfernt' if which == 'slope' else 'Zulaufen entfernt')
            return
        if which == 'taper' and _fd.taper_of(o.params) is None:
            return
        if which == 'twist' and not _fd.twist_of(o.params) and _fd.shear_of(o.params) is None:
            return
        self.push_undo()
        if which == 'taper':
            self._form_apply(o, taper=(1.0, 1.0, 1.0, 1.0))
        else:
            self._form_apply(o, twist=0.0, shear=(0.0, 0.0))
        self._sync_panel()
        self.request_redraw()
        self.hint('Verj\u00fcngung entfernt' if which == 'taper' else 'Verdrehung und Neigung entfernt')

    def _pos_ref_show(self):
        for v, b in self.pos_ref_btns.items():
            b.set_active(v == self.pos_ref)

    def _set_pos_ref(self, v):
        """Bezug der Positionsfelder X/Y: 'mid' = Mitte, 'edge' = linke vordere Ecke des Huellquaders."""
        self.pos_ref = v
        self.settings['pos_ref'] = v
        save_settings(self.settings)
        self._pos_ref_show()
        if self.sel:
            self._sync_panel()

    def _prop_scroll(self, dirn):
        """Eigenschaften-Feld weich scrollen: das Ziel wandert je Mausrad-Raste um 90 Pixel, die Ansicht gleitet hinterher."""
        c = self.prop_canvas
        h = float(max(1, self.prop_frame.winfo_reqheight()))
        top = max(0.0, 1.0 - c.winfo_height() / h)
        cur = getattr(self, '_ps_target', None)
        if cur is None:
            cur = c.yview()[0]
        self._ps_target = min(top, max(0.0, cur + dirn * 90.0 / h))
        if not getattr(self, '_ps_job', None):
            self._ps_job = self.after(10, self._prop_scroll_tick)

    def _prop_scroll_tick(self):
        self._ps_job = True                                       # laeuft: ein Mausrad-Ereignis waehrend des Neumalens plant keinen zweiten Takt
        c = self.prop_canvas
        tgt = getattr(self, '_ps_target', None)
        if tgt is None:
            self._ps_job = None
            return
        try:
            cur = c.yview()[0]
            h = float(max(1, self.prop_frame.winfo_reqheight()))
        except tk.TclError:
            self._ps_job = None
            return
        st = self.__dict__.setdefault('_ps_state', {})
        nxt = glide_step(st, cur, tgt, h)
        c.yview_moveto(nxt)
        self._ps_cost_ms = self._paint_now(st)
        if nxt == tgt:
            self._ps_target = None
            self._ps_job = None
            return
        self._ps_job = self.after(glide_wait(st), self._prop_scroll_tick)

    def _paint_now(self, st=None):
        """Neumalen nach einem Scroll-Schritt SOFORT erledigen (0.155.1; Nutzer: „wenn ich in der seitenleiste in den eigenschaften
        scrolle, sieht es schlieren“, alter Rechner i7-6700K). Tk malt sonst erst im Leerlauf – kam der naechste Schritt (alle 12 ms)
        davor, schob die Leinwand noch nicht fertig gemalte Bildpunkte weiter: Reste alter Zeilen blieben stehen. Erledigt werden nur
        Fenster- und Leerlauf-Ereignisse (keine Zeitgeber). -> Dauer des Schritts in ms (merkt sie in st fuer den naechsten Takt)"""
        ms = aero.paint_now(self)
        if st is not None:
            st['cost'] = ms
        return ms

    def _toggle_pscroll(self):
        self.settings['smooth_scroll'] = bool(self.pscroll_var.get())
        self._ps_target = None
        for s in getattr(self, '_lib_scroll', {}).values():
            s['target'] = None
        save_settings(self.settings)

    def _prop_refresh(self):
        """Nach dem Ein-/Ausblenden von Abschnitten: Hoehe des Felds neu bestimmen."""
        if getattr(self, '_prop_dirty', False):
            self._prop_dirty = False
            self.update_idletasks()
            self._prop_resized()
        else:
            # der Inhalt kann seine Hoehe auch ohne Ein-/Ausblenden aendern (andere Form-Parameter): die Hoehe ist fest
            # gesetzt, Tk meldet das Wachsen sonst nicht und untere Abschnitte blieben unsichtbar
            self.update_idletasks()
            self._prop_check()

    def _prop_check(self):
        self._prop_chk = None
        try:
            if self.prop_frame.winfo_reqheight() != getattr(self, '_prop_h', None):
                self._prop_resized()
        except tk.TclError:
            pass

    def _prop_resized(self, _e=None):
        """Inhalt des Eigenschaften-Felds hat seine Hoehe geaendert (z. B. Abschnitt zugeklappt): Scrollbereich anpassen; passt
        jetzt alles ins Feld, zurueck nach oben (sonst bliebe es verschoben und die Leiste stehen)."""
        c = self.prop_canvas
        h = self.prop_frame.winfo_reqheight()
        # Hoehe ausdruecklich setzen: ist das Feld gerade nicht sichtbar (weggescrollt), uebernimmt Tk die neue Hoehe sonst nicht
        self._prop_h = h
        c.itemconfigure(self._prop_win, height=h)
        c.configure(scrollregion=(0, 0, max(1, c.winfo_width()), h))
        if h <= c.winfo_height():
            c.yview_moveto(0.0)

    def _build_inspector(self):
        hdr = tk.Label(self.left, text='EIGENSCHAFTEN', bg=PANEL, fg=ACCTXT, font=FONT_H,
                       anchor='w', padx=12, pady=8)
        hdr.pack(fill='x')
        self.help_frame = tk.Frame(self.left, bg=PANEL)
        # Kurzhilfe scrollbar (0.161.1): bei grosser UI-Groesse oder hoher DPI auf kleinen Bildschirmen wurde sie unten abgeschnitten
        self.help_canvas = tk.Canvas(self.help_frame, bg=PANEL, highlightthickness=0, bd=0, width=1, height=1)
        self.help_sb = ttk.Scrollbar(self.help_frame, orient='vertical', command=aero.scroll_cmd(self.help_canvas))
        self.help_canvas.configure(yscrollcommand=self._help_sb_set)
        self.help_canvas.pack(side='left', fill='both', expand=True)
        self.help_inner = tk.Frame(self.help_canvas, bg=PANEL)
        self._help_win = self.help_canvas.create_window(0, 0, anchor='nw', window=self.help_inner)
        self._build_help(self.help_inner)
        self.help_canvas.bind('<Configure>', self._help_fit, add='+')
        self.help_inner.bind('<Configure>', self._help_fit, add='+')
        # Eigenschaften-Spalte ist scrollbar (Mausrad / Leiste), damit nichts unten abgeschnitten wird
        self.prop_outer = tk.Frame(self.left, bg=PANEL)
        self.prop_canvas = tk.Canvas(self.prop_outer, bg=PANEL, highlightthickness=0, bd=0, width=1, height=1)
        self.prop_sb = ttk.Scrollbar(self.prop_outer, orient='vertical', command=aero.scroll_cmd(self.prop_canvas))
        self.prop_canvas.configure(yscrollcommand=self._prop_sb_set)
        self.prop_canvas.pack(side='left', fill='both', expand=True)
        self.prop_frame = tk.Frame(self.prop_canvas, bg=PANEL, padx=12)
        self._prop_win = self.prop_canvas.create_window(0, 0, anchor='nw', window=self.prop_frame)
        self.prop_frame.bind('<Configure>', self._prop_resized)
        self.prop_canvas.bind('<Configure>', lambda e: self.prop_canvas.itemconfigure(self._prop_win, width=e.width))

        # klappbare, dezent getoente Abschnitte (Objekt, Eigenschaften, Position, Drehung, Kantenabrundung, Aktionen)
        self.sec = {}
        tk.Frame(self.prop_frame, bg=PANEL, height=2).pack(fill='x')
        order = ('obj', 'props', 'pos', 'rot', 'taper', 'twist', 'slope', 'narrow', 'surf', 'round', 'more')
        for key_ in order:
            self.sec[key_] = Section(self.prop_frame, self, key_)
            self.sec[key_].pack(fill='x', pady=(0, 6))
        for a_, b_ in zip(order, order[1:]):
            self.sec[a_]._before = self.sec[b_]
        pf = self.sec['obj'].body
        self._label(pf, 'Name').pack(fill='x')
        self._entry(pf, 'name', 24).pack(fill='x', pady=(0, 8))
        self.ent['name'].configure(justify='left')

        self._label(pf, 'Art').pack(fill='x')
        mf = tk.Frame(pf, bg=PANEL)
        mf.pack(fill='x', pady=(0, 8))
        self.mode_var = tk.StringVar(value='solid')
        self.rb = {}
        for val, txt in (('solid', 'Volumenkörper'), ('hole', 'Loch')):
            r = tk.Radiobutton(mf, text=txt, value=val, variable=self.mode_var, indicatoron=False,
                               bg=PANEL2, fg=FG, selectcolor=SEL, activebackground=PANEL3,
                               activeforeground=FG, relief='flat', font=FONT, pady=4, bd=0,
                               command=self._on_mode)
            r.pack(side='left', fill='x', expand=True, padx=1)
            self.rb[val] = r
            r.bind('<Configure>', lambda e, rr=r: self._aero_rb(rr), add='+')
            self._aero_rb(r)

        self._label(pf, 'Farbe').pack(fill='x')
        cf = tk.Frame(pf, bg=PANEL)
        cf.pack(fill='x', pady=(0, 8))
        # Farbkacheln (0.171.0, Nutzer: „die Farb kacheln noch klein bleiben“): so hoch wie eine Textzeile, acht gleich breite Spalten
        # ueber die ganze Breite des Felds - wachsen also mit Schrift und UI-Groesse
        import tkinter.font as tkfont
        hoch = max(20, tkfont.Font(root=self, font=FONT).metrics('linespace') + 2)
        cf.columnconfigure(tuple(range(8)), weight=1, uniform='farbe')
        cf.rowconfigure((0, 1), weight=1, uniform='farbe')
        self.color_tiles = []
        for i, col in enumerate(sc.PALETTE):
            sw = tk.Frame(cf, bg=col, width=20, height=hoch, cursor='hand2', highlightthickness=1,
                          highlightbackground=LINE)
            sw.grid(row=i // 8, column=i % 8, padx=1, pady=1, sticky='nsew')
            sw.bind('<Button-1>', lambda e, c=col: self._on_color(c))
            self.color_tiles.append(sw)
        cust = Btn(cf, '…', self._pick_color, 'Eigene Farbe wählen', self, padx=2, pady=0)
        cust.grid(row=1, column=7, padx=1, pady=1, sticky='nsew')

        self._axis_cells = []

        def trio(pf, title, keys, prefixes, width=6):
            self._label(pf, title).pack(fill='x')
            row = tk.Frame(pf, bg=PANEL)
            row.pack(fill='x', pady=(0, 4))
            for i, (k, p) in enumerate(zip(keys, prefixes)):
                cell = tk.Frame(row, bg=axis_tint(i if i < 3 else 3), padx=3 if width < 6 else 4, pady=3)
                cell.pack(side='left', fill='x', expand=True, padx=(0, 3 if width < 6 else 4))
                lab = tk.Label(cell, text=p, bg=axis_tint(i if i < 3 else 3), fg=self._axis_fg(), font=FONT_B)
                lab.pack(side='left')
                self._entry(cell, k, width).pack(side='left', padx=(2, 0), fill='x', expand=True)
                self._axis_cells.append((cell, lab, i if i < 3 else 3))

        # Position: Bezug Mitte (X/Y = Mitte des Objekts) oder Kante (X/Y = linke vordere Ecke des Huellquaders); Z = Unterkante
        pos_b = self.sec['pos'].body
        self.pos_ref = self.settings.get('pos_ref', 'mid') if self.settings.get('pos_ref') in ('mid', 'edge') else 'mid'
        rrow = tk.Frame(pos_b, bg=PANEL)
        rrow.pack(fill='x', pady=(0, 4))
        self._label(rrow, 'Bezug').pack(side='left', padx=(0, 8))
        self.pos_ref_btns = {}
        for val_, txt_, tip_ in (('mid', 'Mitte', 'X und Y gelten für die Mitte des Objekts'),
                                 ('edge', 'Kante', 'X und Y gelten für die linke vordere Ecke (kleinste X- und Y-Werte)')):
            b_ = Btn(rrow, txt_, lambda v=val_: self._set_pos_ref(v), tip_, self, padx=10, pady=2)
            b_.pack(side='left', fill='x', expand=True, padx=(0, 3))
            self.pos_ref_btns[val_] = b_
        trio(pos_b, 'X, Y, Z (mm) - Z = Höhe über der Plane', ('x', 'y', 'z'), ('X', 'Y', 'Z'))
        trio(self.sec['props'].body, 'Größe (mm) und Skalierung (%)', ('w', 'd', 'h', 'pct'), ('B', 'T', 'H', '%') if i18n.LANG == 'de' else ('W', 'D', 'H', '%'), width=5)
        self._tol_build(self.sec['props'].body)          # Toleranz: Feld + Knoepfe (hc.offset) zwischen Groesse und Form-Parametern
        trio(self.sec['rot'].body, 'Drehung um X, Y, Z (°)', ('rx', 'ry', 'rz'), ('X', 'Y', 'Z'))
        self._pos_ref_show()
        # Verjuengung und Verdrehung & Neigung (hc.formdeform): fuer alle Grundformen, auch gerundete und gebogene
        self.scales = {}

        def frow(sec, label, key, tip, rng=None):
            row = tk.Frame(self.sec[sec].body, bg=PANEL)
            row.pack(fill='x', pady=(0, 1 if rng else 4))
            lb = tk.Label(row, text=label, bg=PANEL, fg=MUTED, font=FONT, anchor='w')
            lb.pack(side='left')
            self._entry(row, key, 7).pack(side='right')
            lb.bind('<Enter>', lambda e, t=tip: self.hint(t))
            lb.bind('<Leave>', lambda e: self.hint(''))
            if rng:
                # Schieberegler unter dem Feld (wie layerling): man sieht sofort, in welche Richtung und wie stark es wirkt
                sc_ = ttk.Scale(self.sec[sec].body, from_=rng[0], to=rng[1], orient='horizontal', command=lambda v, k=key: self._slide(k, v))
                sc_.pack(fill='x', pady=(0, 6))
                sc_.bind('<ButtonPress-1>', lambda e, k=key: self._slide_begin(k), add='+')
                sc_.bind('<ButtonRelease-1>', lambda e, k=key: self._slide_end(k), add='+')
                sc_.bind('<MouseWheel>', lambda e: 'break')
                self.scales[key] = sc_
        frow('taper', 'L\u00e4nge oben (X, mm)', 't_xt', 'L\u00e4nge der Oberseite in X - kleiner als unten = Verj\u00fcngung', (0.5, 100.0))
        frow('taper', 'Breite oben (Y, mm)', 't_yt', 'Breite der Oberseite in Y', (0.5, 100.0))
        frow('taper', 'L\u00e4nge unten (X, mm)', 't_xb', 'L\u00e4nge der Unterseite in X', (0.5, 100.0))
        frow('taper', 'Breite unten (Y, mm)', 't_yb', 'Breite der Unterseite in Y', (0.5, 100.0))
        Btn(self.sec['taper'].body, 'Zur\u00fccksetzen', lambda: self.cmd_form_reset('taper'),
            'Verj\u00fcngung entfernen (oben und unten wieder gleich gro\u00df)', self, padx=7, pady=2).pack(anchor='w')
        frow('twist', 'Verdrehung (\u00b0)', 'f_tw', 'Die Oberseite ist um so viele Grad gegen die Unterseite verdreht (gleichm\u00e4\u00dfig \u00fcber die H\u00f6he; Regler -360 bis 360, Feld bis 720)', (-360.0, 360.0))
        frow('twist', 'L\u00e4ngenversatz (X, mm)', 'f_sx', 'Die Oberseite ist in X verschoben: die Form neigt sich', (-80.0, 80.0))
        frow('twist', 'Breitenversatz (Y, mm)', 'f_sy', 'Die Oberseite ist in Y verschoben: die Form neigt sich', (-80.0, 80.0))
        Btn(self.sec['twist'].body, 'Zur\u00fccksetzen', lambda: self.cmd_form_reset('twist'),
            'Verdrehung und Neigung entfernen', self, padx=7, pady=2).pack(anchor='w')
        self._along_build(frow)                           # Gefaelle in der Laenge, Zulaufen in der Laenge (hc.alongmode)
        # Oberflaeche (Relief-Muster, hc.surface): Muster, Abstand, Tiefe, Richtung, Aufbringen, Achse, Flaechen
        from . import surface as _sf
        sb_ = self.sec['surf'].body

        def crow(label, values, cmd, tip):
            row = tk.Frame(sb_, bg=PANEL)
            row.pack(fill='x', pady=(0, 4))
            lb = tk.Label(row, text=label, bg=PANEL, fg=MUTED, font=FONT, anchor='w', width=11)
            lb.pack(side='left')
            cb = ttk.Combobox(row, state='readonly', values=[T(v) for v in values], font=FONT, width=16)
            cb.pack(side='left', fill='x', expand=True)
            cb.bind('<<ComboboxSelected>>', lambda e: cmd(cb.current()))
            cb.bind('<MouseWheel>', lambda e: 'break')            # Mausrad scrollt das Feld, nicht die Auswahl
            lb.bind('<Enter>', lambda e, t=tip: self.hint(t))
            lb.bind('<Leave>', lambda e: self.hint(''))
            return cb
        self._surf_draft = None                           # (Objekt-Nr., Einstellungen): im Feld eingestellt, noch nicht angewendet
        self._surf_layer = 0                              # bearbeitete Ebene (0 = erste)
        self.surf_chips = tk.Frame(sb_, bg=PANEL)         # Ebenen: [1 Raendel] [2 Rillen] [+ Ebene]
        self.surf_chips.pack(fill='x', pady=(0, 6))
        # Muster: Knopf mit Vorschaubild; Klick oeffnet die Auswahl mit Bildern aller Muster (wie layerling)
        self.surf_pat_cb = ttk.Combobox(sb_, state='readonly', values=['Keine'] + [_sf.PATTERNS[k][0] for k in _sf.ORDER])   # (nur Zustand, unsichtbar)
        mrow = tk.Frame(sb_, bg=PANEL)
        mrow.pack(fill='x', pady=(0, 6))
        self.surf_mrow = mrow
        tk.Label(mrow, text='Muster', bg=PANEL, fg=MUTED, font=FONT, anchor='w', width=11).pack(side='left')
        self.surf_pat_btn = tk.Label(mrow, text='  Keine  \u25be', bg=PANEL2, fg=FG, font=FONT_B, anchor='w', compound='left', cursor='hand2',
                                     padx=4, pady=3, highlightthickness=1, highlightbackground=LINE)
        self.surf_pat_btn.pack(side='left', fill='x', expand=True)
        self.surf_pat_btn.bind('<Button-1>', lambda e: self._surf_picker())
        self._surf_btn_skin()                             # Aero: als Glanzknopf
        self._surf_imgs = {}
        frow('surf', 'Abstand (mm)', 's_sp', 'Abstand der Rillen, Zellen, Noppen ... (um eine Achse wird er so gerundet, dass das Muster an der Naht schlie\u00dft)', (0.5, 20.0))
        frow('surf', 'Tiefe (mm)', 's_dp', 'Tiefe bzw. H\u00f6he des Reliefs', (0.05, 3.0))
        drow = tk.Frame(sb_, bg=PANEL)
        drow.pack(fill='x', pady=(0, 4))
        tk.Label(drow, text='Richtung', bg=PANEL, fg=MUTED, font=FONT, anchor='w', width=11).pack(side='left')
        self.surf_dir_btns = {}
        for val_, txt_ in _sf.DIRS:
            b_ = Btn(drow, txt_, lambda v=val_: self._surf_set(dir=v), 'Muster eingraben (nach innen) oder aufsetzen (nach au\u00dfen)', self, padx=6, pady=2)
            b_.pack(side='left', fill='x', expand=True, padx=(0, 3))
            self.surf_dir_btns[val_] = b_
        self.surf_proj_cb = crow('Aufgebracht', [t_ for _k, t_ in _sf.PROJS], lambda i: self._surf_set(proj=_sf.PROJS[i][0]),
                                 'Automatisch: um die Achse bei runden K\u00f6rpern (Becher), sonst rundum von drei Seiten. Stempel: entlang der Achse')
        arow = tk.Frame(sb_, bg=PANEL)
        arow.pack(fill='x', pady=(0, 4))
        tk.Label(arow, text='Achse', bg=PANEL, fg=MUTED, font=FONT, anchor='w', width=11).pack(side='left')
        self.surf_axis_btns = {}
        for val_ in _sf.AXES:
            b_ = Btn(arow, val_.upper(), lambda v=val_: self._surf_set(axis=v), 'Achse, um die das Muster l\u00e4uft (Z = aufrecht)', self, padx=10, pady=2)
            b_.pack(side='left', fill='x', expand=True, padx=(0, 3))
            self.surf_axis_btns[val_] = b_
        self.surf_faces_cb = crow('Fl\u00e4chen', [t_ for _k, t_ in _sf.FACES], lambda i: self._surf_set(faces=_sf.FACES[i][0]),
                                  'Wohin das Muster kommt: alle Fl\u00e4chen, nur die Seiten (Boden und Deckel glatt) oder alles au\u00dfer dem Boden')
        self.surf_detail_cb = crow('Feinheit', [t_ for _k, t_, _f in _sf.DETAILS], lambda i: self._surf_set(detail=_sf.DETAILS[i][0]),
                                   'Wie fein das Netz f\u00fcr das Muster unterteilt wird: grob = schnell und kleine Datei, fein = sch\u00e4rfere Kanten')
        self._surf_mode = None                            # 'pick' = Flaechen anklicken, 'area' = Bereich zeichnen
        self.surf_pick_btn = Btn(sb_, '\u2726  Fl\u00e4chen anklicken', lambda: self._surf_mode_set('pick'),
                                 'Einzelne Fl\u00e4chen f\u00fcr das Muster w\u00e4hlen: Fl\u00e4che am Objekt anklicken (nochmal = abw\u00e4hlen); Esc beendet', self, padx=7, pady=3)
        self.surf_pick_btn.pack(fill='x', pady=(2, 3))
        self.surf_area_btn = Btn(sb_, '\u270e  Bereich zeichnen', lambda: self._surf_mode_set('area'),
                                 'Mit gedr\u00fcckter Maustaste einen Bereich auf dem Objekt umfahren: das Muster kommt nur hinein', self, padx=7, pady=3)
        self.surf_area_btn.pack(fill='x', pady=(0, 3))
        self.surf_area_del = Btn(sb_, '\u21ba  Bereich entfernen', lambda: self._surf_set(area=(), area_n=(), area_eye=()),
                                 'Gezeichneten Bereich entfernen (das Muster gilt wieder f\u00fcr die gew\u00e4hlten Fl\u00e4chen)', self, padx=7, pady=3)
        self.surf_amode = tk.Frame(sb_, bg=PANEL)         # nur mit gezeichnetem Bereich: Muster nur hier / haelt das Muster fern
        self.surf_amode_btns = {}
        for val_, txt_, tip_ in (('only', 'Muster nur hier', 'Das Muster kommt nur in den gezeichneten Bereich'),
                                 ('exclude', 'H\u00e4lt das Muster fern', 'Der gezeichnete Bereich bleibt glatt, das Muster kommt \u00fcberall sonst hin')):
            b_ = Btn(self.surf_amode, txt_, lambda v=val_: self._surf_set(area_mode=v), tip_, self, padx=6, pady=2)
            b_.pack(side='left', fill='x', expand=True, padx=(0, 3))
            self.surf_amode_btns[val_] = b_
        self.surf_part_var = tk.BooleanVar(value=False)
        self.surf_part_cb = tk.Checkbutton(sb_, text='Muster als eigenes Teil (zweite Farbe)', variable=self.surf_part_var,
                                           bg=PANEL, fg=FG, selectcolor=PANEL2, activebackground=PANEL, activeforeground=FG, font=FONT, anchor='w')
        self.surf_part_cb.pack(fill='x', pady=(4, 0))
        self.surf_part_cb.bind('<Enter>', lambda e: self.hint('Beim Aufbringen wird das Muster ein eigenes Objekt in einer zweiten Farbe (f\u00fcr ein zweites Filament): '
                                                              'nach au\u00dfen = was herausragt, nach innen = die F\u00fcllung der Vertiefung (Risse: Gold)'))
        self.surf_part_cb.bind('<Leave>', lambda e: self.hint(''))
        self.surf_apply_btn = Btn(sb_, '\u224b  Oberfl\u00e4che aufbringen', self._surf_apply,
                                  'Die eingestellte Oberfl\u00e4che jetzt berechnen und auf das Objekt bringen (vorher alles in Ruhe einstellen)',
                                  self, padx=7, pady=6, font=FONT_B)
        self.surf_apply_btn.pack(fill='x', pady=(6, 3))
        Btn(sb_, 'Oberfl\u00e4che entfernen', lambda: self._surf_set(pattern=None, _layer=0), 'Muster entfernen (glatter K\u00f6rper)', self, padx=7, pady=2).pack(anchor='w', pady=(3, 0))
        self.surf_info = self._label(sb_, '', fg=MUTED)
        self.surf_info.pack(fill='x', pady=(4, 0))
        pf = self.sec['round'].body
        self.fil_block = tk.Frame(pf, bg=PANEL)           # Kantenabrundung + Schritte (bei Schrauben ausgeblendet)
        self.fil_block.pack(fill='x')
        # Art (seit 0.108.0): Abrundung (Rollkugel, in Fusion "Fillet") oder Fase (Schraege, "Chamfer")
        krow = tk.Frame(self.fil_block, bg=PANEL)
        krow.pack(fill='x', pady=(0, 4))
        self.fil_kind = 'r'
        self._fil_merk = self._fil_leer()
        self.fil_kind_btns = {}
        for k, (kd, lab, tip) in enumerate(self.FIL_KINDS):
            b = Btn(krow, lab, lambda v=kd: self._fil_kind_set(v), tip, self, padx=4, pady=3)
            b.grid(row=0, column=k, sticky='ew', padx=(0, 3))
            self.fil_kind_btns[kd] = b
            krow.columnconfigure(k, weight=1)
        self.fil_kind_btns['r'].set_active(True)
        self._label(self.fil_block, 'Stärke').pack(fill='x')
        # vier feste Stufen statt freier Eingabe (Nutzerwunsch: uebersichtlicher, jede Stufe gezielt getestet)
        frow = tk.Frame(self.fil_block, bg=PANEL)
        frow.pack(fill='x', pady=(0, 2))
        self._fil_hidden = tk.Frame(self.fil_block, bg=PANEL)          # Wert-Feld und Regler (nicht sichtbar, fuer die Logik)
        self._entry(self._fil_hidden, 'fillet', 6)
        self.fil_scale = ttk.Scale(self._fil_hidden, from_=0, to=5, orient='horizontal', command=self._fil_scale_cmd)
        self.fil_btns = {}
        self._fil_tip = None
        for k, (val, lab) in enumerate(self.FIL_LEVELS):
            b = Btn(frow, lab, lambda v=val: self._fil_level(v),
                    'Kanten aller Seiten abrunden: %s' % ('aus' if val == 0 else '%s mm' % fmt(val)), self, padx=4, pady=3)
            b.grid(row=k // 2, column=k % 2, sticky='ew', padx=(0, 3), pady=(0, 3))
            self.fil_btns[val] = b
            if val > 0:
                b.bind('<Enter>', lambda e, w=b: self._fil_mesh_tip(w), add='+')
                b.bind('<Leave>', lambda e: self._fil_mesh_tip(None), add='+')
        frow.columnconfigure(0, weight=1)
        frow.columnconfigure(1, weight=1)
        self.fil_fine_lab = self._label(self.fil_block, 'Feinheit der Rundung')
        self.fil_fine_lab.pack(fill='x')
        srow = tk.Frame(self.fil_block, bg=PANEL)
        srow.pack(fill='x', pady=(0, 2))
        self.fil_fine_row = srow                                       # (bei der Fase ausgeblendet: sie hat keine Feinheit)
        self._entry(self._fil_hidden, 'fsteps', 6)                     # Wert-Feld (nicht sichtbar)
        self.steps_scale = ttk.Scale(self._fil_hidden, from_=1, to=10, orient='horizontal', command=self._steps_scale_cmd)
        self.fil_step_btns = {}
        for k, (st, lab, tip) in enumerate(self.FIL_FINENESS):
            b = Btn(srow, lab, lambda v=st: self._fil_fineness(v), tip, self, padx=4, pady=3)
            b.grid(row=0, column=k, sticky='ew', padx=(0, 3))
            self.fil_step_btns[st] = b
            b.bind('<Enter>', lambda e, w=b: self._fil_mesh_tip(w), add='+')
            b.bind('<Leave>', lambda e: self._fil_mesh_tip(None), add='+')
        for k in range(len(self.FIL_FINENESS)):
            srow.columnconfigure(k, weight=1)

        self.param_frame = tk.Frame(self.sec['props'].body, bg=PANEL)
        self.param_frame.pack(fill='x')

        pf = self.sec['more'].body
        bf = tk.Frame(pf, bg=PANEL)
        bf.pack(fill='x')
        Btn(bf, 'Auf Plane', self.cmd_drop, 'Objekt auf die Arbeitsfläche setzen (D)', self, padx=7).pack(
            side='left', padx=(0, 3))
        Btn(bf, 'Gruppieren', self.cmd_group, 'Strg+G', self, padx=7).pack(side='left', padx=(0, 3))
        Btn(bf, 'Trennen', self.cmd_ungroup, 'Strg+Shift+G', self, padx=7).pack(side='left')
        self._bf = bf
        # nur bei importierten Netzen: getrennte Teile in einer Datei zu eigenen Objekten machen
        self.sep_row = tk.Frame(pf, bg=PANEL)
        Btn(self.sep_row, 'Objekte separieren', self.cmd_separate,
            'Getrennte, nicht zusammenhängende Teile dieses Netzes (z.B. zwei Figuren in einer STL-Datei) zu eigenen Objekten machen',
            self, padx=7).pack(side='left')
        self.sel_info = self._label(pf, '', fg=MUTED)
        self.sel_info.pack(fill='x', pady=(10, 0))
        self.parts_frame = tk.Frame(pf, bg=PANEL)
        self._label(self.parts_frame, 'Verbundene Teile (Mehrfachauswahl)').pack(fill='x')
        lbf = tk.Frame(self.parts_frame, bg=PANEL)
        lbf.pack(fill='x', pady=(2, 4))
        # Baumansicht: Teile eines zusammengefuegten Objekts, darin wieder zusammengefuegte Objekte (+ / - zum Auf-/Zuklappen)
        self.parts_tv = ttk.Treeview(lbf, height=7, selectmode='extended', show='tree')
        self.parts_tv.column('#0', width=200, stretch=True)
        lsb = ttk.Scrollbar(lbf, orient='vertical', command=self.parts_tv.yview)
        self.parts_tv.configure(yscrollcommand=lsb.set)
        self.parts_tv.pack(side='left', fill='x', expand=True)
        lsb.pack(side='right', fill='y')
        self.parts_tv.bind('<<TreeviewOpen>>', self._parts_open)
        self.parts_tv.bind('<<TreeviewSelect>>', self._parts_select)
        self._part_obj = {}
        self.hl_ghosts = []
        pbf = tk.Frame(self.parts_frame, bg=PANEL)
        pbf.pack(fill='x')
        Btn(pbf, 'Herauslösen', lambda: self.cmd_member_out(False),
            'Markierte Teile als eigene Objekte lösen; der Rest bleibt verbunden', self, padx=7).pack(
            side='left', padx=(0, 3))
        Btn(pbf, 'Teil löschen', lambda: self.cmd_member_out(True),
            'Markierte Teile entfernen; der Rest bleibt verbunden', self, padx=7).pack(side='left', padx=(0, 3))
        Btn(pbf, 'Duplizieren', self.cmd_part_duplicate,
            'Markierte Teile (auch aus tieferen Ebenen) als neue eigene Objekte duplizieren; das Original bleibt verbunden',
            self, padx=7).pack(side='left')
        self._parts_key = None

    def _build_library(self):
        self._lib_tiles = []                            # Kachel-Canvas (Aero: Glaskarten, _tile_aero)
        tabs = tk.Frame(self.rightp, bg=PANEL)
        tabs.pack(fill='x', padx=6, pady=(8, 4))
        self.tab_btns = {}
        self.tab_frames = {}
        names = [c[0] for c in sc.CATEGORIES] + ['Objekte']
        body = tk.Frame(self.rightp, bg=PANEL)
        body.pack(fill='both', expand=True)
        for nm in names:
            b = Btn(tabs, nm, lambda n=nm: self._show_tab(n), '', self, padx=4, pady=3,
                    font=('Segoe UI', 8))
            b.pack(side='left', padx=1)
            self.tab_btns[nm] = b
            fr = tk.Frame(body, bg=PANEL)
            self.tab_frames[nm] = fr
        tabs.update_idletasks()                         # alle Reiter muessen ganz hineinpassen (jede DPI, jede Schrift)
        need = tabs.winfo_reqwidth() + 12              # Reiterzeile: links/rechts je 6 px Rand (die Scrollleiste liegt darunter)
        if need > int(self.rightp.cget('width')):
            self.rightp.configure(width=need)
        self._lib_wrap = max(120, int(self.rightp.cget('width')) - self._lib_sbw - 24)
        cam = Camera()
        cam.yaw, cam.pitch, cam.dist = -50.0, 28.0, 80.0
        # (Kachelbilder wachsen seit 0.171.0 mit DPI und UI-Groesse, gezeichnet in dieser Groesse - also scharf)
        self._tile_f = ui_factor(self)
        self.TILE_W, self.TILE_TOP = int(round(100 * self._tile_f)), int(round(66 * self._tile_f))
        cam.set_size(self.TILE_W, self.TILE_TOP)
        r = Renderer()
        self._lib_pages = {}              # Reiter -> {None: Frame (oberste Ebene), Ordner-Name: Frame}
        self._lib_page_cur = {}
        self._lib_scroll = {}             # Reiter -> scrollbare Flaeche (Canvas, Leiste, Innenrahmen)
        for cname, entries in sc.CATEGORIES:
            self._lib_pages[cname] = {}
            self._lib_page_cur[cname] = None
            tk.Label(self.tab_frames[cname], text='Ziehen oder klicken, dann\nFläche anklicken zum Ablegen',
                     bg=PANEL, fg=MUTED, font=FONT, justify='left', anchor='w', padx=10,
                     wraplength=self._lib_wrap).pack(side='bottom', fill='x', pady=6)
            self._lib_scroll_area(cname)
            self._build_lib_page(cname, None, entries, None)
            self._lib_show_page(cname, None)
        # ---- Objektliste
        of = self.tab_frames['Objekte']
        self.listbox = tk.Listbox(of, selectmode='extended', exportselection=False, bg=PANEL2, fg=FG,
                                  selectbackground=HONEY, selectforeground='#1b1d23', relief='flat',
                                  highlightthickness=1, highlightbackground=LINE, activestyle='none',
                                  font=FONT)
        self.listbox.pack(fill='both', expand=True, padx=8, pady=(0, 6))
        self.listbox.bind('<<ListboxSelect>>', self._on_list_select)
        bb = tk.Frame(of, bg=PANEL)
        bb.pack(fill='x', padx=8, pady=(0, 8))
        Btn(bb, 'Verstecken', self.cmd_toggle_hide, 'Auswahl ein-/ausblenden (Strg+H)', self, padx=6).grid(
            row=0, column=0, padx=2, pady=2, sticky='ew')
        Btn(bb, 'Alle zeigen', self.cmd_show_all, 'Alle Objekte einblenden (Strg+Shift+H)', self, padx=6).grid(
            row=0, column=1, padx=2, pady=2, sticky='ew')
        Btn(bb, 'Sperren', self.cmd_toggle_lock, 'Auswahl sperren/entsperren (Strg+L)', self, padx=6).grid(
            row=1, column=0, padx=2, pady=2, sticky='ew')
        Btn(bb, 'Importieren', self.cmd_import, 'STL-, OBJ- oder GLB-Datei importieren', self, padx=6).grid(
            row=1, column=1, padx=2, pady=2, sticky='ew')
        Btn(bb, 'SVG importieren', self.cmd_import_svg, 'SVG-Grafik importieren: Vorschau, Detail, Höhe, Größe', self,
            padx=6).grid(row=2, column=0, columnspan=2, padx=2, pady=2, sticky='ew')
        bb.columnconfigure(0, weight=1)
        bb.columnconfigure(1, weight=1)
        self._list_sig = None
        self._thumb_cam, self._thumb_r = cam, r
        self._render_thumbs(lazy=True)
        self._show_tab(names[0])

    def _build_lib_page(self, cname, folder, entries, parent):
        """Eine Seite der Palette: Kacheln fuer Formen und Ordner; in einem Ordner ist die erste Kachel 'Zurueck'."""
        grid = tk.Frame(self._lib_scroll[cname]['inner'], bg=PANEL)
        self._lib_pages[cname][folder] = grid
        aero.glass(grid)                                               # hier, nicht nur in _aero_glass_scan: Add-ons lassen Seiten spaeter neu bauen (0.193.1)
        grid.columnconfigure((0, 1), weight=1, uniform='lib')          # gleich breite Kacheln
        tiles = []
        if folder is not None:
            tiles.append(('back', parent))
        tiles.extend(('entry', e) if not isinstance(e, sc.Folder) else ('folder', e) for e in entries)
        grid._ordner = any(k == 'folder' for k, _e in tiles)
        if folder is not None:
            kopf = tk.Label(grid, text=T(folder), bg=PANEL, fg=ACCTXT, font=FONT_B, anchor='w')
            kopf.grid(row=0, column=0, columnspan=2, sticky='w', padx=6, pady=(0, 2))
            aero.glass(kopf)
        r0 = 1 if folder is not None else 0
        cells = []                                                     # (Reihe, Beschriftung, Text) fuer _lib_fit
        for i, (kind, item) in enumerate(tiles):
            f = tk.Frame(grid, bg=PANEL2, highlightthickness=1, highlightbackground=LINE, cursor='hand2')
            f.grid(row=r0 + i // 2, column=i % 2, padx=LIB_PADX, pady=3, sticky='nsew')
            aero.glass(f, own=False)                                   # Aero-Milchglas nur als Grund der Karte (die Kachel bedeckt f ganz)
            c = tk.Canvas(f, width=self.TILE_W, height=self.TILE_TOP, bg=PANEL2, highlightthickness=0, cursor='hand2')
            c.pack()
            if kind == 'entry':
                self._thumb_items.append((c, item))              # das Bild kommt in _render_thumbs (Zwischenspeicher oder neu gebaut)
                text = item[0]
            elif kind == 'folder':
                text = item.label                                # sein Bild: _ordner_bilder
            else:
                text = 'Back' if i18n.LANG == 'en' else 'Zurück'       # nicht übersetzen lassen: Add-ons nennen „Zurück“ auf Englisch „Undo“
            l = tk.Label(f, text=text, bg=PANEL2, fg=FG, font=FONT, cursor='hand2', justify='center')
            l.pack(pady=(0, 3))
            cells.append((i // 2, l, l.cget('text')))                 # cget: schon uebersetzt
            for w in (f, c, l):
                if kind == 'entry':
                    w.bind('<ButtonPress-1>', lambda e, en=item: self._lib_press(e, en))
                    w.bind('<ButtonRelease-1>', lambda e, en=item: self._lib_release(e, en))
                    w.bind('<B1-Motion>', self._lib_motion)
                elif kind == 'folder':
                    w.bind('<ButtonRelease-1>', lambda e, it=item, cn=cname: self._lib_open_folder(cn, it))
                else:
                    w.bind('<ButtonRelease-1>', lambda e, cn=cname, pf=parent: self._lib_show_page(cn, pf))
                w.bind('<Enter>', lambda e, fr=f: fr.configure(highlightbackground=HONEY))
                w.bind('<Leave>', lambda e, fr=f: fr.configure(highlightbackground=LINE))
                w.bind('<Enter>', lambda e, cc=c: self._tile_hover(cc, True), add='+')     # Aero: Glaskarte hell
                w.bind('<Leave>', lambda e, cc=c: self._tile_hover(cc, False), add='+')
            c._tile = dict(f=f, l=l, kind=kind, item=item, hot=False, aero=False)
            self._lib_tiles.append(c)
            if kind == 'back':
                self._zeichen_malen(c)
            c.bind('<Configure>', lambda e, cc=c: self._tile_layout(cc), add='+')
            c.bind('<Map>', lambda e, cc=c: self._tile_layout(cc), add='+')          # wieder zu sehen: Karte passend zur Breite
            l.bind('<Configure>', lambda e, cc=c: self._tile_layout(cc), add='+')
            if aero.ACTIVE:
                self._tile_aero(c, True)
            if kind == 'folder' and item.label not in self._lib_pages[cname]:      # (_lib_neu: vorhandene Ordner bleiben stehen)
                self._build_lib_page(cname, item.label, item.entries, folder)
        grid.bind('<Configure>', lambda e, g=grid, cs=cells: self._lib_fit(g, cs, e.width), add='+')
        return grid

    def _lib_neu(self, cname):
        """Ein Add-on hat Kachel-Ordner gebracht oder mitgenommen (AddonAPI.add_tiles, seit 0.193.0): oberste Seite neu, neue Ordner dazu, fehlende
        weg. Die uebrigen Ordner und ihre Bilder bleiben stehen."""
        seiten = getattr(self, '_lib_pages', {}).get(cname)
        if seiten is None:
            return
        entries, hier = dict(sc.CATEGORIES)[cname], self._lib_page_cur.get(cname)
        da = {e.label for e in entries if isinstance(e, sc.Folder)}
        bild = {c._tile['item'].label: c._tile for c in self._lib_tiles if c._tile['kind'] == 'folder'}
        for k in [k for k in seiten if k is None or (k not in da and any(seiten[k] is fr for fr in getattr(self, '_lib_extra', ())))]:
            seiten.pop(k).destroy()
        alt = set(seiten)
        self._lib_tiles = [c for c in self._lib_tiles if c.winfo_exists()]
        self._thumb_items = [t for t in self._thumb_items if t[0].winfo_exists()]
        self._thumbs = {c: b for c, b in self._thumbs.items() if c.winfo_exists()}
        n = len(self._thumb_items)
        self._build_lib_page(cname, None, entries, None)
        self._lib_extra = [fr for fr in getattr(self, '_lib_extra', ()) if fr.winfo_exists()] + [seiten[k] for k in seiten if k not in alt and k is not None]
        neu = self._thumb_items[n:]
        if all(self._thumb_fertig(c, item) for c, item in neu) is False:
            self._render_thumbs(lazy=True)
        else:
            for c in self._lib_tiles:
                t = c._tile
                if t['kind'] == 'folder' and t.get('folder_ph') is None:
                    a = bild.get(t['item'].label)
                    if a is not None and a['item'] is t['item'] and a.get('folder_ph') is not None:
                        t.update(formen=a['formen'], folder_ph=a['folder_ph'])
                        self._zeichen_zeigen(c)
                    else:
                        self._ordner_bilder(nur=c)
        self._lib_show_page(cname, hier if hier in seiten else None)

    def _tile_img(self, item):
        """Mitgebrachtes Kachelbild (scene.TILE_IMG) in Kachelgroesse, ringsum etwas Luft wie bei den Formen -> RGBA oder None"""
        p = sc.TILE_IMG.get(item[0])
        if p is None or not (render.HAVE_PIL and render.ImageTk):
            return None
        from PIL import Image
        try:
            with Image.open(p) as im:
                im = im.convert('RGBA')
            im.thumbnail((self.TILE_W, int(round(self.TILE_TOP * 0.88))), Image.LANCZOS)
            g = Image.new('RGBA', (self.TILE_W, self.TILE_TOP), (0, 0, 0, 0))
            g.paste(im, ((g.size[0] - im.size[0]) // 2, (g.size[1] - im.size[1]) // 2))
            return g
        except Exception:  # noqa - Datei fehlt: HoneyCAD zeichnet die Form
            return None

    def _thumb_fertig(self, c, item):
        """Kachel mit mitgebrachtem Bild: zeigen -> geklappt?"""
        g = self._tile_img(item)
        if g is None:
            return False
        from PIL import Image
        try:
            if aero.ACTIVE:
                self._tile_thumb(c, g)
            else:
                grund = Image.new('RGBA', g.size, PANEL2)
                grund.alpha_composite(g)
                self._thumb_show(c, grund.convert('RGB'))
            return True
        except Exception:  # noqa
            return False

    def _lib_fonts(self):
        """Schriften der Kachel-Beschriftung: normal, dann je einen Bildpunkt kleiner (ein einzelnes Wort zu breit), bis 6 pt"""
        if getattr(self, '_lib_fnts', None) is None:
            import tkinter.font as tkfont
            fam, size = FONT[0], FONT[1]
            px = [int(round(float(self.tk.call('tk', 'scaling')) * q)) for q in (size, 6)]
            self._lib_fnts = [tkfont.Font(self, family=fam, size=size)] + [tkfont.Font(self, family=fam, size=-q) for q in range(px[0] - 1, px[1] - 1, -1)]
        return self._lib_fnts

    def _lib_fit(self, grid, cells, width):
        """Kachel-Beschriftungen einpassen (0.118.0, Nutzer: „manche Beschriftungen passen garnicht in die kacheln, bitte erzeuge eine
        zweite zeile damit alles sauber hineinpasst“): was nicht in eine Zeile passt, bricht in eine zweite um (fit_lines). Die
        Kacheln einer Reihe bekommen gleich viele Zeilen - einzeilige Texte stehen dann mittig. Passt ein einzelnes Wort nicht, wird
        diese eine Beschriftung kleiner geschrieben; auf der Seite mit den Ordnern alle gleich (0.193.1). Laeuft bei jeder Breitenaenderung."""
        if width < 40 or getattr(grid, '_fit_w', None) == width:
            return
        grid._fit_w = width
        fonts = self._lib_fonts()
        tile = (width - 2 * 2 * LIB_PADX) / 2.0 - 2                    # zwei gleich breite Spalten, Abstand je Seite, 1 px Rahmen

        def passt(l, text, ab):
            avail = tile - 2 * (l.winfo_fpixels(l.cget('borderwidth')) + l.winfo_fpixels(l.cget('padx'))) - 2 * LIB_MARGIN
            for i in range(ab, len(fonts)):
                lines = fit_lines(text, fonts[i].measure, avail)
                if lines:
                    return i, lines
            return len(fonts) - 1, fit_lines(text, fonts[-1].measure, avail, force=True)
        stufen = [passt(l, text, 0)[0] for _r, l, text in cells]
        knapp = len(fonts) // 2                                        # (viel zu lange Namen fremder Ordner machen nicht die ganze Seite klein)
        seite = max([i for i in stufen if i <= knapp] or [0]) if getattr(grid, '_ordner', False) else 0
        out = []
        for row, l, text in cells:
            i, lines = passt(l, text, seite)
            out.append((row, l, fonts[i], lines))
        rows = {}
        for row, _l, _f, lines in out:
            rows[row] = max(rows.get(row, 1), len(lines))
        zeile = {id(f): f.metrics('linespace') for _r, _l, f, _t in out}
        hoch = {}
        for row, _l, fnt, _t in out:
            hoch[row] = max(hoch.get(row, 0), zeile[id(fnt)] * rows[row])
        for row, l, fnt, lines in out:                                 # kleinere Schrift: der fehlende Platz wird Rand, sonst waere diese Kachel niedriger als
            rand = 1 + (hoch[row] - zeile[id(fnt)] * rows[row] + 1) // 2      # ihre Nachbarin und darunter schaute ein blanker Streifen heraus (0.193.1)
            l.tk.call(l._w, 'configure', '-text', chr(10).join(lines), '-font', str(fnt), '-height', rows[row], '-pady', rand)   # ohne Uebersetzung (schon uebersetzt)

    # Diese Formen stehen vorn auf dem Ordner (0.193.1, Nutzer: „Warum wirken die Kacheln der Ordner so kaputt? ... Kannst du das hübscher
    # machen?“): groß zuerst, farbig genug fuer den gelben Grund. Ordner ohne Eintrag (fremde Add-ons): _ordner_formen waehlt selbst
    ORDNER_VORN = {
        'Schrauben': ('Schraube mit Gewinde', 'Schraubdom mit Gewinde'), 'Zahnräder': ('Schrägzahnrad', 'Schnecke mit Schneckenrad'),
        'Zahnriemen': ('Zahnriemenscheibe', 'Zahnriemen'), 'Federn': ('Druckfeder', 'Wellenfeder'),
        'Scharniere': ('Scharnier mit Stift', 'Reibungsscharnier'), 'Steckverbinder': ('Rasthaken', 'Gehäusestecker'),
        'Vasen': ('Kugelvase', 'Amphore'), 'Haken': ('Wandhaken', 'Lochwandhaken'), 'Rührwerkzeuge': ('Rührbesen', 'Rührbesen, verdreht'),
        'Kettengeflecht': ('Drachenschuppen', 'Dreieck-Gewebe'), 'QR Code': ('QR-Code',),
        'Ventilkappen': ('Autoventil (AV)', 'Ventilkappe in Figur'), 'Lithophane': ('Bild farbig', 'Mondlampe')}

    def _ordner_formen(self, folder):
        """Die ein oder zwei Kacheln, die vorn auf dem Ordner stehen"""
        es = [e for e, _f in sc.walk_entries(folder.entries)]
        L = [e for n in self.ORDNER_VORN.get(folder.label, ()) for e in es if e[0] == n]

        def gelb(e):
            try:
                r, g, b = (int(str(e[4])[i:i + 2], 16) for i in (1, 3, 5))
            except (ValueError, IndexError):
                return False
            return r > 200 and g > 120 and b < 110
        return L or sorted(es, key=gelb)[:2]

    def _ordner_bilder(self, cache=None, by='', lazy=True, nur=None):
        """Ordner-Kacheln zeichnen: ihre Formen sind freigestellte Kachelbilder (wie im Aero-Design, auch in Hell und Dunkel), aus dem
        Zwischenspeicher oder mitgebracht. -> [(Ordnername, Form, Name im Zwischenspeicher)] der noch fehlenden (_thumb_lazy_step)"""
        import io
        fehlt = []
        for c in ([nur] if nur is not None else self._lib_tiles):
            t = c._tile
            if t['kind'] == 'entry' or not c.winfo_exists():
                continue
            if t['kind'] == 'back':                              # anderes Design: andere Farbe
                if t.get('stil') != self._zeichen_stil():
                    self._zeichen_malen(c)
                continue
            t['formen'] = {}
            for item in self._ordner_formen(t['item']):
                try:
                    im = self._tile_img(item)
                    if im is None and cache is not None:
                        from PIL import Image
                        k = self._thumb_key(item, True, by)
                        png = cache.get(k)
                        if png is None and not lazy:
                            im = self._thumb_neu(item, True, cache, k)
                        elif png is None:
                            fehlt.append((t['item'].label, item, k))
                            png = cache.old(k)
                        if png is not None:
                            im = Image.open(io.BytesIO(png)).convert('RGBA')
                    if im is not None:
                        t['formen'][item[0]] = im
                except Exception:  # noqa - dann ohne diese Form
                    pass
            self._zeichen_malen(c)
        return fehlt

    def _zeichen_stil(self):
        return 'aero' if aero.ACTIVE else THEME_NAME if THEME_NAME in aero.ZEICHEN else 'light'

    def _zeichen_malen(self, c):
        """Bild einer Ordner- oder Zurueck-Kachel zeichnen (aero.folder_img, aero.back_img) und zeigen"""
        t = c._tile
        stil = t['stil'] = self._zeichen_stil()
        t['folder_ph'] = None
        if render.HAVE_PIL and render.ImageTk:
            try:
                if t['kind'] == 'folder':
                    da = t.get('formen') or {}
                    im = aero.folder_img(self._tile_f, [da[e[0]] for e in self._ordner_formen(t['item']) if e[0] in da],
                                         sum(1 for _ in sc.walk_entries(t['item'].entries)), stil)
                else:
                    im = aero.back_img(self._tile_f, stil)
                t['folder_ph'] = render.ImageTk.PhotoImage(im, master=self)
            except Exception:  # noqa - dann das einfache Zeichen
                pass
        self._zeichen_zeigen(c)

    def _zeichen_zeigen(self, c):
        t = c._tile
        if t.get('aero'):
            if t.get('key'):
                self._tile_shape(c, t['key'][0])
            return
        c.delete('all')
        if t.get('folder_ph') is not None:
            c.create_image(self.TILE_W / 2.0, self.TILE_TOP / 2.0, image=t['folder_ph'])
        elif t['kind'] == 'folder':
            self._draw_folder_icon(c, t['item'])
        else:
            self._draw_back_icon(c)

    def _draw_folder_icon(self, c, folder):
        """Einfaches Ordner-Symbol mit der Anzahl (nur ohne Pillow)."""
        col, dark = '#f5b942', '#c98a1c'
        c.create_polygon(22, 22, 44, 22, 50, 29, 78, 29, 78, 56, 22, 56, fill=dark, outline='')
        c.create_polygon(22, 56, 28, 33, 84, 33, 78, 56, fill=col, outline='')
        n = sum(1 for _ in sc.walk_entries(folder.entries))
        c.create_text(50, 46, text=str(n), fill='#5a3a00', font=('Segoe UI', 11, 'bold'))
        c.scale('all', 0, 0, self._tile_f, self._tile_f)

    def _draw_back_icon(self, c):
        """Einfacher Pfeil 'zurueck' (nur ohne Pillow)."""
        col = '#8a8f9c'
        c.create_line(70, 22, 70, 40, 34, 40, fill=col, width=5 * self._tile_f, capstyle='round', joinstyle='round')
        c.create_polygon(26, 40, 42, 28, 42, 52, fill=col, outline='')
        c.scale('all', 0, 0, self._tile_f, self._tile_f)

    # ---- Kacheln im Aero-Design (0.140.0, Nutzer: „Was ich besonders schön finde sind die kacheln ... Schau es dir aus den
    # konzeptgrafiken nur ab und erstelle selber welche ... Auch die kacheln der generatoren usw.“): je Kachel EINE Glaskarte als
    # Canvas-Bild (gerundet, Glanzbogen, weicher Schatten), die Form freigestellt mit Glanz und Schatten darauf; die Beschriftung
    # bleibt das bisherige Label (als Fenster im Canvas, auf dem einfarbigen unteren Teil der Karte) - Umbruch (_lib_fit), Klicks
    # und Ziehen bleiben genau gleich.
    TILE_W, TILE_TOP, _tile_f = 100, 66, 1.0            # Bildflaeche (wie die Kachelbilder) und ihr Faktor - _build_library setzt sie

    def _tile_aero(self, c, on):
        t = getattr(c, '_tile', None)
        if t is None:
            return
        f, l = t['f'], t['l']
        try:
            if on:
                t['aero'] = True
                t['key'] = None
                c.delete('all')
                f.configure(bg=PANEL, highlightthickness=0)
                f.grid_configure(sticky='new')                  # nicht strecken: unter der Karte liegt der Hintergrund der Seite
                c.configure(bg=PANEL, width=self.TILE_W + 2)    # + flacher Rahmen 2: gleiche Breite auch in verborgenen Reitern
                if l.winfo_manager() == 'pack':
                    l.pack_forget()
                l.configure(bg=aero.TILE_FLAT_HOT if t['hot'] else aero.TILE_FLAT)
                c.pack_configure(fill='x')
                c.create_window(self.TILE_W // 2, self.TILE_TOP - 1, window=l, anchor='n', tags='tlabel')
                self._tile_layout(c)
            elif t.get('aero'):
                t['aero'] = False
                t['hot'] = False
                c.delete('all')
                c.configure(bg=PANEL2, width=self.TILE_W, height=self.TILE_TOP)
                c.pack_configure(fill='none')
                f.configure(bg=PANEL2, highlightthickness=1, highlightbackground=LINE)
                f.grid_configure(sticky='nsew')
                l.configure(bg=PANEL2)
                l.pack(pady=(0, 3))
        except tk.TclError:                                     # (das Bild legt danach _render_thumbs auf)
            pass

    def _tile_layout(self, c):
        t = getattr(c, '_tile', None)
        if t is None or not t.get('aero') or not aero.ACTIVE:
            return
        try:
            W = c.winfo_width()                         # auch verborgen (Seite gewechselt): die letzte echte Breite - sonst war die
            if W < 30:                                  # Kachel nach „Zurück“ gestaucht, bis die Maus darüber fuhr (0.181.0)
                W = max(self.TILE_W, int(float(c.cget('width'))))
            top = self.TILE_TOP
            # so hoch wie die flache Kachel (Rahmen 2 + Bild 66 + Beschriftung + 3): Beschriftung 3 px hoeher, Karte endet 3 px ueber
            # dem Rand (darunter ihr Schatten) - vorher je Reihe 3 px hoeher, die letzte Reihe war abgeschnitten (Pruefung 0.140.0)
            H = top + t['l'].winfo_reqheight() + 5
            if int(float(c.cget('height'))) != H:
                c.configure(height=H)
            pl = aero.plane_behind(c, W, H)
            key = (W, H, t['hot'], pl[0] if pl is not None else None)
            if t.get('key') != key:
                t['key'] = key
                hot = t['hot']
                if pl is not None:                      # Milchglas (0.141.0): Karte deckend über dem Ausschnitt an ihrer Stelle
                    ph = aero.wphoto(c, key, lambda: aero.tile_img(W, H, top - 1, hot, pl[1]()), n=2)
                else:
                    ph = aero.photo(c, ('tile', W, H, top - 3, hot, PANEL),
                                    lambda: aero.tile_img(W, H, top - 1, hot, aero.hx(PANEL)))
                t['ph'] = ph
                c.delete('tbg')
                c.create_image(0, 0, anchor='nw', image=ph, tags='tbg')
                c.tag_lower('tbg')
                self._tile_shape(c, W)
            c.coords('tlabel', W / 2.0, top - 1)
        except tk.TclError:
            pass

    def _tile_shape(self, c, W):
        """Bild auf der Glaskarte: freigestellte Form (Kachelbild), Ordner mit Formen und Anzahl oder Zurueck-Pfeil."""
        t = c._tile
        c.delete('tshape')
        top = self.TILE_TOP
        cx, cy = W / 2.0, top / 2.0
        ph = t.get('shape_ph' if t['kind'] == 'entry' else 'folder_ph')
        if ph is not None:
            c.create_image(cx, cy, image=ph, tags='tshape')
        c.tag_raise('tshape', 'tbg')

    def _tile_hover(self, c, on):
        t = getattr(c, '_tile', None)
        if t is None or not t.get('aero') or t['hot'] == on:
            return
        t['hot'] = on
        try:
            t['l'].configure(bg=aero.TILE_FLAT_HOT if on else aero.TILE_FLAT)
        except tk.TclError:
            pass
        self._tile_layout(c)

    def _tile_thumb(self, c, img):
        """Aero: freigestelltes Kachelbild (RGBA) mit Glanz und weichem Schatten auf die Karte setzen."""
        t = getattr(c, '_tile', None)
        if t is None:
            return
        try:
            from PIL import ImageEnhance
            im = img.convert('RGBA')
            a_ = im.split()[3]
            im = ImageEnhance.Brightness(ImageEnhance.Color(im.convert('RGB')).enhance(1.22)).enhance(1.08).convert('RGBA')
            im.putalpha(a_)                              # etwas kraeftiger und heller - Gel wie in der Konzeptgrafik
            im = aero.gloss_shape(im, 0.5)
            sh, _pad = aero.shadowed(im, alpha=0.30, blur=2.0, off=2)
            ph = render.ImageTk.PhotoImage(sh, master=self)
        except Exception:  # noqa
            return
        self._thumbs[c] = ph
        t['shape_ph'] = ph
        if t.get('aero') and t.get('key'):
            self._tile_shape(c, t['key'][0])

    def _thumb_rgba(self, item, o=None):
        """Kachelbild freigestellt (RGBA, Aero): zweimal gezeichnet, vor Schwarz und vor Weiss - aus dem Unterschied folgt die
        Deckkraft jedes Bildpunkts (auch an den geglaetteten Raendern), aus dem schwarzen Bild die Farbe. Gezeichnet auf der
        Grafikkarte wie die Projektbilder im Startmenue (_thumb_draw)."""
        from PIL import Image
        A_, B_ = (np.asarray(im, dtype=np.float32) for im in self._thumb_draw(self._thumb_cam_aero(item), item, ('#000000', '#ffffff'), o))
        al = np.clip(1.0 - (B_ - A_).mean(axis=2) / 255.0, 0.0, 1.0)
        col = np.clip(A_ / np.maximum(al, 1e-3)[..., None], 0.0, 255.0)
        return Image.fromarray(np.dstack([col, al[..., None] * 255.0]).astype(np.uint8), 'RGBA')

    def _thumb_cam_aero(self, item):
        """Aero: Grundformen auf der Glaskarte groesser (wie in der Konzeptgrafik); Generator-Teile sind schon groesser gebaut
        (30 statt 20 mm, _thumb_obj) und bleiben so, sonst ragten sie aus dem Bild."""
        base = self._thumb_cam
        if item[1] in ('chain', 'mech', 'valvefig'):
            return base
        cam = getattr(self, '_thumb_cam_big', None)
        if cam is None:
            cam = self._thumb_cam_big = Camera()
            cam.yaw, cam.pitch, cam.dist = base.yaw, base.pitch, base.dist * 0.74
            cam.set_size(base.w, base.h)
        return cam

    def _lib_show_page(self, cname, folder):
        for key, fr in self._lib_pages[cname].items():
            fr.pack_forget()
        self._lib_pages[cname][folder].pack(side='top', fill='x', padx=6)
        self._lib_page_cur[cname] = folder
        s = self._lib_scroll.get(cname)
        if s is not None:                                        # eine andere Seite beginnt oben
            s['target'] = None
            s['cv'].yview_moveto(0.0)
            self.after_idle(lambda c=cname: self._lib_resized(c))

    def _lib_scroll_area(self, cname):
        """Kachel-Seiten eines Reiters in einer scrollbaren Flaeche (0.118.1, Nutzer: „ja, bitte gerne verbauen, dazu erweitern wir das
        seitliche menü rechts für den scrollbalken“ - vorher war z. B. „Ösenhaken“ im maximierten Fenster unter dem Rand verborgen).
        Wie die Eigenschaften links: die Leiste erscheint nur, wenn die Seite hoeher ist als der Platz, das Mausrad scrollt (weich,
        wenn eingestellt). Ihr Platz bleibt immer frei - die Kacheln behalten ihre Breite."""
        tf = self.tab_frames[cname]
        wrap = tk.Frame(tf, bg=PANEL)
        wrap.pack(side='top', fill='both', expand=True)
        # ohne yscrollincrement: Tk rundet sonst jede Lage auf dessen Vielfache - das Ende der Seite waere nicht ganz erreichbar
        cv = tk.Canvas(wrap, bg=PANEL, highlightthickness=0, bd=0, width=1, height=1)
        sb = ttk.Scrollbar(wrap, orient='vertical', command=aero.scroll_cmd(cv))
        cv.grid(row=0, column=0, sticky='nsew')
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_columnconfigure(1, minsize=self._lib_sbw)     # Platz der Leiste immer frei halten
        inner = tk.Frame(cv, bg=PANEL)
        win = cv.create_window(0, 0, anchor='nw', window=inner)
        s = dict(cname=cname, wrap=wrap, cv=cv, sb=sb, inner=inner, win=win, target=None, job=None)
        self._lib_scroll[cname] = s
        cv.configure(yscrollcommand=lambda lo, hi, s=s: self._lib_sb_set(s, lo, hi))
        inner.bind('<Configure>', lambda e, c=cname: self._lib_resized(c))
        cv.bind('<Configure>', lambda e, s=s: (s['cv'].itemconfigure(s['win'], width=e.width), self._lib_resized(s['cname'])))
        return s

    def _lib_resized(self, cname):
        """Seite gewechselt oder Groesse geaendert: Scrollbereich anpassen; passt jetzt alles hinein, zurueck nach oben."""
        s = self._lib_scroll.get(cname)
        if s is None:
            return
        cv = s['cv']
        try:
            h = max(1, s['inner'].winfo_reqheight())
            cv.configure(scrollregion=(0, 0, max(1, cv.winfo_width()), h))
            if h <= cv.winfo_height():
                s['target'] = None
                cv.yview_moveto(0.0)
        except tk.TclError:
            pass

    def _lib_sb_set(self, s, lo, hi):
        """Scrollleiste der Kacheln nur zeigen, wenn die Seite hoeher ist als der Platz (ihr Platz bleibt frei)."""
        s['sb'].set(lo, hi)
        need = float(lo) > 0.0 or float(hi) < 1.0
        if need and not s['sb'].winfo_manager():
            s['sb'].grid(row=0, column=1, sticky='ns')
        elif not need and s['sb'].winfo_manager():
            s['sb'].grid_remove()

    def _lib_scroll_of(self, w):
        """Die scrollbare Kachel-Flaeche, in der das Fenster-Element w liegt, sonst None"""
        x = w
        areas = {id(s['wrap']): s for s in getattr(self, '_lib_scroll', {}).values()}
        while x is not None:
            if id(x) in areas:
                return areas[id(x)]
            x = getattr(x, 'master', None)
        return None

    def _lib_wheel_scroll(self, s, dirn):
        """Kachel-Seite mit dem Mausrad scrollen - wie die Eigenschaften: weich (das Ziel wandert je Raste um 90 Pixel, die Ansicht
        gleitet hinterher) oder, wenn „weich scrollen“ aus ist, in Schritten von 60 Pixeln."""
        cv = s['cv']
        h = float(max(1, s['inner'].winfo_reqheight()))
        top = max(0.0, 1.0 - cv.winfo_height() / h)
        if not self.settings.get('smooth_scroll', True):
            cv.yview_moveto(min(top, max(0.0, cv.yview()[0] + dirn * 60.0 / h)))
            aero.paint_now(cv)
            return
        cur = s['target'] if s['target'] is not None else cv.yview()[0]
        s['target'] = min(top, max(0.0, cur + dirn * 90.0 / h))
        if not s['job']:
            s['job'] = self.after(10, lambda: self._lib_wheel_tick(s))

    def _lib_wheel_tick(self, s):
        s['job'] = True                                           # laeuft (siehe _prop_scroll_tick)
        tgt = s['target']
        if tgt is None:
            s['job'] = None
            return
        cv = s['cv']
        try:
            cur = cv.yview()[0]
            h = float(max(1, s['inner'].winfo_reqheight()))
        except tk.TclError:
            s['job'] = None
            return
        st = s.setdefault('glide', {})
        nxt = glide_step(st, cur, tgt, h)
        cv.yview_moveto(nxt)
        self._paint_now(st)
        if nxt == tgt:
            s['target'] = None
            s['job'] = None
            return
        s['job'] = self.after(glide_wait(st), lambda: self._lib_wheel_tick(s))

    def _lib_open_folder(self, cname, folder):
        self._lib_show_page(cname, folder.label)

    @staticmethod
    def _thumb_obj(item):
        """Die Form einer Kachel fuer ihr Bild"""
        from . import kachelbau
        return kachelbau.form(item)

    def _thumb_key(self, item, glas, by):
        """Name des Kachelbilds im Zwischenspeicher: freigestellt (glas: Aero, Ordner) oder auf dem Grund der Kachel"""
        from . import thumbcache
        cam = self._thumb_cam_aero(item) if glas else self._thumb_cam
        if glas:
            return thumbcache.key('rgba', item[0], item[1], sorted(item[2].items()), item[3], item[4], cam.w, cam.h, cam.yaw, cam.pitch, cam.dist,
                                  render.EDGE, by=by)
        return thumbcache.key(item[0], item[1], sorted(item[2].items()), item[3], item[4], PANEL2, cam.w, cam.h, cam.yaw, cam.pitch, cam.dist, by=by)

    def _thumb_neu(self, item, glas, cache, k, o=None):
        """Kachelbild zeichnen und merken -> Bild"""
        import io
        img = self._thumb_img(item, glas, o)
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        cache.put(k, buf.getvalue())
        self._thumb_built += 1
        return img

    def _render_thumbs(self, lazy=False):
        """Kachelbilder der Bibliothek. Fertige Bilder kommen aus dem Zwischenspeicher (thumbcache: neben den Einstellungen, gilt
        nur fuer genau diesen Programmstand und Hintergrund); nur fehlende werden gebaut und gezeichnet. lazy (Designwechsel; Aero seit
        0.140.0, Hell und Dunkel seit 0.174.1; Programmstart seit 0.191.0): fehlende Kachelbilder entstehen danach einzeln im Leerlauf
        (_thumb_lazy), bis dahin steht das Bild des vorigen Programmstands da. Der erste Start nach jedem Update dauerte vorher 10 s."""
        job = getattr(self, '_thumb_lazy', None)
        if job is not None:                                      # alter Leerlauf-Bau (frueherer Wechsel) verfaellt
            try:
                self.after_cancel(job)
            except (tk.TclError, ValueError):
                pass
            self._thumb_lazy = None
        self._thumb_bau_zu()
        self._thumbs = {}
        pend = []
        pil = bool(render.HAVE_PIL and render.ImageTk)
        cache = None
        if pil:
            import io
            from . import thumbcache
            from PIL import Image
            cache = thumbcache.shared(os.path.join(os.path.dirname(SETTINGS_FILE), thumbcache.NAME))
        cam = self._thumb_cam
        n = max(1, len(self._thumb_items))
        self._thumb_built = 0                                    # so viele mussten neu gebaut werden (Test, Messung)
        glas = bool(aero.ACTIVE and pil)                         # Aero: freigestellt (RGBA) fuer die Glaskarten
        by = gl_stand() if getattr(self, 'gpu', None) is not None else 'cpu'
        for i, (c, item) in enumerate(self._thumb_items):
            try:
                if self._thumb_fertig(c, item):
                    continue
                if pil:
                    k = self._thumb_key(item, glas, by)
                    png = cache.get(k)
                    if png is None and lazy:
                        if not glas:
                            c.delete('all')                      # (das alte Bild hat noch den Hintergrund des vorigen Designs)
                        pend.append((c, item, k))                # die Form folgt im Leerlauf
                        png = cache.old(k)
                        if png is None:
                            continue                             # leere Karte
                    if png is None:
                        self._sp(T('Vorschaubild: %s') % T(item[0]), 0.25 + 0.14 * i / n)
                        img = self._thumb_neu(item, glas, cache, k)
                    else:
                        img = Image.open(io.BytesIO(png))
                        img.load()
                    if glas:
                        self._tile_thumb(c, img)
                        continue
                    self._thumb_show(c, img)
                else:
                    self._thumb_r.draw_scene(c, cam, [self._thumb_obj(item)], set(), grid=False, gizmo=False,
                                             bg=PANEL2)
            except Exception:  # noqa
                pass
        pend += self._ordner_bilder(cache, by, lazy)
        if pend:
            self._thumb_lazy_step(pend, cache)
        elif cache is not None:
            cache.save()

    def _thumb_img(self, item, glas, o=None):
        """Kachelbild neu zeichnen: freigestellt fuer die Glaskarten (Aero), sonst auf dem Grund der Kachel. o = fertige Form"""
        if glas:
            return self._thumb_rgba(item, o)
        return self._thumb_draw(self._thumb_cam, item, (PANEL2,), o)[0]

    def _thumb_draw(self, cam, item, bgs, o=None):
        """Form einer Kachel vor den Hintergruenden bgs zeichnen -> RGB-Bilder. Auf der Grafikkarte (Aero seit 0.140.0, alle Designs seit
        0.191.0: 2 statt 40 ms je Bild), ohne sie auf der CPU"""
        from . import npmesh
        o = o or self._thumb_obj(item)
        edges = item[1] not in ('chain', 'mech')                 # Generator-Teile ohne Kantenlinien: bei 100 x 66 Bildpunkten faerben die vielen Kanten das Bild sonst schwarz
        g = getattr(self, 'gpu', None)
        if g is not None:
            keep = {k: getattr(g, k) for k in ('wire', 'vmode', 'xray', 'draw_edges', 'interacting', 'decals', 'hole_alpha',
                                                'backdrop', 'overlay', 'raw', '_raw') if hasattr(g, k)}
            held = g.held() if hasattr(g, 'held') else None
            arr0 = set(npmesh._ARR)
            try:
                g.wire, g.vmode, g.xray, g.interacting, g.decals, g.hole_alpha = False, 0, False, False, [], 255
                g.draw_edges = edges
                g.backdrop = g.overlay = None
                # Roh-Netze (z. B. das Netz des Deformers) gehoeren nicht ins Kachelbild; getauscht statt geleert, damit ihre
                # Puffer auf der Grafikkarte bleiben (kein neues Hochladen danach)
                if 'raw' in keep:
                    g.raw = []
                if '_raw' in keep:
                    g._raw = {}
                return [g.render(cam, [o], set(), getattr(self, 'plane', 200), 10, grid=False, gizmo=False, bg=c).convert('RGB') for c in bgs]
            except Exception as ex:  # noqa
                print('Kachelbild auf der Grafikkarte nicht moeglich (CPU):', ex, file=sys.stderr)
            finally:
                for k, v in keep.items():
                    setattr(g, k, v)
                # das Kachel-Netz gleich wieder freigeben (Grafik- und Arbeitsspeicher): sonst hielt der Renderer nach dem ersten
                # Aero-Kachelbau alle 91 Kachel-Netze fest, bis die naechste Aenderung aufraeumte (gemessen 92 statt 1 Eintrag)
                if held is not None:
                    try:
                        g.trim(held, frames=0)
                        npmesh.trim(arr0 | held)
                    except Exception:  # noqa
                        pass
        self._thumb_r.draw_edges = edges
        try:
            return [self._thumb_r.render_pil(cam, [o], set(), grid=False, gizmo=False, ss=3, bg=c).convert('RGB') for c in bgs]
        finally:
            self._thumb_r.draw_edges = True

    def _thumb_show(self, c, img):
        """Hell und Dunkel: fertiges Bild auf seine Kachel legen"""
        ph = render.ImageTk.PhotoImage(img)
        self._thumbs[c] = ph
        c.delete('all')
        c.create_image(0, 0, anchor='nw', image=ph)

    # Formen, deren erster Bau am Stueck lange rechnet (gemessen 0.140.0: Drachenschuppen 0,55 s - Minkowski-Summe in chainmail,
    # haelt den GIL; Schnecke 0,4 s, Kegelraeder 0,3 s, Text-Schild 0,2 s) - im Leerlauf-Bau zuletzt und nur in Bedienpausen
    THUMB_HEAVY = frozenset(('chain', 'mech', 'sign', 'text', 'valvefig'))
    THUMB_IDLE_MS = 400                                  # so lange ohne Eingabe (Maus, Tasten) gilt als Bedienpause
    THUMB_WAIT_MAX = 30.0                                # laenger wartet keine schwere Form (Sicherheit, falls nie eine Pause kommt)

    def _user_idle_ms(self):
        """Millisekunden seit der letzten Eingabe am Rechner (Tk: tk inactive); nicht ermittelbar = sehr lange."""
        try:
            v = int(self.tk.call('tk', 'inactive'))
        except (tk.TclError, ValueError):
            return 1 << 30
        return v if v >= 0 else 1 << 30

    def _thumb_bau_zu(self):
        """Hilfsprozess, der Formen fuer Kachelbilder baut, beenden"""
        b, self._thumb_bau = getattr(self, '_thumb_bau', None), None
        if b is not None:
            b.zu()

    def _thumb_lazy_step(self, pend, cache, first=True):
        """Ein fehlendes Kachelbild zeichnen (~25 ms), dann Tk Luft lassen und das naechste - das Fenster bleibt bedienbar. Die Formen
        der Generatoren baut seit 0.191.0 ein Hilfsprozess (kachelbau); hier wird nur gezeichnet. Geht das nicht, entstehen sie wie
        die Texte (THUMB_HEAVY) hier, aber nur in Bedienpausen (THUMB_IDLE_MS ohne Eingabe): ihr erster Bau rechnet bis 0,6 s am
        Stueck, das hakte sonst mitten in einer Mausbewegung. Die Bilder selbst bleiben gleich."""
        from . import kachelbau
        self._thumb_lazy = None
        if first:
            pend.sort(key=lambda p: (0.5 if isinstance(p[0], str) else 1) if p[1][1] in kachelbau.ARTEN else 2 * (p[1][1] in self.THUMB_HEAVY))      # stabil: leichte zuerst, dann die fuer die Ordner
            self._thumb_wait0 = None
            self._thumb_bau_zu()
            bau = list({id(p[1]): p[1] for p in pend if p[1][1] in kachelbau.ARTEN}.values())      # (eine Form fuer Kachel und Ordner)
            if bau:
                self._thumb_bau = kachelbau.Bau(bau)
            self._thumb_lazy = self.after(60, lambda: self._thumb_lazy_step(pend, cache, False))
            return
        import io
        from PIL import Image
        while pend:
            c, item, k = pend[0]                                 # c = Kachel oder Name des Ordners
            o, png = False, cache.get(k)                         # (eben fuer den Ordner gezeichnet: gleich nehmen)
            if png is None and self._thumb_bau is not None and item[1] in kachelbau.ARTEN:
                o = self._thumb_bau.hole(item)
                if o is None:                                    # noch nicht fertig
                    self._thumb_lazy = self.after(40, lambda: self._thumb_lazy_step(pend, cache, False))
                    return
            if png is None and not o and item[1] in self.THUMB_HEAVY and self._user_idle_ms() < self.THUMB_IDLE_MS:
                w0 = getattr(self, '_thumb_wait0', None)
                if w0 is None:
                    self._thumb_wait0 = w0 = time.perf_counter()
                if time.perf_counter() - w0 < self.THUMB_WAIT_MAX:
                    self._thumb_lazy = self.after(120, lambda: self._thumb_lazy_step(pend, cache, False))
                    return
            self._thumb_wait0 = None
            pend.pop(0)
            try:
                ordner = isinstance(c, str)
                if not ordner and not c.winfo_exists():
                    continue
                glas = ordner or bool(aero.ACTIVE)               # (ein Designwechsel bricht den alten Leerlauf-Bau ab)
                if png is not None:
                    img = Image.open(io.BytesIO(png))
                    img.load()
                else:
                    img = self._thumb_neu(item, glas, cache, k, o or None)
                if ordner:                                       # (ueber den Namen: ein Add-on kann die Seite inzwischen neu gebaut haben)
                    for q in self._lib_tiles:
                        if q._tile['kind'] == 'folder' and q._tile['item'].label == c and q.winfo_exists():
                            q._tile.setdefault('formen', {})[item[0]] = img
                            self._zeichen_malen(q)
                else:
                    self._tile_thumb(c, img) if glas else self._thumb_show(c, img)
            except Exception:  # noqa
                continue
            if png is None:
                break
        if pend:
            if self._thumb_built % 30 == 0:                      # falls HoneyCAD vorher zugeht
                cache.save()
            self._thumb_lazy = self.after(15, lambda: self._thumb_lazy_step(pend, cache, False))
        else:
            self._thumb_bau_zu()
            try:
                cache.save()
            except Exception:  # noqa
                pass

    def _show_tab(self, name):
        for n, fr in self.tab_frames.items():
            if n != name:                                        # der offene Reiter bleibt haengen: kurz aus- und wieder eingehaengt zeichnete Tk seine Seite nicht neu (leer)
                fr.pack_forget()
            self.tab_btns[n].set_active(n == name)
        if not self.tab_frames[name].winfo_manager():
            self.tab_frames[name].pack(fill='both', expand=True)
        self._cur_tab = name

    def _sync_list(self):
        gew_ = set(map(id, self.sel))                    # (als Menge: bei Hunderten Teilen sonst Millionen Vergleiche je Bild)
        sig = tuple((o.id, o.name, o.hidden, o.locked, id(o) in gew_) for o in self.objs)
        if sig == self._list_sig:
            return
        self._list_sig = sig
        self._in_list = True
        lb = self.listbox
        lb.delete(0, 'end')
        for o in self.objs:
            tag = (T('  (versteckt)') if o.hidden else '') + (T('  [gesperrt]') if o.locked else '')
            lb.insert('end', ('○ ' if o.hidden else '● ') + T(o.name) + tag)
            if o.hidden:
                lb.itemconfig('end', fg=MUTED)
        for i, o in enumerate(self.objs):
            if o in self.sel:
                lb.selection_set(i)
        self._in_list = False

    def _on_list_select(self, _):
        if getattr(self, '_in_list', False):
            return
        if busy.active():                         # Pfeiltaste oder Strg+A mitten in einer Rechnung: die Auswahl bleibt, die Liste zeigt sie gleich wieder
            self._list_sig = None
            self.after_idle(self._sync_list)
            return
        idx = self.listbox.curselection()
        self.sel = [self.objs[i] for i in idx if i < len(self.objs)]
        self._list_sig = tuple((o.id, o.name, o.hidden, o.locked, o in self.sel) for o in self.objs)
        self._sync_panel()
        self.request_redraw()

    def cmd_toggle_hide(self):
        if not self.sel:
            return
        self.push_undo()
        hide = not all(o.hidden for o in self.sel)
        for o in self.sel:
            o.hidden = hide
            o.touch()
        if hide:
            self.sel = []
        self._selection_changed()

    def cmd_show_all(self):
        if not any(o.hidden for o in self.objs):
            return
        self.push_undo()
        for o in self.objs:
            if o.hidden:
                o.hidden = False
                o.touch()
        self._selection_changed()

    def cmd_toggle_lock(self):
        if not self.sel:
            return
        self.push_undo()
        lock = not all(o.locked for o in self.sel)
        for o in self.sel:
            o.locked = lock
        self._selection_changed()
        self.hint('Gesperrt' if lock else 'Entsperrt')

    def cmd_import(self):
        p = filedialog.askopenfilename(parent=self, initialdir=self._work_dir(), title='STL/OBJ/GLB importieren',
                                       filetypes=[('3D-Modelle', '*.stl *.obj *.glb *.gltf'), ('Alle', '*.*')])
        if not p:
            return
        from . import busy
        try:
            self._import_datei(p)
        except busy.Cancelled:
            self.hint('Import abgebrochen')
        finally:
            self._import_fertig = None
            self.configure(cursor='')

    def _import_datei(self, p):
        """Eine 3D-Datei importieren. Lesen, Farben uebertragen und Ausduennen rechnen seit 0.191.0 neben dem Fenster her (_im_faden).
        Wirft busy.Cancelled"""
        from . import glbio
        glb = p.lower().endswith(('.glb', '.gltf'))

        def lesen():
            o = sc.import_mesh(p)
            return o, glbio.LAST_NOTE[0] if glb else '', glbio.color_info(p) if glb else None      # Farben/Textur in der Datei? (seit 0.151.0)
        self.configure(cursor='watch')
        try:
            o, note, tex = self._im_faden(lesen, 'Datei wird gelesen ...')
        except Exception as ex:  # noqa
            self.hint('')
            messagebox.showerror('Import', 'Datei konnte nicht gelesen werden:\n%s' % ex)
            return
        self.hint('')
        self.configure(cursor='')
        if note:
            messagebox.showinfo('Import', note)
        n0 = len(o.base)
        self._import_texture = False
        sz = self._import_size_dialog(os.path.basename(p), o.size, n0, o, **(dict(tex=tex) if tex else {}))
        if sz is None:
            return
        if getattr(self, '_import_texture', False):
            self.configure(cursor='watch')
            scale = max(sz) / max(max(o.size), 1e-9)
            try:
                o = self._im_faden(lambda: sc.import_mesh(p, texture=True, scale=scale), 'Textur wird übertragen ...', dict(frac=0.3))
                n0 = len(o.base)
            except Exception as ex:  # noqa
                messagebox.showerror('Import', 'Textur konnte nicht gelesen werden:\n%s\n\nDas Modell wird ohne Textur importiert.' % ex)
            self.configure(cursor='')
        o.size = [float(v) for v in sz]
        o.pos[2] = o.size[2] / 2
        o.touch()
        red = None
        lvl = getattr(self, '_import_level', 'none')
        if n0 >= IMPORT_REDUCE_MIN and lvl != 'none':
            red = self._import_reduce(o, dict((k, t) for k, _l, t in IMPORT_REDUCE)[lvl])
            if red is not None:
                o = red[0]
        if getattr(self, '_import_mode', 'plain') == 'param':
            o2 = self._import_parametric(o, os.path.basename(p))
            if o2 is None:
                return
            o = o2
        if len(o.base) > IMPORT_VIEL[self.gpu is not None] and not messagebox.askyesno(
                'Import', T('Das Modell hat %s Dreiecke und wird die Darstellung stark verlangsamen.\n'
                            'Trotzdem importieren?') % fmt_n(len(o.base))):
            return
        self.push_undo()
        self.objs.append(o)
        self.sel = [o]
        self._selection_changed()
        self.view_fit()
        if red is not None:
            self.hint(T('%s importiert: %s statt %s Dreiecke, Abweichung höchstens %s mm - %s x %s x %s mm') % (
                os.path.basename(p), fmt_n(len(o.base)), fmt_n(n0), fmt(round(red[1]['dev'], 3)), *[fmt(round(v, 2)) for v in o.size]))
        else:
            self.hint(T('%s importiert (%s Dreiecke) - %s x %s x %s mm') % (
                os.path.basename(p), fmt_n(len(o.base)), *[fmt(round(v, 2)) for v in o.size]))
        if getattr(o, 'recon', None) is not None and getattr(self, '_recon_msg', None):
            self.hint(self._recon_msg)

    def _import_reduce(self, o, tol, size=None):
        """Netz beim Import ausduennen, ohne Details zu verlieren (seit 0.112.7): Kanten zusammenziehen nach dem Quadrik-Fehlermass
        (Garland/Heckbert, wie Blender "Decimate" und MeshLab), aber nur, solange die urspruengliche Oberflaeche hoechstens tol mm
        (bei der eingestellten Groesse) vom neuen Netz entfernt bleibt - an Kanten, Augen, Rinde ... bleiben die Punkte, glatte
        Flaechen bekommen grosse Dreiecke. Alle Punkte bleiben Originalpunkte, keine Flaeche klappt um, ein geschlossenes Netz bleibt
        geschlossen (hc.deform.simplify, Rust). Danach nachgemessen (deform.deviation). -> (neues Objekt, Bericht) oder None.
        Wirft busy.Cancelled. Was „Vorab ausrechnen“ schon gerechnet hat, gilt auch fuer den Import (_import_fertig)"""
        import numpy as np
        from . import busy, deform as df
        size = [float(v) for v in (size if size is not None else o.size)]
        alt = getattr(self, '_import_fertig', None)
        if alt is not None and alt[0] is o and alt[1] == (float(tol), size):
            return alt[2]
        q = o.clone()
        q.size = list(size)
        q.pos[2] = size[2] / 2                                               # steht auf der Platte, wie danach das importierte Objekt
        q.touch()
        self.configure(cursor='watch')
        box = dict(frac=0.1)

        def weiter(frac, text=None):
            if box.get('stop'):
                raise busy.Cancelled()
            box.update(frac=frac, text=text)

        def rechnen():
            A, cols = sc.world_tri_array(q)
            A = np.asarray(A, dtype=np.float64).reshape(-1, 3, 3)
            V, F, ok = df.weld(A)
            C, pal = None, None
            if cols is not None and not isinstance(cols, str):
                names = {}
                C = np.asarray([names.setdefault(c, len(names)) for c in cols], dtype=np.int64)[ok]
                pal = [None] * len(names)
                for c_, i_ in names.items():
                    pal[i_] = c_
            weiter(0.35)
            res = df.simplify(V, F, C, float(tol))
            if res is None or len(res[1]) >= 0.97 * len(F):
                return None
            weiter(0.75, 'Abweichung wird nachgemessen ...')
            dev = df.deviation(V, F, res[0], res[1], keep=res[3]['keep'], neu=res[3]['neu'])
            if dev is None:
                return None
            cl = [pal[c] for c in np.asarray(res[2]).tolist()] if pal is not None and len(pal) > 1 else None
            o2 = sc.mesh_from_array(res[0][res[1]], o.color, o.name, cl)
            o2.hole, o2.locked = o.hole, o.locked
            return o2, dict(tris0=int(len(F)), tris=int(len(res[1])), dev=float(max(dev)), tol=float(tol))
        try:
            r = self._im_faden(rechnen, T('Netz wird ausgedünnt (Abweichung höchstens %s mm) ...') % fmt_de(tol), box)
        except Exception:  # noqa - dann eben unveraendert
            r = None
        finally:
            self.hint('')
            self.configure(cursor='')
        self._import_fertig = (o, (float(tol), size), r)
        return r

    def _import_parametric(self, o, name):
        """Parametrischer Import: Flaechen erkennen und Punkte exakt einrasten (hc.reconstruct), mit Ladebalken und „Abbrechen“.
        Seit 0.177.0 im Hilfsprozess (vorher stand das ganze Fenster) und mit Vorpruefung: eine frei geformte Figur hat keine Ebenen und
        Zylinder, das wird vor der langen Rechnung gesagt. -> neues Objekt, o (normal importieren) oder None (abgebrochen)"""
        import numpy as np
        from . import busy, reconstruct
        T = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3)
        self.configure(cursor='watch')
        try:
            share = self._im_faden(lambda: reconstruct.regular_share(T), 'Parametrischer Import: %s ...' % name) if len(T) > 5000 else 1.0
        except Exception:  # noqa - dann ohne Vorpruefung
            share = 1.0
        if share < IMPORT_REGULAR_MIN:
            self.configure(cursor='')
            a = messagebox.askyesnocancel('Import', i18n.T(
                'Dieses Modell ist frei geformt, zum Beispiel eine Figur: nur rund %d %% der Oberfläche sind Ebenen, Zylinder, Kegel oder '
                'Kugeln. Der parametrische Import bringt hier nichts und kann bei %s Dreiecken sehr lange rechnen.\n\n'
                'Normal importieren? (Nein = trotzdem parametrisch)') % (round(100 * share), fmt_n(len(T))))
            if a is None:
                self.hint('Import abgebrochen')
                return None
            if a:
                return o
        self._busy_begin()
        try:
            res = reconstruct.job(T)
        except busy.Cancelled:
            self._busy_end()
            self.configure(cursor='')
            if messagebox.askyesno('Import', 'Parametrischer Import abgebrochen.\n\nDas Modell normal importieren?'):
                return o
            self.hint('Import abgebrochen')
            return None
        except Exception as ex:  # noqa
            self._busy_end()
            self.configure(cursor='')
            messagebox.showerror('Import', 'Parametrischer Import fehlgeschlagen:\n%s\n\nDas Modell wird normal importiert.' % ex)
            return o
        self._busy_end()
        self.configure(cursor='')
        o2 = sc.mesh_from_array(res['T'], o.color, o.name)
        o2.recon = dict(gid=[int(g) for g in res['gid']], info=dict(res['info']))
        # Originalnetz (relativ zur Objektmitte) fuer die Kantenabrundung behalten: die Kantenzug-Rollkugel arbeitet auf dem
        # unzerteilten Original sauberer und schneller als auf den eingerasteten Teilflaechen
        o2.recon['T0'] = (T - np.asarray(o2.pos, dtype=np.float64)).astype('f4')
        o2.recon['T0_size'] = [float(v) for v in o2.size]
        if res.get('N') is not None:
            # Schattier-Normalen der erkannten Flaechen (Einheitskoordinaten wie das Netz): gebogene Flaechen glatt
            Nu = np.asarray(res['N'], dtype=np.float64) * np.asarray(o2.size, dtype=np.float64)
            Nu /= np.maximum(np.linalg.norm(Nu, axis=-1, keepdims=True), 1e-30)
            o2.recon['N'] = Nu.astype('f4')
        o2.pos[2] = o2.size[2] / 2
        o2.touch()
        inf = res['info']
        ty = inf['types']
        self._recon_msg = ('Parametrisch importiert: %d Ebenen, %d Zylinder, %d Kegel, %d Kugeln, %d Tori, %d Dreiecke ohne Zuordnung - '
                           'Punkte um max. %.3f mm eingerastet (%.0f s)' % (ty.get('plane', 0), ty.get('cylinder', 0),
                                                                        ty.get('cone', 0), ty.get('sphere', 0),
                                                                        ty.get('torus', 0), inf['free'], inf['max_move'], inf['time']))
        return o2

    def cmd_import_svg(self):
        """SVG importieren: Vorschau-Dialog (Detail, Hoehe, Groesse, %) -> Teile einzeln benannt, gruppiert, in der Mitte."""
        from . import svgimport, svgdialog
        p = filedialog.askopenfilename(parent=self, initialdir=self._work_dir(), title='SVG importieren',
                                       filetypes=[('SVG-Grafik', '*.svg'), ('Alle', '*.*')])
        if not p:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            doc = svgimport.load_svg(p)
            if not doc.shapes:
                raise ValueError('Keine gefüllten Flächen in der SVG-Datei gefunden')
            res = svgdialog.ask(self, p, doc, dict(detail=6, height=1.0))
        except Exception as ex:  # noqa
            messagebox.showerror('Import', 'Datei konnte nicht gelesen werden:\n%s' % ex)
            return
        finally:
            self.configure(cursor='')
        if res is None:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            parts = svgimport.build_parts(doc, res['detail'], res['height'], res['size'])
            objs = [sc.mesh_from_array(A, col, name) for name, col, A in parts]
            if not objs:
                raise ValueError('Keine Dreiecke gefunden')
            name = os.path.splitext(os.path.basename(p))[0]
            if len(objs) == 1:
                g = objs[0]
                g.name = name
            else:
                g = self._gruppe_bauen(objs)
                if g is None:
                    raise ValueError('Gruppe ist leer')
                g.name = name
        except busy.Cancelled:
            self.hint('Import abgebrochen')
            return
        except Exception as ex:  # noqa
            messagebox.showerror('Import', 'Berechnung fehlgeschlagen:\n%s\n\n(Tipp: Detail verringern)' % ex)
            return
        finally:
            self.configure(cursor='')
        self.push_undo()
        self.objs.append(g)
        self.sel = [g]
        self._selection_changed()
        self.view_fit()
        self.hint('%s importiert: %d Objekte - %.1f x %.1f x %.1f mm' % (
            os.path.basename(p), len(objs), g.size[0], g.size[1], g.size[2]))

    def cmd_svg_generator(self, path=None):
        """SVG Generator: Bild -> Farbflaechen -> SVG speichern oder direkt als benannte, gruppierte Teile uebernehmen."""
        from . import svggendialog, svgimport
        if path is None:
            path = filedialog.askopenfilename(parent=self, initialdir=self._work_dir(), title='Bild für den SVG Generator öffnen',
                                              filetypes=svggendialog.image_types())
            if not path:
                return
        res = svggendialog.ask(self, path)
        if res is None:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            parts = res.get('parts')                         # fertig aus dem Fenster (Grundplatte, Magnete, Toleranz)
            if parts is None:
                parts = svgimport.build_parts(res['doc'], res.get('detail', 11), res['height'], res['size'])
            objs = [sc.mesh_from_array(A, col, name) for name, col, A in parts]
            if not objs:
                raise ValueError('Keine Dreiecke gefunden')
            if len(objs) == 1:
                g = objs[0]
            else:
                g = self._gruppe_bauen(objs)
                if g is None:
                    raise ValueError('Gruppe ist leer')
            g.name = res['name']
        except busy.Cancelled:
            self.hint('Import abgebrochen')
            return
        except Exception as ex:  # noqa
            messagebox.showerror('SVG Generator', 'Berechnung fehlgeschlagen:\n%s' % ex)
            return
        finally:
            self.configure(cursor='')
        self.push_undo()
        self.objs.append(g)
        self.sel = [g]
        self._selection_changed()
        self.view_fit()
        self.hint('%s vektorisiert: %d Teile - %.1f x %.1f x %.1f mm' % (
            res['name'], len(objs), g.size[0], g.size[1], g.size[2]))

    def cmd_color_plate(self):
        """Farbplatte und Mal-Anleitung fuer das markierte Motiv (seit 0.150.0)."""
        from . import colorplatemode
        return colorplatemode.open_tool(self)

    def _show_gpu_problem(self):
        """Hinweis, wenn GPU-Anzeige / schnelle Booleans fehlen (nur einmal je Meldung)."""
        msg = self._gpu_problem
        if self.settings.get('hinweis_gpu') == msg:
            return
        if getattr(sys, 'frozen', False):
            tip = ('Bitte Grafiktreiber aktualisieren (OpenGL 3.3 nötig) und HoneyCAD nicht über '
                   'Remote-Desktop oder eine virtuelle Maschine starten.')
        else:
            tip = ('Bitte HoneyCAD neu starten und die Frage nach den Paketen mit "Ja" beantworten '
                   '(oder in einer Konsole:  pip install --target libs moderngl manifold3d).')
        messagebox.showwarning('HoneyCAD - nur CPU-Modus',
                               'HoneyCAD läuft ohne GPU-Beschleunigung, das ist deutlich langsamer.\n\n%s\n\n%s'
                               % (msg, tip))
        self.settings['hinweis_gpu'] = msg
        save_settings(self.settings)

    def cmd_update(self):
        """Update (0.170.0): auf GitHub nach einer neuen Version sehen und sie einspielen (hc/updatemode.py)"""
        w = getattr(self, '_update_win', None)
        if w is not None and w.win.winfo_exists():
            w.win.lift()
            return
        from .updatemode import UpdateWin
        self._update_win = UpdateWin(self)

    def cmd_update_file(self):
        """Update aus RAR/ZIP: entpacken, Dateien ersetzen. EXE-Version: nach dem Schliessen automatisch."""
        from . import updater
        frozen = getattr(sys, 'frozen', False)
        p = filedialog.askopenfilename(parent=self, title='Update-Archiv wählen (RAR oder ZIP)',
                                       filetypes=[('Archiv', '*.rar *.zip'), ('Alle', '*.*')])
        if not p:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            root, newv, kind = updater.prepare(p)
        except Exception as ex:  # noqa
            messagebox.showerror('Update', str(ex))
            return
        finally:
            self.configure(cursor='')
        if kind != ('exe' if frozen else 'src'):
            updater.cleanup()
            messagebox.showerror('Update', 'Das Archiv passt nicht zu dieser Version:\n'
                                 'Dieses Programm ist die %s-Version, das Archiv enthält die %s-Version.' % (
                                     'EXE' if frozen else 'Python', 'EXE' if kind == 'exe' else 'Python'))
            return
        newv = newv or '?'
        rel = (updater.vkey(newv) > updater.vkey(VERSION)) - (updater.vkey(newv) < updater.vkey(VERSION))
        hint = {1: 'Das Archiv ist neuer.', 0: 'Das Archiv hat dieselbe Version.',
                -1: 'ACHTUNG: Das Archiv ist ÄLTER als die installierte Version.'}[rel]
        extra = ('HoneyCAD wird dafür geschlossen und startet nach dem Update automatisch neu.'
                 if frozen else 'Die alte Version wird in _backup gesichert.')
        if not messagebox.askyesno(
                'Update', 'Installiert: v%s\nIm Archiv: v%s\n%s\n\nEinstellungen und der Ordner Modelle bleiben '
                          'erhalten. %s\n\nUpdate jetzt einspielen?' % (VERSION, newv, hint, extra)):
            updater.cleanup()
            return
        if frozen:
            def start():
                try:
                    updater.start_exe_update(root)
                    return True
                except Exception as ex:  # noqa
                    messagebox.showerror('Update', 'Update konnte nicht gestartet werden:\n%s' % ex)
                    return False
            if not self.on_quit(start):
                updater.cleanup()
            return
        try:
            log = updater.apply(root, VERSION)
        except Exception as ex:  # noqa
            messagebox.showerror('Update', 'Update fehlgeschlagen:\n%s\n\nDie alte Version liegt in _backup.' % ex)
            return
        finally:
            updater.cleanup()
        if messagebox.askyesno('Update', 'Update auf v%s eingespielt.\n\n%s\n\nHoneyCAD jetzt schließen? '
                                         'Beim nächsten Start sind die Änderungen aktiv.' % (newv, '\n'.join(log))):
            self.on_quit()

    def _import_size_dialog(self, name, size, ntri=0, obj=None, tex=None):
        """Fenster beim Import: aktuelle Groesse (mm) aendern oder in % skalieren; ab IMPORT_REDUCE_MIN Dreiecken dazu die
        Aufloesung (self._import_level). tex = glbio.color_info(Datei): Haken "Mit Textur importieren" (self._import_texture, seit
        0.151.0 - Nutzer: "noch eine option, dass wir mit textur importieren möchten"). None = abgebrochen."""
        from . import busy
        self._import_texture = False
        glb = name.lower().endswith(('.glb', '.gltf'))
        raw = [float(v) / (1000.0 if glb else 1.0) for v in size]             # Zahlen, wie sie in der Datei stehen (GLB: Meter)
        rmax = max(max(raw), 1e-9)
        ufak = {k: (f if f else IMPORT_FIT / rmax) for k, _l, f in IMPORT_UNITS}
        unit0 = 'm' if glb else 'mm'
        smax = rmax * ufak[unit0]
        tiny = smax < IMPORT_TINY
        if tiny:                                    # 1,9 mm gross: niemand meint das so - vorschlagen, aber sichtbar und umstellbar
            unit0 = 'fit'
        orig = [v * ufak[unit0] for v in raw]
        win = tk.Toplevel(self)
        win.title('Import - Größe')
        win.configure(bg=PANEL)
        win.transient(self)
        win.resizable(False, False)
        tk.Label(win, text=name, bg=PANEL, fg=FG, font=FONT_H).grid(row=0, column=0, columnspan=3,
                                                                     padx=14, pady=(12, 2), sticky='w')
        fmtv = fmt
        uf = tk.Frame(win, bg=PANEL)
        uf.grid(row=1, column=0, columnspan=3, padx=14, sticky='ew')
        if tiny or smax > IMPORT_HUGE:
            dims = ' × '.join(fmt(round(v, 2)) for v in size)
            tk.Label(uf, justify='left', bg=blend(PANEL, HONEY, 0.35), fg=FG, font=FONT, padx=8, pady=6, anchor='w', text=(
                T('Als Millimeter gelesen wäre das Modell nur %s mm groß.\nDie Datei hat wohl keine Einheit (oft bei KI-Seiten und Blender). '
                  'HoneyCAD schlägt\ndeshalb %s mm für die längste Seite vor. Unten kannst du das ändern.') % (dims, fmt(IMPORT_FIT)) if tiny else
                T('Das Modell ist %s mm groß, das passt auf keinen üblichen Drucker.\nStimmt die Einheit? Unten kannst du sie ändern.') % dims)
                     ).pack(fill='x', pady=(2, 6))
        ur = tk.Frame(uf, bg=PANEL)
        ur.pack(fill='x', pady=(0, 4))
        tk.Label(ur, text=T('Einheit der Datei'), bg=PANEL, fg=FG, font=FONT).pack(side='left', padx=(0, 8))
        ulab = [T('%s: %s mm') % (T(l_), ' × '.join(fmt(round(v * ufak[k_], 2)) for v in raw)) for k_, l_, _f in IMPORT_UNITS]
        ucb = ttk.Combobox(ur, values=ulab, state='readonly', width=max(len(x) for x in ulab) + 1, font=FONT)
        ucb.current([k for k, _l, _f in IMPORT_UNITS].index(unit0))
        ucb.pack(side='left')
        vars_ = [tk.StringVar(value=fmtv(v)) for v in orig]
        pct = tk.StringVar(value='100')
        lock = tk.BooleanVar(value=True)
        ents = []
        for i, (lab, v) in enumerate(zip(('Breite X (mm)', 'Länge Y (mm)', 'Höhe Z (mm)'), vars_)):
            tk.Label(win, text=lab, bg=PANEL, fg=FG, font=FONT).grid(row=2 + i, column=0, padx=(14, 6),
                                                                      pady=3, sticky='w')
            e = ttk.Entry(win, textvariable=v, width=12)
            e.grid(row=2 + i, column=1, pady=3, sticky='w')
            ents.append(e)
        tk.Label(win, text='Skalierung (%)', bg=PANEL, fg=FG, font=FONT).grid(row=5, column=0, padx=(14, 6),
                                                                               pady=(8, 3), sticky='w')
        pe = ttk.Entry(win, textvariable=pct, width=12)
        pe.grid(row=5, column=1, pady=(8, 3), sticky='w')
        f6 = tk.Frame(win, bg=PANEL)
        f6.grid(row=6, column=0, columnspan=3, padx=12, sticky='w')
        tk.Checkbutton(f6, text='Proportional', variable=lock, bg=PANEL, fg=FG, selectcolor=PANEL2,
                       activebackground=PANEL, activeforeground=FG, font=FONT).pack(anchor='w')
        v_tex = tk.BooleanVar(value=bool(tex))
        if tex:
            tk.Checkbutton(f6, text=T('Mit Textur importieren (Farben übernehmen)'), variable=v_tex, command=lambda: tex_changed(), bg=PANEL,
                           fg=FG, selectcolor=PANEL2, activebackground=PANEL, activeforeground=FG, font=FONT_B).pack(anchor='w', pady=(6, 0))
            tk.Label(f6, text=(T('Textur %d × %d: jedes Dreieck bekommt seine Farbe - z. B. für den CYMK Mischer (Modell).') % tuple(tex['tex'])
                               if tex.get('tex') else T('Die Datei hat Farben: jedes Dreieck bekommt seine Farbe.')),
                     bg=PANEL, fg=MUTED, font=FONT, justify='left').pack(anchor='w', padx=(4, 0))
        big = ntri >= IMPORT_REDUCE_MIN
        lvl = tk.StringVar(value='none')
        rb0 = 7
        if big:                                    # Aufloesung waehlen (seit 0.112.7)
            tk.Label(win, text=T('Auflösung (die Datei hat %s Dreiecke)') % fmt_n(ntri), bg=PANEL, fg=FG,
                     font=FONT_B).grid(row=7, column=0, columnspan=3, padx=14, pady=(12, 2), sticky='w')
            rf = tk.Frame(win, bg=PANEL)
            rf.grid(row=8, column=0, columnspan=3, padx=14, sticky='w')
            for k, lab, tol in IMPORT_REDUCE:
                txt = T(lab) if not tol else T('%s - höchstens %s mm Abweichung') % (T(lab), fmt_de(tol))
                tk.Radiobutton(rf, text=txt, variable=lvl, value=k, bg=PANEL, fg=FG, selectcolor=PANEL2, activebackground=PANEL,
                               activeforeground=FG, font=FONT, anchor='w').pack(anchor='w')
            est = tk.Label(win, text='', bg=PANEL, fg=MUTED, font=FONT, justify='left')
            est.grid(row=9, column=0, columnspan=3, padx=14, pady=(2, 0), sticky='w')

            def calc():
                tol = dict((a, t) for a, _l, t in IMPORT_REDUCE)[lvl.get()]
                vals = [num(v) for v in vars_]
                if not tol or obj is None or None in vals:
                    est.configure(text='')
                    return
                est.configure(text=T('wird ausgerechnet ...'))
                win.update_idletasks()
                try:
                    r = self._import_reduce(obj, tol, vals)
                except busy.Cancelled:
                    r = False
                if not win.winfo_exists():                                  # waehrenddessen geschlossen
                    return
                if r is False:
                    est.configure(text='')
                    return
                if r is None:
                    est.configure(text=T('kaum etwas zu sparen - besser „Original“'))
                    return
                i_ = r[1]
                est.configure(text=T('%s Dreiecke statt %s (%d %%), gemessen höchstens %s mm Abweichung') % (
                    fmt_n(i_['tris']), fmt_n(ntri),
                    round(100.0 * i_['tris'] / max(1, ntri)), fmt_de(round(i_['dev'], 3))))
            tk.Label(win, text=T('Die Abweichung gilt für die oben eingestellte Größe. Ausgedünnt wird nur, wo die Form es erlaubt:\n'
                                 'an Kanten und feinen Details (Augen, Rinde, Schrift) bleiben die Punkte, glatte Flächen\n'
                                 'bekommen größere Dreiecke. 0.1 mm sieht man beim FDM-Druck nicht.'), bg=PANEL, fg=MUTED,
                     font=FONT, justify='left').grid(row=10, column=0, columnspan=3, padx=14, pady=(2, 0), sticky='w')
            Btn(win, T('Vorab ausrechnen'), calc, T('Dreiecke und gemessene Abweichung dieser Stufe zeigen (dauert bei großen Dateien '
                                                    'einige Sekunden)'), self, padx=8).grid(row=11, column=0, padx=14, pady=(6, 0),
                                                                                            sticky='w')
            rb0 = 12

        def num(s):
            try:
                v = float(s.get().replace(',', '.'))
                return v if v > 0 else None
            except ValueError:
                return None

        def set_all(f, skip=None):
            for j in range(3):
                if j != skip:
                    vars_[j].set(fmtv(orig[j] * f))

        def on_axis(i):
            v = num(vars_[i])
            if v is None:
                return
            f = v / orig[i]
            if lock.get():
                set_all(f, skip=i)
                pct.set(fmtv(f * 100))

        def on_pct(_=None):
            v = num(pct)
            if v is not None:
                set_all(v / 100.0)

        def on_unit(_=None):
            k = IMPORT_UNITS[max(0, ucb.current())][0]
            orig[:] = [v * ufak[k] for v in raw]
            pct.set('100')
            set_all(1.0)
            ucb.selection_clear()
        ucb.bind('<<ComboboxSelected>>', on_unit)

        for i, e in enumerate(ents):
            e.bind('<KeyRelease>', lambda ev, i=i: on_axis(i))
        pe.bind('<KeyRelease>', on_pct)
        res = {}

        def ok(_=None):
            vals = [num(v) for v in vars_]
            if None in vals:
                messagebox.showerror('Import', 'Bitte gültige Werte größer 0 eingeben.', parent=win)
                return
            res['v'] = vals
            res['level'] = lvl.get() if big else 'none'
            res['tex'] = bool(tex) and bool(v_tex.get())
            win.destroy()

        def ok_param(_=None):
            if tex and v_tex.get():                     # die eingerasteten Flaechen sind neue Dreiecke: Farben gingen verloren
                messagebox.showinfo('Import', 'Der parametrische Import geht nur ohne Textur. Bitte „Mit Textur importieren“ ausschalten '
                                              'oder das Objekt mit Textur importieren.', parent=win)
                return
            res['mode'] = 'param'
            ok()

        def tex_changed():                              # mit Textur ist der linke Knopf der richtige: er bekommt die Hauptfarbe
            on = bool(tex) and bool(v_tex.get())
            b_plain.configure(text=T('Objekt mit Textur importieren') if on else T('Nur Objekt importieren'))
            for b_, main in ((b_plain, on), (b_param, not on)):
                b_._bg = b_._bg0 = HONEY if main else PANEL2
                b_.configure(bg=b_._bg, fg='#1b1b1b' if main else FG)

        bf = tk.Frame(win, bg=PANEL)
        bf.grid(row=rb0, column=0, columnspan=3, pady=(12, 4), padx=14, sticky='e')
        Btn(bf, 'Original (100 %)', lambda: (set_all(1.0), pct.set('100')), 'Zurück auf die Größe der gewählten Einheit', self,
            padx=8).pack(side='left', padx=4)
        Btn(bf, 'Abbrechen', win.destroy, '', self, padx=8).pack(side='left', padx=4)
        bf2 = tk.Frame(win, bg=PANEL)
        bf2.grid(row=rb0 + 1, column=0, columnspan=3, pady=(4, 4), padx=14, sticky='ew')
        b_plain = Btn(bf2, 'Nur Objekt importieren', ok, 'Netz unverändert übernehmen (schnell)', self, padx=8)
        b_plain.pack(side='left', padx=(0, 4), fill='x', expand=True)
        b_param = Btn(bf2, 'Parametrischer Import', ok_param,
            'Ebenen, Zylinder, Kegel, Kugeln und Tori erkennen und die Punkte exakt darauf einrasten', self, padx=8,
            bg=HONEY, fg='#1b1b1b')
        b_param.pack(side='left', padx=(4, 0), fill='x', expand=True)
        if tex:
            tex_changed()
        tk.Label(win, text='Parametrischer Import: erkennt die Flächen des Modells (Ebenen, Zylinder, Kegel, Kugeln, Tori)\n'
                           'und rastet die Punkte exakt darauf ein - je nach Modell kann das etwas dauern.',
                 bg=PANEL, fg=MUTED, font=FONT, justify='left').grid(row=rb0 + 2, column=0, columnspan=3, padx=14, pady=(2, 12),
                                                                     sticky='w')
        win.bind('<Return>', ok)
        win.bind('<Escape>', lambda e: win.destroy())
        win.update_idletasks()
        win.geometry('+%d+%d' % (self.winfo_rootx() + 200, self.winfo_rooty() + 150))
        ents[0].focus_set()
        win.grab_set()
        self.wait_window(win)
        if res.get('v') is None:
            return None
        self._import_mode = res.get('mode', 'plain')
        self._import_level = res.get('level', 'none')
        self._import_texture = bool(res.get('tex'))
        return res.get('v')

    # ================================================================= Events
    def _setup_events(self):
        c = self.canvas
        c.bind('<Configure>', self._on_resize)
        c.bind('<ButtonPress-1>', self._ti_press)          # Icons auf der 3D-Ansicht zuerst pruefen
        c.bind('<B1-Motion>', self._ti_motion)
        c.bind('<ButtonRelease-1>', self._ti_release)
        c.bind('<Double-Button-1>', self._ti_dblclick)
        c.bind('<ButtonPress-3>', lambda e: self._start_nav(e, 'orbit'))
        c.bind('<B3-Motion>', self._nav_motion)
        c.bind('<ButtonRelease-3>', self._nav_release)
        c.bind('<ButtonPress-2>', lambda e: self._start_nav(e, 'pan'))
        c.bind('<B2-Motion>', self._nav_motion)
        c.bind('<ButtonRelease-2>', self._nav_release)
        c.bind('<Motion>', self._ti_hover_ev)
        c.bind('<Leave>', lambda e: self._ti_set_hover(None), add='+')
        c.bind('<Leave>', lambda e: self._vc_set_hot(None), add='+')
        self.bind_all('<MouseWheel>', self._wheel)
        self.bind_all('<Key>', self._key)

    # Eingabefelder (Tk-Klassen): steht der Cursor in einem davon, gehoeren alle Tasten dem Feld
    TYPING_CLASSES = ('Entry', 'TEntry', 'TCombobox', 'Spinbox', 'TSpinbox', 'Text')

    def _typing(self, e=None):
        """Steht der Cursor in einem Eingabefeld - einzeilig, Zahlenfeld, Klappliste oder mehrzeilig wie der Inhalt des QR-Codes?
        Dann keine Tastenkuerzel der Ansicht: Entf/Ruecktaste loeschten sonst das gewaehlte Objekt, Strg+C/V kopierten es, Buchstaben
        schalteten Werkzeuge (Nutzer 0.116.5). Ebenso, wenn sich das Fenster mit dieser Taste gerade selbst geschlossen hat (Esc in der
        Musterauswahl: der Name gehoert dann keinem Widget mehr) und bei Tk-eigenen Fenstern ohne Python-Gegenstueck (Klappliste)."""
        w = getattr(e, 'widget', None)
        if w is None:
            try:
                w = self.focus_get()
            except (KeyError, tk.TclError):
                return True
        if isinstance(w, str):
            return True
        if w is None:
            return False
        if isinstance(w, (tk.Entry, ttk.Entry, tk.Spinbox, tk.Text)):
            return True
        try:
            return w.winfo_class() in self.TYPING_CLASSES
        except tk.TclError:                       # Widget schon zerstoert: die Taste gehoerte ihm
            return True

    def _on_resize(self, e):
        self.cam.set_size(e.width, e.height)
        self.request_redraw()

    def hint(self, text):
        self._hint_de = text or ''
        self.hint_var.set(T(text or 'Bereit'))

    def nein(self, text, tipps=(), selten=False):
        """Etwas geht gerade nicht: Zeile unten links und dazu die freundliche Karte am Mauszeiger (hc.blase, ueberall seit 0.172.0).
        „Thema: was zu tun ist“ wird zu Ueberschrift und Text. selten: dieselbe Karte hoechstens einmal je Minute (z. B. beim Ziehen an
        einem gesperrten Teil) - die Zeile unten links kommt immer."""
        from . import blase
        self.hint(text)
        jetzt, zuletzt = time.perf_counter(), self.__dict__.setdefault('_nein_zuletzt', {})
        if selten and jetzt - zuletzt.get(text, -1e9) < 60.0:
            return
        zuletzt[text] = jetzt
        titel, _p, rest = T(text).partition(': ')
        if not rest or len(titel) > 40:
            titel, rest = 'Das geht gerade nicht', T(text)
        rest = rest[:1].upper() + rest[1:]
        blase.zeige(self, titel, rest if rest[-1:] in '.!?)' else rest + '.', tipps)

    def _busy_show(self, frac, text, elapsed):
        """Anzeige einer langen Rechnung (hc.busy): Balken, Stufe und die Sekunden seit Beginn; der Knopf "Abbrechen" daneben."""
        from . import busy as _bz
        if _bz.cancellable() and not self._prog_cancel.winfo_manager():          # (Toleranz vor dem Zeichnen: ohne Abbrechen)
            self._prog_cancel.pack(side='right', padx=(8, 0))
        txt = T(text or 'Kanten werden berechnet ...')
        self.progress(frac, '%s - %s' % (txt, T('%d s') % int(elapsed)), eta=False)

    def _busy_cancel(self):
        from . import busy
        if not busy.cancellable():                      # seit 0.145.0: z. B. „Gussform machen“ laesst sich nicht abbrechen
            return
        busy.request_cancel()
        self.hint('Wird abgebrochen ...')

    def _busy_begin(self, text='Kanten werden berechnet ...'):
        """Lange Rechnung beginnt: Anzeige mit "Abbrechen"; nur dieser Knopf (und Esc) wirkt, bis sie endet."""
        from . import busy
        busy.begin(self._busy_show, cancellable=True)
        self._busy_show(0.0, text, 0.0)
        try:
            self._prog_box.grab_set()                       # Klicks anderswo im Fenster wirken waehrenddessen nicht
        except tk.TclError:
            pass

    def _busy_end(self):
        from . import busy
        busy.end()
        try:
            self._prog_box.grab_release()
        except tk.TclError:
            pass
        self._prog_cancel.pack_forget()
        self.progress(None)

    def _im_faden(self, work, text, box=None, abbrechen=True, ab=0.15):
        """work() in einem eigenen Faden (dort kein Tk!); das Fenster steht waehrenddessen nicht still (0.191.0). Dauert es laenger als ab Sekunden,
        laufen unten links Balken und Sekunden (box: frac, text), die Biene meldet sich, „Abbrechen“ und Esc wirken. Abgebrochen: hier kommt
        busy.Cancelled an, work sieht box['stop'] bzw. bekommt es von busy.tick() und busy.check() gesagt; ein Schritt ohne solche Nachfrage
        rechnet still zu Ende, sein Ergebnis wird verworfen. -> Ergebnis von work; seine Ausnahmen kommen hier an"""
        import threading
        import time
        from . import busy
        from .hollowmode import gc_hold, gc_release
        if busy.active():                                   # mitten in einer anderen Rechnung
            return work()
        box, res = {} if box is None else box, {}

        def run():
            busy.faden(box)
            try:
                res['v'] = work()
            except BaseException as ex:  # noqa - im Hauptfaden weiterreichen
                res['e'] = ex
        th = threading.Thread(target=run, name='HoneyCAD-Rechnung', daemon=True)

        def zeige(frac, t, sek):
            if sek >= ab:                                   # Kurzes ohne Anzeige
                self._busy_show(frac, t, sek)

        def frei():                                         # keine Speicherbereinigung, solange der Faden lebt: sie raeumte dort Tk-Variablen ab
            if th.is_alive():
                self.after(100, frei)
            else:
                gc_release()
        gc_hold()
        th.start()
        try:
            th.join(0.02)
            if th.is_alive():
                try:
                    vor = self.grab_current()               # offenes Fenster (Groesse beim Import) bekommt seine Klicks danach wieder
                except (tk.TclError, KeyError):
                    vor = None
                busy.begin(zeige, cancellable=abbrechen)
                try:
                    try:
                        self._prog_box.grab_set()           # Klicks anderswo im Fenster wirken waehrenddessen nicht
                    except tk.TclError:
                        pass
                    bis = None
                    while th.is_alive():
                        if busy.tick(box.get('frac'), box.get('text') or text) and bis is None:
                            box['stop'] = True
                            bis = time.perf_counter() + 0.4     # so lange darf der Faden noch selbst aufhoeren (und seinen Hilfsprozess beenden)
                        if bis is not None and time.perf_counter() > bis:
                            break
                        self.update()
                        th.join(0.01)
                    if bis is not None:
                        raise busy.Cancelled()
                finally:
                    self._busy_end()
                    try:
                        if vor is not None and vor.winfo_exists():
                            vor.grab_set()
                    except tk.TclError:
                        pass
        finally:
            frei()
        if 'e' in res:
            raise res['e']
        return res['v']

    def _vorab(self, auftrag, text):
        """Warten, bis ein Hilfsprozess große Gruppen verschnitten hat (hc.vorab, seit 0.191.0): Balken, Sekunden, Biene und „Abbrechen“ laufen, das
        Fenster friert nicht ein. auftrag None = nichts Großes. Wirft busy.Cancelled"""
        import time
        from . import busy
        if auftrag is None:
            return
        if busy.active():                                   # mitten in einer Rechnung (Gruppe runden): deren Balken und „Abbrechen“ laufen weiter
            try:
                while auftrag.laeuft():
                    if busy.tick(None, text):
                        raise busy.Cancelled()
                    self.update()
                    time.sleep(0.01)
            finally:
                auftrag.zu()
            return
        menue = getattr(self, '_sm', None) is not None      # das Startmenü liegt über Balken und Knopf
        if menue:
            self.start_menu_hide(force=True)
        fertig = False
        self._busy_begin(text)
        try:
            while auftrag.laeuft():
                if busy.tick(auftrag.anteil(), text):
                    raise busy.Cancelled()
                self.update()
                time.sleep(0.01)
            fertig = True
        finally:
            auftrag.zu()
            self._busy_end()
            self.hint('')
            if menue and not fertig:
                self.start_menu_show()

    def _szene_lesen(self, p):
        """Projektdatei -> (Objekte, Platte) wie scene.load_scene. Muss viel verschnitten werden (allererstes Öffnen), bleibt das Fenster dabei
        bedienbar. Wirft busy.Cancelled"""
        from . import vorab
        return sc.load_scene(p, lambda daten: self._vorab(vorab.projekt(p, daten), 'Das Projekt wird zum ersten Mal vorbereitet ...'))

    def _gruppe_bauen(self, objs, bauen=sc.make_group):
        """scene.make_group (oder regroup); dauert das Verschneiden lange, bleibt das Fenster dabei bedienbar. Wirft busy.Cancelled"""
        from . import netzcache, vorab

        def nebenher(name, *was):
            self._vorab(vorab.schnitt(name, *was), 'Teile werden verschnitten ...')
            return netzcache.get(name)
        sc.NEBENHER[0] = nebenher
        try:
            return bauen(objs)
        finally:
            sc.NEBENHER[0] = None

    def progress(self, frac, text=None, eta=True):
        """Ladebalken unten links: frac 0..1 (None = ausblenden); Text in der Statusleiste, Restzeit geschaetzt (eta)."""
        import time as _t
        from . import busy
        cv = self._prog_cv
        if frac is None:
            self._prog_t0 = None
            self._warte_zu()
            cv.pack_forget()
            self._prog_txt.pack_forget()
            self.update_idletasks()
            return
        if self._prog_t0 is None:
            self._prog_t0 = _t.time()
            cv.pack(side='left')
            self._prog_txt.pack(side='left', padx=(4, 0))
        frac = max(0.0, min(1.0, float(frac)))
        w, h = int(cv.cget('width')), int(cv.cget('height'))
        cv.delete('all')
        cv.create_rectangle(0, 0, w, h, fill=PANEL3, outline='')
        cv.create_rectangle(0, 0, int(w * frac), h, fill=HONEY, outline='')
        self._prog_txt.configure(text='%d %%' % round(100 * frac))
        if text:
            el = _t.time() - self._prog_t0
            rest = ''
            if eta and 0.05 < frac < 0.999 and el > 1.0:
                rest = ' - noch ca. %d s' % max(1, round(el * (1.0 - frac) / frac))
            self.hint('%s%s' % (text, rest))
        self._warte_biene(max(_t.time() - self._prog_t0, busy.seit()))
        self.update()

    # ---- Picken
    def _pick_handle(self, x, y):
        c = self.canvas
        r6, r2 = 6 * OV, 2 * OV                                   # Fangbereich waechst mit (0.161.1)
        for it in reversed(c.find_overlapping(x - r6, y - r6, x + r6, y + r6)):      # kleine Pfeile: grosszuegig treffen
            for t in c.gettags(it):
                if t in ('h:rx', 'h:ry', 'h:rz', 'h:lift', 'h:bx', 'h:by', 'h:bl', 'h:tw', 'h:tz', 'h:tbx', 'h:tby', 'h:tbz', 'h:tf'):
                    return t[2:]
        for it in reversed(c.find_overlapping(x - r2, y - r2, x + r2, y + r2)):
            for t in c.gettags(it):
                if t.startswith('h:'):
                    return t[2:]
        return None

    def _pick_obj(self, x, y):
        o, d = self.cam.ray(x, y)
        hit = pick.raycast(o, d, [q for q in self.objs if not q.hidden])
        return hit[1] if hit else None

    def _pick_dim(self, x, y):
        c = self.canvas
        for it in reversed(c.find_overlapping(x - 2 * OV, y - 2 * OV, x + 2 * OV, y + 2 * OV)):
            for t in c.gettags(it):
                if t.startswith('dim:'):
                    return int(t[4:])
        return None

    # ---- Maus
    def _start_nav(self, e, mode):
        self._mw.update(echt=mauswache.taste_gemeldet(), spaet=0)      # (hc.mauswache)
        self.canvas.focus_set()
        if mode == 'orbit' and (e.state & 0x1):
            mode = 'pan'
        self.drag = dict(mode=mode, x=e.x, y=e.y)
        if mode == 'orbit':
            self.drag['piv'] = self._orbit_begin()       # gedreht wird um Platte/Objekte, nie um einen fernen Punkt
        self._begin_interact()
        self.canvas.configure(cursor='fleur')

    def _press(self, e):
        self.canvas.focus_set()
        if self.place:
            self._place_commit()
            return
        if self._surf_mode and self._surf_press(e):
            return
        if self.deform is not None and self._deform_press(e):
            return
        if self.align:
            self._align_press(e)
            return
        if self.selr:
            self._selr_press(e)
            return
        if self.bend and self._bend_press(e):
            return
        if self.mirror is not None and self._mirror_press(e):
            return
        if self.dock is not None and not (e.state & 0x20000) and self._dock_press(e):
            return
        if self.dupl is not None and not (e.state & 0x20000) and self._dupl_press(e):
            return
        if (self.tbend is not None or self.tfit is not None) and self._text_press(e):
            return
        if self.ruler is not None and self._ruler_press(e):
            return
        if e.state & 0x20000:  # Alt+Links = drehen
            self._start_nav(e, 'orbit')
            return
        if self._lift_show or self._lift_entry:
            if self._lift_hit(e.x, e.y):
                self._lift_edit()
                return
            if self._pick_handle(e.x, e.y) != 'lift':
                self._lift_clear()                      # Klick woanders: Hoehenangabe verschwindet
        single = len(self.sel) == 1 and not self.sel[0].locked
        multi_lift = len(self.sel) > 1 and any(not q.locked for q in self.sel)
        h = self._pick_handle(e.x, e.y) if (single or multi_lift) else None
        if h and is_size_handle(h) and self._sb_movable():
            self._box_handle_start(h, e)                 # Groesse: ein Weg fuer ein, gedrehte und mehrere Objekte (siehe selbox)
            return
        if h and single:
            self._handle_start(h, e)
            return
        if h == 'lift' and multi_lift:
            self._lift_multi_start(e)
            return
        if h in ('mx', 'my') and multi_lift:
            self._handle_start(h, e)                     # Verschiebe-Pfeile bei mehreren Objekten (Fehler gemeldet 2026-11-24, 0.112.0)
            return
        if self._sb_movable() or single:
            dm = self._pick_dim(e.x, e.y)
            if dm is not None and (dm < 3 or single):
                self._dim_edit(dm)
                return
        if self._pin_handle is not None:
            self._pin_handle = None                      # Klick woanders: die Masspfeile des Griffs verschwinden
            self.request_redraw()
        o = self._pick_obj(e.x, e.y)
        multi = bool(e.state & 0x5)  # Shift oder Strg
        neu = o is not None and o not in self.sel        # mit diesem Klick erst gewaehlt
        if o:
            if multi:
                if o in self.sel:
                    self.sel.remove(o)
                    self.drag = None
                    self._selection_changed()
                    return
                self.sel.append(o)
            elif o not in self.sel:
                self.sel = [o]
            self._selection_changed()
            self._move_start(o, e, neu)
        else:
            if not multi:
                self.sel = []
                self._selection_changed()
            self.drag = dict(mode='band', x=e.x, y=e.y, add=multi, base=list(self.sel))
            self._band = (e.x, e.y, e.x, e.y)
            self._draw_band()

    def _motion(self, e):
        d = self.drag
        if not d:
            return
        m = d['mode']
        if m == 'surfarea':
            self._surf_area_move(e, d)
            return
        if m in DRAG_MODES:
            if not d.get('pushed') and self._mw_ruht(e, d):
                return                          # noch ein Klick: nichts bewegt sich (hc.mauswache)
            from . import roundfeat
            roundfeat.PREVIEW = True        # gerundete Grundformen waehrend des Ziehens nur skalieren, beim Loslassen exakt rechnen
        if m == 'orbit':
            if self._sc_enabled():
                self._sc_orbit(e.x - d['x'], e.y - d['y'])
            else:
                self.cam.yaw -= (e.x - d['x']) * 0.4
                self.cam.pitch += (e.y - d['y']) * 0.4
                if d.get('piv'):
                    self.cam.orbit_about(*d['piv'])
                else:
                    self.cam.update()
                self.request_redraw()
            d['x'], d['y'] = e.x, e.y
        elif m == 'pan':
            dx_, dy_ = e.x - d['x'], e.y - d['y']
            if self._sc_enabled():
                self._sc_apply(lambda: self.cam.pan(dx_, dy_))
            else:
                self.cam.pan(dx_, dy_)
                self.request_redraw()
            d['x'], d['y'] = e.x, e.y
        elif m == 'move':
            self._move_drag(e)
        elif m == 'handle':
            self._handle_drag(e)
        elif m == 'dock':
            self._dock_drag(e)
        elif m == 'dupl':
            self._dupl_drag(e)
        elif m == 'ruler':
            self._ruler_drag(e)
        elif m == 'bend':
            self._bend_motion(e)
        elif m in ('tbend', 'tfit'):
            self._text_motion(e)
        elif m == 'band':
            self._band = (d['x'], d['y'], e.x, e.y)
            self._draw_band()

    def _release(self, e):
        d = self.drag
        self.drag = None
        self.canvas.configure(cursor='arrow')
        if d and d.get('mode') == 'surfarea':
            self._surf_area_done(d)
            return
        from . import roundfeat
        vor_ = roundfeat.PREVIEW
        roundfeat.PREVIEW = False
        if d and d['mode'] in DRAG_MODES and self._mw_rueck(e, d):      # war doch nur ein Klick: Bewegung zurueckgenommen
            self._end_interact_later()
            return
        if vor_:
            from . import offset
            offset.drop_previews(self.objs)         # Toleranz: Vorschau (nur gestreckt) durch das genaue Netz ersetzen
            for o in self.objs:
                if (o.params.get('rnd') or o.params.get('rnda')) and o._cache.get('rf_prev'):
                    o.touch()                       # Vorschau (nur skaliert) durch die exakte Rundung ersetzen
            self._tol_prepare(self.sel)             # grosse Netze mit Toleranz: mit Fortschritt rechnen (hc.offset)
            self.request_redraw()
        if d and d.get('mode') == 'handle' and d.get('box') and d.get('fit'):
            self._box_refit(d)                      # gebogen + gerundet: Huelle mit der exakten Rundung genau nachregeln
        if d:
            self._end_interact_later()
        if not d:
            return
        if d['mode'] == 'orbit' and self._sc_enabled():
            self._sc_release()
        if d['mode'] == 'ruler':
            self._ruler_release(d)
            return
        if d['mode'] in ('tbend', 'tfit'):
            self._text_release(d)
            return
        if d['mode'] == 'handle' and d['name'] == 'lift':
            self._lift_show = True                       # die Hoehenangabe bleibt stehen (editierbar), bis man woanders klickt
        if d['mode'] == 'handle' and is_size_handle(d['name']):
            self._pin_handle = d['name']                 # Masspfeile dieses Griffs bleiben stehen, bis man woanders klickt
        if d['mode'] == 'handle' and d['name'] in ('rx', 'ry', 'rz'):
            if not d['pushed']:
                self._ang_edit('rxryrz'.index(d['name']) // 2)
            else:
                self._sync_panel()
                self.request_redraw()
            return
        if d['mode'] == 'dock':
            self._dock_release(d)
            return
        if d['mode'] == 'dupl':
            self._dupl_release(d)
            return
        if d['mode'] == 'band':
            self._band = None
            self.canvas.delete('band')
            x0, x1 = sorted((d['x'], e.x))
            y0, y1 = sorted((d['y'], e.y))
            if x1 - x0 > 3 or y1 - y0 > 3:
                hit = [o for o in self.objs if not o.hidden and self._screen_overlap(o, x0, y0, x1, y1)]
                if d['add']:
                    hit = d['base'] + [o for o in hit if o not in d['base']]
                self.sel = hit
                self._selection_changed()
        elif d['mode'] in ('move', 'handle', 'bend'):
            self._sync_panel()
            self.request_redraw()

    def _dblclick(self, e):
        if self.dupl is not None and self._dupl_dbl(e):
            return
        o = self._pick_obj(e.x, e.y)
        if o:
            mn, mx = o.aabb()
            self.cam.fit(mn, mx)
            self.request_redraw()

    def _help_fit(self, e=None):
        """Kurzhilfe: Breite folgt dem Feld, Bildlaufbereich der Hoehe des Inhalts"""
        c = self.help_canvas
        try:
            c.itemconfigure(self._help_win, width=max(1, c.winfo_width()))
            h = self.help_inner.winfo_reqheight()
            c.configure(scrollregion=(0, 0, max(1, c.winfo_width()), h))
            if h <= c.winfo_height():
                c.yview_moveto(0.0)
        except tk.TclError:
            pass

    def _help_sb_set(self, lo, hi):
        """Scrollleiste der Kurzhilfe nur, wenn sie hoeher ist als das Feld"""
        self.help_sb.set(lo, hi)
        need = float(lo) > 0.0 or float(hi) < 1.0
        if need and not self.help_sb.winfo_ismapped():
            self.help_sb.pack(side='right', fill='y', before=self.help_canvas)
        elif not need and self.help_sb.winfo_ismapped():
            self.help_sb.pack_forget()

    def _prop_sb_set(self, lo, hi):
        """Scrollleiste der Eigenschaften nur zeigen, wenn der Inhalt hoeher ist als das Fenster."""
        self.prop_sb.set(lo, hi)
        need = float(lo) > 0.0 or float(hi) < 1.0
        if need and not self.prop_sb.winfo_ismapped():
            self.prop_sb.pack(side='right', fill='y')
        elif not need and self.prop_sb.winfo_ismapped():
            self.prop_sb.pack_forget()

    def _wheel(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is not self.canvas:
            s = self._lib_scroll_of(w)                           # Mausrad ueber den Kacheln: die Seite scrollen (nur wenn sie zu hoch ist)
            if s is not None:
                if s['sb'].winfo_manager():
                    self._lib_wheel_scroll(s, -1 if e.delta > 0 else 1)
                return
            # Mausrad ueber der Kurzhilfe scrollt sie, wenn sie hoeher ist als das Feld (0.161.1)
            x = w
            while x is not None and x is not self.help_frame:
                x = getattr(x, 'master', None)
            if x is self.help_frame:
                if self.help_sb.winfo_ismapped():
                    aero.scroll_units(self.help_canvas, -3 if e.delta > 0 else 3)
                return
            # Mausrad ueber den Eigenschaften scrollt sie (die Teile-Liste scrollt selbst)
            x = w
            while x is not None and x is not self.prop_outer and x is not self.parts_tv:
                x = getattr(x, 'master', None)
            if x is self.prop_outer and self.prop_sb.winfo_ismapped():
                if self.settings.get('smooth_scroll', True):
                    self._prop_scroll(-1 if e.delta > 0 else 1)
                else:
                    aero.scroll_units(self.prop_canvas, -3 if e.delta > 0 else 3)
            return
        x = e.x_root - self.canvas.winfo_rootx()
        y = e.y_root - self.canvas.winfo_rooty()
        self._begin_interact()
        self._end_interact_later(300)
        if self._sc_enabled():
            self._sc_apply(lambda: self._wheel_zoom(x, y, e.delta))
        else:
            self._wheel_zoom(x, y, e.delta)
            d = self.drag
            if d and d.get('piv'):                       # waehrend des Drehens gezoomt: der Drehpunkt bleibt, seine Lage im Bild ist neu
                d['piv'] = (d['piv'][0], self.cam.to_view(d['piv'][0]))

    def _zoom_hit(self, o, d):
        """Punkt eines Objekts unter dem Mauszeiger oder None (eigene Funktion seit 0.152.0: der Malmodus des Add-ons Colorierer zoomt
        mit denselben Regeln auf sein Netz)"""
        hit = pick.raycast(o, d, [q for q in self.objs if not q.hidden], fast=True)
        return hit[2] if hit is not None else None

    def _wheel_zoom(self, x, y, delta):
        cam = self.cam
        o, d = cam.ray(x, y)
        f = 0.88 ** (delta / 120.0)
        if cam.ortho:
            cam.dist *= f
            cam.update()
            self.request_redraw()
            return
        # Zoom auf den Punkt unter dem Mauszeiger (Objekt, sonst Arbeitsplatte, sonst Zielpunkt). Die Kamera faehrt
        # dabei WIRKLICH auf den Punkt zu (Auge + Ziel wandern mit) - so gibt es keine Stelle, an der man nicht
        # weiter hineinkommt, nur weil der Abstand zum (verschobenen) Zielpunkt am Minimum haengt.
        P = None
        try:
            P = self._zoom_hit(o, d)
        except Exception:   # noqa
            P = None
        if P is None:
            q = ray_plane_z(o, d, 0.0)
            if q is not None and math.dist(q, cam.eye) < 4.0 * cam.dist:
                P = q
        if P is None:
            P = tuple(cam.target)
        eye = cam.eye
        dE = math.dist(eye, P)
        if f < 1.0:
            if dE <= 1.0:
                return                                       # schon ganz nah dran: nicht durch die Flaeche fahren
            f = max(f, 1.0 / dE)
        ne = [P[i] + (eye[i] - P[i]) * f for i in range(3)]
        # Drehpunkt in der Tiefe des Punktes unter dem Mauszeiger (wie Blenders "Auto Depth"): sonst bleibt er im alten Abstand -
        # nach Heranzoomen an ein Objekt laege er dahinter bzw. darin, und nach dem Herauszoomen dreht die Kamera um einen
        # falschen Punkt
        depth = sum(cam.f[i] * (P[i] - ne[i]) for i in range(3))
        nd = depth if depth > 0.5 else cam.dist * f
        nd = max(1.0, min(6000.0, nd))
        cam.target = [ne[i] + cam.f[i] * nd for i in range(3)]
        cam.dist = nd
        cam.update()
        # ... aber nie weiter weg als Platte und Objekte: lag der Punkt unter dem Mauszeiger weit hinten auf der Platte, landete der
        # Drehpunkt bis zu 1,5 m UNTER der Platte (Nutzer 2026-11-19: dreht "um einen punkt weit ausserhalb der platte")
        self._pivot_clamp()
        self.request_redraw()

    # ---- Drehpunkt der Kamera (wie layerling: er wird in einem Kasten um Platte und Koerper gehalten)
    def _pivot_box(self):
        """Kasten, in dem der Drehpunkt liegen darf: die Arbeitsplatte, erweitert um alle sichtbaren Objekte."""
        try:
            hx, hy = float(self.plane[0]) / 2.0, float(self.plane[1]) / 2.0
        except (TypeError, IndexError):
            hx = hy = float(self.plane) / 2.0
        mn, mx = [-hx, -hy, 0.0], [hx, hy, 0.0]
        for o in self.objs:
            if o.hidden:
                continue
            a, b = o.aabb()
            for i in range(3):
                mn[i] = min(mn[i], a[i])
                mx[i] = max(mx[i], b[i])
        return mn, mx

    def _pivot_clamp(self):
        """Schiebt den Zielpunkt der Kamera AUF DER SICHTLINIE in den Kasten von _pivot_box (oder an die Stelle der Sichtlinie, die
        ihm am naechsten liegt). Das Auge bleibt, wo es ist - das Bild aendert sich nicht.
        -> Punkt, um den gedreht werden soll: der Zielpunkt, wenn die Sichtlinie den Kasten trifft; sonst der Punkt des Kastens,
        der der Sichtlinie am naechsten liegt (Platte/Objekte liegen dann nicht in der Bildmitte - gedreht wird trotzdem um sie)."""
        cam = self.cam
        mn, mx = self._pivot_box()
        e, f = cam.eye, cam.f
        near = -1e9 if cam.ortho else 2.0          # flache Ansicht: die Kamera darf (rechnerisch) auch hinter dem Punkt stehen
        t0, t1, hit = -1e18, 1e18, True
        for i in range(3):
            if abs(f[i]) < 1e-9:
                if e[i] < mn[i] - 1e-9 or e[i] > mx[i] + 1e-9:
                    hit = False
                continue
            a, b = (mn[i] - e[i]) / f[i], (mx[i] - e[i]) / f[i]
            if a > b:
                a, b = b, a
            t0, t1 = max(t0, a), min(t1, b)
        q = None
        if hit and t1 >= max(t0, near) - 1e-9:
            lo = max(t0, near)
            t = min(max(t1, lo), max(lo, cam.dist))
        else:                                             # die Sichtlinie verfehlt den Kasten
            t = cam.dist
            for _k in range(12):
                p = [e[i] + f[i] * t for i in range(3)]
                q = [min(mx[i], max(mn[i], p[i])) for i in range(3)]
                tn = max(near, sum((q[i] - e[i]) * f[i] for i in range(3)))
                if abs(tn - t) < 1e-6:
                    break
                t = tn
        if not cam.ortho:
            t = max(near, min(6000.0, t))
        if abs(t - cam.dist) > 1e-6:
            if cam.ortho:
                # flache Ansicht: der Abstand ist der Massstab und bleibt; das Bild ist entlang der Sichtlinie ueberall dasselbe
                cam.target = [cam.target[i] + f[i] * (t - cam.dist) for i in range(3)]
            else:
                cam.target = [e[i] + f[i] * t for i in range(3)]
                cam.dist = t
            cam.update()
        return tuple(q) if q is not None else tuple(cam.target)

    def _orbit_begin(self):
        """Vor jedem Drehen der Ansicht: Drehpunkt bei Platte/Objekten bestimmen (siehe _pivot_clamp); ein noch laufendes Gleiten
        der sanften Kamera wird dafuer beendet. -> (Drehpunkt, seine Sichtkoordinaten) fuer Camera.orbit_about"""
        cam = self.cam
        g = getattr(self, '_sc_goal', None)
        if g is not None:
            from . import smoothcam
            smoothcam._set(cam, g)
        pv = self._pivot_clamp()
        self._sc_goal = None
        self._sc_last = None
        piv = (pv, cam.to_view(pv))
        self._sc_pivot = piv
        return piv

    def _hover(self, e):
        if self.ruler is not None:
            self._ruler_hover(e)
        if self.drag:
            return
        if self.place:
            self._place_move(e.x, e.y)
            return
        if self.selr:
            self._selr_hover(e)
            return
        if self.bend:
            self._bend_hover(e)
            return
        if self.mirror is not None:
            self._mirror_hover(e)
            return
        if self.dock is not None:
            self._dock_hover(e)
            return
        if self.dupl is not None:
            self._dupl_hover(e)
            return
        if self.tbend is not None or self.tfit is not None:
            self._text_hover(e)
            return
        cam = self.cam
        o, d = cam.ray(e.x, e.y)
        p = ray_plane_z(o, d, 0)
        self.coord_var.set('X %.1f   Y %.1f mm' % (p[0], p[1]) if p else '')
        if self.align:
            self._align_hover(e)
            return
        cur = 'arrow'
        hov = None
        hsz = None                                  # Groessen-Griff unter der Maus: seine Masspfeile erscheinen (wie Tinkercad)
        single = len(self.sel) == 1 and not self.sel[0].locked
        if single or self._sb_movable():
            h = self._pick_handle(e.x, e.y)
            if single and h in ('rx', 'ry', 'rz'):
                hov = 'rxryrz'.index(h) // 2
            if h and (single or is_size_handle(h) or h == 'lift'):
                k = h.split(':')[0]
                cur = {'c': 'sizing', 'ex': 'sb_h_double_arrow', 'ey': 'sb_v_double_arrow',
                       'top': 'sb_v_double_arrow', 'bot': 'sb_v_double_arrow', 'lift': 'sb_v_double_arrow',
                       'sle': 'sb_v_double_arrow', 'nae': 'sb_h_double_arrow',
                       'rx': 'exchange', 'ry': 'exchange', 'rz': 'exchange'}.get(k, 'arrow')
                if is_size_handle(h):
                    hsz = h
            if cur == 'arrow' and self._pick_dim(e.x, e.y) is not None:
                cur = 'xterm'
                hsz = self._hov_handle              # auf dem Weg vom Griff zur Zahl bleiben die Pfeile stehen
        elif len(self.sel) > 1 and any(not q.locked for q in self.sel) and self._pick_handle(e.x, e.y) == 'lift':
            cur = 'sb_v_double_arrow'
        self.canvas.configure(cursor=cur)
        if hov != self._rot_hover or hsz != self._hov_handle:      # nur bei Wechsel neu zeichnen
            self._rot_hover = hov
            self._hov_handle = hsz
            self.request_redraw()

    # ---- Verschieben
    def _move_start(self, prim, e, neu=False):
        if prim.locked:
            self.drag = None
            self.nein('Objekt ist gesperrt (Strg+L zum Entsperren)', selten=True)
            return
        cam = self.cam
        o, d = cam.ray(e.x, e.y)
        z0 = prim.pos[2]
        p0 = ray_plane_z(o, d, z0)
        if p0 is None:
            self.drag = None
            return
        self._begin_interact()
        self.drag = dict(mode='move', p0=p0, z0=z0, x=e.x, y=e.y, prim=prim, pushed=False, neu=neu,
                         starts=[(s, list(s.pos)) for s in self.sel if not s.locked], aabb0=prim.aabb())

    def _move_drag(self, e):
        d = self.drag
        if not d['pushed'] and math.hypot(e.x - d['x'], e.y - d['y']) < 3:
            return
        o, ray = self.cam.ray(e.x, e.y)
        p = ray_plane_z(o, ray, d['z0'])
        if p is None:
            return
        if not d['pushed']:
            self.push_undo()
            d['pushed'] = True
        dx, dy = p[0] - d['p0'][0], p[1] - d['p0'][1]
        mn = d['aabb0'][0]
        if self.snap and not (e.state & 0x20000):
            dx += snap_val(mn[0] + dx, self.snap) - (mn[0] + dx)
            dy += snap_val(mn[1] + dy, self.snap) - (mn[1] + dy)
        for s, p0 in d['starts']:
            s.translate(p0[0] + dx - s.pos[0], p0[1] + dy - s.pos[1], 0.0)
        self.hint('Verschieben  ΔX %.1f  ΔY %.1f' % (dx, dy))
        self._sync_panel()
        self.request_redraw()

    # ---- Griffe
    def _cam_depth(self, p):
        """Abstand eines Punktes von der Kamera entlang der Blickrichtung (groesser = weiter weg)."""
        cam = self.cam
        try:
            e = cam.eye
            return math.sqrt((p[0] - e[0]) ** 2 + (p[1] - e[1]) ** 2 + (p[2] - e[2]) ** 2)
        except Exception:   # noqa
            ro, rd = cam.ray(*(cam.project(p)[:2]))
            return (p[0] - ro[0]) * rd[0] + (p[1] - ro[1]) * rd[1] + (p[2] - ro[2]) * rd[2]

    def _hull_frame(self, o):
        """(Mitte der Huelle im lokalen System der Form in mm, Ausdehnung der Huelle). Bei verjuengten/verdrehten/geneigten
        Formen die echte Huelle des verformten Netzes, sonst (0, 0, 0) und die Groesse."""
        from . import formdeform as _fd
        from . import offset as _of
        t_ = _of.offs(o)                              # Toleranz: die wirkliche Huelle ist rundum um den Rand groesser
        if t_:
            ex = _fd.extent_mm(o)                     # wirkliches Netz (mit Toleranz) messen: spitze Ecken weichen anders als der Rand
            if ex is not None:
                lo, hi = ex
                return (tuple(float((lo[i] + hi[i]) / 2.0) * o.flip[i] for i in range(3)),
                        tuple(max(1e-6, float(hi[i] - lo[i])) for i in range(3)))
        if _fd.supports(o) and _fd.has(o.params):
            ex = _fd.extent_mm(o)
            if ex is not None:
                lo, hi = ex
                return (tuple(float((lo[i] + hi[i]) / 2.0) * o.flip[i] for i in range(3)),        # (misst das echte Netz,
                        tuple(max(1e-6, float(hi[i] - lo[i])) for i in range(3)))               # Toleranz schon darin)
        return (0.0, 0.0, 0.0), tuple(max(1e-6, v) for v in _of.actual_size(o))

    def _handle_start(self, name, e):
        if is_size_handle(name):
            self._box_handle_start(name, e)              # Groesse: feste Huelle, auch gedreht und fuer mehrere (siehe selbox)
            return
        if name in ('sle', 'nae'):
            self._along_handle_start(name, e)            # Hoehe / Breite am Ende (Gefaelle, Zulaufen - siehe alongmode)
            return
        o = self.sel[0]
        st = dict(pos=tuple(o.pos), size=tuple(o.size), rot=tuple(o.rot))
        R = o.rot_mat()
        d = dict(mode='handle', name=name, o=o, st=st, R=R, Rt=mat_T(R), pushed=False, x=e.x, y=e.y)
        kind = name.split(':')[0]
        if kind in ('mx', 'my'):
            ai = 0 if kind == 'mx' else 1
            ro, rd = self.cam.ray(e.x, e.y)
            # Zieh-Gerade durch den Ankerpunkt der gezeichneten Pfeile (bei mehreren Objekten: Mitte oben auf der Huelle)
            line0 = tuple(self._marrow_tp) if (len(self.sel) > 1 and getattr(self, '_marrow_tp', None)) else tuple(o.pos)
            s = closest_on_line(line0, (1.0, 0.0, 0.0) if ai == 0 else (0.0, 1.0, 0.0), ro, rd)
            d['s0'], d['mai'], d['line0'] = (s or 0.0), ai, line0
            d['grp'] = [(q, tuple(q.pos)) for q in self.sel if not q.locked]      # Mehrfachauswahl: alle gemeinsam
        elif kind == 'lift':
            ro, rd = self.cam.ray(e.x, e.y)
            s = closest_on_line((o.pos[0], o.pos[1], 0.0), (0, 0, 1), ro, rd)
            d['s0'] = s or 0.0
            d['aabb0'] = o.aabb()
            d['axy'] = (o.pos[0], o.pos[1])
        elif kind in ('rx', 'ry', 'rz'):
            ax = 'rxryrz'.index(kind) // 2
            a0 = self._ring_angle(ax, o.pos, e.x, e.y)
            d['a0'], d['ax'] = (a0 if a0 is not None else 0.0), ax          # Startwinkel im Ring (nur fuer die Anzeige)
            d['acc'] = 0.0
            d['R0'] = self._wheel_R0(o)
            d['sgn'] = self._view_sgn(ax, o)
            cp = self.cam.project(o.pos)
            d['cpx'] = (cp[0], cp[1]) if cp else (e.x, e.y)
            d['sa_last'] = math.atan2(e.y - d['cpx'][1], e.x - d['cpx'][0])
            d['Rpx'] = max(25.0, math.hypot(e.x - d['cpx'][0], e.y - d['cpx'][1]))
        self._begin_interact()
        self.drag = d

    def _ring_angle(self, ax, c, x, y):
        ro, rd = self.cam.ray(x, y)
        if abs(rd[ax]) < 1e-6:
            return None
        t = (c[ax] - ro[ax]) / rd[ax]
        if t < 0:
            return None
        p = [ro[i] + rd[i] * t - c[i] for i in range(3)]
        if ax == 0:
            return math.atan2(p[2], p[1])
        if ax == 1:
            return math.atan2(p[0], p[2])
        return math.atan2(p[1], p[0])

    def _view_sgn(self, ax, o):
        """+1, wenn die Kamera auf der +Seite der Achse ax steht (positive Drehung erscheint dann gegen den Uhrzeigersinn), sonst -1."""
        return 1 if self.cam.eye[ax] - o.pos[ax] >= 0 else -1

    def _wheel_R0(self, o):
        """Radius des Drehrads: Huellkugel des Objekts (aendert sich beim Drehen nicht) + 3 mm."""
        return 0.5 * math.sqrt(sum(float(v) ** 2 for v in o.size)) + 3.0

    def _ring_rho(self, ax, c, x, y):
        """Abstand (mm) des Mauspunkts in der Drehebene vom Drehpunkt; None, wenn die Ebene fast von der Kante gesehen wird."""
        ro, rd = self.cam.ray(x, y)
        if abs(rd[ax]) < 0.1:
            return None
        t = (c[ax] - ro[ax]) / rd[ax]
        if t < 0:
            return None
        p = [ro[i] + rd[i] * t - c[i] for i in range(3)]
        return math.sqrt(sum(v * v for v in p))

    def _handle_drag(self, e):
        d = self.drag
        if d.get('box'):
            self._box_handle_drag(e)
            return
        if d.get('along'):
            self._along_handle_drag(e)
            return
        o, st = d['o'], d['st']
        kind, *args = d['name'].split(':')
        shift = bool(e.state & 0x1)
        if not d['pushed'] and math.hypot(e.x - d['x'], e.y - d['y']) < 2:
            return
        g = self.snap
        if kind in ('mx', 'my'):
            ai = d['mai']
            ro, rd = self.cam.ray(e.x, e.y)
            s = closest_on_line(tuple(d.get('line0') or d['st']['pos']), (1.0, 0.0, 0.0) if ai == 0 else (0.0, 1.0, 0.0), ro, rd)
            if s is None:
                return
            dl = s - d['s0']
            if g:
                dl = round(dl / g) * g
            if not d['pushed']:
                self.push_undo()
                d['pushed'] = True
            grp = d.get('grp') or [(o, tuple(d['st']['pos']))]
            for q, p0 in grp:
                q.pos = list(p0)
                q.pos[ai] += dl
                q.touch()
            self._move_dim = dict(id=o.id, ax=ai, p0=tuple(d['st']['pos']), dist=float(dl)) if len(grp) == 1 else None
            self.hint('Verschoben entlang %s: %s mm' % ('XY'[ai], fmt(round(dl, 3))))
            self._sync_panel()
            self.request_redraw()
            return
        elif kind == 'lift':
            ro, rd = self.cam.ray(e.x, e.y)
            axy = d.get('axy') or (st['pos'][0], st['pos'][1])
            s = closest_on_line((axy[0], axy[1], 0.0), (0, 0, 1), ro, rd)
            if s is None:
                return
            dz = s - d['s0']
            if g:
                mz = d['aabb0'][0][2] + dz
                dz += snap_val(mz, g) - mz
            if not d['pushed']:
                self.push_undo()
                d['pushed'] = True
            for q, p0 in (d.get('multi') or [(o, st['pos'])]):
                q.pos[2] = p0[2] + dz
                q.touch()
            self.hint('Höhe über Plane: %.1f mm' % self._sel_aabb()[0][2])
            self._sync_panel()
            self.request_redraw()
            return
        elif kind in ('rx', 'ry', 'rz'):
            # Wie ein Zifferblatt: Der Winkel wird am Bildschirm um den Drehpunkt gemessen (unabhaengig von der Kameraneigung);
            # gegen den Uhrzeigersinn = positiv. Die Drehrichtung im Raum (d['sgn']) richtet sich nach der Blickseite.
            cpx = d['cpx']
            if math.hypot(e.x - cpx[0], e.y - cpx[1]) >= 6.0:
                sa = math.atan2(e.y - cpx[1], e.x - cpx[0])
                da = -(sa - d['sa_last'])
                da = (da + math.pi) % (2 * math.pi) - math.pi
                d['acc'] += da
                d['sa_last'] = sa
            disp = math.degrees(d['acc'])
            step = 0.0
            if not shift:
                rho = self._ring_rho(d['ax'], st['pos'], e.x, e.y)
                if rho is not None:
                    # Drehrad: inneres Rad (Band) = feste 22.5-Grad-Stufen, aeusseres Rad = fein (1 Grad), weit aussen 0.1 Grad
                    m = rho / d['R0']
                    step = 360.0 / WHEEL_SEGMENTS if m <= WHEEL_BAND else (1.0 if m <= WHEEL_FINE else 0.1)
                else:                                   # Ring fast von der Kante gesehen: Bildschirmabstand wie frueher
                    m = math.hypot(e.x - d['cpx'][0], e.y - d['cpx'][1]) / d['Rpx']
                    for lim, stp in ROT_STEPS:
                        if m <= lim:
                            step = stp
                            break
                disp = round(disp / step) * step
            delta = d['sgn'] * disp                    # Drehwinkel um die +Achse (Weltvorzeichen)
            d['delta'], d['disp'], d['step'] = delta, disp, step
            d['rinfo'] = ('%+g\u00b0   (Raster %g\u00b0 - weiter weg = feiner)' % (round(disp, 2), step)
                          if step else '%+.1f\u00b0 (frei)' % disp)
            if not d['pushed']:
                if math.hypot(e.x - d['x'], e.y - d['y']) < 3:
                    return
                self.push_undo()
                d['pushed'] = True
            Rn = mat_mul(axis_matrix(d['ax'], delta), d['R'])
            rot_new = list(euler_from_matrix(Rn))
            if rot_new != list(o.rot):                  # im Raster (22,5 Grad) bleibt der Winkel oft gleich: dann nichts neu
                o.rot = rot_new
                o.touch()
            self.hint('Drehung um %s: %s' % ('XYZ'[d['ax']], d['rinfo']))
            now = time.perf_counter()
            if now - d.get('t_panel', 0.0) >= PANEL_DRAG_DT:
                d['t_panel'] = now
                self._sync_panel()
            self.request_redraw()
            return

    # ---- Bibliothek
    def _lib_press(self, e, entry):
        self._lib_drag = (e.x_root, e.y_root)
        if entry[1] == 'valvefig':                               # "Ventilkappe in Figur": nichts zum Ablegen, wirkt auf die Auswahl
            self._lib_entry = None
            return
        self._lib_entry = entry
        self.hint('"%s": auf die Arbeitsfl\u00e4che ziehen oder klicken und dann auf eine Fl\u00e4che klicken' % entry[0])

    def _lib_pointer(self, e):
        w = self.winfo_containing(e.x_root, e.y_root)
        if w is self.canvas:
            return e.x_root - self.canvas.winfo_rootx(), e.y_root - self.canvas.winfo_rooty()
        return None

    def _lib_motion(self, e):
        entry = self._lib_entry
        if entry is None:
            return
        pt = self._lib_pointer(e)
        if pt:
            if not self.place:
                self._place_begin(entry, False)
            self._place_move(*pt)
        elif self.place and not self.place['sticky']:
            self._place_cancel()

    def _lib_release(self, e, entry):
        if entry[1] == 'valvefig':                               # Klick: Generator fuer die gewaehlte Figur (ohne Auswahl: Hinweis)
            self._lib_entry = None
            if math.hypot(e.x_root - self._lib_drag[0], e.y_root - self._lib_drag[1]) < 6 and not self.place:
                self.cmd_valve()
            else:
                self.nein('Ventilkappe in Figur: Figur wählen und die Kachel anklicken (nicht ziehen)')
            return
        pt = self._lib_pointer(e)
        self._lib_entry = None
        if self.place and not self.place['sticky']:
            if pt:
                self._place_move(*pt)
                self._place_commit()
            else:
                self._place_cancel()
            return
        moved = math.hypot(e.x_root - self._lib_drag[0], e.y_root - self._lib_drag[1])
        if moved < 6 and not self.place:
            self._place_begin(entry, True)
            self.hint('Klicken Sie auf den Boden oder eine Fl\u00e4che zum Ablegen (Esc = abbrechen)')

    def _place_begin(self, entry, sticky):
        if self.place:
            self._place_cancel()
        o = self._new_obj(entry)
        if o.kind == 'text':
            from .textgen import text_aspect
            o.size[0] = o.size[1] * text_aspect(o.params['text'], o.params['font'])
        self.push_undo()
        self.objs.append(o)
        self.sel = [o]
        self.place = dict(obj=o, sticky=sticky, entry=entry)
        self._selection_changed()

    def _place_move(self, x, y):
        o = self.place['obj']
        ro, rd = self.cam.ray(x, y)
        best = None
        hit = pick.raycast(ro, rd, [q for q in self.objs if not q.hidden], exclude=o, fast=True)
        if hit:
            best = (hit[2], hit[0])
        pl = ray_plane_z(ro, rd, 0)
        if pl is not None:
            tpl = math.sqrt(sum((pl[i] - ro[i]) ** 2 for i in range(3)))
            if best is None or tpl < best[1]:
                best = (pl, tpl)
        if best is None:
            return
        pt = best[0]
        g = self.snap
        w, dd, h = o.size
        o.pos[0] = snap_val(pt[0] - w / 2, g) + w / 2 if g else pt[0]
        o.pos[1] = snap_val(pt[1] - dd / 2, g) + dd / 2 if g else pt[1]
        o.pos[2] = pt[2] + h / 2
        o.touch()
        self._sync_panel()
        self.request_redraw()

    def _place_commit(self):
        p = self.place
        self.place = None
        self._lib_entry = None
        self.hint('%s platziert' % p['entry'][0])
        self._selection_changed()
        if p['entry'][1] == 'sign':                              # Text-Schild: gleich das Fenster mit seinen Einstellungen
            self.after(60, lambda o=p['obj']: self.cmd_sign(o) if o in self.objs else None)
        if p['entry'][1] == 'chain':                             # Kettengeflecht: ebenso
            self.after(60, lambda o=p['obj']: self.cmd_chain(o) if o in self.objs else None)
        if p['entry'][1] == 'mech':                              # Mechanik-Generator: ebenso
            self.after(60, lambda o=p['obj']: self.cmd_mech(o) if o in self.objs else None)

    def _place_cancel(self):
        p = self.place
        self.place = None
        self._lib_entry = None
        if p:
            self.objs = [q for q in self.objs if q is not p['obj']]
            self.sel = []
            if self.undo_stack:
                self.undo_stack.pop()
            self._set_dirty(True)                             # das Teil kann schon in der Datei stehen
            self._selection_changed()

    # ================================================================= Zeichnen
    def request_redraw(self):
        if self._redraw_job is None:
            self._redraw_job = self.after_idle(self.redraw)

    def redraw(self):
        self._redraw_main()
        self._draw_toolicons()

    def _redraw_main(self):
        self._redraw_job = None
        self._wheel_gpu = None
        try:
            from . import offset as _of, roundfeat as _rf, busy as _bz
            if not _rf.PREVIEW and not _bz.active():
                # Toleranz (hc.offset): grosse, noch nicht berechnete Netze nicht unsichtbar beim Zeichnen rechnen (das Fenster
                # stuende ohne Anzeige), sondern hier mit Fortschritt - egal welche Aenderung sie ausgeloest hat
                pend_ = [o for o in self.objs if not o.hidden and _of.pending(o)]
                if pend_:
                    still = not self.dirty and getattr(self, '_saved_sig', None) == self._state_sig()
                    self._tol_prepare(pend_, cancellable=False)
                    if still:
                        self._saved_sig = self._state_sig()        # nur gerechnet, nichts geaendert: keine Frage nach dem Speichern
        except Exception:   # noqa - Zeichnen geht vor
            pass
        self.byid = {o.id: o for o in self.objs}
        pm = max(self.plane)
        step = 10 if pm <= 400 else 50
        if pm <= 50:
            step = 5
        if self.grid_step:
            step = self.grid_step
        self.renderer.auto_hide_minor = True             # feine Linien erst, wenn sie mind. 4 px auseinander liegen (0.163.0: sonst graue Flaeche)
        self.renderer.draw_edges = bool(self.edges_var.get())
        self._sync_list()
        vis = self._deform_vis([o for o in self.objs if not o.hidden])
        neu_ = self._dupl_prev() if self.dupl is not None else ()         # Duplikation: Vorschau beim Ziehen
        schatten = vis                                                   # Schatten der einzelnen Teile: derselbe wie der des vereinigten Koerpers
        frist, self._union_frist = self._union_frist, 0.05
        vis = self._display_objs(self._dupl_split(vis) if neu_ else vis, frist)
        if self._union_offen and self._union_job is None:
            self._union_bild, self._union_job = time.perf_counter(), self.after(1, self._union_weiter)
        if neu_:
            vis = list(vis) + neu_
        if self.hl_ghosts and not (self.drag and self.drag.get('mode') in DRAG_MODES):
            vis = list(vis) + self.hl_ghosts
        sel_ids = {o.id for o in self.sel}
        sel_ids.update(o.id for o in neu_)
        if self.gpu is not None:
            try:
                g = self.gpu
                g.hole_alpha = 115 if self.hole_transparent else 255
                g.auto_hide_minor = True
                g.wire = self.wire
                g.vmode = {'clay': 1, 'overhang': 2, 'backface': 3}.get(self.view_mode, 0)
                g.xray = self.view_mode == 'xray'
                g.draw_edges = bool(self.edges_var.get())
                g.interacting = bool(self._interacting or (self.drag and self.drag.get('mode') in DRAG_MODES))
                g.decals = self._build_decals(schatten)
                c = self.canvas
                pres = self._presenter
                if pres is None and self._presenter_ok:
                    try:
                        from . import direct
                        pres = self._presenter = direct.make(c)
                    except Exception as ex:   # noqa
                        print('Schnelle Bilduebergabe aus:', ex, file=sys.stderr)
                        self._presenter_ok = False
                # Drehrad: von der Grafikkarte gleich mit ins Bild zeichnen (siehe _draw_rot_wheel)
                g.overlay = None
                try:                                    # Aero: Hintergrundbild nur in der Hauptansicht (glrender.backdrop)
                    g.backdrop = self._aero_backdrop()
                    g.backdrop_uv = self._aero_bd_uv() if g.backdrop is not None else None
                except Exception:  # noqa
                    g.backdrop = g.backdrop_uv = None
                wo = self._wheel_target()
                if wo is not None:
                    try:
                        geo = self._rot_wheel_geo(wo)
                        ov = self._wheel_tris(geo) if geo is not None else None
                        if ov is not None:
                            g.overlay = ov
                            self._wheel_gpu = (wo, geo)
                    except Exception:  # noqa
                        g.overlay, self._wheel_gpu = None, None
                try:
                    img = g.render(self.cam, vis, sel_ids, self.plane, step, grid=self._grid_shown(), gizmo=False,
                                   raw=pres or False)
                finally:
                    g.overlay = None
                    g.backdrop = g.backdrop_uv = None
                c.delete('all')
                c.configure(bg=render.BG)
                if isinstance(img, tuple):
                    # nur den geaenderten Bildausschnitt an Tk geben (siehe direct.py) - haelt das Ziehen bei grossen Fenstern fluessig
                    try:
                        moved = self.cam.version != getattr(self, '_pres_camv', None)   # Kamera bewegt: kein Bildvergleich (4K: ~5 ms)
                        self._pres_camv = self.cam.version
                        pres.show(img[3], img[1], img[2], moved=moved)
                    except Exception as ex:   # noqa
                        if getattr(pres, 'bgra', False):         # der direkte Weg geht hier nicht: ab dem naechsten Bild present.Presenter
                            from . import direct
                            direct.off(ex)
                            self._presenter = None
                            self.request_redraw()
                            return
                        print('Schnelle Bilduebergabe aus:', ex, file=sys.stderr)
                        self._presenter, self._presenter_ok = None, False
                        c.delete('all')
                        self._photo = render.ImageTk.PhotoImage(
                            render.Image.frombuffer('RGB', (img[1], img[2]), img[3], 'raw', 'RGBX', 0, -1))
                        c.create_image(0, 0, anchor='nw', image=self._photo)
                else:
                    self._photo = render.ImageTk.PhotoImage(img)
                    c.create_image(0, 0, anchor='nw', image=self._photo)
            except Exception as ex:  # noqa
                if not self.__dict__.get('_gpu_pech'):  # ein Bild ging schief: Sammelpuffer von vorn und noch einmal; erst beim zweiten Mal in Folge
                    self._gpu_pech = True               # zeichnet der Prozessor
                    try:
                        self.gpu.stapel.leeren()
                        print('Bild wird wiederholt:', ex, file=sys.stderr)
                        self.request_redraw()
                        return
                    except Exception:   # noqa
                        pass
                print('GPU-Renderer deaktiviert:', ex, file=sys.stderr)
                self.gpu = None
            else:
                self._gpu_pech = False
                self._overlays_draw()
                return
        if self.aa:
            self.renderer.hole_alpha = 115 if self.hole_transparent else 255
            img = self.renderer.render_pil(self.cam, vis, sel_ids, self.plane, step, ss=2,
                                           lod=False, gizmo=False,
                                           regions=None if self._interacting else self._overlap_regions(vis))
            self._photo = render.ImageTk.PhotoImage(img)
            c = self.canvas
            c.delete('all')
            c.configure(bg=render.BG)
            c.create_image(0, 0, anchor='nw', image=self._photo)
        else:
            self.renderer.draw_scene(self.canvas, self.cam, vis, sel_ids, self.plane, step, grid=self._grid_shown(), gizmo=False)
        self._overlays_draw()

    def _overlays_draw(self):
        """Auswahl, Ansichtswuerfel, Biene, Projektname und Auswahlrahmen ueber dem Bild. Ein Fehler hier darf die Grafikkarte
        NICHT abschalten (seit 0.139.1: ein zu fruehes Zeichnen beim Start - der Projektname fehlte noch - schaltete sie fuer die
        ganze Sitzung ab, alles lief mit dem langsamen Ersatzweg; Nutzer: "unter 30fps"). Gemeldet wird nur der erste Fehler."""
        steps = [self._draw_selection, self._vc_draw, self._bee_draw, self._chip_draw]
        if self._band:
            steps.append(self._draw_band)
        for f in steps:
            try:
                f()
            except Exception as ex:  # noqa
                if not getattr(self, '_overlay_err', False):
                    self._overlay_err = True
                    print('Ansicht: %s nicht gezeichnet: %s' % (getattr(f, '__name__', f), ex), file=sys.stderr)

    def _overlap_regions(self, objs):
        """Bereiche, in denen sich (grosse) Koerper durchdringen: dort wird feiner unterteilt, damit die
        Schnittlinie sauber aussieht."""
        solids = [o for o in objs if not o.hole and o.id != -1]
        if len(solids) < 2:
            return None
        boxes = [o.aabb() for o in solids]
        res = {}
        e = 1e-6
        for i in range(len(solids)):
            for j in range(i + 1, len(solids)):
                a, b = boxes[i], boxes[j]
                if not all(a[0][k] < b[1][k] - e and b[0][k] < a[1][k] - e for k in range(3)):
                    continue
                if not (solids[i].is_heavy() or solids[j].is_heavy()):
                    continue
                mn = tuple(round(max(a[0][k], b[0][k]) - 1.0, 1) for k in range(3))
                mx = tuple(round(min(a[1][k], b[1][k]) + 1.0, 1) for k in range(3))
                for o in (solids[i], solids[j]):
                    res.setdefault(o.id, []).append((mn, mx))
        return {k: tuple(v) for k, v in res.items()} or None

    # ---- korrekte Darstellung ineinander geschobener Koerper
    def _display_objs(self, vis, frist=None):
        """Ueberlappende Volumenkoerper werden fuer die Anzeige per CSG vereinigt (wie in Tinkercad).
        frist: laenger als so viele Sekunden rechnet das Bild nicht an neuen Vereinigungen, der Rest folgt in _union_weiter (0.191.0;
        vorher stand das Fenster, bis alle fertig waren: 1500 Teile duplizieren 16 s)"""
        solids = [o for o in vis if not o.hole]
        holes = [o for o in vis if o.hole]
        self._union_offen = []
        if len(solids) < 2:
            return vis
        stand = [(o.id, o.version) for o in solids]
        groups = self.__dict__.get('_ugruppen')
        if groups is None or groups[0] != stand:                 # welche Teile sich beruehren: nur neu suchen, wenn sich eines geaendert hat
            groups = self._ugruppen = stand, self._ueberlappende([o.aabb() for o in solids])
        out = []
        cache, jetzt, sel = self.__dict__.setdefault('_ucache', {}), set(), {o.id for o in self.sel}
        bis = None if frist is None else time.perf_counter() + frist
        for nr in groups[1]:
            if len(nr) == 1 or (self.gpu is not None and len(nr) > 8):
                out.extend([solids[i] for i in nr])
                continue
            comp = [solids[i] for i in nr]
            u = self._union_display(comp, sel, jetzt, bis)
            out.extend([u] if u is not None else comp)
        # alles Gezeigte bleibt gemerkt, dazu die letzten zwoelf anderen (0.191.0; vorher war bei zwoelf Schluss: ab 13 solchen Gruppen
        # rechnete jedes Bild alle neu)
        for k in [k for k in cache if k not in jetzt][:-12] if len(cache) > len(jetzt) + 12 else ():
            del cache[k]
        return out + holes

    @staticmethod
    def _ueberlappende(boxes):
        """Huellen -> Listen der Nummern, die ueber Ueberschneidungen zusammenhaengen"""
        n = len(boxes)
        parent = list(range(n))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        e = 1e-6
        order = sorted(range(n), key=lambda i: boxes[i][0][0])
        for oi, i in enumerate(order):
            a = boxes[i]
            for j in order[oi + 1:]:
                b = boxes[j]
                if b[0][0] >= a[1][0] - e:
                    break
                if b[0][1] < a[1][1] - e and a[0][1] < b[1][1] - e and b[0][2] < a[1][2] - e and a[0][2] < b[1][2] - e:
                    parent[find(i)] = find(j)
        groups = {}
        for i in range(n):
            groups.setdefault(find(i), []).append(i)
        return list(groups.values())

    def _union_weiter(self):
        """Vereinigungen, fuer die im Bild keine Zeit blieb, in Stuecken von 30 ms nachholen: das Fenster bleibt dabei bedienbar"""
        self._union_job = None
        offen, sel, t0 = self._union_offen, {o.id for o in self.sel}, time.perf_counter()
        while offen and time.perf_counter() - t0 < 0.03:
            u = self._union_display(offen.pop(), sel)
            if u is not None and self.gpu is not None:
                self.gpu.vorbereiten(u)
        if offen and t0 - self._union_bild < 0.25:               # gezeichnet wird nur ab und zu: ein Bild kostet bei vielen Teilen selbst 30 ms
            self._union_job = self.after(1, self._union_weiter)
        else:
            self._union_frist = 0.0
            self.request_redraw()

    def _union_display(self, comp, sel, jetzt=None, bis=None):
        """sel: Nummern der gewaehlten Teile, jetzt: Menge der in diesem Bild gebrauchten Kennungen, bis: Ende der Zeit (_display_objs)"""
        a = comp[0]
        if all(o.pos == a.pos and o.color == a.color and self._xy_form(o) == self._xy_form(a) for o in comp[1:]):
            return next((o for o in comp if o.id in sel), a)     # gleiche Teile genau aufeinander (eben dupliziert): eines genuegt
        key = tuple(sorted((o.id, o.version, o.id in sel) for o in comp))
        if jetzt is not None:
            jetzt.add(key)
        cache = self._ucache
        if key in cache:
            return cache[key]
        if self._interacting or self.place or (self.drag and self.drag.get('mode') in DRAG_MODES):
            return None   # waehrend des Ziehens/Platzierens flott bleiben, danach exakt
        from . import csg
        total = sum(len(o.base_polys()) for o in comp)          # nur zaehlen (keine Weltpolygone berechnen)
        if total > (60000 if csg.HAVE_MANIFOLD else 4000):
            cache[key] = None
            return None
        if bis is not None and time.perf_counter() > bis:
            self._union_offen.append(comp)
            return None

        def tint(col):
            r, g, b = int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)
            return '#%02x%02x%02x' % (int(r + (255 - r) * 0.18), int(g + (205 - g) * 0.18),
                                      int(b + (110 - b) * 0.18))

        if csg.HAVE_MANIFOLD:                                    # schneller Weg: Dreiecke als Felder direkt durch manifold
            try:
                import numpy as np
                colidx, solids = {}, []
                # Auswahl aufhellen: NACH dem Vereinigen ueber die Lage (alles, was auf der Oberflaeche eines gewaehlten
                # Objekts liegt). Frueher wurden die Dreiecke vorher eingefaerbt - an deckungsgleichen Flaechen zweier Teile
                # (gleiche Standflaeche, ineinander geschobene Rundungen) nimmt die Vereinigung mal das eine, mal das andere
                # Dreieck: ein Flickenteppich aus hell und dunkel mit Umriss-Linien dazwischen ("sieht zerstoert aus").
                fld = None
                selA = [np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3) for o in comp if o.id in sel]
                if selA:
                    try:
                        from . import deform as _df
                        fld = _df.Field(np.concatenate(selA), exact=True)
                        if fld.rt is None:
                            fld = None
                    except Exception:  # noqa
                        fld = None
                # Der vereinigte Koerper haengt nur von den Teilen ab, nicht von der Auswahl: einmal rechnen, beim Anklicken nur neu aufhellen
                # (0.181.0 - vorher stand das Fenster nach jedem Anklicken kurz)
                geo = self.__dict__.get('_ugeo')
                if geo is None:
                    from . import npmesh
                    geo = self._ugeo = npmesh.Vorrat(1000000)
                gkey = tuple((o.id, o.version) for o in comp)
                g_ = geo.get(gkey) if fld is not None or not selA else None
                if g_ is not None:
                    colidx, res = g_['col'], g_['res']
                else:
                    for o in comp:
                        A, cols = sc.world_tri_array(o)
                        if isinstance(cols, str):
                            cols = [cols] * len(A)
                        if o.id in sel and fld is None:
                            cols = [tint(c) for c in cols]
                        solids.append((A, np.asarray([colidx.setdefault(c, len(colidx)) for c in cols], dtype=np.int64)))
                    res = csg.array_evaluate(solids, [])
                    g_ = dict(col=colidx, res=res, kanten={})
                    if res is not None and (fld is not None or not selA):
                        geo.merken(gkey, g_, len(res[0]))
                if res is not None and len(res[0]):
                    Au, ci = res
                    colors = [None] * len(colidx)
                    for c, i in colidx.items():
                        colors[i] = c
                    if fld is not None:
                        ci = np.clip(np.asarray(ci, dtype=np.int64), 0, len(colors) - 1).copy()
                        cen = np.ascontiguousarray(np.asarray(Au, dtype=np.float64).reshape(-1, 3, 3).mean(1))
                        d_, _g, v_ = fld.rt.query(cen, 1.0)
                        on = np.asarray(v_, dtype=bool) & (np.abs(np.asarray(d_, dtype=np.float64)) < 2e-4)
                        for k in np.unique(ci[on]).tolist():
                            colors.append(tint(colors[k]))
                            ci[on & (ci == k)] = len(colors) - 1
                    V = Au.reshape(-1, 3)
                    mn, mx = V.min(0), V.max(0)
                    c0 = tuple(float(mn[i] + mx[i]) / 2 for i in range(3))
                    s0 = tuple(max(float(mx[i] - mn[i]), 1e-3) for i in range(3))
                    u = sc.Obj('mesh', c0, s0, (0, 0, 0), '#888888', False, None, 'union')
                    u.base = sc.base_from_arrays(Au, np.clip(ci, 0, len(colors) - 1), colors, c0, s0)
                    u.id = -1
                    u.kanten = g_['kanten']                  # dieselben Kantenlinien bei jeder Auswahl (glrender._edge_geo)
                    cache[key] = u
                    return u
            except Exception:  # noqa
                pass
        try:
            parts = []
            for o in comp:
                cp = []
                for v, col in o.world_polys():
                    cp.extend(csg.make_polys(v, tint(col) if o.id in sel else col))
                parts.append(cp)
            acc = csg.solid_evaluate(parts, [])
            if acc is None:
                if total > 4000:
                    raise ValueError('zu gross fuer BSP')
                acc = []
                for cp in parts:
                    acc = csg.union(acc, cp)
            acc = [p for p in acc if p]
            u = sc.mesh_from_polys(acc, '#888888', 'union') if acc else None
        except Exception:  # noqa
            u = None
        if u is not None:
            u.id = -1
        cache[key] = u
        return u

    def _draw_band(self):
        c = self.canvas
        c.delete('band')
        if self._band:
            x0, y0, x1, y1 = self._band
            c.create_rectangle(x0, y0, x1, y1, outline='#2f7de0', width=2, tags='band')
            c.create_rectangle(x0, y0, x1, y1, outline='#ffffff', dash=(4, 4), tags='band')

    def _sel_aabb(self):
        if not self.sel:
            return [1e18] * 3, [-1e18] * 3
        ab, bis = zip(*[o.aabb() for o in self.sel])
        return [min(w) for w in zip(*ab)], [max(w) for w in zip(*bis)]

    def _move_arrow_polys(self, tp, hx, hy):
        """Umrisse der Verschiebe-Pfeile am Punkt tp (Bildschirm): [(Name, Farbe, [x0, y0, x1, y1, ...])]."""
        cam = self.cam
        out = []
        p0s = cam.project(tp)
        if not p0s:
            return out
        for ai, colr, nm in ((0, '#e0584f', 'mx'), (1, '#2fb35a', 'my')):
            q = [tp[0], tp[1], tp[2]]
            # Probestrecke fuer die Richtung: waechst mit dem Kameraabstand (0.116.7: bei kleinen Objekten weit weg war sie kuerzer
            # als 2 Bildpunkte - dann galt die Achse als "zeigt auf die Kamera" und die Pfeile fehlten)
            q[ai] += max(1.0, 0.25 * max(hx, hy), 0.05 * float(getattr(cam, 'dist', 0.0) or 0.0))
            p1s = cam.project(tuple(q))
            if not p1s:
                continue
            dx_, dy_ = p1s[0] - p0s[0], p1s[1] - p0s[1]
            ln_ = math.hypot(dx_, dy_)
            if ln_ < 2.0:
                continue                                     # Achse zeigt auf die Kamera: kein Pfeil
            ux_, uy_ = dx_ / ln_, dy_ / ln_
            s_ = OV
            a0 = (p0s[0] + ux_ * 13 * s_, p0s[1] + uy_ * 13 * s_)
            a1 = (p0s[0] + ux_ * 26 * s_, p0s[1] + uy_ * 26 * s_)
            a2 = (p0s[0] + ux_ * 40 * s_, p0s[1] + uy_ * 40 * s_)
            nx_, ny_ = -uy_ * s_, ux_ * s_
            pts_ = [a0[0] + nx_ * 2.6, a0[1] + ny_ * 2.6, a1[0] + nx_ * 2.6, a1[1] + ny_ * 2.6, a1[0] + nx_ * 7.5, a1[1] + ny_ * 7.5,
                    a2[0], a2[1], a1[0] - nx_ * 7.5, a1[1] - ny_ * 7.5, a1[0] - nx_ * 2.6, a1[1] - ny_ * 2.6,
                    a0[0] - nx_ * 2.6, a0[1] - ny_ * 2.6]
            out.append((nm, colr, pts_))
        return out

    def _draw_move_arrows(self, tp, hx, hy):
        """Verschiebe-Pfeile (rot = entlang X, gruen = entlang Y) am Punkt tp - fuer ein Objekt und fuer mehrere."""
        self._marrow_tp = tuple(tp)                          # Ankerpunkt: Zieh-Gerade beim Anfassen (_handle_start)
        for nm, colr, pts_ in self._move_arrow_polys(tp, hx, hy):
            self.canvas.create_polygon(pts_, fill=colr, outline='#1a1a1a', width=1.5, joinstyle='round', tags=('h', 'h:' + nm))

    # ---- Luft zwischen den Griffen (0.116.7)
    # Nutzer: "Wenn ich bei kleineren objekten in bestimmte positionen des kamerazooms gehe, dann vermischen sich die dreh und z
    # elemente ... die elemente [sollten] ab einem gewissen moment sperren damit sie sich nicht ueberlappen". Groessen-Griffe und
    # Verschiebe-Pfeile sitzen fest an der Huelle; Hoehenpfeil und Drehpfeile behalten ihren Platz, solange Luft ist - sonst ruecken
    # sie gerade so weit nach aussen, dass ueberall GIZMO_GAP Bildpunkte frei bleiben (mehr als der Fangbereich von _pick_handle).
    GIZMO_GAP = 12.0

    @staticmethod
    def _rot_arc_pts(mx_, my_, up):
        """Kreisbogen eines Drehpfeils (flache Liste): sichtbar 90 Grad (je 45 Grad links/rechts der Mitte); an den Enden ist die Linie
        um die Pfeilspitzen verlaengert (Tk kuerzt sie dort), die Spitzen folgen dem Bogen nach aussen-unten. up: Bogen oben (rot,
        gruen); sonst gespiegelt (blau, Schale unten am Objekt)."""
        R, head = 17.0 * OV, 8.0 * OV
        half = math.radians(45.0) + head / R
        pts = []
        sg = 1.0 if up else -1.0
        for k in range(0, 37):
            a = -half + 2 * half * k / 36.0
            pts.extend((mx_ + R * math.sin(a), my_ + sg * (-8.0 * OV + R * (1 - math.cos(a)))))
        return pts

    @staticmethod
    def _outline_samples(flat, closed=True, step=3.0):
        """Punkte entlang eines Umrisses (flache Liste) im Abstand <= step - fuer den Abstand zwischen Griffen."""
        P = np.asarray(flat, dtype=np.float64).reshape(-1, 2)
        segs = list(zip(P, np.roll(P, -1, 0))) if closed else list(zip(P[:-1], P[1:]))
        out = [P]
        for a, b in segs:
            n = int(math.hypot(*(b - a)) // step)
            if n > 0:
                t = (np.arange(1, n + 1) / (n + 1.0))[:, None]
                out.append(a + (b - a) * t)
        return np.vstack(out)

    def _arc_samples(self, mx_, my_, up):
        P = np.asarray(self._rot_arc_pts(mx_, my_, up), dtype=np.float64).reshape(-1, 2)
        extra = []
        for a, b in ((P[1], P[0]), (P[-2], P[-1])):           # Pfeilspitzen (arrowshape 8, 8, 4.5): hintere Ecken
            d = b - a
            d = d / max(1e-9, math.hypot(*d))
            back = b - 8.0 * OV * d
            extra += [back + 4.5 * OV * np.array((-d[1], d[0])), back - 4.5 * OV * np.array((-d[1], d[0]))]
        return np.vstack([P, np.asarray(extra)])

    @staticmethod
    def _lift_tri(x, y, low):
        a, b = 6 * OV, 8 * OV
        return [x - a, y - a, x + a, y - a, x, y + b] if low else [x - a, y + a, x + a, y + a, x, y - b]

    def _gizmo_obstacles(self, bmn, bmx, hx, hy, low):
        """Bildpunkte der festen Griffe: Groessen-Griffe und Verschiebe-Pfeile (so, wie sie gleich gezeichnet werden)."""
        cam = self.cam
        pts = []
        if self._sb_movable():
            names = ['c:%d:%d' % (sx, sy) for sx in (-1, 1) for sy in (-1, 1)] + ['ex:-1', 'ex:1', 'ey:-1', 'ey:1', 'bot' if low else 'top']
            for name in names:
                pr = cam.project(self._sb_handle_pt(name, bmn, bmx))
                if pr:
                    e5 = 5 * OV
                    pts += [(pr[0], pr[1]), (pr[0] - e5, pr[1] - e5), (pr[0] + e5, pr[1] - e5), (pr[0] - e5, pr[1] + e5), (pr[0] + e5, pr[1] + e5)]
        tp = self._sb_handle_pt('bot' if low else 'top', bmn, bmx)
        arr = [np.asarray(pts, dtype=np.float64).reshape(-1, 2)]
        for _nm, _c, flat in self._move_arrow_polys(tp, hx, hy):
            arr.append(self._outline_samples(flat))
        return np.vstack(arr)

    def _gizmo_push(self, F, u, O, gap=None, tmax=240.0):
        """Kleinstes t >= 0, mit dem die Punkte F (n, 2) um t * u verschoben ueberall mindestens gap Bildpunkte von den Punkten O
        (m, 2) entfernt sind (genau: je Punktpaar das verbotene Stueck der Geraden, dann die erste Luecke)."""
        gap = self.GIZMO_GAP * OV if gap is None else gap
        if O is None or not len(O) or not len(F):
            return 0.0
        u = np.asarray(u, dtype=np.float64)
        D = F[:, None, :] - O[None, :, :]
        b = 2.0 * (D @ u)
        cc = (D * D).sum(-1) - gap * gap
        disc = b * b - 4.0 * cc
        m = disc > 0
        if not m.any():
            return 0.0
        sq = np.sqrt(disc[m])
        t1 = (-b[m] - sq) / 2.0
        t2 = (-b[m] + sq) / 2.0
        keep = t2 > 0
        order = np.argsort(t1[keep])
        t = 0.0
        for a_, b_ in zip(t1[keep][order], t2[keep][order]):
            if a_ > t:
                break
            t = max(t, float(b_) + 0.5)
            if t >= tmax:
                return tmax
        return t

    def _draw_selection(self):
        self._dim_da = False
        self._draw_selection_()
        if self._dim_da:
            self._place_dim_window(True)                 # offenes Zahlenfeld, dessen Zahl gar keinen Platz im Bild bekam

    def _draw_selection_(self):
        self._draw_ruler()
        self._draw_deform()
        sel = self.sel
        if self.dupl is not None:
            if self._dupl_fremd():
                self._dupl_off(quiet=True)                   # ein anderes Werkzeug hat uebernommen
            else:
                self._draw_dupl()
                return
        if self.mirror is not None and not self._mirror_busy():
            self._draw_mirror()
            return
        if self.dock is not None:
            self._draw_dock()
            return
        if self.align:
            self._draw_align()
            return
        if self.selr:
            self._draw_selr()
            return
        if self.bend:
            self._draw_bend()
            return
        if (self.tbend is not None or self.tfit is not None) and not self.place and self._draw_text_mode():
            return
        if not sel or self.place:
            return
        self._dim_pos = {}
        self._dim_seg = {}
        self._dim_da = True
        c, cam = self.canvas, self.cam
        o = sel[0]
        # Rahmen, Griffe und Masse sitzen IMMER an der Huelle entlang der Weltachsen - auch bei gedrehten Objekten und bei mehreren
        # (Nutzer 2026-11-19: die Punkte zum Ziehen "muessen immer ihre position behalten"); siehe selbox
        bmn, bmx = self._sel_box()
        pos = [(bmn[i] + bmx[i]) / 2 for i in range(3)]
        hx, hy, hz = [(bmx[i] - bmn[i]) / 2 for i in range(3)]

        def L(x, y, z):
            return (pos[0] + x, pos[1] + y, pos[2] + z)

        corners = [L(sx * hx, sy * hy, sz * hz) for sz in (-1, 1) for sy in (-1, 1) for sx in (-1, 1)]
        for i in range(8):
            for bit in (1, 2, 4):
                if not i & bit:
                    s = cam.segment(corners[i], corners[i | bit])
                    if s:
                        c.create_line(s, fill=HONEY, dash=(5, 3), width=1)

        def label(p, text, axis):
            pr = cam.project(p)
            if pr:
                tg = ('dim', 'dim:%d' % axis)
                t = c.create_text(pr[0], pr[1], text=text, fill=render.LABEL, font=FONT_B, tags=tg)
                x0, y0, x1, y1 = c.bbox(t)
                r = c.create_rectangle(x0 - 6, y0 - 2, x1 + 6, y1 + 2, fill=axis_tint(axis, PANEL2, 0.22),
                                       outline='#8d96a6', width=1, tags=tg)
                c.tag_lower(r, t)
                self._dim_pos[axis] = (pr[0], pr[1])

        rp = self._ruler_size_pts()                       # bei aktivem Lineal sitzen die Groessenzahlen an den blauen Balken
        dims_late = not rp and len(sel) == 1 and not sel[0].locked    # erst nach den Drehpfeilen: die Zahlen weichen ihnen aus
        if rp:
            label(rp[0], fmt(2 * hx), 0)
            label(rp[1], fmt(2 * hy), 1)
            label(rp[2], fmt(2 * hz), 2)
        elif not dims_late:
            self._draw_dims(bmn, bmx)                     # Zahlen nah an den Kanten, zum aktiven Griff mit Masspfeilen
        self._place_dim_window()
        smn, smx = self._sel_aabb()
        self._draw_lift_info(sel, smn, smx)
        if len(sel) > 1 and any(not q.locked for q in sel):
            tpm = ((bmn[0] + bmx[0]) / 2.0, (bmn[1] + bmx[1]) / 2.0, bmx[2])
            if self._sb_movable():
                tpm = self._draw_size_handles(bmn, bmx) or tpm   # Groessen-Griffe auch bei mehreren Objekten
            self._draw_move_arrows(tpm, hx, hy)                  # Verschiebe-Pfeile auch bei mehreren Objekten (seit 0.107.1)
            low_ = self._low_handles and self._sb_movable()
            self._draw_lift_arrow(smn, smx, low_, obst=self._gizmo_obstacles(bmn, bmx, hx, hy, low_))   # Hoehenpfeil, mit Luft
            c.tag_raise('liftval')
        if len(sel) != 1 or sel[0].locked:
            self._ang_close()
            return

        # kleine, bildschirmfeste Drehpfeile wie in Tinkercad: zwei ueber den hinteren oberen Kanten (Drehen um X / Y),
        # einer unter der vorderen unteren Kante (Drehen um Z). Groesse in Pixeln, Abstand waechst nur leicht mit dem Objekt.
        amn, amx = o.aabb()
        self._ring_pos = {}
        cols = ('#e0584f', '#2fb35a', '#3b82f0')
        xs_, ys_ = (amn[0], amx[0]), (amn[1], amx[1])
        # Luft zwischen den Griffen (0.116.7): erst der Hoehenpfeil (ruckt nach oben), dann die Drehpfeile (schraeg zur Seite) - jeder
        # nur so weit, dass er GIZMO_GAP zu den festen Griffen und zu den schon gesetzten haelt; bei grossen Objekten bleibt alles
        low_ = self._sb_low(bmn, bmx)
        obst = self._gizmo_obstacles(bmn, bmx, hx, hy, low_)
        lift_at = self._lift_place(amn, amx, low_, obst)
        if lift_at is not None:
            obst = np.vstack([obst, self._outline_samples(self._lift_tri(lift_at[0], lift_at[1], low_))])
        top_c = cam.project(((bmn[0] + bmx[0]) / 2.0, (bmn[1] + bmx[1]) / 2.0, bmx[2]))

        def corner_scr(ix, iy, z):
            return cam.project((xs_[ix], ys_[iy], z))

        top = {(ix, iy): corner_scr(ix, iy, amx[2]) for ix in (0, 1) for iy in (0, 1)}
        bot = {(ix, iy): corner_scr(ix, iy, amn[2]) for ix in (0, 1) for iy in (0, 1)}
        self._gz = None
        if all(top.values()) and all(bot.values()):
            ext = max(max(v[0] for v in top.values()) - min(v[0] for v in top.values()),
                      max(v[1] for v in bot.values()) - min(v[1] for v in top.values()))
            off = min(55.0 * OV, 16.0 * OV + 0.07 * ext)
            tcx = sum(v[0] for v in top.values()) / 4.0

            def draw_arc(ax, mx_, my_, up, u):
                # rot/gruen: Bogen oben; blau (unten am Objekt): Schale, Spitzen nach oben. Liegt er zu nah an einem anderen Griff,
                # rueckt er entlang u weg (0.116.7)
                nonlocal obst
                F = self._arc_samples(mx_, my_, up)
                t = self._gizmo_push(F, u, obst)
                mx_, my_ = mx_ + u[0] * t, my_ + u[1] * t
                tg = ('h', 'h:' + ('rx', 'ry', 'rz')[ax])
                c.create_line(self._rot_arc_pts(mx_, my_, up), fill=cols[ax], width=max(1, round(3 * OV)), capstyle='round',
                              joinstyle='round', arrow='both', arrowshape=(8 * OV, 8 * OV, 4.5 * OV), tags=tg)
                self._ring_pos[ax] = (mx_, my_)
                obst = np.vstack([obst, F + np.asarray(u, dtype=np.float64) * t])

            # wie layerling: jeder der beiden oberen Drehpfeile gehoert fest zu SEINER Achse und sitzt ueber der Mitte der oberen
            # Kante der Seite, die von der Kamera abgewandt ist - rot (Drehen um X) an der -X/+X-Seite, gruen (Drehen um Y) an der
            # -Y/+Y-Seite: das Drehrad liegt dann in der Ebene dieser Seite und ist von vorn zu sehen (nicht hochkant).
            # Er wechselt die Seite erst, wenn die Ansicht um 180 Grad gedreht ist (mit etwas Hysterese um die Mitte).
            cx_, cy_ = (amn[0] + amx[0]) / 2.0, (amn[1] + amx[1]) / 2.0
            sides = getattr(self, '_rot_sides', None) or {}
            arc_side = getattr(self, '_arc_side', None) or {}
            for axis, pts3 in ((0, ((amn[0], cy_, amx[2]), (amx[0], cy_, amx[2]))),      # rot (um X): Kanten der X-Seiten
                               (1, ((cx_, amn[1], amx[2]), (cx_, amx[1], amx[2])))):     # gruen (um Y): Kanten der Y-Seiten
                pr2 = [cam.project(q) for q in pts3]
                if None in pr2:
                    continue
                # abgewandt = weiter weg von der Kamera (Tiefe); Hysterese: erst wechseln, wenn die andere Seite klar weiter weg ist
                dep = [self._cam_depth(q) for q in pts3]
                cur = sides.get(axis)
                if cur is None:
                    cur = 0 if dep[0] >= dep[1] else 1
                elif dep[1 - cur] > dep[cur] + 0.06 * max(1e-6, abs(pts3[1][0] - pts3[0][0]) + abs(pts3[1][1] - pts3[0][1])):
                    cur = 1 - cur
                sides[axis] = cur
                mx_, my_ = pr2[cur][0], pr2[cur][1]
                # vom Objekt weg nach aussen ruecken (auf dem Bildschirm weg von der Mitte der Oberseite)
                dx_ = mx_ - tcx
                mx_ += max(-1.0, min(1.0, dx_ / 40.0)) * off * 0.35
                my_ -= off
                # zu nah an anderen Griffen: schraeg nach oben zu SEINER Seite ausweichen (Seite mit Hysterese, damit nichts springt)
                dxs = mx_ - (top_c[0] if top_c else tcx)
                sd = arc_side.get(axis)
                if sd is None:
                    sd = (1 if dxs > 0 else -1) if abs(dxs) > 2.0 else (-1 if axis == 0 else 1)
                elif dxs * sd < -8.0:
                    sd = -sd
                arc_side[axis] = sd
                draw_arc(axis, mx_, my_, True, (sd * 0.894427, -0.447214))
            self._rot_sides = sides
            self._arc_side = arc_side
            fr = max(bot, key=lambda k: bot[k][1])
            nbs = [(1 - fr[0], fr[1]), (fr[0], 1 - fr[1])]
            nb = max(nbs, key=lambda k: bot[k][0])
            mx_ = (bot[fr][0] + bot[nb][0]) / 2.0 + off * 0.5
            my_ = (bot[fr][1] + bot[nb][1]) / 2.0 + off * 0.8
            draw_arc(2, mx_, my_ + 6.0, False, (0.0, 1.0))
            self._gz = off
        if dims_late:
            self._draw_dims(bmn, bmx, avoid=list(self._ring_pos.values()))
            self._place_dim_window()
        self._wheel_label = None
        self._draw_rot_wheel(o)
        self._place_ang_window()

        # Groessen-Griffe an der festen Huelle; der Hoehen-Griff sitzt unten, wenn die Kamera von unten schaut (siehe selbox)
        tp = self._draw_size_handles(bmn, bmx)
        self._draw_along_dots(o)                         # Punkte fuer Hoehe / Breite am Ende (Gefaelle, Zulaufen)
        # Verschiebe-Pfeile (wie layerling): roter Pfeil = entlang X, gruener = entlang Y, neben dem Hoehen-Griff in der Mitte.
        # Ziehen verschiebt das Objekt genau auf dieser Achse; danach steht die verschobene Strecke als aenderbare Zahl da.
        self._draw_move_arrows(tp, hx, hy)
        self._draw_surf_marks(o)
        md = getattr(self, '_move_dim', None)
        if md and md['id'] == o.id and abs(md['dist']) > 1e-9:
            ai = md['ax']
            ok_ = all(abs(o.pos[k] - (md['p0'][k] + (md['dist'] if k == ai else 0.0))) < 1e-6 for k in range(3))
            if not ok_:
                self._move_dim = None                        # Objekt wurde anders bewegt: das Mass gilt nicht mehr
            else:
                smn_, smx_ = o.aabb()
                e1 = [(smn_[0] + smx_[0]) / 2.0, (smn_[1] + smx_[1]) / 2.0, smn_[2]]
                # Masslinie am Boden, an der Seite des Objekts (quer zur Bewegung nach aussen versetzt)
                oi = 1 - ai
                e1[oi] = smn_[oi] if cam.eye[oi] < e1[oi] else smx_[oi]
                e1[ai] = smn_[ai] if md['dist'] > 0 else smx_[ai]
                e0 = list(e1)
                e0[ai] -= md['dist']
                sg_ = cam.segment(tuple(e0), tuple(e1))
                if sg_:
                    c.create_line(sg_, fill='#ffffff', width=2, arrow='last', arrowshape=(9, 10, 4), tags=('movedim',))
                    c.create_line(sg_, fill='#1a1a1a', width=1, dash=(3, 3), tags=('movedim',))
                label(((e0[0] + e1[0]) / 2.0, (e0[1] + e1[1]) / 2.0, e0[2]), fmt(round(md['dist'], 3)), 3 + ai)
                self._place_dim_window()
        mn, mx = sel[0].aabb()
        self._draw_lift_arrow(mn, mx, low_, at=lift_at)
        for nm in ('h:rx', 'h:ry', 'h:rz'):
            c.tag_raise(nm)
        c.tag_raise('liftval')
        c.tag_raise('rotlabel')                      # Gradzahl des Drehrads ueber allem (auch ueber dem Hoehenpfeil)

    # ---- Hoehenpfeil / Hoehenangabe (wie Tinkercad)
    def _lift_place(self, mn, mx, low, obst=None):
        """Mitte des schwarzen Hoehenpfeils (Bildschirm): in relativem Abstand ueber der Auswahl (low: darunter); liegt er zu nah an
        einem anderen Griff (obst), rueckt er weiter nach oben (unten), bis ueberall GIZMO_GAP frei ist (0.116.7). -> (x, y) oder None"""
        cam = self.cam
        top = [cam.project((x, y, mx[2])) for x in (mn[0], mx[0]) for y in (mn[1], mx[1])]
        bot = [cam.project((x, y, mn[2])) for x in (mn[0], mx[0]) for y in (mn[1], mx[1])]
        if None in top or None in bot:
            return None
        ext = max(max(q[0] for q in top) - min(q[0] for q in top), max(q[1] for q in bot) - min(q[1] for q in top))
        off = min(55.0, 16.0 + 0.07 * ext)
        pr = cam.project(((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, mn[2] if low else mx[2]))
        if not pr:
            return None
        x, y = pr[0], (pr[1] + off + 18 if low else pr[1] - off - 18)
        if obst is not None:
            u = (0.0, 1.0) if low else (0.0, -1.0)
            t = self._gizmo_push(self._outline_samples(self._lift_tri(x, y, low)), u, obst)
            y += u[1] * t
        return x, y

    def _draw_lift_arrow(self, mn, mx, low=False, obst=None, at=None):
        """Schwarzer Pfeil nach oben in relativem Abstand ueber der Auswahl (auch bei mehreren Objekten). low: die Kamera schaut von
        unten - der Pfeil sitzt dann unter der Auswahl (beim Hoehen-Griff, der auch unten ist) und zeigt nach unten. at: schon
        ausgerechnete Lage (siehe _lift_place)."""
        p = at if at is not None else self._lift_place(mn, mx, low, obst)
        if p is None:
            return
        self.canvas.create_polygon(self._lift_tri(p[0], p[1], low), fill='#101010', outline='#ffffff', width=1, tags=('h', 'h:lift'))

    def _paint_overlay(self, shapes, tag):
        """Durchsichtige Flaechen/Linien ueber dem Bild zeichnen: shapes = [(Punkte, Fuellfarbe RGBA|None, Linienfarbe RGBA|None, Breite)]."""
        from PIL import Image, ImageDraw
        c = self.canvas
        pts = [q for sh in shapes for q in sh[0]]
        if not pts:
            return
        W, H = max(2, c.winfo_width()), max(2, c.winfo_height())
        x0 = max(0, int(min(q[0] for q in pts)) - 4)
        y0 = max(0, int(min(q[1] for q in pts)) - 4)
        x1 = min(W, int(max(q[0] for q in pts)) + 5)
        y1 = min(H, int(max(q[1] for q in pts)) + 5)
        if x1 <= x0 or y1 <= y0:
            return
        SS = 2
        layer = Image.new('RGBA', ((x1 - x0) * SS, (y1 - y0) * SS), (0, 0, 0, 0))
        dw = ImageDraw.Draw(layer)
        for poly, fill, line, wd in shapes:
            tp = [((q[0] - x0) * SS, (q[1] - y0) * SS) for q in poly]
            if fill and len(tp) >= 3:
                dw.polygon(tp, fill=fill)
            if line:
                dw.line(tp + ([tp[0]] if fill else []), fill=line, width=int(wd * SS))
        layer = layer.resize((x1 - x0, y1 - y0), Image.LANCZOS)
        self._overlay_photos = getattr(self, '_overlay_photos', {})
        self._overlay_photos[tag] = render.ImageTk.PhotoImage(layer)
        c.create_image(x0, y0, anchor='nw', image=self._overlay_photos[tag], tags=tag)

    def _hull_xy(self, o):
        """Konvexe Huelle (X/Y, numpy Nx2) eines Objekts; je Objekt gecacht (bis zur naechsten Aenderung)."""
        import numpy as np
        h = o._cache.get('hullxy')
        if h is None:
            from . import npmesh
            base, h = o.base_polys(), np.zeros((0, 2))
            if len(base):
                h = npmesh.outline(base, o.rot_mat(), [o.size[i] * o.flip[i] for i in range(3)], o.pos)
                if len(h) < 3:                                   # von oben nur ein Strich
                    (x0, y0, _z0), (x1, y1, _z1) = o.aabb()
                    h = np.asarray([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
            o._cache['hullxy'] = h
        return h

    @staticmethod
    def _xy_key(o):
        """Schluessel fuer alles, was nur von der Draufsicht abhaengt: aendert sich beim reinen Anheben (Z) nicht."""
        return o.id, round(o.pos[0], 5), round(o.pos[1], 5), App._xy_form(o)

    @staticmethod
    def _xy_form(o):
        """Groesse, Drehung, Spiegelung, Netz und Einstellungen als Schluessel; je Bild fuer jedes Teil gefragt, darum am Teil gemerkt (auch
        ueber das Verschieben hinweg)"""
        stand = (*o.rot, *o.size, *o.flip, _kennung(o.base_polys()))
        c = o._cache.get('xyform')
        if c is None or c[0] != stand:
            try:
                par = tuple(sorted((k, v) for k, v in o.params.items()))
            except TypeError:
                par = o.version
            c = o._cache['xyform'] = stand, (*(round(v, 5) for v in stand[:6]), *stand[6:], par)
        return c[1]

    def _footprint_xy(self, sel):
        """Umriss (konvexe Huelle, X/Y) der Auswahl - fuer den hellblauen Umriss auf der Platte."""
        import numpy as np
        exact = bool(self.exact_foot_var.get())
        key = (exact,) + tuple(self._xy_key(o) for o in sel)
        if self._lift_foot is not None and self._lift_foot[0] == key:
            return self._lift_foot[1]
        if not exact:                                   # nur Breite und Laenge (X/Y): Rechteck um die Auswahl, schnell
            bbs = [o.aabb() for o in sel]
            x0, x1 = min(b[0][0] for b in bbs), max(b[1][0] for b in bbs)
            y0, y1 = min(b[0][1] for b in bbs), max(b[1][1] for b in bbs)
            rect = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            self._lift_foot = (key, rect)
            return rect
        pts = [self._hull_xy(o) for o in sel]
        pts = [p for p in pts if len(p)]
        if not pts:
            return []
        from . import npmesh
        A = np.concatenate(pts)
        hull = [tuple(p) for p in npmesh.huelle2d(A)]
        if len(hull) < 3:
            mn, mx = A.min(0), A.max(0)
            hull = [(mn[0], mn[1]), (mx[0], mn[1]), (mx[0], mx[1]), (mn[0], mx[1])]
        self._lift_foot = (key, hull)
        return hull

    # ---- Decals auf der Platte (GPU): Umriss der Hoehenangabe und weicher Schatten - tiefengeprueft, Objekte verdecken sie
    CONVEX_KINDS = ('box', 'cone', 'pyramid', 'wedge', 'roof', 'sphere', 'dome', 'icosa', 'rbox', 'paraboloid')

    def _build_decals(self, vis):
        out = []
        if self.shadow_var.get() and self.view_mode != 'wire':
            d = self._shadow_decal(vis)
            if d:
                out.append(d)
        d = self._foot_decal()
        if d:
            out.append(d)
        if self.ruler is not None:
            out.extend(self._ruler_decals())
        return out

    def _decal_cached(self, key, build, netze=()):
        """netze: kleine Netze, deren id() im Schluessel steckt - sie bleiben, solange der Eintrag bleibt (sonst bekaeme ein neues dieselbe)"""
        cache = self.__dict__.setdefault('_decal_cache', {})
        v = cache.get(key)
        if v is None:
            if len(cache) > 8:
                cache.pop(next(iter(cache)))
            v = cache[key] = build(), netze
        return v[0]

    def _shadow_fast(self):
        """Schnelle Ersatzform fuer den Schatten? Nur waehrend an einem Griff gezogen wird, der die Draufsicht aendert
        (Groesse, Drehung) - nicht beim Anheben: dabei bleibt die Draufsicht gleich."""
        d = self.drag
        return bool(d and d.get('mode') == 'handle' and d.get('name') != 'lift')

    def _silhouette(self, o, fast=False):
        """Polygone (X/Y) der Draufsicht eines Objekts fuer den Schatten: konvexe Formen = Huelle, sonst alle Dreiecke
        (Loecher, Roehren, Text ...), bei sehr vielen Flaechen die Huelle."""
        convex = o.kind in self.CONVEX_KINDS or (o.kind == 'cylinder' and not o.params.get('inner', 0))
        nb = len(o.base_polys())
        if fast and not convex and nb > SHADOW_FAST_TRIS:
            return [[(float(x), float(y)) for x, y in self._hull_xy(o)]]       # beim Ziehen am Griff: schnelle Huelle (nur Riesen-Netze)
        if (not convex and o.kind in ('mesh', 'group', 'tube', 'torus', 'text', 'star', 'heart', 'gear', 'spring', 'roundroof', 'cylinder')
                and nb <= 8000 and not (fast and nb > 300)):   # beim Ziehen: mittlere Netze ueber den schnellen Feld-Weg unten
            polys = o.world_polys()
            if len(polys) <= 8000:
                return [[(p[0], p[1]) for p in poly] for poly, _c in polys]
        if not convex and len(o.base_polys()) <= (SHADOW_FAST_TRIS if fast else SHADOW_MAX_TRIS):
            # grosse Netze und Gruppen: die echte Draufsicht aus den Dreiecken (als Feld, schnell) statt der konvexen Huelle -
            # die Huelle legte einen grossen Fleck um alle Teile. Es genuegen die nach oben zeigenden Dreiecke.
            try:
                from . import textfit
                import numpy as np
                tri = np.asarray(textfit.world_tris(o), dtype=np.float64)
                if len(tri):
                    a, b = tri[:, 1, :2] - tri[:, 0, :2], tri[:, 2, :2] - tri[:, 0, :2]
                    up = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) > 1e-12
                    if up.any():
                        return tri[up][:, :, :2]
            except Exception:  # noqa
                pass
        return [[(float(x), float(y)) for x, y in self._hull_xy(o)]]

    def _sil_masks(self, objs, ppm):
        """Draufsicht jedes Objekts als Maske (PIL 'L'): [(px, py, Maske)], Lage in Bildpunkten ab der linken oberen Ecke der Platte.
        Jedes Teil merkt sich seine Maske selbst und unabhaengig von der Lage (beim Verschieben wird nur noch eingefuegt), gleiche Teile
        teilen sich eine (0.191.0; vorher ein Speicher mit 400 Plaetzen: ab 401 Teilen zeichnete jede Bewegung alle neu, 0.7 s je Schritt)"""
        pw, pd = Renderer.plane_wd(self.plane)
        x0, y1 = -pw / 2.0, pd / 2.0
        art, gleich, offen, out = (round(ppm, 4), self._shadow_fast()), {}, [], []
        for o in objs:
            key, c = (self._xy_form(o), art), o._cache.get('sil')
            if c is not None and c[0] == key:
                gleich[key] = c
            else:
                offen.append((o, key))
        for o, key in offen:
            if key not in gleich:
                gleich[key] = key, self._sil_mask(o, ppm)
            o._cache['sil'] = gleich[key]
        for o in objs:
            m = o._cache['sil'][1]
            if m is not None:
                out.append((int(round((m[0] + o.pos[0] - x0) * ppm)), int(round((y1 - m[1] - o.pos[1]) * ppm)), m[2]))
        return out

    def _sil_mask(self, o, ppm):
        """Maske der Draufsicht eines Objekts -> (x, y, Maske), x und y der linken oberen Ecke in mm ab der Objektmitte, oder None"""
        from PIL import Image, ImageDraw
        (ax0, ay0, _z0), (ax1, ay1, _z1) = o.aabb()
        if not (ax1 - ax0) * (ay1 - ay0) * ppm * ppm < SHADOW_MAX_PX:      # (20 m: 3 GB Speicher; 100 m: das Fenster stand)
            return None
        if self.gpu is not None and len(o.base_polys()) > SHADOW_GPU_MIN:
            # viele Flaechen (gerundete Teile, Netze, Gruppen): die Grafikkarte zeichnet die Draufsicht - genau und schnell,
            # auch beim Drehen, wo die Maske je Bild neu entsteht (sonst PIL, ein Vieleck je Dreieck: 40 ms bei 40 000 Dreiecken)
            try:
                w, h = max(2, int((ax1 - ax0) * ppm) + 2), max(2, int((ay1 - ay0) * ppm) + 2)
                im = self.gpu.top_mask(o, ax0, ay1, w, h, ppm)
            except Exception:  # noqa
                im = None
            if im is not None:
                return ax0 - o.pos[0], ay1 - o.pos[1], im
        sil = self._silhouette(o, self._shadow_fast())
        if hasattr(sil, 'shape'):                                # Feld (n, 3, 2): viele Dreiecke auf einmal umrechnen
            (xmin, ymin), (xmax, ymax) = sil.reshape(-1, 2).min(0).tolist(), sil.reshape(-1, 2).max(0).tolist()
            px = sil.copy()
            px[..., 0] = (px[..., 0] - xmin) * ppm
            px[..., 1] = (ymax - px[..., 1]) * ppm
            polys = px.reshape(-1, 6).tolist()
        else:
            sil = [p for p in sil if len(p) >= 3]
            if not sil:
                return None
            xs, ys = [x for p in sil for x, _y in p], [y for p in sil for _x, y in p]
            xmin, xmax, ymin, ymax = min(xs), max(xs), min(ys), max(ys)
            polys = [[((x - xmin) * ppm, (ymax - y) * ppm) for x, y in p] for p in sil]
        im = Image.new('L', (max(2, int((xmax - xmin) * ppm) + 2), max(2, int((ymax - ymin) * ppm) + 2)), 0)
        dr = ImageDraw.Draw(im)
        for p in polys:
            dr.polygon(p, fill=255)
        return xmin - o.pos[0], ymax - o.pos[1], im

    def _shadow_decal(self, vis):
        """Weicher Schatten aller sichtbaren Volumenkoerper senkrecht nach unten auf die Platte."""
        objs = [o for o in vis if not o.hole and not getattr(o, 'ghost', False) and not o.hidden and o.aabb()[1][2] > 0.01]   # nichts komplett unter der Platte
        if not objs:
            self._schatten = None
            return None
        pw, pd = Renderer.plane_wd(self.plane)
        from .stapel import gleich, zustand
        sel = {o.id for o in self.sel}
        stand = THEME_NAME, pw, pd, self._shadow_fast(), [(o.id, *zustand(o, o.id in sel)) for o in objs]
        alt = self.__dict__.get('_schatten')
        if alt is not None and gleich(alt[0], stand):            # nichts bewegt (Ansicht drehen): der Schatten von eben
            return alt[1]
        key = ('shadow', *stand[:4], tuple(self._xy_key(o) for o in objs))

        def build():
            import numpy as np
            from PIL import Image, ImageDraw, ImageFilter
            ppm = min(3.0, 1536.0 / max(pw, pd))
            W, H = max(8, int(pw * ppm)), max(8, int(pd * ppm))
            x0, y1 = -pw / 2.0, pd / 2.0
            mask = Image.new('L', (W, H), 0)
            for x, y, im in self._sil_masks(objs, ppm):
                mask.paste(255, (x, y, x + im.size[0], y + im.size[1]), im)
            soft = max(1.2, SHADOW_BLUR_MM * ppm)
            m, q = int(3 * soft) + 3, mask.getbbox()               # nur der Ausschnitt mit Schatten (0.190.0): beim Ziehen entsteht er je Bild neu
            u0, v0, u1, v1 = (max(0, q[0] - m), max(0, q[1] - m), min(W, q[2] + m), min(H, q[3] + m)) if q else (0, 0, 8, 8)
            mask = mask.crop((u0, v0, u1, v1)).filter(ImageFilter.GaussianBlur(soft))      # leicht weich, aber klar erkennbar
            a = np.asarray(mask, dtype=np.float32) * (SHADOW_ALPHA_DARK if THEME_NAME == 'dark' else SHADOW_ALPHA)
            rgba = np.zeros((v1 - v0, u1 - u0, 4), dtype=np.uint8)
            rgba[..., 0:3] = (0, 0, 0) if THEME_NAME == 'dark' else (24, 34, 58)
            rgba[..., 3] = a.astype(np.uint8)
            return Image.fromarray(rgba, 'RGBA'), (x0 + u0 * pw / W, y1 - v1 * pd / H, x0 + u1 * pw / W, y1 - v0 * pd / H)
        netze = [o.base_polys() for o in objs]
        img, rect = self._decal_cached(key, build, [b for b in netze if type(b) is list])
        d = dict(key='shadow', img=img, rect=rect, z=0.03)
        self._schatten = stand, d, netze
        return d

    def _foot_decal(self):
        """Hellblauer, durchsichtiger Umriss des angehobenen Objekts auf der Platte (hinter dem Objekt) - wie bei Tinkercad
        schon sichtbar, sobald ein erhoehtes Objekt ausgewaehlt ist (nicht erst beim Ziehen)."""
        if self.selr or self.bend or self.align or self.place:
            return None
        sel = self.sel
        if not sel or self._sel_aabb()[0][2] <= 0.01:
            return None
        hull = self._footprint_xy(sel)
        if len(hull) < 3:
            return None
        key = ('foot', tuple((round(x, 3), round(y, 3)) for x, y in hull))

        def build():
            from PIL import Image, ImageDraw
            xs = [p[0] for p in hull]
            ys = [p[1] for p in hull]
            m = 1.5
            x0, x1, y0, y1 = min(xs) - m, max(xs) + m, min(ys) - m, max(ys) + m
            ppm = min(6.0, 1536.0 / max(x1 - x0, y1 - y0, 1.0))
            W, H = max(8, int((x1 - x0) * ppm)), max(8, int((y1 - y0) * ppm))
            im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
            dr = ImageDraw.Draw(im)
            pts = [((x - x0) * ppm, (y1 - y) * ppm) for x, y in hull]
            dr.polygon(pts, fill=(100, 190, 235, 62))             # nur die Flaeche; der Rand wird als echte 1-Pixel-Linie gezeichnet
            return im, (x0, y0, x1, y1)
        img, rect = self._decal_cached(key, build)
        # Rand: 1-Pixel-Linie wie die Rasterlinien am Boden (bei jedem Zoom gleich duenn), liegt genau auf dem Umriss der Flaeche
        loop = [(float(x), float(y)) for x, y in hull]
        return dict(key='foot', img=img, rect=rect, z=0.06, lines=[loop], line_color=(40 / 255.0, 160 / 255.0, 225 / 255.0))

    def _draw_lift_info(self, sel, mn, mx):
        """Beim Ziehen am Hoehenpfeil (und danach, bis man woanders klickt): hellblauer Umriss auf der Platte und Masslinie mit der
        Hoehe ueber der Platte; die Zahl laesst sich anklicken und eintippen."""
        d = self.drag
        active = bool((d and d.get('mode') == 'handle' and d.get('name') == 'lift') or self._lift_show or self._lift_entry)
        if not active:
            return
        cam, c = self.cam, self.canvas
        z0 = mn[2]
        shapes = []
        if z0 > 0.01 and self.gpu is None:             # mit GPU liegt der Umriss als Decal hinter dem Objekt (siehe _foot_decal)
            fp = [cam.project((x, y, 0.0)) for x, y in self._footprint_xy(sel)]
            if fp and None not in fp:
                shapes.append(([(q[0], q[1]) for q in fp], (100, 190, 235, 55), (40, 160, 225, 235), 2))
        if shapes:
            self._paint_overlay(shapes, 'liftfoot')
        # Masslinie am vorderen rechten Eck: Platte (z = 0) bis Unterkante der Auswahl
        corners = [(x, y) for x in (mn[0], mx[0]) for y in (mn[1], mx[1])]
        proj = [(cam.project((x, y, z0)), x, y) for x, y in corners]
        proj = [q for q in proj if q[0]]
        if not proj:
            return
        best = max(proj, key=lambda q: (q[0][1], q[0][0]))
        pb = best[0]
        pg = cam.project((best[1], best[2], 0.0))
        if pg is None:
            return
        xo = max(pb[0], pg[0]) + 30
        dark = '#2a2a2a'
        c.create_line(pb[0] + 4, pb[1], xo + 22, pb[1], fill=dark, width=1, tags='liftinfo')
        c.create_line(pg[0] + 4, pg[1], xo + 22, pg[1], fill=dark, width=1, tags='liftinfo')
        if abs(pg[1] - pb[1]) >= 8:
            c.create_line(xo, pg[1], xo, pb[1], fill=dark, width=1, arrow='both', arrowshape=(8, 10, 3), tags='liftinfo')
        lx, ly = xo + 52, (pg[1] + pb[1]) / 2
        self._lift_val_pos = (lx, ly)
        if self._lift_entry:
            c.create_window(*self._feld_ort(self._lift_entry[0], (lx, ly)), window=self._lift_entry[0], tags='liftwin')
        else:
            t = c.create_text(lx, ly, text='%.2f' % z0, fill='#1f2430', font=FONT_B, tags=('liftinfo', 'liftval'))
            bx0, by0, bx1, by1 = c.bbox(t)
            r_ = c.create_rectangle(bx0 - 8, by0 - 3, bx1 + 8, by1 + 3, fill='#ffffff', outline='#9aa3b2',
                                    tags=('liftinfo', 'liftval'))
            c.tag_lower(r_, t)

    def _lift_hit(self, x, y):
        c = self.canvas
        return any('liftval' in c.gettags(i) for i in c.find_overlapping(x - 2, y - 2, x + 2, y + 2))

    def _lift_clear(self):
        self._lift_show = False
        self._lift_foot = None
        if self._lift_entry:
            e = self._lift_entry[0]
            self._lift_entry = None
            try:
                e.destroy()
            except Exception:   # noqa
                pass
        self.request_redraw()

    def _lift_edit(self):
        """Zahl der Hoehenangabe anklicken: Hoehe der Unterkante ueber der Platte eintippen."""
        if self._lift_entry or not self.sel:
            return
        z0 = self._sel_aabb()[0][2]
        var = tk.StringVar(value='%.2f' % z0)
        e = tk.Entry(self.canvas, textvariable=var, width=7, justify='center', bg=PANEL2, fg=FG, insertbackground=FG,
                     relief='solid', bd=1, font=FONT_B)
        self._lift_entry = (e, var)
        e.bind('<Return>', lambda ev: self._lift_commit())
        e.bind('<KP_Enter>', lambda ev: self._lift_commit())
        e.bind('<Escape>', lambda ev: self._lift_clear())
        self.hint('Höhe über der Plane eingeben (mm), Enter bestätigt')
        self.request_redraw()
        def _focus():
            try:
                if e.winfo_exists():
                    e.focus_set()
                    e.select_range(0, 'end')
            except tk.TclError:
                pass
        self.after(30, _focus)

    def _lift_commit(self):
        if not self._lift_entry or busy.active():
            return
        e, var = self._lift_entry
        txt = var.get()
        try:
            val = max(0.0, float(txt.replace(',', '.')))
        except ValueError:
            self._lift_clear()
            return
        cur = self._sel_aabb()[0][2]
        movers = [o for o in self.sel if not o.locked]
        self._lift_entry = None
        try:
            e.destroy()
        except Exception:   # noqa
            pass
        self.canvas.focus_set()
        if abs(val - cur) > 1e-9 and movers:
            self.push_undo()
            for o in movers:
                o.pos[2] += val - cur
                o.touch()
            self._sync_panel()
            self.hint('Höhe über Plane: %.2f mm' % val)
        self._lift_show = True
        self.request_redraw()

    def _lift_multi_start(self, e):
        """Hoehenpfeil bei mehreren Objekten: alle (nicht gesperrten) werden gemeinsam angehoben."""
        objs = [q for q in self.sel if not q.locked]
        o = objs[0]
        mn, mx = self._sel_aabb()
        axy = ((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2)
        ro, rd = self.cam.ray(e.x, e.y)
        s = closest_on_line((axy[0], axy[1], 0.0), (0, 0, 1), ro, rd)
        st = dict(pos=tuple(o.pos), size=tuple(o.size), rot=tuple(o.rot))
        R = o.rot_mat()
        d = dict(mode='handle', name='lift', o=o, st=st, R=R, Rt=mat_T(R), pushed=False, x=e.x, y=e.y,
                 s0=s or 0.0, aabb0=(tuple(mn), tuple(mx)), axy=axy, multi=[(q, tuple(q.pos)) for q in objs])
        self._begin_interact()
        self.drag = d

    def _screen_overlap_np(self, o, x0, y0, x1, y1):
        """Wie _screen_overlap, alle Dreiecke auf einmal (numpy, Weltdreiecke ohne die Python-Liste): Ecke im Rahmen, Kante
        schneidet eine Rahmenkante, oder die Rahmenecke liegt im Dreieck. Dreiecke mit einer Ecke hinter der Kamera zaehlen nicht."""
        import numpy as np
        cam = self.cam
        A = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3)
        if not len(A):
            return False
        d = A - np.asarray(cam.eye, dtype=np.float64)
        vx, vy, vz = d @ np.asarray(cam.r, dtype=np.float64), d @ np.asarray(cam.u, dtype=np.float64), \
            d @ np.asarray(cam.f, dtype=np.float64)
        ok = (vz >= cam.near).all(axis=1)
        vx, vy, vz = vx[ok], vy[ok], vz[ok]
        if cam.ortho:
            s = np.full(vz.shape, cam.ok)
        else:
            s = cam.k / vz
        tx, ty = cam.w / 2 + vx * s, cam.h / 2 - vy * s
        m = ~((tx.max(1) < x0) | (tx.min(1) > x1) | (ty.max(1) < y0) | (ty.min(1) > y1))
        tx, ty = tx[m], ty[m]
        if not len(tx):
            return False
        if ((tx >= x0) & (tx <= x1) & (ty >= y0) & (ty <= y1)).any():
            return True
        cx = np.array([x0, x1, x1, x0])
        cy = np.array([y0, y0, y1, y1])
        dx, dy = np.roll(cx, -1), np.roll(cy, -1)
        for i in range(3):                  # Dreieckskante gegen die vier Rahmenkanten
            j = (i + 1) % 3
            ax, ay, bx, by = tx[:, i, None], ty[:, i, None], tx[:, j, None], ty[:, j, None]
            d1 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            d2 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
            d3 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
            d4 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
            if ((d1 * d2 <= 0) & (d3 * d4 <= 0)).any():
                return True
        e1 = (tx[:, 1] - tx[:, 0]) * (y0 - ty[:, 0]) - (ty[:, 1] - ty[:, 0]) * (x0 - tx[:, 0])
        e2 = (tx[:, 2] - tx[:, 1]) * (y0 - ty[:, 1]) - (ty[:, 2] - ty[:, 1]) * (x0 - tx[:, 1])
        e3 = (tx[:, 0] - tx[:, 2]) * (y0 - ty[:, 2]) - (ty[:, 0] - ty[:, 2]) * (x0 - tx[:, 2])
        return bool((((e1 >= 0) & (e2 >= 0) & (e3 >= 0)) | ((e1 <= 0) & (e2 <= 0) & (e3 <= 0))).any())

    def _screen_overlap(self, o, x0, y0, x1, y1):
        """True, wenn die (projizierte) Form des Objekts den Rahmen beruehrt."""
        mn, mx = o.aabb()
        xs, ys = [], []
        for sx in (mn[0], mx[0]):
            for sy in (mn[1], mx[1]):
                for sz in (mn[2], mx[2]):
                    p = self.cam.project((sx, sy, sz))
                    if p:
                        xs.append(p[0])
                        ys.append(p[1])
        if not xs or max(xs) < x0 or min(xs) > x1 or max(ys) < y0 or min(ys) > y1:
            return False
        if o.is_heavy():                    # seit 0.149.0: grosse Netze mit numpy (Groot-Projekt: 17 s, die Liste wurde gebaut)
            return self._screen_overlap_np(o, x0, y0, x1, y1)
        proj = self.cam.project
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))

        def seg_hit(ax, ay, bx, by):
            # Strecke gegen die vier Rahmenkanten
            for i in range(4):
                cx, cy = corners[i]
                dx, dy = corners[(i + 1) % 4]
                d1 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
                d2 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
                d3 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
                d4 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
                if d1 * d2 <= 0 and d3 * d4 <= 0:
                    return True
            return False

        for a_, b_, c_ in o.pick_tris(True):
            pa, pb, pc = proj(a_), proj(b_), proj(c_)
            if not (pa and pb and pc):
                continue
            tx = (pa[0], pb[0], pc[0])
            ty = (pa[1], pb[1], pc[1])
            if max(tx) < x0 or min(tx) > x1 or max(ty) < y0 or min(ty) > y1:
                continue
            for i in range(3):          # Dreieckspunkt im Rahmen
                if x0 <= tx[i] <= x1 and y0 <= ty[i] <= y1:
                    return True
            for i in range(3):          # Dreieckskante schneidet Rahmen
                j = (i + 1) % 3
                if seg_hit(tx[i], ty[i], tx[j], ty[j]):
                    return True
            # Rahmen komplett im Dreieck
            px, py = x0, y0
            d1 = (tx[1] - tx[0]) * (py - ty[0]) - (ty[1] - ty[0]) * (px - tx[0])
            d2 = (tx[2] - tx[1]) * (py - ty[1]) - (ty[2] - ty[1]) * (px - tx[1])
            d3 = (tx[0] - tx[2]) * (py - ty[2]) - (ty[0] - ty[2]) * (px - tx[2])
            if (d1 >= 0 and d2 >= 0 and d3 >= 0) or (d1 <= 0 and d2 <= 0 and d3 <= 0):
                return True
        return False

    # ================================================================= Undo
    def _snapshot(self):
        return ([o.clone() for o in self.objs], [o.id for o in self.sel])

    def push_undo(self):
        if getattr(self, '_no_undo', False):
            self._set_dirty(True)                             # auch ohne neuen Schritt geaendert (Autosichern kann dazwischen gelaufen sein)
            return                                            # Schieberegler: der ganze Zug ist EIN Rueckgaengig-Schritt
        if self._hist_win is not None:
            self._hist_close()                                # eine Aenderung beendet das Zurueckschauen (Entwurf steht wieder da)
        snap = self._snapshot()
        self._hist_record(snap[0])                            # Verlauf: Stand vor der Aenderung (mit Uhrzeit)
        self.undo_stack.append(snap)
        if len(self.undo_stack) > 60:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._set_dirty(True)
        self._mem_trim_later()

    def _restore(self, snap):
        objs, ids = snap
        self.objs = [o.clone() for o in objs]
        self.sel = [o for o in self.objs if o.id in ids]
        self._selection_changed()

    def cmd_undo(self):
        if self._hist_win is not None:
            self._hist_close()
        if self.selr:
            self._selr_exit()
        if not self.undo_stack:
            self.hint('Nichts zum Rückgängigmachen')
            return
        self.redo_stack.append(self._snapshot())
        self._restore(self.undo_stack.pop())
        self._set_dirty(True)
        self._mem_trim_later()

    def cmd_redo(self):
        if self._hist_win is not None:
            self._hist_close()
        if self.selr:
            self._selr_exit()
        if not self.redo_stack:
            return
        self.undo_stack.append(self._snapshot())
        self._restore(self.redo_stack.pop())
        self._set_dirty(True)
        self._mem_trim_later()

    # ================================================================= Speicher
    def _mem_trim_later(self, ms=2500):
        """Nach einer Aenderung, Rueckgaengig, einem Blick in den Verlauf oder einem neuen Projekt: sobald das Programm kurz ruht,
        die Zwischenspeicher der Netze freigeben, die nicht mehr gezeigt werden (seit 0.130.2, siehe _mem_trim)."""
        j = getattr(self, '_trim_job', None)
        if j is not None:
            try:
                self.after_cancel(j)
            except Exception:   # noqa
                pass
        try:
            self._trim_job = self.after(ms, self._mem_trim)
        except Exception:   # noqa - Fenster schon zu
            self._trim_job = None

    def _mem_trim(self):
        """Grafik- und Netz-Zwischenspeicher alter Netze freigeben (alte Fassungen in Verlauf und Rueckgaengig, geloeschte Objekte).
        Bis 0.130.1 hielten sie jedes einmal gezeigte Netz fest, bis 400 bis 3000 andere kamen - gemessen je neuem Netz mit
        300 000 Dreiecken rund 100 MB, die auch beim Leeren des Verlaufs nicht frei wurden. Behalten wird, was gezeigt wird (der
        Entwurf, beim Blick in den Verlauf auch der Entwurf dahinter) und die Netze der letzten beiden Rueckgaengig-Schritte."""
        from . import npmesh, scene as sc
        self._trim_job = self._schatten = None
        keep, leise, zeigt = set(), [], {id(o._cache) for o in self.objs}

        def add(o, shown):
            keep.add(id(o.base))
            if not shown:
                leise.append(o)
            if shown and not o.hidden:
                try:
                    keep.add(id(o.base_polys()))                 # so zeichnet die Ansicht es (verformt, ausgehoehlt ...)
                except Exception:   # noqa
                    pass
            for c in list(o.children or ()) + list(o.merge_members or ()):
                add(c, False)

        for o in self.objs:
            add(o, True)
        live = getattr(self, '_hist_live', None)
        if live is not None:
            for o in live[0]:
                add(o, True)
        for snap in self.undo_stack[-2:] + self.redo_stack[-1:]:
            for o in snap[0]:
                add(o, False)
        for objs in [s[0] for s in reversed(self.undo_stack[:-2] + self.redo_stack[:-1])] + [e.get('objs') or () for e in reversed(getattr(self, 'hist', None) or ())]:
            for o in objs:
                leise += [o, *(o.children or ()), *(o.merge_members or ())]
        sc.merker_grenze(leise, keep)
        for o in leise:                                          # (Kopien desselben Standes teilen sich den Speicher mit dem gezeigten Teil)
            if id(o._cache) not in zeigt:
                for k in sc.SCHWER:
                    o._cache.pop(k, None)
        g = getattr(self, 'gpu', None)
        if g is not None and hasattr(g, 'trim'):
            keep = g.trim(keep, teile=sum(not o.hidden for o in self.objs))
        npmesh.trim(keep)

    def _set_dirty(self, v):
        self.dirty = v
        if v:
            self._dirty_n += 1                                # hat sich waehrend des Speicherns nebenher etwas geaendert?
        else:
            self._saved_sig = self._state_sig()               # was jetzt in der Datei steht (Netz in startmenu._auto_flush)
        self._update_title()

    def _update_title(self):
        name = os.path.basename(self.path) if self.path else T('Unbenannt')
        self.title('%s%s – HoneyCAD v%s' % ('*' if self.dirty else '', name, VERSION))
        if getattr(self, '_chip', None) is not None:
            self._chip_refresh()

    # ================================================================= Auswahl / Panel
    def _selection_changed(self):
        if getattr(self, 'dock', None) is not None and not self.sel:
            self._dock_off()                              # nichts mehr gewaehlt: Andocken aus
        if getattr(self, 'dupl', None) is not None:
            self._dupl_sel_changed()
        d_ = getattr(self, '_surf_draft', None)
        if d_ and (len(self.sel) != 1 or self.sel[0].id != d_[0]):
            self._surf_draft = None                       # nicht angewendete Einstellungen gelten nur fuer das gewaehlte Objekt
            self._surf_layer = 0
        if getattr(self, '_surf_mode', None):             # Flaechen anklicken / Bereich zeichnen gilt nur fuer das gewaehlte Objekt
            self._surf_mode = None
            try:
                self.canvas.configure(cursor='arrow')
            except Exception:   # noqa
                pass
        md_ = getattr(self, '_move_dim', None)
        if md_ and (len(self.sel) != 1 or self.sel[0].id != md_['id']):
            self._move_dim = None                         # Mass der Verschiebe-Pfeile gilt nur fuer das gerade verschobene Objekt
        ids_ = tuple(sorted(o.id for o in self.sel))
        if ids_ != getattr(self, '_sb_sel_ids', None):
            self._sb_sel_ids = ids_
            self.fil_steps_pref = 4                       # neue Auswahl: Feinheit der Rundung wieder Grob (seit 0.120.0, Nutzer)
            self._hov_handle = self._pin_handle = None    # Masspfeile gehoeren zur bisherigen Auswahl
            self._dim_near = [None, None]
            self._dim_zedge = None
        rep_ = getattr(self, 'rep', None)
        if rep_ and set(ids_) != {n for _st, n in rep_}:
            # Strg+D wiederholt die letzte Bewegung nur, solange das Duplikat gewaehlt bleibt (Nutzer 2026-11-19: nach dem
            # Abwaehlen "ist der vorherige move noch gespeichert, was er nach dem deselekten nicht mehr sein sollte")
            self.rep = None
        if self.mirror is not None:
            self.mirror['hover'] = None
            self._set_ghosts([])
        if self.selr:
            self._selr_alive()
        if self.bend:
            self._bend_alive()
        if self.tbend is not None or self.tfit is not None:
            self._text_alive()
        if self._lift_show or self._lift_entry:
            self._lift_clear()
        # 0.163.0: das Feld nicht Stueck fuer Stueck malen (Nutzer: „die eigenschaften sich komplett langsam aufbauen als ob das ganze
        # ausgebremst wird“ - i7-6700K, 4K): Malen der linken Spalte aussetzen, umbauen (Werte, Abschnitte, Milchglas), dann EIN Durchgang
        frozen = self._paint_freeze(self.left)
        try:
            self._sync_panel()
            if frozen:
                self.update_idletasks()                   # Groessen und Milchglas (after_idle) noch im Verborgenen
        finally:
            if frozen:
                self._paint_thaw(self.left)
        self.request_redraw()

    def _paint_freeze(self, w):
        """Malen eines Fensterteils (mit allen Kindern) aussetzen (WM_SETREDRAW) -> True, wenn es geklappt hat"""
        if os.name != 'nt' or not w.winfo_ismapped():
            return False
        try:
            import ctypes
            ctypes.windll.user32.SendMessageW(ctypes.c_void_p(int(w.winfo_id())), 0x000B, 0, 0)
            return True
        except Exception:   # noqa
            return False

    def _paint_thaw(self, w):
        """Malen wieder an und alles in einem Durchgang neu malen"""
        try:
            import ctypes
            hw = ctypes.c_void_p(int(w.winfo_id()))
            u = ctypes.windll.user32
            u.SendMessageW(hw, 0x000B, 1, 0)
            u.RedrawWindow(hw, None, None, 0x0001 | 0x0080 | 0x0100 | 0x0400)   # INVALIDATE | ALLCHILDREN | UPDATENOW | FRAME
            self.update_idletasks()
        except Exception:   # noqa
            pass

    def _setvar(self, key, val):
        e = self.ent.get(key)
        if e is not None and self.focus_get() is e:
            return
        self.var[key].set(val if isinstance(val, str) else fmt(val))

    def _sync_panel(self):
        sel = self.sel
        if not sel:
            self.prop_outer.pack_forget()
            self.help_frame.pack(fill='both', expand=True)
            self._sync_parts(None)
            return
        self.help_frame.pack_forget()
        self.prop_outer.pack(fill='both', expand=True)
        single = len(sel) == 1
        mn, mx = self._sel_aabb()
        edge = self.pos_ref == 'edge'
        self._setvar('x', mn[0] if edge else (mn[0] + mx[0]) / 2)
        self._setvar('y', mn[1] if edge else (mn[1] + mx[1]) / 2)
        self._setvar('z', mn[2])
        o = sel[0]
        self._tol_show()
        for k in ('w', 'd', 'h', 'pct', 'rx', 'ry', 'rz'):
            self.ent[k].configure(state='normal' if single else 'disabled')
        if single:
            from . import offset as _of
            for k, v in zip(('w', 'd', 'h'), _of.actual_size(o)):   # mit Toleranz (Merkmal offs): wirkliche Groesse
                self._setvar(k, v)
            self._setvar('pct', fmt(round(self._pct_now(o), 2)))
            for k, v in zip(('rx', 'ry', 'rz'), o.rot):
                self._setvar(k, v)
            rs_ = sc.round_state(o)
            self._setvar('fillet', rs_[0] if rs_ else 0.0)
            self._setvar('fsteps', str(rs_[1] if (rs_ and rs_[1] > 0) else self.fil_steps_pref))     # (Schritte 0 = Fase)
            self._sync_fil_scales(o)
        else:
            self.var['fillet'].set('')
            self._setvar('fsteps', str(self.fil_steps_pref))
            for k in ('w', 'd', 'h', 'pct', 'rx', 'ry', 'rz'):
                self.var[k].set('')
        self.ent['name'].configure(state='normal' if single else 'disabled')
        self._setvar('name', T(o.name if single else '%d Objekte' % len(sel)))    # Feld wie Liste und Fenster: in der Sprache der Oberfläche
        modes = {s.hole for s in sel}
        self.mode_var.set('hole' if modes == {True} else 'solid')
        kind = o.kind if single else None
        if single and kind == 'group' and isinstance(o.params.get('sign'), str):
            kind = 'sign'                                    # Text-Schild: eigener Knopf bei den Eigenschaften
        if single and kind == 'mesh' and isinstance(o.params.get('chain'), str):
            kind = 'chain'                                   # Kettengeflecht: ebenso
        if single and kind in ('mesh', 'group') and isinstance(o.params.get('mech'), str):
            kind = 'mech'                                    # Mechanik-Generator: ebenso
        want_fil = kind not in ('screw', 'image')       # Schrauben: keine Rundung, Platz fuer die Schrauben-Felder; Bild-Ebenen
        self.sec['round'].show(want_fil)
        from . import surface as _sf
        self.sec['surf'].show(single and kind != 'image')       # Bild-Ebene: keine Oberflaeche
        if single:
            sv = self._surf_cur(o)
            pend = self._surf_pending()
            nl = len(sv.get('layers', ())) if sv else 0
            if self._surf_layer > nl:
                self._surf_layer = nl
            li = self._surf_layer
            # Werte der bearbeiteten Ebene (0 = erste Ebene, sonst eine weitere)
            lv = None
            if sv:
                lv = (sv['pattern'], sv['spacing'], sv['depth'], sv['dir']) if li == 0 else tuple(sv['layers'][li - 1])
            # Ebenen-Knoepfe
            for w_ in self.surf_chips.winfo_children():
                w_.destroy()
            if sv:
                names = [sv['pattern']] + [x[0] for x in sv.get('layers', ())]
                for k_, pn in enumerate(names):
                    cb_ = Btn(self.surf_chips, '%d %s' % (k_ + 1, _sf.PATTERNS[pn][0]), lambda v=k_: self._surf_layer_pick(v),
                              'Ebene %d bearbeiten' % (k_ + 1), self, padx=6, pady=2)
                    cb_.pack(side='left', padx=(0, 3))
                    cb_.set_active(k_ == li)
                if len(names) <= _sf.MAX_LAYERS:
                    Btn(self.surf_chips, '+ Ebene', self._surf_layer_add, 'Ein weiteres Muster dar\u00fcberlegen', self, padx=6, pady=2).pack(side='left', padx=(0, 3))
                if li > 0:
                    Btn(self.surf_chips, '\u2212', lambda: self._surf_set(pattern=None), 'Diese Ebene entfernen', self, padx=6, pady=2).pack(side='left')
            self.surf_pat_cb.current((_sf.ORDER.index(lv[0]) + 1) if lv else 0)
            self._surf_btn_show(lv[0] if lv else None)
            has_area = bool(sv and sv.get('area'))
            self.surf_area_btn.configure(text='\u270e  Bereich neu zeichnen' if has_area else '\u270e  Bereich zeichnen')
            if has_area and not self.surf_area_del.winfo_manager():
                self.surf_area_del.pack(fill='x', pady=(0, 3), after=self.surf_area_btn)
                self.surf_amode.pack(fill='x', pady=(0, 3), after=self.surf_area_del)
            elif not has_area and self.surf_area_del.winfo_manager():
                self.surf_area_del.pack_forget()
                self.surf_amode.pack_forget()
            for v_, b_ in self.surf_amode_btns.items():
                b_.set_active(has_area and sv.get('area_mode', 'only') == v_)
            self.surf_pick_btn.set_active(self._surf_mode == 'pick')
            self.surf_area_btn.set_active(self._surf_mode == 'area')
            for k in ('s_sp', 's_dp'):
                self.ent[k].configure(state='normal' if sv else 'disabled')
            self._setvar('s_sp', fmt(round(lv[1], 3)) if lv else '')
            self._setvar('s_dp', fmt(round(lv[2], 3)) if lv else '')
            for v_, b_ in self.surf_dir_btns.items():
                b_.set_active(bool(lv) and lv[3] == v_)
            for v_, b_ in self.surf_axis_btns.items():
                b_.set_active(bool(sv) and sv['axis'] == v_)
            self.surf_proj_cb.current([k for k, _t in _sf.PROJS].index(sv['proj']) if sv else 0)
            self.surf_faces_cb.current([k for k, _t in _sf.FACES].index(sv['faces']) if sv else 0)
            self.surf_detail_cb.current([k for k, _t, _f in _sf.DETAILS].index(sv.get('detail', 'medium')) if sv else 1)
            for cb_ in (self.surf_proj_cb, self.surf_faces_cb, self.surf_detail_cb):
                cb_.configure(state='readonly' if sv else 'disabled')
            self.surf_apply_btn.set_active(pend)
            # zweizeilig (seit 0.108.0): in einer Zeile passte der Zusatz nicht in das Feld und wurde abgeschnitten
            self.surf_apply_btn.configure(text=T('\u224b  Oberfl\u00e4che aufbringen') + (('\n' + T('(noch nicht angewendet)')) if pend else ''),
                                          justify='center')
            if not sv:
                self.surf_info.configure(text='')
            elif pend or not self._surf_mode:
                extra = ['eingestellt, noch nicht angewendet'] if pend else []
                if sv.get('faces') == 'pick':
                    extra.append('%d Fl\u00e4che%s gew\u00e4hlt' % (len(sv.get('pick', ())), '' if len(sv.get('pick', ())) == 1 else 'n'))
                if has_area:
                    extra.append('gezeichneter Bereich (%d Punkte)' % len(sv['area']))
                if extra:
                    self.surf_info.configure(text=', '.join(extra))
        from . import formdeform as _fd
        can_form = single and _fd.supports(o)
        self.sec['taper'].show(can_form)
        self.sec['twist'].show(can_form)
        if can_form:
            bs = self._form_base(o)
            tp = _fd.taper_of(o.params) or (1.0, 1.0, 1.0, 1.0)
            for k, v in zip(('t_xt', 't_yt', 't_xb', 't_yb'), (tp[0] * bs[0], tp[1] * bs[1], tp[2] * bs[0], tp[3] * bs[1])):
                self._setvar(k, fmt(round(v, 3)))
            sh = _fd.shear_of(o.params) or (0.0, 0.0)
            self._setvar('f_tw', fmt(round(_fd.twist_of(o.params), 3)))
            self._setvar('f_sx', fmt(round(sh[0], 3)))
            self._setvar('f_sy', fmt(round(sh[1], 3)))
            for k_, i_ in (('t_xt', 0), ('t_yt', 1), ('t_xb', 0), ('t_yb', 1)):
                self.scales[k_].configure(to=max(10.0, 2.5 * bs[i_]))
        self._along_sync(o if single else None, can_form)
        # Schieberegler auf die Werte der Felder stellen (ohne eine Aenderung auszuloesen)
        self._slide_sync = True
        try:
            for k_, sc_ in self.scales.items():
                try:
                    sc_.set(float(self.var[k_].get().replace(',', '.')))
                    sc_.state(['!disabled'])
                except (ValueError, KeyError):
                    sc_.state(['disabled'])
        finally:
            self._slide_sync = False
        if kind != self._param_kind:
            self._param_kind = kind
            for w in self.param_frame.winfo_children():
                w.destroy()
            self.param_frame.configure(height=1)           # leerer Rahmen behaelt sonst die alte Hoehe (Platz bleibt frei)
            for key in [k for k in self.var if k.startswith('p_')]:
                self.var.pop(key)
                self.ent.pop(key)
            if kind == 'sign':
                self._label(self.param_frame, 'Text-Schild').pack(fill='x')
                srow = tk.Frame(self.param_frame, bg=PANEL)
                srow.pack(fill='x', pady=(4, 0))
                self.b_sign = Btn(srow, 'Text-Schild bearbeiten …', self.cmd_sign,
                                  'Text, Schrift, Buchstabengröße, Schichten, Kante und Schlüsselring des Schilds ändern', self, padx=7)
                self.b_sign.pack(side='left')
            if kind == 'chain':
                self._label(self.param_frame, 'Kettengeflecht').pack(fill='x')
                srow = tk.Frame(self.param_frame, bg=PANEL)
                srow.pack(fill='x', pady=(4, 0))
                self.b_chain = Btn(srow, 'Kettengeflecht bearbeiten …', self.cmd_chain,
                                   'Art, Form, Anzahl und Größe der Glieder, Toleranz und Verbinder des Geflechts ändern', self, padx=7)
                self.b_chain.pack(side='left')
            if kind == 'mech':
                self._label(self.param_frame, 'Generator').pack(fill='x')
                srow = tk.Frame(self.param_frame, bg=PANEL)
                srow.pack(fill='x', pady=(4, 0))
                self.b_mech = Btn(srow, 'Generator bearbeiten …', self.cmd_mech,
                                  'Maße, Zähnezahlen, Toleranz und Gegenstück dieses Teils ändern', self, padx=7)
                self.b_mech.pack(side='left')
            if kind in PARAM_SPECS:
                self._label(self.param_frame, 'Form-Parameter').pack(fill='x')
                for pk, label, lo, hi, isint in PARAM_SPECS[kind]:
                    row = tk.Frame(self.param_frame, bg=PANEL)
                    row.pack(fill='x', pady=(0, 4))
                    if lo == 'str' and pk == 'font':
                        self._label(row, label).pack(fill='x')
                        self._font_combo(row, 'p_' + pk).pack(fill='x')
                    elif lo == 'str':
                        self._label(row, label).pack(fill='x')
                        e = self._entry(row, 'p_' + pk, 20)
                        e.configure(justify='left')
                        e.pack(fill='x')
                    else:
                        tk.Label(row, text=label, bg=PANEL, fg=MUTED, font=FONT).pack(side='left')
                        self._entry(row, 'p_' + pk, 6).pack(side='right')
                if kind in sc.BENDABLE:
                    brow = tk.Frame(self.param_frame, bg=PANEL)
                    brow.pack(fill='x', pady=(4, 0))
                    self.b_bend = Btn(brow, 'Biegen (B)', self.cmd_bend_toggle,
                                      'Röhre biegen: Anker an einer 1-mm-Schicht wählen, dann einen schwarzen Pfeil ziehen (Taste B)',
                                      self, padx=7)
                    self.b_bend.pack(side='left', padx=(0, 3))
                    self.b_twist = Btn(brow, 'Verdrehen (T)', self.cmd_twist_toggle,
                                       'Röhre verdrehen: Anker wählen, dann den Dreh-Pfeil um die Röhre ziehen (Taste T). '
                                       'Mit wenigen Seiten entstehen Spiralformen', self, padx=7)
                    self.b_twist.pack(side='left', padx=(0, 3))
                    brow2 = tk.Frame(self.param_frame, bg=PANEL)
                    brow2.pack(fill='x', pady=(4, 0))
                    Btn(brow2, 'Biegen/Verdrehen löschen', self.cmd_bend_clear,
                        'Alle Biegungen und Verdrehungen entfernen (gerade Röhre)', self, padx=7).pack(side='left', padx=(0, 6))
                    self.twist_end_var = tk.BooleanVar(value=False)
                    brow3 = tk.Frame(self.param_frame, bg=PANEL)
                    brow3.pack(fill='x', pady=(4, 0))
                    tk.Checkbutton(brow3, text=T('Ende mitdrehen'), variable=self.twist_end_var, command=self._toggle_twist_end,
                                   bg=PANEL, fg=FG, selectcolor=PANEL2, activebackground=PANEL, activeforeground=FG,
                                   font=FONT).pack(side='left')
                if kind == 'text':
                    brow = tk.Frame(self.param_frame, bg=PANEL)
                    brow.pack(fill='x', pady=(4, 0))
                    self.b_tbend = Btn(brow, 'Biegen (B)', self.cmd_textbend_toggle,
                                       'Text biegen: drei Pfeile an der Textmitte ziehen (um X, Y oder Z) - Taste B', self, padx=7)
                    self.b_tbend.pack(side='left', padx=(0, 3))
                    Btn(brow, 'Biegung löschen', self.cmd_textbend_clear, 'Alle Biegungen des Textes entfernen (gerader Text)', self,
                        padx=7).pack(side='left')
                    brow2 = tk.Frame(self.param_frame, bg=PANEL)
                    brow2.pack(fill='x', pady=(4, 0))
                    self.b_tfit = Btn(brow2, 'Auto Anpassung', self.cmd_textfit_toggle,
                                      'Text an die Oberfläche eines Objekts schmiegen: den runden Griff in der Textmitte über das Objekt ziehen',
                                      self, padx=7)
                    self.b_tfit.pack(side='left', padx=(0, 3))
                    Btn(brow2, 'Anpassung lösen', self.cmd_textfit_release, 'Angepassten Text wieder zu einem normalen Text machen',
                        self, padx=7).pack(side='left')
        if single and kind in sc.BENDABLE and getattr(self, 'twist_end_var', None) is not None:
            try:
                self.twist_end_var.set(bool(o.params.get('twist_end')))
            except Exception:   # noqa
                pass
        if single and kind in PARAM_SPECS:
            for pk, *_ in PARAM_SPECS[kind]:
                if pk == 'inner_mm':      # tatsaechliches Innenmass in mm (Anteil x Aussen-Durchmesser X)
                    dx = sc.tube_dims(o)[0] if o.kind == 'tube' else o.size[0]
                    self._setvar('p_inner_mm', fmt(round(o.params.get('inner', 0.5 if o.kind == 'torus' else 0.6) * dx, 3)))
                    continue
                if pk == 'wall_mm':       # Wanddicke in mm (0 = massiv), gemessen an der kleineren Achse
                    k = o.params.get('inner', 0.0)
                    dd = sc.tube_dims(o)
                    self._setvar('p_wall_mm', fmt(round((1 - k) * min(dd[0], dd[1]) / 2, 3)) if k > 0 else '0')
                    continue
                if pk == 'top_mm':        # tatsaechlicher Durchmesser oben in mm
                    self._setvar('p_top_mm', fmt(round(o.params.get('top', 0.0) * o.size[0], 3)))
                    continue
                if pk in ('tb_x', 'tb_y', 'tb_z'):          # Biegewinkel des Textes
                    self._setvar('p_' + pk, fmt(round((o.params.get('tbend') or (0.0, 0.0, 0.0))['xyz'.index(pk[-1])], 3)))
                    continue
                dv = o.params.get(pk, DEFAULT_PARAMS.get(o.kind, {}).get(pk, 0))
                self._setvar('p_' + pk, str(dv) if isinstance(dv, str) else dv)
        info = ''
        if single and o.kind == 'group':
            info = 'Gruppe aus %d Teilen' % len(o.children)
        elif single and sc.can_split(o):
            info = 'Zusammengef\u00fcgt (Teile in der Liste unten)'
        self.sel_info.configure(text=info)
        if single and o.kind == 'mesh' and not sc.can_split(o) and not o.locked:
            self.sep_row.pack(fill='x', pady=(6, 0), after=self._bf)
        else:
            self.sep_row.pack_forget()
        self._bend_btn()
        self._text_btn()
        self._sync_parts(o if single else None)
        self._prop_refresh()

    def _sync_parts(self, o):
        if o is None or not sc.can_split(o):
            self.parts_frame.pack_forget()
            if self._parts_key is not None:
                self._parts_clear()
            self._parts_key = None
            return
        key = (o.id, o.version)
        if key != self._parts_key:
            self._parts_key = key
            self._parts_clear()
            self._parts_fill('', sc.split_parts(o) or [])
        self.parts_frame.pack(fill='x', pady=(10, 0))

    # ---- Teile-Baum
    def _parts_clear(self):
        tv = self.parts_tv
        tv.selection_remove(*tv.selection())
        tv.delete(*tv.get_children(''))
        self._part_obj = {}
        self._set_ghosts([])

    def _parts_fill(self, parent, parts):
        tv = self.parts_tv
        for i, p in enumerate(parts):
            iid = (parent + '.' if parent else 'p') + str(i)
            split = sc.can_split(p)
            tv.insert(parent, 'end', iid=iid, text='%d  %s%s%s' % (
                i + 1, T(p.name), T('  [Loch]') if p.hole else '', T('  (zusammengefügt)') if split else ''))
            self._part_obj[iid] = p
            if split:
                tv.insert(iid, 'end', iid=iid + '#', text='...')      # Platzhalter: Inhalt wird beim Aufklappen geladen

    def _parts_open(self, _=None):
        tv = self.parts_tv
        iid = tv.focus()
        if not iid or (iid + '#') not in tv.get_children(iid):
            return
        tv.delete(iid + '#')
        try:
            parts = sc.split_parts(self._part_obj[iid]) or []
        except Exception:   # noqa
            parts = []
        self._parts_fill(iid, parts)

    def _parts_select(self, _=None):
        """Gewaehlte Teile gelblich-durchsichtig im Modell zeigen."""
        gh = []
        for iid in self.parts_tv.selection():
            p = self._part_obj.get(iid)
            if p is None:
                continue
            g = p.clone(new_id=False)
            g.id = -10 - len(gh)
            g.hole, g.ghost, g.hidden, g.locked = True, True, False, False
            g.touch()
            gh.append(g)
        self._set_ghosts(gh)

    def _set_ghosts(self, gh):
        if gh or self.hl_ghosts:
            self.hl_ghosts = gh
            self.request_redraw()

    def _pct_now(self, o):
        """Aktuelle Skalierung in % - relativ zur Groesse, die das Objekt bei der Auswahl hatte (= 100)."""
        if self._pct_ids != (o.id,) or self._pct_ref is None:
            self._pct_ids = (o.id,)
            self._pct_ref = [max(1e-6, float(v)) for v in o.size]
        i = max(range(3), key=lambda k: self._pct_ref[k])
        return 100.0 * o.size[i] / self._pct_ref[i]

    def _apply_pct(self, o, pct):
        """Alle drei Masse auf pct % der Groesse bei der Auswahl setzen (Mitte in X/Y und Grundflaeche bleiben)."""
        self._pct_now(o)                                  # Bezug sicherstellen
        if pct <= 0:
            self._sync_panel()
            return
        f = pct / 100.0
        new = [max(0.1, r * f) for r in self._pct_ref]
        if all(abs(new[i] - o.size[i]) < 1e-9 for i in range(3)):
            return
        self.push_undo()
        if abs(o.rot[0]) < 1e-9 and abs(o.rot[1]) < 1e-9:
            o.pos[2] += (new[2] - o.size[2]) / 2          # Grundflaeche bleibt auf der Platte
        o.size = new
        o.touch()
        if not self._tol_prepare([o]):
            return
        self._sync_panel()
        from . import offset as _of
        a_ = _of.actual_size(o)
        self.hint('Skalierung %s %%: %s x %s x %s mm' % (fmt(round(pct, 2)), fmt(a_[0]), fmt(a_[1]), fmt(a_[2])))
        self.request_redraw()

    def _nudge_field(self, key, direction):
        if busy.active():
            return 'break'
        try:
            v = float(self.var[key].get().replace(',', '.'))
        except ValueError:
            return 'break'
        step = self.snap or 1.0
        if key in ('rx', 'ry', 'rz', 'f_tw'):
            step = 15.0
        if key == 's_sp':
            step = 0.5
        if key == 's_dp':
            step = 0.1
        if key == 'fillet':
            step = 0.5
        if key == 'fsteps':
            step = 8
        if key == 'pct':
            step = 5.0
        if key.startswith('p_'):
            step = 1 if key in ('p_sides', 'p_detail', 'p_teeth', 'p_turns', 'p_points', 'p_inner_mm', 'p_top_mm', 'p_wall_mm') else 0.05
        self.var[key].set(fmt(v + direction * step))
        self._commit_field(key)
        return 'break'

    def _panel_danach(self, erneut=False):
        """Felder auffrischen, sobald die laufende Rechnung fertig ist (after_idle kaeme mitten in ihr dran und rechnete die Toleranz noch einmal)"""
        if erneut or not getattr(self, '_panel_offen', False):
            self._panel_offen = busy.active()
            if self._panel_offen:
                self.after(50, self._panel_danach, True)
            else:
                self._sync_panel()

    def _commit_field(self, key):
        if busy.active():                         # mitten in einer Rechnung bleibt alles, wie es ist: danach zeigt das Feld wieder den echten Wert
            self._panel_danach()
            return
        if not self.sel or key not in self.var:
            return
        sel = self.sel
        single = len(sel) == 1
        txt = self.var[key].get().strip()
        if key != 'name' and any(o.locked for o in sel):
            self._sync_panel()
            return
        if key == 'name':
            if single and txt and txt not in (sel[0].name, T(sel[0].name)):    # nur angesehen (übersetzter Name) ist nicht umbenannt
                self.push_undo()
                sel[0].name = txt
            return
        if key.startswith('p_') and single:
            spec = next((q for q in PARAM_SPECS.get(sel[0].kind, []) if 'p_' + q[0] == key), None)
            if spec and spec[2] == 'str':
                o = sel[0]
                if txt and txt != str(o.params.get(spec[0], '')):
                    self.push_undo()
                    old_aspect = None
                    o.params[spec[0]] = txt
                    if o.kind == 'text':
                        old = o.base_polys()
                        sc.text_fit_width(o)
                        if o.wrap is not None:
                            self._textfit_refit(o)
                        self._gpu_forget(old) if (o.wrap is not None or o.params.get('tbend')) else None
                    o.touch()
                    self._sync_panel()
                    self.request_redraw()
                return
        try:
            val = float(txt.replace(',', '.'))
        except ValueError:
            self._sync_panel()
            return
        if key == 'fsteps':
            st = int(max(1, min(self.FIL_STEPS_MAX, round(val))))
            self.var['fsteps'].set(str(st))
            self.fil_steps_pref = st                      # gilt fuer diese Auswahl (seit 0.120.0 nicht mehr gespeichert: Start = Grob)
            rounded = [o for o in sel if sc.round_state(o) and sc.round_state(o)[1] > 0]         # (eine Fase hat keine Feinheit)
            if rounded and st != sc.round_state(rounded[0])[1]:
                self.cmd_fillet(sc.round_state(rounded[0])[0], steps=st)
            else:
                self._sync_panel()
            return
        if key == 'fillet':
            if val < 0:
                self.hint('Negative Werte werden ignoriert')
                self._sync_panel()
                return
            if val > 5.0:
                val = 5.0
                self.hint('Maximaler Rundungsradius: 5 mm')
            elif 0 < val < 0.1:
                val = 0.1
                self.hint('Kleinster Rundungsradius: 0.1 mm')
            self.var['fillet'].set(fmt(val))
            if single and abs(val - (sc.round_state(sel[0]) or (0.0, 0))[0]) < 1e-9:
                return
            self.cmd_fillet(val, kind=self.fil_kind)
            return
        if key == 'pct':
            if single:
                self._apply_pct(sel[0], val)
            return
        mn, mx = self._sel_aabb()
        if key in ('x', 'y', 'z'):
            i = 'xyz'.index(key)
            cur = mn[2] if i == 2 else (mn[i] if self.pos_ref == 'edge' else (mn[i] + mx[i]) / 2)
            if abs(val - cur) < 1e-7:
                return
            self.push_undo()
            for o in sel:
                o.pos[i] += val - cur
                o.touch()
        elif not single:
            return
        elif key in ('w', 'd', 'h'):
            from . import offset as _of
            o = sel[0]
            i = 'wdh'.index(key)
            d2 = 2.0 * _of.vec(o)[i]                      # Toleranz: das Feld zeigt die wirkliche Groesse (size + 2 d)
            if txt.replace(',', '.') == fmt(_of.actual_size(o)[i]).replace(',', '.'):
                return                                    # nur der angezeigte (gerundete) Wert - nichts geaendert
            val = max(0.1, max(0.1, val) - d2)
            if abs(val - o.size[i]) < 1e-7:
                self._sync_panel()
                return
            self.push_undo()
            if i == 2 and abs(o.rot[0]) < 1e-9 and abs(o.rot[1]) < 1e-9:
                o.pos[2] += (val - o.size[2]) / 2
            o.size[i] = val
            o.touch()
            self._tol_prepare([o])                    # grosses Netz mit Toleranz: mit Fortschritt rechnen
        elif key in ('rx', 'ry', 'rz'):
            o = sel[0]
            i = ('rx', 'ry', 'rz').index(key)
            val = (val + 180.0) % 360.0 - 180.0
            if abs(val - o.rot[i]) < 1e-7:
                return
            self.push_undo()
            o.rot[i] = val
            o.touch()
        elif key in ('s_sp', 's_dp'):
            from . import surface as _sf
            if not self._surf_cur(sel[0]):
                self._sync_panel()
                return
            self._surf_set(**{('spacing' if key == 's_sp' else 'depth'): val})
            return
        elif key in ('sl_end', 'sl_ang', 'sl_cur', 'sl_sd', 'sl_sc', 'na_end', 'na_st', 'na_cur'):
            self._along_commit(key, val)
            return
        elif key in ('t_xt', 't_yt', 't_xb', 't_yb', 'f_tw', 'f_sx', 'f_sy'):
            from . import formdeform as _fd
            o = sel[0]
            if not _fd.supports(o):
                self._sync_panel()
                return
            bs = self._form_base(o)
            tp = list(_fd.taper_of(o.params) or (1.0, 1.0, 1.0, 1.0))
            sh = list(_fd.shear_of(o.params) or (0.0, 0.0))
            tw = _fd.twist_of(o.params)
            before = (tuple(tp), tuple(sh), tw)
            if key[0] == 't':
                i = ('t_xt', 't_yt', 't_xb', 't_yb').index(key)
                tp[i] = max(0.05, val) / max(bs[i % 2], 1e-9)
            elif key == 'f_tw':
                tw = val
            else:
                sh[0 if key == 'f_sx' else 1] = val
            tw = max(-_fd.TWIST_MAX, min(_fd.TWIST_MAX, tw))
            if all(abs(x - y) < 1e-9 for x, y in zip(tuple(tp) + tuple(sh) + (tw,), before[0] + before[1] + (before[2],))):
                self._sync_panel()
                return
            self.push_undo()
            self._form_apply(o, taper=tp, twist=tw, shear=sh)
        elif key.startswith('p_'):
            o = sel[0]
            pk = key[2:]
            spec = next((s for s in PARAM_SPECS.get(o.kind, []) if s[0] == pk), None)
            if not spec:
                return
            if pk in ('tb_x', 'tb_y', 'tb_z'):          # Text: Biegewinkel eintippen
                if o.wrap is not None:
                    self.nein('Der Text ist an ein Objekt angepasst - erst "Anpassung lösen", dann biegen')
                    self._sync_panel()
                    return
                tb = list(o.params.get('tbend') or (0.0, 0.0, 0.0))
                j = 'xyz'.index(pk[-1])
                val = max(-360.0, min(360.0, val))
                if abs(tb[j] - val) > 1e-9:
                    self.push_undo()
                    tb[j] = val
                    old = o.base_polys()
                    sc.text_set_bend(o, tb)
                    self._gpu_forget(old)
                self._sync_panel()
                self.request_redraw()
                return
            if pk == 'inner_mm':      # festes Mass: 1 mm = 1 mm, unabhaengig von der Objektgroesse
                dx0 = sc.tube_dims(o)[0] if o.kind in sc.BENDABLE else o.size[0]
                pk, val = 'inner', max(0.001, min(0.95, val / max(dx0, 1e-6)))
                spec = (pk, '', 0.001, 0.95, False)
            if pk == 'wall_mm':       # feste Wanddicke: 3 mm = 3 mm, 0 = massiv
                dd = sc.tube_dims(o)
                k = 1 - 2 * val / max(min(dd[0], dd[1]), 1e-6) if val > 0 else 0.0
                pk, val = 'inner', (0.0 if k < 0.001 else min(0.95, k))
                spec = (pk, '', 0.0, 0.95, False)
            if pk == 'top_mm':        # fester Durchmesser oben in mm (Basis bleibt unveraendert)
                pk, val = 'top', max(0.0, min(0.95, val / max(o.size[0], 1e-6)))
                spec = (pk, '', 0.0, 0.95, False)
            val = max(spec[2], min(spec[3], val))
            val = int(round(val)) if spec[4] else val
            if o.params.get(pk) == val:
                return
            self.push_undo()
            if o.kind in sc.BENDABLE and (o.params.get('bends') or o.params.get('twists')):      # gebogene Form: Grundflaeche bleibt, Huelle wird neu berechnet
                base = sc.tube_snapshot(o)
                o.params[pk] = val
                sc.tube_rebase(o, base)
            else:
                o.params[pk] = val
                if o.kind == 'text' and (o.wrap is not None or o.params.get('tbend')):
                    old = o.base_polys()
                    if o.wrap is not None:
                        self._textfit_refit(o)          # Tiefe/Drehung/Detail: an derselben Stelle neu anpassen
                    self._gpu_forget(old)
                o.touch()
        self._sync_panel()
        self.request_redraw()

    def _on_mode(self):
        if not self.sel:
            return
        hole = self.mode_var.get() == 'hole'
        if all(o.hole == hole for o in self.sel):
            return
        self.push_undo()
        for o in self.sel:
            o.hole = hole
            o.touch()
        self.request_redraw()

    def _on_color(self, col):
        if not self.sel:
            return
        self.push_undo()
        for o in self.sel:
            o.set_color(col)
            if o.hole:
                o.hole = False
        self.mode_var.set('solid')
        self.request_redraw()

    def _pick_color(self):
        if not self.sel:
            return
        res = colorchooser.askcolor(color=self.sel[0].color, parent=self, title='Farbe wählen')
        if res and res[1]:
            self._on_color(res[1])

    # ================================================================= Kommandos
    def apply_theme(self, name):
        """Schaltet das Design um: Hell, Dunkel, seit 0.140.0 Frutiger Aero (Widgets werden umgefaerbt, im Aero-Design bekommen
        Leisten, Knoepfe, Kacheln, Icons und Logo ihre Glanzbilder - _aero_reskin)."""
        global _SKIN_HOLD
        if name == THEME_NAME or name not in THEMES:
            self.theme_var.set(THEME_NAME)
            return
        was_aero = THEME_NAME == aero.NAME
        old, new = THEMES[THEME_NAME], THEMES[name]
        gen = {old[k].lower(): new[k] for k in old if k != 'ACCTXT'}
        acc = {old['ACCTXT'].lower(): new['ACCTXT']}
        new_vals = {str(v).lower() for v in new.values()}
        old_bgs = {old[k].lower() for k in ('BG', 'PANEL', 'PANEL2', 'PANEL3')}
        fgopts = ('foreground', 'insertbackground', 'selectforeground', 'disabledforeground',
                  'activeforeground')
        opts = ('background', 'foreground', 'highlightbackground', 'highlightcolor',
                'selectbackground', 'selectforeground', 'insertbackground', 'activebackground',
                'activeforeground', 'disabledbackground', 'disabledforeground', 'selectcolor',
                'readonlybackground', 'troughcolor')

        def walk(w):
            # Widgets auf festem Grund (Honig: Tasten-Chips der Kurzhilfe, aktive Knoepfe und Reiter) haben eine feste dunkle
            # Schrift. Die hat zufaellig die Farbe des dunklen Hintergrunds - sie darf beim Umfaerben nicht mitgehen.
            try:
                wbg = str(w.cget('background')).lower()
                fixed = wbg not in gen and wbg not in new_vals
            except tk.TclError:
                fixed = False
            for o in opts:
                try:
                    v = str(w.cget(o)).lower()
                except tk.TclError:
                    continue
                # Schrift auf festem Grund (Honig) bleibt: gemeint ist der Grund, zu dem diese Schrift gehoert - bei Menues und
                # Listen ist das die Farbe der hervorgehobenen Zeile, sonst der Hintergrund des Widgets
                pair = {'activeforeground': 'activebackground', 'selectforeground': 'selectbackground'}.get(o)
                if pair:
                    try:
                        pb = str(w.cget(pair)).lower()
                        on_fixed = pb not in gen and pb not in new_vals
                    except tk.TclError:
                        on_fixed = fixed
                else:
                    on_fixed = fixed
                if on_fixed and o in fgopts and v in old_bgs:
                    continue
                nv = acc.get(v) if o in fgopts and v in acc else gen.get(v)
                if nv:
                    try:
                        w.configure(**{o: nv})
                    except tk.TclError:
                        pass
            if isinstance(w, Btn):
                w._bg = gen.get(w._bg.lower(), w._bg)
                w._bg0 = gen.get(w._bg0.lower(), w._bg0)
            for c in w.winfo_children():
                walk(c)

        set_theme_globals(name)
        _SKIN_HOLD = True                               # beim Umfaerben nicht jeden Knopf einzeln neu zeichnen
        try:
            walk(self)
        finally:
            _SKIN_HOLD = False
        self._retint()
        self._style()
        self._menu_checks()
        self._aero_bg_entry()
        self._aero_reskin()
        self._render_thumbs(lazy=True)
        try:                                            # Seiten-Icons: Aero-Icons mit Schatten bzw. die bisherigen
            self._build_toolicons()
        except Exception as ex:  # noqa
            print('Icons:', ex, file=sys.stderr)
        for cb in (self.snap_cb, self.plane_w_cb, self.plane_d_cb):
            try:
                pd = self.tk.call('ttk::combobox::PopdownWindow', str(cb))
                self.tk.call('%s.f.l' % pd, 'configure', '-background', PANEL2, '-foreground', FG)
            except tk.TclError:
                pass
        if aero.ACTIVE or was_aero:                     # Aufklapplisten: Auswahl hellblau (Aero) bzw. wieder Honig
            self._combo_lists_sel()
        if was_aero and not aero.ACTIVE:                # Hintergrund-Textur der Grafikkarte freigeben (~8 MB)
            self._aero_bd_free()
        self.theme_var.set(name)
        self.settings['theme'] = name
        save_settings(self.settings)
        for cb in list(self.__dict__.get('_theme_hooks', ())):    # offene Fenster ziehen nach (theme_hook, seit 0.140.0)
            try:
                cb()
            except Exception:  # noqa  (Fenster inzwischen zu o. ae.: abmelden)
                try:
                    self._theme_hooks.remove(cb)
                except ValueError:
                    pass
        self.request_redraw()
        self.hint(T('Design: %s') % T(dict(THEME_LABELS).get(name, name)))

    def theme_hook(self, cb):
        """Rueckruf cb() nach jedem Designwechsel (seit 0.140.0): offene Fenster ziehen Farben, Glanzbilder und Abstaende nach,
        die apply_theme nicht ueber die Farbtabellen erreicht. Gibt eine Abmelde-Funktion zurueck (z. B. beim Schliessen des
        Fensters aufrufen); wirft cb eine Ausnahme, wird es ebenfalls abgemeldet."""
        hooks = self.__dict__.setdefault('_theme_hooks', [])
        hooks.append(cb)

        def off():
            try:
                hooks.remove(cb)
            except ValueError:
                pass
        return off

    # ---- Frutiger Aero (0.140.0)
    def _aero_reskin(self):
        """Nach dem Designwechsel Glanzbilder setzen bzw. entfernen: Knoepfe, Leisten, Logo, Glanzkante der Statusleiste."""
        def walk(w):
            if isinstance(w, Btn):
                w._aero_fsk = None
                w._aero_shown = None
                w._aero_update()
            for c in w.winfo_children():
                walk(c)
        walk(self)
        self._logo_update()
        self._aero_edges()
        self._aero_glass_update()
        aero.refresh(self)
        for r in getattr(self, 'rb', {}).values():
            self._aero_rb(r)
        for c in [c for c in getattr(self, '_lib_tiles', ()) if c.winfo_exists()]:
            self._tile_aero(c, aero.ACTIVE)
        self._surf_btn_skin()

    def _aero_bg_entry(self):
        """Optionen: Untermenue „Hintergrund (Frutiger Aero)“ nur im Aero-Design, gleich nach den Design-Eintraegen; in Hell/Dunkel
        ist das Optionen-Menue wie vor 0.140.0 (dazu nur „Design: Frutiger Aero“, damit man aus dem Hauptfenster umschalten kann)."""
        m, sub = getattr(self, '_opt_menu', None), getattr(self, '_aero_bg_menu', None)
        if m is None or sub is None:
            return
        try:
            end = m.index('end')
            n = -1 if end is None else int(end)
            have = [i for i in range(n + 1) if m.type(i) == 'cascade' and str(m.entrycget(i, 'menu')) == str(sub)]
            if aero.ACTIVE and not have:
                pos = max([i for i in range(n + 1) if m.type(i) == 'radiobutton'
                           and str(m.entrycget(i, 'variable')) == str(self.theme_var)] or [n]) + 1
                m.insert_cascade(pos, label='Hintergrund (Honigglas)', menu=sub)
            elif not aero.ACTIVE:
                for i in reversed(have):
                    m.delete(i)
        except tk.TclError:
            pass

    def _combo_lists_sel(self):
        """Aufklapplisten aller ttk.Combobox, die Tk schon angelegt hat (beim ersten Aufklappen; neue folgen option_add in _style):
        Farben des Designs, hervorgehobene Zeile im Aero-Design hellblau wie die Menues, sonst Honig wie bisher. Nur beim Wechsel
        nach oder aus Aero (Hell <-> Dunkel bleibt wie vor 0.140.0)."""
        sb, sf = (aero.MENU_ACTIVE, FG) if aero.ACTIVE else (HONEY, '#1b1d23')

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, ttk.Combobox):
                    lb = str(c) + '.popdown.f.l'
                    try:
                        if int(self.tk.call('winfo', 'exists', lb)):
                            self.tk.call(lb, 'configure', '-background', PANEL2, '-foreground', FG, '-selectbackground', sb,
                                         '-selectforeground', sf)
                    except (tk.TclError, ValueError):
                        pass
                walk(c)
        walk(self)

    def _aero_bd_free(self):
        """Hintergrundbild der 3D-Ansicht auf der Grafikkarte freigeben (Aero verlassen, Hintergrund aus): Textur, Programm und
        Puffer (glrender._bd_free) - sonst blieben bis zum Programmende etwa 8 MB belegt. Kommt wieder ein Bild, wird es neu geladen."""
        g = getattr(self, 'gpu', None)
        if g is None or not hasattr(g, '_bd_free'):
            return
        try:
            g._bd_free(prog=True)
        except Exception:  # noqa - nur Aufraeumen, darf nie das Programm stoeren
            pass

    def _aero_rb(self, r):
        """Aero: Umschaltknoepfe ohne Anzeiger (Volumenkoerper / Loch) als Glasknoepfe - gewaehlt = gelbes Gel (selectimage).
        Groesse wie flach (width/height in Pixeln), Bild in der zugeteilten Groesse (die Knoepfe sind gestreckt)."""
        try:
            o = getattr(r, '_aero_rbo', None)
            if not aero.ACTIVE or not (render.HAVE_PIL and render.ImageTk):
                if o is not None:
                    r._aero_rbo = r._aero_sig = None
                    r.configure(**o)
                return
            if o is None:
                o = r._aero_rbo = {k: str(r.cget(k)) for k in ('image', 'selectimage', 'compound', 'width', 'height', 'bd',
                                                              'padx', 'pady', 'highlightthickness')}
                r._aero_fs = (r.winfo_reqwidth(), r.winfo_reqheight())
            W, H = r._aero_fs
            aw, ah = (r.winfo_width(), r.winfo_height()) if r.winfo_ismapped() and r.winfo_width() > 1 else (W, H)
            back = aero.hx(PANEL)
            p0 = aero.photo(r, ('pill', aw, ah, 'normal', back), lambda: aero.button_img(aw, ah, 'normal', back))
            p1 = aero.photo(r, ('pill', aw, ah, 'honey', back), lambda: aero.button_img(aw, ah, 'honey', back))
            r._aero_imgs = (p0, p1)
            sig = (str(p0), str(p1), W, H)
            if getattr(r, '_aero_sig', None) != sig:
                r._aero_sig = sig
                d = getattr(r, '_aero_rbd', None)
                r.configure(image=p0, selectimage=p1, compound='center', width=W - (d[0] if d else 0),
                            height=H - (d[1] if d else 0), bd=0, padx=0, pady=0, highlightthickness=0)
                if d is None:      # Tk rechnet bei Umschaltknoepfen mit Bild (indicatoron=0) etwas dazu (2 px): einmal messen, abziehen
                    d = r._aero_rbd = (r.winfo_reqwidth() - W, r.winfo_reqheight() - H)
                    if d != (0, 0):
                        r.configure(width=W - d[0], height=H - d[1])
        except tk.TclError:
            pass

    def _logo_update(self):
        """Logo oben links: im Aero-Design das Aero-Logo (assets/styles/frutiger_aero/honeycad_logo_breit.png) auf dem Verlauf."""
        lb = getattr(self, '_logo_lbl', None)
        info = getattr(lb, '_aero_info', None) if lb is not None else None
        if info is None:
            return
        if aero.ACTIVE and info.get('content') is None and render.HAVE_PIL:
            try:
                h = int(40 * self._ui_scale())
                im = aero.source(aero.LOGO, box=max(256, h * 8)).copy()
                im.thumbnail((h * 6, h), render.Image.LANCZOS)
                info['content'] = im
            except Exception as ex:  # noqa
                print('Aero-Logo:', ex, file=sys.stderr)
        aero.schedule(lb)

    def _aero_edges(self):
        """Glanzkante oben an der Statusleiste nur im Aero-Design."""
        e = getattr(self, '_sb_edges', None)
        if not e:
            return
        try:
            # feste Farben (auch nach dem Umfaerben durch apply_theme: Weiss ist in Hell PANEL2 und wuerde sonst mitwandern)
            e[0].configure(bg='#8cc3e6')
            e[1].configure(bg='#ffffff')
            if aero.ACTIVE:
                if not e[0].winfo_manager():
                    kids = [c for c in self._sbar.pack_slaves() if c not in e]
                    kw = dict(side='top', fill='x')
                    if kids:
                        kw['before'] = kids[0]
                    e[0].pack(**kw)
                    e[1].pack(side='top', fill='x', after=e[0])
            else:
                for f in e:
                    f.pack_forget()
        except tk.TclError:
            pass

    def _aero_bg_key(self):
        k = str(self.settings.get('aero_bg', aero.BG_DEFAULT))
        return k if k in {b[0] for b in aero.BACKGROUNDS} else aero.BG_DEFAULT

    def aero_bg_set(self, key):
        """Optionen > Hintergrund (Frutiger Aero): Bild der 3D-Ansicht waehlen oder ausschalten."""
        self.settings['aero_bg'] = key
        save_settings(self.settings)
        self.aero_bg_var.set(self._aero_bg_key())
        if self._aero_bg_key() == 'aus':
            self._aero_bd_free()
        self._aero_glass_update()
        self.request_redraw()
        if not aero.ACTIVE:
            self.hint('Der Hintergrund gilt im Design Honigglas (Optionen > Design).')
        elif getattr(self, 'gpu', None) is None and self._aero_bg_key() != 'aus':
            self.hint('Das Hintergrundbild braucht die Grafikkarte (OpenGL).')

    def _aero_bg_menu_post(self):
        """Vorschaubilder im Hintergrund-Menue erst beim ersten Aufklappen laden (nicht beim Programmstart)."""
        if getattr(self, '_aero_bg_thumbs', None) is not None or not (render.HAVE_PIL and render.ImageTk):
            return
        self._aero_bg_thumbs = []
        s = self._ui_scale()
        for i, (_key, _lab, fn) in enumerate(aero.BACKGROUNDS):
            try:
                if fn is None:
                    im = render.Image.new('RGB', (int(64 * s), int(36 * s)), aero.hx(aero.RENDER['BG']))
                else:
                    im = aero.preview(fn, (int(64 * s), int(36 * s)))     # nur das kleine Bild bleibt im Speicher (kern-6)
                ph = render.ImageTk.PhotoImage(im, master=self)
                self._aero_bg_thumbs.append(ph)
                self._aero_bg_menu.entryconfigure(i, image=ph, compound='left')
            except Exception:  # noqa
                pass

    def aero_full_set(self):
        """Optionen > Hintergrund (Frutiger Aero) > „Bild auch hinter Eigenschaften und Kacheln“ (Vorgabe an)."""
        self.settings['aero_bg_full'] = bool(self.aero_full_var.get())
        save_settings(self.settings)
        self._aero_glass_update()
        self.request_redraw()

    def _aero_full(self):
        """Bild über die ganze Arbeitsfläche (linkes Feld, Ansicht, Kacheln)? Nur im Aero-Design mit Bild und gesetztem Haken."""
        return aero.ACTIVE and bool(self.settings.get('aero_bg_full', True)) and self._aero_bg_key() != 'aus'

    def _aero_glass_later(self, _e=None):
        if aero.ACTIVE and getattr(self, '_aero_glass_job', None) is None:
            try:
                self._aero_glass_job = self.after_idle(self._aero_glass_run)
            except tk.TclError:
                self._aero_glass_job = None

    def _aero_glass_run(self):
        self._aero_glass_job = None
        self._aero_glass_update()

    def _aero_glass_update(self):
        """Milchglas-Quelle (0.141.0) für das linke Feld und das Kachelfeld: das Hintergrundbild über die ganze Arbeitsfläche,
        unscharf und bläulich (Haken an) - sonst ein bläulicher Glasverlauf. Neu nur bei anderer Größe, anderem Bild oder Haken."""
        m = getattr(self, '_main', None)
        if m is None:
            return
        if not aero.ACTIVE:
            if self.__dict__.get('_aero_glass') is not None:
                aero.set_glass(self, None)
            self._aero_glass_sig = None
            return
        try:
            W, H = m.winfo_width(), m.winfo_height()
        except tk.TclError:
            return
        if W < 2 or H < 2:
            return
        img = self._aero_backdrop() if self._aero_full() else None
        sig = (W, H, id(img) if img is not None else None)
        if sig == getattr(self, '_aero_glass_sig', None) and self.__dict__.get('_aero_glass') is not None:
            return
        self._aero_glass_sig = sig
        try:
            aero.set_glass(self, aero.Glass(img, W, H))
        except Exception as ex:  # noqa - Zierde: nie das Programm stoeren
            print('Milchglas:', ex, file=sys.stderr)
            aero.set_glass(self, None)

    def _aero_glass_scan(self):
        """Milchglas (0.141.0): im linken Feld und im Kachelfeld alle Rahmen, Labels und Canvas in der Feldfarbe anmelden - nicht
        aber Karten (Abschnitte, Hilfe-Karten, Kacheln, Listen, Knoepfe): die bleiben deckend wie bisher. In Hell/Dunkel ohne
        Wirkung (aero.glass zeichnet nur im Aero-Design)."""
        pan = str(PANEL).lower()

        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, (Section, Btn)) or getattr(c, '_tile', None) is not None or getattr(c, '_aero_bg', False):
                    continue
                try:
                    cls = c.winfo_class()
                    bg = str(c.cget('background')).lower()
                except tk.TclError:
                    continue
                if cls not in ('Frame', 'Label', 'Canvas') or bg != pan:
                    continue
                aero.glass(c)
                walk(c)
        for side in (self.left, self.rightp):
            aero.glass(side)
            walk(side)

    def _tiles_glass(self):
        """Nach dem Einrechnen des Milchglases: sichtbare Kacheln legen ihre Karte ueber den neuen Ausschnitt (nur bei Aenderung)."""
        if not aero.ACTIVE:
            return
        for c in getattr(self, '_lib_tiles', ()):
            try:
                if c.winfo_ismapped():
                    self._tile_layout(c)
            except tk.TclError:
                pass

    def _aero_bd_uv(self):
        """3D-Ansicht bei „Bild auch hinter Eigenschaften und Kacheln“: Ausschnitt des ueber die ganze Arbeitsflaeche gelegten
        Bildes ('cover' wie das Milchglas) als (u0, v0, du, dv) - sonst None (das Bild fuellt nur die Ansicht wie bisher)."""
        if not self._aero_full():
            return None
        img = self._aero_backdrop()
        m, c = getattr(self, '_main', None), self.canvas
        if img is None or m is None:
            return None
        AW, AH = m.winfo_width(), m.winfo_height()
        cw, ch = c.winfo_width(), c.winfo_height()
        if AW < 2 or AH < 2 or cw < 2 or ch < 2:
            return None
        iw, ih = img.size
        s = max(AW / float(iw), AH / float(ih))
        ox, oy = (AW - s * iw) / 2.0, (AH - s * ih) / 2.0
        return ((c.winfo_x() - ox) / (s * iw), (c.winfo_y() - oy) / (s * ih), cw / (s * iw), ch / (s * ih))

    def _aero_backdrop(self):
        """Hintergrundbild der 3D-Ansicht (nur Aero, nur Grafikkarte) als PIL-Bild oder None. Einmal geladen und
        zwischengespeichert; die Grafikkarte skaliert es (glrender: Textur, kein Rechnen auf der CPU je Bild)."""
        if not aero.ACTIVE or not render.HAVE_PIL:
            return None
        fn = {b[0]: b[2] for b in aero.BACKGROUNDS}.get(self._aero_bg_key())
        if fn is None:
            return None
        try:
            return aero.source(fn)
        except Exception:  # noqa
            return None

    def _popup(self, menu, widget):
        menu.tk_popup(widget.winfo_rootx(), widget.winfo_rooty() + widget.winfo_height())

    def cmd_set_lang(self, code):
        """Sprache waehlen (Deutsch/English); wirkt nach dem Neustart."""
        if code == i18n.LANG and code == self.settings.get('lang', code):
            return
        self.settings['lang'] = code
        save_settings(self.settings)
        messagebox.showinfo('Language / Sprache', 'Bitte HoneyCAD neu starten, dann gilt die neue Sprache.\n'
                            'Please restart HoneyCAD to apply the new language.', parent=self)

    def _on_snap(self, _):
        v = self.snap_cb.get()
        self.snap = 0.0 if v in ('Aus', 'Off') else float(v)
        self.canvas.focus_set()

    @staticmethod
    def _parse_plane(val):
        try:
            txt = str(val).lower().replace(',', '.').replace('mm', '').strip()
            v = float(re.split(r'[x\u00d7* ]', txt)[0])
        except (ValueError, IndexError):
            return None
        if v != v or v <= 0:
            return None
        return float(max(10.0, min(2000.0, v)))

    def _norm_plane(self, val):
        """Skalar, Liste oder Text -> (Breite, Laenge); Ungueltiges wird 200."""
        if isinstance(val, (tuple, list)) and len(val) >= 2:
            w, d = val[0], val[1]
        elif isinstance(val, str) and re.search(r'[x\u00d7*]', val.lower()):
            parts = re.split(r'[x\u00d7*]', val.lower())
            w, d = parts[0], parts[1]
        else:
            w = d = val
        return (self._parse_plane(w) or 200.0, self._parse_plane(d) or 200.0)

    def _on_plane(self, ev=None):
        if busy.active():
            return
        wt, dt = self.plane_w_cb.get(), self.plane_d_cb.get()
        if re.search(r'[x\u00d7*]', wt.lower()):  # "256x200" im Breite-Feld
            self.set_plane(wt, save=False)
        else:
            self.set_plane((wt, dt), save=False)
        if ev is not None and ev.type == '2':
            self.canvas.focus_set()

    def cmd_save_plane(self):
        self._on_plane()
        self.settings['plane'] = list(self.plane)
        save_settings(self.settings)
        self.hint('Plane-Gr\u00f6\u00dfe %s x %s mm gespeichert - gilt bei jedem Start' % (
            fmt(self.plane[0]), fmt(self.plane[1])))

    def set_plane(self, val, save=True):
        if isinstance(val, (tuple, list)) and len(val) >= 2:
            raw = (val[0], val[1])
        elif isinstance(val, str) and re.search(r'[x\u00d7*]', val.lower()):
            raw = tuple(re.split(r'[x\u00d7*]', val.lower())[:2])
        else:
            raw = (val, val)
        w, d = self._parse_plane(raw[0]), self._parse_plane(raw[1])
        if w is None or d is None:
            self.hint('Ung\u00fcltiger oder negativer Wert - Standard 200 mm gesetzt')
        w, d = w or 200.0, d or 200.0
        cl = lambda v: int(v) if v == int(v) else round(v, 2)
        self.plane = (cl(w), cl(d))
        self.plane_w_cb.set(fmt(self.plane[0]))
        self.plane_d_cb.set(fmt(self.plane[1]))
        if save:
            self.settings['plane'] = list(self.plane)
            save_settings(self.settings)
        self.request_redraw()

    def _set_grid(self):
        v = self.grid_var.get()
        self.grid_step = 0.0 if v == 'auto' else float(v)
        self.settings['grid_step'] = self.grid_step
        save_settings(self.settings)
        self.hint('Plane-Raster: %s' % ('automatisch' if not self.grid_step else '%g mm' % self.grid_step))
        self.request_redraw()

    def _toggle_hole(self):
        self.hole_transparent = bool(self.hole_var.get())
        self.settings['hole_transparent'] = self.hole_transparent
        save_settings(self.settings)
        self.request_redraw()

    def _begin_interact(self):
        self._interacting = True
        sc.FAST = True
        if self._int_job:
            self.after_cancel(self._int_job)
            self._int_job = None

    def _end_interact_later(self, delay=250):
        if self._int_job:
            self.after_cancel(self._int_job)
        self._int_job = self.after(delay, self._end_interact)

    def _end_interact(self):
        self._int_job = None
        self._interacting = False
        sc.FAST = False
        if self.gpu is not None and self.gpu.stapel.angesammelt():      # viele Teile lange an der Groesse gezogen
            self._mem_trim_later()
        self.request_redraw()

    def _toggle_aa(self):
        self.aa = bool(self.aa_var.get())
        self.settings['aa'] = self.aa
        save_settings(self.settings)
        self.request_redraw()

    @staticmethod
    def _lib_obj(entry):
        if entry[1] == 'mech':
            from . import mechgen as mg
            if entry[2].get('style') in mg.SLOW:                 # rechnet laenger: sofort grob, das Fenster macht es fertig
                return mg.quick_obj(entry[2], entry[0])
        return sc.new_from_lib(entry)

    def _new_obj(self, entry):
        o = self._lib_obj(entry)
        if entry[1] == 'mech' and o.params.get('mech_draft'):
            self._mech_new_id = o.id
        return o

    def add_shape(self, entry, at):
        if entry[1] == 'valvefig':                               # Kachel "Figur als Ventilkappe": Werkzeug fuer das gewaehlte Objekt
            self.cmd_valve()
            return
        o = self._new_obj(entry)
        if o.kind == 'text':
            from .textgen import text_aspect
            o.size[0] = o.size[1] * text_aspect(o.params['text'], o.params['font'])
        if at is None:
            n = sum(1 for q in self.objs
                    if abs(q.pos[0]) < 0.5 + 5 * 0 and abs(q.pos[1]) < 0.5)
            at = (0.0, 0.0)
            k = 0
            while any(abs(q.pos[0] - at[0]) < 1 and abs(q.pos[1] - at[1]) < 1 for q in self.objs):
                k += 1
                at = (k * 10.0, 0.0)
                if k > 40:
                    break
        g = self.snap
        o.pos[0] = snap_val(at[0] - o.size[0] / 2, g) + o.size[0] / 2 if g else at[0]
        o.pos[1] = snap_val(at[1] - o.size[1] / 2, g) + o.size[1] / 2 if g else at[1]
        self.push_undo()
        self.objs.append(o)
        self.sel = [o]
        self._selection_changed()
        self.hint('%s hinzugefügt' % entry[0])
        if entry[1] == 'sign':
            self.after(60, lambda: self.cmd_sign(o) if o in self.objs else None)
        if entry[1] == 'chain':
            self.after(60, lambda: self.cmd_chain(o) if o in self.objs else None)
        if entry[1] == 'mech':
            self.after(60, lambda: self.cmd_mech(o) if o in self.objs else None)

    def cmd_relief(self):
        """Menue Gussform -> Relief aus Bild (seit 0.184.0): gewaehltes Relief bearbeiten, sonst Bild waehlen und eine neue Form einfuegen"""
        from . import depthai, mechgen as mg
        o = self.sel[0] if len(self.sel) == 1 else None
        if mg.is_mech(o) and mg.get(o)['style'] == 'relief':
            return self.cmd_mech(o)
        if not depthai.status()['ok']:                           # vorher Bescheid sagen, nicht erst nach dem Rechnen
            from .reliefcalc import ai_text
            messagebox.showinfo(i18n.T('Relief aus Bild'), ai_text(), parent=self)
        p = self._img_ask(self, 'relief')
        if not p:
            return
        try:
            o = self._new_obj(('Relief aus Bild', 'mech', mg.with_image(dict(style='relief'), p), None, None))
        except mg.MechError as ex:
            messagebox.showerror(i18n.T('Relief aus Bild'), i18n.T(str(ex)), parent=self)
            return
        o.pos[0] = o.pos[1] = 0.0
        self.push_undo()
        self.objs.append(o)
        self.sel = [o]
        self._selection_changed()
        self.cmd_mech(o)

    def cmd_delete(self):
        if not self.sel:
            return
        self.push_undo()
        ids = {o.id for o in self.sel}
        self.objs = [o for o in self.objs if o.id not in ids]
        self.sel = []
        self._selection_changed()

    def cmd_duplicate(self):
        """Dupliziert am gleichen Ort. Verschieben + Strg+D wiederholt die Bewegung.
        Hat die Teile-Liste den Fokus und ist dort ein Teil markiert, wird dieses Teil dupliziert (statt des ganzen Objekts)."""
        if not self.sel:
            return
        try:
            if self.focus_get() is self.parts_tv and self.parts_tv.selection():
                self.cmd_part_duplicate()
                return
        except Exception:   # noqa
            pass
        self.push_undo()
        new = []
        rep = getattr(self, 'rep', None)
        ids = {o.id for o in self.sel}
        if rep and ids == {n for _, n in rep}:
            pairs = []
            for (st, nid) in rep:
                cur = next((o for o in self.sel if o.id == nid), None)
                if cur is None:
                    continue
                c = cur.clone(new_id=True)
                c.pos = [cur.pos[i] + (cur.pos[i] - st['pos'][i]) for i in range(3)]
                c.rot = [cur.rot[i] + (cur.rot[i] - st['rot'][i]) for i in range(3)]
                c.size = [max(0.1, cur.size[i] * (cur.size[i] / st['size'][i] if st['size'][i] else 1))
                          for i in range(3)]
                c.touch()
                new.append(c)
                pairs.append(({'pos': list(cur.pos), 'rot': list(cur.rot), 'size': list(cur.size)}, c.id))
            self.rep = pairs
            self.hint('Bewegung wiederholt')
        else:
            pairs = []
            for o in self.sel:
                c = o.clone(new_id=True)
                c.touch()
                c._cache.update(o._huelle_mit())
                new.append(c)
                pairs.append(({'pos': list(o.pos), 'rot': list(o.rot), 'size': list(o.size)}, c.id))
            self.rep = pairs
            self.hint('Dupliziert - verschieben/drehen, dann Strg+D wiederholt die Bewegung')
        self.objs.extend(new)
        self.sel = new
        self._selection_changed()

    def cmd_copy(self):
        if self.sel:
            self.clip = [o.clone() for o in self.sel]
            self.hint('%d Objekt(e) kopiert' % len(self.clip))

    def cmd_paste(self):
        if not self.clip:
            return
        self.push_undo()
        new = []
        for o in self.clip:
            c = o.clone(new_id=True)
            c.pos[0] += 10
            c.pos[1] -= 10
            c.touch()
            new.append(c)
        self.clip = [o.clone() for o in new]
        self.objs.extend(new)
        self.sel = new
        self._selection_changed()

    def cmd_select_all(self):
        self.sel = list(self.objs)
        self._selection_changed()

    def cmd_merge(self):
        self.cmd_group(merge=True)

    def cmd_group(self, merge=False, push=True):
        if len(self.sel) < 2:
            self.nein('Zum Gruppieren/Zusammenfügen mindestens 2 Objekte auswählen')
            return
        if any(o.kind == 'image' for o in self.sel):
            self.nein('Bild-Ebenen sind Vorlagen und lassen sich nicht gruppieren')
            return
        self._gen_zu(self.sel)                    # ein Generator-Fenster gehoert zu einem dieser Teile: seine letzte Aenderung kommt noch mit
        if push:
            self.push_undo()
        sel = list(self.sel)                      # der Stand von jetzt: bei grossen Teilen laeuft das Fenster waehrend der Rechnung weiter
        self.configure(cursor='watch')
        self.update_idletasks()
        msgs = []
        csg.REPAIRS.clear()                       # kleine Netzfehler, die beim Rechnen geflickt werden (Hinweis unten)
        try:
            g = None
            rounded = [o for o in sel if o.fillet_src is not None]
            srcs = None
            if rounded:
                srcs = [sc.sharp_equiv(o) for o in sel]
                if any(x is None for x in srcs):
                    srcs = None
            if srcs is not None:
                # gerundete Objekte: scharfe Ursprungsformen exakt vereinigen, danach einmal sauber runden
                g0 = sc.make_group(srcs)
                if g0 is not None:
                    from . import fillet
                    r0, st0 = rounded[0].fillet_r, rounded[0].fillet_steps
                    if len({round(o.fillet_r, 3) for o in rounded}) > 1:
                        msgs.append('Rundung des ersten gerundeten Objekts (%s mm) f\u00fcr alles' % fmt(r0))
                    g = self._round_src(g0, r0, st0, g0, msgs, fillet)
                    if g.fillet_src is not None:
                        g.merge_members = [o.clone(new_id=True) for o in sel]
                        g.name = 'Gruppe'
            else:
                g = self._gruppe_bauen(sel)
        except busy.Cancelled:
            if push:
                self.undo_stack.pop()
            self.hint('Gruppieren abgebrochen - alles wie vorher')
            if not push:                          # Teil eines groesseren Schritts (cmd_member_out): der nimmt den Rest zurueck
                raise
            return
        except Exception as ex:  # noqa
            g = None
            messagebox.showerror('Gruppieren', 'Fehler bei der Berechnung:\n%s' % ex)
        finally:
            self.configure(cursor='')
        if g is None:
            if push:
                self.undo_stack.pop()
            self.hint('Gruppe ist leer (Loch entfernt alles)')
            return
        if merge:
            first = next((o for o in sel if not o.hole), sel[0])
            g.set_color(first.color)
            g.name = 'Zusammengefügt'
        ids = {o.id for o in sel}
        self.objs = [o for o in self.objs if o.id not in ids] + [g]
        self.sel = [g]
        self._selection_changed()
        txt = ' | '.join(msgs) if msgs else ('Zusammengefügt (Farbe des ersten Objekts)' if merge else 'Gruppiert')
        if csg.REPAIRS:
            txt = '%s; kleine Netzfehler automatisch geflickt (%d Dreiecke umgedreht, %d Lücken geschlossen)' % (
                T(txt), sum(r.get('flipped', 0) for r in csg.REPAIRS), sum(r.get('loops', 0) for r in csg.REPAIRS))
        self.hint(txt)

    def cmd_separate(self):
        """Importiertes Netz in seine zusammenhaengenden Teile zerlegen (jedes Teil wird ein eigenes Objekt)."""
        if len(self.sel) != 1 or self.sel[0].kind != 'mesh':
            self.nein('Objekte separieren: erst ein importiertes Netz auswählen')
            return
        o = self.sel[0]
        self.hint('Objekte werden getrennt ...')
        self.update_idletasks()
        try:
            parts = sc.split_mesh_components(o)
        except Exception as ex:  # noqa
            messagebox.showerror('Objekte separieren', 'Fehler bei der Berechnung:\n%s' % ex)
            return
        if len(parts) < 2:
            self.nein('Nur ein zusammenhängendes Objekt - es gibt nichts zu trennen')
            return
        self.push_undo()
        self.objs = [q for q in self.objs if q.id != o.id] + parts
        self.sel = list(parts)
        self._selection_changed()
        self.hint('%d Objekte getrennt' % len(parts))

    def cmd_ungroup(self):
        groups = [o for o in self.sel if sc.can_split(o)]
        if not groups:
            self.nein('Keine Gruppe ausgewählt')
            return
        self.push_undo()
        ids = {g.id for g in groups}
        new = []
        for g in groups:
            new.extend(sc.split_parts(g) or [g])          # (Gruppe mit Toleranz: Teile wieder an ihrer alten Hoehe, scene)
        self.objs = [o for o in self.objs if o.id not in ids] + new
        self.sel = new + [o for o in self.sel if o.id not in ids]
        self._selection_changed()
        if any(g.params.get('offs') for g in groups):     # Toleranz gilt fuer den ganzen Koerper - die Teile kommen ohne zurueck
            self.hint('Getrennt: die Toleranz der Gruppe gilt nur für die Gruppe - die Teile sind wieder ohne Toleranz')

    def cmd_part_duplicate(self):
        """Markierte Teile der Teile-Liste (jede Ebene) als neue, eigene Objekte duplizieren (am gleichen Ort);
        das zusammengefuegte Objekt bleibt unveraendert. Strg+D wiederholt danach die Bewegung wie gewohnt."""
        ids = list(self.parts_tv.selection())
        parts = [self._part_obj[i] for i in ids if i in self._part_obj]
        if not parts:
            self.nein('Zuerst in der Liste ein oder mehrere Teile auswählen')
            return
        self.push_undo()
        new, pairs = [], []
        for p in parts:
            c = p.clone(new_id=True)
            c.hidden = c.locked = False
            c.touch()
            new.append(c)
            pairs.append(({'pos': list(c.pos), 'rot': list(c.rot), 'size': list(c.size)}, c.id))
        self.objs.extend(new)
        self.rep = pairs
        self.sel = list(new)
        self._selection_changed()
        self.hint('%d Teil(e) dupliziert - jetzt eigene Objekte (verschieben/drehen, dann Strg+D wiederholt die Bewegung)' % len(new))

    def cmd_member_out(self, delete=False):
        """Ausgewaehlte Teile aus einem zusammengefuegten Objekt herausloesen (oder loeschen); der Rest
        bleibt zusammengefuegt (und gerundet)."""
        if len(self.sel) != 1 or not sc.can_split(self.sel[0]):
            return
        sel_ids_ = list(self.parts_tv.selection())
        idxs = [int(i[1:]) for i in sel_ids_ if '.' not in i]
        if len(idxs) < len(sel_ids_):
            self.nein('Herauslösen/Löschen geht nur für Teile der obersten Ebene (nicht für Teile in Teilen)')
            return
        if not idxs:
            self.nein('Zuerst in der Liste ein oder mehrere Teile auswählen')
            return
        o = self.sel[0]
        parts = sc.split_parts(o)
        if not parts or max(idxs) >= len(parts):
            return
        self.push_undo()
        vorher = self.objs, self.sel
        chosen = [parts[i] for i in idxs]
        rest = [p for i, p in enumerate(parts) if i not in idxs]
        was_merge = o.name.startswith('Zusammen')
        self.objs = [q for q in self.objs if q.id != o.id]
        if not delete:
            self.objs.extend(chosen)
        new_sel = [] if delete else list(chosen)
        if len(rest) >= 2:
            self.objs.extend(rest)
            self.sel = list(rest)
            try:
                self.cmd_group(merge=was_merge, push=False)
                g = self.sel[0] if self.sel else None
                if g is not None:
                    if was_merge:
                        g.set_color(o.color)
                    if o.fillet_src is not None and not sc.has_round(g) and o.fillet_r > 0:
                        from . import fillet
                        try:
                            g2 = self._fillet_one(g, o.fillet_r, [], fillet, o.fillet_steps)
                            self.objs = [g2 if q is g else q for q in self.objs]
                            g = g2
                        except Exception:  # noqa
                            pass
                    new_sel.append(g)
            except busy.Cancelled:                # abgebrochen: das zusammengefuegte Objekt bleibt, wie es war
                self.objs, self.sel = vorher
                self.undo_stack.pop()
                self._selection_changed()
                self.hint('Gruppieren abgebrochen - alles wie vorher')
                return
        else:
            self.objs.extend(rest)
            new_sel.extend(rest)
        self.sel = new_sel
        self._selection_changed()
        self.hint('%d Teil(e) %s' % (len(chosen), 'gelöscht' if delete else 'herausgelöst'))

    def cmd_drop(self):
        if not self.sel:
            return
        self.push_undo()
        for o in self.sel:
            o.pos[2] -= o.aabb()[0][2]
            o.touch()
        self._selection_changed()

    # ---- Winkel am Drehpfeil eintippen
    def _ang_edit(self, ax):
        self._ang_close()
        var = tk.StringVar(value='0')
        e = tk.Entry(self.canvas, textvariable=var, width=7, justify='center', bg=PANEL2, fg=FG,
                     insertbackground=FG, relief='solid', bd=1, font=FONT_B)
        self._ang_entry = (e, ax, var)
        e.bind('<Return>', lambda ev: self._ang_commit())
        e.bind('<KP_Enter>', lambda ev: self._ang_commit())
        e.bind('<Escape>', lambda ev: self._ang_close())
        self._feld_wache(e, self._ang_commit)
        self.hint('Drehwinkel in Grad um %s eingeben (relativ zur jetzigen Lage), Enter best\u00e4tigt' % 'XYZ'[ax])
        self._place_ang_window()
        e.focus_set()
        e.select_range(0, 'end')

    def _place_ang_window(self):
        if self._ang_entry:
            e, ax, _ = self._ang_entry
            pos = self._wheel_label or ((self._ring_pos.get(ax)[0], self._ring_pos.get(ax)[1] - 22) if self._ring_pos.get(ax) else None)
            self.canvas.create_window(*self._feld_ort(e, pos), window=e, tags='angwin')

    def _ang_close(self):
        if self._ang_entry:
            e = self._ang_entry[0]
            self._ang_entry = None
            e.destroy()
            self.canvas.focus_set()

    def _ang_commit(self):
        if not self._ang_entry or busy.active():
            return
        e, ax, var = self._ang_entry
        txt = var.get()
        self._ang_entry = None
        e.destroy()
        self.canvas.focus_set()
        try:
            delta = float(txt.replace(',', '.'))
        except ValueError:
            return
        if abs(delta) < 1e-9 or len(self.sel) != 1 or self.sel[0].locked:
            return
        o = self.sel[0]
        self.push_undo()
        shown = delta                                   # eingetippt wie am Rad angezeigt: gegen den Uhrzeigersinn = positiv
        delta = delta * self._view_sgn(ax, o)
        o.rot = list(euler_from_matrix(mat_mul(axis_matrix(ax, delta), o.rot_mat())))
        o.touch()
        self._selection_changed()
        self.hint('Um %s um %+g\u00b0 gedreht' % ('XYZ'[ax], shown))

    # ---- Masse direkt am Objekt editieren
    def _dim_edit(self, axis):
        self._dim_close()
        if not self.sel:
            return
        if axis >= 3:                                     # verschobene Strecke (Verschiebe-Pfeile)
            md = getattr(self, '_move_dim', None)
            if not md:
                return
            var = tk.StringVar(value=fmt(round(md['dist'], 3)))
        else:
            bmn, bmx = self._sel_box()                    # die Zahl am Objekt ist das Mass der Huelle (auch gedreht / mehrere)
            var = tk.StringVar(value=fmt(round(bmx[axis] - bmn[axis], 3)))
        e = tk.Entry(self.canvas, textvariable=var, width=7, justify='center', bg=PANEL2, fg=FG,
                     insertbackground=FG, relief='solid', bd=1, font=FONT_B)
        self._dim_entry = (e, axis, var)
        self._dim_ids = [o.id for o in self.sel]
        e.bind('<Return>', lambda ev: self._dim_commit())
        e.bind('<KP_Enter>', lambda ev: self._dim_commit())
        e.bind('<Escape>', lambda ev: self._dim_close())
        self._feld_wache(e, self._dim_commit)
        # Tab (wie Tinkercad, Nutzer 2026-11-19): Eingabe bestaetigen und zur anderen Zahl wechseln - Breite <-> Tiefe.
        # Die Hoehe bleibt aussen vor: dort bestaetigt Tab nur.
        for seq in ('<Tab>', '<Shift-Tab>', '<ISO_Left_Tab>'):
            try:
                e.bind(seq, lambda ev, a=axis: self._dim_tab(a))
            except tk.TclError:
                pass
        self._place_dim_window(True)
        if axis < 3:
            self.hint(('Breite (X) in mm eingeben - Enter bestätigt, Tab wechselt zur Tiefe (Y)', 'Tiefe (Y) in mm eingeben - Enter bestätigt, Tab wechselt zur Breite (X)',
                       'Höhe (Z) in mm eingeben - Enter bestätigt')[axis])
        e.focus_set()
        e.select_range(0, 'end')

    def _dim_tab(self, axis):
        self._dim_commit()
        if axis in (0, 1) and self.sel and self._sb_movable():
            self.update_idletasks()                       # neu zeichnen: die andere Zahl steht dann an ihrem (neuen) Platz
            if self._redraw_job is not None:
                self.redraw()
            self._dim_edit(1 - axis)
        return 'break'

    def _place_dim_window(self, immer=False):
        """Offenes Zahlenfeld an den Platz seiner Zahl setzen. immer: auch ohne Platz (Kante hinter der Kamera) irgendwo sichtbar"""
        if self._dim_entry:
            e, axis, _ = self._dim_entry
            pos, seg = self._dim_pos.get(axis), self._dim_seg.get(axis)
            if pos or (immer and not self.canvas.find_withtag('dimwin')):
                self.canvas.delete('dimwin')
                self.canvas.create_window(*self._feld_ort(e, pos, seg), window=e, tags='dimwin')

    def _feld_wache(self, e, fertig):
        """Zahlenfeld auf der Ansicht: verlaesst der Cursor das Feld, wird die Zahl uebernommen - aber nur, wenn er schon drin war und jetzt
        wirklich woanders steht. Tk meldet das Verlassen auch, bevor das Feld zum ersten Mal zu sehen ist (nach Tab) und beim Neuzeichnen."""
        war = []
        e.bind('<FocusIn>', lambda ev: war.append(1))
        e.bind('<FocusOut>', lambda ev: war and self.after_idle(pruefen))

        def pruefen():
            offen = [q[0] for q in (self._dim_entry, self._ang_entry) if q]
            try:
                if e in offen and self.focus_get() is not e:
                    fertig()
            except (KeyError, tk.TclError):
                fertig()

    def _feld_fertig(self):
        """Klick in die Ansicht: erst die angefangene Zahl uebernehmen (am Objekt oder in den Eigenschaften), dann den Klick verarbeiten. Vorher
        kam sie erst danach an - und galt dann dem gerade neu angeklickten Objekt oder ging verloren."""
        if self._dim_entry:
            self._dim_commit()
        if self._ang_entry:
            self._ang_commit()
        if self.dupl is not None:
            self._dupl_commit()
        if self.sel:
            try:
                w = self.focus_get()
            except (KeyError, tk.TclError):
                return
            for k, f in self.ent.items():
                if f is w:
                    self._commit_field(k)
                    break

    def _feld_ort(self, e, pos, seg=None):
        """Bildpunkt (Mitte) fuer ein Eingabefeld auf der Ansicht - immer ganz im sichtbaren Bild (0.181.0). Ausserhalb zeigt Tk das Feld
        nicht an und gibt ihm auch keine Tasten: nach Tab stand die andere Zahl oft neben dem Bild, und das Tippen ging ins Leere.
        pos = Platz der Zahl (oder None); seg = ihre Kante im Bild: liegt die Zahl ausserhalb, steht das Feld am sichtbaren Stueck davon."""
        c = self.canvas
        W, H = max(60, c.winfo_width()), max(40, c.winfo_height())
        w, h = e.winfo_reqwidth() / 2.0 + 4, e.winfo_reqheight() / 2.0 + 4

        def innen(p):
            return w <= p[0] <= W - w and h <= p[1] <= H - h
        if (pos is None or not innen(pos)) and seg:
            t0, t1 = 0.0, 1.0                                  # Kante auf das Bild zuschneiden (Liang-Barsky)
            for a, b, lo, hi in ((seg[0], seg[2], w, W - w), (seg[1], seg[3], h, H - h)):
                d = b - a
                if abs(d) < 1e-9:
                    if not lo <= a <= hi:
                        t1 = -1.0
                    continue
                u, v = sorted(((lo - a) / d, (hi - a) / d))
                t0, t1 = max(t0, u), min(t1, v)
            if t1 > t0:
                t = (t0 + t1) / 2.0
                pos = (seg[0] + (seg[2] - seg[0]) * t, seg[1] + (seg[3] - seg[1]) * t)
        x, y = pos or (W / 2.0, H - h - 60 * OV)
        return min(W - w, max(w, x)), min(H - h, max(h, y))

    def _dim_close(self):
        if self._dim_entry:
            e = self._dim_entry[0]
            self._dim_entry = None
            e.destroy()
            self.canvas.focus_set()

    def _dim_commit(self):
        if not self._dim_entry or busy.active():
            return
        e, axis, var = self._dim_entry
        txt = var.get()
        self._dim_entry = None
        e.destroy()
        self.canvas.focus_set()
        if [o.id for o in self.sel] != self._dim_ids:      # inzwischen ist etwas anderes gewaehlt: die Zahl gehoert nicht dazu
            self.request_redraw()
            return
        if axis >= 3:
            # verschobene Strecke aendern: das Objekt steht danach genau so weit vom Ausgangspunkt entfernt
            md = getattr(self, '_move_dim', None)
            if not md or len(self.sel) != 1 or self.sel[0].id != md['id'] or self.sel[0].locked:
                return
            try:
                val = float(txt.replace(',', '.'))
            except ValueError:
                self.request_redraw()
                return
            if abs(val - md['dist']) > 1e-9:
                self.push_undo()
                o = self.sel[0]
                o.pos[md['ax']] = md['p0'][md['ax']] + val
                o.touch()
                md['dist'] = val
                self.hint('Verschoben entlang %s: %s mm' % ('XY'[md['ax']], fmt(round(val, 3))))
                self._sync_panel()
            self.request_redraw()
            return
        try:
            val = float(txt.replace(',', '.'))
        except ValueError:
            self.request_redraw()
            return
        if self._box_set_extent(axis, val):
            self._sync_panel()
        self.request_redraw()

    # ---- Selektives Glätten (einzelne Kante / Ecke)
    def _selr_set_radius(self, r):
        self.selr_r = max(0.1, min(50.0, float(r)))
        self.selr_r_var.set('%g' % self.selr_r)
        self._selr_hint()

    def _ask_number(self, title, prompt, integer=False, initialvalue=None, minvalue=None, maxvalue=None):
        """Zahl abfragen (Fase, Radius, Feinheit, Kantenerkennung) -> Zahl oder None. Im Aero-Design als Glasdialog
        (aero.ask_number), sonst wie bisher simpledialog."""
        kw = dict(initialvalue=initialvalue, minvalue=minvalue, maxvalue=maxvalue)
        if aero.ACTIVE and hasattr(aero, 'ask_number'):
            return aero.ask_number(self, title, prompt, integer=integer, **kw)
        from tkinter import simpledialog
        return (simpledialog.askinteger if integer else simpledialog.askfloat)(title, prompt, parent=self, **kw)

    def _selr_custom_radius(self):
        if self.selr_kind == 'c':
            v = self._ask_number('Fase', 'Abstand der Fase von der Kante in mm (0.1 - 50):',
                                 initialvalue=self.selr_r, minvalue=0.1, maxvalue=50.0)
        else:
            v = self._ask_number('Radius', 'Rundungsradius in mm (0.1 - 50):',
                                 initialvalue=self.selr_r, minvalue=0.1, maxvalue=50.0)
        if v:
            self._selr_set_radius(v)

    def _selr_kind_show(self):
        """Menue an die Art anpassen: bei der Fase heisst das Mass 'Abstand' (von der Kante, auf beiden Flaechen), die
        Feinheit entfaellt (eine Fase hat keine)."""
        fase = self.selr_kind == 'c'
        for idx, rv in self._selr_r_idx:
            self._selr_menu.entryconfigure(idx, label=('Abstand %s mm' if fase else 'Radius %s mm') % rv)
        self._selr_menu.entryconfigure(self._selr_r_own, label='Abstand: Eigene Angabe …' if fase else 'Radius: Eigene Angabe …')
        for idx in self._selr_st_idx:
            self._selr_menu.entryconfigure(idx, state='disabled' if fase else 'normal')

    def _selr_kind_changed(self):
        self.selr_kind = 'c' if self.selr_kind_var.get() == 'c' else 'r'
        self._selr_kind_show()
        self._selr_hint()

    def _selr_set_kind(self, kind):
        """Art des selektiven Glaettens setzen: 'r' = Abrundung, 'c' = Fase (auch fuer Tests und Fernsteuerung)."""
        self.selr_kind_var.set('c' if kind == 'c' else 'r')
        self._selr_kind_changed()

    def _selr_set_steps(self, n):
        self.selr_steps = max(1, min(32, int(n)))
        self.selr_steps_var.set(str(self.selr_steps))
        self._selr_hint()

    def _selr_custom_steps(self):
        v = self._ask_number('Feinheit', 'Schritte der Rundung (1 - 32, mehr = feiner):', integer=True,
                             initialvalue=self.selr_steps, minvalue=1, maxvalue=32)
        if v:
            self._selr_set_steps(v)

    # Modus -> (ab welchem Knick eine Kante erkannt wird [Grad], Menuetext, Klick waehlt eine Kette entlang der Rundung)
    SELR_DETECT = {'gerade': (45.0, 'Gerade Kanten', False),
                   'gebogen': (45.0, 'Gebogene Kanten', True),
                   'rund': (8.0, 'Runde Kanten', True)}

    def _selr_thr_deg(self):
        """Schwelle der Kantenerkennung (Grad) aus dem Modus: Gerade/Gebogene Kanten = deutliche Knicke ab 45 Grad,
        Runde Kanten = auch feine Facetten runder Flaechen (ab 8 Grad)."""
        return max(0.5, min(179.0, self.selr_thr * 1.8))     # selr_thr wird vom Modus gesetzt (Grad / 1.8)

    def _selr_chain(self, edges, i):
        """Welche Kanten ein Klick waehlt: 'Gerade Kanten' = nur diese eine (gerade) Kante, sonst die Kette entlang der Rundung."""
        from . import fillet2
        if not self.SELR_DETECT.get(getattr(self, 'selr_detect', 'gebogen'), self.SELR_DETECT['gebogen'])[2]:
            # 'Gerade Kanten': nur Kanten auf derselben Geraden (kleine Umwege nur, wenn sie auf die Gerade zurueckfuehren)
            return fillet2.pick_chain_straight(edges, i)
        # intelligente Kette (Richtung stetig, aehnlicher Knick) - vereinigt mit der bisherigen (Lochraender, Verzweigungen)
        # (31 Grad: auch grob geteilte Boegen - 12 Stuecke je Umlauf - werden ganz mitgenommen, nicht nur ihre ersten Stuecke)
        return sorted(set(fillet2.pick_chain_smooth(edges, i, max_turn=31.0)) | set(fillet2.pick_chain(edges, i)))

    def _selr_rand(self, bs, j):
        """Kette der Kante j des Ausgangsnetzes, auch um Ecken herum, die schon rund sind -> (Kanten, Ecken) (fillet2.pick_ecken)"""
        from . import fillet2
        det = self.SELR_DETECT.get(getattr(self, 'selr_detect', 'gebogen'), self.SELR_DETECT['gebogen'])
        if not det[2] or not bs['chosen']:                  # 'Gerade Kanten': nie um eine Ecke
            return set(self._selr_chain(bs['edges'], j)), []
        return fillet2.pick_ecken(bs['edges'], j, bs['chosen'], lambda k: self._selr_chain(bs['edges'], k))

    def _selr_pick(self, s, i):
        """Klick auf die Kante i des gezeigten Netzes -> (gewaehlte Kanten des scharfen Ausgangsnetzes, dieselben im gezeigten Netz).
        Die Kette wird am AUSGANGSNETZ gebildet (seit 0.168.0): am schon gerundeten liefe sie ueber den Bogen der letzten Rundung in die
        naechste Ecke hinein oder braeche an zusammengefassten Randstuecken ab. Schon gerundete Kanten behalten ihren Radius.
        Ueber schon gerundete Ecken eines Randes geht es weiter (_selr_rand); die Boegen dort gehoeren zur Anzeige und sind anklickbar."""
        from . import fillet2
        bs = s['base']
        if s['edges'] is bs['edges']:
            c = self._selr_chain(bs['edges'], i)
            return set(c), c
        k = s.get('pick')                                   # (die Maus fragt fuer dieselbe Kante immer wieder)
        if k is not None and k[0] is s['edges'] and k[1] == i and k[2] == (self.selr_detect, len(bs['chosen'])):
            return k[3]
        valid, bogen = s.get('valid_e'), s.get('bogen') or {}
        mapped, zeig = set(), set()
        if valid is None or valid[i]:
            for j in [bogen[i][0]] if i in bogen else [j for m_ in fillet2.map_each(bs['edges'], s['edges'], [i]) for j in m_]:
                if j not in mapped:
                    mapped |= self._selr_rand(bs, j)[0]
        mapped = {j for j in mapped if j not in bs['chosen']}
        if mapped:
            cur = [q for q in range(len(s['edges'])) if (valid is None or valid[q]) and q not in bogen]
            zeig = {q for q, m_ in zip(cur, fillet2.map_each([bs['edges'][j] for j in sorted(mapped)], s['edges'], cur)) if m_}
            zeig |= {q for q, (a, b) in bogen.items() if a in mapped and b in mapped}
        s['pick'] = (s['edges'], i, (self.selr_detect, len(bs['chosen'])), (mapped, sorted(zeig) or [i]))
        return s['pick'][3]

    def _selr_boegen(self, s):
        """Boegen im Rand ebener Flaechen, die eine gerundete Querkante hinterlassen hat: {Kante des gezeigten Netzes: (Kante davor, Kante
        danach)} im Ausgangsnetz. Laeuft der Rand dort weiter, waehlt ein Klick auf den Bogen dasselbe wie einer daneben - sind die Ecken
        ganz rund (Quader mit halber Breite als Radius), besteht der Rand nur noch aus Boegen."""
        import numpy as _np
        bs, E = s['base'], s['edges']
        aus = {}
        if not bs['chosen'] or not E:
            return aus
        B = bs['edges']
        an = {}
        for j, e in enumerate(B):
            for Q in (e['C0'], e['C1']):
                an.setdefault((round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)), []).append(j)
        quer = {k for k, l_ in an.items() if any(j in bs['chosen'] for j in l_) and sum(j not in bs['chosen'] for j in l_) >= 2}
        if not quer or len(quer) > 2000:
            return aus
        C = _np.asarray([(e['C0'], e['C1']) for e in E], dtype=_np.float64)
        N = _np.asarray([(e['n1'], e['n2']) for e in E], dtype=_np.float64)
        frei = ~_np.asarray(s['valid_e'], dtype=bool)
        fertig = set()
        for k in quer:
            for j in an[k]:
                if j in bs['chosen'] or j in fertig:
                    continue
                kanten, ecken = self._selr_rand(bs, j)
                fertig |= kanten
                for V, n, c, a, b in ecken:
                    V, n = _np.asarray(V, dtype=_np.float64), _np.asarray(n, dtype=_np.float64)
                    r_ = float(bs['chosen'][c][0]) * math.tan(min(B[c]['phi'], 3.05) / 2.0)
                    dc = B[c]['dc']
                    r_ /= max(0.1, min(math.sqrt(max(0.0, 1.0 - sum(x * y for x, y in zip(dc, B[q]['dc'])) ** 2)) for q in (a, b)))
                    W = C - V
                    m = frei & (_np.abs(W @ n) < 0.02).all(1) & (_np.linalg.norm(W, axis=2) < 1.01 * r_ + 0.02).all(1) & ((N @ n) > 0.999).any(1)
                    for q in _np.flatnonzero(m).tolist():
                        aus[q] = (a, b)
        return aus

    def _selr_set_detect(self, key):
        if key not in self.SELR_DETECT:
            return
        self.selr_detect = key
        self.selr_detect_var.set(key)
        self._selr_set_thr(self.SELR_DETECT[key][0] / 1.8)

    def _selr_set_thr(self, pct):
        self.selr_thr = max(0.0, min(100.0, float(pct)))
        if self.selr:
            mode = self.selr['mode']
            self._selr_exit()
            self.cmd_selr_start(mode)
        else:
            self._selr_hint()

    def _selr_custom_thr(self):
        v = self._ask_number('Kantenerkennung', 'Schwelle in Prozent (0 = auch glatte Kanten, 100 = nur volle Umkehr):',
                             initialvalue=self.selr_thr, minvalue=0.0, maxvalue=100.0)
        if v is not None:
            self._selr_set_thr(v)

    def _selr_alive(self):
        """Der Modus gilt nur, solange sein Objekt noch existiert (Loeschen/Undo/Ersetzen -> beenden, keine Geisterkanten)."""
        s = self.selr
        if s is None:
            return False
        if not any(q is s['obj'] for q in self.objs) or not any(q is s['obj'] for q in self.sel):
            self._selr_exit()
            return False
        return True

    def _selr_mode_changed(self):
        self.selr_mode = self.selr_mode_var.get()
        if self.selr:
            self.selr['mode'] = self.selr_mode
            self.selr['hover'] = None
            self.request_redraw()
        self._selr_hint()

    def _selr_hint(self):
        what = 'eine Kante' if self.selr_mode == 'edge' else 'eine Ecke'
        mode = 'Kante' if self.selr_mode == 'edge' else 'Ecke'
        if self.selr_kind == 'c':
            if self.selr:
                self.hint('Selektives Gl\u00e4tten AN (%s, Fase %s mm): %s anklicken. Esc/Button = aus' % (mode, fmt(self.selr_r), what))
            else:
                self.hint('Selektives Gl\u00e4tten: %s, Fase %s mm (Button einschalten)' % (mode, fmt(self.selr_r)))
            return
        if self.selr:
            self.hint('Selektives Gl\u00e4tten AN (%s, Radius %s mm, %d Schritte): %s anklicken. Esc/Button = aus' % (
                mode, fmt(self.selr_r), self.selr_steps, what))
        else:
            self.hint('Selektives Gl\u00e4tten: %s, Radius %s mm, %d Schritte (Button einschalten)' % (
                mode, fmt(self.selr_r), self.selr_steps))

    def _selr_menu_toggle(self):
        if self.selr_on_var.get():
            if not self.selr:
                self.cmd_selr_start(self.selr_mode)
            if not self.selr:
                self.selr_on_var.set(False)
                self._selr_start_info()
        elif self.selr:
            self._selr_exit()

    def cmd_selr_toggle(self):
        if self.selr:
            self._selr_exit()
        else:
            self.cmd_selr_start(self.selr_mode)
            self._selr_start_info()

    def _selr_start_info(self):
        """Liess sich der Modus nicht einschalten: der Grund auch als Karte am Mauszeiger (0.171.0)"""
        if self.selr is None and self._hint_de:
            from . import blase
            blase.zeige(self, 'Selektives Glätten geht hier noch nicht', self._hint_de)

    SELR_EDGE_MAX = 40000         # so viele Kanten vertraegt die Suche unter der Maus (Schrauben, Zahnraeder: um 20000)
    SELR_POLY_MAX = 80000         # Netze bis hier (z. B. nach dem Deformer); je Klick einige Sekunden

    def cmd_selr_start(self, mode):
        from . import fillet
        self._hint_de = ''
        self.selr_mode = mode
        if len(self.sel) != 1 or self.sel[0].locked:
            self.hint('Selektives Gl\u00e4tten: erst genau ein (nicht gesperrtes) Objekt ausw\u00e4hlen')
            return
        o = self.sel[0]
        if o.params.get('offs'):
            # Toleranz (hc.offset) gilt fuer das fertige Objekt; die Rundungswege bauen das Netz neu - dabei ginge sie verloren
            self.hint('Selektives Glätten: Dieses Objekt hat eine Toleranz. Klicke erst auf „Zurücksetzen“ (unter der Toleranz), glätte die '
                      'Kanten und drücke danach wieder +.')
            return
        polys = sc.world_cpolys(o)
        if len(polys) > self.SELR_POLY_MAX:
            self.hint('Objekt hat zu viele Fl\u00e4chen (%d) f\u00fcr die selektive Rundung' % len(polys))
            return
        thr = self._selr_thr_deg()
        self.configure(cursor='watch')
        self.update_idletasks()
        try:
            edges = fillet.find_sharp_edges(polys, thr)
        finally:
            self.configure(cursor='')
        if len(edges) > self.SELR_EDGE_MAX:
            self.hint('Zu viele Kanten (%d) - Kantenerkennung (Schwelle) erh\u00f6hen' % len(edges))
            return
        # (seit 0.105.1: ein rundum gerundetes Objekt hat keine scharfe Kante mehr, kennt aber seine gerundeten Kanten als
        # Merkmal - es bleibt bearbeitbar)
        if not edges and not ((o.params.get('rnd') or o.params.get('rnda') or getattr(o, 'sel_base', None)) and o.kind != 'group'):
            self.hint('Keine Kanten gefunden (Kantenerkennung "%s" erkennt Kanten ab ~%d° Knick) - z. B. "Runde Kanten" w\u00e4hlen' % (self.SELR_DETECT[self.selr_detect][1], round(thr)))
            return
        # Ausgangsnetz: bei einem schon selektiv gerundeten Objekt (gleiche Lage/Groesse) wird mit dem scharfen Netz und
        # der bisherigen Auswahl weitergerechnet - auch nach Undo/Redo; gespeichert wird das im Projekt (round_save)
        from . import roundfeat, roundsave
        sb = getattr(o, 'sel_base', None)
        bs = roundsave.basis(o, sb, thr) if sb else None     # (auch nach Oeffnen, Verschieben, Drehen und mit anderer Kantenerkennung)
        fase_ = bool(o.params.get('rnda')) and int(o.params['rnda'][1]) <= 0          # gefaste Grundform (Schritte 0)
        if bs is None and (o.params.get('rnd') or o.params.get('rnda')) and roundfeat.model_type(o) and not fase_:
            # Rundung als Merkmal: mit der scharfen Grundform und den gespeicherten Kanten weiterarbeiten
            src = o.clone()
            src.params = roundfeat._plain(o.params)
            src.touch()
            sp = sc.world_cpolys(src)
            se = fillet.find_sharp_edges(sp, thr)
            ch0 = roundfeat.chosen_of(o, se)
            bs = dict(polys=sp, edges=se, chosen=ch0, corners={}, thr=thr, order=[('e', j) for j in ch0])
        if bs is None:
            bs = dict(polys=polys, edges=edges, chosen={}, corners={}, thr=thr, order=[], quelle=o)
            try:                                            # laesst sich das Objekt exakt nachbauen (hc.brep)? dann die Quelle merken
                from . import brep
                if (o.kind == 'group' or roundfeat.model_type(o) is None or fase_) and brep.available() and brep.can_shape(o):
                    bs['bsrc'] = o.clone()
                    brep.warm()
            except Exception:  # noqa
                pass
        if bs.get('bsrc') is None and len(polys) <= 12000:  # (Netz: OpenCascade hilft an schweren Ecken, _selr_netzkern - schon starten)
            try:
                from . import brep
                brep.warm()
            except Exception:  # noqa
                pass
        self.selr = dict(mode=mode, obj=o, polys=polys, edges=edges, hover=None, base=bs)
        self._selr_calc_valid()
        self.b_selr.set_active(True)
        self.b_selr.configure(text='Selektives Glätten ▾')
        self.selr_on_var.set(True)
        self._selr_hint()
        self.request_redraw()

    def _selr_calc_valid(self):
        """Nur Kanten/Ecken, die noch zum scharfen Ausgangsnetz gehoeren, sind waehlbar (schon gerundete Bereiche nicht)."""
        from . import fillet2
        s = self.selr
        bs = s['base']
        if not bs['chosen'] and not bs['corners']:
            s['valid_e'], s['valid_c'], s['virt_c'], s['bogen'] = None, None, [], {}
            return
        s['valid_e'] = fillet2.on_base(bs['edges'], s['edges'])
        s['bogen'] = self._selr_boegen(s)
        for q in s['bogen']:
            s['valid_e'][q] = True
        for q in self._selr_stirn(s):
            s['valid_e'][q] = True

        def vcount(edges):
            c = {}
            for e in edges:
                for Q in (e['C0'], e['C1']):
                    k = (round(Q[0], 3), round(Q[1], 3), round(Q[2], 3))
                    c[k] = c.get(k, 0) + 1
            return c
        cur, base = vcount(s['edges']), vcount(bs['edges'])
        rmax = max([self.selr_r] + [v[0] for v in bs['chosen'].values()] + [v[0] for v in bs['corners'].values()])
        bcorn = [k for k, v in base.items() if v == 3]
        vc = set()
        ck = [k for k, v in cur.items() if v >= 3]
        if ck and bcorn:                                    # (Suchbaum: bei Schrauben und Zahnraedern sind es Tausende Ecken)
            from scipy.spatial import cKDTree
            dd = cKDTree(bcorn).query(ck, distance_upper_bound=2.5 * rmax + 1e-3)[0]
            vc = {(round(k[0], 2), round(k[1], 2), round(k[2], 2)) for k, d_ in zip(ck, dd.tolist()) if d_ < 2.5 * rmax + 1e-3}
        s['valid_c'] = vc
        # Ecken, deren Eckpunkt durch eine gerundete Nachbarkante verschwunden ist, bleiben als Punkt am alten Ort waehlbar
        inc = {}
        for idx, e in enumerate(bs['edges']):
            for Q in (e['C0'], e['C1']):
                inc.setdefault((round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)), []).append(idx)
        virt = []
        for k, lst in inc.items():
            if len(lst) == 3 and k not in bs['corners'] and any(j in bs['chosen'] for j in lst):
                virt.append((k, bs['edges'][lst[0]]))
        s['virt_c'] = virt
        for k, e in virt:
            vc.add((round(k[0], 2), round(k[1], 2), round(k[2], 2)))

    def _selr_exit(self):
        if self.selr:
            self.selr = None
            from . import blase
            blase.zu(self)
            self.b_selr.set_active(False)
            self.b_selr.configure(text='Selektives Glätten ▾')
            self.selr_on_var.set(False)
            self.hint('Selektives Gl\u00e4tten ausgeschaltet')
            self.request_redraw()

    def _selr_visible(self, e, P):
        eye = self.cam.eye
        v = (P[0] - eye[0], P[1] - eye[1], P[2] - eye[2])
        return any(n[0] * v[0] + n[1] * v[1] + n[2] * v[2] < 0 for n in (e['n1'], e['n2']))

    def _selr_find(self, x, y):
        """-> ('edge', Index) | ('corner', Punkt) | None, je nach Modus der Kante/Ecke unter der Maus."""
        s, cam = self.selr, self.cam
        edges = s['edges']
        if s['mode'] == 'edge':
            # als Feldrechnung: bei Tausenden Kanten ruckelte die Maus
            import numpy as _np
            ar = s.get('arr')
            if ar is None or ar[0] is not edges:
                ar = s['arr'] = (edges, _np.asarray([(e['C0'], e['C1'], e['n1'], e['n2']) for e in edges], dtype=_np.float64).reshape(-1, 4, 3))
            Q = ar[1]
            if not len(Q):
                return None
            eye = _np.asarray(cam.eye, dtype=_np.float64)
            v = Q[:, 0] - eye
            ok = ((Q[:, 2] * v).sum(1) < 0) | ((Q[:, 3] * v).sum(1) < 0)         # wie _selr_visible
            if '_selr_visible' in vars(self):               # (in Tests ersetzt: dann gilt die Ersetzung)
                ok = _np.asarray([bool(self._selr_visible(e, e['C0'])) for e in edges])
            ve = s.get('valid_e')
            if ve is not None:
                ok &= _np.asarray(ve, dtype=bool)
            W = (Q[:, :2] - eye) @ _np.asarray((cam.r, cam.u, cam.f), dtype=_np.float64).T
            z = W[..., 2]
            ok &= (z >= cam.near).all(1)
            k_ = _np.full(z.shape, cam.ok) if cam.ortho else cam.k / _np.where(_np.abs(z) > 1e-9, z, 1e-9)
            S = _np.stack([cam.w / 2 + W[..., 0] * k_, cam.h / 2 - W[..., 1] * k_], 2)
            d_ = S[:, 1] - S[:, 0]
            l2 = (d_ * d_).sum(1)
            t_ = _np.clip(((x - S[:, 0, 0]) * d_[:, 0] + (y - S[:, 0, 1]) * d_[:, 1]) / _np.where(l2 < 1e-9, 1.0, l2), 0.0, 1.0)
            t_ = _np.where(l2 < 1e-9, 0.0, t_)
            dd = _np.where(ok, _np.hypot(x - (S[:, 0, 0] + d_[:, 0] * t_), y - (S[:, 0, 1] + d_[:, 1] * t_)), _np.inf)
            best = int(dd.argmin())
            if not dd[best] < 9.0:
                best = None
            return ('edge', best) if best is not None else None
        best, bd = None, 13.0
        seen = {}
        for e in edges:
            for P in (e['C0'], e['C1']):
                k = (round(P[0], 2), round(P[1], 2), round(P[2], 2))
                seen.setdefault(k, [P, 0, e])
                seen[k][1] += 1
        for k3, e_ in s.get('virt_c') or []:
            k2 = (round(k3[0], 2), round(k3[1], 2), round(k3[2], 2))
            seen.setdefault(k2, [k3, 3, e_])
            seen[k2][1] = max(seen[k2][1], 3)
        vcs = s.get('valid_c')
        for k, (P, cnt, e) in seen.items():
            if cnt < 3 or not self._selr_visible(e, P):
                continue
            if vcs is not None and k not in vcs:
                continue
            pr = cam.project(P)
            if not pr:
                continue
            d = math.hypot(x - pr[0], y - pr[1])
            if d < bd:
                best, bd = P, d
        return ('corner', best) if best is not None else None

    def _selr_hover(self, e):
        if not self._selr_alive():
            return
        s = self.selr
        h = self._selr_find(e.x, e.y)
        if h and h[0] == 'edge':
            h = ('edge', self._selr_pick(s, h[1])[1])
        if h != s['hover']:
            s['hover'] = h
            self.request_redraw()
        self.canvas.configure(cursor='hand2' if h else 'arrow')

    def _selr_press(self, e):
        """Klick auf eine Kante oder Ecke. Geht es nicht (oder nur kleiner), erklaert das eine freundliche Karte an der Klickstelle
        (hc.blase, seit 0.171.0) - die Zeile unten links allein wurde uebersehen."""
        from . import blase
        blase.zu(self)
        self._selr_note = None
        self._hint_de = ''
        vor = self.selr['obj'] if self.selr else None
        if not self._selr_rechnet(lambda: self._selr_klick(e)):
            return
        if self.selr and self.selr['obj'] is not vor and self.selr['base'].get('enden'):
            self._selr_enden_nach()
        note, s = self._selr_note, self._hint_de
        if note is None and self.selr and any(t in s for t in (' begrenzt', 'örtlich kleiner', 'blieben scharf')):
            note = ('Gerundet, aber etwas kleiner' if self.selr_kind != 'c' else 'Gefast, aber etwas kleiner', s, (), None)
        if note is not None:
            blase.zeige(self, note[0], note[1], note[2], getattr(e, 'x_root', None) or self.canvas.winfo_rootx() + e.x,
                        getattr(e, 'y_root', None) or self.canvas.winfo_rooty() + e.y, note[3])

    def _selr_rechnet(self, fn):
        """fn() ausfuehren. Dauert die Rechnung laenger, laufen unten links Balken und Sekunden mit, „Abbrechen“ und Esc wirken und die Biene
        meldet sich (0.185.2; vorher stand das Fenster so lange still). Kurze Rechnungen merken davon nichts. -> False, wenn abgebrochen"""
        from . import busy
        if busy.active():                                   # Doppelklick waehrend der Rechnung
            return False
        zeigt = []

        def zeige(frac, text, sek):
            if not zeigt:
                if sek < 0.8:
                    return
                zeigt.append(1)
                try:
                    self._prog_box.grab_set()               # Klicks anderswo im Fenster wirken waehrenddessen nicht
                except tk.TclError:
                    pass
            self._busy_show(frac, text or 'Wird gefast ...' if self.selr_kind == 'c' else text or 'Wird abgerundet ...', sek)
        stand = list(self.objs), list(self.sel), dict(self.selr or {}), len(self.undo_stack)
        busy.begin(zeige, cancellable=True)
        try:
            fn()
        except busy.Cancelled:
            if len(self.undo_stack) > stand[3]:             # (kommt nicht vor: abgesetzt wird erst nach der letzten Rechnung)
                self.undo_stack.pop()
                self.objs, self.sel = stand[0], stand[1]
                if self.selr is not None:
                    self.selr.update(stand[2])
            self.configure(cursor='')
            self.request_redraw()
            self.hint('Rundung abgebrochen - alles wie vorher')
            return False
        finally:
            lief = self._hint_de if zeigt else None
            self._busy_end() if zeigt else busy.end()
        if lief and re.search(r' - \d+ s$', lief):          # nichts gemeldet: die Zeile der Rechnung nicht stehen lassen
            self.hint('')
        return True

    def _selr_sag(self, hint, titel, text='', tipps=(), ms=None):
        """Klick abgelehnt: kurze Zeile unten links (hint) und die Karte an der Klickstelle (_selr_press zeigt sie)."""
        self.hint(hint)
        self._selr_note = (titel, text, tuple(tipps), ms)

    def _selr_nein(self, hint, r, probe=None, text=None, tipps=None):
        """Runden/Fasen ging an dieser Stelle nicht: was los ist und was jetzt hilft. probe = (bs, neue Auswahl, angeklickte Kanten,
        Kante des gezeigten Netzes): damit wird nur geraten, was hier wirklich geht (_selr_rat)."""
        fase, ecke = self.selr_kind == 'c', self.selr_mode != 'edge'
        titel = ('Diese Ecke lässt sich so leider nicht fasen' if fase else 'Diese Ecke lässt sich so leider nicht runden') if ecke else (
            'Diese Kante lässt sich so leider nicht fasen' if fase else 'Diese Kante lässt sich so leider nicht runden')
        if text is None:
            text = ('Mit %s mm wird die Fase hier nicht sauber. Am Modell ist nichts verändert.' if fase else
                    'Mit %s mm wird die Rundung hier nicht sauber. Am Modell ist nichts verändert.') % fmt_de(r)
        if tipps is None:
            if probe is not None:
                tipps = self._selr_rat(r, *probe)
            else:
                tipps = [('Eine kleinere Fase probieren, zum Beispiel %s mm' if fase else
                          'Einen kleineren Radius probieren, zum Beispiel %s mm') % fmt_de(round(r / 2.0, 2 if r < 1 else 1))] if r >= 0.2 else []
        self._selr_sag(hint, titel, text, tipps)

    def _selr_rat(self, r, bs, ch, mapped, i):
        """Was geht an dieser Stelle? Mit den schnellen Wegen wirklich ausprobiert (hoechstens RAT_S Sekunden), geraten wird nichts:
        ein kleineres Mass, die geraden Stuecke einzeln, sonst eine Fase. -> Liste der Tipps"""
        tipps, t_end = [], time.perf_counter() + self.RAT_S
        fase = self.selr_kind == 'c'
        st = next((int(ch[j][1]) for j in mapped if j in ch), 8)
        if len(bs['polys']) > 50000:                        # (eine Probe allein dauerte laenger als RAT_S)
            return tipps
        self.configure(cursor='watch')
        try:
            for f in (0.6, 0.4, 0.2, 0.1):
                q = round(r * f, 2 if r < 2 else 1)
                if q < 0.05 or time.perf_counter() > t_end:
                    break
                if self._selr_geht(bs, dict(ch) | {j: (q, st) for j in mapped}, q):
                    tipps.append(('Eine Fase mit %s mm klappt an dieser Stelle' if fase else 'Ein Radius von %s mm klappt an dieser Stelle') % fmt_de(q))
                    break
            if len(mapped) > 1 and self.selr_detect != 'gerade' and time.perf_counter() < t_end:
                alt = self.selr_detect
                self.selr_detect = 'gerade'
                try:
                    einz = self._selr_pick(self.selr, i)[0]
                finally:
                    self.selr_detect = alt
                if einz and set(einz) < set(mapped) and self._selr_geht(bs, dict(bs['chosen']) | {j: (r, st) for j in einz}, r):
                    tipps.append('Im Menü „Selektives Glätten“ die „Kantenerkennung: Gerade Kanten“ wählen und die Stücke '
                                 'einzeln anklicken')
            if not tipps and not fase and time.perf_counter() < t_end and self._selr_geht(bs, dict(ch) | {j: (r, 0) for j in mapped}, r):
                tipps.append('Eine Fase mit %s mm klappt an dieser Stelle' % fmt_de(r))
        except Exception as ex:   # noqa - der Rat ist nur eine Zugabe
            print('Rat beim Runden:', ex, file=sys.stderr)
        finally:
            self.configure(cursor='')
        return tipps

    RAT_S = 4.0                                             # so lange sucht _selr_rat hoechstens

    NETZ_S = 12.0                                           # Zeitgrenze fuer OpenCascade am Netz (_selr_ebenen)

    def _selr_netzkern(self, bs, ch, r):
        """OpenCascade am Koerper aus den ebenen Flaechen des Netzes (verschiedene Radien an einer Ecke, Ecken mit vier und mehr Kanten),
        dieselbe Guetepruefung -> (Dreiecke, info) oder None"""
        if bs.get('bsrc') is not None or self._selr_curved(bs, ch):
            return None
        import numpy as _np
        from . import brep
        want = [tuple(e['C0']) + tuple(e['C1']) + (float(v[0]), 1.0 if int(v[1]) <= 0 else 0.0)
                for e, v in ((bs['edges'][j], v) for j, v in ch.items() if j < len(bs['edges']))]
        self.hint('Wird gefast ...' if self.selr_kind == 'c' else 'Wird abgerundet ...')
        self.update_idletasks()
        T1, info = brep.netz_job(self._selr_tri(bs), want, int(max(v[1] for v in ch.values())), self.NETZ_S)
        if T1 is None or not info.get('full') or info.get('miss') or not self._selr_ok(bs, ch, T1, r):
            return None
        from . import ballround                             # (sein Netz ist zehnmal so fein wie noetig: jeder weitere Schritt wuerde langsamer)
        M = ballround.from_tris(T1)
        if M is not None and hasattr(M, 'simplify'):
            m = M.simplify(0.0004 * float(r)).to_mesh()
            T2 = _np.asarray(m.vert_properties, dtype=_np.float64)[:, :3][_np.asarray(m.tri_verts)]
            q = self._selr_q
            if len(T2) < 0.95 * len(T1) and self._selr_ok(bs, ch, T2, r):
                T1 = T2
            self._selr_q = q
        return T1, dict(limited=False, eff={})

    def _selr_ebenen(self, bs, ch):
        """Die Versuche des Ebenen-Wegs der Reihe nach -> (Dreiecke oder None, info): alles zusammen, als Schicht (Buchstabe auf einem Schild,
        Tasche, Sockel im Umriss), zuletzt die Pfostenkante neben einer Oeffnung erst nach Fuss und Rand"""
        from . import planefillet
        T0, st = self._selr_tri(bs), self._selr_stumpf(bs, ch)
        frueh = planefillet.staffel_zuerst(bs['edges'], ch)
        if frueh:
            yield planefillet.gestaffelt(T0, bs['edges'], ch, st, bs['thr'])
        for lagen in (False, True):
            T1, info = planefillet.round_edges(T0, bs['edges'], ch, lagen, st)
            yield T1, info
            if info.get('umriss') and not info.get('nochmal'):
                break
        if not frueh:
            yield planefillet.gestaffelt(T0, bs['edges'], ch, st, bs['thr'])

    ALT_S = 8.0                                             # Zeitgrenze des Netzverfahrens (fillet2) als letzter Versuch

    def _selr_frist(self, sek, weiter=None):
        """Fortschrittsmelder fuer hc.fillet2, der die Rechnung nach sek Sekunden abbricht (TimeoutError)"""
        from . import busy
        t = time.perf_counter() + sek

        def melde(i, n):
            if time.perf_counter() > t:
                raise TimeoutError()
            if weiter is not None:
                weiter(i, n)
            elif busy.tick():
                raise busy.Cancelled()
        return melde

    def _selr_geht(self, bs, ch, r):
        """Liesse sich die Auswahl ch sauber runden? Nur die schnellen Wege (Ebenen, bevel2) mit derselben Guetepruefung; aendert nichts."""
        from . import fillet, fillet2
        for T1, info in self._selr_ebenen(bs, ch):
            if T1 is not None and not info.get('limited') and self._selr_ok(bs, ch, T1, r, info.get('eff') or None, bogen=info.get('bogen')):
                return True
        if any(int(v[1]) <= 0 for v in ch.values()):
            return False
        if getattr(self, '_selr_alt_s', 0.0) > 1.0:           # (das Netzverfahren braucht an diesem Teil lange: fuer einen Rat zu lange)
            return False
        try:
            res = fillet2.round_items(bs['polys'], bs['edges'], ch, {}, progress=self._selr_frist(2.0))
        except TimeoutError:
            return False
        return res is not None and float(fillet.LAST.get('r', r)) >= 0.99 * r and self._round_result_ok(bs['polys'], res[0]) \
            and self._selr_ok(bs, ch, res[0], r)

    def _selr_stirn(self, s):
        """Stirnkanten stumpf endender Rundungen im gezeigten Netz (hc.auslauf): kurz, gerade, vom Ende einer gerundeten Kante aus quer
        zu ihr und so lang wie ihr Radius. Sie gehoeren zu keiner Kante des scharfen Netzes, bleiben aber anklickbar. -> {Index}"""
        bs, aus = s['base'], set()
        enden = {}
        for j, v in bs['chosen'].items():
            e = bs['edges'][j]
            for Q in (e['C0'], e['C1']):
                enden.setdefault((round(Q[0], 2), round(Q[1], 2), round(Q[2], 2)), []).append((e, float(v[0])))
        for q, e in enumerate(s['edges']):
            if s['valid_e'][q]:
                continue
            for Q in (e['C0'], e['C1']):
                for f, r_ in enden.get((round(Q[0], 2), round(Q[1], 2), round(Q[2], 2)), ()):
                    if abs(sum(x * y for x, y in zip(e['dc'], f['dc']))) < 0.01 and abs(math.dist(e['C0'], e['C1']) - r_) < 0.02 * r_ + 2e-3:
                        aus.add(q)
        return aus

    def _selr_ersatz(self, o, T1):
        """Neues Netz (Welt) als Objekt mit Farbe, Name und Kennung von o"""
        import numpy as _np
        cols = None
        T0, C0 = sc.world_tri_array(o)[:2]
        names = list(dict.fromkeys(C0)) if C0 is not None and not isinstance(C0, str) else []
        if len(names) > 1 and not o.recolor:
            from . import ballround
            nr = {c: i for i, c in enumerate(names)}
            ci = ballround.colors_for(T1, _np.asarray(T0, dtype=_np.float64).reshape(-1, 3, 3), _np.asarray([nr[c] for c in C0], dtype=_np.int64))
            cols = [names[i] or o.color for i in ci.tolist()]
        m = sc.mesh_from_array(T1, o.color, o.name, cols)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        return m

    def _selr_nimm(self, o, s, m, nb):
        """m an die Stelle von o setzen; nb = Ausgangsnetz mit Auswahl, mit dem weitergerechnet wird"""
        from . import fillet
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'], s['base'], self.sel = m, nb, [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], nb['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        self.request_redraw()

    def _selr_ende(self, o, s, bs, i, r):
        """Klick auf die kleine Stirnkante, an der eine Rundung stumpf endet (seit 0.172.0): einzeln laesst sie sich nicht runden (an
        ihrer Spitze ist die Wand null Millimeter hoch, das Ergebnis stand als Klotz ueber). Die Rundung daneben laeuft mit ihrem eigenen
        Mass um den Eckpunkt herum weiter, die Stirnkante verschwindet (hc.auslauf). -> True, wenn der Klick damit erledigt ist"""
        from . import auslauf
        import numpy as _np
        e = s['edges'][i]
        lg = math.dist(e['C0'], e['C1'])
        if lg > max(3.0 * r, 1.0) * 1.001:                   # (grosse Form, keine Rundung: dort eine normale Rundung versuchen)
            return False
        T = _np.asarray(sc.world_tri_array(o)[0], dtype=_np.float64).reshape(-1, 3, 3)
        z = auslauf.finde(T, e['C0'], e['C1'], e['n1'], e['n2'])
        if z is None:
            return False
        T1 = auslauf.anwenden(T, z)
        fase = z['n'] == 1
        if T1 is None:
            self._selr_sag('Dieses kleine Stück ist das Ende der Rundung daneben - dort ist kein Platz für einen runden Auslauf',
                           'Dieses kleine Stück gehört zur Rundung daneben',
                           'Einzeln lässt es sich nicht sauber runden, und für einen runden Auslauf ist hier kein Platz. '
                           'Am Modell ist nichts verändert.')
            return True
        self.push_undo()
        m = self._selr_ersatz(o, T1)
        nb = dict(bs)
        if not bs['chosen'] and not bs['corners']:           # altes Teil: gleich den scharfen Koerper dazu suchen (kleines round_save)
            from . import rueckbau
            cols = [p.col for p in bs['polys'] for _i in range(1, len(p.v) - 1)]
            nb = rueckbau.basis(T, [e['C0'], e['C1']], bs['thr'], cols if len(cols) == len(T) else o.color)
        if nb is not None:
            P = tuple(float(x) for x in z['P'])
            nb['stumpf'] = [q for q in nb.get('stumpf') or () if math.dist(q, P) > 2e-3]
            nb['enden'] = list(nb.get('enden', ())) + [P]
            self._selr_nimm(o, s, m, nb)
        else:
            self.objs = [m if q is o else q for q in self.objs]
            self.sel = [m]
            self._selection_changed()
            self.cmd_selr_start(s['mode'])
        self.hint(('Die Fase läuft am Ende jetzt rund aus (%s mm)' if fase else 'Die Rundung läuft am Ende jetzt rund aus (%s mm)') % fmt(round(z['r'], 2)))
        if abs(z['r'] - r) > 0.01 * r:
            self._selr_note = ('Das Ende läuft jetzt rund aus',
                               ('Dieses kleine Stück gehört zur Fase daneben und hat deshalb ihr Maß bekommen: %s mm.' if fase else
                                'Dieses kleine Stück gehört zur Rundung daneben und hat deshalb ihr Maß bekommen: %s mm.') % fmt_de(round(z['r'], 2)), (), None)
        return True

    def _selr_enden_nach(self):
        """Nach jedem Klick wird vom scharfen Koerper aus neu gerechnet: die rund auslaufenden Enden (_selr_ende) wieder ansetzen"""
        from . import auslauf
        import numpy as _np
        s = self.selr
        o, nb = s['obj'], s['base']
        T = T0 = _np.asarray(sc.world_tri_array(o)[0], dtype=_np.float64).reshape(-1, 3, 3)
        for P in nb['enden']:
            for e in s['edges']:
                if min(math.dist(e['C0'], P), math.dist(e['C1'], P)) < 2e-3 and math.dist(e['C0'], e['C1']) < 60.0:
                    z = auslauf.finde(T, e['C0'], e['C1'], e['n1'], e['n2'])
                    T1 = auslauf.anwenden(T, z) if z is not None else None
                    if T1 is not None:
                        T = T1
                        break
        if T is not T0:
            hint = self._hint_de
            self._selr_nimm(o, s, self._selr_ersatz(o, T), nb)
            self.hint(hint)

    @staticmethod
    def _selr_stumpf(bs, ch):
        """Rundungen, die gerade abgeschnitten enden (hc.rueckbau), bleiben so - ausser es kommt dort eine weitere Kante dazu"""
        E = bs['edges']
        return [P for P in bs.get('stumpf') or () if sum(1 for j in ch if min(math.dist(E[j]['C0'], P), math.dist(E[j]['C1'], P)) < 2e-3) == 1]

    def _selr_frei(self, bs, mapped):
        """Endet die angeklickte Auswahl (ohne tangentiale Fortsetzung) an einer fertigen Rundung oder an der Stirnkante einer stumpf
        endenden? -> Punkte an diesen Rundungen"""
        from . import auslauf, rueckbau
        z = {}
        for j in mapped:
            for Q in (bs['edges'][j]['C0'], bs['edges'][j]['C1']):
                z.setdefault((round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)), []).append(Q)
        alt = {(round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)) for j in bs['chosen'] for Q in (bs['edges'][j]['C0'], bs['edges'][j]['C1'])}
        T0 = self._selr_tri(bs)
        P = [v[0] for k, v in list(z.items())[:64] if len(v) == 1 and k not in alt]
        aus = [p for p in P if rueckbau.grenzt(T0, p)]
        if not aus and len(P) <= 8 and len(T0) <= self.SELR_POLY_MAX:
            for j, e in enumerate(bs['edges']):
                for p, q in ((e['C0'], e['C1']), (e['C1'], e['C0'])):
                    if j not in mapped and any(math.dist(p, x) < 2e-3 for x in P) and rueckbau.grenzt(T0, q) \
                            and auslauf.finde(T0, e['C0'], e['C1'], e['n1'], e['n2']) is not None:
                        aus.append(q)
        return aus

    def _selr_bruch(self, bs, mapped):
        """Ist die Auswahl nur ein Bruchstueck: laeuft die Kante an einem Ende fast gerade weiter, ohne mitgewaehlt zu sein?"""
        E, da = bs['edges'], set(mapped)
        for j in mapped:
            for P, s_ in ((E[j]['C0'], -1.0), (E[j]['C1'], 1.0)):
                for i, e in enumerate(E):
                    if i not in da:
                        for Q, t_ in ((e['C0'], 1.0), (e['C1'], -1.0)):
                            if abs(Q[0] - P[0]) < 2e-3 and math.dist(P, Q) < 2e-3 and s_ * t_ * sum(x * y for x, y in zip(E[j]['dc'], e['dc'])) > 0.8:
                                return True
        return False

    def _selr_sag_spur(self):
        """Ein Stueck vom Rand einer Rundung einzeln zu runden, zerstueckelt es nur weiter: erklaeren statt rechnen"""
        self._selr_sag('Dieses kleine Stück gehört zur Rundung daneben - einzeln lässt es sich nicht sauber runden',
                       'Dieses kleine Stück gehört zur Rundung daneben',
                       'Einzeln lässt es sich nicht sauber runden. Am Modell ist nichts verändert.',
                       ['Im Menü „Selektives Glätten“ die „Kantenerkennung: Runde Kanten“ wählen, dann wird die ganze Kante auf einmal '
                        'gerundet'] if self.selr_detect == 'gerade' else ())

    def _selr_alte(self, o, s, bs, mapped, h, r, steps, nah=()):
        """Fertige Rundungen, an die die angeklickten Kanten stossen, am Netz erkennen und zuruecknehmen (hc.rueckbau, mit Gegenprobe),
        dann alles zusammen vom scharfen Koerper aus neu ansetzen (seit 0.172.0, Idee des Nutzers). -> True, wenn gerundet wurde"""
        import numpy as _np
        from . import rueckbau
        E = bs['edges']
        key = tuple(sorted(mapped))
        if key not in bs.setdefault('_alt', {}):
            P = _np.asarray(nah or [Q for j in mapped for Q in (E[j]['C0'], E[j]['C1'])], dtype=_np.float64)
            P = _np.unique(P.round(6), axis=0)
            T0 = self._selr_tri(bs)
            z = None
            if any(rueckbau.grenzt(T0, p) for p in P[:64]):
                self.configure(cursor='watch')
                self.hint('Die fertige Rundung daneben wird dafür kurz zurückgenommen ...')
                self.update_idletasks()
                try:
                    cols = [p.col for p in bs['polys'] for _i in range(1, len(p.v) - 1)]
                    z = rueckbau.basis(T0, P, bs['thr'], cols if len(cols) == len(T0) else o.color)
                finally:
                    self.configure(cursor='')
            bs['_alt'][key] = z
        b2 = bs['_alt'][key]
        if b2 is None:
            return False
        nr = rueckbau.uebertragen(E, b2['edges'], set(mapped) | set(bs['chosen']))
        if any(j not in nr for j in bs['chosen']):
            return False
        if not any(j in nr for j in mapped):                # am scharfen Koerper gibt es diese Kante gar nicht: nur eine Spur der Rundung
            self._selr_spur = True
            return False
        b2 = dict(b2)
        b2['chosen'] = dict(b2['chosen']) | {nr[j]: v for j, v in bs['chosen'].items()}
        b2['order'] = list(b2['order']) + [('e', nr[j]) for j in bs['chosen'] if ('e', nr[j]) not in b2['order']]
        if bs.get('enden'):
            b2['enden'] = bs['enden']
        neu = [nr[j] for j in mapped if j in nr]
        ch = dict(b2['chosen']) | {j: (r, steps) for j in neu}
        if ch == b2['chosen'] or not self._selr_plane(o, s, b2, ch, {}, b2['order'] + [('e', j) for j in neu if j not in b2['chosen']], h, r):
            return False
        return True

    def _selr_schon(self, r, steps):
        """Klick auf eine Stelle, die schon genau so gerundet oder gefast ist"""
        if self.selr_kind == 'c':
            self._selr_sag('Ist bereits mit diesen Einstellungen (Fase %s mm) gefast' % fmt(r), 'Hier ist schon alles fertig',
                           'Diese Stelle ist bereits mit %s mm gefast.' % fmt_de(r))
        else:
            self._selr_sag('Ist bereits mit diesen Einstellungen (Radius %s mm, %d Schritte) gerundet' % (fmt(r), steps),
                           'Hier ist schon alles fertig', 'Diese Stelle ist bereits mit %s mm gerundet.' % fmt_de(r))

    def _selr_klick(self, e):
        if not self._selr_alive():
            return
        s = self.selr
        h = self._selr_find(e.x, e.y)
        if not h:
            kante = s['mode'] == 'edge'
            self._selr_sag('Keine %s getroffen - n\u00e4her an die Kante bzw. Ecke klicken (Esc = beenden)' % ('Kante' if kante else 'Ecke'),
                           'Keine Kante getroffen' if kante else 'Keine Ecke getroffen',
                           'Klicke etwas näher an die Kante. Sie leuchtet auf, sobald du richtig bist.' if kante else
                           'Klicke etwas näher an die Ecke. Sie leuchtet auf, sobald du richtig bist.', ms=4500)
            return
        from . import fillet, fillet2
        o = s['obj']
        bs = s['base']
        fase = self.selr_kind == 'c'
        steps = 0 if fase else int(max(1, min(32, self.selr_steps)))      # Schritte 0 = Fase (r = Abstand von der Kante)
        r = float(self.selr_r)
        new_ch, new_co = dict(bs['chosen']), dict(bs['corners'])
        new_order = list(bs.get('order', []))
        changed = False
        if h[0] == 'edge':
            if self._selr_ende(o, s, bs, h[1], r):
                return
            mapped = self._selr_pick(s, h[1])[0]
            if not mapped:
                self._selr_nein('Diese Kante geh\u00f6rt zu einer schon gerundeten Stelle - nicht noch einmal w\u00e4hlbar', r,
                                text='Sie gehört zu einer Stelle, die schon gerundet ist.',
                                tipps=['Mit Strg+Z zurückgehen und diese Kante zuerst runden'])
                return
            for j in mapped:
                if new_ch.get(j) != (r, steps):
                    if j not in new_ch:
                        new_order.append(('e', j))
                    new_ch[j] = (r, steps)
                    changed = True
        else:
            P = h[1]
            cnt = {}
            for e_ in bs['edges']:
                for Q in (e_['C0'], e_['C1']):
                    k_ = (round(Q[0], 3), round(Q[1], 3), round(Q[2], 3))
                    cnt[k_] = cnt.get(k_, 0) + 1
            rmax = max([r] + [v[0] for v in new_ch.values()] + [v[0] for v in new_co.values()])
            cand = [k_ for k_, v in cnt.items() if v == 3 and math.dist(k_, P) < 2.5 * rmax + 1e-3]
            if fase:
                # Eckfase: ebener Schnitt durch die Punkte im Abstand r auf den drei Kanten der Ecke (Innenecke: auffuellen)
                if not cand:
                    self._selr_nein('Diese Ecke gehört zu einer schon bearbeiteten Stelle - nicht noch einmal wählbar', r,
                                    text='Sie gehört zu einer Stelle, die schon bearbeitet ist.', tipps=[])
                    return
                Pc = min(cand, key=lambda k_: math.dist(k_, P))
                if new_co.get(Pc) == (r, 0):
                    self._selr_schon(r, steps)
                    return
                co2 = dict(new_co)
                co2[Pc] = (r, 0)
                cn = self._selr_canon(o, bs, new_ch, co2)             # Grundform: Menge aus Kanten und Ecken
                if cn is not None:
                    self._selr_commit(o, s, bs, cn, new_ch, co2, new_order + ([] if Pc in new_co else [('c', Pc)]), h, r)
                    return
                if not self._selr_corner_fase(o, s, bs, Pc, r):
                    self._selr_nein('Diese Ecke lässt sich nicht fasen (Kanten teils innen, teils außen - oder kein Platz für %s mm)' % fmt(r), r)
                return
            if not cand and self._selr_corner_mesh(o, s, P, r, steps):
                return
            if not cand:
                self._selr_nein('Diese Ecke geh\u00f6rt zu einer schon gerundeten Stelle - nicht noch einmal w\u00e4hlbar', r,
                                text='Sie gehört zu einer Stelle, die schon gerundet ist.', tipps=[])
                return
            # Grundformen: Auswahl als Menge - erst alle gewaehlten Kanten genau runden, dann die Kugelecke (wie am rundum
            # gerundeten Koerper). Das Ergebnis haengt nicht von der Reihenfolge der Klicks ab.
            Pc = min(cand, key=lambda k_: math.dist(k_, P))
            if new_co.get(Pc) == (r, steps):
                self._selr_schon(r, steps)
                return
            co2 = dict(new_co)
            co2[Pc] = (r, steps)
            cn = self._selr_canon(o, bs, new_ch, co2)
            if cn is not None:
                self._selr_commit(o, s, bs, cn, new_ch, co2, new_order + ([] if Pc in new_co else [('c', Pc)]), h, r)
                return
            # Netze (STL, verformt, gerundet): Ecke direkt am Netz runden.
            if self._selr_corner_mesh(o, s, P, r, steps):   # alle Objekte: Kugelecke direkt am Netz (Form bleibt erhalten)
                return
            # einspringende Ecke zwischen schon gerundeten Kanten: das Netzverfahren (fillet2) zieht den Uebergang glatt. An einer Ecke
            # mit lauter scharfen Kanten liefert es dagegen eine Delle mit Stufen, an grossen Netzen braucht es Minuten
            da = [j for j, e_ in enumerate(bs['edges']) if min(math.dist(e_['C0'], Pc), math.dist(e_['C1'], Pc)) < 2e-3]
            an = sum(1 for j in da if j in new_ch)
            if da and an == len(da):
                self._selr_sag('Diese Ecke ist schon rund - alle Kanten daran sind bereits abgerundet', 'Hier ist schon alles fertig',
                               'Diese Ecke ist schon rund: Alle Kanten daran sind bereits abgerundet.')
                return
            if an < 2 or len(bs['polys']) > (20000 if len(new_ch) <= 12 else 3000):
                self._selr_nein('Diese Ecke konnte nicht gerundet werden (Radius %s mm zu groß für die Stelle oder '
                                'keine klare Ecke) - kleineren Radius wählen' % fmt(r), r)
                return
            if Pc not in new_co:
                new_order.append(('c', Pc))
            new_co[Pc] = (r, steps)
            changed = True
        if not changed:
            self._selr_schon(r, steps)
            return
        kette = (bs, new_ch, mapped, h[1]) if h[0] == 'edge' and not new_co else None      # (fuer den Rat, falls es nicht geht)
        if new_co:                                               # schon Ecken gewaehlt: Kanten genau, dann die Kugelecken darauf
            cn = self._selr_canon(o, bs, new_ch, new_co)
            if cn is not None:
                self._selr_commit(o, s, bs, cn, new_ch, new_co, new_order, h, r)
                return
        if self._selr_feature(o, bs, new_ch, new_co, new_order, h, r):
            return
        # Gruppen aus Grundformen und hohle Grundformen: die gewaehlten Kanten EXAKT runden (hc.brep) - auch in Nischen und an
        # gebogenen Schnittkanten; ohne Zacken, weil die Rundung die echte Rollkugel-Flaeche ist
        # Kanten am Rand ebener Flaechen (Deckel, Generator-Teile, STL, Ausschnitte): ueber die Hoehenlinien der Flaeche
        # (hc.planefillet) - genau, sofort, auch an duennen Platten und ungleichmaessig geteilten Boegen
        # Reihenfolge (0.171.0): OpenCascade zuerst; rechnet es laenger als ein paar Sekunden, wird der Ebenen-Weg daneben versucht
        # (vorher 40 s bis zur Zeitgrenze, danach ging es in 1 s). Ist es an dieser Auswahl schon gescheitert: Ebenen-Weg zuerst.
        ebene = []

        def eben():
            if not ebene:
                ebene.append(self._selr_plane(o, s, bs, new_ch, new_co, new_order, h, r))
            return ebene[0]
        # Die Kante endet an einer fertigen Rundung, deren scharfer Koerper nicht bekannt ist (altes Projekt, STL): sie zuruecknehmen
        # und zusammen mit der neuen Kante frisch ansetzen (hc.rueckbau). Laeuft die Auswahl um die Rundung herum: erst, wenn
        # es anders nicht geht
        alte, self._selr_spur = h[0] == 'edge' and not new_co, False
        nah = self._selr_frei(bs, mapped) if alte else ()
        if nah and self._selr_alte(o, s, bs, mapped, h, r, steps, nah):
            return
        if self._selr_spur and self._selr_bruch(bs, mapped):
            self._selr_sag_spur()
            return
        if self._selr_plane(o, s, bs, new_ch, new_co, new_order, h, r, nur_neu=True):
            return                                          # weit weg von allem bisher Gerundeten: nur das Neue rechnen (hc.rundstand)
        if bs.get('exakt_nein') and eben():
            return
        if self._selr_brep(o, s, bs, new_ch, new_co, new_order, h, r, eben):
            return
        if eben():
            return
        if alte and not nah and self._selr_alte(o, s, bs, mapped, h, r, steps):
            return
        if self._selr_spur:
            self._selr_sag_spur()
            return
        # Fasen an einem Netz (kein exakter Koerper): ebene Schnitte je Kante (hc.meshfase) - die Netzverfahren der Rundung
        # kennen keine ebene Fase (ihr kleinster Bogen hat zwei Abschnitte)
        if any(int(v[1]) <= 0 for v in new_ch.values()):
            if not self._selr_meshfase(o, s, bs, new_ch, new_co, new_order, h, r):
                self._selr_nein('Diese Kante konnte nicht gefast werden (Maß evtl. zu groß für die Stelle)' if fase else
                                'Diese Stelle konnte nicht gerundet werden (Radius evtl. zu groß oder Fläche zu klein/gebogen)', r, kette)
            return
        # Kanten, die einer Kurve folgen (Schnittkante an einer gewoelbten Flaeche, z. B. der Rand eines Kugelausschnitts),
        # rundet die exakte Rollkugel (hc.ballround) - das bisherige Verfahren rechnet dort lange und findet nichts
        curved = self._selr_curved(bs, new_ch)
        if curved and self._selr_ball(o, s, bs, new_ch, new_co, new_order, h, r):
            return
        self.configure(cursor='watch')
        self.hint('Wird abgerundet ...')
        self.update_idletasks()
        t_alt = time.perf_counter()
        try:
            res = fillet2.round_items(bs['polys'], bs['edges'], new_ch, new_co, order=new_order,
                                      progress=self._fil_progress if new_co else self._selr_frist(self.ALT_S, self._fil_progress))
        except Exception:   # noqa
            res = None
        finally:
            self.configure(cursor='')
            self._selr_alt_s = time.perf_counter() - t_alt
        gut = res is not None and self._round_result_ok(bs['polys'], res[0]) and \
            self._selr_ok(bs, new_ch, res[0], r, fillet.LAST.get('r'), new_co)
        if not gut and not curved \
                and self._selr_ball(o, s, bs, new_ch, new_co, new_order, h, r):
            return
        if res is None:
            cf = fillet2.F.LAST.get('conflict')
            if cf:
                rs = ' / '.join(fmt(round(c[0], 2)) for c in cf)
                self._selr_nein('Die Kante grenzt an Rundungen mit verschiedenen Radien (%s mm) - gleichen Radius w\u00e4hlen' % rs, r,
                                text='Sie grenzt an Rundungen mit verschiedenen Radien (%s mm).' % rs,
                                tipps=['An allen Kanten, die sich hier treffen, den gleichen Radius nehmen'])
            else:
                self._selr_nein('Diese Stelle konnte nicht gerundet werden (Radius evtl. zu gro\u00df oder Fl\u00e4che zu klein/gebogen)', r, kette)
            return
        if not gut:
            self._selr_nein(('Diese Stelle ließ sich mit %s mm nicht sauber runden - nichts geändert. Kleineren Radius wählen oder die Kanten '
                             'einzeln anklicken ("Gerade Kanten")' if kette and len(mapped) > 1 and self.selr_detect != 'gerade' else
                             'Diese Stelle ließ sich mit %s mm nicht sauber runden - nichts geändert. Kleineren Radius wählen') % fmt(r), r, kette)
            return
        self.push_undo()
        m = sc.mesh_from_polys(res[0], o.color, o.name)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        r_eff = fillet.LAST.get('r', r)
        extra = ''
        if r_eff < 0.99 * r:
            extra = ' - Radius auf %s mm begrenzt (Fl\u00e4che gebogen oder zu kurz)' % fmt(round(r_eff, 2))
        if fillet.LAST.get('clamped') and r_eff >= 0.99 * r:
            extra += ' - an engen Stellen örtlich kleiner'
        sk = fillet.LAST.get('skipped')
        if sk and sk[0]:
            extra += ' - %d von %d Kantenstücken blieben scharf (zu kurz/zu spitz)' % (sk[0], sk[1])
        self.hint('%s mit %s mm abgerundet%s' % ('Kante' if h[0] == 'edge' else 'Ecke', fmt(round(r_eff, 2)), extra))
        self.request_redraw()

    @staticmethod
    def _selr_curved(bs, chosen):
        """Folgen die gewaehlten Kanten einer Kurve? (zwei gewaehlte Stuecke stossen mit einem flachen Knick aneinander)"""
        ends = {}
        for j in chosen:
            if j >= len(bs['edges']):
                continue
            e_ = bs['edges'][j]
            a, b = e_['C0'], e_['C1']
            d = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            ln = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
            d = (d[0] / ln, d[1] / ln, d[2] / ln)
            for P_ in (a, b):
                ends.setdefault((round(P_[0], 3), round(P_[1], 3), round(P_[2], 3)), []).append(d)
        lo, hi = math.cos(math.radians(25.0)), math.cos(math.radians(0.5))
        for ds in ends.values():
            for i in range(len(ds)):
                for k in range(i + 1, len(ds)):
                    c = abs(ds[i][0] * ds[k][0] + ds[i][1] * ds[k][1] + ds[i][2] * ds[k][2])
                    if lo < c < hi:
                        return True
        return False

    def _selr_brep(self, o, s, bs, new_ch, new_co, new_order, h, r, neben=None):
        """Die gewaehlten Kanten exakt runden (hc.brep, OpenCascade): gerechnet wird immer vom scharfen Ausgangskoerper mit der
        ganzen Auswahl; jede Kante mit ihrem Radius. Geht fuer Gruppen aus Grundformen und hohle Grundformen, ohne gewaehlte
        Ecken. -> True, wenn gerundet wurde (auch, wenn der andere Weg neben() waehrend des Wartens Erfolg hatte)."""
        src = bs.get('bsrc')
        if src is None or new_co or not new_ch:
            return False
        import numpy as _np
        from . import brep, fillet
        want = []
        for j, v in new_ch.items():
            if j < len(bs['edges']):
                e_ = bs['edges'][j]
                # (achter Wert 1 = diese Kante wird gefast statt gerundet: Schritte 0)
                want.append(tuple(e_['C0']) + tuple(e_['C1']) + (float(v[0]), 1.0 if int(v[1]) <= 0 else 0.0))
        if not want:
            return False
        steps = int(max(v[1] for v in new_ch.values()))
        fase = self.selr_kind == 'c'
        self.configure(cursor='watch')
        self.hint('Wird gefast ...' if fase else 'Wird abgerundet ...')
        self.update_idletasks()
        try:
            T1, info = brep.select_job(src, want, steps, neben=neben)
        except Exception:   # noqa
            T1, info = None, {}
        finally:
            self.configure(cursor='')
        if info.get('neben'):
            return True
        if info.get('rmin') and float(info['rmin']) > 0.999 * min(float(v[0]) for v in new_ch.values()):
            info = dict(info, rmin=float(r))                # (der kleinste ueber ALLE Kanten: eine frueher kleiner gerundete begrenzt nichts)
        if T1 is None or not (self._selr_ok(bs, new_ch, T1, r, info.get('rmin')) or self._selr_ok_exakt(bs, T1, info, new_ch, r)):
            bs['exakt_nein'] = True                         # naechster Klick auf dieser Auswahl: der Ebenen-Weg zuerst (_selr_press)
            return False
        tris, cols = [], []
        for p in bs['polys']:
            a = p.v[0]
            for i in range(1, len(p.v) - 1):
                tris.append((a, p.v[i], p.v[i + 1]))
                cols.append(p.col)
        idx = {}
        ci = _np.asarray([idx.setdefault(c, len(idx)) for c in cols], dtype=_np.int64)
        names = [None] * len(idx)
        for c, i in idx.items():
            names[i] = c
        many = len(names) > 1 and not o.recolor
        c1 = None
        if many:
            from . import ballround
            c1 = ballround.colors_for(T1, _np.asarray(tris, dtype=_np.float64), ci)
        self.push_undo()
        m = sc.mesh_from_array(T1, o.color, o.name, [names[i] or o.color for i in c1.tolist()] if many else None)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb.pop('exakt_nein', None)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        if info.get('full'):
            from . import rundstand
            rundstand.merken(nb, new_ch, T1)
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        rmin = float(info.get('rmin', r) or r)
        extra = ''
        if not info.get('full') and 0 < rmin < float(r) * 0.999:
            extra = (' - Fase auf %s mm begrenzt (engste Stelle)' if fase else ' - Radius auf %s mm begrenzt (engste Stelle)') % fmt(round(rmin, 2))
        self.hint(('%s mit %s mm gefast%s' if fase else '%s mit %s mm abgerundet%s') % (
            'Kante', fmt(round(min(float(r), rmin) if extra else float(r), 2)), extra))
        self.request_redraw()
        return True

    def _selr_tri(self, bs):
        """Scharfes Ausgangsnetz als Dreiecksfeld. Beim Umrechnen in Vielecke fallen haarduenne Dreiecke weg (Schnittnaehte an Dosen
        und Deckeln) - dann ist es nicht mehr geschlossen, und das Netz des Objekts selbst wird genommen."""
        T = bs.get('tri')
        if T is None:
            import numpy as _np
            from . import ballround, selrcheck
            T = selrcheck.tri_array(bs['polys'])
            q = bs.get('quelle')
            if q is not None and ballround.from_tris(T) is None:
                try:
                    T2 = _np.asarray(sc.world_tri_array(q)[0], dtype=_np.float64).reshape(-1, 3, 3)
                    if ballround.from_tris(T2) is not None:
                        T = T2
                except Exception:   # noqa
                    pass
            bs['tri'] = T
        return T

    def _selr_ok(self, bs, chosen, res, r, r_eff=None, corners=None, bogen=None):
        """Guetepruefung vor dem Uebernehmen (hc.selrcheck): geschlossen, Rundung hat die Sollform, abseits der Kanten nichts
        veraendert, keine Falten oder Zacken. res = Polygone oder Dreiecksfeld in der Welt. r_eff: kleiner als r gerundet - eine Zahl
        (alle Kanten mit r) oder {Kante: verwendeter Radius}. bogen: siehe selrcheck.edge_list. -> True, wenn alles stimmt."""
        import numpy as _np
        from . import selrcheck
        try:
            T1 = res if isinstance(res, _np.ndarray) else selrcheck.tri_array(res)
            if isinstance(r_eff, dict):
                kl = min([1.0] + [float(x) / float(r) for x in r_eff.values()])
                ch = {j: (float(r_eff.get(j, v[0])), v[1]) for j, v in chosen.items()}
            else:
                kl = float(r_eff) / float(r) if r_eff and 0 < float(r_eff) < 0.999 * float(r) else 1.0
                ch = {j: ((v[0] * kl if abs(v[0] - r) < 1e-9 else v[0]), v[1]) for j, v in chosen.items()}
            T0 = self._selr_tri(bs)
            if corners and not ch:                          # nur Ecken gewaehlt
                f = [x for P_, v in corners.items() for x in (selrcheck.corner_ok(T0, T1, P_, v[0] * kl) if len(corners) == 1 else [])]
                self._selr_q = dict(urteil=f)
                return not f
            q = selrcheck.measure(T0, T1, selrcheck.edge_list(bs['edges'], ch, bogen), [(P_, v[0]) for P_, v in (corners or {}).items()])
            self._selr_q = dict(q, urteil=selrcheck.verdict(q, float(r) * kl))
            if not self._selr_q['urteil'] and self._selr_steht(bs, chosen, ch, T1):
                self._selr_q['urteil'] = ['steht']
            return not self._selr_q['urteil']
        except Exception:   # noqa - die Pruefung selbst darf nichts verhindern
            self._selr_q = None
            return True

    def _selr_steht(self, bs, chosen, ch, T1):
        """Steht die gerade angeklickte Kante im Ergebnis T1 noch (mehr als zur Haelfte) scharf da, oder ist eine frueher gerundete wieder
        scharf geworden? (0.171.0: OpenCascade laesst Kanten aus, die es nicht findet - gemeldet wurde trotzdem „abgerundet“.)
        ch = chosen mit den wirklich benutzten Radien."""
        import numpy as _np
        from . import selrcheck
        E = bs['edges']
        js = [j for j in ch if j < len(E)]
        neu = _np.asarray([bs['chosen'].get(j) != chosen[j] for j in js], dtype=bool)
        L = _np.asarray([math.dist(E[j]['C0'], E[j]['C1']) for j in js])
        ka = selrcheck.edge_list(E, {j: ch[j] for j in js})
        st = selrcheck.steht(T1, ka)
        if L[neu & st].sum() > 0.5 * L[neu].sum() > 0.0:
            return True
        alt = _np.flatnonzero(st & ~neu & (L > 1.0))
        if len(alt) and self.selr:                          # stand die frueher gewaehlte Kante vor diesem Klick auch schon scharf da?
            return bool((~selrcheck.steht(selrcheck.tri_array(self.selr['polys']), [ka[i] for i in alt])).any())
        return False

    def _selr_ok_exakt(self, bs, T1, info, chosen, r):
        """Guetepruefung gegen den exakten scharfen Koerper statt gegen das angeklickte Netz (an Woelbungen liegen dessen Facetten um die
        Sehnenhoehe daneben: Kugelausschnitt mit 32 Teilungen 0,17 mm). -> True, wenn alles stimmt."""
        if info.get('ref') is None or info.get('kant') is None:
            return False
        import numpy as _np
        from . import selrcheck
        try:
            rm = float(info.get('rmin') or 0.0)
            kl = rm / float(r) if 0 < rm < 0.999 * float(r) else 1.0
            st = max([int(v[1]) for v in chosen.values()] + [1])
            ka = [(k[0:3], k[3:6], k[6:9], k[9:12], bool(k[12] > 0.5), abs(float(k[13])) * (kl if abs(abs(float(k[13])) - r) < 1e-9 else 1.0),
                   0 if k[13] < 0 else st) for k in _np.asarray(info['kant'], dtype=_np.float64)]
            q = selrcheck.measure(info['ref'], T1, ka)
            self._selr_q = dict(q, urteil=selrcheck.verdict(q, float(r) * kl), exakt=True)
            if not self._selr_q['urteil'] and self._selr_steht(bs, chosen, {j: ((v[0] * kl if abs(v[0] - r) < 1e-9 else v[0]), v[1])
                                                                             for j, v in chosen.items()}, T1):
                self._selr_q['urteil'] = ['steht']
            return not self._selr_q['urteil']
        except Exception:   # noqa
            return False

    def _selr_nur_neu(self, bs, ch, r):
        """Auf dem letzten fertigen Stand nur die Kanten runden, die weit weg vom bisher Gerundeten liegen (hc.rundstand); geprueft wird
        gegen den scharfen Koerper mit der ganzen Auswahl. -> (Dreiecke, info) oder None"""
        from . import rundstand, selrcheck
        z = rundstand.finden(bs, ch)
        if z is None:
            return None
        T, neu, eff, bogen = z
        if not neu:
            return (T, dict(limited=bool(eff), eff=eff, bogen=bogen)) if self._selr_ok(bs, ch, T, r, eff or None, bogen=bogen or None) else None
        if bs.get('bsrc') is not None and self._selr_curved(bs, neu):
            return None                                     # (gebogene Kante einer Grundform: die rundet OpenCascade genauer)
        for T1, info in self._selr_ebenen(dict(bs, tri=T), neu):
            if T1 is None:
                continue
            info = dict(info, eff={**eff, **(info.get('eff') or {})}, bogen={**bogen, **(info.get('bogen') or {})})
            if self._selr_ok(bs, ch, T1, r, info['eff'] or None, bogen=info['bogen'] or None):
                return (T1, info) if selrcheck.reste(T1, bs['edges'], neu) <= 0.2 * float(r) else None
        return None

    def _selr_plane(self, o, s, bs, new_ch, new_co, new_order, h, r, nur_neu=False):
        """Die gewaehlten Kanten ueber die ebenen Flaechen runden oder fasen, an deren Rand sie liegen (hc.planefillet) - gerechnet
        wird vom scharfen Ausgangsnetz mit der ganzen Auswahl (nur_neu: siehe _selr_nur_neu). Ohne gewaehlte Ecken. -> True, wenn gerundet
        wurde."""
        if new_co or not new_ch or nur_neu and not bs.get('stand'):
            return False
        import numpy as _np
        from . import selrcheck, fillet, rundstand
        self.configure(cursor='watch')
        self.update_idletasks()
        try:
            T1, rest, nein = None, 0.0, bs.get('kern_nein') or (None, {})
            if nur_neu:
                z = self._selr_nur_neu(bs, new_ch, r)
                if z is None:
                    return False
                T1, info = z
            for T1, info in () if nur_neu else self._selr_ebenen(bs, new_ch):
                if T1 is not None and self._selr_ok(bs, new_ch, T1, r, info.get('eff') or None, bogen=info.get('bogen')):
                    rest = selrcheck.reste(T1, bs['edges'], new_ch)
                    break
                T1 = None
            # Nichts gefunden, oder an einer fertig gewaehlten Ecke steht noch ein Grat: OpenCascade fragen und das Glattere nehmen (0.174.0).
            # Ist es an einem Teil dieser Auswahl schon gescheitert, wird nur gefragt, wenn es sonst gar nicht geht
            if T1 is None or rest > 0.2 * float(r) and not (nein[0] is bs['edges'] and all(new_ch.get(j) == v for j, v in nein[1].items())):
                q = self._selr_q
                neu = self._selr_netzkern(bs, new_ch, r)
                if neu is not None and (T1 is None or selrcheck.reste(neu[0], bs['edges'], new_ch) < 0.5 * rest):
                    T1, info = neu
                else:
                    self._selr_q = q
                    if neu is None:
                        bs['kern_nein'] = (bs['edges'], dict(new_ch))
            if T1 is None:
                return False
        except Exception:   # noqa
            return False
        finally:
            self.configure(cursor='')
        idx = {}
        cols = [p.col for p in bs['polys'] for _i in range(1, len(p.v) - 1)]
        ci = _np.asarray([idx.setdefault(c, len(idx)) for c in cols], dtype=_np.int64)
        names = list(idx)
        c1 = None
        if len(names) > 1 and not o.recolor:
            from . import ballround
            c1 = ballround.colors_for(T1, selrcheck.tri_array(bs['polys']), ci)
        self.push_undo()
        m = sc.mesh_from_array(T1, o.color, o.name, [names[i] or o.color for i in c1.tolist()] if c1 is not None else None)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        rundstand.merken(nb, new_ch, T1, info.get('eff'), info.get('bogen'))
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        fase = self.selr_kind == 'c'
        # (nur die gerade gewaehlten Kanten: frueher gewaehlte duerfen einen kleineren Radius haben)
        rmin = min([float(r)] + [float(x) for j, x in info.get('eff', {}).items() if j in new_ch and j not in bs['chosen']])
        extra = ''
        if info['limited'] and fmt(round(rmin, 2)) != fmt(round(float(r), 2)):
            extra = (' - Fase auf %s mm begrenzt (engste Stelle)' if fase else ' - Radius auf %s mm begrenzt (größer passt er nicht um die runden Ecken)'
                     if info.get('ecke') else ' - Radius auf %s mm begrenzt (engste Stelle)') % fmt(round(rmin, 2))
        self.hint(('%s mit %s mm gefast%s' if fase else '%s mit %s mm abgerundet%s') % (
            'Kante', fmt(round(rmin if extra else float(r), 2)), extra))
        self.request_redraw()
        return True

    KURZ_S = 6.0                                            # Zeitgrenze der Rollkugel an sehr kurzen Kanten

    def _selr_ball(self, o, s, bs, new_ch, new_co, new_order, h, r):
        """Die gewaehlten Kanten mit der exakten Rollkugel runden (hc.ballround, nur im Schlauch um diese Kanten) - gerechnet
        wird immer vom scharfen Ausgangsnetz mit der ganzen Auswahl. Geht nur ohne gewaehlte Ecken und mit EINEM Radius.
        -> True, wenn gerundet wurde."""
        if new_co or not new_ch:
            return False
        from . import rundstand
        stand = rundstand.finden(bs, new_ch)            # (nur die Kanten, die nicht weit weg vom schon Gerundeten liegen)
        if stand is not None and not stand[1]:
            stand = None
        rest = stand[1] if stand is not None else new_ch
        rr = {round(v[0], 6) for v in rest.values()}
        if len(rr) != 1:
            return False
        rad = float(next(iter(rest.values()))[0])
        steps = int(max(v[1] for v in rest.values()))
        if any(int(v[1]) <= 0 for v in rest.values()):
            return False                                # Fasen rechnet _selr_meshfase (die Rollkugel kennt keine ebene Fase)
        import numpy as _np
        from . import ballround, fillet
        tris, cols = [], []
        for p in bs['polys']:
            a = p.v[0]
            for i in range(1, len(p.v) - 1):
                tris.append((a, p.v[i], p.v[i + 1]))
                cols.append(p.col)
        if not tris:
            return False
        names = []
        idx = {}
        ci = _np.asarray([idx.setdefault(c, len(idx)) for c in cols], dtype=_np.int64)
        names = [None] * len(idx)
        for c, i in idx.items():
            names[i] = c
        want = [(bs['edges'][j]['C0'], bs['edges'][j]['C1']) for j in rest if j < len(bs['edges'])]
        # Neu angeklickt ist nur ein Stueck, das kuerzer ist als der Bogen: das klappt fast nie, also nicht bis zur vollen Zeitgrenze rechnen
        # (0.171.0, Stirnkante einer Hohlkehle: 0,5 mm lang, Radius 0,5 mm - Absage erst nach 31 s)
        neu = [bs['edges'][j] for j, v in new_ch.items() if j < len(bs['edges']) and bs['chosen'].get(j) != v]
        kurz = bool(neu) and sum(math.dist(k['C0'], k['C1']) for k in neu) < 1.6 * rad
        T0, C0 = _np.asarray(tris, dtype=_np.float64), ci
        T2 = self._selr_tri(bs) if stand is None else stand[0]      # (nicht geschlossen? dann das Netz des Objekts selbst)
        eff, bogen = (stand[2] or None, stand[3] or None) if stand is not None else (None, None)
        if len(T2) != len(T0):
            C0 = ballround.colors_for(T2, T0, ci)
            T0 = T2
        want = _np.asarray(want, dtype=_np.float64)
        rough = []
        self.configure(cursor='watch')
        self.hint('Wird abgerundet (Rollkugel) ...')
        self.update_idletasks()
        try:
            alle = (os.cpu_count() or 1) >= 8               # genug Kerne: die drei genauen Versuche gleichzeitig statt nacheinander
            if not ballround.IN_PROCESS:
                rough = [ballround.Rough(T0, rad, steps, want, k) for k in ((1, 2) if alle else ())]
                rough.append(ballround.Rough(T0, rad, steps, want))         # zweiter Weg, laeuft gleichzeitig
            T1, c1, info = ballround.round_colored(T0, rad, steps, C0, timeout=self.KURZ_S if kurz else 20, want=want,
                                                   nur=0 if alle and rough else None)
            if T1 is not None and not self._selr_ok(bs, new_ch, T1, r, eff, bogen=bogen):
                T1 = None
            for neben in rough:
                if T1 is not None:
                    break
                T1, info = neben.result(self.KURZ_S if kurz else 22.0)
                if T1 is not None and (neben is not rough[-1] and not ballround.judge(info, len(T1))[0]
                                       or not self._selr_ok(bs, new_ch, T1, r, eff, bogen=bogen)):
                    T1 = None
                if T1 is not None:
                    c1 = ballround.colors_for(T1, T0, C0)
        except Exception:   # noqa
            T1 = None
        finally:
            for neben in rough:
                neben.stop()
            self.configure(cursor='')
        if T1 is None:
            return False
        self.push_undo()
        many = len(names) > 1
        m = sc.mesh_from_array(T1, o.color, o.name, [names[i] or o.color for i in c1.tolist()] if many else None)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        rundstand.merken(nb, new_ch, T1, eff, bogen)
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        self.hint('%s mit %s mm abgerundet%s' % ('Kante', fmt(round(rad, 2)), ''))
        self.request_redraw()
        return True

    def _selr_meshfase(self, o, s, bs, new_ch, new_co, new_order, h, r):
        """Fase an Kanten eines NETZES (kein exakter Koerper: STL, Text, Verformtes): gerechnet wird immer vom scharfen
        Ausgangsnetz mit der ganzen Auswahl - erst die gewaehlten Rundungen und Ecken (Netzverfahren wie bisher), dann die
        Fasen als ebene Schnitte (hc.meshfase). -> True, wenn gefast wurde."""
        import numpy as _np
        from . import meshfase, fillet, fillet2
        ch_f = {j: float(v[0]) for j, v in new_ch.items() if int(v[1]) <= 0 and j < len(bs['edges'])}
        ch_r = {j: v for j, v in new_ch.items() if int(v[1]) > 0}
        if not ch_f:
            return False
        self.configure(cursor='watch')
        self.hint('Wird gefast ...')
        self.update_idletasks()
        try:
            polys1 = bs['polys']
            if ch_r or new_co:
                res = fillet2.round_items(bs['polys'], bs['edges'], ch_r, new_co, progress=self._fil_progress,
                                          order=[x for x in new_order if not (x[0] == 'e' and x[1] in ch_f)])
                if res is None or not self._round_result_ok(bs['polys'], res[0]):
                    return False
                polys1 = res[0]
            tris, cols = [], []
            for p in bs['polys']:
                a = p.v[0]
                for i in range(1, len(p.v) - 1):
                    tris.append((a, p.v[i], p.v[i + 1]))
                    cols.append(p.col)
            if polys1 is bs['polys']:
                T0 = _np.asarray(tris, dtype=_np.float64)
            else:
                T0 = _np.asarray([(p.v[0], p.v[i], p.v[i + 1]) for p in polys1 for i in range(1, len(p.v) - 1)], dtype=_np.float64)
            out = meshfase.chamfer_edges(T0, bs['edges'], ch_f)
        except Exception:   # noqa
            out = None
        finally:
            self.configure(cursor='')
        if out is None or not self._selr_ok(bs, new_ch, out[0], r):
            return False
        T1 = out[0]
        idx = {}
        ci = _np.asarray([idx.setdefault(c, len(idx)) for c in cols], dtype=_np.int64)
        names = [None] * len(idx)
        for c, i in idx.items():
            names[i] = c
        many = len(names) > 1 and not o.recolor
        c1 = None
        if many:
            from . import ballround
            c1 = ballround.colors_for(T1, _np.asarray(tris, dtype=_np.float64), ci)
        self.push_undo()
        m = sc.mesh_from_array(T1, o.color, o.name, [names[i] or o.color for i in c1.tolist()] if many else None)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        self.hint(('%s mit %s mm gefast%s' if self.selr_kind == 'c' else '%s mit %s mm abgerundet%s') % ('Kante', fmt(round(float(r), 2)), ''))
        self.request_redraw()
        return True

    def _selr_canon(self, o, bs, new_ch, new_co):
        """Selektives Runden einer Grundform als MENGE aus Kanten und Ecken, unabhaengig von der Reihenfolge der Klicks:
        1. alle gewaehlten Kanten genau runden (Rollkugel auf den echten Flaechen, roundfeat - zwei Kanten an einer Ecke ergeben
           die Gehrung, drei die Kugelecke),
        2. an jeder gewaehlten Ecke, deren Kanten nicht alle gerundet sind, die Kugelecke daraufsetzen (Kugel + Huelle,
           chainfillet.round_corner_ball mit den Flaechen der scharfen Form): an gerundete Kanten schliesst sie als Zylinder an,
           an scharfe laeuft sie aus. Sind alle Kanten der Ecke gerundet, ist das Ergebnis der rundum gerundete Koerper.
        -> (Dreiecke (n,3,3) in der Welt, scharfe Quelle) oder None (keine Grundform, passt nicht: bisheriger Weg)."""
        import numpy as _np
        from . import chainfillet, roundfeat
        if not new_co or not csg.HAVE_MANIFOLD or len(bs['polys']) > 3000:
            return None
        try:
            src = bs.get('src')
            if src is None:
                if roundfeat.model_type(o) is None or o.params.get('rnda'):
                    return None
                src = o.clone()
                src.params = roundfeat._plain(o.params)
                src.sel_base = None
                src.touch()
            q = src
            if new_ch:
                d = roundfeat.describe(src, bs['edges'], new_ch)
                if not d:
                    return None
                q = src.clone()
                q.params = dict(src.params, rnd=d)
                q.touch()
                roundfeat.LAST.update(missing=0, info='')
                if roundfeat.base_polys(q) is None or roundfeat.LAST.get('missing'):
                    return None
            A = _np.asarray(sc.world_tri_array(q)[0], dtype=_np.float64).reshape(-1, 3, 3)
            at = {}
            for i, e_ in enumerate(bs['edges']):
                for Q in (e_['C0'], e_['C1']):
                    at.setdefault((round(Q[0], 3), round(Q[1], 3), round(Q[2], 3)), []).append(i)
            for Pb, (rc, st) in new_co.items():
                idx = at.get(Pb, [])
                if int(st) <= 0:
                    # Eckfase (Schritte 0): ebener Schnitt durch die Punkte im Abstand rc auf den Kanten der scharfen Ecke -
                    # nach den Kanten, was auch immer mit ihnen geschah
                    if len(idx) >= 3 and all(i in new_ch and int(new_ch[i][1]) <= 0 for i in idx):
                        continue                                 # das Eck-Dreieck entsteht schon aus den drei Fasen
                    res = chainfillet.chamfer_corner(A, Pb, rc, self._selr_dirs(bs, Pb))
                    if res is None:
                        return None
                    A = _np.asarray(csg.manifold_to_arrays(res)[0], dtype=_np.float64).reshape(-1, 3, 3)
                    continue
                if len(idx) >= 3 and all(i in new_ch for i in idx):
                    continue                                     # Kugel entsteht schon aus den Kanten
                rr = max([new_ch[i][0] for i in idx if i in new_ch] or [rc])
                ns = []
                for pl in bs['polys']:
                    V = _np.asarray(pl.v, dtype=_np.float64)
                    if len(V) < 3 or _np.linalg.norm(V - _np.asarray(Pb), axis=1).min() > 2e-3:
                        continue
                    n = _np.zeros(3)
                    for k in range(len(V)):                      # Newell: Normale des Vielecks
                        a, b = V[k], V[(k + 1) % len(V)]
                        n += _np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
                    ln = float(_np.linalg.norm(n))
                    if ln > 1e-12 and not any(float(m_ @ (n / ln)) > 0.9995 for m_ in ns):
                        ns.append(n / ln)
                if len(ns) < 3:
                    return None
                res = chainfillet.round_corner_ball(A, Pb, rr, max(8, int(st)), normals=ns)
                if res is None:
                    return None
                A = _np.asarray(csg.manifold_to_arrays(res)[0], dtype=_np.float64).reshape(-1, 3, 3)
            return (A, src) if len(A) else None
        except Exception:   # noqa
            return None

    def _selr_commit(self, o, s, bs, cn, new_ch, new_co, new_order, h, r):
        """Ergebnis von _selr_canon uebernehmen (ein Rueckgaengig-Schritt); die Auswahl bleibt an der scharfen Form gemerkt."""
        from . import fillet
        A1, src = cn
        self.push_undo()
        m = sc.mesh_from_array(A1, o.color, o.name)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'], nb['src'] = new_ch, new_co, new_order, src
        m.sel_base = dict(state=(list(m.pos), list(m.size), list(m.rot)), base=nb)
        self.objs = [m if q is o else q for q in self.objs]
        s['obj'] = m
        s['base'] = nb
        self.sel = [m]
        s['polys'] = sc.world_cpolys(m)
        s['edges'] = fillet.find_sharp_edges(s['polys'], bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        self.hint(('%s mit %s mm gefast' if self.selr_kind == 'c' else '%s mit %s mm abgerundet') % (
            'Kante' if h[0] == 'edge' else 'Ecke', fmt(round(r, 2))))
        self.request_redraw()

    @staticmethod
    def _selr_dirs(bs, Pb):
        """Kanten der scharfen Form an der Ecke Pb: [((Richtung von der Ecke weg), aussen?), ...]"""
        out = []
        for e_ in bs['edges']:
            for a, b in ((e_['C0'], e_['C1']), (e_['C1'], e_['C0'])):
                if abs(a[0] - Pb[0]) < 2e-3 and abs(a[1] - Pb[1]) < 2e-3 and abs(a[2] - Pb[2]) < 2e-3:
                    v = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
                    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
                    if ln > 1e-9:
                        out.append(((v[0] / ln, v[1] / ln, v[2] / ln), bool(e_.get('convex', True))))
        return out

    def _selr_corner_fase(self, o, s, bs, Pc, d):
        """Ecken-Modus mit Fase: EINE Ecke gerade abschneiden (Aussenecke) bzw. auffuellen (Innenecke) - direkt am Netz
        (hc.chainfillet.chamfer_corner); die Richtungen der Kanten kommen von der scharfen Form. Passt das Mass nicht,
        schrittweise kleiner. True = erledigt."""
        import numpy as _np
        from . import chainfillet, fillet
        dirs = self._selr_dirs(bs, Pc)
        if len(dirs) < 3:
            return False
        try:
            A0 = _np.asarray(sc.world_tri_array(o)[0], dtype=_np.float64).reshape(-1, 3, 3)
            res, d_used = None, d
            for f_ in (1.0, 0.7, 0.5, 0.35):
                res = chainfillet.chamfer_corner(A0, Pc, d * f_, dirs)
                if res is not None:
                    d_used = d * f_
                    break
        except Exception:   # noqa
            res = None
        if res is None:
            return False
        A1 = _np.asarray(csg.manifold_to_arrays(res)[0], dtype=_np.float64).reshape(-1, 3, 3)
        cols = None
        try:                                            # mehrfarbige Gruppen behalten ihre Farben
            tris, cl = [], []
            for p in s['polys']:
                a = p.v[0]
                for i in range(1, len(p.v) - 1):
                    tris.append((a, p.v[i], p.v[i + 1]))
                    cl.append(p.col)
            idx = {}
            ci = _np.asarray([idx.setdefault(c, len(idx)) for c in cl], dtype=_np.int64)
            if len(idx) > 1 and not o.recolor:
                from . import ballround
                names = [None] * len(idx)
                for c, i in idx.items():
                    names[i] = c
                c1 = ballround.colors_for(A1, _np.asarray(tris, dtype=_np.float64), ci)
                cols = [names[i] or o.color for i in c1.tolist()]
        except Exception:   # noqa
            cols = None
        self.push_undo()
        m = sc.mesh_from_array(A1, o.color, o.name, cols)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if o.recolor:
            m.set_color(o.recolor)
        self.objs = [m if q is o else q for q in self.objs]
        self.sel = [m]
        P1 = sc.world_cpolys(m) if len(A1) <= self.SELR_POLY_MAX else []
        thr = s['base']['thr']
        E1 = fillet.find_sharp_edges(P1, thr) if P1 else []
        s['obj'] = m
        s['polys'], s['edges'], s['hover'] = P1, E1, None
        s['base'] = dict(polys=P1, edges=E1, chosen={}, corners={}, thr=thr, order=[])
        self._selr_calc_valid()
        self._selection_changed()
        self.hint('Ecke mit %s mm gefast%s' % (fmt(round(d_used, 2)),
                                              (' - Maß verkleinert, %s mm passt hier nicht' % fmt(d)) if d_used < 0.99 * d else ''))
        self.request_redraw()
        return True

    def _selr_corner_mesh(self, o, s, P, r, steps):
        """Ecken-Modus: EINE Ecke direkt am Netz runden (hc.chainfillet.round_corner) - Kugelecke, die Kanten laufen stetig auf
        scharf aus; oertlich gerechnet (schnell, auch bei grossen Netzen). Ist das Objekt schon ueber die Kantenabrundung
        gerundet und die Ecke noch spitz, wird die passende Kugelecke (Radius der Kantenabrundung) nachgetragen.
        True = erledigt."""
        import numpy as _np
        from . import chainfillet, fillet, selrcheck
        try:
            A0 = _np.asarray(sc.world_tri_array(o)[0], dtype=_np.float64).reshape(-1, 3, 3)
            res, r_used, keep_fil = None, r, False
            src = sc.sharp_equiv(o) if (o.kind == 'mesh' and o.fillet_src is not None and o.fillet_r > 0) else None
            if src is not None and src is not o:
                # spitze Ecke einer Kantenabrundung: Kugelecke mit DEREN Radius aus der scharfen Quelle
                Ts = _np.asarray(sc.world_tri_array(src)[0], dtype=_np.float64).reshape(-1, 3, 3)
                M = chainfillet.Mesh(Ts)
                sh = _np.nonzero(M.turn >= 22.0)[0]
                cnt = _np.bincount(M.ea[sh].ravel(), minlength=len(M.V))
                cv = _np.nonzero(cnt >= 3)[0]
                if len(cv):
                    dd = _np.linalg.norm(M.V[cv] - _np.asarray(P), axis=1)
                    j = int(_np.argmin(dd))
                    if dd[j] < 2.5 * o.fillet_r + 0.5:
                        res = chainfillet.round_corner(Ts, M.V[cv[j]], float(o.fillet_r), max(steps, int(o.fillet_steps)),
                                                       ball_only=True, base=A0)
                        r_used, keep_fil = float(o.fillet_r), res is not None
            if res is None:
                # passt der Radius nicht (Ecke zu klein, Nachbarkanten zu nah), schrittweise kleiner
                # (jeder Versuch wird geprueft: geschlossen, Spitze weg, keine Falten, nur an dieser Ecke etwas geaendert)
                def gut_(q, rq):
                    return q is not None and not selrcheck.corner_ok(A0, csg.manifold_to_arrays(q)[0], P, rq)
                for f_ in (1.0, 0.7, 0.5, 0.35):
                    res = chainfillet.round_corner_ball(A0, P, r * f_, max(8, steps))
                    if gut_(res, r * f_):
                        r_used = r * f_
                        break
                    res = None
                if res is None and o.kind == 'mesh':
                    # keine klare scharfe Ecke (z. B. zwei der Kanten sind schon gerundet): Kugelecke mit Kantenwerkzeugen
                    for f_ in (1.0, 0.7, 0.5, 0.35):
                        res = chainfillet.round_corner(A0, P, r * f_, max(8, steps))
                        if gut_(res, r * f_):
                            r_used = r * f_
                            break
                        res = None
        except Exception:   # noqa
            res = None
        if res is None:
            return False
        A1 = csg.manifold_to_arrays(res)[0]
        v0 = float(_np.einsum('ij,ij->i', A0[:, 0], _np.cross(A0[:, 1], A0[:, 2])).sum() / 6.0)
        v1 = float(_np.einsum('ij,ij->i', A1[:, 0], _np.cross(A1[:, 1], A1[:, 2])).sum() / 6.0)
        if not len(A1) or v1 > v0 + 1e-6 or v0 - v1 < 1e-7 or v0 - v1 > 20.0 * r_used ** 3 + 1.0 and not keep_fil:
            return False
        self.push_undo()
        m = sc.mesh_from_array(A1, o.color, o.name)
        m.id = o.id
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        if keep_fil:                                    # bleibt ein ueber die Kantenabrundung gerundetes Objekt
            m.fillet_src, m.fillet_r, m.fillet_steps = o.fillet_src, o.fillet_r, o.fillet_steps
            m.fillet_t0, m.fillet_state = list(o.fillet_t0), o.fillet_state
            m.merge_members = o.merge_members
        self.objs = [m if q is o else q for q in self.objs]
        self.sel = [m]
        P1 = sc.world_cpolys(m) if len(A1) <= self.SELR_POLY_MAX else []
        thr = s['base']['thr']
        E1 = fillet.find_sharp_edges(P1, thr) if P1 else []
        s['obj'] = m
        s['polys'], s['edges'], s['hover'] = P1, E1, None
        s['base'] = dict(polys=P1, edges=E1, chosen={}, corners={}, thr=thr, order=[])
        self._selr_calc_valid()
        self._selection_changed()
        self.hint('Ecke mit %s mm abgerundet%s' % (fmt(round(r_used, 2)), ' (Radius der Kantenabrundung)' if keep_fil else
                                                  (' - Radius verkleinert, %s mm passt hier nicht' % fmt(r) if r_used < 0.99 * r else
                                                   '')))
        self.request_redraw()
        return True

    def _selr_feature(self, o, bs, new_ch, new_co, new_order, h, r):
        """Rundung als nachtraeglich aenderbares Merkmal der Grundform (Rollkugel auf den echten Flaechen, siehe roundfeat).
        True = erledigt; False = Netzverfahren nehmen (STL, Sonderform, einzelne Ecken ...)."""
        from . import roundfeat, fillet
        if new_co or not new_ch or roundfeat.model_type(o) is None:
            return False
        if o.params.get('rnda') and int(o.params['rnda'][1]) <= 0:      # gefaste Grundform: kein Rundungs-Merkmal (siehe _selr_brep)
            return False
        src = o.clone()
        src.params = roundfeat._plain(o.params)
        src.touch()
        d = roundfeat.describe(src, bs['edges'], new_ch)
        if not d:
            return False
        q = o.clone()
        q.params = dict(src.params, rnd=d)
        q.touch()
        roundfeat.LAST.update(missing=0, info='')
        if roundfeat.base_polys(q) is None or roundfeat.LAST.get('missing'):
            return False
        P = sc.world_cpolys(q)
        if csg.HAVE_MANIFOLD and csg._to_manifold(P, {}) is None:
            return False
        eff, weg = {}, dict(roundfeat.LAST.get('eff') or {})
        if weg:                                                 # an einer Ecke begrenzt: welche Kante bekam welchen Radius?
            for i, v in new_ch.items():
                k_ = roundfeat.describe(src, bs['edges'], {i: v})
                if k_ and k_[0][0] in weg:
                    eff[i] = weg[k_[0][0]]
        if not self._selr_ok(bs, new_ch, P, r, eff or None):
            return False
        self.push_undo()
        q.sel_base = None
        self.objs = [q if x is o else x for x in self.objs]
        s = self.selr
        s['obj'] = q
        nb = dict(bs)
        nb['chosen'], nb['corners'], nb['order'] = new_ch, new_co, new_order
        s['base'] = nb
        self.sel = [q]
        s['polys'] = P
        s['edges'] = fillet.find_sharp_edges(P, bs['thr'])
        s['hover'] = None
        self._selr_calc_valid()
        self._selection_changed()
        rmin = min([float(r)] + [float(x) for j, x in eff.items() if j not in bs['chosen']])
        if fmt(round(rmin, 2)) != fmt(round(float(r), 2)):
            self.hint(('%s mit %s mm gefast%s' if self.selr_kind == 'c' else '%s mit %s mm abgerundet%s') % (
                'Kante', fmt(round(rmin, 2)), (' - Fase auf %s mm begrenzt (engste Stelle)' if self.selr_kind == 'c' else
                                               ' - Radius auf %s mm begrenzt (größer passt er nicht um die runden Ecken)') % fmt(round(rmin, 2))))
        elif self.selr_kind == 'c':
            self.hint('Kante mit %s mm gefast (bleibt änderbar: Details/Größe ändern rechnet neu)' % fmt(round(r, 2)))
        else:
            self.hint('Kante mit %s mm abgerundet (Rollkugel, bleibt änderbar: Details/Größe ändern rundet neu)' % fmt(round(r, 2)))
        self.request_redraw()
        return True

    def _draw_selr(self):
        if not self._selr_alive():
            return
        s, c, cam = self.selr, self.canvas, self.cam
        edges = s['edges']
        ve = s.get('valid_e')
        hov = s['hover']
        hot = set(hov[1]) if hov and hov[0] == 'edge' else set()
        if len(edges) <= 4000:
            for i, e in enumerate(edges):
                if i in hot or (ve is not None and not ve[i]) or not self._selr_visible(e, e['C0']):
                    continue
                sg = cam.segment(e['C0'], e['C1'])
                if sg:
                    c.create_line(sg, fill=HONEY, width=1)
        for i in hot:
            sg = cam.segment(edges[i]['C0'], edges[i]['C1'])
            if sg:
                c.create_line(sg, fill='#1a1a1a', width=7, capstyle='round')
                c.create_line(sg, fill='#ffd24a', width=4, capstyle='round')
        if s['mode'] == 'corner':
            seen = {}
            for e in edges:
                for P in (e['C0'], e['C1']):
                    seen.setdefault((round(P[0], 2), round(P[1], 2), round(P[2], 2)), [P, 0, e])[1] += 1
            for k3, e_ in s.get('virt_c') or []:
                k2 = (round(k3[0], 2), round(k3[1], 2), round(k3[2], 2))
                seen.setdefault(k2, [k3, 3, e_])
            vcs_ = s.get('valid_c')
            for k_, (P, cnt, e) in seen.items():
                if cnt < 3 or not self._selr_visible(e, P) or (vcs_ is not None and k_ not in vcs_):
                    continue
                pr = cam.project(P)
                if pr:
                    c.create_oval(pr[0] - 3, pr[1] - 3, pr[0] + 3, pr[1] + 3, fill=HONEY, outline='#1a1a1a')
            if hov and hov[0] == 'corner':
                pr = cam.project(hov[1])
                if pr:
                    c.create_oval(pr[0] - 8, pr[1] - 8, pr[0] + 8, pr[1] + 8, fill='#ffd24a', outline='#1a1a1a',
                                  width=2)

    # ---- Ausrichten (Tinkercad-Stil)
    def cmd_align_mode(self):
        if self.align:
            self._align_exit()
            return
        if len(self.sel) < 2:
            self.nein('Zum Ausrichten mindestens 2 Objekte ausw\u00e4hlen')
            return
        self.align = dict(stage='base', members=list(self.sel), base=None)
        self.b_align.set_active(True)
        self.hint('Ausrichten: Basisobjekt anklicken (bleibt stehen). Esc = beenden')
        self.request_redraw()

    def _align_exit(self):
        self.align = None
        self.b_align.set_active(False)
        self.hint('Ausrichten beendet')
        self.request_redraw()

    def _align_alive(self):
        """Objekte des Ausrichtens nach Rueckgaengig/Loeschen neu zuordnen -> True, solange es etwas auszurichten gibt"""
        a = self.align
        da = {o.id: o for o in self.objs}
        a['members'] = [da[o.id] for o in a['members'] if o.id in da]
        if a['base'] is not None:
            a['base'] = da.get(a['base'].id)
            if a['base'] is None:
                a['stage'] = 'base'
        if len(a['members']) >= 2:
            return True
        self.align = None
        self.b_align.set_active(False)
        return False

    @staticmethod
    def _align_vals(o, ax):
        mn, mx = o.aabb()
        return mn[ax], (mn[ax] + mx[ax]) / 2, mx[ax]

    def _align_done(self, ax, k):
        """Liegen alle anderen Objekte an diesem Punkt schon buendig? Dann ist er grau und tut nichts (0.181.0)."""
        a = self.align
        soll = self._align_vals(a['base'], ax)[k]
        return all(o is a['base'] or o.locked or abs(self._align_vals(o, ax)[k] - soll) < 1e-3 for o in a['members'])

    def _align_press(self, e):
        a = self.align
        if not self._align_alive():
            return
        h = self._pick_handle(e.x, e.y)
        if h and h.startswith('ax:') and a['stage'] == 'markers':
            _, ax, k = h.split(':')
            self._align_apply(int(ax), int(k))
            return
        o = self._pick_obj(e.x, e.y)
        if o is not None and o in a['members']:
            a['base'] = o
            a['stage'] = 'markers'
            self.hint('Punkt am Basisobjekt anklicken: die anderen Objekte richten sich daran aus')
            self.request_redraw()
            return
        self._align_exit()

    def _align_hover(self, e):
        """Maus ueber einem Ausricht-Punkt: gelber Ring und Hand (0.181.0) - graue Punkte (schon ausgerichtet) bleiben, wie sie sind."""
        a = self.align
        hot, cur = None, 'arrow'
        if a['stage'] == 'markers':
            h = self._pick_handle(e.x, e.y)
            if h and h.startswith('ax:'):
                ax, k = (int(v) for v in h.split(':')[1:])
                if self._align_done(ax, k):
                    self.hint('Hier liegen schon alle bündig: %s (%s)' % ('XYZ'[ax], ('Minimum', 'Mitte', 'Maximum')[k]))
                else:
                    hot, cur = (ax, k), 'hand2'
                    self.hint('Klick richtet die anderen Objekte hier aus: %s (%s)' % ('XYZ'[ax], ('Minimum', 'Mitte', 'Maximum')[k]))
        if hot is None and self._pick_obj(e.x, e.y) in a['members']:
            cur = 'hand2'                                 # anklicken macht es zum Basisobjekt
        self.canvas.configure(cursor=cur)
        if hot != a.get('hot'):
            a['hot'] = hot
            self.request_redraw()

    def _align_apply(self, ax, k):
        a = self.align
        base = a['base']
        if self._align_done(ax, k):                      # nichts zu tun: auch kein Rueckgaengig-Schritt
            self.hint('Hier liegen schon alle bündig: %s (%s)' % ('XYZ'[ax], ('Minimum', 'Mitte', 'Maximum')[k]))
            return
        target = self._align_vals(base, ax)[k]
        self.push_undo()
        for o in a['members']:
            if o is base or o.locked:
                continue
            o.pos[ax] += target - self._align_vals(o, ax)[k]
            o.touch()
        a['hot'] = None
        self.canvas.configure(cursor='arrow')
        self.hint('Ausgerichtet an %s (%s)' % ('XYZ'[ax], ('Minimum', 'Mitte', 'Maximum')[k]))
        self._sync_panel()
        self.request_redraw()

    ALIGN_OFF = 30                                       # Bildpunkte: so weit neben dem Basisobjekt stehen die Ausricht-Punkte

    def _align_points(self):
        """Weltpunkte der Ausricht-Punkte: {Achse: [Minimum, Mitte, Maximum]}. X und Y liegen auf Hoehe der Unterseite des Basisobjekts,
        knapp neben den Kanten auf der Seite der Kamera (vorher ein Stueck darunter - bei grossen Objekten weit weg, Nutzer 0.181.0); Z an
        der Ecke daneben. Der Abstand ist in Bildpunkten fest: bei jeder Groesse und jedem Zoom gleich nah."""
        from .selbox import _side
        a, cam = self.align, self.cam
        mn, mx = a['base'].aabb()
        mid = [(mn[i] + mx[i]) / 2 for i in range(3)]
        px_mm = cam.ok if cam.ortho else cam.k / max(cam.near, cam.to_view(mid)[2])
        off = self.ALIGN_OFF * OV / max(px_mm, 1e-9)
        near = a.setdefault('near', [None, None])
        for i in (0, 1):
            near[i] = _side(near[i], cam.eye[i] - mid[i], mx[i] - mn[i])
        sx, sy = near if cam.eye[2] >= mn[2] - 1e-6 else (-near[0], -near[1])      # von unten gesehen ist die andere Seite frei
        X = (mx[0] + off) if sx > 0 else (mn[0] - off)
        X2 = (mn[0] - off) if sx > 0 else (mx[0] + off)
        Y = (mx[1] + off) if sy > 0 else (mn[1] - off)
        v = [(mn[i], mid[i], mx[i]) for i in range(3)]
        return {0: [(q, Y, mn[2]) for q in v[0]], 1: [(X, q, mn[2]) for q in v[1]], 2: [(X2, Y, q) for q in v[2]]}

    def _draw_align(self):
        if not self._align_alive():
            return
        a, c, cam = self.align, self.canvas, self.cam

        def frame(o, col, width, dash):
            mn, mx = o.aabb()
            cs = [(x, y, z) for z in (mn[2], mx[2]) for y in (mn[1], mx[1]) for x in (mn[0], mx[0])]
            for i in range(8):
                for bit in (1, 2, 4):
                    if not i & bit:
                        sg = cam.segment(cs[i], cs[i | bit])
                        if sg:
                            c.create_line(sg, fill=col, width=width, dash=dash)

        for o in a['members']:
            if o is not a['base']:
                frame(o, HONEY, 1, (5, 3))
                lo, hi = o.aabb()
                cc = [(lo[i] + hi[i]) / 2 for i in range(3)]
                pr = cam.project(cc)
                if pr:   # Kreuz = Mitte des Sekundaerobjekts
                    x, y = pr[0], pr[1]
                    c.create_line(x - 7, y, x + 7, y, fill=HONEY, width=2)
                    c.create_line(x, y - 7, x, y + 7, fill=HONEY, width=2)
        if a['stage'] != 'markers':
            return
        frame(a['base'], '#2f7de0', 2, None)
        cols = ('#e0584f', '#2fb35a', '#3b82f0')
        r = 7 * OV
        late = []                                        # der Punkt unter der Maus kommt zuletzt: sein Ring liegt ueber allem
        for ax, pts3 in self._align_points().items():
            pts = [cam.project(p) for p in pts3]
            if all(pts):
                c.create_line(pts[0][0], pts[0][1], pts[2][0], pts[2][1], fill=cols[ax], width=max(1, round(OV)), dash=(3, 3))
            for k, pr in enumerate(pts):
                if pr:
                    done = self._align_done(ax, k)
                    late.append((a.get('hot') == (ax, k) and not done, not done, pr[0], pr[1], '#9aa0ab' if done else cols[ax], ax, k))
        for hot, _frei, x, y, col, ax, k in sorted(late, key=lambda q: q[:2]):
            tags = ('h', 'h:ax:%d:%d' % (ax, k))
            if hot:                                      # gelbe Umrandung mit feinem dunklen Rand (auf jedem Hintergrund zu sehen)
                q = r + 5 * OV
                c.create_oval(x - q, y - q, x + q, y + q, fill='#ffd21f', outline='#5a4300', width=max(1, round(OV)), tags=tags)
            c.create_oval(x - r, y - r, x + r, y + r, fill=col, outline='#ffffff', width=max(1, round(2 * OV)), tags=tags)

    # Kantenabrundung in den Eigenschaften: feste Stufen (mm)
    FIL_LEVELS = ((0.0, 'Keine Rundung'), (0.5, 'Geringe Rundung'), (1.0, 'Mittlere Rundung'), (2.0, 'Große Rundung'))     # seit 0.107.0 (vorher 0,3 / 0,6 / 1)
    FIL_STEPS_MAX = 16
    # Art der Kantenbearbeitung. Abgelegt wird die Fase als "Schritte 0" - so traegt jedes (Mass, Schritte)-Paar die Art mit
    # (Merkmal rnda / rndg, fillet_steps, Datei, Rueckgaengig), ohne neues Feld.
    FIL_KINDS = (('r', 'Abrundung (Fillet)', 'Kanten rund machen: eine Kugel rollt an der Kante entlang'),
                 ('c', 'Fase (Chamfer)', 'Kanten schräg abnehmen: gleicher Abstand von der Kante auf beiden Flächen'))

    def _fil_kind_show(self, kind):
        """Art im Feld zeigen (ohne etwas zu rechnen): Knoepfe, Beschriftung der Stufen, Feinheit nur bei der Abrundung."""
        kind = 'c' if kind == 'c' else 'r'
        self.fil_kind = kind
        try:
            for kd, b in self.fil_kind_btns.items():
                b.set_active(kd == kind)
            for val, lab in self.FIL_LEVELS:
                b = self.fil_btns.get(val)
                if b is None:
                    continue
                b.configure(text=lab if kind == 'r' else lab.replace('Rundung', 'Fase'))
                b._hint = ('Kanten aller Seiten abrunden: %s' if kind == 'r' else 'Kanten aller Seiten fasen: %s') % (
                    'aus' if val == 0 else '%s mm' % fmt(val))
            if kind == 'c':
                self.fil_fine_lab.pack_forget()
                self.fil_fine_row.pack_forget()
            elif not self.fil_fine_row.winfo_manager():
                self.fil_fine_lab.pack(fill='x')
                self.fil_fine_row.pack(fill='x', pady=(0, 2))
        except (tk.TclError, AttributeError):
            pass

    def _fil_kind_set(self, kind):
        """Knopf Abrundung / Fase: Art merken; ist die Auswahl schon bearbeitet, mit demselben Mass in die andere Art umrechnen."""
        if kind == self.fil_kind:
            return
        self._fil_kind_show(kind)
        sel = [o for o in self.sel if not o.locked]
        rs = next((sc.round_state(o) for o in sel if sc.round_state(o) and sc.round_state(o)[0] > 0), None)
        if rs:
            self.var['fillet'].set(fmt(rs[0]))
            self._fil_gesture = True
            self._fil_apply()
    FIL_FINENESS = ((4, 'Grob', 'Rundung mit 4 Schritten: schnell (Standard)'),
                    (10, 'Fein', 'Rundung mit 10 Schritten: glatt'),
                    (16, 'Sehr fein', 'Rundung mit 16 Schritten: sehr glatt (mehr Flächen, etwas langsamer)'))

    def _fil_fineness(self, st):
        """Knopf Grob/Fein: Feinheit merken und eine vorhandene Rundung neu berechnen."""
        self.var['fsteps'].set(str(st))
        self.fil_steps_pref = st                          # gilt fuer diese Auswahl (seit 0.120.0 nicht mehr gespeichert: Start = Grob)
        self._fil_steps_sync(st)
        rounded = [o for o in self.sel if sc.round_state(o) and sc.round_state(o)[1] > 0 and not o.locked]
        if rounded and st != sc.round_state(rounded[0])[1]:
            self._fil_gesture = True
            r0 = sc.round_state(rounded[0])[0]
            self._fil_later(lambda: self.cmd_fillet(r0, steps=st))          # nach dem Klick rechnen (siehe _fil_level)

    def _fil_steps_sync(self, st):
        st = int(st or 0)
        near = min((v for v, _l, _t in self.FIL_FINENESS), key=lambda v: abs(v - st))   # naechste Stufe hervorheben
        for v, b in getattr(self, 'fil_step_btns', {}).items():
            try:
                b.set_active(v == near)
            except tk.TclError:
                pass

    def _fil_mesh_tip(self, w):
        """Kurzer Hinweis neben dem Knopf: bei importierten Netzen (STL/OBJ) kann das Runden etwas dauern."""
        if self._fil_tip is not None:
            try:
                self._fil_tip.destroy()
            except tk.TclError:
                pass
            self._fil_tip = None
        if w is not None and self.sel:                      # Maus ueber einem Rundungs-Knopf: Hilfsprozess der exakten Rundung
            try:                                            # (hc.brep) schon starten - dann wartet der Klick nicht auf ihn
                from . import brep
                brep.warm()
            except Exception:  # noqa
                pass
        if w is None or not self.sel:
            return
        if not any(o.kind == 'mesh' or (o.fillet_src is not None and o.fillet_src.kind == 'mesh') for o in self.sel):
            return
        try:
            tw = tk.Toplevel(self)
            tw.wm_overrideredirect(True)
            try:
                tw.attributes('-topmost', True)
            except tk.TclError:
                pass
            tk.Label(tw, text='Hinweis: Importierte Modelle (STL/OBJ) bestehen aus vielen Dreiecken -\n'
                              'das Runden kann hier etwas dauern (große Modelle bis etwa eine halbe Minute).',
                     bg=PANEL2, fg=FG, font=FONT, padx=8, pady=5, justify='left', highlightthickness=1,
                     highlightbackground=HONEY).pack()
            tw.update_idletasks()
            tw.wm_geometry('+%d+%d' % (w.winfo_rootx() + w.winfo_width() + 8, w.winfo_rooty() - 4))
            self._fil_tip = tw
        except tk.TclError:
            self._fil_tip = None

    def _fil_level(self, val):
        """Knopf einer Rundungsstufe: sofort anwenden (0 = Rundung entfernen)."""
        self._fil_mesh_tip(None)
        if not self.sel:
            return
        self.var['fillet'].set(fmt(val))
        self._fil_btn_sync(val)
        self._fil_gesture = True
        # die Rechnung erst NACH dem Klick beginnen (der Knopf kehrt sofort zurueck): Tk verarbeitet das Loslassen der Maus dann
        # normal, und waehrend der Rechnung wirken "Abbrechen" und Esc zuverlaessig (seit 0.119.0)
        self._fil_later(self._fil_apply)

    def _fil_later(self, fn):
        """Rechnung eines Rundungs-Knopfs im Leerlauf beginnen (einmal - ein zweiter Klick vorher ersetzt den ersten)."""
        job = getattr(self, '_fil_idle', None)
        if job is not None:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass

        def run():
            self._fil_idle = None
            fn()
        self._fil_idle = self.after_idle(run)

    def _fil_btn_sync(self, r):
        for val, b in getattr(self, 'fil_btns', {}).items():
            try:
                b.set_active(abs(float(r or 0.0) - val) < 1e-6)
            except tk.TclError:
                pass

    # ---- Schieberegler (Live-Vorschau)
    def _sync_fil_scales(self, o):
        src = o.fillet_src if o.fillet_src is not None else o
        mn, mx = src.aabb()
        lim = 0.45 * min(mx[i] - mn[i] for i in range(3))
        self._syncing = True
        try:
            self._fil_lim = float(max(1, min(5, int(lim))))
            self.fil_scale.configure(to=self._fil_lim)
            rs_ = sc.round_state(o) or (0.0, self.fil_steps_pref)
            if rs_[0] > 0:
                self._fil_kind_show('c' if int(rs_[1]) <= 0 else 'r')      # das Objekt zeigt, wie es bearbeitet ist
            st_ = rs_[1] if int(rs_[1]) > 0 else self.fil_steps_pref
            self.fil_scale.set(min(self._fil_lim, rs_[0]))
            self.steps_scale.set(min(self.FIL_STEPS_MAX, st_))
            self._fil_btn_sync(rs_[0])
            self._fil_steps_sync(st_)
        finally:
            self._syncing = False

    def _fil_scale_cmd(self, val):
        if self._syncing or not self.sel:
            return
        rr = int(round(float(val)))              # Regler: nur ganze Millimeter
        self._syncing = True
        try:
            self.fil_scale.set(rr)
        finally:
            self._syncing = False
        self.var['fillet'].set(fmt(rr))
        self._fil_schedule()

    def _steps_scale_cmd(self, val):
        if self._syncing or not self.sel:
            return
        self.var['fsteps'].set(str(int(round(float(val)))))
        self._fil_schedule()

    def _fil_schedule(self):
        if self._fil_job:
            self.after_cancel(self._fil_job)
        self._fil_job = self.after(600, self._fil_apply)

    def _fil_apply(self):
        self._fil_job = None
        sel = [o for o in self.sel if not o.locked]
        if not sel:
            return
        try:
            r = float(self.var['fillet'].get().replace(',', '.'))
            r = 0.0 if r <= 0 else max(0.1, min(5.0, r))
            st = int(max(1, min(self.FIL_STEPS_MAX, round(float(self.var['fsteps'].get().replace(',', '.'))))))
        except ValueError:
            return
        if self.fil_kind != 'c':
            self.fil_steps_pref = st
        if r <= 0 and not any(sc.has_round(o) for o in sel):
            return
        push = self._fil_gesture
        self._fil_gesture = False
        self.cmd_fillet(r, push=push, steps=st, kind=self.fil_kind)

    # ---- Kantenabrundung
    def _fillet_text_surface(self, o):
        """Flaeche fuer angeschmiegten Text beim Runden: alle sichtbaren Objekte ausser dem Text selbst (nach Kennung - gerundet
        wird eine Kopie des Textes)."""
        from . import textfit
        tg = [q for q in self.objs if q.id != o.id and not q.hidden]
        key = ('fil', o.id) + tuple((q.id, q.version) for q in tg)
        c = getattr(self, '_fil_surf', None)
        if c is None or c[0] != key:
            c = self._fil_surf = (key, textfit.Surface(tg))
        return c[1]

    def cmd_fillet(self, r, push=True, steps=None, kind='r'):
        """Kanten aller Seiten bearbeiten: kind 'r' = abrunden (Radius r), 'c' = fasen (Abstand r); r = 0 entfernt beides."""
        from . import fillet
        fillet.TEXT_SURFACE = self._fillet_text_surface
        sel = [o for o in self.sel if not o.locked]
        if not sel:
            return
        if kind == 'c':
            steps = 0                                       # Schritte 0 = Fase (siehe FIL_KINDS)
        else:
            steps = int(max(1, min(self.FIL_STEPS_MAX, steps or self.fil_steps_pref)))
        if r > 0:
            r = max(0.1, min(5.0, float(r)))
        from . import busy
        if busy.active():                                   # laeuft schon eine Rechnung (Doppelklick): nichts Neues beginnen
            return
        if push:
            self.push_undo()
        else:
            self._set_dirty(True)                           # Regler weiter gezogen: gleicher Schritt, aber wieder ungespeichert
        self.configure(cursor='watch')
        self.hint('Kanten werden berechnet ...')
        self.update_idletasks()
        msgs, new_sel = [], []
        objs0, sel0 = list(self.objs), list(self.sel)
        self._fil_merk = self._fil_leer()
        # Fortschritt unten links und "Abbrechen" (seit 0.119.0): die Rechnung laeuft im Hilfsprozess, das Fenster bleibt bedienbar
        self._busy_begin()
        try:
            for o in sel:
                res = self._fillet_one(o, r, msgs, fillet, steps)
                self.objs = [res if q is o else q for q in self.objs]
                new_sel.append(res)
        except busy.Cancelled:                              # abgebrochen: alles wie vor dem Klick
            self.objs, self.sel = objs0, sel0
            if push and self.undo_stack:
                self.undo_stack.pop()
            self._selection_changed()
            self.request_redraw()
            self.hint('Rundung abgebrochen - alles wie vorher')
            return
        except Exception as ex:  # noqa
            messagebox.showerror('Kantenabrundung', 'Berechnung fehlgeschlagen:\n%s' % ex)
            if push and self.undo_stack:
                self.undo_stack.pop()
            return
        finally:
            self._busy_end()
            self.configure(cursor='')
        self.sel = new_sel
        self._selection_changed()
        self.hint(' | '.join(msgs) if msgs else ('Kanten gefast (%s mm)' if (kind == 'c' and r > 0) else 'Kanten abgerundet (%s mm)') % fmt(r))
        if r > 0:
            self._fil_biene(r, kind == 'c', all(a is b for a, b in zip(sel, new_sel)))

    @staticmethod
    def _fil_leer():
        """Was bei einer Kantenabrundung nicht ging wie gewuenscht: kleiner = kleinstes Mass / gewuenschtes, ganz = ueberall so klein,
        scharf = so viele Kantenzuege blieben scharf (viel = ein grosser Teil), teile = Text, warum nur die Teile einer Gruppe gerundet
        sind, nichts = Grund, warum (etwas) unveraendert blieb"""
        return dict(kleiner=1.0, ganz=False, scharf=0, viel=False, teile='', nichts='')

    def _fil_name(self, r, fase=False):
        """Wie der Nutzer das Mass kennt: „Mittlere Rundung“ (1 mm), sonst nur 1,3 mm"""
        lab = next((n for v, n in self.FIL_LEVELS if v > 0 and abs(v - r) < 0.005), None)
        mm = '%s mm' % fmt(round(r, 2))
        return mm if lab is None else ('„%s“ (%s)' if i18n.LANG == 'de' else '“%s” (%s)') % (T(lab.replace('Rundung', 'Fase') if fase else lab), mm)

    def _bee_karte(self, titel, text, tipps=(), zeile=None):
        """Karte der Biene (hc.blase) neben dem Maskottchen, als spraeche es selbst - unten oder oben, je nachdem, wo es steht. Ist es aus,
        erscheint die Karte trotzdem: in der linken Ecke, in der der Ansichtswuerfel nicht steht. (Am Mauszeiger waere sie nach einer
        laengeren Rechnung irgendwo, neben dem Knopf verdeckte sie das Objekt.) -> die Karte oder None"""
        from . import blase
        c = self.canvas
        x0, y0 = c.winfo_rootx(), c.winfo_rooty()
        w = blase.zeige(self, titel, text, tipps, x0, y0, 16000, zeile)
        if w is not None:
            from . import wartewache
            x, y = wartewache.platz(self._bee_ecke(), w.winfo_reqwidth(), w.winfo_reqheight(), c.winfo_width(), c.winfo_height())
            w.geometry('+%d+%d' % (x0 + x, y0 + y))
        return w

    def _bee_ecke(self):
        """Wo spricht die Biene? (hc.wartewache.platz) - dazu Groessenfaktor und Schrifthoehe fuer die Karte aus dem Hintergrund"""
        return dict(x=px(self, 20), y=px(self, 8), rechts=px(self, 80), unten=bool(self.cam.vc_top), f=ui_factor(self),
                    neben=int(self._bee_origin()[0]) + self._bee_px() + px(self, 4) if self._bee_visible() else None,
                    em=int(round(FONT[1] * float(self.tk.call('tk', 'scaling')))))

    def _wache_takt(self):
        """Haelt eine Rechnung das Fenster an, meldet sich die Biene aus dem Hintergrund (hc.wartewache); hier: ihr Platz, jede Sekunde neu"""
        if sys.platform != 'win32':
            return
        try:
            ecke, w = self._bee_ecke(), self.__dict__.get('_wache')
            if w is None:
                from . import wartewache
                self._wache = wartewache.Wache(int(self.frame(), 16), self.canvas.winfo_id(), ecke)
                self._wache.start()
            else:
                w.ecke = ecke
        except Exception as ex:   # noqa - nur eine Zugabe
            print('Wartewache:', ex, file=sys.stderr)
            return
        self.after(1000, self._wache_takt)

    WARTE_AB = 5.0                                          # so viele Sekunden, dann sagt die Biene, dass noch gerechnet wird

    def _warte_biene(self, sek):
        """Eine Rechnung dauert laenger: die Biene sagt, dass es weitergeht (Nutzer, 0.185.2: „So denkt der nicht das programm sei
        abgestürzt“). Aus progress(), also ueberall, wo unten links der Balken laeuft. Die Sekunden zaehlen mit; die Karte bleibt bis zum Ende"""
        from . import blase, busy
        w = blase.offen(self)
        if sek < self.WARTE_AB or not self.winfo_viewable():
            return
        zeile = T('Läuft seit %d s') % int(sek)
        if w is not None and w is self.__dict__.get('_warte_w'):
            if w.zeile.cget('text') != zeile:
                w.zeile.configure(text=zeile)
            return
        self._warte_w = self._bee_karte(
            'Einen Moment bitte, ich rechne noch', 'Das hier dauert etwas länger. Es ist alles in Ordnung, HoneyCAD ist nicht abgestürzt.',
            ('Zu lange? Unten links auf „Abbrechen“ klicken oder Esc drücken: Dann bleibt alles, wie es war',) if busy.cancellable() else (), zeile)

    def _warte_zu(self):
        from . import blase
        w = self.__dict__.pop('_warte_w', None)
        if w is not None and blase.offen(self) is w:
            blase.zu(self)

    def _fil_biene(self, r, fase, unveraendert):
        """Kantenabrundung ging nicht so wie gewuenscht: die Biene sagt es freundlich (Nutzer, 0.185.1: „dass "Mittlere Rundung"
        zum beispiel nicht möglich ist bei dem objekt und stattdessen eine geringere rundung gewählt wurde. Es gäbe ja noch selektives
        glätten..“). Die Angaben sammeln _fillet_one und seine Helfer in _fil_merk. -> die Karte oder None"""
        from . import blase
        k = self._fil_merk

        zeige = self._bee_karte
        soll, ist = self._fil_name(r, fase), self._fil_name(r * k['kleiner'], fase)
        kl = k['kleiner'] < 0.995
        einzeln = 'Für einzelne Kanten gibt es „Selektives Glätten“ (Taste R): einschalten und die Kante anklicken'
        if unveraendert and k['nichts'] == 'keine':
            return zeige('Hier gibt es nichts zu runden', 'Dieses Objekt hat keine scharfen Kanten.')
        if unveraendert and k['nichts']:
            text = {'viel': 'Das Objekt hat dafür zu viele Flächen. Ich habe es unverändert gelassen.',
                    'schrift': 'Die Schrift ist zu fein: Die Striche sind dünner als die kleinste Rundung. Mach den Text größer, dann klappt es.',
                    }.get(k['nichts']) or T('%s würde dieses Objekt beschädigen, auch kleinere Maße wurden nicht sauber. '
                                            'Ich habe es unverändert gelassen.') % soll
            return zeige('Alle Kanten auf einmal klappt hier leider nicht', text, () if k['nichts'] == 'schrift' else (einzeln,))
        s = []
        if kl and k['ganz']:
            titel = 'Etwas kleiner gefast' if fase else 'Etwas kleiner gerundet'
            s.append(T('%s passt bei diesem Objekt leider nicht. Damit es sauber wird, habe ich %s genommen.') % (soll, ist))
        elif kl:
            titel = 'Gefast, an engen Stellen kleiner' if fase else 'Gerundet, an engen Stellen kleiner'
            s.append(T('Für %s ist nicht überall Platz. An den engen Stellen habe ich weniger genommen (bis hinunter zu %s mm).')
                     % (soll, fmt(round(r * k['kleiner'], 2))))
        if k['scharf']:
            if not kl:
                titel = 'Nicht alle Kanten ließen sich runden' if k['viel'] else 'Fast alle Kanten sind fertig'
            s.append(T('An einer Stelle blieb die Kante scharf, dort ging es nicht sauber.') if k['scharf'] == 1 else
                     T('An vielen Stellen blieben die Kanten scharf, dort ging es nicht sauber.') if k['scharf'] > 25 else
                     T('An %d Stellen blieben die Kanten scharf, dort ging es nicht sauber.') % k['scharf'])
        if k['teile'] and not s:
            titel = 'Nur die einzelnen Teile sind gerundet'
            s.append(k['teile'])
        if k['nichts'] not in ('', 'keine'):
            titel = titel if s else 'Nicht alles ließ sich runden'
            s.append('Ein Teil hätte dabei Schaden genommen, es ist unverändert geblieben.')
        return zeige(titel, ' '.join(s), (einzeln,)) if s else None

    def _fil_netz(self, nz, r, fase, msgs):
        """Angaben der Rundung ueber das Netz (fillet.LAST['netz'], hc.netzrund) fuer Hinweiszeile und Biene uebernehmen"""
        k = self._fil_merk
        if not nz:
            return
        if nz.get('fail'):
            k['nichts'] = 'keine' if nz['fail'] == 'keine Kante' else 'kaputt'
            m_ = 'Nicht möglich, ohne das Objekt zu beschädigen - es bleibt, wie es war'
            if k['nichts'] == 'kaputt' and m_ not in msgs:
                msgs.append(m_)
            return
        neu = []
        if nz['klein'] > 0.002:
            ganz = nz['r'] < 0.995 * r
            x = nz['r'] if ganz else nz['rmin']
            if x / r < k['kleiner'] and nz['klein'] > 0.05:                      # (ein paar winzige Kanten: nur die Zeile unten links)
                k['kleiner'], k['ganz'] = x / r, ganz
            neu.append((('Fase auf %s mm verkleinert, damit es sauber wird' if fase else
                         'Radius auf %s mm verkleinert, damit es sauber wird') if ganz else
                        'Fase auf %s mm begrenzt (engste Stelle des Körpers)' if fase else
                        'Radius auf %s mm begrenzt (engste Stelle des Körpers)') % fmt(round(x, 2)))
        if nz['zuege'] is None and nz['scharf'] > 0.03:                          # (grosse Netze: nur der Anteil ist gemessen)
            k['scharf'] += 26
            k['viel'] = k['viel'] or nz['scharf'] > 0.15
            neu.append('An vielen Stellen war keine Rundung möglich')
        elif nz['scharf'] > 0.004 and nz['zuege'] or nz.get('messer'):
            zahl = (int(nz['zuege']) if nz['scharf'] > 0.004 else 0) + int(nz.get('messer') or 0)        # (messer: Raender, zu spitz zum Runden)
            k['scharf'] += zahl
            k['viel'] = k['viel'] or nz['scharf'] > 0.15
            neu.append('An %d Kanten war keine Rundung möglich' % zahl)
        msgs.extend(m_ for m_ in neu if m_ not in msgs)

    def _fil_exakt(self, info, r):
        """Dasselbe fuer die exakte Rundung (hc.brep, hc.ballround): info wie in _brep_notes"""
        k = self._fil_merk
        if not info or not info.get('brep'):
            return
        x = float(info.get('rmin', 0.0) or 0.0) * float(info.get('km', 1.0) or 1.0) / max(1e-9, float(r))
        if not info.get('full') and 0 < x < 0.995 and x < k['kleiner']:
            k['kleiner'], k['ganz'] = x, False
        if info.get('sharp'):
            k['scharf'] += int(info['sharp'])

    def _fil_progress(self, i, n):
        if i % 8 == 0 or i == n:
            from . import busy
            if busy.active():                               # (Anzeige und „Abbrechen“ der laufenden Rechnung)
                if busy.tick(0.05 + 0.85 * i / max(1, n), T('Kanten werden berechnet ... %d / %d') % (i, n)):
                    raise busy.Cancelled()
            else:
                self.progress(i / max(1, n), 'Kanten werden berechnet ... %d / %d' % (i, n))

    def _fillet_one(self, o, r, msgs, fillet, steps=8):
        src = None
        if o.fillet_src is not None and o.fillet_state is not None:
            same = (all(abs(a - b) < 1e-2 for a, b in zip(o.size, o.fillet_state[0])) and
                    all(abs(a - b) < 1e-6 for a, b in zip(o.rot, o.fillet_state[1])))
            if same:
                src = o.fillet_src.clone()
                for i in range(3):
                    src.pos[i] += o.pos[i] - o.fillet_t0[i]
                src.touch()
        restored = src is not None
        if src is None:
            src = o.clone()
        src.fillet_src, src.fillet_r, src.fillet_t0, src.fillet_state = None, 0.0, None, None
        # Toleranz (hc.offset) kommt immer zuletzt: gerundet wird die Nennform, danach bekommt das Ergebnis die Toleranz wieder
        # (sonst ging sie beim Runden/Neurunden verloren und das Teil blieb um den Rand verschoben - Pruefung 2026-12-12)
        tol_ = o.params.get('offs')
        if src.params.pop('offs', None) is not None:
            src.touch()

        def keep_tol(x):
            if tol_ and x is not None and x is not o:
                x.params['offs'] = tol_
                x.touch()
            return x
        feat = self._fillet_feature(src, o, r, steps, msgs, fillet)
        if feat is not None:
            return keep_tol(feat)
        if r <= 0:
            if not restored:
                msgs.append('Keine Rundung vorhanden')
                return o
            src.id, src.name = o.id, o.name
            src.hole, src.hidden, src.locked = o.hole, o.hidden, o.locked
            src.touch()
            return keep_tol(src)
        m = self._round_src(src, r, steps, o, msgs, fillet)
        if m.fillet_src is None:        # nichts gerundet -> Original behalten
            return o
        m.id = o.id
        m.merge_members = o.merge_members
        if o.recolor:
            m.set_color(o.recolor)
        return keep_tol(m)

    def _fillet_feature(self, src, o, r, steps, msgs, fillet):
        """Kantenabrundung als MERKMAL (wie Selektives Glaetten, Rollkugel auf den echten Flaechen - siehe roundfeat):
        Grundform -> params['rnda'] = (r, Schritte); Gruppe -> jedes Teil einzeln (rekursiv), danach Gruppe neu berechnen.
        Das Objekt bleibt Grundform/Gruppe (Details, Groesse ... weiter aenderbar). None = hier nicht moeglich (Netzverfahren)."""
        from . import roundfeat
        if roundfeat.model_type(src) is not None or roundfeat.mesh_feature(src):
            q = src.clone()
            q.id, q.name = o.id, o.name
            q.hole, q.hidden, q.locked = o.hole, o.hidden, o.locked
            q.params = {k: v for k, v in src.params.items() if k not in ('rnda', 'rndx')}
            q.sel_base = None
            if r > 0:
                q.params['rnda'] = (float(r), int(steps))
            q.touch()
            if r > 0:
                roundfeat.LAST.update(missing=0, info='', brep=None)
                if roundfeat.base_polys(q) is None:
                    nz = roundfeat.LAST.get('netz')
                    if nz and nz.get('fail'):               # geht nicht, ohne das Teil zu zerstoeren: es bleibt, wie es war
                        self._fil_netz(nz, r, steps <= 0, msgs)
                        return o
                    return None
                if csg.HAVE_MANIFOLD and csg._to_manifold(sc.world_cpolys(q), {}) is None:
                    return None
                rmax = roundfeat.max_radius(q)
                nz = roundfeat.LAST.get('netz')
                if nz:                                      # ueber das Netz gerundet (hc.netzrund)
                    self._fil_netz(nz, r, steps <= 0, msgs)
                    if nz['r'] < 0.995 * r:                 # die Eigenschaften zeigen das Mass, das wirklich drin steckt
                        roundfeat.auf_mass(q, math.floor(nz['r'] * 1000.0 + 0.01) / 1000.0)
                elif roundfeat.LAST.get('brep'):              # exakt gerundet (hc.brep): eigene Hinweise (Radius begrenzt ...)
                    self._fil_exakt(roundfeat.LAST['brep'], r)
                    for m_ in self._brep_notes(roundfeat.LAST['brep'], r):
                        if m_ not in msgs:
                            msgs.append(m_)
                elif r > rmax + 1e-9:
                    if rmax / r < self._fil_merk['kleiner']:
                        self._fil_merk.update(kleiner=rmax / r, ganz=True)
                    m_ = 'Radius auf %s mm begrenzt (kleinste Ma\u00dfe)' % fmt(round(rmax, 2))
                    if m_ not in msgs:
                        msgs.append(m_)
            return q
        if src.kind == 'group' and src.children:
            g = src.clone()
            g.id, g.name = o.id, o.name
            g.hole, g.hidden, g.locked = o.hole, o.hidden, o.locked
            if r > 0 and self._group_has_cuts(g, r):
                whole = self._fillet_group_whole(g, src, r, steps, msgs, fillet)
                if whole is not None:
                    return whole
            k = [abs(g.size[i]) / max(g.s0[i], 1e-9) for i in range(3)]
            km = (k[0] * k[1] * k[2]) ** (1.0 / 3.0) or 1.0          # Massstab der Gruppe: Radius gilt in mm am fertigen Objekt
            sub, kids = [], []
            import numpy as _np
            tris = {}
            if r > 0:
                for c in g.children:
                    if not c.hole:
                        try:
                            s_ = sc.sharp_equiv(c) or c
                            if s_.params.get('rnd') or s_.params.get('rnda'):
                                s_.params = roundfeat._plain(s_.params)
                                s_.touch()
                            tris[id(c)] = _np.asarray(sc.world_tri_array(s_)[0], dtype=_np.float64).reshape(-1, 3, 3)
                        except Exception:  # noqa
                            pass
            for c in g.children:
                if c.hole:
                    kids.append(c)                                  # Loecher sind Schneidwerkzeuge - bleiben scharf
                    continue
                q = self._fillet_one(c, r / km if r > 0 else 0.0, sub, fillet, steps)
                if r > 0 and q.params.get('rnda') and roundfeat.model_type(q) is not None:
                    # Kanten, die buendig an einem Nachbarteil liegen, bleiben scharf (sonst Rille an der Naht)
                    fk = roundfeat.flush_keys(q, [t for i_, t in tris.items() if i_ != id(c)])
                    if fk:
                        q.params['rndx'] = fk
                        q.touch()
                kids.append(q)
            for m_ in sub:
                if m_ != 'Keine Rundung vorhanden' and m_ not in msgs:
                    msgs.append(m_)
            g.children = kids
            g.params = {k_: v for k_, v in src.params.items() if k_ not in ('rnda', 'rndg')}
            if r > 0:
                g.params['rnda'] = (float(r), int(steps))
            if not self._gruppe_bauen(g, sc.regroup):
                return None
            return g
        return None

    @staticmethod
    def _group_has_cuts(g, r):
        """Hat die Gruppe Schnittkanten - also Loecher oder Teile, die sich durchdringen oder beruehren? Nur dann wird der
        ganze zusammengefuegte Koerper gerundet (einzeln stehende Teile rundet jedes fuer sich wie bisher)."""
        kids = [c for c in g.children if not c.hidden]
        solids = [c for c in kids if not c.hole]
        if not solids:
            return False
        if any(c.hole for c in kids):
            return True
        bb = [c.aabb() for c in solids]
        pad = 2.0 * float(r)
        for i in range(len(bb)):
            for j in range(i + 1, len(bb)):
                if all(bb[i][0][a] <= bb[j][1][a] + pad and bb[j][0][a] <= bb[i][1][a] + pad for a in range(3)):
                    return True
        return False

    def _fillet_group_whole(self, g, src, r, steps, msgs, fillet):
        """Kantenabrundung des GANZEN zusammengefuegten Koerpers (exakte Rollkugel, hc.ballround): die Teile bleiben scharf,
        gerundet wird das Ergebnis - auch die Kanten, die erst durch das Zusammenfuegen und Ausschneiden entstanden sind.
        Die Gruppe merkt sich Radius und Schritte (params['rndg']) und bleibt Gruppe. None = nicht moeglich (dann rundet der
        Aufrufer wie bisher nur die Teile)."""
        sub, kids = [], []
        for c in g.children:
            kids.append(c if c.hole else self._fillet_one(c, 0.0, sub, fillet, steps))       # Teile ohne eigene Rundung
        q = g.clone()
        q.children = kids
        q.params = {k_: v for k_, v in src.params.items() if k_ not in ('rnda', 'rndg')}
        q.params['rnda'] = (float(r), int(steps))
        q.params['rndg'] = (float(r), int(steps))
        self.hint('Kanten des ganzen K\u00f6rpers werden berechnet ...')
        self.update_idletasks()
        try:
            ok = self._gruppe_bauen(q, sc.regroup)
        except Exception:  # noqa
            ok = False
        st = sc.GROUP_ROUND
        if not ok or not st.get('ok'):
            m_ = self._round_why(st.get('msg', ''))
            if st.get('wall'):                              # vorab erkannt: Wand zu duenn fuer diesen Radius (ballround.thin_walls)
                from . import ballround as _br
                w_ = float(st['wall'])
                m_ = ('Schnittkanten nicht gerundet (Wand nur etwa %s mm dick - Radius höchstens %s mm) - nur die Teile sind gerundet'
                      % (fmt(round(w_, 2)), fmt(max(0.1, math.floor(w_ / _br.THIN_WALL * 20.0) / 20.0))))
            if m_ not in msgs:
                msgs.append(m_)
            self._fil_merk['teile'] = T(m_)
            return None
        self._fil_exakt(st.get('info'), r)
        if st.get('thin'):
            m_ = 'D\u00fcnne Stellen (schmaler als der doppelte Radius) wurden dabei abgetragen oder gef\u00fcllt'
            if m_ not in msgs:
                msgs.append(m_)
        for m_ in self._brep_notes(st.get('info'), r):
            if m_ not in msgs:
                msgs.append(m_)
        return q

    @staticmethod
    def _brep_notes(info, r):
        """Hinweise der exakten Rundung (hc.brep): Stege abgetragen, Radius begrenzt, Kanten scharf geblieben."""
        out = []
        if not info or not info.get('brep'):
            return out
        km = float(info.get('km', 1.0) or 1.0)
        rmin = float(info.get('rmin', 0.0) or 0.0) * km
        if info.get('fins'):
            out.append('Auslaufende dünne Stege (dünner als der doppelte Radius) wurden abgetragen')
        if not info.get('full') and 0 < rmin < float(r) * 0.999:
            out.append(('Fase auf %s mm begrenzt (engste Stelle des Körpers)' if info.get('chamfer')
                        else 'Radius auf %s mm begrenzt (engste Stelle des Körpers)') % fmt(round(rmin, 2)))
        if info.get('sharp'):
            out.append('An %d Kanten war keine Rundung möglich' % int(info['sharp']))
        if info.get('caps') and float(info.get('cap_min', 0.0) or 0.0) * km < 0.5 * max(rmin, 1e-9):
            # sehr kurze Kanten zwischen Ecken (seit 0.120.0, corner_caps): dort ist der volle Radius nicht moeglich
            out.append('An %d sehr kurzen Kanten kleiner gerundet (dort ist kein Platz für den vollen Radius)' % int(info['caps']))
        if info.get('folds'):                                # gefaltete Eckflaeche, die auch die Nachbesserung nicht glatt bekam
            out.append('An %d Stellen ist die Rundung nicht ganz sauber (dort treffen sich vier oder mehr Kanten)' % int(info['folds']))
        return out

    @staticmethod
    def _round_why(msg):
        """Hinweis, warum die Schnittkanten einer Gruppe nicht gerundet wurden (dann sind nur die Teile gerundet)."""
        m_ = str(msg or '')
        if 'Zeitueberschreitung' in m_:
            return 'Schnittkanten nicht gerundet (die Berechnung dauert zu lange) - nur die Teile sind gerundet'
        if 'duenne Stellen' in m_:
            return 'Schnittkanten nicht gerundet (Radius zu gro\u00df f\u00fcr d\u00fcnne Stellen) - nur die Teile sind gerundet'
        if 'zu viele Dreiecke' in m_:
            return 'Schnittkanten nicht gerundet (zu viele Fl\u00e4chen) - nur die Teile sind gerundet'
        if 'kein geschlossener' in m_:
            return 'Schnittkanten nicht gerundet (Netz nicht geschlossen) - nur die Teile sind gerundet'
        if 'keine scharfen Kanten' in m_:
            return 'Schnittkanten nicht gerundet (keine scharfen Kanten) - nur die Teile sind gerundet'
        return 'Schnittkanten nicht gerundet (Ergebnis nicht sauber) - nur die Teile sind gerundet'

    @staticmethod
    def _round_result_ok(src_polys, res):
        """Pruefung: Eine Rundung darf nur Material abtragen (Volumen kleiner, Huelle nicht groesser, nicht fast leer)."""
        def vol(ps):
            t = 0.0
            for p in ps:
                a = p.v[0]
                for i in range(1, len(p.v) - 1):
                    b, c = p.v[i], p.v[i + 1]
                    t += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                          + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
            return t
        try:
            v0, v1 = vol(src_polys), vol(res)
            if not res or v0 <= 0 or v1 < 0.55 * v0 or v1 > 1.15 * v0:
                return False
            import numpy as _np
            a = _np.asarray([q for p in src_polys for q in p.v])
            b = _np.asarray([q for p in res for q in p.v])
            tol = 0.02 * float((a.max(0) - a.min(0)).max()) + 1e-6
            return bool(_np.all(b.min(0) >= a.min(0) - tol) and _np.all(b.max(0) <= a.max(0) + tol))
        except Exception:   # noqa
            return True

    def _round_src(self, src, r, steps, o, msgs, fillet):
        """Rundet das scharfe Objekt 'src' und liefert ein Netz-Objekt (fillet_src gesetzt), sonst 'o'."""
        mn, mx = src.aabb()
        lim = 0.45 * min(mx[i] - mn[i] for i in range(3))
        r_eff = min(r, lim)
        if r_eff < r:
            msgs.append('Radius auf %s mm begrenzt (kleinste Ma\u00dfe)' % fmt(r_eff))
            if r_eff / r < self._fil_merk['kleiner']:
                self._fil_merk.update(kleiner=r_eff / r, ganz=True)
        if src.kind == 'mesh' and len(src.base_polys()) > self.FIL_POLY_MAX:
            return self._round_big(src, r_eff, steps, o, msgs, fillet)
        polys = sc.world_cpolys(src)
        if len(polys) > self.FIL_POLY_MAX:
            msgs.append('Zu viele Fl\u00e4chen (%d) zum Runden - Rundung zur\u00fccksetzen oder Objekt vereinfachen' % len(polys))
            self._fil_merk['nichts'] = 'viel'
            return o
        res, n = fillet.round_obj(src, r_eff, steps=max(1, steps), progress=self._fil_progress, fase=steps <= 0)      # (Schritte 0 = Fase)
        nz = fillet.LAST.get('netz')
        self._fil_netz(nz, r, steps <= 0, msgs)
        if nz and nz.get('fail') and nz['fail'] != 'keine Kante':
            return o
        if n and not self._round_result_ok(polys, res):
            msgs.append('Rundung nicht plausibel (Ergebnis verworfen) - bitte anderen Radius oder andere Schritte probieren')
            self._fil_merk['nichts'] = 'kaputt'
            return o
        if n == 0:
            msgs.append('Schrift ist zu fein für eine Rundung (Striche dünner als die kleinste Rundung) - Text größer machen'
                        if fillet.LAST.get('text_fail') else 'Keine scharfen Kanten gefunden')
            self._fil_merk['nichts'] = 'schrift' if fillet.LAST.get('text_fail') else 'keine'
            return o
        if nz and nz['r'] < 0.995 * r_eff:
            r_eff = math.floor(nz['r'] * 1000.0 + 0.01) / 1000.0            # die Eigenschaften zeigen das Mass, das wirklich drin steckt
        if fillet.LAST['clamped'] and not nz:
            msgs.append('An engen oder spitzen Stellen wurde der Radius automatisch verkleinert')
        if fillet.LAST.get('text_r'):
            msgs.append('Radius auf %s mm begrenzt (Strichst\u00e4rke der Schrift)' % fmt(round(fillet.LAST['text_r'], 2)))
            if fillet.LAST['text_r'] / r < self._fil_merk['kleiner']:
                self._fil_merk.update(kleiner=fillet.LAST['text_r'] / r, ganz=True)
        m = sc.mesh_from_polys(res, o.color, o.name)
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        m.fillet_src, m.fillet_r, m.fillet_steps = src, r_eff, steps
        m.fillet_t0 = list(m.pos)
        m.fillet_state = (list(m.size), list(m.rot))
        return m

    FIL_POLY_MAX = 30000        # bis hier der bisherige Weg ueber Polygonlisten
    FIL_TRI_MAX = 600000        # grosse Netze (Deformer, STL): Rundung direkt auf dem Dreiecksfeld

    def _round_big(self, src, r, steps, o, msgs, fillet):
        """Grosses Netz (z. B. nach dem Deformer) runden: direkt auf dem Dreiecksfeld (hc.chainfillet), ohne Polygonlisten."""
        import numpy as _np
        A0 = _np.asarray(sc.world_tri_array(src)[0], dtype=_np.float64).reshape(-1, 3, 3)
        if len(A0) > self.FIL_TRI_MAX:
            msgs.append('Zu viele Fl\u00e4chen (%d) zum Runden - bitte das Objekt vereinfachen (Deformer: Detailgrad Mittel/Gering)' % len(A0))
            self._fil_merk['nichts'] = 'viel'
            return o
        res = fillet.round_obj_arrays(src, r, steps=max(1, steps), progress=self._fil_progress)
        if res is None:
            msgs.append('Rundung nicht m\u00f6glich (Netz nicht geschlossen oder Form w\u00fcrde sich \u00e4ndern)')
            self._fil_merk['nichts'] = 'kaputt'
            return o
        A1, n = res
        self._fil_netz(fillet.LAST.get('netz'), r, False, msgs)
        if n == 0:
            msgs.append('Keine scharfen Kanten gefunden')
            self._fil_merk['nichts'] = 'keine'
            return o

        def vol(A):
            return float(_np.einsum('ij,ij->i', A[:, 0], _np.cross(A[:, 1], A[:, 2])).sum() / 6.0)
        v0, v1 = vol(A0), vol(A1)
        lo0, hi0 = A0.reshape(-1, 3).min(0), A0.reshape(-1, 3).max(0)
        lo1, hi1 = A1.reshape(-1, 3).min(0), A1.reshape(-1, 3).max(0)
        tol = 0.02 * float((hi0 - lo0).max()) + 1e-6
        if not len(A1) or v0 <= 0 or v1 < 0.55 * v0 or v1 > 1.15 * v0 or _np.any(lo1 < lo0 - tol) or _np.any(hi1 > hi0 + tol):
            msgs.append('Rundung nicht plausibel (Ergebnis verworfen) - bitte anderen Radius probieren')
            self._fil_merk['nichts'] = 'kaputt'
            return o
        m = sc.mesh_from_array(A1, o.color, o.name)
        m.hole, m.hidden, m.locked = o.hole, o.hidden, o.locked
        m.fillet_src, m.fillet_r, m.fillet_steps = src, r, steps
        m.fillet_t0 = list(m.pos)
        m.fillet_state = (list(m.size), list(m.rot))
        return m

    def cmd_align(self, axis, mode):
        if len(self.sel) < 2:
            self.nein('Zum Ausrichten mindestens 2 Objekte auswählen')
            return
        mn, mx = self._sel_aabb()
        self.push_undo()
        for o in self.sel:
            a, b = o.aabb()
            if mode == 'min':
                d = mn[axis] - a[axis]
            elif mode == 'max':
                d = mx[axis] - b[axis]
            else:
                d = (mn[axis] + mx[axis]) / 2 - (a[axis] + b[axis]) / 2
            o.pos[axis] += d
            o.touch()
        self._selection_changed()

    def _sel_center(self):
        mn, mx = self._sel_aabb()
        return tuple((mn[i] + mx[i]) / 2 for i in range(3))

    def cmd_mirror(self, axis):
        if not self.sel:
            return
        self.push_undo()
        c = self._sel_center()
        n = tuple(1.0 if i == axis else 0.0 for i in range(3))
        for o in self.sel:
            sc.reflect_obj(o, n, c)
        self._selection_changed()

    def cmd_rotate90(self, axis, deg):
        if not self.sel:
            return
        self.push_undo()
        c = self._sel_center()
        Rw = axis_matrix(axis, deg)
        for o in self.sel:
            sc.rotate_obj(o, Rw, c)
        self._selection_changed()

    # ---- Ansicht
    def view_home(self):
        self.cam.home(self.plane)
        self.request_redraw()

    def view_fit(self):
        if self.sel:
            mn, mx = self._sel_aabb()
        elif any(not o.hidden for o in self.objs):
            los, his = zip(*(o.aabb() for o in self.objs if not o.hidden))
            mn = [min(l[i] for l in los) for i in range(3)]
            mx = [max(h[i] for h in his) for i in range(3)]
        else:
            self.view_home()
            return
        self.cam.fit(mn, mx)
        self.request_redraw()

    def view_set(self, yaw, pitch):
        piv = self._orbit_begin()
        self.cam.yaw, self.cam.pitch = yaw, pitch
        self.cam.orbit_about(*piv)
        self.request_redraw()

    def toggle_ortho(self):
        self.cam.ortho = not self.cam.ortho
        self.b_ortho.configure(text='Orthogonal' if self.cam.ortho else 'Perspektive')
        self.b_ortho.set_active(self.cam.ortho)
        self.cam.update()
        self.request_redraw()

    VIEW_MODES = {'solid': 'Volumenmodell', 'wire': 'Drahtgittermodell an', 'xray': 'X-Ray an',
                  'clay': 'Einfarbige Ansicht an', 'overhang': 'Überhang-Analyse: rot = Überhang über 45°, gelb = 30-45°',
                  'backface': 'Rückseiten prüfen: rot = Rückseite sichtbar (Löcher/umgedrehte Flächen im Netz)'}

    def set_view_mode(self, mode):
        """Darstellungsart waehlen: solid, wire, xray, clay, overhang, backface (alles ausser solid braucht den GPU-Renderer)."""
        if mode != 'solid' and self.gpu is None:
            self.view_mode_var.set(self.view_mode)
            self.hint('Diese Ansicht braucht den GPU-Renderer (OpenGL)')
            return
        self.view_mode = mode
        self.view_mode_var.set(mode)
        self.wire = mode == 'wire'
        self.hint(self.VIEW_MODES.get(mode, ''))
        self.request_redraw()

    def toggle_wire(self):
        self.set_view_mode('solid' if self.view_mode == 'wire' else 'wire')

    def _toggle_exact_foot(self):
        v = bool(self.exact_foot_var.get())
        self.settings['exact_foot'] = v
        save_settings(self.settings)
        self._lift_foot = None
        self.hint('Genaue Umrisse bei Erhöhung an (Umriss folgt der Form)' if v else
                  'Genaue Umrisse aus: Umriss = Rechteck aus Breite und Länge (X/Y)')
        self.request_redraw()

    def _toggle_twist_end(self):
        """Checkbox 'Ende mitdrehen' (Roehre): aus = Verdrehung nur lokal, an = alles oberhalb bleibt mitgedreht."""
        o = self.sel[0] if len(self.sel) == 1 else None
        if o is None or o.kind not in sc.BENDABLE or o.locked:
            return
        v = bool(self.twist_end_var.get())
        if bool(o.params.get('twist_end')) == v:
            return
        self.push_undo()
        base = sc.tube_snapshot(o)
        if v:
            o.params['twist_end'] = True
        else:
            o.params.pop('twist_end', None)
        sc.tube_rebase(o, base)
        self._sync_panel()
        self.hint('Ende dreht mit' if v else 'Verdrehung nur an der gewählten Stelle')
        self.request_redraw()

    def _toggle_smooth_coast(self):
        v = bool(self.smooth_coast_var.get())
        self.settings['smooth_coast'] = v
        save_settings(self.settings)
        self.hint('Kamera gleitet nach schnellem Wischen aus' if v else 'Kamera bleibt beim Loslassen stehen')

    def _toggle_smooth_cam(self):
        v = bool(self.smooth_cam_var.get())
        self.settings['smooth_cam'] = v
        save_settings(self.settings)
        if not v:
            self._sc_stop()
        self.hint('Sanfte Kamera an (weiches Drehen, Schieben und Zoomen)' if v else 'Sanfte Kamera aus (direkte Steuerung)')

    def _toggle_shadow(self):
        v = bool(self.shadow_var.get())
        if v and self.gpu is None:
            self.shadow_var.set(False)
            self.hint('Schatten braucht den GPU-Renderer (OpenGL)')
            return
        self.settings['show_shadow'] = v
        save_settings(self.settings)
        self.hint('Schatten von Objekten an' if v else 'Schatten von Objekten aus')
        self.request_redraw()

    def _toggle_smooth(self):
        """Glatte Schattierung nach Knickwinkel (wie Blender Auto Smooth) ein/aus. Standard aus: beim Modellieren sollen Facetten und
        Kanten (z. B. Roehre mit 16 Seiten) erkennbar sein."""
        v = bool(self.smooth_var.get())
        self.settings['smooth_shade'] = v
        save_settings(self.settings)
        if self.gpu is not None:
            self.gpu.set_smooth(v)
        self.hint('Glatte Schattierung an (Darstellung, das Netz bleibt gleich)' if v else 'Flache Schattierung: Facetten und Kanten sichtbar')
        self.request_redraw()

    def _toggle_grid(self):
        """Ansicht > Bodengitter (seit 0.134.3): Druckplatte mit Gitter ein/aus, wird gemerkt"""
        v = bool(self.floor_var.get())
        self.settings['show_grid'] = v
        save_settings(self.settings)
        self.hint('Bodengitter an' if v else 'Bodengitter aus')
        self.request_redraw()

    def _grid_shown(self):
        fv = getattr(self, 'floor_var', None)                    # (grid_var ist der Rasterabstand)
        return True if fv is None else bool(fv.get())

    def _toggle_edges(self):
        v = bool(self.edges_var.get())
        self.settings['show_edges'] = v
        save_settings(self.settings)
        self.renderer.draw_edges = v
        if self.gpu is not None:
            self.gpu.draw_edges = v
        self.hint('Umrisse der Objekte an (sichtbare Kanten, dezent)' if v else 'Umrisse der Objekte aus')
        self.request_redraw()

    # ---- Tastatur
    def _key(self, e):
        from . import busy
        if busy.active():                            # lange Rechnung (Rundung): nur Esc wirkt - es bricht ab
            if e.keysym == 'Escape':
                self._busy_cancel()
            return 'break'
        if getattr(self, '_sm', None) is not None:   # Startmenue liegt darueber: keine Tastenkuerzel der Ansicht
            return
        if self._typing(e):
            return
        if self._key_foreign(e) and not (e.keysym == 'Escape' or (e.state & 0x4 and e.keysym.lower() == 's')):
            return                                   # Taste in einem anderen Fenster: keine Kuerzel der Ansicht (seit 0.129.1)
        if self.bend and self._bend_key(e):
            return
        if (self.tbend is not None or self.tfit is not None) and self._text_key(e):
            return
        k = e.keysym
        ctrl = bool(e.state & 0x4)
        shift = bool(e.state & 0x1)
        if ctrl:
            kl = k.lower()
            table = {'z': self.cmd_undo, 'y': self.cmd_redo, 'c': self.cmd_copy, 'v': self.cmd_paste,
                     'd': self.cmd_duplicate, 'a': self.cmd_select_all, 'n': self.cmd_new,
                     'o': self.cmd_open, 's': self.cmd_save_as if shift else self.cmd_save}
            if kl == 'h':
                (self.cmd_show_all if shift else self.cmd_toggle_hide)()
            elif kl == 'l':
                self.cmd_toggle_lock()
            elif kl == 'm':
                self.cmd_merge()
            elif kl == 'g':
                (self.cmd_ungroup if shift else self.cmd_group)()
            elif kl == 'z' and shift:
                self.cmd_redo()
            elif kl in table:
                table[kl]()
            return
        if k in ('Delete', 'BackSpace'):
            self.cmd_delete()
        elif k == 'Escape':
            if self.place:
                self._place_cancel()
            elif self.deform is not None:
                self._deform_finish()
            elif self.mirror is not None:
                self._mirror_off()
            elif self.dock is not None:
                self._dock_off()
            elif self.dupl is not None:
                self._dupl_esc()
            elif self.align:
                self._align_exit()
            elif self.selr:
                self._selr_exit()
            elif self.bend:
                self._bend_off()
            elif self._lift_show or self._lift_entry:
                self._lift_clear()
            elif self.ruler is not None:
                self._ruler_off()
            else:
                self.sel = []
                self._selection_changed()
        elif k in ('d', 'D'):
            self.cmd_drop()
        elif k in ('f', 'F'):
            self.view_fit()
        elif k in ('h', 'H'):
            self.view_home()
        elif k in ('p', 'P'):
            self.toggle_ortho()
        elif k in ('r', 'R'):
            self.cmd_selr_toggle()
        elif k in ('b', 'B'):
            if len(self.sel) == 1 and self.sel[0].kind == 'text':
                self.cmd_textbend_toggle()
            else:
                self.cmd_bend_toggle()
        elif k in ('t', 'T'):
            self.cmd_twist_toggle()
        elif k in ('m', 'M'):
            self.cmd_mirror_toggle()
        elif k in ('l', 'L'):
            self.cmd_ruler_toggle()
        elif k in ('s', 'S'):
            self.cmd_dock_toggle()
        elif k in ('o', 'O'):
            self.cmd_dupl_toggle()
        elif k in ('Left', 'Right', 'Up', 'Down', 'Prior', 'Next'):
            self._arrow(k, shift)

    def _key_foreign(self, e):
        """Kommt die Taste aus einem anderen Fenster als dem Hauptfenster (Werkzeug-Fenster, Dialog, Menue, Add-on-Fenster)?
        Die Kuerzel der Ansicht haengen per bind_all an JEDEM Fenster des Programms: Entf im Gussform-Fenster loeschte die gewaehlte
        Figur, Pfeile im Verlauf oder in der Schriftauswahl verschoben sie, Buchstaben schalteten Werkzeuge (Nutzer 0.129.0: „Ja,
        gerne absichern … auch für etwaige AddOns“). Dort wirken nur noch Esc und Strg+S. Aufrufe ohne Widget (aus dem Programm,
        Tests) gelten als Hauptfenster."""
        w = getattr(e, 'widget', None)
        if w is None:
            return False
        if isinstance(w, str):                       # Tk-eigenes Fenster ohne Python-Gegenstueck (_typing faengt sie meist ab)
            return True
        try:
            return w.winfo_toplevel() is not self
        except (tk.TclError, KeyError, AttributeError):
            return True                              # zerstoert oder unbekannt: gehoerte nicht der Ansicht

    def _arrow(self, k, big):
        if not self.sel:
            return
        step = (self.snap or 1.0) * (10 if big else 1)
        cam = self.cam
        if any(o.locked for o in self.sel):
            return

        def ax(v):
            if abs(v[0]) >= abs(v[1]):
                return (1 if v[0] > 0 else -1, 0)
            return (0, 1 if v[1] > 0 else -1)

        d = [0.0, 0.0, 0.0]
        if k in ('Left', 'Right'):
            a = ax(cam.r)
            s = 1 if k == 'Right' else -1
            d[0], d[1] = a[0] * s * step, a[1] * s * step
        elif k in ('Up', 'Down'):
            a = ax(cam.f)
            s = 1 if k == 'Up' else -1
            d[0], d[1] = a[0] * s * step, a[1] * s * step
        else:
            d[2] = step if k == 'Prior' else -step
        self.push_undo()
        for o in self.sel:
            for i in range(3):
                o.pos[i] += d[i]
            o.touch()
        self._sync_panel()
        self.request_redraw()

    # ================================================================= Dateien
    def _confirm_discard(self):
        self._live_finish()                          # offenes Generator-Fenster: letzte Aenderung uebernehmen
        if self._hist_win is not None:               # Verlauf offen: gefragt und gespeichert wird der Entwurf, nicht der angesehene alte Stand
            self._hist_close()
        if getattr(self, '_projects', False):
            self._auto_flush()                       # Projekte werden von selbst gesichert: keine Rueckfrage noetig
        if not self.dirty or not self.objs:
            return True
        r = messagebox.askyesnocancel('HoneyCAD', 'Es gibt ungespeicherte Änderungen.\nJetzt speichern?')
        if r is None:
            return False
        if r:
            return self.cmd_save()
        return True

    def cmd_new(self):
        if getattr(self, '_projects', False) and self.autosave_on():
            self.project_new()                       # neues Projekt mit Namen, sofort gespeichert
            return
        if not self._confirm_discard():
            return
        self._hist_reset()
        self.objs, self.sel, self.path = [], [], None
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._set_dirty(False)
        self._selection_changed()

    def _dir(self):
        os.makedirs(MODEL_DIR, exist_ok=True)
        return MODEL_DIR

    def _work_dir(self):
        """Ordner, in dem Datei-Fenster (Export, Import, Bild) beginnen: der Ordner des offenen Projekts, sonst der Modell-Ordner"""
        from . import startmenu as smn
        if self.path and smn.own_folder(self.path) and os.path.isdir(os.path.dirname(self.path)):
            return os.path.dirname(self.path)
        return self._dir()

    def cmd_open(self):
        if not self._confirm_discard():
            return
        p = filedialog.askopenfilename(parent=self, initialdir=self._dir(), title='Modell öffnen',
                                       filetypes=[('HoneyCAD Modell', '*.honeycad'), ('Alle', '*.*')])
        if not p:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            objs, plane = self._szene_lesen(p)
        except busy.Cancelled:
            self.hint('Öffnen abgebrochen')
            return
        except Exception as ex:  # noqa
            messagebox.showerror('Öffnen', 'Datei konnte nicht gelesen werden:\n%s' % ex)
            return
        finally:
            self.configure(cursor='')
        self._hist_reset()
        self.objs, self.sel, self.path = objs, [], p
        self._hist_load()                                        # Verlauf, wenn die Datei in einem Projektordner liegt
        self.set_plane(plane, save=False)
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._set_dirty(False)
        self._selection_changed()
        self.view_fit()

    def cmd_save(self):
        if not self.path:
            return self.cmd_save_as()
        return self._save(self.path)

    def cmd_save_as(self):
        p = filedialog.asksaveasfilename(parent=self, initialdir=self._dir(), title='Speichern unter',
                                         defaultextension='.honeycad',
                                         filetypes=[('HoneyCAD Modell', '*.honeycad')])
        if not p:
            return False
        return self._save(p)

    def _save(self, p):
        self._auto_wait()
        if self._hist_win is not None:               # Verlauf offen: der Entwurf kommt in die Datei, nicht der angesehene alte Stand
            self._hist_close()
        try:
            sc.save_scene(p, self.objs, self.plane)
        except Exception as ex:  # noqa
            messagebox.showerror('Speichern', str(ex))
            return False
        self.path = p
        self._set_dirty(False)
        self._hist_flush()
        self.hint('Gespeichert: %s' % p)
        return True

    def _export(self, ext, label, func, everything=False, after=None):
        # Ist etwas ausgewaehlt, wird NUR die Auswahl exportiert (Nutzer 2026-11-18); ohne Auswahl der ganze Entwurf.
        # func darf (Dreiecke, Zusatz) liefern; den Zusatz bekommt after(Pfad, Zusatz) (3MF-Übersicht, seit 0.135.0).
        if not self.objs:
            self.nein('Nichts zu exportieren')
            return
        chosen = [] if everything else [o for o in self.objs if any(o is s for s in self.sel)]
        objs = [o for o in (chosen or self.objs) if o.kind != 'image']     # Bild-Ebenen sind Vorlagen (imgplane)
        if not objs:
            self.nein('Bild-Ebenen sind nur Vorlagen und werden nicht exportiert')
            return
        if not any(not o.hole and not o.hidden for o in objs):
            self.nein('Die Auswahl enthält keinen sichtbaren Körper – nichts exportiert' if chosen else 'Nichts zu exportieren')
            return
        apply_holes = True
        if any(o.hole for o in objs) and any(not o.hole for o in objs):
            r = messagebox.askyesnocancel(
                'Export', 'Es gibt nicht gruppierte Löcher.\n\nJa = Löcher von allen Körpern abziehen\n'
                          'Nein = Löcher ignorieren')
            if r is None:
                return
            apply_holes = r
        if ext in ('.stl', '.obj'):                              # mehrere Teile: auf Wunsch jedes in eine eigene Datei (0.179.0)
            from . import partexport
            ps = partexport.parts(objs)
            if len(ps) > 1:
                r = partexport.ask(self, ps, ext)
                if r is None:
                    return
                if r != 'one':
                    partexport.run(self, ps, [o for o in objs if o.hole and not o.hidden], func, ext, apply_holes, *r)
                    return
        p = filedialog.asksaveasfilename(parent=self, initialdir=self._work_dir(), title=label,
                                         defaultextension=ext, filetypes=[(label, '*' + ext)],
                                         initialfile=(os.path.splitext(os.path.basename(self.path))[0]
                                                      if self.path else 'HoneyCAD_Modell') + ext)
        if not p:
            return
        try:
            self.configure(cursor='watch')
            self.update_idletasks()
            n = func(p, objs, apply_holes)
        except Exception as ex:  # noqa
            messagebox.showerror('Export', str(ex))
            return
        finally:
            self.configure(cursor='')
        n, extra = n if isinstance(n, tuple) else (n, None)
        if chosen:
            self.hint('Nur die Auswahl exportiert (%d von %d Objekten): %s (%d Dreiecke)' % (len(chosen), len(self.objs), p, n))
        else:
            self.hint('Exportiert: %s (%d Dreiecke)' % (p, n))
        if after is not None and extra is not None:
            after(p, extra)

    def cmd_export_stl(self, everything=False):
        self._export('.stl', 'STL-Datei', sc.export_stl, everything)

    def cmd_export_obj(self):
        self._export('.obj', 'OBJ-Datei', sc.export_obj)

    def cmd_export_3mf(self):
        """3MF mit Teilen und Farben (seit 0.135.0): eine Gruppe wird ein Objekt mit einzeln wählbaren Teilen, jedes Teil hat
        sein Filament - für Mehrfarbdruck, z. B. in Bambu Studio"""
        from . import threemf
        self._export('.3mf', '3MF-Datei', threemf.export, after=self._info_3mf)

    def _info_3mf(self, p, info):
        """Übersicht nach dem 3MF-Export: welches Filament welche Farbe hat und welche Teile es druckt. Bambu Studio übernimmt
        die Farben nicht aus der Datei - der Nutzer stellt sie dort nach dieser Tabelle ein (nicht modal, OK schließt)."""
        old = getattr(self, '_win_3mf', None)
        if old is not None and old.winfo_exists():
            old.destroy()
        win = self._win_3mf = tk.Toplevel(self)
        win.title('3MF-Export')
        win.configure(bg=PANEL)
        win.transient(self)
        win.resizable(False, False)
        tk.Label(win, text=os.path.basename(p), bg=PANEL, fg=FG, font=FONT_H).grid(
            row=0, column=0, columnspan=3, padx=14, pady=(12, 2), sticky='w')
        tk.Label(win, text=T('Objekte: %d   Teile: %d   Filamente: %d') % (info['objects'], info['parts'],
                                                                         len(info['filaments'])),
                 bg=PANEL, fg=MUTED, font=FONT).grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 8), sticky='w')
        win.rows_3mf = []
        mixed = [f for f in info['filaments'] if f.get('mix')]     # Mischungen (CYMK Mischer, Modell): nur die Rollen auflisten
        info = dict(info, filaments=[f for f in info['filaments'] if not f.get('mix')])
        for i, f in enumerate(info['filaments']):
            tk.Frame(win, bg=f['color'], width=px(self, 24), height=px(self, 16), highlightthickness=1,
                     highlightbackground=MUTED).grid(
                row=2 + i, column=0, padx=(14, 6), pady=2, sticky='w')
            tk.Label(win, text=T('Filament %d') % f['n'] + '   ' + f['color'].upper(), bg=PANEL, fg=FG,
                     font=FONT_B).grid(row=2 + i, column=1, pady=2, sticky='w')
            tk.Label(win, text=', '.join(f['parts']), bg=PANEL, fg=FG, font=FONT, wraplength=px(self, 330),
                     justify='left').grid(row=2 + i, column=2, padx=(10, 14), pady=2, sticky='w')
            win.rows_3mf.append((f['n'], f['color'], list(f['parts'])))
        r = 2 + len(info['filaments'])
        if info.get('mixed'):
            txt = T('Dazu kommen %d gemischte Filamente. In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht '
                    'importieren: Dann stehen Rollen, Farben und Mischungen schon richtig. Danach unter „Qualität“ die Schichthöhe %s mm und '
                    '„Mischfarben-Subschicht“ einschalten.') % (len(mixed), fmt_de(info.get('lh') or 0.2))
        elif info.get('painted'):                                 # im Malmodus bemalt (Add-on Colorierer, 0.152.0): je Farbe eine Rolle
            txt = T('Das Modell ist schon bemalt. In Bambu Studio (ab 2.9.2) als Projekt öffnen (Datei > Projekt öffnen), nicht importieren: '
                    'Dann stehen die %d Rollen mit ihren Farben da. Welches Filament in welchem Platz liegt (z. B. Silk Gold), stellst du dort '
                    'wie immer ein. Das eine gemischte Filament darunter wird nicht benutzt – Bambu Studio übernimmt die Farben nur mit ihm.') % len(
                        info['filaments'])
        else:
            txt = T('Die Teile sind diesen Filamenten schon zugeordnet. Bambu Studio übernimmt die Farben nicht '
                    'aus der Datei: lege dort vor dem Öffnen mindestens %d Filamente an und stelle ihre Farben '
                    'wie oben ein.') % len(info['filaments'])
        tk.Label(win, text=txt,
                 bg=PANEL, fg=MUTED, font=FONT, wraplength=px(self, 470), justify='left').grid(
            row=r, column=0, columnspan=3, padx=14, pady=(10, 4), sticky='w')
        b = ttk.Button(win, text='OK', command=win.destroy)
        b.grid(row=r + 1, column=0, columnspan=3, padx=14, pady=(4, 12), sticky='e')
        win.bind('<Escape>', lambda e: win.destroy())
        win.bind('<Return>', lambda e: win.destroy())
        b.focus_set()

    def destroy(self):
        from . import stallrec
        stallrec.aus(self)
        if getattr(self, '_preload_halt', None) is not None:         # Vorladen im Hintergrund beenden
            self._preload_halt.set()
            self._preload_thread.join(1.0)
        # laufende Zeitgeber (Biene, automatisches Speichern) abbestellen, sonst meldet Tk sie nach dem Schliessen als Fehler
        for nm in ('_bee_job', '_auto_job'):
            j = getattr(self, nm, None)
            if j:
                try:
                    self.after_cancel(j)
                except Exception:   # noqa
                    pass
                setattr(self, nm, None)
        super().destroy()

    def _addons_may_leave(self):
        """Vor dem Beenden: Add-ons mit offener Arbeit fragen (addons.AddonAPI.on_quit). False = nicht beenden"""
        m = getattr(self, '_addons', None)
        return m is None or m.may_quit()

    def on_quit(self, vorher=None):
        """Programm schliessen. vorher() laeuft nach dem Sichern direkt vor dem Ende (Update: Hilfsskript starten); liefert es
        False, bleibt HoneyCAD offen. -> True, wenn geschlossen"""
        from . import busy
        if busy.active():                            # waehrend einer Rundung: erst abbrechen (danach laesst sich schliessen)
            self._busy_cancel()
            return False
        if not self._addons_may_leave():             # z. B. Malmodus mit noch nicht uebernommenem Gemaltem (seit 0.152.0)
            return False
        self._win_remember()
        self._live_finish()                          # offenes Generator-Fenster: letzte Aenderung uebernehmen
        if self._projects:
            self._auto_flush()                       # offenes Projekt sichern, Vorschaubild auffrischen
            if not self.dirty:
                self._hist_flush()                   # Verlauf bis zum letzten gespeicherten Stand (nicht darueber hinaus)
            if self.path and self._thumb_dirty:
                self.thumb_update()
        if self._confirm_discard():
            if vorher is not None and not vorher():
                return False
            self._mcp_cleanup()
            self.destroy()
            return True
        return False


def _no_ghosting():
    """Seit 0.145.0: Windows ersetzt ein Fenster, das 5 s keine Nachrichten abholt, durch ein Geisterbild - danach lag ein
    Werkzeug-Fenster hinter dem Hauptfenster oder war weg (Nutzer an Groot, 2 Mio. Dreiecke, negative Gussform). Lange
    Rechnungen laufen inzwischen im Hintergrund; das hier ist das Netz darunter (gilt fuer den ganzen Prozess, vor dem ersten
    Fenster)."""
    if sys.platform == 'win32':
        try:
            import ctypes
            ctypes.windll.user32.DisableProcessWindowsGhosting()
        except Exception:  # noqa
            pass


def main():
    from .splash import wanted
    _no_ghosting()
    App(splash=wanted(), projects=True).mainloop()
