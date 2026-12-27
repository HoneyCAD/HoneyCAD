# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Farbplatte erstellen (seit 0.150.0, Wunsch des Nutzers 2026-12-17): die Farben eines Motivs (Draufsicht, z. B. aus dem
SVG Generator) den Acryl-Markern des 120er-Sets zuordnen (CIEDE2000), daraus eine Farbplatte bauen (je Stift ein Feld mit
erhabener Nummer, wie die Probepalette des Nutzers: 20 x 10 x 1 mm, Zahl 0,9 mm hoch) und die Flaechen je Stift fuer die
Mal-Anleitung (paintguide) finden. Ohne Tk."""
import math
import numpy as np
from . import paints, i18n

T = i18n.T

PAINT_NUM = [p[0] for p in paints.PAINTS]
PAINT_NAME = [p[1] for p in paints.PAINTS]
PAINT_RGB = np.array([p[2] for p in paints.PAINTS], dtype=float)

DEFAULTS = dict(w=20.0, h=10.0, t=1.0, depth=0.9, per_col=10, unique=True, pages='auto', min_mm2=1.0)
SHARE_DE = 6.0          # eindeutige Zuordnung: einen Stift teilen kostet so viel Farbabstand (CIEDE2000)
TINY_MM2 = 1.5         # Farben mit so wenig sichtbarer Flaeche (Reste des SVG Generators): standardmaessig nicht bemalt
CARRY = 0.1             # Grundplatte: unter mindestens diesem Anteil der uebrigen sichtbaren Flaeche liegt sie wirklich
STEP_MM = 0.05          # so viel Hoehenunterschied zaehlt als "liegt tiefer"
NEAR_BASE_DE = 5.0      # so nah an der Grundplatte (z. B. #050403 auf #000000): wird mitgedruckt, standardmaessig nicht bemalt
LIMITS = dict(w=(8.0, 60.0), h=(5.0, 40.0), t=(0.4, 6.0), depth=(0.0, 4.0), per_col=(1, 40), min_mm2=(0.0, 50.0))


# ---------------------------------------------------------------- Farbe
def hex_rgb(h):
    h = (h or '#000000').lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_hex(c):
    return '#%02x%02x%02x' % tuple(int(round(min(255, max(0, v)))) for v in c[:3])


def lab(rgb):
    """sRGB 0..255 (..., 3) -> CIELAB (D65)."""
    c = np.asarray(rgb, dtype=float) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    X = (c @ M.T) / np.array([0.95047, 1.0, 1.08883])
    f = np.where(X > 0.008856, np.cbrt(X), 7.787 * X + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], -1)


def de2000(l1, l2):
    """Farbabstand CIEDE2000 (Sharma 2005), Felder werden gegeneinander ausgerichtet (broadcast)."""
    l1, l2 = np.asarray(l1, float), np.asarray(l2, float)
    L1, a1, b1 = l1[..., 0], l1[..., 1], l1[..., 2]
    L2, a2, b2 = l2[..., 0], l2[..., 1], l2[..., 2]
    Cb = (np.hypot(a1, b1) + np.hypot(a2, b2)) / 2.0
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0
    dLp, dCp = L2 - L1, C2p - C1p
    zero = (C1p * C2p) == 0
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(zero, 0.0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh) / 2)
    Lbp, Cbp = (L1 + L2) / 2.0, (C1p + C2p) / 2.0
    hs = h1p + h2p
    hbp = np.where(np.abs(h1p - h2p) <= 180, hs / 2, np.where(hs < 360, (hs + 360) / 2, (hs - 360) / 2))
    hbp = np.where(zero, hs, hbp)
    T = (1 - 0.17 * np.cos(np.radians(hbp - 30)) + 0.24 * np.cos(np.radians(2 * hbp)) + 0.32 * np.cos(np.radians(3 * hbp + 6))
         - 0.20 * np.cos(np.radians(4 * hbp - 63)))
    dth = 30 * np.exp(-((hbp - 275) / 25.0) ** 2)
    RC = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25.0 ** 7))
    SL = 1 + 0.015 * (Lbp - 50) ** 2 / np.sqrt(20 + (Lbp - 50) ** 2)
    SC, SH = 1 + 0.045 * Cbp, 1 + 0.015 * Cbp * T
    RT = -np.sin(np.radians(2 * dth)) * RC
    return np.sqrt((dLp / SL) ** 2 + (dCp / SC) ** 2 + (dHp / SH) ** 2 + RT * (dCp / SC) * (dHp / SH))


PAINT_LAB = lab(PAINT_RGB)


def paint_hex(i):
    return rgb_hex(PAINT_RGB[i])


def paint_label(i):
    return '%s %s' % (PAINT_NUM[i], PAINT_NAME[i])


def distances(hexes):
    """Abstand jeder Farbe zu jedem Stift -> (n, 120)."""
    L = lab(np.array([hex_rgb(h) for h in hexes], dtype=float).reshape(-1, 3))
    return de2000(L[:, None, :], PAINT_LAB[None, :, :])


def assign(hexes, fixed=None, unique=True):
    """Stift je Farbe -> {hex: Stiftindex}. fixed = {hex: Stiftindex} (von Hand gewaehlt, bleibt). unique: jede Farbe bekommt
    einen eigenen Stift (kleinste Summe der Abstaende, Ungarische Methode) - so bleiben Schattierungen (drei Rottoene) getrennt;
    sind es mehr Farben als freie Stifte, nehmen die uebrigen den naechsten."""
    fixed = dict(fixed or {})
    out = {h: i for h, i in fixed.items() if h in hexes}
    rest = [h for h in hexes if h not in out]
    if not rest:
        return out
    D = distances(rest)
    if unique:
        # jeder Stift mehrfach vorhanden, jede weitere Verwendung kostet SHARE_DE mehr: geteilt wird nur, wenn der naechste freie
        # Stift deutlich schlechter passt (Saitama: Dunkelgrau sonst auf Blaugrau 693, Delta E 18 statt 3 bei Schwarz 611)
        from scipy.optimize import linear_sum_assignment
        n = len(PAINT_NUM)
        used = np.bincount(np.array(list(out.values()), dtype=int), minlength=n)[:n] if out else np.zeros(n)
        C = np.concatenate([D + SHARE_DE * (used + j) for j in range(len(rest))], axis=1)
        r, c = linear_sum_assignment(C)
        for a, b in zip(r, c):
            out[rest[a]] = int(b % n)
    for k, h in enumerate(rest):
        if h not in out:
            out[h] = int(np.argmin(D[k]))
    return out


def text_color(i):
    """Farbe der erhabenen Zahl: dunkel auf hellen Feldern, hell auf dunklen."""
    r, g, b = PAINT_RGB[i] / 255.0
    return '#1b1d23' if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.42 else '#f0f0f0'


# ---------------------------------------------------------------- Draufsicht
def _leaves(objs):
    for o in objs:
        if getattr(o, 'hidden', False) or o.hole:
            continue
        yield o


def _base_colors(A, ids, n, names, idx, ppm, mn, mx, z0):
    """Farben der Grundplatte (wird gedruckt, nicht bemalt). Bis 0.186.2 galt jede Farbe als Platte, die bis auf den Boden reicht -
    bei einem Motiv OHNE Platte beginnen aber alle Farben auf derselben Hoehe, und kein Haken war gesetzt. Jetzt: Platte ist, was
    auf dem Boden steht UND unter anderen Farben liegt. Sonst wird nichts geraten (auch nicht bei tieferen schwarzen Konturen)."""
    from PIL import Image, ImageDraw
    zlo, zhi = A[:, :, 2].min(1), A[:, :, 2].max(1)
    ln = np.maximum(np.linalg.norm(n, axis=1), 1e-12)
    up, down = n[:, 2] > 0.2 * ln, n[:, 2] < -0.2 * ln
    bot, low, high = {}, {}, {}                                 # je Farbe: Unterkante, tiefste und hoechste sichtbare Ebene
    for k in range(1, len(names) + 1):
        m = ids == k
        bot[k] = float(zlo[m].min())
        w = np.nonzero(m & up)[0]
        w = w[np.argsort(zhi[w], kind='stable')]
        c = np.cumsum(ln[w])
        low[k], high[k] = (float(zhi[w[min(len(w) - 1, int(np.searchsorted(c, q * c[-1])))]]) for q in (0.05, 0.95))
    floor = [k for k in bot if bot[k] <= z0 + 1e-3]
    f = min(1.0, math.sqrt(4.0e5 / idx.size))                   # fuer die Anteile genuegt ein kleines Bild
    h, w = max(1, int(idx.shape[0] * f)), max(1, int(idx.shape[1] * f))
    small = idx[np.minimum(((np.arange(h) + 0.5) / f).astype(int), idx.shape[0] - 1)][:, np.minimum(((np.arange(w) + 0.5) / f).astype(int), idx.shape[1] - 1)]
    seen = np.bincount(small.ravel(), minlength=len(names) + 1)
    base = set()
    for k in floor:
        over = [g for g in bot if g != k and bot[k] <= bot[g] + STEP_MM and low[k] <= high[g] + STEP_MM
                and (bot[k] < bot[g] - STEP_MM or low[k] < high[g] - STEP_MM)]
        rest = int(seen[1:].sum() - seen[k])
        if not over or not rest:
            continue
        t = np.nonzero((ids == k) & down)[0]
        P = np.empty((len(t), 3, 2))
        P[:, :, 0] = ((A[t, :, 0] - mn[0]) * ppm + 1) * f
        P[:, :, 1] = ((mx[1] - A[t, :, 1]) * ppm + 1) * f
        img = Image.new('L', (w, h), 0)
        poly = ImageDraw.Draw(img).polygon
        for p in P.round(2).tolist():
            poly([tuple(p[0]), tuple(p[1]), tuple(p[2])], fill=1)
        under = np.bincount(small[np.asarray(img) > 0], minlength=len(names) + 1)
        if under[over].sum() >= CARRY * rest:
            base.add(k)
    return {names[k - 1] for k in base}


def top_view(objs, max_px=6.0e6, ppm=None):
    """Draufsicht als Farbindex-Bild: dict(idx (H, W) uint8 - 0 = frei, k = colors[k - 1]; colors (hex); ppm (Pixel je mm);
    x0, y1 (Weltpunkt der linken oberen Ecke); zmin (Farben der Grundflaeche), area (mm2 je Farbe sichtbar))."""
    from PIL import Image, ImageDraw
    from . import scene as sc
    As, Cs = [], []
    for o in _leaves(objs):
        A, cols = sc.world_tri_array(o)
        if not len(A):
            continue
        As.append(np.asarray(A, float))
        Cs.append([cols] * len(A) if isinstance(cols, str) or cols is None else list(cols))
    if not As:
        raise ValueError(T('Keine Flächen gefunden'))
    A = np.concatenate(As)
    cols = [c or '#808080' for cs in Cs for c in cs]
    n = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
    ln = np.linalg.norm(n, axis=1)
    up = n[:, 2] > 0.2 * np.maximum(ln, 1e-12)
    mn, mx = A.reshape(-1, 3).min(0), A.reshape(-1, 3).max(0)
    W_mm, H_mm = max(mx[0] - mn[0], 1.0), max(mx[1] - mn[1], 1.0)
    if ppm is None:
        ppm = min(16.0, math.sqrt(max_px / (W_mm * H_mm)))
    W, H = int(math.ceil(W_mm * ppm)) + 2, int(math.ceil(H_mm * ppm)) + 2
    names = sorted(set(cols[i] for i in np.nonzero(up)[0]), key=lambda h: h)
    if len(names) > 254:
        raise ValueError(T('Zu viele Farben (%d)') % len(names))
    code = {h: k + 1 for k, h in enumerate(names)}
    ids = np.array([code.get(c, 0) for c in cols], dtype=np.int32)
    sel = np.nonzero(up)[0]
    zt = A[sel, :, 2].max(1)
    order = sel[np.argsort(zt, kind='stable')]                  # tiefere Flaechen zuerst, hoehere malen darueber
    P = np.empty((len(order), 3, 2))
    P[:, :, 0] = (A[order, :, 0] - mn[0]) * ppm + 1
    P[:, :, 1] = (mx[1] - A[order, :, 1]) * ppm + 1
    img = Image.new('L', (W, H), 0)
    dr = ImageDraw.Draw(img)
    poly = dr.polygon
    for p, c in zip(P.round(2).tolist(), ids[order].tolist()):
        poly([tuple(p[0]), tuple(p[1]), tuple(p[2])], fill=c)
    idx = np.asarray(img).copy()
    cnt = np.bincount(idx.ravel(), minlength=len(names) + 1)
    area = {h: float(cnt[k + 1]) / ppm ** 2 for k, h in enumerate(names)}
    base = _base_colors(A, ids, n, names, idx, ppm, mn, mx, float(mn[2]))
    return dict(idx=idx, colors=names, ppm=float(ppm), x0=float(mn[0]) - 1 / ppm, y1=float(mx[1]) + 1 / ppm, base=base,
                area=area, size=(float(W_mm), float(H_mm)))


def default_paint(tv):
    """Zu bemalende Farben (Vorgabe): nicht die Grundplatte und nichts, was ihr zum Verwechseln aehnlich ist. Schwarz bleibt sonst
    gewaehlt (Nutzer 2026-12-27: "schwarz bitte drin lassen. Sonst betrifft es zukuenftig motive, die anders aufgebaut sind").
    Nie leer: bliebe nichts uebrig, sind alle gewaehlt."""
    base = sorted(tv['base'])
    rest = [h for h in tv['colors'] if h not in tv['base'] and tv['area'].get(h, 0.0) >= TINY_MM2]
    if not rest:
        return list(tv['colors'])
    if not base:
        return rest
    Lb = lab(np.array([hex_rgb(h) for h in base], float))
    Lr = lab(np.array([hex_rgb(h) for h in rest], float))
    d = de2000(Lr[:, None, :], Lb[None, :, :]).min(1)
    return [h for h, v in zip(rest, d) if v >= NEAR_BASE_DE] or rest


def regions(tv, paint_of, min_mm2=1.0):
    """Zusammenhaengende Flaechen je Stift (benachbarte Modellfarben mit demselben Stift zaehlen als eine Flaeche).
    paint_of = {hex: Stiftindex} (nur zu bemalende Farben). -> Liste dict(paint, area (mm2), anchor (x, y) Welt-mm - die
    innerste Stelle, r (mm, Abstand zum Rand dort), px (Zeile, Spalte))."""
    from scipy import ndimage
    idx, ppm = tv['idx'], tv['ppm']
    lut = np.full(256, -1, dtype=np.int32)
    for k, h in enumerate(tv['colors']):
        if h in paint_of:
            lut[k + 1] = paint_of[h]
    P = lut[idx]
    out = []
    min_px = max(1.0, min_mm2 * ppm * ppm)
    for pid in sorted(set(int(v) for v in np.unique(P)) - {-1}):
        lab_, n = ndimage.label(P == pid)
        if not n:
            continue
        cnt = np.bincount(lab_.ravel(), minlength=n + 1)
        for k, sl in enumerate(ndimage.find_objects(lab_)):
            if sl is None or cnt[k + 1] < min_px:
                continue
            sub = np.pad(lab_[sl] == k + 1, 1)
            dt = ndimage.distance_transform_edt(sub)
            r, c = np.unravel_index(int(np.argmax(dt)), dt.shape)
            row, col = r - 1 + sl[0].start, c - 1 + sl[1].start
            out.append(dict(paint=pid, area=float(cnt[k + 1]) / ppm ** 2, r=float(dt.max()) / ppm, px=(int(row), int(col)),
                            anchor=(tv['x0'] + (col + 0.5) / ppm, tv['y1'] - (row + 0.5) / ppm)))
    return out


def picture(tv, paint_of, outline=True):
    """Farbbild der Draufsicht (RGB, numpy): bemalte Farben in Stiftfarbe, die anderen wie im Modell, Grenzen dunkel."""
    lut = np.full((256, 3), 255, dtype=np.uint8)
    for k, h in enumerate(tv['colors']):
        lut[k + 1] = PAINT_RGB[paint_of[h]] if h in paint_of else hex_rgb(h)
    idx = tv['idx']
    img = lut[idx]
    if outline:
        lut2 = np.full(256, -1, dtype=np.int32)
        for k, h in enumerate(tv['colors']):
            lut2[k + 1] = 1000 + paint_of[h] if h in paint_of else k + 1
        lut2[0] = 0
        P = lut2[idx]
        e = np.zeros(P.shape, bool)
        e[:, 1:] |= P[:, 1:] != P[:, :-1]
        e[1:, :] |= P[1:, :] != P[:-1, :]
        img[e] = (40, 40, 44)
    return img


# ---------------------------------------------------------------- Farbplatte (Modell)
def plate_layout(pids, opts, left, top):
    """Felder je Stift (nach Nummer), in Spalten zu per_col untereinander, ohne Abstand (ein zusammenhaengendes Teil).
    -> Liste (Stiftindex, Mitte x, Mitte y)."""
    w, h = float(opts['w']), float(opts['h'])
    n = max(1, int(opts['per_col']))
    out = []
    for k, pid in enumerate(sorted(pids, key=lambda i: int(PAINT_NUM[i]))):
        c, r = divmod(k, n)
        out.append((pid, left + w * (c + 0.5), top - h * (r + 0.5)))
    return out


def text_height(opts, pid):
    """Hoehe der Ziffern: 60 % des Feldes, schmaler, wenn die Zahl sonst nicht in 80 % der Breite passt (Arial-Ziffern 0,556 em)."""
    w, h = float(opts['w']), float(opts['h'])
    digits = len(PAINT_NUM[pid])
    return round(min(0.6 * h, 0.8 * w / (0.62 * digits)), 2)


def build_plate(pids, opts, left, top, name='Farbplatte'):
    """Gruppe aus den Feldern (Quader in Stiftfarbe + erhabene Nummer in Kontrastfarbe); None ohne Stifte."""
    from . import scene as sc
    w, h, t, d = float(opts['w']), float(opts['h']), float(opts['t']), float(opts['depth'])
    parts = []
    for pid, cx, cy in plate_layout(pids, opts, left, top):
        box = sc.Obj('box', (cx, cy, t / 2), [w, h, t], (0, 0, 0), paint_hex(pid), False, {}, 'Feld %s' % PAINT_NUM[pid])
        parts.append(box)
        if d > 0:
            th = text_height(opts, pid)
            txt = sc.Obj('text', (cx, cy, t + d / 2), [th, th, d], (0, 0, 0), text_color(pid), False,
                         {'text': PAINT_NUM[pid], 'font': 'arial', 'detail': 6}, 'Nummer %s' % PAINT_NUM[pid])
            sc.text_fit_width(txt)
            parts.append(txt)
    if not parts:
        return None
    g = sc.make_group(parts) if len(parts) > 1 else parts[0]
    if g is not None:
        g.name = name
    return g


def plate_size(pids, opts):
    n = max(1, int(opts['per_col']))
    cols = (len(pids) + n - 1) // n
    return float(opts['w']) * cols, float(opts['h']) * min(n, len(pids))


def free_spot(pids, opts, mn, mx, others, gap=10.0):
    """Linke obere Ecke der Platte: rechts neben dem Motiv, oben buendig; liegt dort schon etwas (Probepalette des Nutzers),
    weiter nach rechts, bis frei. -> (links, oben)"""
    w, h = plate_size(pids, opts)
    left, top = float(mx[0]) + gap, float(mx[1])
    boxes = []
    for o in _leaves(others):
        a, b = o.aabb()
        boxes.append((a[0], a[1], b[0], b[1]))
    for _ in range(200):
        hit = [b for b in boxes if b[0] < left + w + 1e-6 and b[2] > left - 1e-6 and b[1] < top + 1e-6 and b[3] > top - h - 1e-6]
        if not hit:
            break
        left = max(b[2] for b in hit) + gap
    return left, top


def bounds(objs):
    mn = np.full(3, np.inf)
    mx = np.full(3, -np.inf)
    for o in _leaves(objs):
        a, b = o.aabb()
        mn, mx = np.minimum(mn, a), np.maximum(mx, b)
    return mn, mx
