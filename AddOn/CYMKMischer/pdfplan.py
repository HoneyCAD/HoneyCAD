# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""CYMK Mischer - Druckplan als PDF (DIN A4 hoch): Vorlage und Vorhersage, Einstellungen, AMS-Belegung, Farben mit Stapeln und
der Wechselplan je Druckschicht mit Bild. Vektorgrafik (Farbflaechen), geschrieben mit dem PDF-Schreiber von HoneyCAD
(hc.drawing.pdf_document - Schrift Helvetica, Zeichensatz cp1252)."""
import datetime
import math
import zlib

from . import mixer as mx

A4 = (210.0, 297.0)
MARGIN = 14.0


def _f(v):
    return ('%.3f' % v).rstrip('0').rstrip('.') or '0'


def _rgb(c):
    if isinstance(c, str):
        c = mx.hex_rgb(c)
    return ' '.join(_f(v / 255.0) for v in c)


def _esc(s):
    raw = str(s).encode('cp1252', 'replace').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
    return raw.decode('latin-1')


class Page:
    """Eine Seite; Koordinaten in mm, y von OBEN gemessen (wird beim Schreiben umgerechnet). Ausgabe als PDF-Datenstrom
    (content) oder als Bild (image, zum Ansehen und fuer die Tests)."""

    def __init__(self, title='CYMK Mischer', w=A4[0], h=A4[1]):
        self.w, self.h, self.title = w, h, title
        self.items = []

    def rect(self, x, y, w, h, fill=None, stroke=None, lw=0.2):
        self.items.append(('rect', x, y, w, h, fill, stroke, lw))

    def rings(self, rings, fill=None, stroke=None, lw=0.1):
        """Flaeche aus Ringen (Liste von [(x, y), ...] in mm, y von oben) - gerade-ungerade-Regel: Loecher bleiben frei"""
        rings = [r for r in rings if len(r) >= 3]
        if rings:
            self.items.append(('rings', rings, fill, stroke, lw))

    def line(self, pts, rgb=(0, 0, 0), lw=0.2):
        self.items.append(('line', list(pts), rgb, lw))

    def text(self, x, y, s, size=3.2, bold=False, rgb=(0, 0, 0), anchor='start'):
        from hc.drawing import text_width
        s = str(s)
        wd = text_width(s, size, bold)
        x = x - (0 if anchor == 'start' else (wd / 2 if anchor == 'middle' else wd))
        self.items.append(('text', x, y, s, size, bold, rgb))
        return wd

    def para(self, x, y, s, width, size=3.0, bold=False, rgb=(0, 0, 0), lead=1.35):
        """Text mit Zeilenumbruch -> y unter dem Absatz"""
        from hc.drawing import text_width
        for raw in str(s).split('\n'):
            line = ''
            for word in raw.split(' '):
                t = (line + ' ' + word) if line else word
                if line and text_width(t, size, bold) > width:
                    self.text(x, y, line, size, bold, rgb)
                    y += size * lead
                    line = word
                else:
                    line = t
            self.text(x, y, line, size, bold, rgb)
            y += size * lead
        return y

    # ---------------------------------------------------------- PDF
    def content(self):
        H = self.h
        o = ['q', '2.834646 0 0 2.834646 0 0 cm', '1 J 1 j']

        def paint(path, fill, stroke, lw, evenodd=False):
            if fill is not None:
                o.append('%s rg' % _rgb(fill))
            if stroke is not None:
                o.append('%s RG %s w' % (_rgb(stroke), _f(lw)))
            o.append(path)
            if fill is not None and stroke is not None:
                o.append('B*' if evenodd else 'B')
            elif fill is not None:
                o.append('f*' if evenodd else 'f')
            else:
                o.append('S')

        for it in self.items:
            k = it[0]
            if k == 'rect':
                _, x, y, w, h, fill, stroke, lw = it
                paint('%s %s %s %s re' % (_f(x), _f(H - y - h), _f(w), _f(h)), fill, stroke, lw)
            elif k == 'rings':
                _, rings, fill, stroke, lw = it
                path = '\n'.join(' '.join('%s %s %s' % (_f(x), _f(H - y), 'm' if i == 0 else 'l') for i, (x, y) in enumerate(r)) + ' h'
                                 for r in rings)
                paint(path, fill, stroke, lw, evenodd=True)
            elif k == 'line':
                _, pts, rgb, lw = it
                o.append('%s RG %s w %s S' % (_rgb(rgb), _f(lw), ' '.join('%s %s %s' % (_f(x), _f(H - y), 'm' if i == 0 else 'l')
                                                                          for i, (x, y) in enumerate(pts))))
            else:
                _, x, y, s, size, bold, rgb = it
                o.append('BT /F%d %s Tf %s rg 1 0 0 1 %s %s Tm (%s) Tj ET' % (2 if bold else 1, _f(size), _rgb(rgb), _f(x),
                                                                              _f(H - y), _esc(s)))
        o.append('Q')
        return zlib.compress('\n'.join(o).encode('latin-1', 'replace'), 6)

    # ---------------------------------------------------------- Bild
    def image(self, dpi=100):
        from PIL import Image, ImageDraw, ImageFont
        k = dpi / 25.4
        im = Image.new('RGB', (int(round(self.w * k)), int(round(self.h * k))), 'white')
        dr = ImageDraw.Draw(im)
        fonts = {}

        def col(c):
            return mx.hex_rgb(c) if isinstance(c, str) else tuple(int(v) for v in c)

        def font(size, bold):
            key = (max(4, int(round(size * k))), bold)
            if key not in fonts:
                try:
                    fonts[key] = ImageFont.truetype('arialbd.ttf' if bold else 'arial.ttf', key[0])
                except Exception:   # noqa
                    fonts[key] = ImageFont.load_default()
            return fonts[key]

        for it in self.items:
            kind = it[0]
            if kind == 'rect':
                _, x, y, w, h, fill, stroke, lw = it
                dr.rectangle([x * k, y * k, (x + w) * k, (y + h) * k], fill=col(fill) if fill is not None else None,
                             outline=col(stroke) if stroke is not None else None, width=max(1, int(round(lw * k))))
            elif kind == 'rings':
                _, rings, fill, stroke, lw = it
                if fill is None:
                    continue
                xs = [v[0] for r in rings for v in r]
                ys = [v[1] for r in rings for v in r]
                x0, y0 = int(min(xs) * k) - 1, int(min(ys) * k) - 1
                x1, y1 = int(max(xs) * k) + 2, int(max(ys) * k) + 2
                if x1 - x0 < 1 or y1 - y0 < 1:
                    continue
                mask = Image.new('1', (x1 - x0, y1 - y0), 0)
                for r in rings:                                  # gerade-ungerade: jeder Ring kehrt die Maske um
                    m2 = Image.new('1', mask.size, 0)
                    ImageDraw.Draw(m2).polygon([(px * k - x0, py * k - y0) for px, py in r], fill=1)
                    from PIL import ImageChops
                    mask = ImageChops.logical_xor(mask, m2)
                im.paste(col(fill), (x0, y0, x1, y1), mask)
            elif kind == 'line':
                _, pts, rgb, lw = it
                dr.line([(px * k, py * k) for px, py in pts], fill=col(rgb), width=max(1, int(round(lw * k))))
            else:
                _, x, y, s, size, bold, rgb = it
                try:
                    dr.text((x * k, y * k), s, fill=col(rgb), font=font(size, bold), anchor='ls')
                except Exception:   # noqa
                    dr.text((x * k, y * k - size * k), s, fill=col(rgb), font=font(size, bold))
        return im


# ------------------------------------------------------------------ Bilder der Bereiche
def _fit(foot_box, x, y, w, h):
    (x0, y0), (x1, y1) = foot_box
    s = min(w / max(x1 - x0, 1e-6), h / max(y1 - y0, 1e-6))
    ox = x + (w - (x1 - x0) * s) / 2
    oy = y + (h - (y1 - y0) * s) / 2
    return lambda px, py: (ox + (px - x0) * s, oy + (y1 - py) * s)        # Welt-y nach oben -> Seite y nach unten


def _poly_cache(regions, tol):
    out = []
    for r in regions:
        cs = r['cs'].simplify(tol) if tol > 0 else r['cs']
        out.append([[(float(a), float(b)) for a, b in ring] for ring in cs.to_polygons()])
    return out


def draw_regions(pg, polys, colors, box, x, y, w, h, frame=True):
    tf = _fit(box, x, y, w, h)
    if frame:
        pg.rect(x, y, w, h, fill=(255, 255, 255), stroke=(200, 200, 200), lw=0.2)
    for rings, col in zip(polys, colors):
        if col is None:
            continue
        pg.rings([[tf(px, py) for px, py in ring] for ring in rings], fill=col)


def chips(pg, x, y, roles_hex, size=3.2, gap=0.6):
    """kleine Farbquadrate nebeneinander (Stapel von oben) -> Ende x"""
    for hx in roles_hex:
        pg.rect(x, y - size + 0.4, size, size, fill=hx, stroke=(120, 120, 120), lw=0.1)
        x += size + gap
    return x


# ------------------------------------------------------------------ Dokument
def _ranges(zs):
    """[54, 55, 56, 62, 63] -> '54–56, 62–63'"""
    out, start, prev = [], None, None
    for z in sorted(zs) + [None]:
        if start is None:
            start = prev = z
        elif z is not None and z == prev + 1:
            prev = z
        else:
            out.append('%d' % start if start == prev else '%d–%d' % (start, prev))
            start = prev = z
    return ', '.join(out)


def _de(v):
    return ('%.1f' % v).replace('.', ',')


def _mm(v, d=2):
    return ('%.*f' % (d, v)).replace('.', ',')


def build(data, tr=None):
    """data: dict(name, plan, regions, fils, settings dict(nozzle, lh, h1, set_label, N, lam, flat, base_min),
    before (Wechsel, Filamente), version, addon_version) -> Liste der Seiten"""
    T = tr or (lambda s: s)
    p, regions, fils = data['plan'], data['regions'], data['fils']
    st = data['settings']
    xs = [b for r in regions for ring in r['cs'].to_polygons() for b in ring]
    if xs:
        bx = ([min(v[0] for v in xs), min(v[1] for v in xs)], [max(v[0] for v in xs), max(v[1] for v in xs)])
    else:
        bx = ([0, 0], [1, 1])
    big = _poly_cache(regions, 0.05)
    small = _poly_cache(regions, 0.25)
    title = T('CYMK Mischer – Druckplan')
    pages = []
    W = A4[0] - 2 * MARGIN
    # ---------------------------------------------------------- Seite 1
    pg = Page(title)
    y = MARGIN + 6
    pg.text(MARGIN, y, title, 6.0, bold=True)
    y += 6
    pg.text(MARGIN, y, '%s  ·  %s  ·  HoneyCAD %s  ·  %s %s (%s)' % (
        data.get('name') or T('Objekt'), datetime.date.today().strftime('%d.%m.%Y'), data.get('version', ''),
        T('CYMK Mischer'), data.get('addon_version', ''), T('experimentell')), 3.0, rgb=(90, 90, 90))
    y += 5
    bw = (W - 6) / 2
    pg.text(MARGIN, y + 3, T('Vorlage (Farben des Objekts)'), 3.2, bold=True)
    pg.text(MARGIN + bw + 6, y + 3, T('Vorhersage (so soll es gedruckt aussehen)'), 3.2, bold=True)
    y += 5
    draw_regions(pg, big, [r['color'] for r in regions], bx, MARGIN, y, bw, bw)
    draw_regions(pg, big, p.pred, bx, MARGIN + bw + 6, y, bw, bw)
    y += bw + 7
    col2 = MARGIN + W / 2 + 3
    y0 = y
    pg.text(MARGIN, y, T('Drucker und Einstellungen'), 3.6, bold=True)
    y += 5.5
    lines = [
        (T('Düse'), '%s mm' % _mm(st['nozzle'], 2)),
        (T('Schichthöhe'), '%s mm' % _mm(p.lh, 2)),
        (T('Erste Schicht'), '%s mm' % _mm(p.h1, 2)),
        (T('Filament'), st.get('set_label', '')),
        (T('Farbschichten je Bereich'), '%d  (%s mm)' % (p.N, _mm(p.N * p.lh, 2))),
        (T('Unterlage'), fils[p.base]['name'] + (T(', darunter %s') % T(mx.ROLE_DE[fils[p.low]['role']]) if p.z_low else '')),
        (T('Oberseite'), T('eben') if p.flat else T('Höhen wie das Objekt')),
        (T('Gesamthöhe'), '%s mm  ·  %d %s' % (_mm(p.height, 2), p.Z, T('Schichten'))),
    ]
    if p.raise_n:
        lines.append((T('Erhöht um'), '%s mm' % _mm(p.raise_mm, 2)))
    for k, v in lines:
        pg.text(MARGIN, y, k, 3.0, rgb=(80, 80, 80))
        pg.text(MARGIN + 46, y, v, 3.0)
        y += 4.4
    yl = y
    y = y0
    pg.text(col2, y, T('AMS-Belegung'), 3.6, bold=True)
    pg.text(col2 + 30, y, T('Steckplatz = Filament-Nr. in Bambu Studio'), 2.6, rgb=(90, 90, 90))
    y += 5.5
    for f in fils:
        pg.rect(col2, y - 3.6, 6, 4.6, fill=f['hex'], stroke=(90, 90, 90), lw=0.15)
        pg.text(col2 + 8, y, '%d  %s' % (f['slot'], T(mx.ROLE_DE[f['role']])), 3.2, bold=True)
        pg.text(col2 + 34, y, '%s' % f['name'], 2.8)
        y += 3.6
        pg.text(col2 + 34, y, '%s  ·  TD %s%s' % (f['hex'], _mm(f['td'], 1), ('  (' + T('Schätzwert') + ')') if f.get('est') else ''),
                2.6, rgb=(90, 90, 90))
        y += 4.6
    y = max(y, yl) + 3
    sw = data.get('before') or (0, 0)
    g0, g1 = mx.G_PER_SWAP
    pg.text(MARGIN, y, T('Filamentwechsel (Schätzung): %d') % p.swaps, 3.6, bold=True)
    y += 4.6
    pg.text(MARGIN, y, T('vorher mit einem Filament je Farbe: %d Wechsel, %d Filamente (bei Standard-Schichthöhe)')
            % (sw[0], sw[1]), 3.0, rgb=(80, 80, 80))
    y += 4.6
    pg.text(MARGIN, y, T('Spülabfall etwa %s–%s g  ·  mittlere Farbabweichung dE %s (größte %s)')
            % (_mm(p.swaps * g0, 0), _mm(p.swaps * g1, 0), _de(p.de_mean), _de(p.de_max)), 3.0)
    y += 7
    pg.text(MARGIN, y, T('So druckst du es mit Bambu Studio'), 3.6, bold=True)
    y += 5
    steps = [
        T('1. AMS bestücken wie oben (Steckplatz 1–%d). In Bambu Studio „Filamentliste vom AMS synchronisieren“ wählen und '
          '„Überschreiben“ – dann ist Filament 1–%d genau Steckplatz 1–%d.') % ((len(fils),) * 3),
        T('2. In HoneyCAD das Ergebnis auswählen, „Datei > Export als 3MF“, in Bambu Studio importieren. Die Teile tragen schon '
          'die Filamentnummer ihres Steckplatzes.'),
        T('3. Schichthöhe %s mm und erste Schicht %s mm einstellen – genau diese Werte, sonst verrutschen die Farbschichten. '
          'Keine variable Schichthöhe.') % (_mm(p.lh, 2), _mm(p.h1, 2)),
        # 0.2.0 (Recherche nach dem Testdruck des Nutzers): Standardprofil 0,08 mm hat 15 % Füllung - unter dicken Teilen läge
        # dann Gitter statt massivem Weiß unter der durchscheinenden Farbe; Bambus „Obere/Untere Farbschichten“ wirken nur auf
        # Bemaltes, würden dort aber bis zu 9 Schichten tief durchfärben
        T('4. Fülldichte 100 % einstellen – sonst liegt unter den Farbschichten Gitter statt massivem Weiß. '
          'Am Objekt nichts bemalen: „Obere/Untere Farbschichten“ färben bemalte Flächen bis zu 9 Schichten tief durch.'),
        T('5. Nach dem Slicen in der Vorschau „Filament“ die Stapel prüfen; die Zahl der Wechsel steht in der Übersicht.'),
    ]
    for s in steps:
        y = pg.para(MARGIN, y, s, W, 2.9)
        y += 0.6
    warn = [w for w in p.warnings]
    if warn:
        y += 2
        pg.text(MARGIN, y, T('Hinweise'), 3.6, bold=True)
        y += 5
        for w in warn:
            y = pg.para(MARGIN, y, mx.warning_text(w, T), W, 2.9, rgb=(170, 60, 0) if w[0] == 'warn' else (60, 60, 60))
            y += 0.6
    pg.text(A4[0] / 2, A4[1] - 8, T('Seite %d') % 1, 2.6, rgb=(120, 120, 120), anchor='middle')
    pages.append(pg)
    plate = data.get('plate')
    if plate:                                     # Farbtest-Platte (0.3.0): Vorhersage groß mit Feldnamen zum Vergleichen
        pg = Page(title)
        y = MARGIN + 6
        pg.text(MARGIN, y, T('Farbtafel: Vorhersage mit Feldnamen'), 5.0, bold=True)
        y += 5
        for s in (T('So prüfst du die Platte: bei Tageslicht auf weißes Papier legen, die abgeschrägte Ecke oben links, und Feld '
                    'für Feld mit diesem Bild vergleichen.'),
                  T('A–F Regenbogen (12 Farbtöne in 6 Stufen), K Grautreppe, L Alltagsfarben: der Mischer wählt die Stapel. G–J '
                    'feste Stapel je AMS-Platz: Spalte 1–8 = 1–8 Schichten über Weiß (Weiß über Cyan), 9–12 Paare, Mischungen, '
                    'Schichten im Wechsel und die Unterlage (Name = Stapel von oben).'),
                  T('Weicht ein Filament deutlich ab (vor allem in seiner Treppe G–J), im Mischer seine Farbe oder TD anpassen.')):
            y = pg.para(MARGIN, y, s, W, 2.9)
            y += 0.8
        y += 2
        side = min(W, A4[1] - y - 16)
        x = MARGIN + (W - side) / 2
        draw_regions(pg, big, p.pred, bx, x, y, side, side)
        tf = _fit(bx, x, y, side, side)
        cells = plate.get('cells') or {}
        for i, r in enumerate(regions):
            cid = r.get('cell')
            if not cid or cid not in cells:
                continue
            x0, y0, x1, y1 = cells[cid]
            ax, ay = tf((x0 + x1) / 2.0, (y0 + y1) / 2.0)
            dark = float(mx.lab_hex(p.pred[i])[0]) < 55
            rgb = (255, 255, 255) if dark else (35, 35, 35)
            sub = r['name'][len(cid):].strip() if r.get('stack') is not None else ''
            pg.text(ax, ay + (0.2 if sub else 1.0), cid, 2.6, bold=True, rgb=rgb, anchor='middle')
            if sub:
                pg.text(ax, ay + 3.0, sub.replace(' ', ''), 1.7, rgb=rgb, anchor='middle')
        pg.text(A4[0] / 2, A4[1] - 8, T('Farbtafel'), 2.6, rgb=(120, 120, 120), anchor='middle')
        pages.append(pg)
    # ---------------------------------------------------------- Seite 2: Farben
    rows = list(range(len(regions)))
    per = 30
    for start in range(0, max(1, len(rows)), per):
        pg = Page(title)
        y = MARGIN + 6
        pg.text(MARGIN, y, T('Farben und Schichtstapel'), 5.0, bold=True)
        y += 5
        pg.para(MARGIN, y, T('Je Bereich: Farbe der Vorlage, vorhergesagte Druckfarbe, Abweichung dE (CIEDE2000; unter 3 kaum '
                             'sichtbar, über 10 deutlich) und der Stapel der Farbschichten von oben nach unten (darunter %s).')
                % fils[p.base]['name'], W, 2.8, rgb=(80, 80, 80))
        y += 9
        cols = [(MARGIN, T('Nr.')), (MARGIN + 9, T('Bereich')), (MARGIN + 60, T('Vorlage')), (MARGIN + 84, T('Druck')),
                (MARGIN + 108, 'dE'), (MARGIN + 120, T('Stapel (oben > unten)')), (MARGIN + 170, T('Oberkante'))]
        for x, s in cols:
            pg.text(x, y, s, 2.9, bold=True)
        y += 1.5
        pg.line([(MARGIN, y), (MARGIN + W, y)], (150, 150, 150), 0.2)
        y += 5
        for i in rows[start:start + per]:
            r = regions[i]
            pg.text(MARGIN, y, '%d' % (i + 1), 2.9)
            nm = r['name'] if len(r['name']) <= 30 else r['name'][:29] + '…'
            pg.text(MARGIN + 9, y, nm, 2.9)
            pg.rect(MARGIN + 60, y - 3.4, 6, 4.2, fill=r['color'], stroke=(90, 90, 90), lw=0.1)
            pg.text(MARGIN + 67, y, r['color'], 2.3, rgb=(90, 90, 90))
            pg.rect(MARGIN + 84, y - 3.4, 6, 4.2, fill=p.pred[i], stroke=(90, 90, 90), lw=0.1)
            pg.text(MARGIN + 91, y, p.pred[i], 2.3, rgb=(90, 90, 90))
            pg.text(MARGIN + 108, y, _de(p.de[i]), 2.9, rgb=(170, 60, 0) if p.de[i] > 10 else (0, 0, 0))
            chips(pg, MARGIN + 120, y, [fils[f]['hex'] for f in p.stacks[i]], 3.6, 0.5)
            pg.text(MARGIN + 120, y + 3.2, ' '.join(fils[f]['role'] for f in p.stacks[i]), 2.2, rgb=(90, 90, 90))
            pg.text(MARGIN + 170, y, '%s mm' % _mm(mx.grid_top(p.T[i], p.h1, p.lh), 2), 2.9)
            y += 7.6
        pg.text(A4[0] / 2, A4[1] - 8, T('Seite %d') % (len(pages) + 1), 2.6, rgb=(120, 120, 120), anchor='middle')
        pages.append(pg)
    # ---------------------------------------------------------- Wechselplan je Schicht
    lr = mx.layer_rows(p, regions)
    first = lr[0]['z'] if lr else 1
    cards, plain, seen = [], [], None                        # gleiche Schichten hintereinander (z. B. Weiss + Schwarz) nur einmal zeigen
    for r in lr:
        if not any(f != p.base for f in r['order']):
            plain.append(r['z'])
            continue
        if cards and r['regions'] == seen:
            cards[-1]['to'] = r
            cards[-1]['swaps_all'] = cards[-1].get('swaps_all', cards[-1]['swaps']) + r['swaps']
        else:
            cards.append(dict(r))
        seen = r['regions']
    ncol, nrow = 3, 4
    cw, chh = (W - 2 * 4) / ncol, 58.0
    for start in range(0, max(1, len(cards)), ncol * nrow):
        pg = Page(title)
        y = MARGIN + 6
        pg.text(MARGIN, y, T('Wechselplan je Druckschicht'), 5.0, bold=True)
        y += 5
        yy = pg.para(MARGIN, y, T('Schicht 1–%d: nur %s (Unterlage). Ab Schicht %d: welches Filament wo liegt (Bild von oben) '
                                  'und in welcher Reihenfolge gedruckt wird; der Drucker wechselt selbst (AMS).') % (
            max(0, first - 1), fils[p.low]['name'], first), W, 2.8, rgb=(80, 80, 80))
        if plain:
            yy = pg.para(MARGIN, yy, T('Ebenfalls nur %s: Schicht %s.') % (fils[p.base]['name'], _ranges(plain)), W, 2.8,
                         rgb=(80, 80, 80))
        y = yy + 3
        for n, row in enumerate(cards[start:start + ncol * nrow]):
            cx = MARGIN + (n % ncol) * (cw + 4)
            cy = y + (n // ncol) * (chh + 4)
            pg.rect(cx, cy, cw, chh, fill=(250, 250, 250), stroke=(200, 200, 200), lw=0.2)
            to = row.get('to')
            pg.text(cx + 2, cy + 4.5, T('Schicht %d') % row['z'] + ('–%d' % to['z'] if to else ''), 3.2, bold=True)
            pg.text(cx + cw - 2, cy + 4.5, '%s–%s mm' % (_mm(row['lo'], 2), _mm((to or row)['hi'], 2)), 2.6, rgb=(90, 90, 90), anchor='end')
            colors = []
            for i in range(len(regions)):
                f = mx.layer_filament(p, i, row['z'])
                colors.append(fils[f]['hex'] if f is not None else None)
            pg.rect(cx + 2, cy + 6.5, cw - 4, chh - 17, fill=(214, 214, 214))
            draw_regions(pg, small, colors, bx, cx + 2, cy + 6.5, cw - 4, chh - 17, frame=False)
            x = cx + 2
            yy = cy + chh - 6
            for j, f in enumerate(row['order']):
                if j:
                    pg.text(x + 0.3, yy, '›', 3.0, rgb=(90, 90, 90))
                    x += 2.4
                pg.rect(x, yy - 3.0, 3.4, 3.4, fill=fils[f]['hex'], stroke=(90, 90, 90), lw=0.1)
                x += 4.0
                x += pg.text(x, yy, T(mx.ROLE_DE[fils[f]['role']]), 2.5) + 1.0
            pg.text(cx + cw - 2, cy + chh - 1.8, T('%d Wechsel') % row.get('swaps_all', row['swaps']), 2.5, rgb=(90, 90, 90), anchor='end')
        pg.text(A4[0] / 2, A4[1] - 8, T('Seite %d') % (len(pages) + 1), 2.6, rgb=(120, 120, 120), anchor='middle')
        pages.append(pg)
    return pages


def save(path, data, tr=None):
    from hc.drawing import pdf_document
    pages = build(data, tr)
    blob = pdf_document(pages)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(blob)
    import os
    os.replace(tmp, path)
    return len(pages), len(blob)
