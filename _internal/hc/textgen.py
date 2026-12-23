# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Text-Formen: Schrift (Pillow) -> glatte Kontur -> extrudiertes Netz.

Ablauf (seit 0.22.0): Der Text wird hochaufgeloest gezeichnet (Detail 1-12 -> ca. 160-820 px Schrifthoehe), die Konturen werden per
Marching Squares auf Unterpixel genau aus dem geglaetteten Bild geholt (skimage.measure.find_contours) und mit manifold3d
vereinfacht/trianguliert/extrudiert. So sind die Seitenflaechen glatt statt pixelig; "Detail" verhaelt sich wie "Seiten" beim Zylinder.
Ohne manifold3d bzw. skimage faellt das Programm auf das alte Pixelverfahren zurueck.
Schriftart: Name aus der Liste der installierten Schriften (installed_fonts) oder ein Dateiname wie 'arial'."""
import math
import os
import sys

from .gen import _area2, extrude, triangulate  # noqa: F401
from .geom import mesh_box, normalize

OWN_DIR = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'assets', 'schriften')
# Windows zuerst; zuletzt die mitgelieferten freien Schriften (seit 0.153.2, SIL Open Font License, siehe assets/schriften/LIESMICH.txt)
FONT_DIRS = [r'C:\Windows\Fonts', os.path.expanduser(r'~\AppData\Local\Microsoft\Windows\Fonts'), OWN_DIR]
# Windows-Schrift -> (Datei, Name) der aehnlichen freien Schrift mit gleichen Buchstabenbreiten
OWN_FONTS = {'arial.ttf': ('LiberationSans-Regular.ttf', 'Liberation Sans'), 'arialbd.ttf': ('LiberationSans-Bold.ttf', 'Liberation Sans Bold'),
             'ariblk.ttf': ('ArchivoBlack-Regular.ttf', 'Archivo Black'), 'comic.ttf': ('ComicRelief-Regular.ttf', 'Comic Relief'),
             'cour.ttf': ('LiberationMono-Regular.ttf', 'Liberation Mono')}
_MS_NAMES = {'arial': 'arial.ttf', 'arial bold': 'arialbd.ttf', 'arial black': 'ariblk.ttf', 'comic sans ms': 'comic.ttf', 'courier new': 'cour.ttf'}
FONT_EXT = ('.ttf', '.otf', '.ttc')
DEFAULT_DETAIL = 6
_cache = {}
_fonts = None


# ------------------------------------------------------------------ installierte Schriften
def installed_fonts(refresh=False):
    """{Anzeigename: Dateipfad} aller installierten Schriften (sortiert, Windows-Schriftordner + Benutzerschriften)."""
    global _fonts
    if _fonts is not None and not refresh:
        return _fonts
    from PIL import ImageFont
    found = {}
    for d in FONT_DIRS:
        if not os.path.isdir(d):
            continue
        try:
            files = sorted(os.listdir(d))
        except OSError:
            continue
        for f in files:
            if not f.lower().endswith(FONT_EXT):
                continue
            p = os.path.join(d, f)
            try:
                fam, sty = ImageFont.truetype(p, 10).getname()
            except Exception:  # noqa
                continue
            name = fam if str(sty).lower() in ('regular', 'normal', 'book', 'roman') else '%s %s' % (fam, sty)
            if name not in found:
                found[name] = p
    _fonts = dict(sorted(found.items(), key=lambda kv: kv[0].lower()))
    return _fonts


def display_name(name):
    """Anzeigename einer (evtl. alten) Schriftangabe wie 'arial' -> 'Arial'; sonst die Angabe selbst."""
    p = _resolve(name)
    if p:
        try:
            for k, v in installed_fonts().items():
                if v == p:
                    return k
        except Exception:  # noqa
            pass
    return name


def font_names():
    try:
        return list(installed_fonts().keys())
    except Exception:  # noqa
        return ['arial', 'times', 'verdana', 'impact']


def _resolve(name):
    """Dateipfad zu einem Schriftnamen (Anzeigename, Dateiname mit/ohne Endung) oder None."""
    name = (name or 'arial').strip()
    try:
        fonts = installed_fonts()
    except Exception:  # noqa
        fonts = {}
    if name in fonts:
        return fonts[name]
    low = name.lower()
    for k, p in fonts.items():
        if k.lower() == low:
            return p
    for d in FONT_DIRS:
        for c in (name, name + '.ttf', name + '.otf', name + '.ttc'):
            p = os.path.join(d, c)
            if os.path.isfile(p):
                return p
    for k, p in fonts.items():                   # Dateiname ohne Endung ('arial', 'times', ...)
        if os.path.splitext(os.path.basename(p))[0].lower() == low:
            return p
    return None


def similar(name):
    """(Datei, Name) der mitgelieferten Schrift, die einer fehlenden Windows-Schrift gleicht - oder None"""
    low = str(name or '').strip().lower()
    return OWN_FONTS.get(_MS_NAMES.get(low) or (low if low.endswith('.ttf') else low + '.ttf'))


def _load_font(name, size):
    from PIL import ImageFont
    p = _resolve(name)
    if p:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            pass
    own = (similar(name) or OWN_FONTS['arial.ttf'])[0]           # fehlt sie ganz: die aehnlichste, sonst Liberation Sans (wie Arial)
    for c in (name, name + '.ttf', name + '.otf', os.path.join(OWN_DIR, own)):
        try:
            return ImageFont.truetype(c, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def file_font(files, size):
    """Schrift nach Dateinamen, die erste vorhandene: aus Windows, sonst aus den mitgelieferten (Zeichnung, Malanleitung, Wuerfel)"""
    from PIL import ImageFont
    for f in files:
        for p in (f, os.path.join(OWN_DIR, OWN_FONTS.get(f, (f, ''))[0])):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
    return ImageFont.load_default()


# ------------------------------------------------------------------ glatte Konturen
def _raster_size(detail):
    return int(100 + 60 * max(1, min(12, int(detail))))


def _eps(detail):
    return max(0.1, 0.62 - 0.045 * max(1, min(12, int(detail))))


def smooth_contours(text, font='arial', detail=DEFAULT_DETAIL):
    """Geschlossene Konturen [(x, y)...] in Pixeln (y nach oben), Unterpixel-genau; gerade Raster-Stufen entfallen."""
    import numpy as np
    from PIL import Image, ImageDraw
    from skimage import measure
    size = _raster_size(detail)
    f = _load_font(font, size)
    l, t, r, b = f.getbbox(text)
    pad = 8
    img = Image.new('L', (int(r - l) + 2 * pad, int(b - t) + 2 * pad), 0)
    ImageDraw.Draw(img).text((pad - l, pad - t), text, fill=255, font=f)
    arr = np.asarray(img, dtype=np.float32)
    out = []
    for c in measure.find_contours(arr, 127.5):
        if len(c) < 4:
            continue
        pts = np.stack([c[:, 1], -c[:, 0]], axis=1)
        if np.allclose(pts[0], pts[-1]):
            pts = pts[:-1]
        if len(pts) >= 3 and abs(_area2([(float(x), float(y)) for x, y in pts])) > 4:
            out.append(pts)
    return out


def contours(text, font='arial', detail=DEFAULT_DETAIL):
    key = ('c', text, font, int(detail))
    r = _cache.get(key)
    if r is None:
        r = smooth_contours(text, font, detail)
        if len(_cache) > 200:
            _cache.clear()
        _cache[key] = r
    return r


def sharpen(P, kurz=2.2, lang=3.0, min_turn=28.0):
    """Echte Ecken zurueckholen: Der Umriss kommt aus einem Rasterbild, dort ist jede Ecke um etwa einen Bildpunkt abgeschnitten (bei
    20 mm Schrift rund 0,1 mm). Ein so kurzes Stueck zwischen zwei laengeren, das in dieselbe Richtung abbiegt, faellt weg; die beiden
    Nachbarn werden bis zu ihrem Schnittpunkt verlaengert. P: (n,2) geschlossen, in Bildpunkten. (seit 0.170.1)"""
    import numpy as np
    P = np.asarray(P, dtype=np.float64)
    i = 0
    while i < len(P) and len(P) > 3:
        n = len(P)
        a, b, c, d = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        u, v, w = b - a, c - b, d - c
        lu, lv, lw = math.hypot(*u), math.hypot(*v), math.hypot(*w)
        if lv < kurz and lu > lang and lw > lang and lv > 1e-9:
            t1 = math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v)))
            t2 = math.degrees(math.atan2(v[0] * w[1] - v[1] * w[0], float(v @ w)))
            den = u[0] * w[1] - u[1] * w[0]
            if t1 * t2 > 0 and min(abs(t1), abs(t2)) > 8.0 and min_turn < abs(t1 + t2) < 172.0 and abs(den) > 1e-9:
                s = ((c - b)[0] * w[1] - (c - b)[1] * w[0]) / den
                X = b + s * u
                if s > 0 and max(math.hypot(*(X - b)), math.hypot(*(X - c))) < 2.0 * kurz:
                    P[i] = X
                    P = np.delete(P, (i + 1) % n, 0)
                    i = max(0, i - 1)
                    continue
        i += 1
    return P


def _mesh_smooth(text, font, detail):
    import numpy as np
    from . import csg
    if not csg.HAVE_MANIFOLD:
        raise RuntimeError('manifold3d fehlt')
    import manifold3d as m
    loops = contours(text, font, detail)
    if not loops:
        raise ValueError('leer')
    cs = m.CrossSection([np.asarray(p, dtype=np.float64) for p in loops], m.FillRule.EvenOdd)
    cs = cs.simplify(_eps(detail))
    if cs.is_empty():
        raise ValueError('leer')
    eck = m.CrossSection([sharpen(p) for p in cs.to_polygons()], m.FillRule.Positive)
    if not eck.is_empty() and eck.num_contour() == cs.num_contour():        # (sonst waeren Teile zusammengewachsen)
        cs = eck
    h = max(1.0, _raster_size(detail) * 0.12)
    mesh = m.Manifold.extrude(cs, h).to_mesh()
    V = np.asarray(mesh.vert_properties)[:, :3]
    T = np.asarray(mesh.tri_verts)
    return [[tuple(V[i]) for i in tri] for tri in T.tolist()]


# ------------------------------------------------------------------ altes Pixelverfahren (Rueckfall)
def _loops(img):
    w, h = img.size
    px = img.load()
    edges = {}

    def add(a, b):
        if (b, a) in edges:
            del edges[(b, a)]
        else:
            edges[(a, b)] = True

    for y in range(h):
        for x in range(w):
            if px[x, y] >= 128:
                add((x, y), (x + 1, y))
                add((x + 1, y), (x + 1, y + 1))
                add((x + 1, y + 1), (x, y + 1))
                add((x, y + 1), (x, y))
    nxt = {}
    for a, b in edges:
        nxt.setdefault(a, []).append(b)
    loops = []
    while nxt:
        start = next(iter(nxt))
        loop = [start]
        cur = start
        while True:
            outs = nxt.get(cur)
            if not outs:
                break
            nb = outs.pop()
            if not outs:
                del nxt[cur]
            if nb == start:
                break
            loop.append(nb)
            cur = nb
        if len(loop) >= 4:
            loops.append(loop)
    return loops


def _dp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    l = math.hypot(dx, dy) or 1e-9
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        d = abs(dy * (pts[i][0] - a[0]) - dx * (pts[i][1] - a[1])) / l
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return _dp(pts[:idx + 1], eps)[:-1] + _dp(pts[idx:], eps)
    return [a, b]


def _simplify(loop, eps=0.9):
    n = len(loop)
    far = max(range(n), key=lambda i: (loop[i][0] - loop[0][0]) ** 2 + (loop[i][1] - loop[0][1]) ** 2)
    a = _dp(loop[:far + 1], eps)
    b = _dp(loop[far:] + [loop[0]], eps)
    return a[:-1] + b[:-1]


def _inside(pt, poly):
    x, y = pt
    ins = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / (y1 - y0) + x0:
            ins = not ins
    return ins


def text_outlines(text, font='arial', size=160):
    from PIL import Image, ImageDraw
    f = _load_font(font, size)
    l, t, r, b = f.getbbox(text)
    img = Image.new('L', (int(r - l) + 8, int(b - t) + 8), 0)
    ImageDraw.Draw(img).text((4 - l, 4 - t), text, fill=255, font=f)
    loops = []
    for lp in _loops(img):
        sp = _simplify([(float(x), float(-y)) for x, y in lp])
        if len(sp) >= 3 and abs(_area2(sp)) > 4:
            loops.append(sp)
    outers = [lp for lp in loops if _area2(lp) < 0]
    holes = [lp for lp in loops if _area2(lp) > 0]
    groups = [(o, []) for o in outers]
    for h in holes:
        best = None
        for g in groups:
            if _inside(h[0], g[0]) and (best is None or abs(_area2(g[0])) < abs(_area2(best[0]))):
                best = g
        if best:
            best[1].append(h)
    return groups


# ------------------------------------------------------------------ Schnittstelle
def mesh_text(text, font='arial', detail=DEFAULT_DETAIL):
    key = ('m', text, font, int(detail))
    if key in _cache:
        return _cache[key]
    text = (text or ' ').strip() or ' '
    res = None
    try:
        res = normalize(_mesh_smooth(text, font, detail))
    except Exception:  # noqa  (manifold3d/skimage fehlen o.ae.)
        res = None
    if res is None:
        try:
            groups = text_outlines(text, font)
            polys = []
            for outer, holes in groups:
                polys.extend(extrude(outer, holes))
            if not polys:
                raise ValueError('leer')
            res = normalize(polys)
        except Exception:  # noqa  Pillow fehlt o.ae.
            res = mesh_box()
    if len(_cache) > 200:
        _cache.clear()
    _cache[key] = res
    return res


def text_aspect(text, font='arial', detail=DEFAULT_DETAIL):
    text = (text or ' ').strip() or ' '
    try:
        loops = contours(text, font, detail)
        xs = [float(x) for p in loops for x in p[:, 0]]
        ys = [float(y) for p in loops for y in p[:, 1]]
        return (max(xs) - min(xs)) / max(1e-9, (max(ys) - min(ys)))
    except Exception:  # noqa
        try:
            groups = text_outlines(text, font)
            xs = [p[0] for o, _ in groups for p in o]
            ys = [p[1] for o, _ in groups for p in o]
            return (max(xs) - min(xs)) / max(1e-9, (max(ys) - min(ys)))
        except Exception:  # noqa
            return 3.0
