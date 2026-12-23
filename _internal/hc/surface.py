# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Oberflaeche (Relief): ein berechnetes Muster - Rillen, Raendel, Waben, Noppen ... - wird auf die Flaechen eines Koerpers
gelegt (Vorbild: layerling "Oberflaeche"; eigener Code).

Verfahren: das fertige Netz des Objekts (nach Rundung/Verjuengung/Verdrehung) wird verschweisst, gleichmaessig so fein
unterteilt, wie das Muster es braucht (hc.deform.refine, Rust), und jeder Punkt wandert entlang seiner Normale um
    Tiefe x Musterwert x Gewicht.
Das Gewicht haelt scharfe Kanten und nicht gewaehlte Flaechen glatt und blendet das Muster dorthin weich aus - das Netz bleibt
geschlossen. Der Koerper darunter bleibt erhalten: das Muster ist ein Merkmal (params['surf']) und jederzeit aenderbar/entfernbar.

params['surf'] = (('pattern', 'knurl'), ('spacing', 3.0), ('depth', 0.6), ('dir', 'in'), ('proj', 'auto'), ('axis', 'z'),
                  ('faces', 'all'))   (sortierte Paare, hashbar)

Aufbringen (proj): 'cyl' um eine Achse (der Abstand wird so gerundet, dass eine ganze Zahl von Mustern herumgeht - es schliesst
an der Naht), 'all' von drei Seiten und nach der Normale gemischt (fuer eckige Koerper), 'flat' wie ein Stempel entlang der
Achse, 'auto' = um die Achse bei runden Koerpern, sonst rundum."""
import math

import numpy as np

# Muster: Schluessel -> (Name, Abstand mm, Tiefe mm, Richtung, Unterteilung je Abstand)
PATTERNS = {
    'grooves': ('Rillen', 3.0, 0.6, 'in', 8),
    'knurl': ('Rändel', 3.0, 0.6, 'in', 9),
    'honeycomb': ('Waben', 6.0, 0.8, 'in', 12),
    'bumps': ('Noppen', 5.0, 1.0, 'out', 11),
    'cells': ('Zellen', 9.0, 0.8, 'in', 14),
    'bricks': ('Ziegel', 6.0, 0.6, 'in', 12),
    'timber': ('Fachwerk', 12.0, 0.8, 'out', 16),
    'stones': ('Natursteinmauer', 8.0, 0.8, 'out', 14),
    'squares': ('Quadrate', 4.0, 0.6, 'in', 10),
    'triangles': ('Dreiecke', 6.0, 0.6, 'in', 12),
    'knit': ('Strick', 5.0, 1.2, 'out', 12),
    'rope': ('Seil', 6.0, 1.5, 'out', 10),
    'weave': ('Geflecht', 8.0, 1.2, 'out', 12),
    'bark': ('Baumrinde', 5.0, 1.0, 'out', 10),
    'wood': ('Holzmaserung', 2.5, 0.3, 'in', 8),
    'carbon': ('Carbon (Köper)', 2.5, 0.4, 'out', 8),
    'grain': ('Körnung', 1.5, 0.3, 'out', 3),
    'rings': ('Ringe', 3.0, 0.6, 'in', 8),
    'waves': ('Wellen', 6.0, 0.8, 'out', 8),
    'scales': ('Schuppen', 6.0, 0.8, 'out', 12),
    'image': ('Bild (Datei)', 20.0, 1.0, 'out', 40),
    'cracks': ('Risse (Kintsugi)', 14.0, 0.6, 'in', 30),
}
PART_COLORS = {'cracks': '#d4a017'}       # Farbe des Musters als eigenes Teil (Risse: Gold), sonst PART_COLOR
PART_COLOR = '#2f3542'
# Reihenfolge der Musterauswahl: zuerst die Muster, die es auch bei layerling gibt (dort zusaetzlich: Schrift),
# dann die eigenen (Ringe, Wellen, Schuppen)
ORDER = ('grooves', 'knurl', 'honeycomb', 'bumps', 'cells', 'bricks', 'timber', 'stones', 'squares', 'triangles', 'knit', 'rope',
         'weave', 'bark', 'wood', 'carbon', 'grain', 'image', 'cracks', 'rings', 'waves', 'scales')
DIRS = (('in', 'Innen'), ('out', 'Außen'), ('both', 'Beides'))
DETAILS = (('coarse', 'Grob', 1.5), ('medium', 'Mittel', 1.0), ('fine', 'Fein', 0.7))
MAX_LAYERS = 3            # weitere Muster-Ebenen ueber der ersten
IMAGE_KEY = 'image'       # Muster "Bild": Graustufen-Hoehenbild aus einer Datei
PROJS = (('auto', 'Automatisch'), ('cyl', 'Um die Achse'), ('all', 'Rundum'), ('flat', 'Stempel'))
FACES = (('all', 'Alle Flächen'), ('sides', 'Nur Seiten'), ('nobottom', 'Ohne Boden'), ('pick', 'Angeklickte Flächen'))
AXES = ('x', 'y', 'z')
MAX_TRIS = 260000
SHARP_DEG = 32.0
SPACING_MIN, SPACING_MAX = 0.5, 60.0
DEPTH_MIN, DEPTH_MAX = 0.05, 6.0
LAST = {}
_CACHE = {}
_FLAT = [False]


# ---------------------------------------------------------------- Einstellungen
def norm(surf):
    """Einstellungen (dict oder Paare) -> sortierte, hashbare Paare mit gueltigen Werten; None = keine Oberflaeche."""
    if not surf:
        return None
    d = dict(surf)
    pat = d.get('pattern')
    if pat not in PATTERNS:
        return None
    _n, sp, dp, dr, _k = PATTERNS[pat]
    out = {
        'pattern': pat,
        'spacing': min(SPACING_MAX, max(SPACING_MIN, float(d.get('spacing', sp)))),
        'depth': min(DEPTH_MAX, max(DEPTH_MIN, float(d.get('depth', dp)))),
        'dir': d.get('dir') if d.get('dir') in ('in', 'out', 'both') else dr,
        'detail': d.get('detail') if d.get('detail') in ('coarse', 'medium', 'fine') else 'medium',
        'proj': d.get('proj') if d.get('proj') in ('auto', 'cyl', 'all', 'flat') else 'auto',
        'axis': d.get('axis') if d.get('axis') in AXES else 'z',
        'faces': d.get('faces') if d.get('faces') in ('all', 'sides', 'nobottom', 'pick') else 'all',
    }
    # angeklickte Flaechen: ((px, py, pz, nx, ny, nz), ...) - Punkt in Einheitskoordinaten des Objekts, Normale im Objektsystem
    pk = tuple(tuple(round(float(v), 6) for v in it)[:6] for it in (d.get('pick') or ()) if len(it) >= 6)
    if pk:
        out['pick'] = pk
    elif out['faces'] == 'pick':
        out['faces'] = 'all'
    # gezeichneter Bereich: ((x, y, z), ...) Linienzug auf der Oberflaeche (Einheitskoordinaten) + Auge beim Zeichnen
    # (area_eye, Einheitskoordinaten: der Bereich gilt so, wie er beim Zeichnen zu sehen war) bzw. aelter: Flaechenrichtung area_n
    ar = tuple(tuple(round(float(v), 6) for v in it)[:3] for it in (d.get('area') or ()) if len(it) >= 3)
    an, ae = d.get('area_n'), d.get('area_eye')
    if len(ar) >= 3 and ((an and len(an) >= 3) or (ae and len(ae) >= 3)):
        out['area'] = ar
        if ae and len(ae) >= 3:
            out['area_eye'] = tuple(round(float(v), 6) for v in ae)[:3]
        else:
            out['area_n'] = tuple(round(float(v), 6) for v in an)[:3]
        out['area_mode'] = d.get('area_mode') if d.get('area_mode') in ('only', 'exclude') else 'only'
    if pat == IMAGE_KEY:
        img = str(d.get('img') or '')
        if not img:
            return None
        out['img'] = img
    # weitere Ebenen: ((Muster, Abstand, Tiefe, Richtung), ...) - werden auf dieselben Flaechen aufaddiert
    ly = []
    for it in (d.get('layers') or ())[:MAX_LAYERS]:
        if len(it) >= 4 and it[0] in PATTERNS and it[0] != IMAGE_KEY:
            ly.append((it[0], min(SPACING_MAX, max(SPACING_MIN, float(it[1]))), min(DEPTH_MAX, max(DEPTH_MIN, float(it[2]))),
                       it[3] if it[3] in ('in', 'out', 'both') else 'in'))
    if ly:
        out['layers'] = tuple(ly)
    return tuple(sorted(out.items()))


def get(params):
    s = params.get('surf')
    return dict(s) if s else None


def merge(cur, layer=0, **kw):
    """Einstellungen `cur` (dict/Paare/None) mit Aenderungen kw -> neue Einstellungen (sortierte Paare) oder None.
    layer > 0: Muster/Abstand/Tiefe/Richtung gelten fuer diese weitere Ebene (1 = zweite Ebene ...)."""
    cur = dict(cur or {})
    if 'pattern' in kw and kw['pattern'] is None and layer == 0:
        return None
    if layer > 0:
        ly = [list(x) for x in cur.get('layers', ())]
        while len(ly) < layer:
            ly.append(['grooves'] + list(PATTERNS['grooves'][1:4]))
        it = ly[layer - 1]
        if 'pattern' in kw and kw['pattern'] is None:
            del ly[layer - 1]
        else:
            if kw.get('pattern') and kw['pattern'] != it[0]:
                it[0:4] = [kw['pattern']] + list(PATTERNS[kw['pattern']][1:4])
            for i, k in ((1, 'spacing'), (2, 'depth'), (3, 'dir')):
                if kw.get(k) is not None:
                    it[i] = kw[k]
        cur['layers'] = tuple(tuple(x) for x in ly)
        kw = {k: v for k, v in kw.items() if k not in ('pattern', 'spacing', 'depth', 'dir')}
    elif 'pattern' in kw and kw['pattern'] != cur.get('pattern'):
        _n, sp, dp, dr, _k = PATTERNS[kw['pattern']]
        cur.update(spacing=sp, depth=dp, dir=dr)             # neues Muster: dessen Vorgaben (wie layerling)
    cur.update({k: v for k, v in kw.items() if v is not None})
    return norm(cur)


def set_params(o, **kw):
    """Oberflaeche setzen/aendern (pattern=None entfernt sie). Fehlende Werte: bisherige bzw. die Vorgaben des Musters."""
    s = merge(get(o.params), **kw)
    if s is None:
        o.params.pop('surf', None)
    else:
        o.params['surf'] = s
    o.touch()


# ---------------------------------------------------------------- Musterwerte (0 = Oberflaeche, 1 = volle Tiefe/Hoehe)
def _frac(x):
    return x - np.floor(x)


def _round_prof(d, w):
    """weiche Glocke: 1 in der Mitte, 0 ab Abstand w"""
    t = np.clip(np.abs(d) / w, 0.0, 1.0)
    return 0.5 * (1.0 + np.cos(np.pi * t))


def _vee(d, w):
    return 1.0 - np.clip(np.abs(d) / w, 0.0, 1.0)


def _flat(d, w):
    """flacher Boden mit steilen Flanken: 1 bis 0,55 w, dann linear auf 0 bei w"""
    t = np.clip(np.abs(d) / w, 0.0, 1.0)
    return np.clip((1.0 - t) / 0.45, 0.0, 1.0)


def _hex_two(a, b):
    """Dreiecksgitter (Mittelpunkte von Sechsecken, Abstand 1): -> (Abstand zum naechsten, zum zweitnaechsten Mittelpunkt)"""
    rh = math.sqrt(3.0) / 2.0
    j0 = np.floor(b / rh)
    d1 = np.full(a.shape, np.inf)
    d2 = np.full(a.shape, np.inf)
    for dj in (-1, 0, 1, 2):
        j = j0 + dj
        off = 0.5 * np.mod(j, 2)
        i0 = np.round(a - off)
        for di in (-1, 0, 1):
            cx = i0 + di + off
            d = np.hypot(a - cx, b - j * rh)
            nd1 = np.minimum(d1, d)
            d2 = np.minimum(d2, np.maximum(d1, d))
            d1 = nd1
    return d1, d2


def _hash2(i, j, period, salt=0.0):
    if period:
        i = np.mod(i, period)
    n = (i * 374761393.0 + j * 668265263.0 + salt * 1274126177.0) % 2147483647.0
    n = np.sin(n * 12.9898 + 78.233) * 43758.5453
    return n - np.floor(n)


def _voronoi_two(a, b, period):
    """Unregelmaessige Zellen (ein zufaellig verschobener Punkt je Gitterzelle, in a periodisch): -> (naechster, zweitnaechster Abstand)"""
    i0, j0 = np.floor(a), np.floor(b)
    d1 = np.full(a.shape, np.inf)
    d2 = np.full(a.shape, np.inf)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ci, cj = i0 + di, j0 + dj
            px = ci + 0.15 + 0.7 * _hash2(ci, cj, period, 1.0)
            py = cj + 0.15 + 0.7 * _hash2(ci, cj, period, 2.0)
            d = np.hypot(a - px, b - py)
            nd1 = np.minimum(d1, d)
            d2 = np.minimum(d2, np.maximum(d1, d))
            d1 = nd1
    return d1, d2


def preview_image(pattern, w=88, h=58, cells=None):
    """Kleines Vorschaubild des Musters (PIL), als beleuchtetes Relief gerechnet - fuer die Musterauswahl."""
    from PIL import Image
    _n, sp, dp, dr, _k = PATTERNS[pattern]
    cells = cells or {'cracks': 2.6, 'grain': 9.0, 'wood': 7.0, 'carbon': 6.0, 'knurl': 5.0, 'grooves': 6.0, 'rings': 5.0, 'bark': 4.0, 'rope': 6.0}.get(pattern, 3.6)
    ss = 3
    x = (np.arange(w * ss) + 0.5) / (w * ss) * cells
    y = (np.arange(h * ss) + 0.5) / (h * ss) * cells * h / w
    A, B = np.meshgrid(x, y[::-1])
    f = value(pattern, A, B, 0) * (1.0 if dr == 'out' else -1.0)
    k = 0.55 * cells / w * w * ss / cells * 0.16                 # Hoehe relativ zur Zellgroesse
    gy, gx = np.gradient(f * (w * ss / cells) * 0.16)
    nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    lx, ly, lz = -0.55, -0.6, 0.58                               # Licht von links oben
    lit = np.clip((-gx * lx - gy * ly + lz) * nz, 0.0, 1.0)
    shade = 0.35 + 0.75 * lit + 0.06 * f
    rgb = np.clip(np.stack([shade * 226, shade * 220, shade * 210], -1), 0, 255).astype(np.uint8)
    _ = k
    return Image.fromarray(rgb, 'RGB').resize((w, h), Image.LANCZOS)


def _noise(a, b, period):
    """weiches Wertrauschen in [0, 1], in a mit `period` periodisch (schliesst an der Naht)"""
    def h(i, j):
        if period:
            i = np.mod(i, period)
        n = (i * 374761393.0 + j * 668265263.0) % 2147483647.0
        n = np.sin(n * 12.9898 + 78.233) * 43758.5453
        return n - np.floor(n)
    i, j = np.floor(a), np.floor(b)
    fa, fb = a - i, b - j
    fa, fb = fa * fa * (3 - 2 * fa), fb * fb * (3 - 2 * fb)
    return (h(i, j) * (1 - fa) + h(i + 1, j) * fa) * (1 - fb) + (h(i, j + 1) * (1 - fa) + h(i + 1, j + 1) * fa) * fb


_IMG = {}


def _image_value(path, a, b):
    """Graustufenbild als Hoehe (hell = hoch), je Abstand einmal gekachelt, weich abgetastet."""
    im = _IMG.get(path)
    if im is None:
        from PIL import Image
        g = Image.open(path).convert('L')
        if max(g.size) > 512:
            g.thumbnail((512, 512))
        im = np.asarray(g, dtype=np.float64) / 255.0
        if len(_IMG) > 6:
            _IMG.clear()
        _IMG[path] = im
    hh, ww = im.shape
    # eine Kachel liegt mittig um (0, 0) - also mittig auf dem Koerper; so hoch, wie das Bild es verlangt (nicht verzerrt)
    x = _frac(a + 0.5) * ww - 0.5
    y = (1.0 - _frac(b * ww / float(hh) + 0.5)) * hh - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    g = lambda yy, xx: im[np.mod(yy, hh), np.mod(xx, ww)]
    return (g(y0, x0) * (1 - fx) + g(y0, x0 + 1) * fx) * (1 - fy) + (g(y0 + 1, x0) * (1 - fx) + g(y0 + 1, x0 + 1) * fx) * fy


def _cracks(a, b, period):
    """Risse: Kanten unregelmaessiger Zellen, von denen nur ein Teil bleibt (Risse enden, verzweigen sich), zackig verschoben
    und unterschiedlich breit. -> 1 in der Rissmitte, 0 daneben."""
    p3 = period * 3 if period else 0
    a2 = a + 0.16 * (_noise(a * 3.0 + 1.7, b * 3.0, p3) - 0.5) + 0.05 * (_noise(a * 9.0, b * 9.0 + 4.1, p3 * 3) - 0.5)
    b2 = b + 0.16 * (_noise(a * 3.0, b * 3.0 + 8.3, p3) - 0.5) + 0.05 * (_noise(a * 9.0 + 2.9, b * 9.0, p3 * 3) - 0.5)
    i0, j0 = np.floor(a2), np.floor(b2)
    d1 = np.full(a.shape, np.inf)
    d2 = np.full(a.shape, np.inf)
    z = np.zeros(a.shape)
    c1 = [z.copy(), z.copy(), z.copy(), z.copy()]        # naechster Punkt: Zelle i, j und Ort x, y
    c2 = [z.copy(), z.copy(), z.copy(), z.copy()]
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            ci, cj = i0 + di, j0 + dj
            px = ci + 0.15 + 0.7 * _hash2(ci, cj, period, 11.0)
            py = cj + 0.15 + 0.7 * _hash2(ci, cj, period, 12.0)
            d = np.hypot(a2 - px, b2 - py)
            cm = np.mod(ci, period) if period else ci
            cur = (cm, cj, px, py)
            n1 = d < d1
            n2 = (~n1) & (d < d2)
            for k in range(4):
                c2[k] = np.where(n1, c1[k], np.where(n2, cur[k], c2[k]))
                c1[k] = np.where(n1, cur[k], c1[k])
            d2 = np.where(n1, d1, np.where(n2, d, d2))
            d1 = np.where(n1, d, d1)
    sep = np.maximum(np.hypot(c1[2] - c2[2], c1[3] - c2[3]), 1e-9)
    dist = (d2 * d2 - d1 * d1) / (2.0 * sep)             # Abstand zur Kante zwischen den beiden naechsten Zellen
    # die Kante gehoert beiden Zellen: gleicher Zufallswert von beiden Seiten
    h = _hash2(c1[0] + c2[0] + 3.0 * c1[0] * c2[0], c1[1] + c2[1] + 5.0 * c1[1] * c2[1], 0, 21.0)
    keep = h < 0.62
    wdt = 0.035 + 0.05 * _hash2(c1[0] * c2[0] + c1[1] + c2[1], c1[0] + c2[0] + c1[1] * c2[1], 0, 22.0)
    wdt = wdt * (0.75 + 0.5 * _noise(a * 2.0 + 3.3, b * 2.0 + 6.1, period * 2 if period else 0))
    return np.where(keep, np.clip(1.25 * (1.0 - dist / wdt), 0.0, 1.0), 0.0)


def value(pattern, a, b, period=0, img=None):
    """Musterwert in [0, 1] an den Musterkoordinaten (a, b) - Einheit = ein Abstand. period: Anzahl Muster um die Achse
    (0 = nicht periodisch)."""
    if pattern == IMAGE_KEY:
        if not img:
            return 0.5 + 0.5 * np.sin(2 * np.pi * a) * np.sin(2 * np.pi * b)          # (Vorschau ohne Datei)
        return _image_value(img, a, b)
    if pattern == 'cracks':
        return _cracks(a, b, period)
    if pattern == 'grooves':
        return _round_prof(_frac(a) - 0.5, 0.32)
    if pattern == 'rings':
        return _round_prof(_frac(b) - 0.5, 0.32)
    if pattern == 'knurl':
        return np.maximum(_vee(_frac(a + b) - 0.5, 0.36), _vee(_frac(a - b) - 0.5, 0.36))
    if pattern == 'honeycomb':
        d1, d2 = _hex_two(a, b)
        return _round_prof((d2 * d2 - d1 * d1) / 2.0, 0.11)
    if pattern == 'bumps':
        d1, _d2 = _hex_two(a, b)
        return np.sqrt(np.clip(1.0 - (d1 / 0.36) ** 2, 0.0, 1.0))
    if pattern == 'bricks':
        j = np.floor(b)
        aa = a / 2.0 + 0.5 * np.mod(j, 2)
        return np.maximum(_flat(_frac(b + 0.5) - 0.5, 0.11), _flat((_frac(aa + 0.5) - 0.5) * 2.0, 0.11))
    if pattern == 'squares':
        return np.maximum(_flat(_frac(a + 0.5) - 0.5, 0.11), _flat(_frac(b + 0.5) - 0.5, 0.11))
    if pattern == 'triangles':
        rh = math.sqrt(3.0) / 2.0
        v = b / rh
        return np.maximum(_flat(_frac(v + 0.5) - 0.5, 0.11 / rh),
                          np.maximum(_flat((_frac(a + v / 2.0 + 0.5) - 0.5) * rh, 0.11), _flat((_frac(a - v / 2.0 + 0.5) - 0.5) * rh, 0.11)))
    if pattern == 'waves':
        return 0.5 + 0.5 * np.sin(2.0 * np.pi * a + 1.3 * np.sin(2.0 * np.pi * b / 3.0))
    if pattern == 'scales':
        j = np.floor(b)
        aa = a + 0.5 * np.mod(j, 2)
        x = _frac(aa) - 0.5
        y = _frac(b)
        lobe = np.sqrt(np.clip(1.0 - (2.0 * x) ** 2, 0.0, 1.0))  # runde Unterkante der Schuppe
        return np.clip(lobe - 0.85 * y, 0.0, 1.0)             # unten dick, nach oben flach unter die naechste Reihe
    if pattern in ('cells', 'stones'):
        aa = a * (0.75 if pattern == 'stones' else 1.0)          # Steine: breiter als hoch
        per = int(round(period * (0.75 if pattern == 'stones' else 1.0))) if period else 0
        d1, d2 = _voronoi_two(aa, b, per)
        if pattern == 'cells':
            return _round_prof((d2 - d1) * 0.5, 0.085)
        t = np.clip((d2 - d1) / 0.42, 0.0, 1.0)                  # Stein: gewoelbt, Fuge tief
        return t * t * (3 - 2 * t) * (0.86 + 0.14 * _noise(a * 3.0, b * 3.0, period * 3 if period else 0))
    if pattern == 'timber':
        # Fachwerk: Pfosten alle 2 Abstaende, Riegel alle 1,5, in jedem Gefach eine Strebe (zur Mitte geneigt)
        px, py = 2.0, 1.5
        u = a / px
        v = b / py
        fu, fv = _frac(u), _frac(v)
        post = _flat((fu - 0.5) * px, 0.16) if False else _flat((np.abs(fu - 0.5) - 0.5) * px, 0.16)
        rail = _flat((np.abs(fv - 0.5) - 0.5) * py, 0.16)
        lean = np.where(np.mod(np.floor(u), 2) == 0, fu, 1.0 - fu)
        brace = _flat((lean - fv) * (px * py) / math.hypot(px, py), 0.13)
        return np.maximum(np.maximum(post, rail), brace)
    if pattern == 'knit':
        x = _frac(a) - 0.5
        strand = _round_prof(np.abs(x) - 0.25, 0.26)
        return strand * (0.55 + 0.45 * np.cos(2.0 * np.pi * (b * 1.4 - 1.6 * np.abs(x))))
    if pattern == 'rope':
        x = _frac(a * 0.7 + b * 0.7) - 0.5
        return np.sqrt(np.clip(1.0 - (2.0 * x / 0.97) ** 2, 0.0, 1.0))
    if pattern in ('weave', 'carbon'):
        ia, ib = np.floor(a), np.floor(b)
        over = (np.mod(ia + ib, 2) == 0) if pattern == 'weave' else (np.mod(ia - ib, 4) < 2)
        xa, xb = _frac(a) - 0.5, _frac(b) - 0.5
        wd = 0.47 if pattern == 'weave' else 0.5
        horiz = np.sqrt(np.clip(1.0 - (xb / wd) ** 2, 0.0, 1.0)) * (0.75 + 0.25 * np.cos(2.0 * np.pi * xa))
        vert = np.sqrt(np.clip(1.0 - (xa / wd) ** 2, 0.0, 1.0)) * (0.75 + 0.25 * np.cos(2.0 * np.pi * xb))
        return np.where(over, horiz, vert)
    if pattern == 'bark':
        n1 = _noise(a, b * 0.22, period)
        n2 = _noise(a * 2.0 + 3.0, b * 0.5 + 1.7, period * 2 if period else 0)
        return np.clip(0.65 * (1.0 - np.abs(2.0 * n1 - 1.0)) + 0.35 * (1.0 - np.abs(2.0 * n2 - 1.0)), 0.0, 1.0) ** 1.4
    if pattern == 'wood':
        return 0.5 + 0.5 * np.sin(2.0 * np.pi * (a + 1.5 * _noise(a * 1.0 + 5.0, b * 0.1, period)))
    if pattern == 'grain':
        return 0.6 * _noise(a, b, period) + 0.4 * _noise(a * 2.0 + 7.0, b * 2.0 + 3.7, period * 2 if period else 0)
    return np.zeros_like(a)


# ---------------------------------------------------------------- Netz
def _vertex_normals(V, F):
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    vn = np.zeros_like(V)
    for k in range(3):
        np.add.at(vn, F[:, k], n)
    ln = np.linalg.norm(vn, axis=1)
    return vn / np.maximum(ln, 1e-30)[:, None], n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]


def is_round(V, VN, axis):
    """Ist der Koerper um die Achse rund (Mantelnormalen zeigen von der Achse weg)?"""
    i, j = [k for k in range(3) if k != axis]
    c = (V.max(0) + V.min(0)) / 2.0
    rx, ry = V[:, i] - c[i], V[:, j] - c[j]
    r = np.hypot(rx, ry)
    side = (np.abs(VN[:, axis]) < 0.5) & (r > 1e-6)
    if side.sum() < 12:
        return False
    dot = (VN[side, i] * rx[side] + VN[side, j] * ry[side]) / r[side] / np.maximum(np.hypot(VN[side, i], VN[side, j]), 1e-9)
    return float(np.mean(np.abs(dot) > 0.93)) > 0.8        # (Innenwaende hohler Koerper zeigen zur Achse hin)


def face_regions(V, F):
    """Zusammenhaengende glatte Flaechen: Dreiecke, die ueber eine Kante mit weniger als SHARP_DEG Knick zusammenhaengen,
    bilden EINE Flaeche (Quaderseite, Zylindermantel, Deckel). -> (Nummer je Dreieck, Einheitsnormalen)"""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    FN = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    nf = len(F)
    e = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    fi = np.tile(np.arange(nf), 3)
    key = np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * (int(F.max()) + 1) + np.maximum(e[:, 0], e[:, 1])
    o = np.argsort(key, kind='stable')
    ks, fs = key[o], fi[o]
    same = np.nonzero(ks[1:] == ks[:-1])[0]
    f1, f2 = fs[same], fs[same + 1]
    ok = np.einsum('ij,ij->i', FN[f1], FN[f2]) > math.cos(math.radians(SHARP_DEG))
    g = coo_matrix((np.ones(int(ok.sum())), (f1[ok], f2[ok])), shape=(nf, nf))
    _k, lab = connected_components(g, directed=False)
    return lab, FN


def locate_face(V, F, FN, p, n):
    """Dreieck, das dem Punkt p am naechsten liegt und in Richtung n schaut -> Index (oder -1)."""
    from . import deform as df
    cand = np.nonzero(FN @ np.asarray(n, dtype=np.float64) > 0.35)[0]
    if not len(cand):
        cand = np.arange(len(F))
    P = np.repeat(np.asarray(p, dtype=np.float64)[None], len(cand), 0)
    Q = df.closest_on_tri(P, V[F[cand, 0]], V[F[cand, 1]], V[F[cand, 2]])
    return int(cand[int(np.argmin(np.linalg.norm(Q - P, axis=1)))])


def mesh_of(o):
    """Netz des Objekts OHNE Oberflaeche in mm (lokal): (V, F) verschweisst - fuer das Anklicken von Flaechen."""
    from . import npmesh, reconstruct as rc
    size = np.asarray([float(v) for v in o.size], dtype=np.float64)
    T = np.asarray(npmesh.tri_array(o._base_formed()), dtype=np.float64).reshape(-1, 3, 3) * size
    ext = float(np.linalg.norm(T.reshape(-1, 3).max(0) - T.reshape(-1, 3).min(0)))
    V, F = rc._weld(T, 1e-6 * max(1.0, ext))
    V = np.asarray(V, dtype=np.float64)
    return V, F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]


def toggle_pick(o, p_unit, n_local, apply=True):
    """Flaeche unter dem Punkt (Einheitskoordinaten) an-/abwaehlen. -> True = jetzt gewaehlt, False = abgewaehlt.
    apply=False: nichts setzen, nur (neue Liste der Flaechen, gewaehlt) zurueckgeben."""
    cur = get(o.params) or {}
    V, F = mesh_of(o)
    lab, FN = face_regions(V, F)
    size = np.asarray([float(v) for v in o.size], dtype=np.float64)
    hit = lab[locate_face(V, F, FN, np.asarray(p_unit, dtype=np.float64) * size, n_local)]
    keep, found = [], False
    for it in cur.get('pick', ()):
        if lab[locate_face(V, F, FN, np.asarray(it[:3]) * size, it[3:6])] == hit:
            found = True
        else:
            keep.append(it)
    if not found:
        keep.append(tuple(float(v) for v in p_unit) + tuple(float(v) for v in n_local))
    if not apply:
        return tuple(keep), not found
    set_params(o, pick=tuple(keep), faces='pick' if keep else 'all')
    return not found


def _in_polygon(X, Y, poly):
    """Punkte (X, Y) im Vieleck poly (k, 2)? + Abstand zum Rand. -> (innen bool, Abstand)"""
    inside = np.zeros(len(X), dtype=bool)
    dist = np.full(len(X), np.inf)
    k = len(poly)
    for i in range(k):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % k]
        cond = (y0 > Y) != (y1 > Y)
        with np.errstate(divide='ignore', invalid='ignore'):
            xi = x0 + (Y - y0) * (x1 - x0) / (y1 - y0)
        inside ^= cond & (X < xi)
        dx, dy = x1 - x0, y1 - y0
        t = np.clip(((X - x0) * dx + (Y - y0) * dy) / max(dx * dx + dy * dy, 1e-30), 0.0, 1.0)
        dist = np.minimum(dist, np.hypot(X - (x0 + t * dx), Y - (y0 + t * dy)))
    return inside, dist


def apply(T, settings, progress=None, obj_size=None):
    """Dreiecksfeld T (n,3,3) in mm -> Dreiecksfeld mit Relief (m,3,3). settings: dict (siehe norm)."""
    from . import deform as df, reconstruct as rc
    s = dict(norm(settings))
    pat, sp, depth = s['pattern'], s['spacing'], s['depth']
    ax = AXES.index(s['axis'])
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    size = float(np.linalg.norm(T.reshape(-1, 3).max(0) - T.reshape(-1, 3).min(0)))
    V, F = rc._weld(T, 1e-6 * max(1.0, size))
    V = np.asarray(V, dtype=np.float64)
    F = F[(F[:, 0] != F[:, 1]) & (F[:, 1] != F[:, 2]) & (F[:, 0] != F[:, 2])]
    fn_raw = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    area = 0.5 * np.linalg.norm(fn_raw, axis=1)
    F = F[area > 1e-12]
    fn_raw, area = fn_raw[area > 1e-12], area[area > 1e-12]
    fnz = (fn_raw / (2 * area)[:, None])[:, ax]
    lo_ax = float(V[:, ax].min())
    # gewaehlte Flaechen (Farbindex 1 = Muster, 0 = glatt); wird beim Verfeinern vererbt
    szv = np.asarray([float(v) for v in obj_size], dtype=np.float64) if obj_size is not None else np.ones(3)
    if s['faces'] == 'pick' and s.get('pick'):
        lab, FN0 = face_regions(V, F)
        want = {int(lab[locate_face(V, F, FN0, np.asarray(it[:3]) * szv, it[3:6])]) for it in s['pick']}
        sel = np.isin(lab, list(want))
    elif s['faces'] == 'sides':
        sel = np.abs(fnz) < 0.7
    elif s['faces'] == 'nobottom':
        zc = V[F][:, :, ax].mean(1)
        sel = ~((fnz < -0.7) & (zc < lo_ax + 1e-3 * max(1.0, size)))
    else:
        sel = np.ones(len(F), dtype=bool)
    C = sel.astype(np.int64)
    # Feinheit: so fein, wie das Muster es braucht - begrenzt durch die Zahl der Dreiecke
    # (h = laengste erlaubte Kante; die Halbierung liefert Kanten zwischen h/2 und h, im Mittel ~0,7 h, und etwa
    #  Flaeche / (0,12 h^2) Dreiecke - gemessen)
    layers = [(pat, sp, depth, s['dir'])] + [tuple(x) for x in s.get('layers', ())]
    kd = {k: f_ for k, _n, f_ in DETAILS}[s.get('detail', 'medium')]
    h = min(1.5 * sp_ / float(PATTERNS[p_][4]) for p_, sp_, _d, _r in layers) * kd
    a_sel = float(area[sel].sum()) if sel.any() else 0.0
    if a_sel <= 0:
        return T
    h = max(h, math.sqrt(float(area.sum()) / (0.12 * MAX_TRIS * (1.5 if kd < 1.0 else 1.0))))
    LAST.update(h=h, area=a_sel)
    CN = df.corner_normals(V, F)                              # runde Koerper bleiben rund (neue Punkte auf der gewoelbten Flaeche)
    lo, hi = V.min(0) - 1.0, V.max(0) + 1.0

    def target(ia, ib, Vc, L):
        return np.full(len(ia), h)
    # nur dort verfeinern, wo das Muster hinkommt: Kanten zwischen zwei glatten Flaechen bleiben (ueber den Farbindex nicht
    # erkennbar -> ganze Form; die glatten Flaechen sind meist klein gegen die gemusterten)
    # in zwei Stufen: erst grob und die Dreiecke gleichmaessig machen (lange schmale Dreiecke, z. B. Zylindermantel, ergeben
    # sonst ein Vielfaches an Dreiecken), dann auf die Zielfeinheit
    if h * 4.0 < 0.5 * size:
        V, F, C, CN, _ch = df.refine(V, F, C, lo, hi, h * 4.0, int(MAX_TRIS * 1.6), passes=16, CN=CN)
        V, F, C, CN = df.improve(V, F, C, CN, n_fixed=0, rounds=2)
    V, F, C, CN, _ch = df.refine(V, F, C, lo, hi, h, int(MAX_TRIS * 1.6), passes=16, CN=CN, target=target)
    V = np.array(V, dtype=np.float64)
    VN, FN = _vertex_normals(V, F)
    nv = len(V)
    # eingefroren: Punkte an nicht gewaehlten Flaechen und an scharfen Kanten (dort wuerde die gemittelte Normale schraeg schieben)
    frozen = np.zeros(nv, dtype=bool)
    frozen[F[C == 0].ravel()] = True
    cs = math.cos(math.radians(SHARP_DEG))
    dots = np.einsum('ij,ij->i', FN[np.repeat(np.arange(len(F)), 3)], VN[F.ravel()])
    frozen[F.ravel()[dots < cs]] = True
    w = np.ones(nv)
    if frozen.any():
        from scipy.spatial import cKDTree
        fade = max(0.45 * sp, 2.5 * h, 0.6)
        d, _i = cKDTree(V[frozen]).query(V, k=1, distance_upper_bound=fade * 1.01)
        t = np.clip(d / fade, 0.0, 1.0)
        w = t * t * (3 - 2 * t)
        w[frozen] = 0.0
    # Musterkoordinaten
    i, j = [k for k in range(3) if k != ax]
    c = (V.max(0) + V.min(0)) / 2.0
    proj = s['proj']
    if proj == 'auto':
        proj = 'cyl' if is_round(V, VN, ax) else 'all'
    LAST['proj'] = proj
    img = s.get('img')
    directed = lambda pat: pat == IMAGE_KEY                  # Bild: nie spiegelverkehrt

    def field(pat, sp):
        """Musterwert je Punkt fuer ein Muster mit Abstand sp (gleiche Projektion fuer alle Ebenen)"""
        if proj == 'cyl':
            rx, ry = V[:, i] - c[i], V[:, j] - c[j]
            r = np.hypot(rx, ry)
            act = w > 0.5
            R = float(np.median(r[act])) if act.any() else float(np.median(r))
            n = max(3, int(round(2.0 * math.pi * R / sp)))
            if pat == 'bricks':
                n += n % 2                                   # ein Ziegel ist zwei Abstaende lang: gerade Anzahl schliesst an der Naht
            cell = 2.0 * math.pi * R / n
            a = (np.arctan2(ry, rx) / (2.0 * math.pi)) * n
            b = (V[:, ax] - (c[ax] if directed(pat) else lo_ax)) / cell
            f = value(pat, a, b, n, img)
            # Boden/Deckel: dort laeuft das Muster wie ein Stempel (um die Achse gaebe es Strahlen zur Mitte)
            wc = np.clip((np.abs(VN[:, ax]) - 0.5) / 0.3, 0.0, 1.0)
            if (wc > 0).any():
                f = f * (1.0 - wc) + value(pat, rx / cell, ry / cell, 0, img) * wc
            LAST.setdefault('count', n)
            return f
        if proj == 'flat':
            return value(pat, (V[:, i] - c[i]) / sp, (V[:, j] - c[j]) / sp, 0, img)
        # von drei Seiten, nach der Normale gemischt (triplanar)
        P = (V - c) / sp
        P[:, ax] = (V[:, ax] - lo_ax) / sp
        wn = np.abs(VN) ** 4
        wn /= np.maximum(wn.sum(1), 1e-30)[:, None]
        f = np.zeros(nv)
        for k in range(3):
            u, v_ = [q for q in range(3) if q != k]
            if k == ax:
                fa = value(pat, P[:, u], P[:, v_], 0, img)
            else:
                other = u if u != ax else v_
                pa = P[:, other]
                if directed(pat):                            # von aussen gesehen laeuft die Schrift nach rechts
                    eps = 1.0 if (ax, k, other) in ((0, 1, 2), (1, 2, 0), (2, 0, 1)) else -1.0
                    pa = pa * np.where(VN[:, k] * eps < 0, -1.0, 1.0)
                fa = value(pat, pa, (V[:, ax] - c[ax]) / sp if directed(pat) else P[:, ax], 0, img)
            f += wn[:, k] * fa
        return f
    LAST.pop('count', None)
    if s.get('area'):
        Pa = np.asarray(s['area'], dtype=np.float64) * szv
        fade2 = max(0.25 * sp, 2.0 * h, 0.4)
        if s.get('area_eye'):
            # Bereich so, wie er beim Zeichnen ZU SEHEN war: Punkte und Netz vom damaligen Auge aus auf eine Ebene quer zur
            # Blickrichtung werfen; es zaehlen die dem Auge zugewandten Flaechen im Tiefenbereich des Gezeichneten (das Muster
            # darf dabei ueber Kanten auf Nachbarflaechen laufen, aber nicht auf die Rueckseite)
            eye = np.asarray(s['area_eye'], dtype=np.float64) * szv
            c0 = Pa.mean(0)
            axv = c0 - eye
            dist0 = float(np.linalg.norm(axv))
            axv = axv / max(dist0, 1e-9)
            hx_ = np.array([1.0, 0.0, 0.0]) if abs(axv[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            eu = np.cross(axv, hx_)
            eu /= np.linalg.norm(eu)
            ev = np.cross(axv, eu)

            def to_plane(X):
                rel = X - eye
                dz = rel @ axv
                k_ = dist0 / np.maximum(dz, 1e-9)
                return (rel @ eu) * k_, (rel @ ev) * k_, dz
            pu, pv, pd = to_plane(Pa)
            vu, vv, vd = to_plane(V)
            inside, dist = _in_polygon(vu, vv, np.stack([pu, pv], 1))
            span = float(max(np.ptp(pu), np.ptp(pv)))
            depth_ok = (vd > float(pd.min()) - 0.35 * span - 1.0) & (vd < float(pd.max()) + 0.35 * span + 1.0)
            facing = np.einsum('ij,ij->i', VN, eye - V) > 0.0
            inside = inside & depth_ok & facing
        else:
            an = np.asarray(s['area_n'], dtype=np.float64)
            an = an / max(float(np.linalg.norm(an)), 1e-12)
            c0 = Pa.mean(0)
            hx_ = np.array([1.0, 0.0, 0.0]) if abs(an[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            eu = np.cross(an, hx_)
            eu /= np.linalg.norm(eu)
            ev = np.cross(an, eu)
            poly = np.stack([(Pa - c0) @ eu, (Pa - c0) @ ev], 1)
            inside, dist = _in_polygon((V - c0) @ eu, (V - c0) @ ev, poly)
            inside = inside & (np.abs((V - c0) @ an) < 0.6 * float(np.ptp(poly, axis=0).max()) + 2.0) & ((VN @ an) > 0.2)
        t2 = np.clip(dist / fade2, 0.0, 1.0)
        t2 = t2 * t2 * (3 - 2 * t2)
        if s.get('area_mode') == 'exclude':                  # der Bereich haelt das Muster fern
            w = w * np.where(inside, 0.0, t2)
        else:                                                # das Muster kommt nur hinein
            w = w * np.where(inside, t2, 0.0)
    disp = np.zeros(nv)
    for (p_, sp_, dp_, dr_) in layers:
        f = field(p_, sp_)
        disp += dp_ * ((f - 0.5) if dr_ == 'both' else (f if dr_ == 'out' else -f))
    V2 = V if _FLAT[0] else V + VN * (disp * w)[:, None]      # _FLAT: gleiches Netz ohne Relief (Vergleich fuer part_arrays)
    return V2[F]


# ---------------------------------------------------------------- Objekt
def base_polys(o, base):
    """Einheits-Netz [(Dreieck, Farbe)] des Objekts mit Oberflaeche (gecacht je Grundnetz, Groesse und Einstellungen) oder None."""
    from . import npmesh
    s = o.params.get('surf')
    if not s:
        return None
    key = (id(base), tuple(round(float(v), 9) for v in o.size), s)
    c = _CACHE.get(id(base))
    if c is not None and c[0] == key and c[1] is base:
        return c[2]
    try:
        size = np.asarray([float(v) for v in o.size], dtype=np.float64)
        A = np.asarray(npmesh.tri_array(base), dtype=np.float64).reshape(-1, 3, 3) * size
        cols = npmesh.tri_colors(base)
        col = None
        if cols:
            cs_ = [x for x in cols if x is not None]
            col = max(set(cs_), key=cs_.count) if cs_ else None      # (mehrfarbige Objekte: die haeufigste Farbe)
        T = apply(A, dict(s), obj_size=o.size)
        U = (T / size).astype(np.float32)
        m = npmesh.LazyBase(U, [col] * len(U) if col is not None else None)   # nur ein Feld, keine Python-Liste (grosse Netze)
    except Exception as ex:   # noqa - lieber ohne Muster zeigen als abstuerzen
        LAST['error'] = repr(ex)
        return None
    _CACHE[id(base)] = (key, base, m)
    if len(_CACHE) > 12:
        for k in list(_CACHE)[:4]:
            _CACHE.pop(k, None)
    return m


def part_arrays(o):
    """Muster als eigenes Teil (zweites Filament): -> (Dreiecksfeld des Musterteils in Weltkoordinaten, 'out' | 'in') oder
    (None, Grund). 'out': was aus dem glatten Koerper herausragt; 'in': was das Muster herausnimmt (fuellt die Vertiefung)."""
    from . import scene as sc, csg
    if not get(o.params):
        return None, 'keine Oberfl\u00e4che'
    Tr = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64)
    plain = o.clone()                                    # derselbe Koerper, gleich unterteilt, aber ohne Relief
    plain.params = dict(o.params)
    plain.touch()
    _CACHE.clear()
    _FLAT[0] = True
    try:
        Tp = np.asarray(sc.world_tri_array(plain)[0], dtype=np.float64)
    finally:
        _FLAT[0] = False
        _CACHE.clear()
    Mr = csg.manifold_from_arrays(Tr, np.zeros(len(Tr), dtype=np.int64))
    Mp = csg.manifold_from_arrays(Tp, np.zeros(len(Tp), dtype=np.int64))
    if Mr is None or Mp is None:
        return None, 'K\u00f6rper ist nicht geschlossen'
    up, down = Mr - Mp, Mp - Mr
    vu, vd = float(up.volume()), float(down.volume())
    if max(vu, vd) < 1e-3:
        return None, 'das Muster ver\u00e4ndert den K\u00f6rper nicht'
    if min(vu, vd) > 0.08 * max(vu, vd):
        return None, 'als eigenes Teil muss das Muster ganz nach au\u00dfen oder ganz nach innen gehen'
    M, how = (up, 'out') if vu > vd else (down, 'in')
    A = csg.manifold_to_arrays(M)[0]
    return np.asarray(A, dtype=np.float64), how
