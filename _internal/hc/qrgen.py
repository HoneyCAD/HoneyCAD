# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""QR-Code (seit 0.115.0): eigener Kodierer nach ISO/IEC 18004 (Byte-Modus, UTF-8, Versionen 1-40, Fehlerkorrektur L/M/Q/H,
Reed-Solomon ueber GF(256), Maske mit der kleinsten Strafwertung) und das 3D-Teil dazu - ohne Fremdpaket (OpenCV liest die Codes
im Test gegen, gehoert aber nicht ins Programm). Vorbild fuer die Einstellungen: layerling (nur Verhalten, kein Code).

Bauarten: nur der Code (dunkle Module als Kloetzchen), erhaben auf einer Platte (zwei Teile, zwei Farben - fuer den
Mehrfarbdruck) oder in die Platte graviert. Groesse nach Breite des Codes oder nach Modulgroesse; Ruhezone = 4 Module Rand."""
import collections

import numpy as np

from . import hollow as hw
from .gearcalc import MechError, _num
from .i18n import T

mf = hw.mf

# Fehlerkorrektur: Format-Bits nach Norm, Anteil, der beschaedigt sein darf
ECC = {'L': (1, 7), 'M': (0, 15), 'Q': (3, 25), 'H': (2, 30)}
_ORDER = {'L': 0, 'M': 1, 'Q': 2, 'H': 3}
# je Version (Index 1..40): Korrektur-Codewoerter je Block und Zahl der Bloecke (ISO/IEC 18004, Tabelle 9)
_ECC_PER_BLOCK = (
    (-1, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28),
    (-1, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30),
    (-1, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30))
_NUM_BLOCKS = (
    (-1, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25),
    (-1, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49),
    (-1, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68),
    (-1, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81))
STYLES = (('code', 'Nur Code'), ('raised', 'Erhaben'), ('engraved', 'Graviert'))
PLATE_COLOR = '#f2f2ee'
MODULE_MIN = 0.8                 # darunter schwer lesbar zu drucken (Faustregel wie layerling)
BS = chr(92)                     # Backslash: leitet Escape-Sequenzen ein (seit 0.115.1)
GS = bytes([0x1D])               # Feldtrenner GS - so steht FNC1 im Byte-Modus (GS1)
_ESC = {'t': bytes([9]), 'n': bytes([10]), BS: bytes([92])}      # TAB, Zeilenwechsel (ENTER), Backslash


def _raw_modules(ver):
    r = (16 * ver + 128) * ver + 64
    if ver >= 2:
        na = ver // 7 + 2
        r -= (25 * na - 10) * na - 55
        if ver >= 7:
            r -= 36
    return r


def _data_codewords(ver, e):
    i = _ORDER[e]
    return _raw_modules(ver) // 8 - _ECC_PER_BLOCK[i][ver] * _NUM_BLOCKS[i][ver]


def capacity(e, ver=40, fnc1=False):
    """Hoechstens so viele Bytes passen bei Fehlerkorrektur e in Version ver (Byte-Modus; FNC1 am Anfang kostet 4 Bit)."""
    return (_data_codewords(ver, e) * 8 - 4 - (4 if fnc1 else 0) - (8 if ver < 10 else 16)) // 8


def _rs_mul(x, y):
    z = 0
    for i in reversed(range(8)):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z


def _rs_divisor(degree):
    res = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(degree):
            res[j] = _rs_mul(res[j], root)
            if j + 1 < degree:
                res[j] ^= res[j + 1]
        root = _rs_mul(root, 0x02)
    return res


def _rs_remainder(data, div):
    res = [0] * len(div)
    for b in data:
        f = b ^ res.pop(0)
        res.append(0)
        for i, coef in enumerate(div):
            res[i] ^= _rs_mul(coef, f)
    return res


class _Matrix:
    def __init__(self, ver, e):
        self.ver, self.e = ver, e
        self.n = ver * 4 + 17
        self.mod = np.zeros((self.n, self.n), dtype=bool)        # [y][x], True = dunkel
        self.fun = np.zeros((self.n, self.n), dtype=bool)        # Funktionsmuster (nicht maskieren)

    def put(self, x, y, dark):
        self.mod[y, x] = dark
        self.fun[y, x] = True

    def align_pos(self):
        if self.ver == 1:
            return []
        na = self.ver // 7 + 2
        step = (self.ver * 8 + na * 3 + 5) // (na * 4 - 4) * 2
        return list(reversed([self.n - 7 - i * step for i in range(na - 1)] + [6]))

    def functions(self):
        n = self.n
        for i in range(n):
            self.put(6, i, i % 2 == 0)
            self.put(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (n - 4, 3), (3, n - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < n and 0 <= y < n:
                        self.put(x, y, max(abs(dx), abs(dy)) not in (2, 4))
        ap = self.align_pos()
        na = len(ap)
        for i in range(na):
            for j in range(na):
                if (i, j) in ((0, 0), (0, na - 1), (na - 1, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.put(ap[i] + dx, ap[j] + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)
        if self.ver >= 7:
            rem = self.ver
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.ver << 12 | rem
            for i in range(18):
                bit = (bits >> i) & 1 != 0
                a, b = n - 11 + i % 3, i // 3
                self.put(a, b, bit)
                self.put(b, a, bit)

    def format_bits(self, mask):
        data = ECC[self.e][0] << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        b = [(bits >> i) & 1 != 0 for i in range(15)]
        n = self.n
        for i in range(6):
            self.put(8, i, b[i])
        self.put(8, 7, b[6])
        self.put(8, 8, b[7])
        self.put(7, 8, b[8])
        for i in range(9, 15):
            self.put(14 - i, 8, b[i])
        for i in range(8):
            self.put(n - 1 - i, 8, b[i])
        for i in range(8, 15):
            self.put(8, n - 15 + i, b[i])
        self.put(8, n - 8, True)

    def codewords(self, data):
        n, i, total = self.n, 0, len(data) * 8
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    up = ((right + 1) & 2) == 0
                    y = n - 1 - vert if up else vert
                    if not self.fun[y, x] and i < total:
                        self.mod[y, x] = ((data[i >> 3] >> (7 - (i & 7))) & 1) != 0
                        i += 1
            right -= 2

    def mask_grid(self, m):
        y, x = np.mgrid[0:self.n, 0:self.n]
        f = ((x + y) % 2, y % 2, x % 3, (x + y) % 3, (x // 3 + y // 2) % 2, x * y % 2 + x * y % 3, (x * y % 2 + x * y % 3) % 2,
             ((x + y) % 2 + x * y % 3) % 2)[m]
        return (f == 0) & ~self.fun

    def penalty(self):
        M, n = self.mod, self.n
        res = 0

        def lines(G):
            nonlocal res
            for row in G:
                run_c, run_x = False, 0
                hist = collections.deque([0] * 7, 7)

                def add(length):
                    if hist[0] == 0:
                        length += n
                    hist.appendleft(length)

                def count():
                    k = hist[1]
                    core = k > 0 and hist[2] == hist[4] == hist[5] == k and hist[3] == k * 3
                    return (1 if core and hist[0] >= k * 4 and hist[6] >= k else 0) + (1 if core and hist[6] >= k * 4 and hist[0] >= k else 0)
                for v in row:
                    if v == run_c:
                        run_x += 1
                        if run_x == 5:
                            res += 3
                        elif run_x > 5:
                            res += 1
                    else:
                        add(run_x)
                        if not run_c:
                            res += count() * 40
                        run_c, run_x = bool(v), 1
                if run_c:
                    add(run_x)
                    run_x = 0
                add(run_x + n)
                res += count() * 40
        lines(M)
        lines(M.T)
        same = (M[:-1, :-1] == M[:-1, 1:]) & (M[:-1, :-1] == M[1:, :-1]) & (M[:-1, :-1] == M[1:, 1:])
        res += int(same.sum()) * 3
        dark, total = int(M.sum()), n * n
        res += ((abs(dark * 20 - total * 10) + total - 1) // total - 1) * 10
        return res


def unescape(text):
    """Escape-Sequenzen auswerten (seit 0.115.1) -> (Bytes, FNC1 am Anfang). Nach einem Backslash: F = FNC1 - ganz vorn
    kennzeichnet es den Code als GS1-Code (FNC1 in erster Position), weiter hinten trennt es Felder (GS, 0x1D: so steht FNC1
    im Byte-Modus); t = TAB; n = Zeilenwechsel (ENTER); ein zweiter Backslash = Backslash. Andere Backslashes bleiben stehen
    (etwa in Windows-Pfaden)."""
    out, fnc1, i = bytearray(), False, 0
    while i < len(text):
        nx = text[i + 1:i + 2] if text[i] == BS else ''
        if nx == 'F':
            if i == 0:
                fnc1 = True
            else:
                out += GS
            i += 2
        elif nx and nx in _ESC:
            out += _ESC[nx]
            i += 2
        else:
            out += text[i].encode('utf-8')
            i += 1
    return bytes(out), fnc1


def encode(text, e='M', esc=False):
    """Text -> (Module als bool-Feld [Zeile][Spalte], Version, Zahl der Bytes). esc: Escape-Sequenzen auswerten (unescape).
    MechError, wenn er nicht passt."""
    data, fnc1 = unescape(text) if esc else (text.encode('utf-8'), False)
    if not data:
        raise MechError(T('Gib einen Text für den Code ein.'))
    head = 8 if fnc1 else 4                                      # Modus-Kennungen: FNC1 0101 (GS1), Byte 0100
    ver = next((v for v in range(1, 41) if head + (8 if v < 10 else 16) + 8 * len(data) <= _data_codewords(v, e) * 8), None)
    if ver is None:
        raise MechError(T('Zu lang: %d von höchstens %d Byte. Kürze den Text oder wähle eine niedrigere Fehlerkorrektur.') % (
            len(data), capacity(e, 40, fnc1)))
    cap = _data_codewords(ver, e) * 8
    bits = ([0, 1, 0, 1] if fnc1 else []) + [0, 1, 0, 0]
    ccb = 8 if ver < 10 else 16
    bits += [(len(data) >> i) & 1 for i in reversed(range(ccb))]
    for b in data:
        bits += [(b >> i) & 1 for i in reversed(range(8))]
    bits += [0] * min(4, cap - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int(''.join(str(b) for b in bits[i:i + 8]), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(words) < cap // 8:
        words.append(pad)
        pad ^= 0xEC ^ 0x11
    # Bloecke mit Korrektur, verschraenkt
    i = _ORDER[e]
    nb, eb = _NUM_BLOCKS[i][ver], _ECC_PER_BLOCK[i][ver]
    raw = _raw_modules(ver) // 8
    n_short = nb - raw % nb
    short_len = raw // nb
    div = _rs_divisor(eb)
    blocks, k = [], 0
    for bi in range(nb):
        dat = words[k:k + short_len - eb + (0 if bi < n_short else 1)]
        k += len(dat)
        ecc = _rs_remainder(dat, div)
        if bi < n_short:
            dat = dat + [0]
        blocks.append(dat + ecc)
    seq = []
    for c in range(len(blocks[0])):
        for bi, blk in enumerate(blocks):
            if c != short_len - eb or bi >= n_short:
                seq.append(blk[c])
    q = _Matrix(ver, e)
    q.functions()
    q.codewords(seq)
    best, best_m = None, 0
    for m in range(8):
        g = q.mask_grid(m)
        q.mod ^= g
        q.format_bits(m)
        p = q.penalty()
        if best is None or p < best:
            best, best_m = p, m
        q.mod ^= g
    q.mod ^= q.mask_grid(best_m)
    q.format_bits(best_m)
    return q.mod.copy(), ver, len(data)


def _rects(M, s, x0, y0, grow=0.01):
    """dunkle Module als Rechtecke (je Zeile zusammengefasst), Zeile 0 oben; minimal vergroessert, damit sich diagonal
    beruehrende Module zu einem sauberen Koerper verbinden"""
    n = len(M)
    out = []
    for r in range(n):
        row = M[r]
        c = 0
        while c < n:
            if row[c]:
                c1 = c
                while c1 < n and row[c1]:
                    c1 += 1
                out.append(mf.CrossSection.square(((c1 - c) * s + 2 * grow, s + 2 * grow)).translate(
                    (x0 + c * s - grow, y0 + (n - 1 - r) * s - grow)))
                c = c1
            else:
                c += 1
    return mf.CrossSection.batch_boolean(out, mf.OpType.Add) if len(out) > 1 else out[0]


def qr(d):
    """-> dict(parts, facts, notes) wie die anderen Generatoren; Mitte des Codes bei x = y = 0, Unterseite z = 0"""
    M, ver, used = encode(d['text'], d['ecc'], bool(d.get('escape')))
    fnc1 = bool(d.get('escape')) and unescape(d['text'])[1]
    n = len(M)
    s = d['width'] / n if d['size_by'] == 'width' else d['module']
    w = s * n
    notes = []
    if s < MODULE_MIN - 1e-9:
        notes.append(T('Module unter 0,8 mm lassen sich schwer lesbar drucken - eine Faustregel, keine Garantie. Mach den Code breiter, '
                       'kürze den Text oder senke die Fehlerkorrektur.'))
    st = d['qr_style']
    code = _rects(M, s, -w / 2.0, -w / 2.0)
    facts = [(T('Inhalt'), T('%d von %d Byte (Version %d)') % (used, capacity(d['ecc'], ver, fnc1), ver)),
             (T('Module'), T('%d × %d, je %s mm - Code %s × %s mm') % (n, n, _num(s, 2), _num(w, 1), _num(w, 1))),
             (T('Fehlerkorrektur'), T('noch lesbar, wenn %d %% des Codes beschädigt sind') % ECC[d['ecc']][1])]
    if fnc1:
        facts.insert(1, (T('Kennung'), T('GS1 - FNC1 am Anfang')))
    if st == 'code':
        notes.append(T('Ein Code ohne Platte hat keinen eigenen Rand: lass 4 Module rundherum frei.'))
        part = mf.Manifold.extrude(code, d['code_h'])
        return dict(parts=[dict(mesh=part, color=d['color'], name=T('QR-Code'))], facts=facts, notes=notes, matrix=M, module=s)
    m = 4.0 * s if d.get('quiet', True) else max(1.0 * s, 1.0)
    pw = w + 2.0 * m
    r = min(d.get('corner_r', 0.0), pw / 2.0 - 0.01)
    plate = mf.CrossSection.square((pw, pw)).translate((-pw / 2.0, -pw / 2.0))
    if r > 0.05:
        plate = plate.offset(-r, mf.JoinType.Round, 2.0, 48).offset(r, mf.JoinType.Round, 2.0, 48)
    t = d['plate_t']
    facts.append((T('Platte'), T('%s × %s × %s mm, Rand %s mm') % (_num(pw, 1), _num(pw, 1), _num(t, 1), _num(m, 1))))
    if st == 'engraved':
        dep = d['depth']
        if dep > t - 0.2 + 1e-9:
            raise MechError(T('Die Gravur muss mindestens 0,2 mm flacher sein als die Platte.'))
        P = mf.Manifold.extrude(plate, t) - mf.Manifold.extrude(code, dep + 1.0).translate((0.0, 0.0, t - dep))
        return dict(parts=[dict(mesh=P, color=d['color'], name=T('QR-Platte'))], facts=facts, notes=notes, matrix=M, module=s)
    P = mf.Manifold.extrude(plate, t)
    C = mf.Manifold.extrude(code, d['code_h']).translate((0.0, 0.0, t))
    return dict(parts=[dict(mesh=P, color=PLATE_COLOR, name=T('QR-Platte')), dict(mesh=C, color=d['color'], name=T('QR-Code'))],
                facts=facts, notes=notes, matrix=M, module=s)
