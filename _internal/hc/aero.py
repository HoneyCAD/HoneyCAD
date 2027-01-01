# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Design „Frutiger Aero“ (seit 0.140.0).

Nutzer (2026-12-15): „Hell und Dunkel, anders ausgedrückt, langweilig und deprimierend ... Frutiger Aero ... Der Style soll schön,
glossy und geschmeidig ankommen. Unsere funktionen dürfen in keinster weise beeinträchtigt werden und unser honeycad darf weder
ruckeln noch fps einbrüche haben.“  Gestaltet werden Leisten, Knöpfe, Menüs, Regler, Kacheln, Startmenü, Logo, Startbild, Icons
und der Hintergrund der 3D-Ansicht; Objekte und Generator-Vorschauen bleiben unverändert.

Grundsatz: alles Glänzende ist ein fertiges Bild – einmal mit PIL gezeichnet (vierfach überabgetastet, weiche Rundungen) und
zwischengespeichert. Pro Bild der 3D-Ansicht passiert hier nichts. Tk-Widgets sind nicht durchsichtig: Widgets auf einer
Glanzleiste bekommen darum ein Bild, in das der Verlauf der Leiste an genau ihrer Stelle schon eingerechnet ist („durchsichtig“).
Die Verläufe sind rein senkrecht – die Bilder hängen nur von Höhe und Lage in der Leiste ab, nicht von der Breite.

Bauplan der Formen (Recherche 2026-12-15, Quellen in Claude-Context/WISSEN/Frutiger_Aero.md): Licht von oben, harter Glanz-Sprung
knapp unter der Mitte, weißes Glanzlicht in der oberen Hälfte (Deckkraft 75–85 % -> 15–25 %), 1 px Außenkante, heller Innenrand
oben, Hauptaktion als gelbes Gel; Farben aus den Konzeptgrafiken des Nutzers (assets/styles/frutiger_aero) gemessen.
"""
import colorsys
import os
import time
import sys
import weakref

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    HAVE_PIL = True
except Exception:  # noqa
    HAVE_PIL = False
try:
    from PIL import ImageTk
except Exception:  # noqa
    ImageTk = None

NAME = 'aero'
SUB = 'styles/frutiger_aero'                 # unter assets/
START_BG = 'background_01.png'               # Nutzer: „background_01.png für den startbildschirm“
SPLASH = 'splash_screen.png'
LOGO = 'honeycad_logo_breit.png'
# Hintergrund der 3D-Ansicht (Optionen): Nutzer: „hintergrund wahlweise aus, background_02.png bis background_05.png“
BACKGROUNDS = (('aus', 'Aus (ohne Bild)', None),
               ('2', 'Himmel und Wellen', 'background_02.png'),
               ('3', 'Weltkugel', 'background_03.png'),
               ('4', 'Palmenstrand', 'background_04.png'),
               ('5', 'Blätter und Meer', 'background_05.png'),
               ('6', 'Meer und Weltkugel (breit)', 'background_06.png'))
# Nutzer 0.140.0: „background_05.png für den hintergrund im arbeitsfeld“; 2026-12-15 (0.141.0): „Zum testen habe ich mal
# "background_06.png" erstellt in 21:9, bitte dies als standart testen und verwenden.“
BG_DEFAULT = '6'

# Farben der Widgets (ui.THEMES['aero']). Alle Werte verschieden und keiner gleich einer festen Farbe (#1b1d23, #f5a623, #f7c873,
# #ffffff, #000000, HONEY ...) – apply_theme ordnet beim Umschalten nach dem Farbwert zu.
UI = dict(BG='#cfe8f8', PANEL='#e4f3fc', PANEL2='#f7fcff', PANEL3='#c4e3f7', FG='#0c2b4b', MUTED='#4b6f8f',
          LINE='#9ccbea', SEL='#ffdc6b', ACCTXT='#0b5cad', TINT='#fff1c2')
# Farben der 3D-Ansicht (render.THEMES['aero']); EDGE wie im hellen Design (Objekte sehen gleich aus, Kanten-Zwischenspeicher bleibt)
RENDER = dict(BG='#bfe1f6', PLANE_FILL='#e2f1fb', GRID_MINOR='#b4d6ee', GRID_MAJOR='#7fb1d8', LABEL='#0c2b4b',
              LABEL_SHADOW='#ffffff', EDGE='#2a3b5a')
MENU_ACTIVE = '#bfe3fb'                      # hervorgehobene Menüzeile (hellblau wie Vista/7)
TILE_FLAT = '#e8f5fd'                        # unterer Teil einer Kachel (Beschriftung) – einfarbig, damit das Label passt
TILE_FLAT_HOT = '#dcf0fd'
HOT_EDGE = '#3f9be0'                         # Rand unter der Maus (Kacheln, Icons)

ACTIVE = False                               # gerade Aero? (ui.set_theme_globals setzt das)
SS = 4                                       # Überabtastung der Formen


def set_active(on):
    global ACTIVE
    ACTIVE = bool(on)


# ================================================================== Dateien
def _asset_dir():
    app = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(getattr(sys, '_MEIPASS', app), 'assets')


def path(name):
    """Pfad einer Datei aus assets/styles/frutiger_aero (in der EXE: _internal/assets/...)."""
    return os.path.join(_asset_dir(), *SUB.split('/'), *name.split('/'))


_SRC = {}
_PREV = {}


def _open(name):
    im = Image.open(path(name))
    im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB')
    im.load()
    return im


def source(name, box=None):
    """Bild aus dem Aero-Ordner als PIL-Bild (zwischengespeichert; box: vorab auf höchstens box x box verkleinert – die Icons und
    das Logo sind über 1200 px groß, das Laden und Verkleinern kostete sonst je Größenschritt ~35 ms je Icon).
    Speicher (kern-6): mit box bleibt nur die verkleinerte Fassung liegen – das Original wird dafür gelesen (oder aus einer schon
    vorhandenen, mindestens doppelt so großen Fassung abgeleitet) und nicht festgehalten. Ohne box (Hintergründe der 3D-Ansicht)
    wird nur im Aero-Design zwischengespeichert; release() gibt diese Originale beim Verlassen von Aero wieder frei."""
    k = (name, box)
    im = _SRC.get(k)
    if im is None:
        if box:
            src = _SRC.get((name, None))
            cropped = False
            if src is None:
                big = [b for (n, b) in _SRC if n == name and b and b >= 2 * box]
                if big:
                    src, cropped = _SRC[(name, min(big))], True
            im = src.copy() if src is not None else _open(name)
            if im.mode == 'RGBA' and not cropped:
                a = im.split()[3].point(lambda v: 255 if v > 10 else 0).getbbox()
                if a:
                    im = im.crop(a)
            im.thumbnail((box, box), Image.LANCZOS)
        else:
            im = _open(name)
            if not ACTIVE:                           # Hell/Dunkel (z. B. Vorschau im Optionen-Menü): nicht festhalten
                return im
        _SRC[k] = im
    return im


def preview(name, size):
    """Kleines Vorschaubild (PIL, Kopie) für Menüs: size = (Breite, Höhe) oder eine Zahl. Zwischengespeichert wird nur das kleine
    Bild; liegt das Original schon im Speicher (aktiver Hintergrund), wird es genutzt, sonst nur für diesen Aufruf gelesen."""
    w, h = (size, size) if isinstance(size, (int, float)) else size
    w, h = max(1, int(w)), max(1, int(h))
    k = (name, w, h)
    im = _PREV.get(k)
    if im is None:
        src = _SRC.get((name, None))
        if src is None:
            im = Image.open(path(name))
            try:
                im.draft('RGB', (w * 2, h * 2))              # JPEG: gleich verkleinert lesen (PNG: ohne Wirkung)
            except Exception:  # noqa
                pass
            im = im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB')
        else:
            im = src.copy()
        im.thumbnail((w, h), Image.LANCZOS)
        _PREV[k] = im
    return im.copy()


def release():
    """Originale der Hintergründe (ohne box) aus dem Speicher nehmen – beim Verlassen des Aero-Designs (ttk_apply)."""
    for k in [k for k in _SRC if k[1] is None]:
        del _SRC[k]


# ================================================================== Farben und Verläufe
def hx(c):
    c = str(c).strip()
    if c.startswith('#') and len(c) == 7:
        return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
    if c.startswith('#') and len(c) == 4:
        return tuple(int(c[i] * 2, 16) for i in (1, 2, 3))
    return None


def to_hex(rgb):
    return '#%02x%02x%02x' % tuple(int(max(0, min(255, round(v)))) for v in rgb[:3])


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def vgrad(h, stops):
    """Senkrechter Verlauf: stops [(Lage 0..1, Farbe), ...] aufsteigend (gleiche Lage = harter Sprung) -> h Zeilenfarben (RGB)."""
    st = [(p, hx(c) if isinstance(c, str) else tuple(c)) for p, c in stops]
    rows = []
    for y in range(max(1, h)):
        t = (y + 0.5) / max(1, h)
        k = 0
        while k < len(st) - 2 and t > st[k + 1][0]:
            k += 1
        (p0, c0), (p1, c1) = st[k], st[k + 1]
        u = 0.0 if p1 <= p0 else min(1.0, max(0.0, (t - p0) / (p1 - p0)))
        rows.append(tuple(int(round(v)) for v in mix(c0, c1, u)))
    return rows


def rows_img(w, rows):
    col = Image.new('RGB', (1, len(rows)))
    col.putdata([tuple(r) for r in rows])
    return col.resize((max(1, w), len(rows)), Image.NEAREST)


def rmask(w, h, r, inset=0.0):
    """Weiche Maske eines abgerundeten Rechtecks (überabgetastet)."""
    m = Image.new('L', (w * SS, h * SS), 0)
    i = inset * SS
    if w * SS - 1 - 2 * i > 0 and h * SS - 1 - 2 * i > 0:
        ImageDraw.Draw(m).rounded_rectangle((i, i, w * SS - 1 - i, h * SS - 1 - i), radius=max(0.0, r - inset) * SS, fill=255)
    return m.resize((w, h), Image.LANCZOS)


def _fade(w, h, a0, a1, upto):
    """Senkrechte Alpha-Rampe: oben a0, bis zur Lage upto (0..1) auf a1, darunter 0."""
    col = Image.new('L', (1, h))
    lim = max(1.0, h * upto)
    col.putdata([int(255 * (a0 + (a1 - a0) * min(1.0, y / lim))) if y < lim else 0 for y in range(h)])
    return col.resize((w, h), Image.NEAREST)


def _back(w, h, back):
    if HAVE_PIL and isinstance(back, Image.Image):                  # Milchglas-Ausschnitt (0.141.0)
        b = back.convert('RGB')
        return b if b.size == (w, h) else b.resize((w, h), Image.BILINEAR)
    if isinstance(back, (list, tuple)) and back and isinstance(back[0], (list, tuple)):
        return rows_img(w, list(back)[:h] + [back[-1]] * max(0, h - len(back)))
    if isinstance(back, str):
        back = hx(back) or (228, 243, 252)
    return Image.new('RGB', (w, h), tuple(back))


# Knöpfe: Körper (Verlauf), Außenkante, Glanz oben (Deckkraft oben, unten). Gemessen an den Konzeptgrafiken
# (konzeptgrafik_generator_01: normaler Knopf #fdfefe -> #ceeefd -> #afe3fa, Rand #81c6ec; gelb #fef363 -> #fdbe00, Rand dunkelgelb).
STYLES = {
    'normal': (((0, '#fbfeff'), (0.47, '#e8f6fe'), (0.5, '#cdecfc'), (0.88, '#b9e4fa'), (1, '#ceeffd')), '#8ec4e6', (0.75, 0.15)),
    'hover': (((0, '#ffffff'), (0.47, '#eaf8ff'), (0.5, '#bde6fc'), (0.88, '#9fd9f8'), (1, '#c4eeff')), '#4d9fd8', (0.85, 0.2)),
    'honey': (((0, '#fff8cc'), (0.47, '#ffe979'), (0.5, '#ffd632'), (0.88, '#ffc107'), (1, '#ffdb57')), '#c99400', (0.8, 0.15)),
    'honey_hot': (((0, '#fffbe0'), (0.47, '#fff09a'), (0.5, '#ffdd4a'), (0.88, '#ffca1f'), (1, '#ffe577')), '#b37f00', (0.85, 0.2)),
    'tint': (((0, '#fffdf2'), (0.47, '#fff4cf'), (0.5, '#ffeaa8'), (0.88, '#ffe08c'), (1, '#ffedb8')), '#d7aa45', (0.8, 0.2)),
    'tint_hot': (((0, '#fffef7'), (0.47, '#fff7da'), (0.5, '#ffe48f'), (0.88, '#ffd76a'), (1, '#ffe9a5')), '#c3922a', (0.85, 0.2)),
    # ttk-Elemente (0.140.0): gedrückt (satter, weniger Glanz), gesperrt (blass), gewählter Reiter (hell, unten Feldfarbe)
    'pressed': (((0, '#e4f3fd'), (0.47, '#cdeafb'), (0.5, '#a6d7f6'), (0.88, '#92cdf3'), (1, '#b3e1fa')), '#3d8fcc', (0.45, 0.1)),
    'disabled': (((0, '#f7f9fb'), (0.47, '#eef3f7'), (0.5, '#e5ecf2'), (0.88, '#e0e8ef'), (1, '#e9eff4')), '#bccfdd', (0.5, 0.1)),
    'tabsel': (((0, '#ffffff'), (0.47, '#fbfdff'), (0.5, '#f2f9fe'), (1, '#e4f3fc')), '#8ec4e6', (0.6, 0.1)),
}
HOT = {'flat': 'hover', 'normal': 'hover', 'honey': 'honey_hot', 'tint': 'tint_hot'}


def color_style(base, hot=False):
    """Glanzknopf aus einer beliebigen Grundfarbe (z. B. MCP grün/rot): oben aufgehellt, Sprung, unten satt, Lichtsaum."""
    b = hx(base) or (200, 220, 240)
    if hot:
        b = mix(b, (255, 255, 255), 0.18)
    w = (255, 255, 255)
    body = ((0, mix(b, w, 0.62)), (0.47, mix(b, w, 0.32)), (0.5, b), (0.88, mix(b, (0, 0, 0), 0.10)), (1, mix(b, w, 0.22)))
    return body, mix(b, (0, 0, 0), 0.38), (0.7, 0.12)


def button_img(w, h, style='normal', back=(228, 243, 252), r=None):
    """Glanzknopf w x h (PIL RGB) auf dem Grund back (Farbe oder Zeilenfarben). style: Name aus STYLES oder ('color', '#rrggbb')."""
    w, h = max(2, int(w)), max(2, int(h))
    if r is None:
        r = min(h / 2.0 - 0.5, max(3.0, h * 0.3))
    if isinstance(style, tuple):
        body, edge, (g0, g1) = color_style(style[1], hot=len(style) > 2 and style[2])
        edge = tuple(int(v) for v in edge)
    else:
        body, edge, (g0, g1) = STYLES[style]
        edge = hx(edge)
    out = _back(w, h, back)
    out.paste(edge, (0, 0, w, h), rmask(w, h, r))
    inner = rmask(w, h, r, 1)
    out.paste(rows_img(w, vgrad(h, body)), (0, 0), inner)
    gloss = ImageChops.multiply(rmask(w, h, r, 1.6), _fade(w, h, g0, g1, 0.47))
    out.paste((255, 255, 255), (0, 0, w, h), gloss)
    ring = ImageChops.multiply(ImageChops.subtract(inner, rmask(w, h, r, 2)), _fade(w, h, 0.7, 0.0, 0.6))
    out.paste((255, 255, 255), (0, 0, w, h), ring)
    return out


# Leisten (senkrechte Verläufe). 'top' = Werkzeugleiste (Konzept: Menüleiste #4bb8f2 Rand -> #b9e5fc Glanz -> #89d3fb),
# 'bar2' = zweite Leiste (hell), 'head' = Abschnittskopf (Konzept: #adedfe -> #6cd2fd -> #9feafb).
BARS = {
    'top': ((0, '#78c2ee'), (0.03, '#e4f6ff'), (0.47, '#c9ebfc'), (0.5, '#afdef9'), (0.93, '#9ad5f6'), (0.97, '#86c7ee'), (1, '#5d9fcf')),
    'bar2': ((0, '#f8fdff'), (0.47, '#e4f4fd'), (0.5, '#d4edfc'), (0.94, '#c9e7fb'), (1, '#9fcdeb')),
    'head': ((0, '#d9f4ff'), (0.46, '#ade4fb'), (0.5, '#8fd8fa'), (0.9, '#86d5fa'), (1, '#b6eafd')),
    'head_hot': ((0, '#e6f8ff'), (0.46, '#bde9fc'), (0.5, '#9edffb'), (0.9, '#95dbfb'), (1, '#c4eefe')),
    'title': ((0, '#8fd0f3'), (0.04, '#e9f8ff'), (0.5, '#c5e9fc'), (0.52, '#b4e2fa'), (0.96, '#a6dcf8'), (1, '#7fbbe0')),
}


def bar_rows(kind, h, tint=None, amount=0.18):
    """Zeilenfarben einer Leiste der Höhe h; tint: Farbe, in die der Verlauf leicht getönt wird (Abschnittsfarbe).
    Abschnittsköpfe ('head', 'head_hot') mit tint: eigenes Glanzband in einer hellen, farbtreuen Fassung der Farbe (tint_stops) –
    nicht mehr Himmelblau mit etwas Farbe gemischt (das ergab bei Orange einen grauen Mischton)."""
    t = hx(tint) if isinstance(tint, str) else tint
    if t and kind in TINT_Y:
        return vgrad(h, tint_stops(kind, to_hex(t)))
    rows = vgrad(h, BARS[kind])
    if t:
        rows = [tuple(int(round(v)) for v in mix(c, t, amount)) for c in rows]
    return rows


# Helligkeit (relative Leuchtdichte, WCAG) der Stufen eines getönten Abschnittskopfs – wie das Aqua-Band 'head': oben Glanz, harter
# Sprung knapp unter der Mitte, unten wieder heller. Jede Abschnittsfarbe wird auf genau diese Helligkeiten gebracht (gleich hell,
# dunkle Schrift UI['FG'] darauf überall über 7:1), Farbton und (gedämpfte) Sättigung bleiben die der Abschnittsfarbe.
TINT_Y = {'head': ((0, 0.86), (0.46, 0.71), (0.5, 0.60), (0.9, 0.57), (1, 0.74)),
          'head_hot': ((0, 0.90), (0.46, 0.78), (0.5, 0.68), (0.9, 0.65), (1, 0.80))}
_TINT = {}


def lum(c):
    """Relative Leuchtdichte (WCAG 2) einer Farbe ('#rrggbb' oder RGB 0..255)."""
    rgb = hx(c) if isinstance(c, str) else c

    def ch(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def contrast(a, b):
    """Kontrastverhältnis (WCAG) zweier Farben."""
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def tint_stops(kind, tint):
    """Verlaufsstufen eines Abschnittskopfs in der Farbe tint ('#rrggbb'): Farbton der Abschnittsfarbe, Sättigung gedämpft (Grau
    bleibt grau), Helligkeit je Stufe nach TINT_Y (Halbierungssuche im HLS-Raum). Zwischengespeichert."""
    k = (kind, tint)
    st = _TINT.get(k)
    if st is None:
        r, g, b = [v / 255.0 for v in hx(tint)]
        hue, _l, sat = colorsys.rgb_to_hls(r, g, b)
        sat = max(0.08, min(0.9, 0.18 + 0.8 * sat))
        out = []
        for p, y in TINT_Y[kind]:
            lo, hi = 0.0, 1.0
            for _ in range(24):
                mid = (lo + hi) / 2.0
                if lum([v * 255.0 for v in colorsys.hls_to_rgb(hue, mid, sat)]) < y:
                    lo = mid
                else:
                    hi = mid
            out.append((p, tuple(int(round(v * 255.0)) for v in colorsys.hls_to_rgb(hue, (lo + hi) / 2.0, sat))))
        st = _TINT[k] = tuple(out)
    return st


# ================================================================== Regler, Kacheln, Icons
def trough_img(w, h, tube, back):
    """Rinne eines Reglers: gläserne Röhre (Höhe tube) mittig in einem w x h Bild auf back (RGBA mit durchsichtigem Rand, wenn
    back None ist)."""
    rgba = back is None
    out = Image.new('RGBA' if rgba else 'RGB', (w, h), (0, 0, 0, 0) if rgba else (hx(back) if isinstance(back, str) else back))
    y0 = (h - tube) // 2
    tub = Image.new('RGB', (w, tube), hx('#3f80b4'))
    tub.paste(rows_img(w, vgrad(tube, ((0, '#7fb6dc'), (0.35, '#3f9fdb'), (0.65, '#5fbdf0'), (1, '#c8efff')))), (0, 0),
              rmask(w, tube, tube / 2.0, 1))
    m = rmask(w, tube, tube / 2.0)
    if rgba:
        t = tub.convert('RGBA')
        t.putalpha(m)
        out.alpha_composite(t, (0, y0))
    else:
        out.paste(tub, (0, y0), m)
    return out


def knob_img(w, h, hot=False, pressed=False):
    """Griff eines Reglers: gelbe Gel-Perle (RGBA, durchsichtiger Grund)."""
    st = 'honey_hot' if (hot or pressed) else 'honey'
    body = button_img(w, h, st, (0, 0, 0), r=h / 2.0 - 0.5).convert('RGBA')
    body.putalpha(rmask(w, h, h / 2.0 - 0.5))
    return body


def tile_img(w, h, top, hot=False, back=(228, 243, 252)):
    """Kachel w x h (PIL RGB) auf back (Farbe, Zeilen oder Milchglas-Ausschnitt): gerundete Glaskarte, oben (bis top) Verlauf mit
    Glanzbogen, darunter einfarbig TILE_FLAT (dort steht die Beschriftung als Tk-Label), weicher Schatten unten."""
    w, h = max(8, int(w)), max(8, int(h))
    out = _back(w, h, back).convert('RGBA')
    out.alpha_composite(tile_rgba(w, h, top, hot))
    return out.convert('RGB')


_TILE_RGBA = {}


def tile_rgba(w, h, top, hot=False):
    """Karte samt Schatten als RGBA (zwischengespeichert je Größe/Zustand) – über jeden Grund legbar."""
    key = (int(w), int(h), int(top), bool(hot))
    im = _TILE_RGBA.get(key)
    if im is None:
        im = _TILE_RGBA[key] = _tile_rgba(*key)
        while len(_TILE_RGBA) > 48:
            _TILE_RGBA.pop(next(iter(_TILE_RGBA)))
    return im


def _tile_rgba(w, h, top, hot):
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    r = min(9.0, h / 4.0)
    sh = Image.new('L', (w, h), 0)
    sh.paste(rmask(w - 2, h - 3, r), (1, 2))
    sh = sh.filter(ImageFilter.GaussianBlur(1.6)).point(lambda v: int(v * 0.42))
    shadow = Image.new('RGBA', (w, h), hx('#6f9dc4') + (0,))
    shadow.putalpha(sh)
    out.alpha_composite(shadow)
    sw, shh = w - 2, h - 3
    flat = hx(TILE_FLAT_HOT if hot else TILE_FLAT)
    tp = max(0.2, min(0.92, top / float(shh)))
    stops = (((0, '#ffffff'), (tp * 0.55, '#f6fbff'), (tp, flat), (1, flat)) if not hot else
             ((0, '#ffffff'), (tp * 0.55, '#eef8ff'), (tp, flat), (1, flat)))
    card = Image.new('RGB', (sw, shh), hx(HOT_EDGE if hot else '#a9d2ef'))
    inner = rmask(sw, shh, r, 1)
    card.paste(rows_img(sw, vgrad(shh, stops)), (0, 0), inner)
    gl = Image.new('L', (sw * SS, shh * SS), 0)                       # Glanzbogen: oben, Unterkante als flache Ellipse
    gh = int(shh * SS * min(0.42, tp * 0.6))
    ImageDraw.Draw(gl).ellipse((-sw * SS * 0.35, -gh * 1.2, sw * SS * 1.35, gh), fill=255)
    gl = gl.resize((sw, shh), Image.LANCZOS)
    gl = ImageChops.multiply(ImageChops.multiply(gl, rmask(sw, shh, r, 1.6)), _fade(sw, shh, 0.55, 0.05, 0.42))
    card.paste((255, 255, 255), (0, 0, sw, shh), gl)
    ring = ImageChops.multiply(ImageChops.subtract(inner, rmask(sw, shh, r, 2)), _fade(sw, shh, 0.85, 0.0, 0.5))
    card.paste((255, 255, 255), (0, 0, sw, shh), ring)
    card = card.convert('RGBA')
    card.putalpha(rmask(sw, shh, r))
    out.alpha_composite(card, (1, 0))
    return out


def shadowed(rgba, alpha=0.38, blur=None, off=None, pad=None, color=(16, 48, 88), halo=0.0, halo_blur=None):
    """RGBA-Bild mit weichem Schlagschatten darunter (Gauß-Unschärfe nur im Schatten – das Bild selbst bleibt scharf).
    halo: zusätzlich ein Saum ohne Versatz rundherum (Deckkraft), damit helle Ränder sich auch auf hellem Grund abheben.
    -> (Bild, Rand links/oben): das Ergebnis ist um pad größer; das Original liegt bei (pad, pad)."""
    s = max(rgba.size)
    blur = blur if blur is not None else max(1.0, s / 26.0)
    off = off if off is not None else max(1, int(round(s / 30.0)))
    hb = halo_blur if halo_blur is not None else max(1.0, s / 40.0)
    pad = pad if pad is not None else int(max(blur, hb if halo > 0 else 0.0) * 2 + off + 1)
    W, H = rgba.width + 2 * pad, rgba.height + 2 * pad
    a = Image.new('L', (W, H), 0)
    a.paste(rgba.split()[3], (pad, pad + off))
    a = a.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * alpha))
    if halo > 0:
        sm = Image.new('L', (W, H), 0)
        sm.paste(rgba.split()[3], (pad, pad))
        sm = sm.filter(ImageFilter.GaussianBlur(hb)).point(lambda v: int(min(255, v * halo)))
        a = ImageChops.lighter(a, sm)
    out = Image.new('RGBA', (W, H), tuple(color) + (0,))
    out.putalpha(a)
    out.alpha_composite(rgba, (pad, pad))
    return out, pad


def gloss_shape(rgba, strength=0.5):
    """Glanz auf einem freigestellten Körper (Kachelbild): weißer Schimmer in der oberen Hälfte seines Umrisses, nach unten
    auslaufend – wie die glänzenden Grundformen der Konzeptgrafik."""
    a = rgba.split()[3]
    box = a.getbbox()
    if not box:
        return rgba
    x0, y0, x1, y1 = box
    hh = max(2, y1 - y0)
    col = Image.new('L', (1, rgba.height))
    col.putdata([int(255 * strength * max(0.0, 1.0 - (y - y0) / (hh * 0.55))) if y >= y0 else 0 for y in range(rgba.height)])
    fade = col.resize(rgba.size, Image.NEAREST)
    core = a.filter(ImageFilter.MinFilter(3)) if min(rgba.size) > 6 else a
    m = ImageChops.multiply(core, fade)
    out = rgba.copy()
    hl = Image.new('RGBA', rgba.size, (255, 255, 255, 0))
    hl.putalpha(m)
    out.alpha_composite(hl)
    return out


def _weich(w, h, malen):
    """Weiche Maske w x h: malen(ImageDraw, Breite, Höhe) zeichnet sie überabgetastet"""
    m = Image.new('L', (w * SS, h * SS), 0)
    malen(ImageDraw.Draw(m), float(w * SS), float(h * SS))
    return m.resize((w, h), Image.LANCZOS)


def _gefuellt(maske, stops):
    """Maske mit senkrechtem Verlauf gefüllt -> RGBA"""
    im = rows_img(maske.width, vgrad(maske.height, stops)).convert('RGBA')
    im.putalpha(maske)
    return im


# Zeichen auf den Kacheln je Design: Perle mit der Anzahl (oben, unten, Rand), Pfeil „Zurück“ (oben, unten)
ZEICHEN = {'aero': (('#5cb9f5', '#1f78c8', '#ffffff'), ('#62b4ee', '#2579c4')),
           'light': (('#5d6678', '#3c4456', '#ffffff'), ('#9aa0ad', '#7b818f')),
           'dark': (('#4a5264', '#343b4a', '#f2b632'), ('#a7adba', '#868c9a'))}


def form_img(rgba, h, b, glanz=True):
    """Freigestelltes Kachelbild auf höchstens h hoch und b breit, ohne leeren Rand; glanz: kräftiger und mit Schimmer wie auf den Glaskarten"""
    al = rgba.split()[3]
    box = al.getbbox()
    if not box:
        return None
    im = rgba
    if glanz:
        from PIL import ImageEnhance
        im = ImageEnhance.Brightness(ImageEnhance.Color(rgba.convert('RGB')).enhance(1.22)).enhance(1.08).convert('RGBA')
        im.putalpha(al)
    im = im.crop(box)
    k = min(h / im.height, b / im.width, 1.45)
    im = im.resize((max(1, int(round(im.width * k))), max(1, int(round(im.height * k)))), Image.LANCZOS)
    return gloss_shape(im, 0.4) if glanz else im


def perle_img(zahl, r, stil='aero'):
    """Runde Perle mit der Anzahl (RGBA, 2 r x 2 r)"""
    from PIL import ImageFont
    oben, unten, rand = ZEICHEN[stil][0]
    d = 2 * r
    voll = _weich(d, d, lambda g, w, h: g.ellipse((0, 0, w - 1, h - 1), fill=255))
    innen = _weich(d, d, lambda g, w, h: g.ellipse((0.085 * w, 0.085 * h, 0.915 * w - 1, 0.915 * h - 1), fill=255))
    im = _gefuellt(voll, ((0, rand), (1, rand)))
    im.alpha_composite(_gefuellt(innen, ((0, oben), (1, unten))))
    t = str(zahl)
    px = d * SS * (0.60 if len(t) < 2 else 0.54 if len(t) < 3 else 0.40)
    try:
        f = ImageFont.truetype('segoeuib.ttf', int(px))
    except OSError:
        f = ImageFont.load_default(int(px))
    g = Image.new('L', (d * SS, d * SS), 0)
    x0, y0, x1, y1 = ImageDraw.Draw(g).textbbox((0, 0), t, font=f)
    ImageDraw.Draw(g).text(((d * SS - x0 - x1) / 2.0, (d * SS - y0 - y1) / 2.0), t, font=f, fill=255)
    im.paste((255, 255, 255, 255), (0, 0), g.resize((d, d), Image.LANCZOS))
    return im


def folder_img(k, formen=(), zahl=None, stil='aero'):
    """Ordner-Kachel (seit 0.193.1): gelber Ordner, davor ein oder zwei Formen aus seinem Inhalt (freigestellte Kachelbilder), die Anzahl als
    Perle unten rechts. k = Größenfaktor (1.0: 100 x 66 Bildpunkte). -> RGBA, seine Mitte gehört in die Mitte der Bildfläche"""
    glas = stil == 'aero'
    W, H = int(round(96 * k)), int(round(66 * k))
    fw, fh = int(round(70 * k)), int(round(52 * k))
    x0, y0 = (W - fw) // 2, int(round(H - fh - 8.5 * k))           # (Luft unten: dort beginnt die Beschriftung und verdeckte sonst die Perle)
    form = _weich(fw, fh, lambda d, w, h: (d.rounded_rectangle((0, 0, 0.40 * w, 0.4 * h), 0.07 * h, fill=255),
                                           d.rounded_rectangle((0, 0.11 * h, w - 1, h - 1), 0.09 * h, fill=255)))
    f = _gefuellt(form, ((0, '#ffe07a'), (0.12, '#ffd866'), (0.5, '#ffcb3c'), (1, '#f4ac1c')) if glas else
                  ((0, '#f7c64f'), (0.5, '#f5b942'), (1, '#e9a42c')))
    kern = _weich(fw, fh, lambda d, w, h: (d.rounded_rectangle((1.1 * SS, 1.1 * SS, 0.40 * w - 1.1 * SS, 0.4 * h), 0.06 * h, fill=255),
                                           d.rounded_rectangle((1.1 * SS, 0.11 * h + 1.1 * SS, w - 1.1 * SS, h - 1.1 * SS), 0.075 * h, fill=255)))
    saum = Image.new('RGBA', (fw, fh), hx('#d98e12') + (0,))               # feiner dunkler Saum: der Ordner hebt sich von der hellen Karte ab
    saum.putalpha(ImageChops.subtract(form, kern).point(lambda v: int(v * 0.55)))
    f.alpha_composite(saum)
    grund = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    grund.alpha_composite(gloss_shape(f, 0.45) if glas else f, (x0, y0))
    out, p = shadowed(grund, alpha=0.30 if glas else 0.22, blur=2.0 * k, off=max(1, int(round(1.6 * k))))

    def legen(im, mx, my, alpha, blur):
        s, q = shadowed(im, alpha=alpha, blur=blur * k, off=max(1, int(round(1.6 * k))))
        x, y = int(round(mx - im.width / 2.0)) - q + p, int(round(my - im.height / 2.0)) - q + p
        x2, y2 = max(0, -x), max(0, -y)
        if x2 or y2:
            s = s.crop((x2, y2, s.width, s.height))
        out.alpha_composite(s, (x + x2, y + y2))
    L = [q for q in (form_img(im, (47 if n == 0 else 34) * k, ((58 if len(formen) < 2 else 46) if n == 0 else 32) * k, glas)
                     for n, im in enumerate(formen[:2])) if q is not None]
    my = y0 + 0.55 * fh
    if len(L) == 1:
        legen(L[0], W / 2.0, my, 0.45, 1.7)
    elif L:
        a, b = L[0].width, L[1].width * 0.86                        # zusammen mittig, die zweite halb dahinter
        x = (W - a - b) / 2.0
        legen(L[1], x + a + b - L[1].width / 2.0, my - 1.5 * k, 0.40, 1.5)
        legen(L[0], x + a / 2.0, my, 0.45, 1.7)
    if zahl is not None:
        r = int(round(9.6 * k))
        legen(perle_img(zahl, r, stil), x0 + fw - 1.5 * k, y0 + fh - 4.0 * k, 0.45, 1.2)
    return out


def back_img(k, stil='aero'):
    """Pfeil „Zurück“ (Kehrtwende nach links), weich gezeichnet -> RGBA, seine Mitte gehört in die Mitte der Bildfläche"""
    W, H = int(round(64 * k)), int(round(44 * k))

    def malen(d, w, h):
        e = w / 64.0
        b, r = 5.6 * e, 9.0 * e                                     # Strichbreite, Radius der Kehre
        x, y = 53.0 * e, 27.0 * e                                   # rechter Schenkel, unterer Schenkel (Mittellinien)
        d.line((x, 8.5 * e, x, y - r), fill=255, width=int(round(b)))
        d.ellipse((x - b / 2, 8.5 * e - b / 2, x + b / 2, 8.5 * e + b / 2), fill=255)
        d.arc((x - 2 * r - b / 2, y - 2 * r - b / 2, x + b / 2, y + b / 2), 0, 90, fill=255, width=int(round(b)))
        d.line((x - r, y, 20.0 * e, y), fill=255, width=int(round(b)))
        q = 1.6 * e                                                 # Spitze mit runden Ecken
        P = [(10.5 * e, y), (25.5 * e, y - 11.5 * e), (25.5 * e, y + 11.5 * e)]
        d.polygon(P, fill=255)
        for i in range(3):
            d.line((P[i], P[(i + 1) % 3]), fill=255, width=int(round(2 * q)))
            d.ellipse((P[i][0] - q, P[i][1] - q, P[i][0] + q, P[i][1] + q), fill=255)
    oben, unten = ZEICHEN[stil][1]
    im = _gefuellt(_weich(W, H, malen), ((0, oben), (1, unten)))
    return shadowed(gloss_shape(im, 0.35), alpha=0.30, blur=1.6 * k, off=max(1, int(round(1.4 * k))))[0] if stil == 'aero' else im


def glass_icon_bg(w, h, hot=False):
    """Hervorhebung hinter einem Seiten-Icon im aktiven Modus (gelbes Gel mit durchsichtigem Rand, RGBA)."""
    r = min(w, h) * 0.22
    im = button_img(w, h, 'honey_hot' if hot else 'honey', (0, 0, 0), r=r).convert('RGBA')
    im.putalpha(ImageChops.multiply(rmask(w, h, r), Image.new('L', (w, h), 215)))
    return im


def icon(name, size, hover=False):
    """Seiten-Icon aus assets/styles/frutiger_aero/icons in size x size mit weichem Schatten (Nutzer: „mit einem dezenten schatten
    und ein wenig gaussscher unschärfe versehen damit diese sich etwas abheben vom hintergrund“) -> (RGBA, Rand)."""
    src = source('icons/' + name, box=512)
    im = src.copy()
    im.thumbnail((size, size), Image.LANCZOS)
    sq = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    sq.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    if hover:
        r, g, b, a = sq.split()
        from PIL import ImageEnhance
        sq = ImageEnhance.Brightness(Image.merge('RGB', (r, g, b))).enhance(1.12).convert('RGBA')
        sq.putalpha(a)
    # 0.141.0 kräftiger (Nutzer: „Schatten der icons sollten etwas kräftiger damit die icons sich vom hintergrund besser abheben,
    # teilweise vermischen sie etwas mit dem hintergrund“): Schlagschatten 0,40 -> 0,62, weiter und tiefer, dazu ein Saum rundherum
    return shadowed(sq, alpha=0.62, blur=max(1.4, size / 18.0), off=max(1, int(round(size / 20.0))), color=(10, 36, 74),
                    halo=0.42, halo_blur=max(1.0, size / 30.0))


# ================================================================== Tk: Bilder und Durchsicht
PH_MAX = 2500


def photo(widget, key, build):
    """PhotoImage zum Schlüssel (je Tk-Wurzel zwischengespeichert; build() liefert das PIL-Bild). Widgets halten ihr Bild selbst
    fest – das Aussortieren alter Einträge löscht darum nie ein angezeigtes Bild."""
    root = widget._root()
    cache = root.__dict__.setdefault('_aero_ph', {})
    ph = cache.get(key)
    if ph is None:
        ph = ImageTk.PhotoImage(build(), master=root)
        cache[key] = ph
        while len(cache) > PH_MAX:
            cache.pop(next(iter(cache)))
    return ph


def _flat_bg(widget):
    try:
        return str(widget.cget('background'))
    except Exception:  # noqa
        try:
            return str(widget.cget('bg'))
        except Exception:  # noqa
            return UI['PANEL']


def laid(w):
    """True, sobald w eine echte Lage/Größe hat – auch vor dem Einblenden des Fensters (verwaltet und schon ausgelegt).
    Nur winfo_ismapped() reichte nicht: gestreckte Knöpfe, die ihre Größe vor dem Einblenden bekommen, behielten sonst
    das Bild in flacher Größe (kein weiteres <Configure> beim Einblenden)."""
    try:
        if w.winfo_ismapped():
            return True
        return bool(w.winfo_manager()) and w.winfo_width() > 1 and w.winfo_height() > 1
    except Exception:  # noqa
        return False


def rows_behind(w, h=None):
    """Zeilenfarben hinter w (Höhe h, Lage aus winfo_y) – oder None, wenn w nicht auf einer Glanzleiste sitzt."""
    try:
        p = w.nametowidget(w.winfo_parent())
    except Exception:  # noqa
        return None
    info = getattr(p, '_aero_info', None)
    rows = info.get('rows') if info else None
    if not rows or not ACTIVE:
        return None
    lay = laid(w)
    if h is None:
        h = max(1, w.winfo_height() if lay else w.winfo_reqheight())
    y = w.winfo_y() if lay else max(0, (len(rows) - h) // 2)
    n = len(rows)
    return [rows[min(n - 1, max(0, y + i))] for i in range(h)]


_ORIG_KEYS = ('borderwidth', 'padx', 'pady', 'width', 'height', 'highlightthickness', 'compound', 'image')


def _text_of(w):
    try:
        tv = str(w.cget('textvariable'))
        if tv:
            return str(w.getvar(tv))
    except Exception:  # noqa
        pass
    return str(w.cget('text'))


def flat_size(w):
    """Angefragte Größe von w ohne Glanzbild (so groß wie in Hell/Dunkel). Gemerkt je Text, Schrift und Grundwerten: das Messen
    schaltet das Widget kurz zurück, und Tk meldet dabei jedes Mal eine neue Größe (<Configure>) - ohne Merken eine Endlosschleife."""
    o = getattr(w, '_aero_orig', None)
    if o is None:
        k = None
    else:
        k = (_text_of(w), str(w.cget('font')), tuple(o[x] for x in _ORIG_KEYS if x != 'image'), o['image'])
        if getattr(w, '_aero_fsk', None) == k:
            return w._aero_fs
    if o is None:
        fs = (w.winfo_reqwidth(), w.winfo_reqheight())
        w._aero_fs0 = fs
        return fs
    args = []
    for x in _ORIG_KEYS:
        args += ['-' + x, o[x]]
    w.tk.call(w._w, 'configure', *args)
    w._aero_shown = None
    fs = (w.winfo_reqwidth(), w.winfo_reqheight())
    w._aero_fsk, w._aero_fs = k, fs
    return fs


def show(w, ph, W, H):
    """Bild ph (W x H) als ganzes Widget zeigen; die angefragte Größe bleibt die flache (width/height in Pixeln)."""
    if getattr(w, '_aero_orig', None) is None:
        w._aero_orig = {k: str(w.cget(k)) for k in _ORIG_KEYS}
    w._aero_ph = ph
    sig = (str(ph), W, H)
    if getattr(w, '_aero_shown', None) == sig:          # nichts geändert: nicht neu setzen (Tk meldete sonst <Configure>)
        return
    w._aero_shown = sig
    w.tk.call(w._w, 'configure', '-image', ph, '-compound', 'center', '-borderwidth', 0, '-highlightthickness', 0,
              '-padx', 0, '-pady', 0, '-width', W, '-height', H)


def unshow(w):
    o = getattr(w, '_aero_orig', None)
    if o is None:
        return
    args = []
    for k in _ORIG_KEYS:
        args += ['-' + k, o[k]]
    try:
        w.tk.call(w._w, 'configure', *args)
    except Exception:  # noqa
        pass
    w._aero_orig = None
    w._aero_ph = None
    w._aero_key = None
    w._aero_shown = None
    w._aero_fsk = None


def alloc(w, W, H):
    """Tatsächlich zugeteilte Größe (gestreckte Knöpfe: fill/sticky), sonst die flache."""
    if laid(w):
        aw, ah = w.winfo_width(), w.winfo_height()
        if aw > 1 and ah > 1:
            return aw, ah
    return W, H


def pill(w, style, hot=False):
    """Widget w (tk.Label/Btn) als Glanzknopf zeigen. style: 'flat' (nur Leistenverlauf, Knopf erst unter der Maus), 'normal',
    'honey', 'tint' oder ('color', '#rrggbb'). Bild nach Größe, Zustand und Grund zwischengespeichert."""
    if not (HAVE_PIL and ImageTk):
        return
    W, H = flat_size(w)
    aw, ah = alloc(w, W, H)
    rows = rows_behind(w, ah)
    pl = plane_behind(w, aw, ah) if rows is None else None
    back = rows if rows is not None else (hx(_flat_parent(w)) or hx(UI['PANEL']))
    if hot:
        st = HOT.get(style, style) if isinstance(style, str) else (style[0], style[1], True)
    else:
        st = style
    bkey = tuple(rows) if rows is not None else (pl[0] if pl is not None else back)
    key = ('pill', aw, ah, st, bkey)
    if pl is not None:                               # auf Milchglas: eigenes Bild je Lage, am Widget gehalten (nicht im großen Speicher)
        ph = wphoto(w, key, lambda: button_img(aw, ah, st if st != 'flat' else 'normal', pl[1]()))
    elif st == 'flat':
        ph = photo(w, key, lambda: rows_img(aw, rows) if rows is not None else Image.new('RGB', (aw, ah), back))
    else:
        ph = photo(w, key, lambda: button_img(aw, ah, st, back))
    show(w, ph, W, H)
    w._aero_key = key


def _flat_parent(w):
    try:
        return _flat_bg(w.nametowidget(w.winfo_parent()))
    except Exception:  # noqa
        return UI['PANEL']


def see_through(w, content=None):
    """Label w auf einer Glanzleiste: zeigt den Verlauf der Leiste an seiner Stelle, darüber seinen Text (Tk) bzw. content
    (PIL-RGBA, z. B. das Logo – mittig)."""
    if not (HAVE_PIL and ImageTk):
        return
    W, H = flat_size(w)
    aw, ah = alloc(w, W, H)
    rows = rows_behind(w, ah)
    if rows is None:
        unshow(w)
        return
    key = ('see', aw, ah, tuple(rows), id(content))

    def build():
        im = rows_img(aw, rows).convert('RGBA')
        if content is not None:
            im.alpha_composite(content, ((aw - content.width) // 2, (ah - content.height) // 2))
        return im.convert('RGB')
    show(w, photo(w, key, build), W, H)
    w._aero_key = key


# ---- Leisten: Verlauf hinter einem Frame (platziertes Label ganz unten), Kinder rechnen ihn ein
def bar(frame, kind, tint=None):
    """frame bekommt im Aero-Design einen Glanzverlauf (kind aus BARS). Nur anmelden – gezeichnet wird in refresh()."""
    info = frame.__dict__.setdefault('_aero_info', {})
    info.update(kind=kind, tint=tint, root=True)
    _register(frame)
    return frame


def through(w):
    """Frame/Canvas in einer Leiste: zeigt den Verlauf der Eltern (Zeilen an seiner Stelle)."""
    info = w.__dict__.setdefault('_aero_info', {})
    info.update(kind=None, root=False)
    _register(w)
    return w


def label_through(w, content=None):
    """Label in einer Leiste durchsichtig machen (Text bzw. Bild content über dem Verlauf)."""
    info = w.__dict__.setdefault('_aero_info', {})
    info.update(kind='label', content=content, root=False)
    _register(w)
    return w


def _register(w):
    root = w._root()
    reg = root.__dict__.setdefault('_aero_reg', [])
    if w not in reg:
        reg.append(w)
        w.bind('<Configure>', lambda e, ww=w: schedule(ww), add='+')


def paint_now(w):
    """Neumalen SOFORT erledigen (0.155.1): Fenster- und Leerlauf-Ereignisse, keine Zeitgeber. Tk malt sonst erst im Leerlauf; kam
    vorher die naechste Verschiebung einer Leinwand voller Bedienelemente (weiches Scrollen, Ziehen an der Leiste, schnelles
    Mausrad), schob Windows noch nicht fertig gemalte Bildpunkte mit - Zeilen lagen doppelt (Nutzer: „sieht es schlieren“).
    -> Dauer in ms"""
    import _tkinter
    t = time.perf_counter()
    try:
        for _ in range(4):                                       # die Leinwand verschiebt ihre Teilfenster erst beim Neumalen (Leerlauf):
            w.update_idletasks()                                 # das erzeugt neue Malauftraege fuer das, was unten hereinkommt - so
            n = 0                                                # lange wiederholen, bis keiner mehr offen ist
            while n < 400 and w.tk.dooneevent(_tkinter.WINDOW_EVENTS | _tkinter.DONT_WAIT):
                n += 1
            if not n:
                break
    except Exception:  # noqa - Fenster schon zu
        pass
    return (time.perf_counter() - t) * 1000.0


def scroll_cmd(cv, axis='y'):
    """command fuer eine Bildlaufleiste, die eine Leinwand voller Bedienelemente rollt (0.155.2; Nutzer zog an der Leiste der
    Eigenschaften: „es sah beim ziehen so aus. Darf es aber nicht“): verschieben und sofort fertig malen. Kommen waehrend des Malens
    weitere Mausbewegungen, zaehlt nur die neueste Lage - die Leiste haengt der Maus nie hinterher."""
    st = {'busy': False, 'next': None}

    def cmd(*args):
        if st['busy']:
            st['next'] = args
            return
        st['busy'] = True
        try:
            while args:
                (cv.yview if axis == 'y' else cv.xview)(*args)
                paint_now(cv)
                args, st['next'] = st['next'], None
        except Exception:  # noqa - Leinwand schon zerstoert
            pass
        finally:
            st['busy'] = False
    cmd._hc_scroll = (cv, axis)
    return cmd


def scroll_units(cv, n, axis='y'):
    """Mausrad: um n Zeilen rollen und sofort fertig malen (siehe paint_now)"""
    (cv.yview_scroll if axis == 'y' else cv.xview_scroll)(n, 'units')
    paint_now(cv)


def schedule(w):
    if not ACTIVE:                                   # Hell/Dunkel: nichts zu tun (apply_theme räumt beim Wechsel selbst auf)
        return
    root = w._root()
    if root.__dict__.get('_aero_job') is None:
        try:
            root._aero_job = root.after_idle(lambda: refresh(root))
        except Exception:  # noqa
            root._aero_job = None


def _depth(w):
    return str(w).count('.')


def refresh(root):
    """Alle angemeldeten Leisten und durchsichtigen Widgets neu einrechnen (nur, was sich geändert hat). Eltern vor Kindern."""
    root._aero_job = None
    reg = [w for w in root.__dict__.get('_aero_reg', []) if _alive(w)]
    root._aero_reg = reg
    for w in sorted(reg, key=_depth):
        try:
            _apply(w)
        except Exception:  # noqa
            pass
    for w in _all_btns(root):
        try:
            w._aero_update()
        except Exception:  # noqa
            pass
    for cb in list(root.__dict__.get('_aero_glass_cbs', ())):
        try:
            cb()
        except Exception:  # noqa
            pass


def _all_btns(root):
    out = []
    for w in root.__dict__.get('_aero_reg', []):
        try:
            for c in w.winfo_children():
                if hasattr(c, '_aero_update'):
                    out.append(c)
        except Exception:  # noqa
            pass
    return out


def _alive(w):
    try:
        return bool(w.winfo_exists())
    except Exception:  # noqa
        return False


def wide(w):
    """Breite der Verlaufsbilder einer Leiste: mindestens 4096 px, Bildschirm, virtueller Bildschirm und Fensterbreite (auf
    1024 aufgerundet) – Tk streckt Bilder in Labels nicht; auf 5K-/49-Zoll-Monitoren blieb rechts sonst ein grauer Streifen
    (kern-7)."""
    try:
        d = w._root().__dict__
        scr = d.get('_aero_scrw')
        if scr is None:                              # Bildschirm ändert sich nicht: einmal je Tk-Wurzel fragen
            scr = d['_aero_scrw'] = max(4096, int(w.winfo_screenwidth()), int(w.winfo_vrootwidth()))
        n = max(scr, int(w.winfo_toplevel().winfo_width()))
    except Exception:  # noqa
        return 4096
    return -(-n // 1024) * 1024


def _apply(w):
    info = w._aero_info
    if not ACTIVE:
        _off(w)
        return
    if info.get('kind') == 'glass':
        _glass_apply(w)
        return
    h = w.winfo_height() if laid(w) else w.winfo_reqheight()
    h = max(1, h)
    if info.get('root'):
        sig = (info['kind'], info.get('tint'), h)
        if info.get('sig') != sig:
            info['rows'] = bar_rows(info['kind'], h, info.get('tint'))
            info['sig'] = sig
        rows = info['rows']
    elif info.get('kind') == 'label':
        see_through(w, info.get('content'))
        return
    else:
        rows = rows_behind(w, h)
        info['rows'] = rows
        if rows is None:
            _off(w)
            return
    W = wide(w)
    key = (W, tuple(rows))
    if info.get('shown') == key:
        return
    info['shown'] = key
    if w.winfo_class() == 'Canvas':
        ph = photo(w, ('wide', W, key[1]), lambda: rows_img(W, rows))
        w.delete('aero_bg')
        w.create_image(0, 0, anchor='nw', image=ph, tags='aero_bg')
        w.tag_lower('aero_bg')
        w._aero_ph = ph
        return
    lbl = info.get('bgl')
    if lbl is None or not _alive(lbl):
        import tkinter as tk
        lbl = tk.Label(w, bd=0, highlightthickness=0, padx=0, pady=0, anchor='nw')
        lbl._aero_bg = True                         # Verlaufsbild, kein Inhalt (Tests/Add-ons zählen Kinder ohne es)
        info['bgl'] = lbl
        for ev in info.get('binds', ()):
            lbl.bind(ev[0], ev[1])
    ph = photo(w, ('wide', W, key[1]), lambda: rows_img(W, rows))
    lbl.configure(image=ph, bg=to_hex(rows[len(rows) // 2]))          # Grund = mittlere Zeile (falls je breiter als das Bild)
    lbl._aero_ph = ph
    lbl.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')   # 'outside': auch über den Innenabstand (padx/pady) des Frames
    lbl.lower()


def _off(w):
    info = getattr(w, '_aero_info', None) or {}
    info['shown'] = None
    if info.get('kind') == 'label' or (info.get('kind') == 'glass' and _cls(w) == 'Label'):
        unshow(w)
        _restretch(w)
        return
    w.__dict__.pop('_aero_gph', None)
    lbl = info.pop('bgl', None)                     # wieder ganz weg (Hell/Dunkel sehen genau aus wie vorher, gleiche Widgets)
    if lbl is not None and _alive(lbl):
        lbl.destroy()
    try:
        if w.winfo_class() == 'Canvas':
            w.delete('aero_bg')
    except Exception:  # noqa
        pass


# ================================================================== Milchglas (0.141.0)
# Nutzer 2026-12-15: „Den hintergrund bei den kacheln und den eigenschaften könnten wir vielleicht etwas transparent gestalten das das
# hintergrundbild dann soweit strecken das es hinter den eigenschaften wie auch den kacheln sichtbar wird“, „Die kacheln selbst nicht
# transparent machen“, „Egal ob mit oder ohne, transparent wäre gut das wir den hintergrund auch bläulicher färben können, wie eben in
# den konzeptgrafiken, damit es nicht so aussieht, als wäre es gekappt“. Tk kennt keine Durchsicht: jede Milchglas-Fläche zeigt den
# passenden Ausschnitt EINES Bildes, das die ganze Arbeitsfläche (linkes Feld + 3D-Ansicht + Kachelfeld) bedeckt – unscharf und
# bläulich getönt (Lesbarkeit, NN/g „Glassmorphism“: lieber Unschärfe als bloße Durchsicht). Die 3D-Ansicht zeigt dasselbe Bild
# scharf (glrender.backdrop_uv). Ohne Bild (Haken aus, Hintergrund aus): bläulicher Glasverlauf. Karten (Abschnitte, Hilfe, Kacheln,
# Listen) bleiben deckend.
GLASS_K = 4                       # Quelle in 1/4 Größe: Milchglas ist unscharf, Strecken kostet fast nichts
GLASS_BLUR = 2.6                  # Gauß-Unschärfe in der kleinen Quelle (≈ 10 px im Fenster)
GLASS_TINT = ((0, '#f4fbff'), (0.5, '#e3f3fd'), (1, '#cfe9fa'))      # Tönung oben -> unten
GLASS_ALPHA = 0.5                 # Deckkraft der Tönung über dem Bild
GLASS_PLAIN = ((0, '#e6f5fe'), (0.5, '#d3ecfb'), (1, '#bfe2f8'))     # ohne Bild: bläulicher Glasverlauf (Konzeptgrafiken)
_GLASS_N = [0]


class Glass:
    """Milchglas-Quelle einer Arbeitsfläche W x H (Pixel): img = Bild ('cover' wie die 3D-Ansicht) oder None (nur Verlauf)."""

    def __init__(self, img, W, H):
        k = GLASS_K
        self.W, self.H, self.k = int(W), int(H), k
        w, h = max(1, -(-self.W // k)), max(1, -(-self.H // k))
        if img is not None:
            s = max(w / float(img.width), h / float(img.height))
            sw, sh = max(w, int(round(img.width * s))), max(h, int(round(img.height * s)))
            x0, y0 = (sw - w) // 2, (sh - h) // 2
            sm = img.convert('RGB').resize((sw, sh), Image.BILINEAR, reducing_gap=2.0).crop((x0, y0, x0 + w, y0 + h))
            sm = Image.blend(sm.filter(ImageFilter.GaussianBlur(GLASS_BLUR)), rows_img(w, vgrad(h, GLASS_TINT)), GLASS_ALPHA)
        else:
            sm = rows_img(w, vgrad(h, GLASS_PLAIN))
        # oben und unten gespiegelt verlängert: Inhalt einer Bildlauffläche reicht über die Fläche hinaus
        self.pad = p = h
        ext = Image.new('RGB', (w, h + 2 * p))
        flip = sm.transpose(Image.FLIP_TOP_BOTTOM)
        ext.paste(flip, (0, 0))
        ext.paste(sm, (0, p))
        ext.paste(flip, (0, p + h))
        self.sm = ext
        self.photo = img is not None
        _GLASS_N[0] += 1
        self.id = _GLASS_N[0]

    def crop(self, x, y, w, h):
        """Ausschnitt (PIL RGB, w x h) an der Lage x, y der Fläche (darf oben/unten über den Rand reichen)."""
        k, sm = float(self.k), self.sm
        w, h = max(1, int(w)), max(1, int(h))
        x0 = min(max(0.0, x / k), sm.width - 1.0)
        x1 = min(max(x0 + 0.01, (x + w) / k), float(sm.width))
        y0 = min(max(0.0, y / k + self.pad), sm.height - 1.0)
        y1 = min(max(y0 + 0.01, (y + h) / k + self.pad), float(sm.height))
        return sm.resize((w, h), Image.BILINEAR, box=(x0, y0, x1, y1))


def glass_area(area):
    """Fläche (Frame), über die das Milchglas-Bild gelegt wird; Lagen der Glas-Widgets zählen ab ihrer linken oberen Ecke."""
    area._root()._aero_glass_area = area


def set_glass(root, g):
    """Neue Milchglas-Quelle (Glass oder None) – alle Glas-Widgets werden neu eingerechnet."""
    root._aero_glass = g
    for w in root.__dict__.get('_aero_reg', ()):
        info = getattr(w, '_aero_info', None)
        if info and info.get('kind') == 'glass':
            info['shown'] = None
    if root.__dict__.get('_aero_job') is None:
        try:
            root._aero_job = root.after_idle(lambda: refresh(root))
        except Exception:  # noqa
            root._aero_job = None


def on_glass(root, cb):
    """cb() nach jedem Einrechnen (refresh) – z. B. Kacheln, die ihren Grund selbst zeichnen."""
    cbs = root.__dict__.setdefault('_aero_glass_cbs', [])
    if cb not in cbs:
        cbs.append(cb)


def glass(w, own=None):
    """Frame/Label/Canvas als Milchglas anmelden: zeigt im Aero-Design den Ausschnitt der Glasquelle an seiner Stelle (Labels:
    Text darüber, nicht gestreckt). In Hell/Dunkel ohne Wirkung. own=False: Rahmen, den sein Inhalt ganz bedeckt (Kacheln) - kein
    eigenes Bild und kein zusätzliches Kind-Widget, nur Grund für plane_behind seiner Kinder; bleibt bei erneutem Anmelden."""
    info = w.__dict__.setdefault('_aero_info', {})
    info.update(kind='glass', root=False)
    if own is not None:
        info['own'] = bool(own)
    _register(w)
    if not info.get('map') and info.get('own') is not False:
        # War w beim letzten Einrechnen verborgen (andere Kachelseite, anderer Reiter), kommt beim Zeigen nur dann ein <Configure>, wenn sich
        # auch die Größe geändert hat: nach einem Designwechsel blieben schon gesehene Seiten sonst ohne Hintergrund (0.193.1)
        info['map'] = True
        w.bind('<Map>', lambda e, ww=w: schedule(ww) if ACTIVE else None, add='+')
    return w


def _cls(w):
    try:
        return w.winfo_class()
    except Exception:  # noqa
        return ''


def glass_pos(w):
    """Lage von w in der Glasfläche. Inhalt von Bildlaufflächen zählt ohne die Verschiebung: das Glas wandert mit dem Inhalt
    (sonst müsste jedes Bild bei jedem Rollen neu gerechnet werden). None, wenn w nicht in der Fläche liegt."""
    root = w._root()
    area = root.__dict__.get('_aero_glass_area')
    if area is None:
        return None
    x = y = 0
    c = w
    try:
        while c is not area:
            if c is root:
                return None
            x += c.winfo_x()
            y += c.winfo_y()
            p = c.nametowidget(c.winfo_parent())
            if p.winfo_class() == 'Canvas':
                x += int(round(float(p.canvasx(0))))
                y += int(round(float(p.canvasy(0))))
            c = p
    except Exception:  # noqa
        return None
    return x, y


def plane_behind(w, W, H):
    """Milchglas hinter w (W x H), wenn seine Eltern aus Milchglas sind -> (Schlüssel, Bau-Funktion des PIL-Bilds) oder None."""
    if not ACTIVE:
        return None
    g = w._root().__dict__.get('_aero_glass')
    if g is None or not laid(w):
        return None
    try:
        p = w.nametowidget(w.winfo_parent())
    except Exception:  # noqa
        return None
    info = getattr(p, '_aero_info', None)
    if not info or info.get('kind') != 'glass':
        return None
    pos = glass_pos(w)
    if pos is None:
        return None
    W, H = max(1, int(W)), max(1, int(H))
    return ('g', g.id, pos[0], pos[1], W, H), (lambda: g.crop(pos[0], pos[1], W, H))


def wphoto(w, key, build, n=4):
    """PhotoImage am Widget selbst gemerkt (höchstens n): Milchglas-Bilder sind je Lage verschieden – im großen Speicher
    (photo, bis PH_MAX) blieben beim Ziehen der Fenstergröße sonst Hunderte große Bilder liegen."""
    d = w.__dict__.setdefault('_aero_gph', {})
    ph = d.get(key)
    if ph is None:
        ph = d[key] = ImageTk.PhotoImage(build(), master=w._root())
        while len(d) > n:
            d.pop(next(iter(d)))
    return ph


def _unstretch(w):
    """Label mit Text auf Milchglas nicht strecken (der Text steht mittig auf seinem Bild) – an derselben Stelle wie gestreckt:
    links bzw. rechts ausgerichtete Schrift bleibt links bzw. rechts."""
    if getattr(w, '_aero_pk', None) is not None:
        return
    try:
        if w.winfo_manager() != 'pack':
            return
        pi = w.pack_info()
        fill = str(pi.get('fill'))
        if fill not in ('x', 'both'):
            return
        a = str(w.cget('anchor'))
        side = 'w' if a in ('w', 'nw', 'sw') else ('e' if a in ('e', 'ne', 'se') else 'center')
        w._aero_pk = (fill, str(pi.get('anchor')))
        w.pack_configure(fill='none', anchor=side)
    except Exception:  # noqa
        pass


def _restretch(w):
    pk = getattr(w, '_aero_pk', None)
    if pk is None:
        return
    w._aero_pk = None
    try:
        w.pack_configure(fill=pk[0], anchor=pk[1])
    except Exception:  # noqa
        pass


def _glass_apply(w):
    info = w._aero_info
    g = w._root().__dict__.get('_aero_glass')
    if g is None:
        _off(w)
        return
    cls = _cls(w)
    if cls == 'Label':
        _glass_label(w, g)
        return
    if info.get('own') is False:
        return                                   # nur Grund für die Kinder (Kacheln): Kinder-Zählungen bleiben wie in Hell/Dunkel
    if not laid(w):
        return                                   # noch nicht ausgelegt / verborgener Reiter: kommt mit <Configure>
    pos = glass_pos(w)
    if pos is None:
        _off(w)
        return
    W, H = max(1, w.winfo_width()), max(1, w.winfo_height())
    key = ('g', g.id, pos[0], pos[1], W, H)
    if info.get('shown') == key:
        return
    info['shown'] = key
    ph = ImageTk.PhotoImage(g.crop(pos[0], pos[1], W, H), master=w._root())
    if cls == 'Canvas':
        w.delete('aero_bg')
        w.create_image(0, 0, anchor='nw', image=ph, tags='aero_bg')
        w.tag_lower('aero_bg')
        w._aero_ph = ph
        return
    lbl = info.get('bgl')
    if lbl is None or not _alive(lbl):
        import tkinter as tk
        lbl = tk.Label(w, bd=0, highlightthickness=0, padx=0, pady=0, anchor='nw')
        lbl._aero_bg = True                     # Glasbild, kein Inhalt (Tests/Add-ons zählen Kinder ohne es)
        info['bgl'] = lbl
        for ev in info.get('binds', ()):
            lbl.bind(ev[0], ev[1])
    lbl.configure(image=ph, bg=_flat_bg(w))
    lbl._aero_ph = ph
    lbl.place(x=0, y=0, relwidth=1, relheight=1, bordermode='outside')
    lbl.lower()


def _glass_label(w, g):
    _unstretch(w)
    W, H = flat_size(w)
    aw, ah = alloc(w, W, H)
    if not laid(w):
        return
    pos = glass_pos(w)
    if pos is None:
        unshow(w)
        return
    key = ('g', g.id, pos[0], pos[1], aw, ah)
    if getattr(w, '_aero_key', None) == key and getattr(w, '_aero_shown', None) is not None:
        return
    ph = wphoto(w, key, lambda: g.crop(pos[0], pos[1], aw, ah), n=2)
    show(w, ph, W, H)
    w._aero_key = key


# ================================================================== ttk (gilt im ganzen Programm, auch in den Generator-Fenstern)
# Alle Aero-Änderungen an ttk-Stilen laufen über „ttk::style map“ (Zustandsliste, leerer Zustand = immer) und „layout“ – beides
# lässt sich beim Verlassen exakt zurücksetzen (eine leere map wirkt wie keine). „configure“ ließe Spuren: ttk kennt kein Entfernen
# eines Werts, so blieben Pfeilfarbe und Griffrillen der Bildlaufleisten nach Aero verändert (kern-1).
# clam-Elemente werden durch Bild-Elemente derselben Größe ersetzt (an unsichtbaren Probe-Widgets gemessen): Abstände und Layouts
# bleiben, nichts verrutscht. Durchsichtige Bildpunkte eines Bild-Elements zeigen die Hintergrundfarbe des Stils (ttk füllt damit).
SCROLL = dict(troughcolor='#eaf5fc', background='#cfe8fa', bordercolor='#8fc0e2', arrowcolor='#2f6a9a', lightcolor='#f6fbff',
              darkcolor='#aed5f0', gripcount=0)
EDGE = '#8ec4e6'                             # Glasrand (wie STYLES['normal'])
EDGE_HOT = '#5aa9de'                         # Rand unter der Maus
EDGE_OFF = '#bccfdd'                         # Rand gesperrt
FIELD = UI['PANEL2']                         # Feld der Auswahllisten = ihre Auswahlfarbe (ui._style): Textauswahl unsichtbar wie bisher
CHECK_EDGE = '#5d9cd2'                       # Rand der Glas-Häkchen (kräftiger als EDGE: kleines Bedienelement)
GLYPH = '#1f4b74'                            # Pfeil auf Glas
GLYPH_OFF = '#9db4c6'


def glass_img(w, h, style='normal', edge=None, r=0.0, open_left=False, open_bottom=False):
    """Glasfläche w x h (PIL RGBA) für ttk-Bild-Elemente und Häkchen: Verlauf aus STYLES[style] (oder ('color', '#rrggbb')),
    Glanz oben, heller Innenrand, 1 px Rand in edge (sonst der Rand des Stils); Ecken mit Radius r durchsichtig. open_left /
    open_bottom: diese Seite ohne Rand und Rundung (Anschluss an das Nachbar-Element bzw. an die Reiterseite)."""
    w, h = max(2, int(w)), max(2, int(h))
    ex = int(r) + 3
    W, H = w + (ex if open_left else 0), h + (ex if open_bottom else 0)
    if isinstance(style, tuple):
        body, e0, (g0, g1) = color_style(style[1], hot=len(style) > 2 and style[2])
        e0 = tuple(int(v) for v in e0)
    else:
        body, e0, (g0, g1) = STYLES[style]
        e0 = hx(e0)
    e = hx(edge) if isinstance(edge, str) else (tuple(edge) if edge else e0)
    out = Image.new('RGB', (W, H), e)
    inner = rmask(W, H, r, 1)
    out.paste(rows_img(W, vgrad(H, body)), (0, 0), inner)
    out.paste((255, 255, 255), (0, 0, W, H), ImageChops.multiply(rmask(W, H, r, 1.6), _fade(W, H, g0, g1, 0.47)))
    ring = ImageChops.multiply(ImageChops.subtract(inner, rmask(W, H, r, 2)), _fade(W, H, 0.7, 0.0, 0.6))
    out.paste((255, 255, 255), (0, 0, W, H), ring)
    out = out.convert('RGBA')
    out.putalpha(rmask(W, H, r))
    return out.crop((W - w if open_left else 0, 0, W, h))


def field_img(w, h, edge, fill=None, shade='#e2eff8'):
    """Feld einer Auswahlliste (PIL RGB): einfarbig (FIELD), 1 px Rand edge, innen oben eine zarte Schattenlinie (wie Windows 7)."""
    im = Image.new('RGB', (max(3, int(w)), max(3, int(h))), hx(fill or FIELD))
    d = ImageDraw.Draw(im)
    d.line((1, 1, im.width - 2, 1), fill=hx(shade))
    d.rectangle((0, 0, im.width - 1, im.height - 1), outline=hx(edge))
    return im


def glyph_img(gw, gh, color, up=False, shine=True):
    """Pfeil-Dreieck gw x gh (PIL RGBA), auf Glas mit weißem Lichtsaum 1 px darunter (geprägt, wie Aero)."""
    gw, gh = max(3, int(gw)), max(2, int(gh))
    m = Image.new('L', (gw * SS, gh * SS), 0)
    W, H = gw * SS, gh * SS
    pts = [(0, H), (W, H), (W / 2.0, 0)] if up else [(0, 0), (W, 0), (W / 2.0, H)]
    ImageDraw.Draw(m).polygon(pts, fill=255)
    m = m.resize((gw, gh), Image.LANCZOS)
    out = Image.new('RGBA', (gw, gh + (1 if shine else 0)), (0, 0, 0, 0))
    if shine:
        lt = Image.new('RGBA', (gw, gh), (255, 255, 255, 0))
        lt.putalpha(m.point(lambda v: int(v * 0.8)))
        out.alpha_composite(lt, (0, 1))
    col = Image.new('RGBA', (gw, gh), hx(color) + (0,))
    col.putalpha(m)
    out.alpha_composite(col, (0, 0))
    return out


def _tick(b, color='#173a5e'):
    """Haken b x b (PIL RGBA), dunkel mit hellem Saum darunter."""
    S = b * SS
    m = Image.new('L', (S, S), 0)
    d = ImageDraw.Draw(m)
    pts = [(0.25 * S, 0.52 * S), (0.43 * S, 0.70 * S), (0.76 * S, 0.29 * S)]
    lw = max(1.7 * SS, 0.15 * S)
    d.line(pts, fill=255, width=int(round(lw)), joint='curve')
    for x, y in (pts[0], pts[-1]):
        d.ellipse((x - lw / 2.0, y - lw / 2.0, x + lw / 2.0, y + lw / 2.0), fill=255)
    m = m.resize((b, b), Image.LANCZOS)
    out = Image.new('RGBA', (b, b), (0, 0, 0, 0))
    lt = Image.new('RGBA', (b, b), (255, 255, 255, 0))
    lt.putalpha(m.point(lambda v: int(v * 0.55)))
    out.alpha_composite(lt.crop((0, 0, b, b - 1)), (0, 1))
    col = Image.new('RGBA', (b, b), hx(color) + (0,))
    col.putalpha(m)
    out.alpha_composite(col)
    return out


def check_img(w, h, box, kind='check', state='off'):
    """Glas-Kästchen (kind 'check') bzw. Glas-Optionspunkt ('radio') für tk.Checkbutton/Radiobutton im Aero-Design (PIL RGBA w x h,
    durchsichtig; links, senkrecht mittig auf der Textzeile). state: 'off' (Glas), 'on' (Kästchen gelbes Gel mit Haken bzw.
    Gel-Perle im Glaskreis – aktiv = gelb wie die Umschaltknöpfe Volumenkörper/Loch) oder 'tri' (unbestimmt)."""
    w, h = max(1, int(w)), max(1, int(h))
    out = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    b = max(5, min(int(box), w, h))
    y0 = max(0, int(round((h - 1 - b) / 2.0)))
    on = state == 'on'
    if kind == 'radio':
        out.alpha_composite(glass_img(b, b, 'normal', CHECK_EDGE, r=b / 2.0), (0, y0))
        if state in ('on', 'tri'):
            d = max(3, int(round(b * 0.56)))
            d += (b - d) % 2                        # gleicher Rand links/rechts
            orb = glass_img(d, d, 'honey' if on else 'disabled', '#c99400' if on else EDGE_OFF, r=d / 2.0)
            out.alpha_composite(orb, ((b - d) // 2, y0 + (b - d) // 2))
    else:
        out.alpha_composite(glass_img(b, b, 'honey' if on else 'normal', '#c99400' if on else CHECK_EDGE, r=max(2.0, b * 0.2)),
                            (0, y0))
        if on:
            out.alpha_composite(_tick(b), (0, y0))
        elif state == 'tri':
            d = max(3, int(round(b * 0.46)))
            d += (b - d) % 2
            out.alpha_composite(glass_img(d, d, ('color', '#4d9fd8'), '#2f7fc0', r=1.0), ((b - d) // 2, y0 + (b - d) // 2))
    return out


def _tcl_list(items):
    return ' '.join('{%s}' % x for x in items)


def _sget(root, kind, style, opt):
    """Ist-Stand (Text) einer map-Option bzw. eines Layouts – genau so wieder setzbar. None: gibt es nicht."""
    try:
        if kind == 'layout':
            return root.tk.eval('ttk::style layout %s' % style)
        return root.tk.eval('ttk::style map %s -%s' % (style, opt))
    except Exception:  # noqa
        return None


def _sset(root, st, kind, style, opt, val):
    if kind == 'layout':
        if isinstance(val, str):
            root.tk.call('ttk::style', 'layout', style, val)
        else:
            st.layout(style, val)
    else:
        root.tk.call('ttk::style', 'map', style, '-' + opt, val)


def _relayout(spec, ren, add=None):
    """Layout (Python-Form von ttk) mit umbenannten Elementen (gleicher Aufbau, gleiche Optionen); add: Kinder für neue Namen.
    Ersetzte Elemente verlieren die Markierung 'border' (ttk zeichnet solche Elemente NACH ihren Kindern – ein deckendes Bild
    verdeckte sonst die Schrift des Knopfs)."""
    out = []
    for name, opts in spec or ():
        o = dict(opts or {})
        if o.get('children'):
            o['children'] = _relayout(o['children'], ren, add)
        nm = ren.get(name, name)
        if nm != name:
            o.pop('border', None)
        if add and nm in add:
            o['children'] = list(o.get('children') or []) + list(add[nm])
        out.append((nm, o))
    return out


def _has(spec, name):
    return any(n == name or _has((o or {}).get('children'), name) for n, o in spec or ())


def _split(dx, dy):
    return (dx // 2, dy // 2, dx - dx // 2, dy - dy // 2)


def _measure(root, st):
    """Größen der clam-Elemente, die Aero durch Bilder ersetzt (hängen von der Bildschirm-Skalierung ab): an unsichtbaren Probe-
    Widgets mit Teil-Layouts gemessen (angefragte Größe, nichts wird gezeichnet). Die Probe-Widgets liegen in einem eigenen Rahmen –
    die automatischen Namen späterer Widgets bleiben gleich."""
    import tkinter as tk
    from tkinter import ttk
    m = {'lay': {}}
    for s in ('TCombobox', 'TSpinbox', 'TButton', 'TNotebook.Tab'):
        try:
            m['lay'][s] = st.layout(s)
        except Exception:  # noqa
            pass
    fr = tk.Frame(root, name='aero_ttk_probe')

    def req(cls, style, **kw):
        w = cls(fr, style=style, **kw)
        try:
            return int(w.winfo_reqwidth()), int(w.winfo_reqheight())
        finally:
            w.destroy()

    def part(key, fn):
        try:
            m[key] = fn()
        except Exception as ex:  # noqa  (dieses Element bleibt dann clam)
            print('Aero-ttk (%s):' % key, ex, file=sys.stderr)

    def cb():
        lay = m['lay']['TCombobox']
        if not (_has(lay, 'Combobox.downarrow') and _has(lay, 'Combobox.field')):
            raise ValueError('unbekanntes Layout %r' % (lay,))
        inner = [('Combobox.padding', {'sticky': 'nswe', 'children': [('Combobox.textarea', {'sticky': 'nswe'})]})]
        st.layout('AeroProbe1.TCombobox', [('Combobox.field', {'sticky': 'nswe', 'children': inner})])
        st.layout('AeroProbe2.TCombobox', inner)
        a, b, c = (req(ttk.Combobox, s, width=8) for s in ('TCombobox', 'AeroProbe1.TCombobox', 'AeroProbe2.TCombobox'))
        return dict(h=a[1], aw=a[0] - b[0], pad=_split(b[0] - c[0], b[1] - c[1]), bh=a[1] if a[1] > b[1] else 0)

    def sp():
        lay = m['lay']['TSpinbox']
        if not (_has(lay, 'Spinbox.uparrow') and _has(lay, 'Spinbox.downarrow')):
            raise ValueError('unbekanntes Layout %r' % (lay,))
        st.layout('AeroProbe1.TSpinbox', [('Spinbox.uparrow', {'sticky': ''})])
        st.layout('AeroProbe2.TSpinbox', [('Spinbox.downarrow', {'sticky': ''})])
        return dict(up=req(ttk.Spinbox, 'AeroProbe1.TSpinbox'), dn=req(ttk.Spinbox, 'AeroProbe2.TSpinbox'))

    def bt():
        lay = m['lay']['TButton']
        if not (lay and lay[0][0] == 'Button.border'):
            raise ValueError('unbekanntes Layout %r' % (lay,))
        st.layout('AeroProbe1.TButton', lay[0][1].get('children') or [])
        a, b = req(ttk.Button, 'TButton', text='OK'), req(ttk.Button, 'AeroProbe1.TButton', text='OK')
        return dict(h=a[1], pad=_split(a[0] - b[0], a[1] - b[1]))

    def nb():
        lay = m['lay']['TNotebook.Tab']
        if not (lay and lay[0][0] == 'Notebook.tab'):
            raise ValueError('unbekanntes Layout %r' % (lay,))
        st.layout('AeroProbe1.TLabel', [('Notebook.tab', {'sticky': 'nswe', 'children': [('Label.label', {'sticky': 'nswe'})]})])
        st.layout('AeroProbe2.TLabel', [('Label.label', {'sticky': 'nswe'})])
        a, b = req(ttk.Label, 'AeroProbe1.TLabel', text='Xg'), req(ttk.Label, 'AeroProbe2.TLabel', text='Xg')
        dx, dy = a[0] - b[0], a[1] - b[1]
        pad = (dx // 2, dy, dx - dx // 2, 0) if 2 * dy <= dx else _split(dx, dy)     # clam: Rand oben/seitlich, unten offen
        return dict(lh=b[1], pad=pad)

    try:
        part('scale_h', lambda: req(ttk.Scale, 'Horizontal.TScale', orient='horizontal')[1])
        part('cb', cb)
        part('sp', sp)
        part('bt', bt)
        part('nb', nb)
    finally:
        fr.destroy()
    return m


def _elements(root, st, m):
    """Bild-Elemente einmal je Tk-Wurzel anlegen (die Bilder bleiben in root.__dict__) -> {Gruppe: fertig?}."""
    d = root.__dict__
    imgs = d.setdefault('aero_ttk_imgs', {})
    have = set(st.element_names())

    def P(key, im):
        ph = imgs.get(key)
        if ph is None:
            ph = imgs[key] = ImageTk.PhotoImage(im, master=root)
        return ph

    def ec(name, *a, **kw):
        if name not in have:
            st.element_create(name, 'image', *a, **kw)
            have.add(name)

    def group(key, names, fn):
        try:
            fn()
        except Exception as ex:  # noqa
            print('Aero-ttk (%s):' % key, ex, file=sys.stderr)
        return all(n in have for n in names)

    ok = {}

    def scale():
        H = max(12, int(m['scale_h']))
        kh = max(10, H - 2)
        kw = int(round(kh * 1.9))
        tube = max(4, int(round(H * 0.38)))
        tr = P('sc_tr', trough_img(48, H, tube, None))
        k0, k1 = P('sc_k0', knob_img(kw, kh)), P('sc_k1', knob_img(kw, kh, hot=True))
        ec('Aero.Horizontal.Scale.trough', tr, border=(tube // 2 + 2, 0), sticky='ew')
        ec('Aero.Horizontal.Scale.slider', k0, ('pressed', k1), ('active', k1))
    if 'scale_h' in m:
        ok['scale'] = group('scale', ('Aero.Horizontal.Scale.trough', 'Aero.Horizontal.Scale.slider'), scale)

    def combo():
        c = m['cb']
        H, AW = c['h'], c['aw']
        f = {k: P('cbf_' + k, field_img(7, H, e, fill)) for k, e, fill in (
            ('n', EDGE, FIELD), ('h', EDGE_HOT, FIELD), ('f', HOT_EDGE, FIELD), ('d', EDGE_OFF, '#f1f5f8'))}
        ec('Aero.Combobox.field', f['n'], ('disabled', f['d']), ('focus', f['f']), ('pressed', f['h']), ('active', f['h']),
           border=(2, 2, 2, 2), padding=c['pad'], sticky='nswe', width=0, height=0)
        t = max(1, int(H * 0.62))
        b = {k: P('cbb_' + k, glass_img(AW, H, s, e, open_left=True)) for k, s, e in (
            ('n', 'normal', EDGE), ('h', 'hover', EDGE_HOT), ('p', 'pressed', '#3d8fcc'), ('f', 'normal', HOT_EDGE),
            ('d', 'disabled', EDGE_OFF))}
        ec('Aero.Combobox.button', b['n'], ('disabled', b['d']), ('pressed', b['p']), ('active', b['h']), ('focus', b['f']),
           border=(1, t, 1, max(1, H - t - 1)), padding=(0, 0, 0, 0), sticky='nswe', width=AW, height=c['bh'])
        gw = max(7, int(round(H * 0.3))) | 1
        g0, g1 = P('cbg_n', glyph_img(gw, (gw + 1) // 2, GLYPH)), P('cbg_d', glyph_img(gw, (gw + 1) // 2, GLYPH_OFF, shine=False))
        ec('Aero.Combobox.glyph', g0, ('disabled', g1), sticky='')
    if 'cb' in m:
        ok['cb'] = group('cb', ('Aero.Combobox.field', 'Aero.Combobox.button', 'Aero.Combobox.glyph'), combo)

    def spin():
        def arrow(size, style, edge, up, col):
            w, h = size
            im = glass_img(w, h, style, edge)
            gw = max(3, min(w - 4, h + 1)) | 1
            gh = max(2, min((gw + 1) // 2, h - 3))
            g = glyph_img(gw, gh, col, up=up, shine=style != 'disabled')
            im.alpha_composite(g, ((w - g.width) // 2, max(0, (h - g.height) // 2)))
            return im
        for nm, up, size in (('up', True, m['sp']['up']), ('down', False, m['sp']['dn'])):
            a0 = P('sp%s_n' % nm, arrow(size, 'normal', EDGE, up, GLYPH))
            a1 = P('sp%s_d' % nm, arrow(size, 'disabled', EDGE_OFF, up, GLYPH_OFF))
            ec('Aero.Spinbox.%sarrow' % nm, a0, ('disabled', a1))
    if 'sp' in m:
        ok['sp'] = group('sp', ('Aero.Spinbox.uparrow', 'Aero.Spinbox.downarrow'), spin)

    def button():
        H = m['bt']['h']
        r = max(2.0, round(H * 0.1))
        lr = int(r) + 2
        t = max(lr, int(H * 0.62))
        b = {k: P('btn_' + k, glass_img(2 * lr + 1, H, s, e, r=r)) for k, s, e in (
            ('n', 'normal', EDGE), ('h', 'hover', EDGE_HOT), ('p', 'pressed', '#3d8fcc'), ('d', 'disabled', EDGE_OFF))}
        ec('Aero.Button.border', b['n'], ('disabled', b['d']), ('pressed', b['p']), ('active', b['h']),
           border=(lr, t, lr, max(lr, H - t - 1)), padding=m['bt']['pad'], sticky='nswe', width=0, height=0)
    if 'bt' in m:
        ok['bt'] = group('bt', ('Aero.Button.border',), button)

    def tabs():
        n = m['nb']
        pad = n['pad']
        H = n['lh'] + 4 + pad[1] + pad[3]                 # Reiter: Schrift + Innenabstand (clam 2/2) + Rand
        r = max(2.0, round(n['lh'] * 0.16))
        lr = int(r) + 2
        t = max(lr, int(H * 0.6))
        im = {k: P('tab_' + k, glass_img(2 * lr + 1, H + dh, s, e, r=r, open_bottom=True)) for k, s, e, dh in (
            ('n', 'normal', EDGE, 0), ('h', 'hover', EDGE_HOT, 0), ('s', 'tabsel', EDGE, 2), ('d', 'disabled', EDGE_OFF, 0))}
        ec('Aero.Notebook.tab', im['n'], ('selected', im['s']), ('disabled', im['d']), ('active', im['h']),
           border=(lr, t, lr, max(1, H - t - 1)), padding=pad, sticky='nswe', width=0, height=0)
    if 'nb' in m:
        ok['nb'] = group('nb', ('Aero.Notebook.tab',), tabs)
    return ok


def _ops(m):
    """Aero-Änderungen als Liste (art, stil, option, wert): art 'layout' (wert: Layout) oder 'map' (wert: Zustandsliste als Tcl)."""
    ops, ok, lay = [], m.get('ok', {}), m.get('lay', {})

    def L(style, spec):
        ops.append(('layout', style, None, spec))

    def M(style, opt, *pairs):
        ops.append(('map', style, opt, _tcl_list([x for p in pairs for x in p])))
    if ok.get('scale'):
        L('Horizontal.TScale', [('Aero.Horizontal.Scale.trough', {'sticky': 'nswe', 'children': [
            ('Aero.Horizontal.Scale.slider', {'side': 'left', 'sticky': ''})]})])
        M('Horizontal.TScale', 'background', ('', UI['PANEL']))        # Grund neben der Glasrinne (auch unter der Maus)
    for s in ('Vertical.TScrollbar', 'Horizontal.TScrollbar'):
        M(s, 'background', ('disabled', '#e6f1f8'), ('pressed', '#a9d7f4'), ('active', MENU_ACTIVE), ('', SCROLL['background']))
        M(s, 'arrowcolor', ('disabled', GLYPH_OFF), ('', SCROLL['arrowcolor']))
        for k in ('troughcolor', 'bordercolor', 'lightcolor', 'darkcolor', 'gripcount'):
            M(s, k, ('', SCROLL[k]))
    if ok.get('cb'):
        L('TCombobox', _relayout(lay['TCombobox'], {'Combobox.downarrow': 'Aero.Combobox.button', 'Combobox.field': 'Aero.Combobox.field'},
                                 {'Aero.Combobox.button': [('Aero.Combobox.glyph', {'sticky': ''})]}))
        for k in ('bordercolor', 'lightcolor', 'darkcolor'):            # Rahmen der Aufklappliste
            M('ComboboxPopdownFrame', k, ('', '#6fa8d6'))
    if ok.get('sp'):
        L('TSpinbox', _relayout(lay['TSpinbox'], {'Spinbox.uparrow': 'Aero.Spinbox.uparrow', 'Spinbox.downarrow': 'Aero.Spinbox.downarrow'}))
        M('TSpinbox', 'fieldbackground', ('disabled', '#f1f5f8'), ('', FIELD))
        M('TSpinbox', 'bordercolor', ('disabled', EDGE_OFF), ('focus', HOT_EDGE), ('active', EDGE_HOT), ('', EDGE))
        M('TSpinbox', 'lightcolor', ('', '#ffffff'))
        M('TSpinbox', 'foreground', ('disabled', '#8aa4b8'), ('', UI['FG']))
    if ok.get('bt'):
        L('TButton', _relayout(lay['TButton'], {'Button.border': 'Aero.Button.border'}))
        M('TButton', 'background', ('', UI['PANEL']))                    # runde Ecken: Grund wie die Fenster
        M('TButton', 'foreground', ('disabled', '#8aa4b8'), ('', UI['FG']))
    if ok.get('nb'):
        L('TNotebook.Tab', _relayout(lay['TNotebook.Tab'], {'Notebook.tab': 'Aero.Notebook.tab'}))
        M('TNotebook', 'background', ('', UI['PANEL']))
        M('TNotebook', 'bordercolor', ('', EDGE))
        M('TNotebook', 'lightcolor', ('', '#f7fcff'))
        M('TNotebook', 'darkcolor', ('', '#d3eaf8'))
        M('TNotebook.Tab', 'foreground', ('disabled', '#8aa4b8'), ('', UI['FG']))
    return ops


def _ttk_on(root, st, ops):
    """Aero-Änderungen setzen; beim Wechsel nach Aero vorher den Ist-Stand merken. Schon Aero (erneuter Aufruf): nur wieder setzen,
    was inzwischen jemand anderes geändert hat."""
    d = root.__dict__
    saved = d.get('aero_ttk_saved')
    if saved is None:
        saved = []
        for kind, style, opt, val in ops:
            orig = _sget(root, kind, style, opt)
            if orig is None:
                continue
            try:
                _sset(root, st, kind, style, opt, val)
            except Exception as ex:  # noqa
                print('Aero-ttk (%s %s):' % (style, opt or 'layout'), ex, file=sys.stderr)
                continue
            saved.append([kind, style, opt, val, orig, _sget(root, kind, style, opt)])
        d['aero_ttk_saved'] = saved
        return
    for rec in saved:
        kind, style, opt, val = rec[:4]
        if _sget(root, kind, style, opt) != rec[5]:
            try:
                _sset(root, st, kind, style, opt, val)
                rec[5] = _sget(root, kind, style, opt)
            except Exception:  # noqa
                pass


def _ttk_off(root, st):
    """Zurück auf den gemerkten Stand – nur, was noch so ist, wie Aero es gesetzt hat (was ui._style() inzwischen selbst neu
    gesetzt hat, bleibt dessen Wert)."""
    saved = root.__dict__.pop('aero_ttk_saved', None)
    for kind, style, opt, _val, orig, mine in reversed(saved or ()):
        try:
            if _sget(root, kind, style, opt) == mine:
                _sset(root, st, kind, style, opt, orig)
        except Exception:  # noqa
            pass


# ---- Häkchen und Optionspunkte (tk.Checkbutton / tk.Radiobutton mit Anzeiger)
_CB_KEYS = ('indicatoron', 'image', 'selectimage', 'tristateimage', 'compound', 'width', 'height', 'padx', 'pady', 'bd',
            'offrelief', 'selectcolor')


def _px(w, k):
    return int(round(w.winfo_fpixels(str(w.cget(k)))))


def cb_skin(w):
    """tk.Checkbutton/Radiobutton mit Anzeiger im Aero-Design: Glas-Kästchen bzw. Glas-Punkt als Bild statt des Windows-Kästchens
    (indicatoron=0, compound left). Angefragte Größe und Lage des Texts bleiben auf den Bildpunkt gleich (Tk 8.6, gemessen): Abstand
    padx+bd+1, Bild so breit wie der Platz des Anzeigers minus padx+bd+3, Höhe in Pixeln fest, Rand 0, immer 'sunken' (Tk
    verschiebt den Inhalt eingesunkener Knöpfe um 1 px – so in jedem Zustand gleich, nichts springt beim Anklicken), selectcolor
    leer (der Grund wechselt beim Anhaken nicht die Farbe). Klick, Tastatur, variable, command und state bleiben die von Tk.
    Bei größerer DPI/UI-Größe (über 144 dpi/100 %) wächst das Kästchen mit der Schrift, das Widget wird um so viel breiter (0.171.0).
    Stimmt die Größe danach nicht genau, bleibt das Widget, wie es war. -> True, wenn umgestellt."""
    if getattr(w, '_aero_cb0', None) is not None or not (HAVE_PIL and ImageTk):
        return False
    o = None
    try:
        if (not w.getboolean(w.cget('indicatoron')) or str(w.cget('image')) or str(w.cget('bitmap'))
                or str(w.cget('overrelief')) or (str(w.cget('relief')) != 'flat' and _px(w, 'bd') > 0)):
            return False
        o = {k: str(w.cget(k)) for k in _CB_KEYS}
        W0, H0 = int(w.winfo_reqwidth()), int(w.winfo_reqheight())
        hl, bd, px, py = (_px(w, k) for k in ('highlightthickness', 'bd', 'padx', 'pady'))
        w.configure(indicatoron=0)
        IS = W0 - int(w.winfo_reqwidth())                # Platz des Anzeigers (Tk rechnet nur ihn dazu)
        w.configure(indicatoron=1)
        # Tk malt den Anzeiger immer gleich gross; hier waechst er mit DPI und UI-Groesse (0.171.0) - nur dann wird das Widget breiter
        mehr = int(round(IS * (max(1.0, float(w.tk.call('tk', 'scaling')) / 2.0) - 1.0)))
        IS, W0 = IS + mehr, W0 + mehr
        th = H0 - 2 * py - 2 * (hl + bd + 1) - 2         # Höhe des Texts
        iw, ih = IS - px - bd - 3, th + 1
        if iw < 9 or th < 9:
            return False
        box = min(iw - 1, max(11, int(round(th * 0.56))))  # 1 px Luft mehr zur Schrift (sonst zu eng am Text)
        kind = 'radio' if w.winfo_class() == 'Radiobutton' else 'check'
        imgs = [photo(w, ('cbx', kind, s, iw, ih, box), lambda s=s: check_img(iw, ih, box, kind, s)) for s in ('off', 'on', 'tri')]
        px1, py1 = px + bd + 1, max(0, py + bd - 1)
        width = 0 if _px(w, 'width') == 0 else W0 - 2 * px1 - 2 * (hl + 1)
        w.configure(indicatoron=0, image=imgs[0], selectimage=imgs[1], tristateimage=imgs[2], compound='left', padx=px1, pady=py1,
                    bd=0, offrelief='sunken', selectcolor='', width=width, height=H0 - 2 * py1 - 2 * (hl + 1))
        if (int(w.winfo_reqwidth()), int(w.winfo_reqheight())) != (W0, H0):
            w.configure(**o)
            return False
        w._aero_cb0 = o
        w._aero_cbimgs = imgs
        return True
    except Exception:  # noqa
        if o is not None:
            try:
                w.configure(**o)
            except Exception:  # noqa
                pass
        return False


def _theme_map():
    """Farben des Aero-Designs -> Farben des jetzt aktiven Designs (so ordnet ui.apply_theme beim Umfärben zu)."""
    ui = sys.modules.get((__package__ or 'hc') + '.ui')
    try:
        new = ui.THEMES[ui.THEME_NAME]
        return {UI[k].lower(): new[k] for k in UI if k != 'ACCTXT' and k in new}
    except Exception:  # noqa
        return {}


def cb_unskin(w, cmap=None):
    """Häkchen wieder wie vorher (alle gemerkten Optionen; selectcolor in den Farben des jetzt aktiven Designs – apply_theme hat
    die leere Farbe beim Umfärben übergangen)."""
    o = getattr(w, '_aero_cb0', None)
    if o is None:
        return
    w._aero_cb0 = w._aero_cbimgs = None
    try:
        if not w.winfo_exists():
            return
        o = dict(o)
        sc = o.get('selectcolor', '')
        o['selectcolor'] = (cmap if cmap is not None else _theme_map()).get(sc.lower(), sc)
        w.configure(**o)
    except Exception:  # noqa
        pass


_CB_FIND = ('apply {{w} {set out {}; set todo [list $w]; while {[llength $todo]} {set todo [lassign $todo c]; '
            'foreach k [winfo children $c] {lappend todo $k; if {[winfo class $k] in {Checkbutton Radiobutton}} {lappend out $k}}}; '
            'return $out}} ')


def _cb_find(root):
    """Alle Checkbutton/Radiobutton unter root (eine Tcl-Schleife statt eines Python-Durchlaufs über alle Widgets)."""
    out = []
    for p in root.tk.splitlist(root.tk.eval(_CB_FIND + str(root._w))):
        try:
            out.append(root.nametowidget(str(p)))
        except Exception:  # noqa  (nicht aus Python erzeugt)
            pass
    return out


def _cb_mapped(root, path):
    """<Map> der Klassen Checkbutton/Radiobutton (nur im Aero-Design angemeldet): später erzeugte Häkchen bekommen ihr Glasbild,
    bevor Tk sie zum ersten Mal zeichnet."""
    if not ACTIVE:
        return
    try:
        w = root.nametowidget(path)
    except Exception:  # noqa
        return
    if cb_skin(w):
        root.__dict__.setdefault('_aero_cbs', weakref.WeakSet()).add(w)


def _cb_hook(root, on):
    """Klassen-Bindung <Map> an-/abmelden; die vorherigen Skripte der Klassen werden genau wiederhergestellt."""
    d = root.__dict__
    h = d.get('_aero_cbhook')
    if on and h is None:
        name = root.register(lambda path: _cb_mapped(root, path))
        old = {}
        for cls in ('Checkbutton', 'Radiobutton'):
            old[cls] = str(root.tk.call('bind', cls, '<Map>'))
            root.tk.call('bind', cls, '<Map>', '+%s %%W' % name)
        d['_aero_cbhook'] = (name, old)
    elif not on and h is not None:
        name, old = h
        for cls, script in old.items():
            root.tk.call('bind', cls, '<Map>', script)
        try:
            root.deletecommand(name)
        except Exception:  # noqa
            pass
        d['_aero_cbhook'] = None


def _cb_all(root, on):
    d = root.__dict__
    if on:
        reg = d.setdefault('_aero_cbs', weakref.WeakSet())
        for w in _cb_find(root):
            if cb_skin(w):
                reg.add(w)
        return
    reg = d.pop('_aero_cbs', None)
    if reg:
        cmap = _theme_map()
        for w in list(reg):
            cb_unskin(w, cmap)


def ttk_apply(root, st, on):
    """ttk-Stile und Häkchen im Aero-Design (gelten im ganzen Programm, auch in den Generator-Fenstern): Regler mit gläserner Rinne
    und gelber Gel-Perle, helle Bildlaufleisten, Auswahllisten mit Glas-Pfeilknopf und hellblauer Auswahl in der Liste,
    Drehfelder mit Glaspfeilen, ttk-Knöpfe und Reiter als Glas, Häkchen und Optionspunkte als Glas/Gel – alles so groß wie in
    clam bzw. Windows (nichts verrutscht). on=False (Hell/Dunkel): alles exakt auf den Stand vor Aero; ein Start in Hell/Dunkel
    ändert nichts. Aufruf: ui._style() beim Start und bei jedem Designwechsel (nach dem Umfärben)."""
    d = root.__dict__
    if not on:
        _ttk_off(root, st)
        _cb_hook(root, False)
        _cb_all(root, False)
        release()
        return
    if not (HAVE_PIL and ImageTk):
        return
    m = d.get('aero_ttk_m')
    if m is None:
        m = d['aero_ttk_m'] = _measure(root, st)
        m['ok'] = _elements(root, st, m)
    _ttk_on(root, st, _ops(m))
    root.option_add('*TCombobox*Listbox.selectBackground', MENU_ACTIVE)      # Aufklappliste: hellblau wie die Menüs
    root.option_add('*TCombobox*Listbox.selectForeground', UI['FG'])
    _cb_hook(root, True)
    _cb_all(root, True)


# ================================================================== Zahl abfragen (Ersatz für simpledialog.askfloat/askinteger)
def _T(s):
    try:
        from . import i18n
        return i18n.T(s)
    except Exception:  # noqa
        return s


def _num_text(v):
    """Zahl für Feld und Meldungen: ganze Werte ohne Nachkommastellen, sonst genau (repr), mit Punkt."""
    try:
        s = str(int(v)) if isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) < 1e15) else repr(float(v))
    except Exception:  # noqa
        return str(v)
    return s


def parse_number(text, integer=False):
    """Eingabe -> Zahl: Komma oder Punkt als Dezimaltrenner, Leerzeichen erlaubt; integer: ganze Zahl (auch '5,0' -> 5), sonst
    float. ValueError bei ungültiger Eingabe (auch leer, nan, unendlich)."""
    t = str(text).strip().replace(' ', '').replace(' ', '').replace('\xa0', '').replace(',', '.')
    if not t:
        raise ValueError('leer')
    if integer:
        try:
            return int(t)
        except ValueError:
            v = float(t)
            if v != v or v in (float('inf'), float('-inf')) or not v.is_integer():
                raise ValueError(text)
            return int(v)
    v = float(t)
    if v != v or v in (float('inf'), float('-inf')):
        raise ValueError(text)
    return v


def ask_number(parent, title, prompt, integer=False, initialvalue=None, minvalue=None, maxvalue=None):
    """Zahl abfragen – im Aero-Design als modaler Glasdialog statt simpledialog.askfloat/askinteger: Text, Eingabefeld (Wert
    markiert), OK als gelbes Gel, Abbrechen als Glas, Enter = OK, Esc/Schließen = Abbrechen; Komma als Dezimaltrenner; ungültige
    Eingabe oder Wert außerhalb der Grenzen: Meldung wie bei simpledialog, der Dialog bleibt offen. Zentriert über parent,
    transient und modal (grab). Hell/Dunkel (oder ohne PIL): simpledialog wie bisher. -> int bzw. float, oder None."""
    import tkinter as tk
    from tkinter import messagebox, simpledialog
    if not (ACTIVE and HAVE_PIL and ImageTk):
        return (simpledialog.askinteger if integer else simpledialog.askfloat)(
            title, prompt, parent=parent, initialvalue=initialvalue, minvalue=minvalue, maxvalue=maxvalue)
    master = parent.winfo_toplevel() if parent is not None else tk._get_default_root('ask_number')
    ui = sys.modules.get((__package__ or 'hc') + '.ui')
    font = getattr(ui, 'FONT', None) or ('Segoe UI', 9)
    P2, FG = UI['PANEL2'], UI['FG']
    win = tk.Toplevel(master)
    win.withdraw()
    win._aero_ask = True
    win.title(title)
    win.resizable(False, False)
    win.configure(bg=P2)
    if master.winfo_viewable():
        win.transient(master)
    try:
        s = max(1.0, float(win.tk.call('tk', 'scaling')) / 1.3333)
    except Exception:  # noqa
        s = 1.0
    body = tk.Frame(win, bg=P2, padx=int(16 * s), pady=int(12 * s))
    body.pack(fill='both', expand=True)
    tk.Label(body, text=prompt, bg=P2, fg=FG, font=font, justify='left', anchor='w', wraplength=int(360 * s)).pack(fill='x')
    var = tk.StringVar(win, value='' if initialvalue is None else _num_text(initialvalue))
    ent = tk.Entry(body, textvariable=var, font=font, width=30, bg='#ffffff', fg=FG, relief='flat', bd=0, highlightthickness=1,
                   highlightbackground=EDGE, highlightcolor=HOT_EDGE, insertbackground=FG, selectbackground=MENU_ACTIVE,
                   selectforeground=FG)
    ent.pack(fill='x', pady=(int(8 * s), 0), ipady=int(3 * s), ipadx=int(3 * s))
    tk.Frame(win, height=1, bg=EDGE).pack(fill='x')
    # Fußleiste: Glanzverlauf der zweiten Leiste, rechts OK (gelbes Gel) und Abbrechen (Glas)
    import tkinter.font as tkfont
    fo = tkfont.Font(root=win, font=font)
    txt = (_T('OK'), _T('Abbrechen'))
    bh = int(fo.metrics('linespace')) + int(12 * s)
    pad, gap = int(9 * s), int(10 * s)
    bw = max(int(bh * 3.0), max(fo.measure(t) for t in txt) + int(32 * s))
    hf = bh + 2 * pad
    rows = bar_rows('bar2', hf)
    back = rows[pad:pad + bh]
    mid = to_hex(back[bh // 2])
    foot = tk.Frame(win, height=hf, width=2 * bw + 3 * gap, bg=to_hex(rows[hf // 2]), bd=0, highlightthickness=0)
    foot.pack(fill='x')
    foot.pack_propagate(False)
    keep = [ImageTk.PhotoImage(rows_img(int(1600 * s), rows), master=win)]
    tk.Label(foot, image=keep[0], bd=0, highlightthickness=0, padx=0, pady=0, anchor='nw').place(x=0, y=0, relwidth=1, relheight=1)
    imgs = {st_: ImageTk.PhotoImage(button_img(bw, bh, st_, back), master=win) for st_ in ('honey', 'honey_hot', 'normal', 'hover')}
    keep.append(imgs)
    win._aero_keep = keep
    res = [None]

    def close():
        try:
            win.grab_release()
        except tk.TclError:
            pass
        try:
            if parent is not None:
                parent.focus_set()
        except tk.TclError:
            pass
        win.destroy()

    def warn(title_, msg):
        messagebox.showwarning(_T(title_), msg + '\n' + _T('Bitte noch einmal versuchen.'), parent=win)
        try:
            ent.focus_set()
            ent.select_range(0, 'end')
        except tk.TclError:
            pass

    def ok(event=None):
        try:
            v = parse_number(var.get(), integer)
        except (ValueError, OverflowError):
            warn('Ungültiger Wert', _T('Keine ganze Zahl.') if integer else _T('Keine gültige Zahl.'))
            return 'break'
        if minvalue is not None and v < minvalue:
            warn('Zu klein', _T('Der kleinste erlaubte Wert ist %s.') % _num_text(minvalue))
            return 'break'
        if maxvalue is not None and v > maxvalue:
            warn('Zu groß', _T('Der größte erlaubte Wert ist %s.') % _num_text(maxvalue))
            return 'break'
        res[0] = v
        close()
        return 'break'

    def cancel(event=None):
        res[0] = None
        close()
        return 'break'

    def button(text, style, cmd):
        b = tk.Button(foot, text=text, font=font, fg=FG, activeforeground=FG, image=imgs[style], compound='center', bd=0,
                      highlightthickness=0, padx=0, pady=0, relief='flat', cursor='hand2', command=cmd, bg=mid,
                      activebackground=mid, width=bw, height=bh)
        dw, dh = int(b.winfo_reqwidth()) - bw, int(b.winfo_reqheight()) - bh     # Tk rechnet bei Knöpfen mit Bild etwas dazu
        if dw or dh:
            b.configure(width=bw - dw, height=bh - dh)
        hot = HOT.get(style, style)
        b.bind('<Enter>', lambda e: b.configure(image=imgs[hot]), add='+')
        b.bind('<Leave>', lambda e: b.configure(image=imgs[style]), add='+')
        return b
    b_cancel = button(txt[1], 'normal', cancel)
    b_cancel.pack(side='right', padx=(0, gap), pady=pad)
    b_ok = button(txt[0], 'honey', ok)
    b_ok.pack(side='right', padx=(0, gap), pady=pad)
    win._aero_entry, win._aero_ok, win._aero_cancel = ent, b_ok, b_cancel
    for seq in ('<Return>', '<KP_Enter>'):
        win.bind(seq, ok)
    win.bind('<Escape>', cancel)
    win.protocol('WM_DELETE_WINDOW', cancel)
    # zentriert über dem Fenster (wie simpledialog), im sichtbaren Bereich
    win.update_idletasks()
    w_, h_ = int(win.winfo_reqwidth()), int(win.winfo_reqheight())
    if master.winfo_ismapped():
        # wm geometry setzt die Lage des Fensterrahmens (mit Titelleiste): Versatz zur Innenfläche wie beim Hauptfenster abziehen,
        # damit die Innenflächen mittig übereinander liegen
        dx, dy = master.winfo_rootx() - master.winfo_x(), master.winfo_rooty() - master.winfo_y()
        dx, dy = (dx, dy) if 0 <= dx <= 60 and 0 <= dy <= 160 else (0, 0)
        x = master.winfo_rootx() + (master.winfo_width() - w_) // 2 - dx
        y = master.winfo_rooty() + (master.winfo_height() - h_) // 2 - dy
        vx, vy = win.winfo_vrootx(), win.winfo_vrooty()
        x = max(vx, min(x, vx + win.winfo_vrootwidth() - w_))
        y = max(vy, min(y, vy + win.winfo_vrootheight() - h_))
    else:
        x, y = (win.winfo_screenwidth() - w_) // 2, (win.winfo_screenheight() - h_) // 2
    win.geometry('+%d+%d' % (x, y))
    win.deiconify()
    ent.focus_set()
    ent.select_range(0, 'end')
    ent.icursor('end')
    try:
        win.wait_visibility()
        win.grab_set()
    except tk.TclError:
        pass
    try:
        win.wait_window()
    except tk.TclError:
        pass
    return res[0]


def bind_bg(frame, sequence, func):
    """Bindung, die auch auf dem Verlaufsbild der Leiste gilt (Klick auf einen Abschnittskopf)."""
    info = frame.__dict__.setdefault('_aero_info', {})
    info.setdefault('binds', []).append((sequence, func))
    lbl = info.get('bgl')
    if lbl is not None and _alive(lbl):
        lbl.bind(sequence, func)
