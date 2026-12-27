# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Mal-Anleitung als PDF (seit 0.150.0, Wunsch des Nutzers 2026-12-17): DIN A4, Seite 1 = ganzes Motiv mit Ausschnitten und
Farbliste, danach je Ausschnitt eine Seite: das Bild in Stiftfarben, je Stift ein Schild (Farbfeld + Nummer) nahe der Flaeche und
eine Linie zu jeder Flaeche dieser Farbe (mehrere nahe Flaechen derselben Farbe: bis zu drei Linien von einem Schild).

Seiten werden als Liste von Zeichenbefehlen (mm, Ursprung oben links) gebaut und dann als PDF geschrieben (eigener kleiner
Schreiber, Schrift Helvetica - kein Zusatzpaket) oder fuer die Vorschau mit PIL gemalt. Ohne Tk."""
import math
import zlib
import numpy as np
from . import colorplate as cp, paints, i18n

T = i18n.T

A4 = (210.0, 297.0)
MARGIN = 10.0
HEAD = 13.0                     # Kopfzeile (Titel)
FOOT = 7.0                      # Fusszeile
BAND = 17.0                     # Rand um das Bild fuer die Schilder
LBL_H = 6.4                     # Schildhoehe (mm)
CLUSTER_MM = 32.0               # Flaechen derselben Farbe, die so nah liegen (auf dem Papier), teilen sich ein Schild
CLUSTER_MAX = 3                 # hoechstens so viele Linien je Schild (Nutzer: "eine zweite oder dritte Linie")
PER_TILE = 34                   # Automatik: hoechstens so viele Schilder je Seite ...
MIN_SCALE = 1.0                 # ... und mindestens Originalgroesse
GRIDS = (1, 2, 4, 6, 9, 12, 16, 20)
CUT_R, CUT_MM2 = 0.5, 2.0       # vom Ausschnitt abgeschnittene Flaeche: erst ab dieser Dicke (halbe, mm) und Groesse ein Schild
DARK = (40, 40, 44)
PT = 25.4 / 72.0                # mm je Punkt


# ---------------------------------------------------------------- Seite
class Page:
    def __init__(self):
        self.ops = []

    def image(self, x, y, w, h, arr):
        self.ops.append(('img', x, y, w, h, np.ascontiguousarray(arr, dtype=np.uint8)))

    def line(self, x1, y1, x2, y2, lw=0.25, rgb=DARK):
        self.ops.append(('line', x1, y1, x2, y2, lw, tuple(rgb)))

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.2):
        self.ops.append(('rect', x, y, w, h, fill and tuple(fill), stroke and tuple(stroke), lw))

    def circle(self, x, y, r, fill=None, stroke=None, lw=0.2):
        self.ops.append(('circle', x, y, r, fill and tuple(fill), stroke and tuple(stroke), lw))

    def text(self, x, y, s, size=9.0, rgb=DARK, bold=False, align='l'):
        """y = Grundlinie (mm), size in Punkt, align l/c/r."""
        self.ops.append(('text', x, y, str(s), size, tuple(rgb), bold, align))


_FONTS = {}


def _font(bold, px):
    from .textgen import file_font
    key = (bold, int(round(px)))
    f = _FONTS.get(key)
    if f is None:
        f = _FONTS[key] = file_font(('arialbd.ttf' if bold else 'arial.ttf',), max(1, key[1]))
    return f


def text_w(s, size, bold=False):
    """Breite in mm (Arial hat dieselben Breiten wie Helvetica)."""
    f = _font(bold, 200)
    try:
        return f.getlength(s) / 200.0 * size * PT
    except AttributeError:
        return len(s) * 0.55 * size * PT


# ---------------------------------------------------------------- PDF
def _pdf_str(s):
    b = s.encode('cp1252', 'replace')
    return b'(' + b.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)') + b')'


def _c(rgb):
    return ' '.join('%.3f' % (v / 255.0) for v in rgb)


def write_pdf(pages, path, title='HoneyCAD'):
    k = 72.0 / 25.4
    H = A4[1]
    objs = []

    def add(b):
        objs.append(b)
        return len(objs)

    f1 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>')
    f2 = add(b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
    root_pages = add(b'')                                    # spaeter gefuellt
    kids = []
    for pg in pages:
        cs, xo = [], {}
        for op in pg.ops:
            kind = op[0]
            if kind == 'img':
                _, x, y, w, h, arr = op
                data = zlib.compress(arr.tobytes(), 6)
                n = add(b'<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 '
                        b'/Filter /FlateDecode /Length %d >>\nstream\n' % (arr.shape[1], arr.shape[0], len(data)) + data + b'\nendstream')
                name = 'Im%d' % (len(xo) + 1)
                xo[name] = n
                cs.append('q %.3f 0 0 %.3f %.3f %.3f cm /%s Do Q' % (w * k, h * k, x * k, (H - y - h) * k, name))
            elif kind == 'line':
                _, x1, y1, x2, y2, lw, rgb = op
                cs.append('%s RG %.3f w 1 J %.3f %.3f m %.3f %.3f l S' % (_c(rgb), lw * k, x1 * k, (H - y1) * k, x2 * k, (H - y2) * k))
            elif kind == 'rect':
                _, x, y, w, h, fill, stroke, lw = op
                if fill is None and stroke is None:
                    continue
                s = '%.3f %.3f %.3f %.3f re' % (x * k, (H - y - h) * k, w * k, h * k)
                cs.append(('%s rg ' % _c(fill) if fill else '') + ('%s RG %.3f w ' % (_c(stroke), lw * k) if stroke else '') + s +
                          (' B' if fill and stroke else ' f' if fill else ' S'))
            elif kind == 'circle':
                _, x, y, r, fill, stroke, lw = op
                c = 0.5523 * r
                X, Y = x * k, (H - y) * k
                R, C = r * k, c * k
                p = ('%.3f %.3f m %.3f %.3f %.3f %.3f %.3f %.3f c %.3f %.3f %.3f %.3f %.3f %.3f c '
                     '%.3f %.3f %.3f %.3f %.3f %.3f c %.3f %.3f %.3f %.3f %.3f %.3f c' % (
                         X + R, Y, X + R, Y + C, X + C, Y + R, X, Y + R, X - C, Y + R, X - R, Y + C, X - R, Y,
                         X - R, Y - C, X - C, Y - R, X, Y - R, X + C, Y - R, X + R, Y - C, X + R, Y))
                cs.append(('%s rg ' % _c(fill) if fill else '') + ('%s RG %.3f w ' % (_c(stroke), lw * k) if stroke else '') + p +
                          (' B' if fill and stroke else ' f' if fill else ' S'))
            elif kind == 'text':
                _, x, y, s, size, rgb, bold, align = op
                if align != 'l':
                    x -= text_w(s, size, bold) * (0.5 if align == 'c' else 1.0)
                cs.append(b'BT /F%d %.2f Tf %s rg %.3f %.3f Td '.decode() % (2 if bold else 1, size, _c(rgb), x * k, (H - y) * k))
                cs.append(_pdf_str(s).decode('latin-1') + ' Tj ET')
        stream = zlib.compress('\n'.join(cs).encode('latin-1'), 6)
        cn = add(b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(stream) + stream + b'\nendstream')
        xs = ''.join('/%s %d 0 R ' % (nm, n) for nm, n in xo.items())
        kids.append(add(('<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> '
                         '/XObject << %s>> >> /Contents %d 0 R >>' % (root_pages, A4[0] * k, A4[1] * k, f1, f2, xs, cn)).encode()))
    objs[root_pages - 1] = ('<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join('%d 0 R' % n for n in kids), len(kids))).encode()
    cat = add(('<< /Type /Catalog /Pages %d 0 R >>' % root_pages).encode())
    info = add(b'<< /Title ' + _pdf_str(title) + b' /Producer (HoneyCAD) >>')
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offs = []
    for i, b in enumerate(objs):
        offs.append(len(out))
        out += b'%d 0 obj\n' % (i + 1) + b + b'\nendobj\n'
    x = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objs) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offs)
    out += b'trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, cat, info, x)
    with open(path, 'wb') as f:
        f.write(bytes(out))


# ---------------------------------------------------------------- Vorschau (PIL)
def render(page, ppm=3.0):
    """Seite als PIL-Bild (ppm Pixel je mm)."""
    from PIL import Image, ImageDraw
    W, H = int(A4[0] * ppm), int(A4[1] * ppm)
    img = Image.new('RGB', (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(img)
    for op in page.ops:
        kind = op[0]
        if kind == 'img':
            _, x, y, w, h, arr = op
            im = Image.fromarray(arr).resize((max(1, int(round(w * ppm))), max(1, int(round(h * ppm)))), Image.LANCZOS)
            img.paste(im, (int(round(x * ppm)), int(round(y * ppm))))
        elif kind == 'line':
            _, x1, y1, x2, y2, lw, rgb = op
            dr.line([(x1 * ppm, y1 * ppm), (x2 * ppm, y2 * ppm)], fill=rgb, width=max(1, int(round(lw * ppm))))
        elif kind == 'rect':
            _, x, y, w, h, fill, stroke, lw = op
            dr.rectangle([x * ppm, y * ppm, (x + w) * ppm, (y + h) * ppm], fill=fill, outline=stroke,
                         width=max(1, int(round(lw * ppm))) if stroke else 0)
        elif kind == 'circle':
            _, x, y, r, fill, stroke, lw = op
            dr.ellipse([(x - r) * ppm, (y - r) * ppm, (x + r) * ppm, (y + r) * ppm], fill=fill, outline=stroke,
                       width=max(1, int(round(lw * ppm))) if stroke else 0)
        elif kind == 'text':
            _, x, y, s, size, rgb, bold, align = op
            dr.text((x * ppm, y * ppm), s, fill=rgb, font=_font(bold, size * PT * ppm * 1.0),
                    anchor={'l': 'ls', 'c': 'ms', 'r': 'rs'}[align])
    return img


# ---------------------------------------------------------------- Aufteilung
def _grid(n, fw, fh, aw, ah):
    """Beste Aufteilung in n Ausschnitte (Spalten, Zeilen, Massstab)."""
    best = None
    for c in range(1, n + 1):
        if n % c:
            continue
        r = n // c
        s = min(aw / (fw / c), ah / (fh / r))
        if best is None or s > best[2]:
            best = (c, r, s)
    return best


def plan(tv, regs, pages='auto'):
    """Ausschnitte: dict(cols, rows, scale, box (x0, y0, x1, y1) Welt-mm des Motivs)."""
    m = tv['idx'] != 0
    rows_, cols_ = np.nonzero(m.any(1))[0], np.nonzero(m.any(0))[0]
    ppm = tv['ppm']
    x0 = tv['x0'] + cols_[0] / ppm
    x1 = tv['x0'] + (cols_[-1] + 1) / ppm
    y1 = tv['y1'] - rows_[0] / ppm
    y0 = tv['y1'] - (rows_[-1] + 1) / ppm
    fw, fh = x1 - x0, y1 - y0
    aw, ah = A4[0] - 2 * MARGIN - 2 * BAND, A4[1] - 2 * MARGIN - HEAD - FOOT - 2 * BAND
    if pages != 'auto':
        c, r, s = _grid(max(1, int(pages)), fw, fh, aw, ah)
    else:
        for n in GRIDS:
            c, r, s = _grid(n, fw, fh, aw, ah)
            cnt = np.zeros((r, c), int)
            for g in regs:
                i = min(c - 1, max(0, int((g['anchor'][0] - x0) / fw * c)))
                j = min(r - 1, max(0, int((y1 - g['anchor'][1]) / fh * r)))
                cnt[j, i] += 1
            if s >= MIN_SCALE and cnt.max() / 1.6 <= PER_TILE:     # ~1,6 Flaechen je Schild (gemessen an Saitama)
                break
    return dict(cols=c, rows=r, scale=s, box=(x0, y0, x1, y1))


def tile_name(i, j):
    return '%s%d' % (chr(ord('A') + j), i + 1)


# ---------------------------------------------------------------- Schilder
def _clusters(regs, to_page):
    """Flaechen je Stift zu Gruppen: groesste zuerst, dazu die naechsten derselben Farbe im Umkreis (hoechstens CLUSTER_MAX)."""
    out = []
    by = {}
    for g in sorted(regs, key=lambda g: -g['area']):
        by.setdefault(g['paint'], []).append(g)
    for pid, gs in by.items():
        left = list(gs)
        while left:
            seed = left.pop(0)
            sp = to_page(seed['anchor'])
            near = sorted(((math.dist(sp, to_page(g['anchor'])), g) for g in left), key=lambda t: t[0])
            take = [g for d, g in near if d <= CLUSTER_MM][:CLUSTER_MAX - 1]
            for g in take:
                left.remove(g)
            out.append((pid, [seed] + take))
    return out


def _cross(a, b, c, d):
    def o(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def _edge_point(box, p):
    """Punkt auf dem Schildrand, der p am naechsten liegt."""
    x, y, w, h = box
    return (min(max(p[0], x), x + w), min(max(p[1], y), y + h))


def place_labels(pg, clusters, to_page, fig_mask, area, sizes):
    """Schilder in freie Stellen (nicht auf dem Motiv, nicht auf anderen Schildern), nah an ihren Flaechen, moeglichst ohne
    Kreuzungen. fig_mask(x, y) -> True auf dem Motiv (Seiten-mm, Feld 0,5 mm). area = (x0, y0, x1, y1) erlaubte Flaeche."""
    G = 0.5
    ax0, ay0, ax1, ay1 = area
    nx, ny = int((ax1 - ax0) / G), int((ay1 - ay0) / G)
    occ = fig_mask.astype(np.int32).copy()                      # 1 = Motiv, 2 = Schild
    lines, boxes, placed = [], [], []

    def free_sum(o):
        S = np.zeros((ny + 1, nx + 1), np.int64)
        S[1:, 1:] = (o > 0).cumsum(0).cumsum(1)
        return S

    order = sorted(clusters, key=lambda c: (-len(c[1]), -sum(g['area'] for g in c[1])))
    for pid, gs in order:
        w, h = sizes[pid]
        anchors = [to_page(g['anchor']) for g in gs]
        cx = sum(a[0] for a in anchors) / len(anchors)
        cy = sum(a[1] for a in anchors) / len(anchors)
        best = None
        for strict in (True, False):
            o = occ if strict else (occ >= 2).astype(np.int32)
            S = free_sum(o)
            found_r = None
            for r in np.arange(4.0, 200.0, 3.0):
                if found_r is not None and r > found_r + 9:
                    break
                for ang in np.arange(0, 360, 12 if r < 40 else 6):
                    bx = cx + r * math.cos(math.radians(ang)) - w / 2
                    by = cy + r * math.sin(math.radians(ang)) - h / 2
                    if bx < ax0 or by < ay0 or bx + w > ax1 or by + h > ay1:
                        continue
                    i0, j0 = int((bx - ax0) / G), int((by - ay0) / G)
                    i1, j1 = min(nx, int(math.ceil((bx + w - ax0) / G))), min(ny, int(math.ceil((by + h - ay0) / G)))
                    if S[j1, i1] - S[j0, i1] - S[j1, i0] + S[j0, i0]:
                        continue
                    box = (bx, by, w, h)
                    segs = [(_edge_point(box, a), a) for a in anchors]
                    cost = sum(math.dist(p, q) for p, q in segs)
                    for p, q in segs:
                        cost += 25.0 * sum(_cross(p, q, a, b) for a, b in lines)
                        for (ox, oy, ow, oh) in boxes:          # Linie durch ein anderes Schild
                            if _cross(p, q, (ox, oy), (ox + ow, oy + oh)) or _cross(p, q, (ox + ow, oy), (ox, oy + oh)):
                                cost += 40.0
                    if best is None or cost < best[0]:
                        best = (cost, box, segs)
                    if found_r is None:
                        found_r = r
            if best is not None:
                break
        if best is None:
            continue
        _, box, segs = best
        bx, by, w, h = box
        i0, j0 = max(0, int((bx - ax0) / G) - 2), max(0, int((by - ay0) / G) - 2)
        i1, j1 = min(nx, int(math.ceil((bx + w - ax0) / G)) + 2), min(ny, int(math.ceil((by + h - ay0) / G)) + 2)
        occ[j0:j1, i0:i1] = 2
        boxes.append(box)
        lines.extend(segs)
        placed.append((pid, box, segs))
    # erst alle Linien (weisser Rand, dann dunkel), dann Punkte und Schilder obenauf
    for pid, box, segs in placed:
        for p, q in segs:
            pg.line(p[0], p[1], q[0], q[1], 0.75, (255, 255, 255))
    for pid, box, segs in placed:
        for p, q in segs:
            pg.line(p[0], p[1], q[0], q[1], 0.25, DARK)
    for pid, box, segs in placed:
        for p, q in segs:
            pg.circle(q[0], q[1], 0.9, tuple(int(v) for v in cp.PAINT_RGB[pid]), (255, 255, 255), 0.35)
            pg.circle(q[0], q[1], 1.15, None, DARK, 0.2)
        _label(pg, pid, box)
    return len(placed)


def _label(pg, pid, box):
    x, y, w, h = box
    pg.rect(x, y, w, h, (255, 255, 255), DARK, 0.25)
    s = h - 2.0
    pg.rect(x + 1.0, y + 1.0, s, s, tuple(int(v) for v in cp.PAINT_RGB[pid]), DARK, 0.2)
    pg.text(x + 2.4 + s, y + h / 2 + 1.25, cp.PAINT_NUM[pid], 9.5, DARK, True)


def label_size(pid):
    return (2.4 + (LBL_H - 2.0) + text_w(cp.PAINT_NUM[pid], 9.5, True) + 1.4, LBL_H)


# ---------------------------------------------------------------- Seiten bauen
def _head(pg, title, right, n, total):
    pg.text(MARGIN, MARGIN + 6.0, title, 13, DARK, True)
    pg.text(A4[0] - MARGIN, MARGIN + 6.0, right, 9, DARK, False, 'r')
    pg.line(MARGIN, MARGIN + HEAD - 4.0, A4[0] - MARGIN, MARGIN + HEAD - 4.0, 0.3, (150, 150, 155))
    pg.text(MARGIN, A4[1] - MARGIN, T('HoneyCAD - Mal-Anleitung'), 7.5, (120, 120, 125))
    pg.text(A4[0] - MARGIN, A4[1] - MARGIN, T('Seite %d von %d') % (n, total), 7.5, (120, 120, 125), False, 'r')


def _crop(tv, pic, box):
    """Bildausschnitt fuer das Welt-Rechteck box = (x0, y0, x1, y1)."""
    ppm = tv['ppm']
    x0, y0, x1, y1 = box
    c0 = max(0, int(math.floor((x0 - tv['x0']) * ppm)))
    c1 = min(pic.shape[1], int(math.ceil((x1 - tv['x0']) * ppm)))
    r0 = max(0, int(math.floor((tv['y1'] - y1) * ppm)))
    r1 = min(pic.shape[0], int(math.ceil((tv['y1'] - y0) * ppm)))
    return pic[r0:r1, c0:c1], tv['idx'][r0:r1, c0:c1], (tv['x0'] + c0 / ppm, tv['y1'] - r0 / ppm)


def _tile_regions(tv, paint_of, box, min_mm2):
    """Flaechen, wie sie in EINEM Ausschnitt zu sehen sind (seit 0.151.2; Nutzer: „die farbe 615 ist eindeutig vorhanden … aber nirgendwo
    sieht man am rand die farbe oder die nummer“ - der gelbe Anzug ist eine Flaeche ueber alle Ausschnitte und hatte sein Schild nur auf
    der Seite, auf der seine Mitte liegt). Abgeschnittene Reste am Rand des Ausschnitts brauchen mehr Platz als ein Splitter."""
    _b, idx, (ox, oy) = _crop(tv, tv['idx'], box)
    ppm = tv['ppm']
    part = dict(idx=idx, colors=tv['colors'], ppm=ppm, x0=ox, y1=oy)
    H, W = idx.shape
    out = []
    for g in cp.regions(part, paint_of, min_mm2):
        r, c = g['px']
        cut = min(r, c, H - 1 - r, W - 1 - c) <= g['r'] * ppm + 2
        if not (cut and (g['r'] < CUT_R or g['area'] < CUT_MM2)):
            out.append(g)
    return out


def build(tv, paint_of, name, pages='auto', min_mm2=1.0, tv_hi=None):
    """-> (Seiten, Info dict(tiles, scale, labels, regions, skipped))."""
    regs = cp.regions(tv, paint_of, min_mm2)
    pl = plan(tv, regs, pages)
    c, r, scale = pl['cols'], pl['rows'], pl['scale']
    X0, Y0, X1, Y1 = pl['box']
    tw, th = (X1 - X0) / c, (Y1 - Y0) / r
    tvp = tv_hi or tv
    pic = cp.picture(tvp, paint_of)
    used = sorted(set(paint_of.values()), key=lambda i: int(cp.PAINT_NUM[i]))
    tiles = []
    for j in range(r):
        for i in range(c):
            tiles.append((i, j, (X0 + i * tw, Y1 - (j + 1) * th, X0 + (i + 1) * tw, Y1 - j * th)))
    where = {}
    if len(tiles) > 1:
        regs = []
        for i, j, box in tiles:
            for g in _tile_regions(tv, paint_of, box, min_mm2):
                g['tile'] = (i, j)
                regs.append(g)
                where.setdefault(g['paint'], set()).add((i, j))
    multi = len(tiles) > 1
    total = 1 + (len(tiles) if multi else 0)
    title = T('Mal-Anleitung: %s') % name
    pages_out = []
    # ---- Seite 1: Uebersicht + Farbliste (bei nur einem Ausschnitt: Bild mit Schildern + Farbliste)
    pg = Page()
    _head(pg, title, T('Stifte: %s') % T(paints.SET_NAME), 1, total)
    top = MARGIN + HEAD
    rows_leg = (len(used) + 1) // 2
    leg_h = 9.0 + rows_leg * 7.2 + 14.0
    aw = A4[0] - 2 * MARGIN - (0 if multi else 2 * BAND)
    ah = A4[1] - MARGIN - FOOT - top - leg_h - (0 if multi else 2 * BAND)
    s1 = min(aw / (X1 - X0), ah / (Y1 - Y0))
    pw, ph = (X1 - X0) * s1, (Y1 - Y0) * s1
    px = (A4[0] - pw) / 2
    py = top + (0 if multi else BAND) + (ah - ph) / 2
    img, idx, (ox, oy) = _crop(tvp, pic, (X0, Y0, X1, Y1))
    pg.image(px, py, pw, ph, img)
    labels = 0
    if multi:
        for i, j, (a, b, cc, d) in tiles:
            x, y = px + (a - X0) * s1, py + (Y1 - d) * s1
            pg.rect(x, y, (cc - a) * s1, (d - b) * s1, None, (30, 90, 200), 0.35)
            pg.rect(x + 1.0, y + 1.0, 7.0, 5.0, (30, 90, 200), None)
            pg.text(x + 4.5, y + 4.9, tile_name(i, j), 8.5, (255, 255, 255), True, 'c')
    else:
        labels += _tile_labels(pg, tvp, regs, (X0, Y0, X1, Y1), (px, py, s1), (MARGIN, top, A4[0] - MARGIN, A4[1] - MARGIN - FOOT - leg_h))
    _legend(pg, used, paint_of, tv, where, multi, A4[1] - MARGIN - FOOT - leg_h + 4.0, min_mm2)
    pages_out.append(pg)
    # ---- je Ausschnitt eine Seite
    if multi:
        for n, (i, j, box) in enumerate(tiles):
            pg = Page()
            _head(pg, T('%s - Ausschnitt %s') % (name, tile_name(i, j)), T('Maßstab %d %%') % round(scale * 100), n + 2, total)
            aw = A4[0] - 2 * MARGIN - 2 * BAND
            ah = A4[1] - 2 * MARGIN - HEAD - FOOT - 2 * BAND
            pw, ph = (box[2] - box[0]) * scale, (box[3] - box[1]) * scale
            px = (A4[0] - pw) / 2
            py = MARGIN + HEAD + BAND + (ah - ph) / 2
            img, _idx, _o = _crop(tvp, pic, box)
            pg.image(px, py, pw, ph, img)
            pg.rect(px, py, pw, ph, None, (190, 190, 195), 0.2)
            mine = [g for g in regs if g['tile'] == (i, j)]
            labels += _tile_labels(pg, tvp, mine, box, (px, py, scale),
                                   (MARGIN, MARGIN + HEAD, A4[0] - MARGIN, A4[1] - MARGIN - FOOT), all_regs=True)
            pages_out.append(pg)
    info = dict(tiles=len(tiles), cols=c, rows=r, scale=scale, labels=labels, regions=len(regs), pages=len(pages_out))
    return pages_out, info


def _tile_labels(pg, tv, regs, box, place, area, all_regs=False):
    """Schilder und Linien fuer die Flaechen regs im Bildausschnitt box (Welt), das auf der Seite bei place = (px, py, s) steht."""
    px, py, s = place
    X0, Y0, X1, Y1 = box

    def to_page(p):
        return (px + (p[0] - X0) * s, py + (Y1 - p[1]) * s)

    regs = [g for g in regs if X0 - 1e-6 <= g['anchor'][0] <= X1 + 1e-6 and Y0 - 1e-6 <= g['anchor'][1] <= Y1 + 1e-6]
    if not regs:
        return 0
    G = 0.5
    ax0, ay0, ax1, ay1 = area
    nx, ny = int((ax1 - ax0) / G), int((ay1 - ay0) / G)
    # Motiv-Maske im 0,5-mm-Raster der Seite
    ys = ay0 + (np.arange(ny) + 0.5) * G
    xs = ax0 + (np.arange(nx) + 0.5) * G
    wx = X0 + (xs - px) / s
    wy = Y1 - (ys - py) / s
    ppm = tv['ppm']
    ci = np.floor((wx - tv['x0']) * ppm).astype(int)
    ri = np.floor((tv['y1'] - wy) * ppm).astype(int)
    inx = (wx >= X0) & (wx <= X1) & (ci >= 0) & (ci < tv['idx'].shape[1])
    iny = (wy >= Y0) & (wy <= Y1) & (ri >= 0) & (ri < tv['idx'].shape[0])
    mask = np.zeros((ny, nx), bool)
    sub = tv['idx'][np.clip(ri, 0, tv['idx'].shape[0] - 1)][:, np.clip(ci, 0, tv['idx'].shape[1] - 1)] != 0
    mask[np.ix_(iny, inx)] = sub[np.ix_(iny, inx)]
    from scipy import ndimage
    mask = ndimage.binary_dilation(mask, iterations=2)          # 1 mm Abstand zum Motiv
    sizes = {pid: label_size(pid) for pid in set(g['paint'] for g in regs)}
    return place_labels(pg, _clusters(regs, to_page), to_page, mask, area, sizes)


def _tile_list(t, alle, room):
    """Ausschnitte einer Farbe als Text, hoechstens room mm breit (seit 0.186.3 - bei 9 Ausschnitten lief die Liste in den Namen):
    einzeln, sonst Reihen zusammengefasst (A1–A3), alle zusammen A1–C3"""
    full = ', '.join(tile_name(i, j) for i, j in t)
    if text_w(full, 7.5) <= room or not t:
        return full
    if len(t) == len(alle):
        return '%s–%s' % (tile_name(*t[0]), tile_name(*t[-1]))
    runs = []
    for i, j in t:
        if runs and runs[-1][1] == (i - 1, j):
            runs[-1][1] = (i, j)
        else:
            runs.append([(i, j), (i, j)])
    return ', '.join(tile_name(*a) if a == b else ('%s, %s' if b[0] - a[0] == 1 else '%s–%s') % (tile_name(*a), tile_name(*b)) for a, b in runs)


def _legend(pg, used, paint_of, tv, where, multi, y, min_mm2):
    total = sum(tv['area'].get(h, 0.0) for h in paint_of) or 1.0
    share = {}
    models = {}
    for h, i in paint_of.items():
        share[i] = share.get(i, 0.0) + tv['area'].get(h, 0.0)
        models.setdefault(i, []).append(h)
    pg.text(MARGIN, y, T('Farben (%d Stifte)') % len(used), 10, DARK, True)
    pg.text(A4[0] - MARGIN, y, T('Nachkaufen einzeln: %s - "Lose Stifte 600/700/800 Nummern"') % paints.SHOP, 7.5, (90, 90, 95), False, 'r')
    y += 3.0
    colw = (A4[0] - 2 * MARGIN) / 2
    half = (len(used) + 1) // 2
    alle = {t for v in where.values() for t in v}
    for k, pid in enumerate(used):
        x = MARGIN + (k // half) * colw
        yy = y + (k % half) * 7.2
        pg.rect(x, yy, 9.0, 5.6, tuple(int(v) for v in cp.PAINT_RGB[pid]), DARK, 0.2)
        pg.text(x + 11.0, yy + 4.2, cp.PAINT_NUM[pid], 9.5, DARK, True)
        pg.text(x + 19.5, yy + 4.2, cp.PAINT_NAME[pid], 8, DARK)
        a = 100.0 * share.get(pid, 0) / total
        info = ('%.0f %%' % a) if a >= 1 else ('%.1f %%' % a)
        if multi:
            t = sorted(where.get(pid, ()), key=lambda t: (t[1], t[0]))
            room = colw - 4.0 - 7.0 * len(models.get(pid, [])) - 19.5 - text_w(cp.PAINT_NAME[pid], 8) - text_w(info + '  ', 7.5) - 2.0
            info += '  ' + (_tile_list(t, alle, room) if t else '-')
        pg.text(x + colw - 4.0 - 7.0 * len(models.get(pid, [])), yy + 4.2, info, 7.5, (90, 90, 95), False, 'r')
        for m, h in enumerate(models.get(pid, [])):                 # Modellfarbe(n) dazu, klein
            pg.rect(x + colw - 4.0 - 7.0 * (m + 1) + 1.5, yy + 1.2, 4.5, 3.2, cp.hex_rgb(h), (150, 150, 155), 0.15)
    yy = y + half * 7.2 + 3.0
    pg.text(MARGIN, yy, T('Linie und Punkt zeigen auf die Fläche, die diese Farbe bekommt. Flächen unter %s mm² haben keine Linie '
            '(im Bild zu sehen). Kleine Kästchen rechts: Farbe im Modell.') % ('%g' % min_mm2), 7.0, (90, 90, 95))
