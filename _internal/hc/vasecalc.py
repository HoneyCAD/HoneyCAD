# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Vasen-Generator (ohne Tk), seit 0.96.0.

Eine Vase ist hier eine Flaeche um die Hochachse: Radius = Grundform(Hoehe) x Querschnitt(Winkel) + Verzierung(Winkel, Hoehe).
  * Grundform: weiche Kurve durch vier Durchmesser (Fuss, Bauch, Hals, Oeffnung) - formtreu, schwingt nicht ueber.
  * Querschnitt: rund, Vieleck, Bluete (gewellt), oval; auf Wunsch ueber die Hoehe verdreht.
  * Verzierung der Aussenwand (in mm, nach aussen positiv):
      - Muster: die Musterfunktionen des Reliefs (hc.surface.value) - Rillen, Ringe, Raendel, Waben, Noppen, Schuppen ...
      - Bild: Graustufenbild als Hoehe (hell = hoch), mit Bearbeitung und vier Arten, die Naht zu schliessen
        (ausblenden, ueberblenden, spiegeln, kacheln).
      - Ornamente: einzelne Zeichen (Stern, Blume, Herz ...) an frei gewaehlter Stelle, auch als Kranz.
    "Erhaben" steht nach aussen vor; "vertieft" liegt in der Wand (das Hoechste buendig mit der Oberflaeche).
  * Druckbar halten: nach oben darf die Wand je Schicht nur begrenzt nach aussen wachsen (Ueberhang) - das Relief wird
    dafuer von unten her angeschraegt.
  * Wand: hohl mit gleichmaessiger Wandstaerke (innen glatt) und Boden, oder massiv fuer den Vasenmodus des Slicers.
Das Netz entsteht direkt aus dem Raster (Winkel x Hoehe) - ohne Schnittmengen, darum schnell und immer geschlossen.
"""
import base64
import hashlib
import io
import math

import manifold3d as mf
import numpy as np

from . import surface as sf
from . import worldpat as wp
from .gearcalc import MechError, _num
from .i18n import T

PI = math.pi
# Raster der Aussenwand je Feinheit: (Spalten um den Umfang, Zeilen ueber die Hoehe); Innenwand: gleiche Spalten, wenige Zeilen
QUALITY = {0: (144, 96), 1: (256, 176), 2: (576, 384), 3: (960, 640)}
INNER_ROWS = {0: 24, 1: 36, 2: 48, 3: 64}
RIM_ROWS = 5
IMG_MAX = 1024                # so gross (laengere Seite) wird ein Bild hoechstens gespeichert
IMG_WORK = 640                # und so gross gerechnet
PLA = 1.24                    # g je cm3
FRONT = -PI / 2.0             # Winkel 0 der Einstellungen = vorn (Richtung -y, dorthin schaut man in der Vorschau)

# Grundformen: Hoehe, Durchmesser Fuss, Bauch, Hoehe des Bauchs (%), Durchmesser Hals, Hoehe des Halses (%), Durchmesser Oeffnung
SHAPES = {
    'classic': ('Klassisch', (150.0, 55.0, 95.0, 38.0, 42.0, 80.0, 62.0)),
    'bottle': ('Flasche', (180.0, 60.0, 86.0, 30.0, 28.0, 68.0, 32.0)),
    'amphora': ('Amphore', (180.0, 40.0, 100.0, 58.0, 38.0, 86.0, 52.0)),
    'ball': ('Kugel', (120.0, 60.0, 115.0, 47.0, 56.0, 90.0, 62.0)),
    'tulip': ('Tulpe', (150.0, 45.0, 82.0, 28.0, 62.0, 62.0, 98.0)),
    'trumpet': ('Trompete', (170.0, 58.0, 42.0, 30.0, 50.0, 70.0, 110.0)),
    'cylinder': ('Zylinder', (150.0, 70.0, 70.0, 35.0, 70.0, 70.0, 70.0)),
    'cone': ('Kegel', (150.0, 50.0, 67.0, 34.0, 83.0, 66.0, 100.0)),
    'hourglass': ('Sanduhr', (160.0, 85.0, 45.0, 45.0, 66.0, 76.0, 90.0)),
    'drop': ('Tropfen', (160.0, 50.0, 105.0, 30.0, 45.0, 76.0, 30.0)),
    'urn': ('Urne', (140.0, 50.0, 120.0, 60.0, 85.0, 88.0, 100.0)),
    'bowl': ('Schale', (80.0, 60.0, 130.0, 60.0, 150.0, 85.0, 160.0)),
}
SHAPE_ORDER = ['classic', 'bottle', 'amphora', 'ball', 'tulip', 'trumpet', 'cylinder', 'cone', 'hourglass', 'drop', 'urn', 'bowl']
SHAPE_KEYS = ('height', 'd_foot', 'd_belly', 'belly_h', 'd_neck', 'neck_h', 'd_mouth')
# groesster Durchmesser der gebauten Grundform (Rundung 50 %: der Bauch wird etwas weiter als eingestellt) - fuer die Kacheln
SHAPE_DMAX = {'classic': 95.4, 'bottle': 86.3, 'amphora': 106.7, 'ball': 115.9, 'tulip': 97.1, 'trumpet': 108.8, 'cylinder': 70.0,
              'cone': 99.7, 'hourglass': 89.5, 'drop': 105.1, 'urn': 122.6, 'bowl': 159.4}
# Muster der Aussenwand: aus hc.surface (ohne Bild und Risse)
PATTERN_BASE = ['grooves', 'rings', 'knurl', 'honeycomb', 'bumps', 'scales', 'waves', 'squares', 'triangles', 'bricks', 'cells',
                'stones', 'knit', 'rope', 'weave', 'bark', 'wood', 'carbon', 'grain', 'timber']
# Ordner der Musterauswahl (seit 0.98.0): die Grundmuster und die Muster aus aller Welt (hc.worldpat) -> [(Schluessel, Name, Muster)]
PATTERN_FOLDERS = [('base', 'Grundmuster', PATTERN_BASE)] + list(wp.FOLDERS)
PATTERN_ORDER = [k for _f, _n, ks in PATTERN_FOLDERS for k in ks]


def pattern_name(key):
    return wp.name(key) if key in wp.PATTERNS else sf.PATTERNS[key][0]


def pattern_folder(key):
    """Name des Ordners, in dem das Muster liegt"""
    return next((nm for _f, nm, ks in PATTERN_FOLDERS if key in ks), '')


def pattern_value(key, a, b, n=0):
    """Musterwert 0..1 an den Musterkoordinaten (Einheit = eine Wiederholung); n = Wiederholungen rundum"""
    if key in wp.PATTERNS:
        return wp.value(key, a, b, n)
    return sf.value(key, a, b, n)


def pattern_preview(key, w=88, h=58):
    """Vorschaubild eines Musters (PIL)"""
    return wp.preview_image(key, w, h) if key in wp.PATTERNS else sf.preview_image(key, w, h)


def pattern_band(key, d):
    """Fuer ein Band (Maeander, Lotosfries ...): der Bereich in % der Hoehe, in dem es als EIN Streifen am Bauch sitzt
    -> (von, bis) oder None fuer ein Flaechenmuster"""
    if key not in wp.BANDS:
        return None
    n = pattern_count(key, d['d_belly'])
    row = PI * float(d['d_belly']) / n * wp.row_height(key)      # Hoehe einer Reihe in mm
    half = 50.0 * row / float(d['height'])
    if half >= 49.0:
        return None
    mid = max(half, min(100.0 - half, float(d['belly_h'])))
    return float(max(0, math.floor(mid - half))), float(min(100, math.ceil(mid + half)))


def pattern_count(key, d_belly):
    """Vorschlag fuer "Wiederholungen rundum": so viele, dass ein Feld des Musters seine sinnvolle Breite hat (druckbar, gut zu erkennen)"""
    cell = wp.cell_mm(key) if key in wp.PATTERNS else max(6.0, 2.5 * sf.PATTERNS[key][1])
    return int(max(3, min(120, round(PI * float(d_belly) / cell))))
ORNAMENTS = [('star', 'Stern'), ('flower', 'Blume'), ('heart', 'Herz'), ('circle', 'Kreis'), ('ring', 'Ring'), ('sun', 'Sonne'),
             ('diamond', 'Raute'), ('hex', 'Sechseck'), ('drop', 'Tropfen'), ('leaf', 'Blatt'), ('moon', 'Mond'), ('spiral', 'Spirale')]
ORN_MAX = 4
IM_MODES = [('fade', 'Ausblenden'), ('blend', 'Überblenden'), ('mirror', 'Spiegeln'), ('tile', 'Kacheln')]


def shape_dims(key):
    return dict(zip(SHAPE_KEYS, SHAPES[key][1]))


# ---------------------------------------------------------------- Grundform und Querschnitt
def profile(d, z):
    """Radius der Grundform in der Hoehe z und seine Steigung dr/dz. Weiche, formtreue Kurve durch Fuss, Bauch, Hals, Oeffnung."""
    from scipy.interpolate import CubicSpline, PchipInterpolator
    H = float(d['height'])
    zb = H * float(d['belly_h']) / 100.0
    zn = H * min(96.0, max(float(d['neck_h']), float(d['belly_h']) + 8.0)) / 100.0
    zs, rs = [0.0, zb, zn, H], [d['d_foot'] / 2.0, d['d_belly'] / 2.0, d['d_neck'] / 2.0, d['d_mouth'] / 2.0]
    z = np.asarray(z, float)
    # zwei Kurven durch dieselben vier Punkte: "straff" (formtreu, schwingt nie ueber die Punkte hinaus) und "weich" (durchgehend
    # gleichmaessig gekruemmt, baucht dafuer etwas ueber die Punkte hinaus). Die Rundung mischt beide.
    f, g = PchipInterpolator(zs, rs), CubicSpline(zs, rs, bc_type='natural')
    k = float(d.get('curve', 50.0)) / 100.0
    return (1.0 - k) * f(z) + k * g(z), (1.0 - k) * f.derivative()(z) + k * g.derivative()(z)


def section(d, phi):
    """Querschnitt: Faktor des Radius in Richtung phi (groesster Wert 1 - der Durchmesser zaehlt ueber die weiteste Stelle)"""
    k = d['sect']
    if k == 'poly':
        n = int(d['sides'])
        a = np.mod(phi, 2.0 * PI / n) - PI / n
        p = math.cos(PI / n) / np.cos(a)
        s = float(d['soft']) / 100.0
        return (1.0 - s) * p + s
    if k == 'lobe':
        return 1.0 - float(d['lobe_d']) / 100.0 * (1.0 - np.cos(int(d['lobes']) * phi)) / 2.0
    if k == 'oval':
        q = float(d['oval']) / 100.0
        return q / np.sqrt((q * np.cos(phi)) ** 2 + np.sin(phi) ** 2)
    return np.ones_like(phi)


def base_radius(d, TH, Z):
    """Radius der unverzierten Aussenwand am Raster (Winkel TH, Hoehe Z) -> (R0, dR0/dz)"""
    r, dr = profile(d, Z)
    c = section(d, TH - math.radians(float(d['twist'])) * Z / float(d['height']))
    return r * c, dr * c


# ---------------------------------------------------------------- Bild: laden, bearbeiten
_SRC, _EDIT = {}, {}


def image_load(path, alpha=False):
    """Bilddatei -> (Text fuer die Einstellungen (PNG, Graustufen, base64), Breite, Hoehe). Durchsichtiges wird weiss; mit alpha
    (Relief aus Bild) bleibt zusaetzlich gespeichert, wo das Bild durchsichtig war."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(path)
        im.load()
        im = ImageOps.exif_transpose(im)                         # Handyfoto: aufrecht, so wie es ueberall gezeigt wird (seit 0.184.0)
        if im.mode[:1] in 'IF':                                  # 16 Bit (Tiefenkarten): auf 0..255 bringen, sonst wird alles weiss
            a = np.asarray(im, dtype=np.float64)
            top = 65535.0 if im.mode[0] == 'I' and a.max() > 255.0 else max(1.0, float(a.max())) if im.mode[0] == 'F' else 255.0
            im = Image.fromarray(np.clip(a / top * 255.0 + 0.5, 0, 255).astype(np.uint8), 'L')
    except Exception as ex:   # noqa
        raise MechError(T('Das Bild ließ sich nicht lesen (%s).') % (str(ex)[:80]))
    clear = None
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA')
        clear = im.getchannel('A')
        bg = Image.new('RGBA', im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        im = bg
    g = im.convert('L')
    if max(g.size) > IMG_MAX:
        g.thumbnail((IMG_MAX, IMG_MAX), Image.LANCZOS)
    if min(g.size) < 4:
        raise MechError(T('Das Bild ist zu klein.'))
    if alpha and clear is not None and clear.getextrema()[0] < 128:
        g = Image.merge('LA', (g, clear.resize(g.size, Image.LANCZOS)))
    buf = io.BytesIO()
    g.save(buf, 'PNG', optimize=True)
    return base64.b64encode(buf.getvalue()).decode('ascii'), g.size[0], g.size[1]


def image_from_array(A):
    """Hoehenfeld (0..1, Zeile 0 = oben) -> Text fuer die Einstellungen (fuer Tests und Vorlagen)"""
    from PIL import Image
    buf = io.BytesIO()
    Image.fromarray(np.clip(np.asarray(A, float) * 255.0 + 0.5, 0, 255).astype(np.uint8), 'L').save(buf, 'PNG')
    return base64.b64encode(buf.getvalue()).decode('ascii')


def image_array(b64):
    """gespeichertes Bild -> Feld (Hoehe, Breite) mit 0 (schwarz) .. 1 (weiss); Zeile 0 ist oben"""
    if not b64:
        return None
    key = hashlib.sha1(b64.encode('ascii')).hexdigest()
    A = _SRC.get(key)
    if A is None:
        from PIL import Image
        try:
            A = np.asarray(Image.open(io.BytesIO(base64.b64decode(b64))).convert('L'), dtype=np.float64) / 255.0
        except Exception:   # noqa
            return None
        if len(_SRC) > 4:
            _SRC.clear()
        _SRC[key] = A
    return A


def image_alpha(b64):
    """Deckung 0..1 eines mit alpha=True gespeicherten Bildes oder None (nichts durchsichtig)"""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(base64.b64decode(b64)))
        return np.asarray(im.getchannel('A'), dtype=np.float64) / 255.0 if im.mode == 'LA' else None
    except Exception:   # noqa
        return None


EDIT_KEYS = ('im_rot', 'im_flip', 'im_crop_l', 'im_crop_r', 'im_crop_t', 'im_crop_b', 'im_auto', 'im_bright', 'im_contrast', 'im_gamma',
             'im_invert', 'im_levels', 'im_blur')


def image_edit(d):
    """Das Bild mit allen Bearbeitungen (drehen, spiegeln, zuschneiden, Helligkeit, Kontrast, Gamma, umkehren, Stufen, glaetten)
    -> Feld 0..1 (Zeile 0 = oben) oder None"""
    A = image_array(d.get('img'))
    if A is None:
        return None
    key = (hashlib.sha1(d['img'].encode('ascii')).hexdigest(),) + tuple(d[k] for k in EDIT_KEYS)
    out = _EDIT.get(key)
    if out is not None:
        return out
    A = image_tone(image_geom(A, d), d)
    if len(_EDIT) > 6:
        _EDIT.clear()
    _EDIT[key] = A
    return A


def image_geom(A, d, work=IMG_WORK):
    """drehen, spiegeln, zuschneiden, auf hoechstens work Punkte verkleinern"""
    A = np.rot90(A, int(d['im_rot']) // 90 % 4)
    if d['im_flip']:
        A = A[:, ::-1]
    h, w = A.shape
    x0, x1 = int(round(w * d['im_crop_l'] / 100.0)), w - int(round(w * d['im_crop_r'] / 100.0))
    y0, y1 = int(round(h * d['im_crop_t'] / 100.0)), h - int(round(h * d['im_crop_b'] / 100.0))
    if x1 - x0 >= 4 and y1 - y0 >= 4:
        A = A[y0:y1, x0:x1]
    h, w = A.shape
    if max(h, w) > work:
        from PIL import Image
        k = work / float(max(h, w))
        im = Image.fromarray((A * 255.0 + 0.5).astype(np.uint8), 'L').resize((max(4, int(w * k)), max(4, int(h * k))), Image.LANCZOS)
        A = np.asarray(im, dtype=np.float64) / 255.0
    return np.array(A, dtype=np.float64)


def image_tone(A, d, sel=None):
    """Kontrast, Helligkeit, Gamma, umkehren, Stufen, glaetten -> 0..1. sel = nur diese Stellen bestimmen, was hell und dunkel ist"""
    if d['im_auto']:
        lo, hi = np.percentile(A if sel is None else A[sel], (1.0, 99.0))
        if hi - lo > 0.02:
            A = (A - lo) / (hi - lo)
    A = (A - 0.5) * 2.0 ** (float(d['im_contrast']) / 50.0) + 0.5 + float(d['im_bright']) / 200.0
    A = np.clip(A, 0.0, 1.0) ** (1.0 / float(d['im_gamma']))
    if d['im_invert']:
        A = 1.0 - A
    lv = int(d['im_levels'])
    if lv >= 2:
        A = np.round(A * (lv - 1)) / (lv - 1)
    if d['im_blur'] > 0.01:
        from scipy.ndimage import gaussian_filter
        A = gaussian_filter(A, float(d['im_blur']) * A.shape[1] / 256.0, mode='nearest')
    return np.clip(A, 0.0, 1.0)


def _sample(A, x, y, wrap_x=False, wrap_y=False):
    """Bild A an den Stellen x, y (0..1, y = 0 oben) weich abgetastet"""
    h, w = A.shape
    px, py = x * w - 0.5, y * h - 0.5
    x0, y0 = np.floor(px).astype(np.int64), np.floor(py).astype(np.int64)
    fx, fy = px - x0, py - y0

    def ix(i):
        return np.mod(i, w) if wrap_x else np.clip(i, 0, w - 1)

    def iy(i):
        return np.mod(i, h) if wrap_y else np.clip(i, 0, h - 1)
    a, b = A[iy(y0), ix(x0)], A[iy(y0), ix(x0 + 1)]
    c, e = A[iy(y0 + 1), ix(x0)], A[iy(y0 + 1), ix(x0 + 1)]
    return (a * (1.0 - fx) + b * fx) * (1.0 - fy) + (c * (1.0 - fx) + e * fx) * fy


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def image_cells(d, A, circ, zone_h):
    """Aufteilung des Bildes auf die Wand -> (Felder um den Umfang, Reihen, Art). Spiegeln braucht rundum eine gerade Zahl."""
    mode = d['im_mode']
    n = max(1, int(d['im_n']))
    if mode == 'mirror' and n % 2:
        n += 1
    if mode == 'fade':
        return n, 1, mode
    rows = int(d['im_rows'])
    if rows < 1:                                                 # von selbst: so viele Reihen, dass das Bild nicht verzerrt wird
        ih, iw = A.shape
        if mode == 'blend':
            beta = min(0.45, float(d['im_fade']) / 100.0)
            iw, ih = iw * (1.0 - beta), ih * (1.0 - beta)
        rows = max(1, int(round(zone_h / max(1e-6, circ / n * ih / iw))))
    return n, min(rows, 200), mode


def image_field(d, A, U, V, cell_w, cell_h, cells):
    """Bildwert und Deckung an den Feld-Koordinaten U (um den Umfang, in Feldern) und V (nach oben, in Reihen).
    -> (P 0..1, M 0..1): M = 0, wo kein Bild liegt (nur beim Ausblenden kleiner als 1)."""
    n, rows, mode = cells
    fade = min(0.5, float(d['im_fade']) / 100.0)
    fu, fv = U - np.floor(U), V - np.floor(V)
    if mode == 'fade':
        ih, iw = A.shape
        wd = max(0.05, float(d['im_cover']) / 100.0) * cell_w
        hd = cell_h
        if d['im_fit']:                                          # Seitenverhaeltnis halten: mittig einpassen
            hd = wd * ih / iw
            if hd > cell_h:
                hd, wd = cell_h, cell_h * iw / ih
        x = (fu - 0.5) * cell_w / wd + 0.5
        y = (V - 0.5) * cell_h / hd + 0.5
        inside = (x >= 0.0) & (x <= 1.0) & (y >= 0.0) & (y <= 1.0)
        M = np.where(inside, 1.0, 0.0)
        if fade > 1e-6:
            M = M * _smooth(np.minimum(x, 1.0 - x) / fade) * _smooth(np.minimum(y, 1.0 - y) / fade)
        P = _sample(A, np.clip(x, 0.0, 1.0), 1.0 - np.clip(y, 0.0, 1.0))
        return P, M
    if mode == 'mirror':
        x = np.where(np.mod(np.floor(U), 2) == 0, fu, 1.0 - fu)
        y = np.where(np.mod(np.floor(V), 2) == 0, fv, 1.0 - fv)
        return _sample(A, x, 1.0 - y), np.ones_like(x)
    if mode == 'blend':                                          # das Feld ist eine Periode von 1 - beta; ihr Anfang blendet aus dem Ende ein
        beta = min(0.45, max(0.02, fade))
        p = 1.0 - beta
        x, y = fu * p, fv * p
        P = _sample(A, x, 1.0 - y)
        tx = _smooth(x / beta)
        P = np.where(x < beta, tx * P + (1.0 - tx) * _sample(A, x + p, 1.0 - y), P)
        if rows > 1:                                             # auch die Reihen ineinander ueberblenden
            ty = _smooth(y / beta)
            Q = _sample(A, x, 1.0 - (y + p))
            Q = np.where(x < beta, tx * Q + (1.0 - tx) * _sample(A, x + p, 1.0 - (y + p)), Q)
            P = np.where(y < beta, ty * P + (1.0 - ty) * Q, P)
        return P, np.ones_like(x)
    return _sample(A, fu, 1.0 - fv, wrap_x=True, wrap_y=rows > 1), np.ones_like(fu)


# ---------------------------------------------------------------- Ornamente
def _star_r(phi, n, r_in):
    a = np.abs(np.mod(phi + PI / n, 2.0 * PI / n) - PI / n)
    return r_in * math.sin(PI / n) / (np.sin(a) + r_in * np.sin(PI / n - a))


def ornament_sdf(kind, x, y):
    """Abstand zum Rand des Zeichens in Einheiten seines halben Durchmessers (innen negativ; fuer die Flanke genau genug)"""
    rho = np.hypot(x, y)
    phi = np.arctan2(y, x)
    if kind == 'circle':
        return rho - 1.0
    if kind == 'ring':
        return np.abs(rho - 0.78) - 0.22
    if kind == 'hex':
        return np.maximum(np.abs(x) * 0.8660254 + np.abs(y) * 0.5, np.abs(y)) - 0.8660254
    if kind == 'diamond':
        return (np.abs(x) / 0.62 + np.abs(y) - 1.0) * 0.527
    if kind == 'star':
        return (rho - _star_r(phi - PI / 2.0, 5, 0.42)) * 0.72
    if kind == 'flower':
        return (rho - (0.5 + 0.5 * np.abs(np.cos(3.0 * (phi - PI / 2.0))) ** 0.7)) * 0.8
    if kind == 'sun':
        return np.minimum(rho - 0.52, (rho - (0.52 + 0.48 * np.clip(np.cos(12.0 * phi), 0.0, 1.0) ** 2)) * 0.45)
    if kind == 'heart':
        def f(u, v):
            v = v * 1.15 + 0.12
            u = u * 1.2
            return (u * u + v * v - 0.62) ** 3 - u * u * v ** 3 * 1.0
        e = 1e-3
        f0 = f(x, y)
        g = np.hypot((f(x + e, y) - f(x - e, y)) / (2 * e), (f(x, y + e) - f(x, y - e)) / (2 * e))
        return np.clip(f0 / np.maximum(g, 1e-6), -1.0, 1.0)
    if kind == 'drop':
        yc = y + 0.28
        return np.hypot(x, yc) - 0.66 * (1.0 + 0.72 * ((1.0 + np.sin(np.arctan2(yc, x))) / 2.0) ** 4)
    if kind == 'leaf':
        return np.maximum(np.hypot(x - 0.75, y), np.hypot(x + 0.75, y)) - 1.25
    if kind == 'moon':
        return np.maximum(rho - 1.0, 0.86 - np.hypot(x - 0.42, y))
    if kind == 'spiral':
        t = rho / 0.34 - phi / (2.0 * PI)
        return np.maximum((np.abs(t - np.floor(t) - 0.5) - 0.24) * 0.34, rho - 1.0)
    return rho - 1.0


def ornaments_of(d):
    return [dict(kind=d['o%d_kind' % i], ang=float(d['o%d_ang' % i]), h=float(d['o%d_h' % i]), size=float(d['o%d_size' % i]),
                 rot=float(d['o%d_rot' % i]), depth=float(d['o%d_depth' % i]), n=int(d['o%d_n' % i]))
            for i in range(1, int(d['orn']) + 1)]


def ornament_value(o, d, TH, Z):
    """Deckung 0..1 eines Ornaments am Raster (1 = volle Hoehe, an den Raendern eine Flanke von 45 Grad)"""
    H = float(d['height'])
    z0 = H * o['h'] / 100.0
    n = max(1, o['n'])
    a0 = math.radians(o['ang']) + FRONT
    r_loc = float(base_radius(d, np.array([a0]), np.array([z0]))[0][0])
    per = 2.0 * PI / n
    dth = np.mod(TH - a0 + per / 2.0, per) - per / 2.0
    s, y = r_loc * dth, Z - z0
    c, sn = math.cos(math.radians(o['rot'])), math.sin(math.radians(o['rot']))
    half = o['size'] / 2.0
    xl, yl = (c * s + sn * y) / half, (-sn * s + c * y) / half
    bevel = max(abs(o['depth']), 0.5)
    return np.clip(-ornament_sdf(o['kind'], xl, yl) * half / bevel, 0.0, 1.0)


# ---------------------------------------------------------------- Verzierung
def decor(d, TH, Z, R0, dR0, info=None):
    """Verschiebung der Aussenwand in mm (nach aussen positiv) am Raster -> (D, Hinweise). info (dict): bekommt unter "pattern"
    die Aufteilung des Musters (Anzahl rundum, Reihen, Feldbreite, Feldhoehe in mm; Reihen 0 = Grundmuster ohne feste Reihen)."""
    H = float(d['height'])
    notes = []
    D = np.zeros_like(R0)
    kind = d['deco']
    depth = float(d['depth'])
    zlo, zhi = H * float(d['zone_lo']) / 100.0, H * float(d['zone_hi']) / 100.0
    if zhi - zlo < 2.0:
        kind = 'none'
    if kind != 'none' and depth > 0.0:
        mid = (Z[:, 0] >= zlo) & (Z[:, 0] <= zhi)
        r_ref = float(np.mean(R0[mid])) if mid.any() else float(np.mean(R0))
        circ = 2.0 * PI * r_ref
        P = M = None
        if kind == 'pattern':
            n = max(1, int(d['p_count']))
            cell = circ / n
            a = TH / (2.0 * PI) * n + float(d['p_twist']) / 360.0 * n * (Z - zlo) / (zhi - zlo)
            key = d['pattern']
            if key in wp.PATTERNS:
                # Muster aus aller Welt: nur GANZE Reihen. Die Reihenhoehe passt sich dem Bereich an (sonst schaute am Rand ein
                # angeschnittenes Stueck der naechsten Reihe heraus).
                hb = wp.row_height(key)
                rows = max(1, int(round((zhi - zlo) / (cell * float(d['p_stretch']) * hb))))
                P = wp.value(key, a, (Z - zlo) / (zhi - zlo) * rows * hb, n, rows=rows)
                rh = (zhi - zlo) / rows
                squeeze = rh / (cell * hb)                       # 1 = unverzerrt
                if info is not None:
                    info['pattern'] = (n, rows, cell, rh)
                if squeeze < 0.6 or squeeze > 1.7:
                    want = int(max(1, min(120, round(circ * hb * rows / (zhi - zlo)))))
                    notes.append(T('Das Muster ist in der Höhe verzerrt - %d Wiederholungen rundum passen zum Bereich.') % want)
            else:
                P = sf.value(key, a, (Z - zlo) / (cell * float(d['p_stretch'])), n)
                if info is not None:
                    info['pattern'] = (n, 0, cell, cell * float(d['p_stretch']))
            M = np.ones_like(P)
            if cell < 1.6:
                notes.append(T('Das Muster ist feiner als 1,6 mm - so feine Rippen verlaufen beim Drucken. Weniger Wiederholungen wählen.'))
        elif kind == 'image':
            A = image_edit(d)
            if A is None:
                notes.append(T('Noch kein Bild gewählt - „Bild wählen …“.'))
            else:
                cells = image_cells(d, A, circ, zhi - zlo)
                n, rows, _m = cells
                U = (TH - FRONT - math.radians(float(d['im_turn']))) / (2.0 * PI) * n + 0.5   # Bildmitte vorn, um "im_turn" gedreht
                P, M = image_field(d, A, U, (Z - zlo) / (zhi - zlo) * rows, circ / n, (zhi - zlo) / rows, cells)
        if P is not None:
            if d['invert'] and kind == 'pattern':                # (ein Bild kehrt seine Bearbeitung um: im_invert)
                P = 1.0 - P
            fz = max(0.0, float(d['zone_fade']))
            win = np.where((Z >= zlo) & (Z <= zhi), 1.0, 0.0)
            if fz > 1e-6:
                win = win * _smooth((Z - zlo) / fz) * _smooth((zhi - Z) / fz)
            M = M * win
            D = depth * P * M if d['relief'] == 'out' else -depth * (1.0 - P) * M
    for o in ornaments_of(d):                                    # Ornamente ersetzen an ihrer Stelle das Muster
        if abs(o['depth']) < 1e-6:
            continue
        v = ornament_value(o, d, TH, Z)
        D = D * (1.0 - v) + o['depth'] * v
    if d['safe']:                                                # von unten nach oben: nach aussen wachsen nur bis zum erlaubten Ueberhang
        lim = math.tan(math.radians(float(d['safe_deg'])))
        dz = np.diff(Z[:, 0])
        for i in range(1, D.shape[0]):
            g = dz[i - 1] * np.maximum(lim - np.maximum(dR0[i], 0.0), 0.0)
            D[i] = np.minimum(D[i], D[i - 1] + g)
    return D, notes


# ---------------------------------------------------------------- Raster und Netz
def layout(d):
    """Alles, was die Vase ausmacht, am Raster -> dict (th, z, R0, D, Ro, zi, Ri, e, hollow, notes ...)"""
    nth, nz = QUALITY[d['fine']]
    H = float(d['height'])
    hollow = d['wall_mode'] == 'hollow'
    wall, bt = float(d['wall']), float(d['bottom'])
    th = np.arange(nth) * (2.0 * PI / nth)
    e = wall / 2.0 if (hollow and d['rim'] == 'round') else 0.0  # Halbmesser der gerundeten Lippe
    if hollow and bt > H - e - 2.0:
        raise MechError(T('Der Boden ist dicker, als die Vase hoch ist.'))
    z = np.linspace(0.0, H - e, nz)
    TH, Z = np.meshgrid(th, z)
    R0, dR0 = base_radius(d, TH, Z)
    if float(np.min(R0)) < 2.0:
        raise MechError(T('Die Vase ist an einer Stelle zu eng (unter 4 mm Durchmesser).'))
    info = {}
    D, notes = decor(d, TH, Z, R0, dR0, info)
    Ro = R0 + D
    if float(np.min(Ro)) < 1.5:
        raise MechError(T('Die Verzierung ist für diese enge Stelle zu tief.'))
    out = dict(th=th, z=z, R0=R0, D=D, Ro=Ro, e=e, hollow=hollow, notes=notes, H=H, wall=wall, bottom=bt, pat=info.get('pattern'))
    if hollow:
        # innen ist die Wand glatt - wenige Zeilen genuegen; nur ein verdrehter Querschnitt braucht innen dieselbe Feinheit wie aussen
        zi = np.linspace(H - e, bt, nz if (d['sect'] != 'round' and abs(float(d['twist'])) > 1.0) else INNER_ROWS[d['fine']])
        THi, Zi = np.meshgrid(th, zi)
        Ri0, dRi0 = base_radius(d, THi, Zi)
        inward = max(0.0, -float(np.min(D)))                     # so tief reicht die Verzierung in die Wand
        Ri = Ri0 - wall * np.sqrt(1.0 + dRi0 * dRi0) - inward    # gleichmaessige Wandstaerke, senkrecht zur Wand gemessen
        if float(np.min(Ri)) < 1.5:
            raise MechError(T('Innen bleibt kein Platz: Wand dünner wählen oder den Hals weiter machen.'))
        out.update(zi=zi, Ri=Ri, inward=inward)
    return out


def _grid_xyz(th, z, R):
    c, s = np.cos(th)[None, :], np.sin(th)[None, :]
    return np.stack([R * c, R * s, np.broadcast_to(np.asarray(z)[:, None], R.shape)], axis=2)


def mesh_of(L):
    """Geschlossenes Netz aus den Ringen: Aussenwand von unten nach oben, Lippe, Innenwand von oben nach unten, Boeden.
    -> (Ecken (n, 3), Dreiecke (m, 3))"""
    th = L['th']
    nth = len(th)
    rings = [_grid_xyz(th, L['z'], L['Ro'])]
    if L['hollow']:
        top_o, top_i = L['Ro'][-1], L['Ri'][0]
        zt = L['z'][-1]
        if L['e'] > 0.0:                                         # gerundete Lippe: Halbkreis von der Aussen- zur Innenkante
            t = (np.arange(1, RIM_ROWS + 1) / (RIM_ROWS + 1.0) * PI)[:, None]
            rc, hw_ = (top_o + top_i)[None, :] / 2.0, (top_o - top_i)[None, :] / 2.0
            rings.append(_grid_xyz(th, zt + L['e'] * np.sin(t)[:, 0], rc + hw_ * np.cos(t)))
        rings.append(_grid_xyz(th, L['zi'], L['Ri']))
    V = np.concatenate([r.reshape(-1, 3) for r in rings])
    nr = len(V) // nth
    j = np.arange(nth)
    j1 = (j + 1) % nth
    k = np.arange(nr - 1)[:, None] * nth
    a, b, c, e = (k + j[None, :]).ravel(), (k + j1[None, :]).ravel(), (k + nth + j1[None, :]).ravel(), (k + nth + j[None, :]).ravel()
    F = [np.stack([a, b, c], axis=1), np.stack([a, c, e], axis=1)]
    c0 = len(V)
    last = (nr - 1) * nth
    if L['hollow']:
        centers = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, L['bottom']]])
    else:
        centers = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, L['H']]])
    V = np.vstack([V, centers])
    F.append(np.stack([np.full(nth, c0), j1, j], axis=1))                      # Standflaeche
    F.append(np.stack([np.full(nth, c0 + 1), last + j, last + j1], axis=1))    # Innenboden bzw. Deckel (massiv)
    return V, np.concatenate(F)


def _row_area(th, R):
    """Flaeche des Querschnitts je Zeile (Radius als Funktion des Winkels)"""
    return 0.5 * np.sum(R * R, axis=1) * (th[1] - th[0])


def vase(d):
    """-> dict(parts, facts, notes) wie die anderen Generatoren"""
    L = layout(d)
    V, F = mesh_of(L)
    M = mf.Manifold(mf.Mesh(vert_properties=V.astype(np.float32), tri_verts=F.astype(np.uint32)))
    if M.status() != mf.Error.NoError or M.is_empty():
        raise MechError(T('Die Vase ließ sich mit diesen Maßen nicht aufbauen.'))
    notes = list(L['notes'])
    tris = V.astype(np.float32).astype(np.float64)[F]            # das Raster ist schon ein sauberes Netz: so kann es direkt abgelegt werden
    drain = float(d['drain'])
    if drain > 0.01 and L['hollow']:
        if drain > float(d['d_foot']) - 2.0 * L['wall'] - 4.0:
            notes.append(T('Das Loch im Boden ist für den Fuß zu groß - weggelassen.'))
        else:
            M = M - mf.Manifold.cylinder(L['bottom'] + 2.0, drain / 2.0, drain / 2.0, 40).translate((0.0, 0.0, -1.0))
            tris = None
    th, z, Ro = L['th'], L['z'], L['Ro']
    dia = 2.0 * float(np.max(Ro))
    slope = np.diff(Ro, axis=0) / np.diff(z)[:, None]
    over = math.degrees(math.atan(max(0.0, float(np.max(slope)))))
    facts = [(T('Größter Durchmesser'), '%s mm' % _num(dia, 1))]
    vol = M.volume() / 1000.0
    if L['hollow']:
        zi, Ri = L['zi'], L['Ri']
        ar = _row_area(th, Ri)
        cap = float(np.sum((ar[:-1] + ar[1:]) / 2.0 * -np.diff(zi))) / 1000.0
        facts.append((T('Öffnung innen'), 'Ø %s mm' % _num(2.0 * float(np.mean(Ri[0])), 1)))
        facts.append((T('Inhalt bis zum Rand'), ('%s l' % _num(cap / 1000.0, 2)) if cap >= 1000.0 else ('%s ml' % _num(cap, 0))))
        facts.append((T('Material (Wand voll gedruckt)'), T('%s cm³, etwa %s g PLA') % (_num(vol, 0), _num(vol * PLA, 0))))
    else:
        facts.append((T('Volumen (massiv)'), ('%s l' % _num(vol / 1000.0, 2)) if vol >= 1000.0 else ('%s cm³' % _num(vol, 0))))
        notes.append(T('Massiv: im Slicer den Vasenmodus (Spiralisieren) einschalten - er druckt nur die Außenhaut in einem Zug.'))
    if L.get('pat'):
        n, rows, cw, ch = L['pat']
        facts.append((T('Muster'), (T('%d-mal rundum, %d Reihe(n), je Feld %s × %s mm') % (n, rows, _num(cw, 1), _num(ch, 1))) if rows
                      else (T('%d-mal rundum, je Feld %s mm breit') % (n, _num(cw, 1)))))
    facts.append((T('Größter Überhang'), '%s°' % _num(over, 0)))
    if over > 50.5:
        notes.append(T('Die Wand neigt sich bis %s° nach außen - über etwa 50° hängt sie beim Drucken durch.') % _num(over, 0))
    if float(d['d_foot']) < 0.28 * dia:
        notes.append(T('Schmaler Fuß: die Vase kippt leicht.'))
    return dict(parts=[dict(mesh=M, color=d['color'], name=T('Vase'), tris=tris)], facts=facts, notes=notes)
