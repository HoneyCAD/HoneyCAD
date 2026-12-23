# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - Farbtest-Platte (0.3.0, ohne Tk).

Nutzer 2026-12-15: „Evtl können wir ja eine farbschablone erstellen zum testen. Dies kann man als option ja einfügen in der
menüleiste. Dann wird nicht das ausgewählte objekt farblich gedruckt, sondern wir erstellen passend zu den herstellern und farben die
wir im ams haben, eine farbtest platte im regenbogen stil. Kleine kacheln, farben logisch im wechsel. Die platte selbst kann ja
120mmx120mm groß sein. Dann könnte man das ganze besser auswerten statt eines normalen drucks. SO hätten wir einen standart.“

Aufbau: 120 x 120 mm, 12 x 12 Felder (Zeilen A-L von oben, Spalten 1-12 von links), Ecke oben links abgeschrägt (so liegt die
Platte richtig herum neben dem Druckplan). Alle Felder gleich hoch (Oberseite eben), dazwischen und am Rand Weiß.
  A-F  Regenbogen: 12 Farbtöne (Rot ... Pink) in 6 Stufen (pastell ... sehr dunkel) - der Planer wählt die Stapel wie bei jedem
       Objekt, die Platte zeigt also, was die eingelegten Filamente erreichen.
  G-J  feste Stapel je AMS-Platz: Spalte 1-8 = 1-8 Schichten des Filaments über der Unterlage (Deckkraft-Treppe; Weiß über Cyan,
       damit man sieht, wie schnell Weiß deckt), Spalte 9-12 = Paare in beiden Reihenfolgen, Mischungen aus allen drei Farben,
       Schichten im Wechsel und die reine Unterlage.
  K    Grautreppe (Weiß bis Dunkelgrau, der Planer wählt)
  L    Alltagsfarben: Haut, Braun, Rot, Gold, Oliv, Marine, Violett (der Planer wählt)
Bereiche: dict(name, color, area, top, cs[, stack]) wie mixer.regions_from_objects; stack = feste Filamentfolge (Index je Schicht
von oben, Länge N) - mixer.plan hält sie fest.
"""
import colorsys
import math

from . import mixer as mx

SIZE = 120.0          # mm (Nutzer: „120mmx120mm“)
COLS = ROWS = 12
MARGIN = 5.0          # Rand bis zum ersten Feld
GAP = 1.2             # weißer Steg zwischen den Feldern
CHAMFER = 7.0         # abgeschrägte Ecke oben links (Ausrichtung)
ROW_NAMES = 'ABCDEFGHIJKL'

HUES = (('Rot', 0), ('Orange', 30), ('Gelb', 60), ('Gelbgrün', 90), ('Grün', 120), ('Türkisgrün', 150), ('Cyan', 180),
        ('Himmelblau', 210), ('Blau', 240), ('Violett', 270), ('Magenta', 300), ('Pink', 330))
LEVELS = (('pastell', 0.25, 1.0), ('hell', 0.5, 1.0), ('kräftig', 1.0, 1.0), ('mittel', 1.0, 0.78), ('dunkel', 1.0, 0.55),
          ('sehr dunkel', 0.9, 0.35))
EVERYDAY = (('Haut hell', '#fce3d4'), ('Haut', '#f0c8a8'), ('Haut dunkel', '#c68a64'), ('Braun', '#7d5b46'),
            ('Dunkelbraun', '#524027'), ('Rot', '#c73434'), ('Dunkelrot', '#8a372f'), ('Orange', '#f08c28'),
            ('Gold', '#e0b040'), ('Oliv', '#6b7a3a'), ('Marineblau', '#283c78'), ('Violett', '#6a3c8c'))
# Spalten 9-12 der Zeilen G-J: feste Stapel aus Rollen (oben -> unten, je Stück Anzahl Schichten; '*' = Rest der Schichten)
EXTRA = (((('C', 4), ('M', '*')), (('M', 4), ('C', '*')), (('C', 4), ('Y', '*')), (('Y', 4), ('C', '*'))),
         ((('M', 4), ('Y', '*')), (('Y', 4), ('M', '*')), (('C', 3), ('M', 3), ('Y', '*')), (('Y', 3), ('M', 3), ('C', '*'))),
         ((('M', 3), ('Y', 3), ('C', '*')), 'alt:CMY', 'alt:CY', 'alt:MY'),
         ('alt:CM', 'alt:YM', 'base', 'fourth'))


def pitch():
    return (SIZE - 2 * MARGIN) / COLS


def cell_box(row, col):
    """(x0, y0, x1, y1) des Felds Zeile row (0 = A, oben), Spalte col (0 = 1, links)"""
    p = pitch()
    x0 = MARGIN + col * p + GAP / 2
    y1 = SIZE - MARGIN - row * p - GAP / 2
    return x0, y1 - (p - GAP), x0 + p - GAP, y1


def hsv_hex(h, s, v):
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, s, v)
    return mx.rgb_hex((r * 255, g * 255, b * 255))


def gray_hex(L):
    """neutrales Grau mit Helligkeit L* (sRGB)"""
    fy = (L + 16) / 116.0
    Y = fy ** 3 if fy > 6 / 29 else (fy - 4 / 29) * 3 * (6 / 29) ** 2
    lin = (Y, Y, Y)
    return mx.rgb_hex(mx.srgb_of(lin))


def _expand(spec, N):
    """Stückliste [(Rolle, Anzahl | '*')] -> Liste der Rollen (Länge N)"""
    fixed = sum(n for _r, n in spec if n != '*')
    out = []
    for r, n in spec:
        out += [r] * (max(0, N - fixed) if n == '*' else n)
    return (out + [spec[-1][0]] * N)[:N]


def stacks_for(fils, N, base):
    """Feste Stapel der Zeilen G-J: {(Zeile, Spalte): (Name, [Filament-Index je Schicht von oben])}"""
    roles = [f['role'] for f in fils]
    idx = {r: i for i, r in enumerate(roles)}
    base_role = roles[base]

    def ix(r):
        return idx.get(r, base)

    out = {}
    for k, f in enumerate(fils[:4]):                  # Zeilen G-J: Treppe je Steckplatz (Platz 5, 0.5.0: Feld J12 voll)
        row = 6 + k
        under = 'C' if f['role'] == base_role and 'C' in idx and base_role != 'C' else base_role
        for c in range(8):
            n = min(c + 1, N)
            st = [ix(f['role'])] * n + [ix(under)] * (N - n)
            name = '%s ×%d' % (f['role'], n) + ('/%s' % under if under != base_role else '')
            out[(row, c)] = (name, st)
    for r_ in range(4):                               # Spalten 9-12
        for c_ in range(4):
            spec = EXTRA[r_][c_]
            if spec == 'base':
                st = [base] * N
                name = '%s ×%d' % (base_role, N)
            elif spec == 'fourth':
                fourth = sorted((r for r in roles if r not in ('C', 'M', 'Y')), key=lambda r: r == base_role)
                fr = fourth[0] if fourth else base_role
                if fr == base_role:                   # 4. Filament ist die Unterlage: halb und halb über Cyan
                    st = [ix(fr)] * (N // 2) + [ix('C')] * (N - N // 2)
                    name = '%s%d C%d' % (fr, N // 2, N - N // 2)
                else:
                    st = [ix(fr)] * N
                    name = '%s ×%d' % (fr, N)
            elif isinstance(spec, str) and spec.startswith('alt:'):
                seq = spec[4:]
                st = [ix(seq[i % len(seq)]) for i in range(N)]
                name = ''.join(seq[i % len(seq)] for i in range(N))
            else:
                rl = _expand(spec, N)
                st = [ix(r) for r in rl]
                name = ' '.join('%s%d' % (r, n if n != '*' else max(0, N - sum(m for _q, m in spec if m != '*')))
                                for r, n in spec)
            out[(6 + r_, 8 + c_)] = (name, st)
    return out


_GEO = {}


def _geometry():
    """Feld-Quadrate und weißer Grund als manifold3d.CrossSection (einmal gerechnet)"""
    if 'g' in _GEO:
        return _GEO['g']
    import manifold3d as m3
    cells = {}
    for r in range(ROWS):
        for c in range(COLS):
            x0, y0, x1, y1 = cell_box(r, c)
            cells[(r, c)] = m3.CrossSection([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]])
    s, k = SIZE, CHAMFER
    outline = m3.CrossSection([[(0.0, 0.0), (s, 0.0), (s, s), (k, s), (0.0, s - k)]])
    allc = m3.CrossSection.batch_boolean(list(cells.values()), m3.OpType.Add)
    _GEO['g'] = (cells, outline - allc, outline)
    return _GEO['g']


def regions(fils, lh, h1, N, base_min, base=None, tr=None):
    """Bereiche der Platte für mixer.plan (Oberseite eben, genau so hoch, dass nichts erhöht werden muss) -> info wie
    mixer.regions_from_objects (regions, foot, cav, z0, box, parts) + 'cells' {Feld-Id: (x0, y0, x1, y1)}"""
    T = tr or (lambda s: s)
    if base is None:
        roles = [f['role'] for f in fils]
        base = roles.index('W') if 'W' in roles else max(range(len(fils)), key=lambda i: float(mx.lab_hex(fils[i]['hex'])[0]))
    B = 1 + max(0, int(math.ceil((base_min - h1) / lh - 1e-9)))
    top = mx.grid_top(N + B, h1, lh)
    opt = mx.optics(fils, lh)
    cells, ground, outline = _geometry()
    fixed = stacks_for(fils, N, base)
    out = []
    ids = {}
    for (r, c), cs in cells.items():
        fid = '%s%d' % (ROW_NAMES[r], c + 1)
        ids[fid] = cell_box(r, c)
        reg = dict(top=top, cs=cs, area=float(cs.area()), cell=fid)
        if r < 6:
            hn, hue = HUES[c]
            ln, s, v = LEVELS[r]
            reg.update(name='%s %s %s' % (fid, T(hn), T(ln)), color=hsv_hex(hue, s, v))
        elif (r, c) in fixed:
            nm, st = fixed[(r, c)]
            col = mx.rgb_hex(mx.srgb_of(mx.stack_lin(opt, st, base)))
            reg.update(name='%s %s' % (fid, nm), color=col, stack=list(st))
        elif r == 10:
            L = 95.0 - c * (95.0 - 28.0) / (COLS - 1)
            reg.update(name='%s %s L*%d' % (fid, T('Grau'), int(round(L))), color=gray_hex(L))
        else:
            nm, hx_ = EVERYDAY[c]
            reg.update(name='%s %s' % (fid, T(nm)), color=hx_)
        out.append(reg)
    out.append(dict(name=T('Weißer Grund'), color=fils[base]['hex'], top=top, cs=ground, area=float(ground.area()),
                    stack=[base] * N, cell=None))
    return dict(regions=out, foot=outline, cav=None, z0=0.0, box=((0.0, 0.0, 0.0), (SIZE, SIZE, top)), parts=[], cells=ids)
