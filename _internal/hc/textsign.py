# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Text-Schild (Vorbild: layerlings "Namensschild" - nur das Verhalten nachgebaut, kein Code uebernommen).

Ein Text als Stapel fuer den mehrfarbigen Druck: oben die Buchstaben, darunter dieselben Buchstaben ringsum etwas breiter in
einer anderen Farbe, ganz unten eine noch breitere Platte ohne die Loecher der Buchstaben. Jede Schicht ist ein eigener Koerper
in eigener Farbe; zusammen sind sie eine Gruppe (params['sign'] haelt die Einstellungen, damit das Fenster sie wieder oeffnen kann).

Einstellungen (dict): text, font, size (Hoehe der Grossbuchstaben in mm, von oben gesehen), vertical (Buchstaben untereinander),
layers = [dict(grow, height, color, solid, join)] von oben nach unten (die erste sind die Buchstaben), edge ('none' | 'round' |
'chamfer') und edge_size fuer die obere Kante der Buchstaben, ring (Loch fuer den Schluesselring) mit ring_d, ring_side, ring_along.
"""
import json
import math

import numpy as np

from . import textgen

try:
    import manifold3d as mf
except Exception:   # noqa
    mf = None

MIN_LAYERS, MAX_LAYERS = 2, 6
MIN_SIZE, MAX_SIZE = 1.0, 200.0
MIN_HEIGHT, MAX_GROW = 0.2, 20.0
MIN_EDGE, MAX_EDGE = 0.05, 5.0
RING_MIN, RING_MAX, RING_WALL, RING_EDGE = 1.0, 20.0, 1.75, 2.0      # Lochdurchmesser, Wand der Lasche, Abstand Loch - Platte
JOINS = (('round', 'Rund'), ('bevel', 'Schräg'), ('miter', 'Spitz'))
EDGES = (('none', 'Keine'), ('round', 'Rund'), ('chamfer', 'Fase'))
RING_SIDES = (('left', 'Links'), ('right', 'Rechts'), ('top', 'Oben'))
NEW_COLORS = ('#2b2b2b', '#f2cf10', '#0098c7', '#33983d', '#ffffff', '#d41721', '#6e2786')
DEFAULT_LAYERS = (dict(grow=0.0, height=1.2, color='#ffffff', solid=False, join='round'),
                  dict(grow=1.5, height=1.2, color='#d41721', solid=False, join='round'),
                  dict(grow=3.0, height=3.0, color='#2b2b2b', solid=True, join='round'))
DEFAULT = dict(text='Honey', font='arial', size=9.0, vertical=False, layers=DEFAULT_LAYERS, edge='none', edge_size=0.4,
               ring=False, ring_d=3.0, ring_side='left', ring_along=0.0)
RASTER = 420                     # Schriftgroesse in Pixeln beim Abtasten der Umrisse
SEG = 64


class SignError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(v):
        return default
    return min(hi, max(lo, v))


def _color(c, default):
    c = str(c or '').strip().lower()
    return c if len(c) == 7 and c[0] == '#' and all(x in '0123456789abcdef' for x in c[1:]) else default


def norm(d):
    """Einstellungen vervollstaendigen und in ihre Grenzen bringen (JSON-tauglich)."""
    d = dict(d or {})
    out = dict(text=str(d.get('text', DEFAULT['text']))[:80], font=str(d.get('font') or DEFAULT['font']),
               size=round(_num(d.get('size'), MIN_SIZE, MAX_SIZE, DEFAULT['size']), 3), vertical=bool(d.get('vertical', False)),
               edge=d.get('edge') if d.get('edge') in ('none', 'round', 'chamfer') else 'none',
               edge_size=round(_num(d.get('edge_size'), MIN_EDGE, MAX_EDGE, DEFAULT['edge_size']), 3),
               ring=bool(d.get('ring', False)), ring_d=round(_num(d.get('ring_d'), RING_MIN, RING_MAX, DEFAULT['ring_d']), 3),
               ring_side=d.get('ring_side') if d.get('ring_side') in ('left', 'right', 'top') else 'left',
               ring_along=round(_num(d.get('ring_along'), -1000.0, 1000.0, 0.0), 3))
    if not out['text'].strip():
        out['text'] = DEFAULT['text']
    layers = d.get('layers')
    if not isinstance(layers, (list, tuple)) or not (1 <= len(layers) <= MAX_LAYERS):
        layers = DEFAULT_LAYERS
    res = []
    for i, la in enumerate(layers):
        la = la if isinstance(la, dict) else {}
        fb = DEFAULT_LAYERS[min(i, len(DEFAULT_LAYERS) - 1)]
        res.append(dict(grow=0.0 if i == 0 else round(_num(la.get('grow'), 0.0, MAX_GROW, fb['grow']), 3),
                        height=round(_num(la.get('height'), MIN_HEIGHT, 100.0, fb['height']), 3),
                        color=_color(la.get('color'), fb['color']), solid=bool(la.get('solid', fb['solid'])) and i > 0,
                        join=la.get('join') if la.get('join') in ('round', 'bevel', 'miter') else 'round'))
    while len(res) < MIN_LAYERS:
        res = add_layer(res)
    out['layers'] = res
    return out


def add_layer(layers):
    """„+“: unten eine Schicht anfuegen - um so viel breiter, wie die letzte breiter war als ihre Nachbarin, gleich hoch,
    in einer Farbe, die das Schild noch nicht hat."""
    layers = [dict(la) for la in layers]
    if len(layers) >= MAX_LAYERS or not layers:
        return layers
    last = layers[-1]
    step = max(0.5, last['grow'] - layers[-2]['grow']) if len(layers) >= 2 else 1.5
    used = {la['color'].lower() for la in layers}
    color = next((c for c in NEW_COLORS if c not in used), last['color'])
    layers.append(dict(last, grow=round(min(MAX_GROW, last['grow'] + step), 3), color=color, solid=last['solid'] or len(layers) == 1))
    return layers


def remove_layer(layers):
    """„-“: die unterste Schicht entfernen - bis auf die Buchstaben und eine Schicht darunter."""
    layers = [dict(la) for la in layers]
    return layers[:-1] if len(layers) > MIN_LAYERS else layers


# ------------------------------------------------------------------ Umrisse
_cache = {}


def _glyph_loops(text, font, px=RASTER):
    """Umrisse eines Textes in Pixeln, x nach rechts ab dem Anfang der Zeile, y nach oben ab der Grundlinie."""
    from PIL import Image, ImageDraw
    from skimage import measure
    key = (text, font, px)
    r = _cache.get(key)
    if r is not None:
        return r
    f = textgen._load_font(font, px)
    l, t, rr, b = f.getbbox(text)
    try:
        ascent = f.getmetrics()[0]
    except Exception:   # noqa
        ascent = px * 0.8
    pad = 8
    w, h = int(math.ceil(rr - l)) + 2 * pad, int(math.ceil(b - t)) + 2 * pad
    out = []
    if w > 2 * pad and h > 2 * pad:
        img = Image.new('L', (w, h), 0)
        ImageDraw.Draw(img).text((pad - l, pad - t), text, fill=255, font=f)
        arr = np.asarray(img, dtype=np.float32)
        for c in measure.find_contours(arr, 127.5):
            if len(c) < 4:
                continue
            pts = np.stack([c[:, 1] - pad + l, ascent - (c[:, 0] - pad + t)], axis=1)
            if np.allclose(pts[0], pts[-1]):
                pts = pts[:-1]
            if len(pts) >= 3:
                out.append(pts)
    if len(_cache) > 300:
        _cache.clear()
    _cache[key] = out
    return out


def cap_height(font, px=RASTER):
    """Hoehe eines grossen H ueber der Grundlinie in Pixeln: das Mass der Buchstabengroesse."""
    f = textgen._load_font(font, px)
    try:
        _l, t, _r, b = f.getbbox('H')
        h = float(b - t)
    except Exception:   # noqa
        h = 0.0
    return h if h > 0.2 * px else 0.7 * px


def letters_section(text, font, size, vertical=False):
    """Der Text als Querschnitt in mm, die Mitte seines Kastens im Ursprung; Grossbuchstaben `size` mm hoch."""
    if mf is None:
        raise SignError('manifold3d fehlt')
    cap = cap_height(font)
    k = size / cap
    loops = []
    if vertical:
        chars = [c for c in text if not c.isspace()]
        pitch = cap * 1.32
        for i, ch in enumerate(chars):
            lp = _glyph_loops(ch, font)
            if not lp:
                continue
            A = np.concatenate(lp)
            cx = (A[:, 0].min() + A[:, 0].max()) / 2.0
            loops += [p - np.array([cx, i * pitch]) for p in lp]
    else:
        loops = list(_glyph_loops(text, font))
    if not loops:
        raise SignError('Diese Schrift hat für diesen Text keine Zeichen. Wähle eine andere Schriftart oder einen anderen Text.')
    cs = mf.CrossSection([p * k for p in loops], mf.FillRule.EvenOdd)
    cs = cs.simplify(min(0.02, size / 400.0))
    if cs.is_empty() or cs.area() <= 1e-6:
        raise SignError('Diese Schrift hat für diesen Text keine Zeichen. Wähle eine andere Schriftart oder einen anderen Text.')
    x0, y0, x1, y1 = cs.bounds()
    return cs.translate((-(x0 + x1) / 2.0, -(y0 + y1) / 2.0))


def _fill(cs):
    """Ohne Loecher: nur die aeusseren Umrisse."""
    outs = []
    for p in cs.to_polygons():
        P = np.asarray(p, dtype=np.float64)
        if float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])) > 0:
            outs.append(P)
    return mf.CrossSection(outs, mf.FillRule.Positive) if outs else cs


def _join(name):
    return {'round': mf.JoinType.Round, 'bevel': getattr(mf.JoinType, 'Bevel', mf.JoinType.Square), 'miter': mf.JoinType.Miter}[name]


def _extr(cs, z0, z1):
    return mf.Manifold.extrude(cs, z1 - z0).translate((0.0, 0.0, z0))


def edge_levels(kind, size, steps=None):
    """Obere Kante der Buchstaben in Stufen: [(Hoehe unter der Oberseite von, bis, Einzug)] von unten nach oben."""
    n = steps or (4 if kind == 'chamfer' else 6)
    out = []
    for j in range(n):
        a0, a1 = j / float(n), (j + 1) / float(n)
        if kind == 'chamfer':
            z0, z1, ins = size * (1 - a0), size * (1 - a1), size * (a0 + a1) / 2.0
        else:
            t0, t1 = a0 * math.pi / 2, a1 * math.pi / 2
            tm = (t0 + t1) / 2.0
            z0, z1, ins = size * (1 - math.sin(t0)), size * (1 - math.sin(t1)), size * (1 - math.cos(tm))
        out.append((z0, z1, ins))
    return out


def build(defn):
    """-> dict(parts=[(Nummer von oben, Farbe, Netz)] von unten nach oben, size=(Breite, Tiefe, Hoehe), letters=(Breite, Tiefe),
    notes=[Hinweise]). Das Schild liegt mit der Unterseite auf z = 0, die Mitte der Buchstaben ueber dem Ursprung."""
    d = norm(defn)
    notes = []
    letters = letters_section(d['text'], d['font'], d['size'], d['vertical'])
    lb = letters.bounds()
    lw, ld = lb[2] - lb[0], lb[3] - lb[1]
    layers = d['layers']
    secs = []
    for i, la in enumerate(layers):
        cs = letters
        if la['grow'] > 0:
            cs = letters.offset(la['grow'], _join(la['join']), 4.0 if la['join'] == 'miter' else 2.0, SEG)
        if la['solid']:
            cs = _fill(cs)
        secs.append(cs)
    # Loch fuer den Schluesselring: eine Lasche an der untersten Schicht, das Loch durch jede Schicht, die es erreicht
    if d['ring']:
        dia, side = d['ring_d'], d['ring_side']
        r = dia / 2.0 + RING_WALL
        bot = secs[-1]
        bb = bot.bounds()
        across = (bb[2] - bb[0]) if side == 'top' else (bb[3] - bb[1])
        lim = max(0.0, across / 2.0 - r)
        along = min(lim, max(-lim, d['ring_along']))
        if abs(along - d['ring_along']) > 1e-6:
            notes.append('Lage der Lasche auf %s mm begrenzt (sie bleibt an ihrer Seite).' % ('%.1f' % along).replace('.', ','))
        far = (bb[2] - bb[0]) + (bb[3] - bb[1]) + 50.0
        mid = ((bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0)
        if side == 'top':
            band = mf.CrossSection.square((2 * r, far)).translate((mid[0] + along - r, mid[1]))
            hit = bot ^ band
            reach = hit.bounds()[3] if not hit.is_empty() else bb[3]
            hc = (mid[0] + along, reach + RING_EDGE + dia / 2.0)
            tab = mf.CrossSection.square((2 * r, hc[1] - (reach - max(r, 2.0)))).translate((hc[0] - r, reach - max(r, 2.0)))
        else:
            sg = -1.0 if side == 'left' else 1.0
            band = mf.CrossSection.square((far, 2 * r)).translate((mid[0] if sg > 0 else mid[0] - far, mid[1] + along - r))
            hit = bot ^ band
            reach = (hit.bounds()[2] if sg > 0 else hit.bounds()[0]) if not hit.is_empty() else (bb[2] if sg > 0 else bb[0])
            hc = (reach + sg * (RING_EDGE + dia / 2.0), mid[1] + along)
            x_in = reach - sg * max(r, 2.0)
            tab = mf.CrossSection.square((abs(hc[0] - x_in), 2 * r)).translate((min(hc[0], x_in), hc[1] - r))
        ear = tab + mf.CrossSection.circle(r, SEG).translate(hc)
        hole = mf.CrossSection.circle(dia / 2.0, SEG).translate(hc)
        secs = [(cs + ear if i == len(secs) - 1 else cs) - hole for i, cs in enumerate(secs)]
        d['ring_along'] = along
    # von unten nach oben stapeln
    parts = []
    z = 0.0
    for i in range(len(layers) - 1, -1, -1):
        la, cs = layers[i], secs[i]
        h = la['height']
        if cs.is_empty():
            z += h
            continue
        if i == 0 and d['edge'] != 'none':
            e = min(d['edge_size'], max(0.0, h - 0.2))
            if e >= MIN_EDGE:
                M = _extr(cs, z, z + h - e)
                for z0, z1, ins in edge_levels(d['edge'], e):
                    c2 = cs.offset(-ins, mf.JoinType.Round, 2.0, 24)
                    if not c2.is_empty():
                        M = M + _extr(c2, z + h - z0 - 1e-4, z + h - z1)
                if e < d['edge_size'] - 1e-9:
                    notes.append('Die Buchstaben sind dünner: die Kante wird %s mm groß.' % ('%.2f' % e).replace('.', ','))
            else:
                M = _extr(cs, z, z + h)
        else:
            M = _extr(cs, z, z + h)
        parts.append((i, la['color'], M))
        z += h
    if not parts:
        raise SignError('Das Schild wäre leer.')
    pieces = len(parts[0][2].decompose())
    if pieces > 1:
        notes.append('Die unterste Schicht besteht aus %d Teilen - das Schild hält so nicht zusammen. Mach sie breiter oder '
                     'wähle „Ohne Löcher“.' % pieces)
    allb = [m.bounding_box() for _i, _c, m in parts]
    x0, y0 = min(b[0] for b in allb), min(b[1] for b in allb)
    x1, y1 = max(b[3] for b in allb), max(b[4] for b in allb)
    return dict(parts=parts, size=(x1 - x0, y1 - y0, z), letters=(lw, ld), notes=notes, defn=d)


def make_obj(defn=None, name='Text-Schild'):
    """Das Schild als Gruppe aus den Schichten (jede ein eigener Koerper in eigener Farbe), Unterseite auf z = 0, Mitte bei x = y = 0."""
    from . import hollow as hw
    from . import scene as sc
    res = build(defn or DEFAULT)
    kids = []
    for i, col, M in res['parts']:
        kids.append(sc.mesh_from_array(hw.arrays_of(M), col, '%s %d' % (name, i + 1)))
    g = sc.make_group(kids)
    if g is None:
        raise SignError('Das Schild ließ sich nicht aufbauen.')
    g.name = name
    # sign_off: wo die Mitte der Buchstaben von der Mitte der Gruppe aus liegt (eine Lasche verschiebt den Kasten)
    # als Text (JSON) abgelegt: Parameter muessen als Schluessel taugen (ein dict taugt nicht)
    g.params = dict(g.params or {}, sign=json.dumps(dict(res['defn'], _off=[-float(g.pos[0]), -float(g.pos[1])])))
    g.pos = [0.0, 0.0, g.pos[2]]                                 # Mitte der Gruppe ueber den Ursprung
    g.touch()
    return g, res


def is_sign(o):
    return o is not None and getattr(o, 'kind', None) == 'group' and isinstance((o.params or {}).get('sign'), str)


def get(o):
    """Einstellungen eines Schilds und die Lage der Buchstabenmitte gegenueber der Mitte der Gruppe. -> (dict, (x, y))"""
    try:
        d = json.loads(o.params['sign'])
    except Exception:   # noqa
        d = {}
    off = d.pop('_off', None) or (0.0, 0.0)
    return norm(d), (float(off[0]), float(off[1]))
