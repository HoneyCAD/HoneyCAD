# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""SVG-Import: Vektorgrafik -> flache 3D-Teile (extrudierte Flaechen).

load_svg(pfad) liest die Datei (Pfade mit allen Kurvenarten, Rechteck/Kreis/Ellipse/Polygon, Transformationen, Gruppen, CSS-Klassen,
fill/fill-rule, <use>) in Teile mit Namen (inkscape:label bzw. id), Fuellfarbe und Konturen (Millimeter, Y nach oben).
build_parts(doc, detail, hoehe, groesse) erzeugt daraus je Teil ein Dreiecksnetz: Kurven werden je nach "Detail" (1-12) in Strecken
zerlegt, Fuellregel (nonzero/evenodd) und Loecher beachtet (manifold3d CrossSection), dann extrudiert.
Nicht gefuellte Elemente (nur Linien/Striche), Text und Bilder werden ignoriert und gezaehlt."""
import math
import re
import xml.etree.ElementTree as ET

import numpy as np

PX_MM = 25.4 / 96.0
UNITS = {'mm': 1.0, 'cm': 10.0, 'in': 25.4, 'pt': 25.4 / 72.0, 'pc': 25.4 / 6.0, 'px': PX_MM, '': PX_MM}
SKIP_TAGS = {'defs', 'clippath', 'mask', 'symbol', 'pattern', 'marker', 'metadata', 'title', 'desc', 'style', 'script',
             'lineargradient', 'radialgradient', 'filter', 'namedview', 'sodipodi:namedview'}
NAMED = {'black': '#000000', 'white': '#ffffff', 'red': '#ff0000', 'green': '#008000', 'lime': '#00ff00', 'blue': '#0000ff',
         'yellow': '#ffff00', 'orange': '#ffa500', 'gray': '#808080', 'grey': '#808080', 'silver': '#c0c0c0', 'purple': '#800080',
         'pink': '#ffc0cb', 'brown': '#a52a2a', 'cyan': '#00ffff', 'aqua': '#00ffff', 'magenta': '#ff00ff', 'fuchsia': '#ff00ff',
         'navy': '#000080', 'teal': '#008080', 'maroon': '#800000', 'olive': '#808000', 'gold': '#ffd700', 'beige': '#f5f5dc',
         'darkgray': '#a9a9a9', 'lightgray': '#d3d3d3', 'darkred': '#8b0000', 'darkblue': '#00008b', 'darkgreen': '#006400',
         'coral': '#ff7f50', 'salmon': '#fa8072', 'khaki': '#f0e68c', 'ivory': '#fffff0', 'tan': '#d2b48c'}
AUTO_ID = re.compile(r'^(path|rect|circle|ellipse|polygon|polyline|line|g|use|svg|layer|ebene|shape|form)[-_x0-9a-f]*$|^_?\d+$',
                     re.I)
NUM = re.compile(r'[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?')


def _local(tag):
    return tag.rsplit('}', 1)[-1] if '}' in tag else tag


def _dec_id(s):
    """CorelDRAW/Illustrator kodieren Zeichen als _x0020_ (Leerzeichen) usw."""
    return re.sub(r'_x([0-9A-Fa-f]{4})_', lambda m: chr(int(m.group(1), 16)), s or '').strip()


# ------------------------------------------------------------------ Transformationen
IDENT = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def mmul(m, n):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + c * B, b * A + d * B, a * C + c * D, b * C + d * D, a * E + c * F + e, b * E + d * F + f)


def parse_transform(s):
    m = IDENT
    for name, args in re.findall(r'(\w+)\s*\(([^)]*)\)', s or ''):
        v = [float(x) for x in NUM.findall(args)]
        if name == 'matrix' and len(v) == 6:
            t = tuple(v)
        elif name == 'translate':
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0.0) if v else IDENT
        elif name == 'scale':
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0) if v else IDENT
        elif name == 'rotate' and v:
            a = math.radians(v[0])
            c, s = math.cos(a), math.sin(a)
            t = (c, s, -s, c, 0, 0)
            if len(v) >= 3:
                t = mmul(mmul((1, 0, 0, 1, v[1], v[2]), t), (1, 0, 0, 1, -v[1], -v[2]))
        elif name == 'skewX' and v:
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == 'skewY' and v:
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = mmul(m, t)
    return m


def apply(m, p):
    return (m[0] * p[0] + m[2] * p[1] + m[4], m[1] * p[0] + m[3] * p[1] + m[5])


# ------------------------------------------------------------------ Pfade
def _arc_to_cubics(p0, rx, ry, phi, fa, fs, p1):
    """SVG-Bogen (Endpunkt-Form) -> Liste von Kubik-Segmenten (c1, c2, p)."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-12 or ry < 1e-12:
        return [(p0, p1, p1)]
    cp, sp = math.cos(phi), math.sin(phi)
    dx, dy = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x1, y1 = cp * dx + sp * dy, -sp * dx + cp * dy
    lam = (x1 * x1) / (rx * rx) + (y1 * y1) / (ry * ry)
    if lam > 1:
        k = math.sqrt(lam)
        rx, ry = rx * k, ry * k
    num = rx * rx * ry * ry - rx * rx * y1 * y1 - ry * ry * x1 * x1
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    co = math.sqrt(max(0.0, num / den)) if den > 1e-18 else 0.0
    if fa == fs:
        co = -co
    cxp, cyp = co * rx * y1 / ry, -co * ry * x1 / rx
    cx = cp * cxp - sp * cyp + (p0[0] + p1[0]) / 2.0
    cy = sp * cxp + cp * cyp + (p0[1] + p1[1]) / 2.0

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    th1 = ang(1, 0, (x1 - cxp) / rx, (y1 - cyp) / ry)
    dth = ang((x1 - cxp) / rx, (y1 - cyp) / ry, (-x1 - cxp) / rx, (-y1 - cyp) / ry)
    if not fs and dth > 0:
        dth -= 2 * math.pi
    elif fs and dth < 0:
        dth += 2 * math.pi
    n = max(1, int(math.ceil(abs(dth) / (math.pi / 2) - 1e-9)))
    d = dth / n
    t = 4.0 / 3.0 * math.tan(d / 4.0)
    out = []
    a = th1

    def pt(a_):
        x, y = rx * math.cos(a_), ry * math.sin(a_)
        return (cp * x - sp * y + cx, sp * x + cp * y + cy)

    def dv(a_):
        x, y = -rx * math.sin(a_), ry * math.cos(a_)
        return (cp * x - sp * y, sp * x + cp * y)

    for i in range(n):
        pa, pb = pt(a), pt(a + d)
        da, db = dv(a), dv(a + d)
        c1 = (pa[0] + t * da[0], pa[1] + t * da[1])
        c2 = (pb[0] - t * db[0], pb[1] - t * db[1])
        out.append((c1, c2, pb if i < n - 1 else p1))
        a += d
    return out


class _Scan:
    def __init__(self, s):
        self.s, self.i = s, 0

    def ws(self):
        s = self.s
        while self.i < len(s) and s[self.i] in ' \t\r\n,':
            self.i += 1

    def cmd(self):
        self.ws()
        if self.i < len(self.s) and self.s[self.i].isalpha():
            c = self.s[self.i]
            self.i += 1
            return c
        return None

    def more(self):
        self.ws()
        return self.i < len(self.s) and not self.s[self.i].isalpha()

    def num(self):
        self.ws()
        m = NUM.match(self.s, self.i)
        if not m:
            raise ValueError('Zahl erwartet')
        self.i = m.end()
        return float(m.group(0))

    def flag(self):
        self.ws()
        c = self.s[self.i]
        self.i += 1
        return c == '1'


def parse_path(d, M):
    """Pfaddaten -> Teilpfade [(start, [('L', p) | ('C', c1, c2, p)], geschlossen)] in transformierten Koordinaten."""
    sc = _Scan(d or '')
    subs = []
    cur = start = (0.0, 0.0)
    segs = None
    last_c = None            # letzter Kontrollpunkt (S/T)
    last_q = None
    cmd = None

    def T(p):
        return apply(M, p)

    def begin(p):
        nonlocal segs, start, cur
        if segs is not None:
            subs.append((startT, segs, False))
        segs = []
        start = cur = p

    startT = (0.0, 0.0)
    while True:
        c = sc.cmd()
        if c is not None:
            cmd = c
            if c in 'Zz':
                if segs is not None:
                    subs.append((T(start), segs, True))
                    segs = None
                    cur = start
                last_c = last_q = None
                continue
        elif not sc.more():
            break
        if cmd is None:
            break
        rel = cmd.islower()
        k = cmd.upper()
        try:
            if k == 'M':
                x, y = sc.num(), sc.num()
                p = (cur[0] + x, cur[1] + y) if rel else (x, y)
                if segs is not None:
                    subs.append((startT, segs, False))
                segs = []
                start = cur = p
                startT = T(p)
                cmd = 'l' if rel else 'L'
                last_c = last_q = None
                continue
            if segs is None:
                segs = []
                startT = T(cur)
                start = cur
            if k == 'L':
                x, y = sc.num(), sc.num()
                p = (cur[0] + x, cur[1] + y) if rel else (x, y)
                segs.append(('L', T(p)))
                cur = p
                last_c = last_q = None
            elif k == 'H':
                x = sc.num()
                p = (cur[0] + x, cur[1]) if rel else (x, cur[1])
                segs.append(('L', T(p)))
                cur = p
                last_c = last_q = None
            elif k == 'V':
                y = sc.num()
                p = (cur[0], cur[1] + y) if rel else (cur[0], y)
                segs.append(('L', T(p)))
                cur = p
                last_c = last_q = None
            elif k == 'C':
                v = [sc.num() for _ in range(6)]
                if rel:
                    v = [v[i] + cur[i % 2] for i in range(6)]
                c1, c2, p = (v[0], v[1]), (v[2], v[3]), (v[4], v[5])
                segs.append(('C', T(c1), T(c2), T(p)))
                cur, last_c, last_q = p, c2, None
            elif k == 'S':
                v = [sc.num() for _ in range(4)]
                if rel:
                    v = [v[i] + cur[i % 2] for i in range(4)]
                c1 = (2 * cur[0] - last_c[0], 2 * cur[1] - last_c[1]) if last_c else cur
                c2, p = (v[0], v[1]), (v[2], v[3])
                segs.append(('C', T(c1), T(c2), T(p)))
                cur, last_c, last_q = p, c2, None
            elif k in 'QT':
                if k == 'Q':
                    v = [sc.num() for _ in range(4)]
                    if rel:
                        v = [v[i] + cur[i % 2] for i in range(4)]
                    q, p = (v[0], v[1]), (v[2], v[3])
                else:
                    v = [sc.num() for _ in range(2)]
                    if rel:
                        v = [v[0] + cur[0], v[1] + cur[1]]
                    q = (2 * cur[0] - last_q[0], 2 * cur[1] - last_q[1]) if last_q else cur
                    p = (v[0], v[1])
                c1 = (cur[0] + 2.0 / 3.0 * (q[0] - cur[0]), cur[1] + 2.0 / 3.0 * (q[1] - cur[1]))
                c2 = (p[0] + 2.0 / 3.0 * (q[0] - p[0]), p[1] + 2.0 / 3.0 * (q[1] - p[1]))
                segs.append(('C', T(c1), T(c2), T(p)))
                cur, last_q, last_c = p, q, None
            elif k == 'A':
                rx, ry, rot = sc.num(), sc.num(), sc.num()
                fa, fs = sc.flag(), sc.flag()
                x, y = sc.num(), sc.num()
                p = (cur[0] + x, cur[1] + y) if rel else (x, y)
                for c1, c2, pe in _arc_to_cubics(cur, rx, ry, math.radians(rot), fa, fs, p):
                    segs.append(('C', T(c1), T(c2), T(pe)))
                cur = p
                last_c = last_q = None
            else:
                break
        except (ValueError, IndexError, TypeError):
            break
    if segs is not None:
        subs.append((startT, segs, False))
    return subs


def _ellipse_subpath(cx, cy, rx, ry, M):
    k = 0.5522847498307936
    pts = [(cx + rx, cy), (cx, cy + ry), (cx - rx, cy), (cx, cy - ry)]
    segs = []
    prev = pts[0]
    for i in range(1, 5):
        p = pts[i % 4]
        # Viertelkreis von prev nach p
        if i == 1:
            c1, c2 = (cx + rx, cy + k * ry), (cx + k * rx, cy + ry)
        elif i == 2:
            c1, c2 = (cx - k * rx, cy + ry), (cx - rx, cy + k * ry)
        elif i == 3:
            c1, c2 = (cx - rx, cy - k * ry), (cx - k * rx, cy - ry)
        else:
            c1, c2 = (cx + k * rx, cy - ry), (cx + rx, cy - k * ry)
        segs.append(('C', apply(M, c1), apply(M, c2), apply(M, p)))
        prev = p
    return (apply(M, pts[0]), segs, True)


def _rect_subpaths(x, y, w, h, rx, ry, M):
    if rx <= 0 and ry <= 0:
        p = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        return [(apply(M, p[0]), [('L', apply(M, q)) for q in p[1:]], True)]
    rx = min(rx if rx > 0 else ry, w / 2.0)
    ry = min(ry if ry > 0 else rx, h / 2.0)
    d = ('M%g %g H%g A%g %g 0 0 1 %g %g V%g A%g %g 0 0 1 %g %g H%g A%g %g 0 0 1 %g %g V%g A%g %g 0 0 1 %g %gZ' % (
        x + rx, y, x + w - rx, rx, ry, x + w, y + ry, y + h - ry, rx, ry, x + w - rx, y + h, x + rx, rx, ry, x, y + h - ry,
        y + ry, rx, ry, x + rx, y))
    return parse_path(d, M)


# ------------------------------------------------------------------ Stil (CSS)
def _parse_css(text):
    rules = []
    text = re.sub(r'/\*.*?\*/', '', text or '', flags=re.S)
    text = re.sub(r'<!\[CDATA\[|\]\]>', '', text)
    for sel, body in re.findall(r'([^{}]+)\{([^}]*)\}', text):
        props = _parse_decl(body)
        for s in sel.split(','):
            s = s.strip()
            m = re.match(r'^([a-zA-Z][\w:-]*)?((?:\.[\w-]+)*)(#[\w-]+)?$', s)
            if m:
                rules.append(((m.group(1) or '').lower(), set(x for x in (m.group(2) or '').split('.') if x),
                              (m.group(3) or '')[1:], props))
    return rules


def _parse_decl(s):
    out = {}
    for part in (s or '').split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip().lower()] = v.strip()
    return out


def _color(v, doc_defs=None, depth=0):
    v = (v or '').strip()
    if not v or v == 'none' or v == 'transparent':
        return None
    low = v.lower()
    if low.startswith('url('):
        m = re.match(r'url\(\s*[\'"]?#([^)\'"]+)', v)
        if m and doc_defs is not None and depth < 3:
            g = doc_defs.get(m.group(1))
            if g is not None:
                href = g.get('{http://www.w3.org/1999/xlink}href') or g.get('href')
                for st in g.iter():
                    if _local(st.tag) == 'stop':
                        d = _parse_decl(st.get('style', ''))
                        return _color(d.get('stop-color') or st.get('stop-color') or '#808080', doc_defs, depth + 1)
                if href and href.startswith('#'):
                    h = doc_defs.get(href[1:])
                    if h is not None:
                        for st in h.iter():
                            if _local(st.tag) == 'stop':
                                d = _parse_decl(st.get('style', ''))
                                return _color(d.get('stop-color') or st.get('stop-color') or '#808080', doc_defs, depth + 1)
        return '#808080'
    if low == 'currentcolor':
        return '#000000'
    if low in NAMED:
        return NAMED[low]
    m = re.match(r'^#([0-9a-f]{3})$', low)
    if m:
        return '#' + ''.join(c * 2 for c in m.group(1))
    if re.match(r'^#[0-9a-f]{6}$', low):
        return low
    m = re.match(r'^rgb\(\s*([\d.]+)(%?)\s*,\s*([\d.]+)(%?)\s*,\s*([\d.]+)(%?)\s*\)$', low)
    if m:
        vals = []
        for g, pc in ((1, 2), (3, 4), (5, 6)):
            x = float(m.group(g))
            vals.append(int(round(x * 2.55)) if m.group(pc) else int(round(x)))
        return '#%02x%02x%02x' % tuple(max(0, min(255, c)) for c in vals)
    return '#808080'


def _len_mm(s, default=None, ref=None):
    if s is None:
        return default
    m = re.match(r'^\s*([-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?)\s*([a-zA-Z%]*)\s*$', s)
    if not m:
        return default
    v = float(m.group(1))
    u = m.group(2).lower()
    if u == '%':
        return v / 100.0 * ref if ref else default
    return v * UNITS.get(u, PX_MM)


class SvgDoc:
    def __init__(self):
        self.shapes = []          # dict(name, color, rule, subs)
        self.ignored = 0          # Elemente ohne Flaeche (nur Strich, Text, Bild ...)
        self.width_mm = None
        self.height_mm = None
        self.cache = {}


def _bbox_subs(subs):
    xs, ys = [], []
    for st, segs, _c in subs:
        xs.append(st[0]); ys.append(st[1])
        for s in segs:
            for p in s[1:]:
                xs.append(p[0]); ys.append(p[1])
    return xs, ys


def load_svg(path):
    tree = ET.parse(path)
    root = tree.getroot()
    doc = SvgDoc()
    css = []
    ids = {}
    for el in root.iter():
        if _local(el.tag).lower() == 'style' and el.text:
            css += _parse_css(el.text)
        i = el.get('id')
        if i:
            ids[i] = el
    vb = [float(x) for x in NUM.findall(root.get('viewBox') or '')]
    wmm = _len_mm(root.get('width'))
    hmm = _len_mm(root.get('height'))
    if len(vb) == 4 and vb[2] > 0 and vb[3] > 0:
        if wmm and hmm:
            u = min(wmm / vb[2], hmm / vb[3])
        elif wmm:
            u = wmm / vb[2]
        elif hmm:
            u = hmm / vb[3]
        else:
            u = PX_MM
        ox, oy = vb[0], vb[1]
        doc.width_mm, doc.height_mm = vb[2] * u, vb[3] * u
    else:
        u, ox, oy = PX_MM, 0.0, 0.0
    base = (u, 0.0, 0.0, -u, -ox * u, oy * u)          # Benutzereinheiten -> mm, Y nach oben
    counter = [0]
    names_used = {}

    def unique(n):
        k = names_used.get(n, 0)
        names_used[n] = k + 1
        return n if k == 0 else '%s %d' % (n, k + 1)

    def walk(el, M, inh, label, depth=0):
        tag = _local(el.tag).lower()
        if tag in SKIP_TAGS or depth > 40:
            return
        style = dict(inh)
        for k in ('fill', 'fill-rule', 'visibility', 'display'):
            if el.get(k) is not None:
                style[k] = el.get(k).strip()
        cls = set((el.get('class') or '').split())
        for t, cl, i, props in css:
            if (not t or t == tag) and cl <= cls and (not i or i == el.get('id')) and (t or cl or i):
                style.update(props)
        style.update(_parse_decl(el.get('style', '')))
        if style.get('display') == 'none':
            return
        Mt = mmul(M, parse_transform(el.get('transform')))
        own = el.get('{http://www.inkscape.org/namespaces/inkscape}label') or el.get('id') or ''
        own = _dec_id(own)
        nm = own if own and not AUTO_ID.match(own) else ''
        if tag == 'g' or tag == 'svg' or tag == 'a' or tag == 'switch':
            child_inh = {k: style[k] for k in ('fill', 'fill-rule', 'visibility') if k in style}
            for ch in el:
                walk(ch, Mt, child_inh, nm or label, depth + 1)
            return
        if tag == 'use':
            href = el.get('{http://www.w3.org/1999/xlink}href') or el.get('href') or ''
            tgt = ids.get(href[1:]) if href.startswith('#') else None
            if tgt is not None:
                tx, ty = _len_mm(el.get('x'), 0.0) / (u if u else 1) if False else float(el.get('x') or 0), float(el.get('y') or 0)
                child_inh = {k: style[k] for k in ('fill', 'fill-rule', 'visibility') if k in style}
                walk(tgt, mmul(Mt, (1, 0, 0, 1, tx, ty)), child_inh, nm or label, depth + 1)
            return
        subs = None
        try:
            if tag == 'path':
                subs = parse_path(el.get('d'), Mt)
            elif tag == 'rect':
                w, h = float(el.get('width') or 0), float(el.get('height') or 0)
                if w > 0 and h > 0:
                    subs = _rect_subpaths(float(el.get('x') or 0), float(el.get('y') or 0), w, h,
                                          float(el.get('rx') or 0), float(el.get('ry') or 0), Mt)
            elif tag == 'circle':
                r = float(el.get('r') or 0)
                if r > 0:
                    subs = [_ellipse_subpath(float(el.get('cx') or 0), float(el.get('cy') or 0), r, r, Mt)]
            elif tag == 'ellipse':
                rx, ry = float(el.get('rx') or 0), float(el.get('ry') or 0)
                if rx > 0 and ry > 0:
                    subs = [_ellipse_subpath(float(el.get('cx') or 0), float(el.get('cy') or 0), rx, ry, Mt)]
            elif tag in ('polygon', 'polyline'):
                v = [float(x) for x in NUM.findall(el.get('points') or '')]
                pts = [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]
                if len(pts) >= 3:
                    subs = [(apply(Mt, pts[0]), [('L', apply(Mt, p)) for p in pts[1:]], True)]
            elif tag in ('line', 'text', 'image', 'tspan', 'foreignobject'):
                doc.ignored += 1
                return
            else:
                return
        except ValueError:
            doc.ignored += 1
            return
        if not subs:
            return
        col = _color(style.get('fill', '#000000'), ids)
        if col is None or style.get('visibility') in ('hidden', 'collapse'):
            doc.ignored += 1                      # nur Strich / unsichtbar
            return
        counter[0] += 1
        name = nm or label or 'Form %d' % counter[0]
        rule = 'evenodd' if (style.get('fill-rule') or 'nonzero').strip() == 'evenodd' else 'nonzero'
        doc.shapes.append(dict(name=unique(name), color=col, rule=rule, subs=[s for s in subs if s[1]]))

    walk(root, base, {}, '')
    return doc


# ------------------------------------------------------------------ Flaechen / Netze
def _tol_rel(detail):
    d = max(1, min(12, int(detail)))
    return 3e-3 * (0.0667 ** ((d - 1) / 11.0))


def _flatten_cubic(p0, c1, c2, p1, tol, out, depth=0):
    # Flachheit: Abstand der Kontrollpunkte von der Sehne
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    if L < 1e-12:
        d1 = math.hypot(c1[0] - p0[0], c1[1] - p0[1])
        d2 = math.hypot(c2[0] - p0[0], c2[1] - p0[1])
    else:
        d1 = abs(dy * (c1[0] - p0[0]) - dx * (c1[1] - p0[1])) / L
        d2 = abs(dy * (c2[0] - p0[0]) - dx * (c2[1] - p0[1])) / L
    if max(d1, d2) <= tol or depth >= 14:
        out.append(p1)
        return
    m01 = ((p0[0] + c1[0]) / 2, (p0[1] + c1[1]) / 2)
    m12 = ((c1[0] + c2[0]) / 2, (c1[1] + c2[1]) / 2)
    m23 = ((c2[0] + p1[0]) / 2, (c2[1] + p1[1]) / 2)
    a = ((m01[0] + m12[0]) / 2, (m01[1] + m12[1]) / 2)
    b = ((m12[0] + m23[0]) / 2, (m12[1] + m23[1]) / 2)
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    _flatten_cubic(p0, m01, a, m, tol, out, depth + 1)
    _flatten_cubic(m, b, m23, p1, tol, out, depth + 1)


def flatten(subs, tol):
    """Teilpfade -> Liste von (N,2)-Feldern (geschlossene Konturen, mm)."""
    loops = []
    for st, segs, closed in subs:
        pts = [st]
        cur = st
        for s in segs:
            if s[0] == 'L':
                pts.append(s[1])
                cur = s[1]
            else:
                _flatten_cubic(cur, s[1], s[2], s[3], tol, pts)
                cur = s[3]
        if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
            pts.pop()
        if len(pts) >= 3:
            loops.append(np.asarray(pts, dtype=np.float64))
    return loops


def _diag(doc):
    xs, ys = [], []
    for sh in doc.shapes:
        x, y = _bbox_subs(sh['subs'])
        xs += x
        ys += y
    if not xs:
        return 0.0, None
    bb = (min(xs), min(ys), max(xs), max(ys))
    return math.hypot(bb[2] - bb[0], bb[3] - bb[1]), bb


def _loops_for(doc, detail):
    key = ('loops', int(detail))
    r = doc.cache.get(key)
    if r is None:
        diag, _bb = _diag(doc)
        tol = max(1e-6, diag * _tol_rel(detail))
        r = [flatten(sh['subs'], tol) for sh in doc.shapes]
        doc.cache[key] = r
    return r


def original_size(doc):
    """(Breite, Laenge) der gezeichneten Flaechen in mm (Huelle aller Konturen)."""
    loops = _loops_for(doc, 6)
    allp = [l for ls in loops for l in ls]
    if not allp:
        return 0.0, 0.0
    mn = np.min([l.min(0) for l in allp], axis=0)
    mx = np.max([l.max(0) for l in allp], axis=0)
    return float(mx[0] - mn[0]), float(mx[1] - mn[1])


def extrude_pieces(cs, height):
    """Manifold.extrude Stueck fuer Stueck (decompose: je ein Umriss mit seinen Loechern), dann vereinigt. Die ganze Flaeche
    auf einmal triangulierte manifold3d bei Inseln in Loechern stellenweise falsch: Dreiecke ueber einem Loch, darunter ein
    umgedrehter Boden - Volumen trotzdem richtig, aber im Bild ein duenner Film und Flimmern mit dem Teil im Loch (0.137.1,
    Frieren mit Profil test_01: 218 mm2 an den Beinen). Ausloeser: Dreiecke ohne Flaeche (3 Punkte, aus offset()) in den
    Linienzuegen; decompose() laesst sie weg. Kippt ein Stueck trotzdem (Punkte desselben Umrisses naeher als 1e-6 - die
    Triangulierung braucht "epsilon-gueltige" Linienzuege), wird es um 1 nm geoeffnet und geschlossen und neu extrudiert."""
    import manifold3d as m
    Mi = m.JoinType.Miter
    bodies = []
    for q in cs.decompose():                            # (baut die Linienzuege neu auf: ohne Dreiecke ohne Flaeche)
        b = m.Manifold.extrude(q, height)
        if _flipped(b, height):
            q2 = q.offset(-1e-6, Mi, 2.0).offset(2e-6, Mi, 2.0).offset(-1e-6, Mi, 2.0)   # (spitz: keine neuen Punkte)
            b2 = [m.Manifold.extrude(r, height) for r in q2.decompose()]
            if b2 and not any(_flipped(x, height) for x in b2):
                bodies.extend(b2)
                continue
        bodies.append(b)
    if not bodies:
        return m.Manifold()
    return bodies[0] if len(bodies) == 1 else m.Manifold.batch_boolean(bodies, m.OpType.Add)


def _flipped(body, height):
    """Liegen Dreiecke falsch herum (Boden nach oben, Deckel nach unten)? Bei richtiger Triangulierung nie."""
    mesh = body.to_mesh()
    t = np.asarray(mesh.tri_verts)
    if not len(t):
        return False
    A = np.asarray(mesh.vert_properties)[:, :3].astype(np.float64)[t]
    nz = (A[:, 1, 0] - A[:, 0, 0]) * (A[:, 2, 1] - A[:, 0, 1]) - (A[:, 1, 1] - A[:, 0, 1]) * (A[:, 2, 0] - A[:, 0, 0])
    zc = A[:, :, 2].mean(1)
    bad = ((zc < 0.5 * height) & (nz > 0)) | ((zc > 0.5 * height) & (nz < 0))
    return float(np.abs(nz[bad]).sum()) * 0.5 > 1e-9


def build_parts(doc, detail=6, height=1.0, size=None):
    """-> [(name, color, A)] mit A (n,3,3) float64 Dreiecken in mm, XY-Mitte der Huelle = (0,0), Z von 0 bis height.
    size = (Breite, Laenge) in mm (Standard: Originalgroesse)."""
    import manifold3d as m
    loops = _loops_for(doc, detail)
    allp = [l for ls in loops for l in ls]
    if not allp:
        return []
    mn = np.min([l.min(0) for l in allp], axis=0)
    mx = np.max([l.max(0) for l in allp], axis=0)
    w0, h0 = max(float(mx[0] - mn[0]), 1e-9), max(float(mx[1] - mn[1]), 1e-9)
    fx = (size[0] / w0) if size and size[0] > 0 else 1.0
    fy = (size[1] / h0) if size and size[1] > 0 else 1.0
    c = (mn + mx) / 2.0
    out = []
    height = max(1e-3, float(height))
    for sh, ls in zip(doc.shapes, loops):
        if not ls:
            continue
        pl = [np.column_stack([(l[:, 0] - c[0]) * fx, (l[:, 1] - c[1]) * fy]) for l in ls]
        rule = m.FillRule.EvenOdd if sh['rule'] == 'evenodd' else m.FillRule.NonZero
        cs = m.CrossSection(pl, rule)
        if cs.is_empty():
            continue
        mesh = extrude_pieces(cs, height).to_mesh()
        V = np.asarray(mesh.vert_properties)[:, :3].astype(np.float64)
        T = np.asarray(mesh.tri_verts)
        if len(T) == 0:
            continue
        out.append((sh['name'], sh['color'], V[T]))
    return out
