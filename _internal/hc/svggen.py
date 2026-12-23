# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""SVG-Generator, Rechenkern (ohne Tk): Bild -> Farbflaechen -> glatte Umrisse -> SVG-Text bzw. SvgDoc fuer den Import.

Stufen mit Zwischenspeicher (jede rechnet nur neu, wenn sich ihre Eingaben aendern):
  Hintergrund (Transparenz, Fuellung vom Rand, Klickpunkte)
  -> feine Palette (k-means in CIELAB ueber ein Farbhistogramm)
  -> Palette auf die gewuenschte Farbzahl verdichten, aehnliche Farben verschmelzen
  -> Saeume (Kantenglaettung des Bildes) und Flecken bereinigen, zusammenhaengende Flaechen bilden
  -> Grenzketten zwischen Knotenpunkten: jede Grenze gibt es genau einmal, beide Nachbarn benutzen dieselbe Kurve
     (keine Luecken, keine Ueberlappung - wichtig, weil die Teile einzeln extrudiert werden)
  -> Ecken finden, glaetten, Bezierkurven anpassen
  -> Formen je Farbe oder je Flaeche, Namen, SVG.
Alles selbst geschrieben. Ideen aus der Literatur: lueckenloses Mosaik mit gemeinsamen Grenzen ("cutout" bei vtracer),
Kurvenanpassung nach Schneider (Graphics Gems, 1990)."""
import math
import time

import numpy as np

MAX_SIDE = 1600           # groessere Bilder werden zum Rechnen verkleinert
MIN_SIDE = 640            # kleinere werden vergroessert (glattere Umrisse)
FINE = 48                 # Groesse der feinen Palette
IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.jpe', '.jfif', '.bmp', '.gif', '.webp', '.tif', '.tiff', '.tga', '.ico', '.ppm',
             '.pgm', '.pbm', '.dds', '.pcx')
DEFAULTS = dict(mode='rgb', colors=12, merge=True, merge_strength=50, sort='similar',
                bg_auto=True, bg_tol=30, bg_seeds=(),
                detail=6, smooth=5, corner=5,
                combine=True, values=False)
PROFILE_KEYS = ('mode', 'colors', 'merge', 'merge_strength', 'sort', 'bg_auto', 'bg_tol', 'detail', 'smooth', 'corner',
                'combine', 'values')      # Einstellungen des Fensters (ohne Hintergrund-Klicks am Bild); dazu Modell, Hoehe, Groesse
WARD_P = 0.5              # Gewicht der Flaeche beim Verdichten der Palette (1 = Ward, 0 = nur Farbabstand)
# Modell (alles in mm): Toleranz zwischen den Teilen, Konturverstaerkung, Grundplatte, Aussparungen fuer Magnete
MODEL_DEFAULTS = dict(fit_on=False, fit=0.12,
                      cont_on=False, cont_d=0.1, cont_color='#000000',
                      plate_on=False, plate_form='outline', plate_fill=True, plate_h=1.0, plate_margin=0.0, plate_radius=0.0,
                      plate_color='#e6e6e6',
                      mag_on=False, mag_form='round', mag_a=10.0, mag_b=5.0, mag_h=2.0, mag_tol=0.12, mag_n=1, mag_angle=0.0)
CONT_STEP = 0.05          # Konturverstaerkung: Schritt von Regler und +/- (mm)
CONT_RANGE = (-1.0, 1.0)  # erlaubter Bereich (mm, ringsum)


def profile_defaults():
    """Vorgaben des SVG Generators fuer Profile (seit 0.133.0): Bild-Einstellungen, Modell, Hoehe Z 1 mm, Skalierung 100 %"""
    d = {k: DEFAULTS[k] for k in PROFILE_KEYS}
    d.update(MODEL_DEFAULTS)
    d.update(height=1.0, size=100.0)
    return d


# Gaengige Neodym-Magnete (Handel 2026, siehe WISSEN/SVG_Generator.md): rund = Durchmesser x Hoehe, quadrat = Kante x Hoehe,
# balken = Laenge x Breite x Hoehe
MAGNETS = (
    ('round', ((5, 2), (5, 3), (6, 1.5), (6, 2), (6, 3), (8, 2), (8, 3), (10, 2), (10, 3), (10, 5), (12, 2), (15, 3), (20, 2), (20, 3))),
    ('square', ((5, 1), (10, 1), (10, 2), (20, 3))),
    ('bar', ((5, 3, 2), (6, 4, 2), (20, 10, 1), (20, 10, 2), (20, 10, 3), (25, 10, 2), (30, 10, 1), (30, 10, 3), (40, 10, 3), (60, 10, 3))),
)
MAG_WALL = 1.0            # so viel Platte soll beim automatischen Verteilen um einen Magneten herum stehen bleiben (mm)


# ------------------------------------------------------------------ Farben
def rgb_to_lab(rgb):
    """sRGB 0..255 (...,3) -> CIELAB (D65)."""
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216.0 / 24389.0, np.cbrt(xyz), (24389.0 / 27.0 * xyz + 16.0) / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])], axis=-1)


def lab_to_rgb(lab):
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16.0) / 116.0
    fx = fy + lab[..., 1] / 500.0
    fz = fy - lab[..., 2] / 200.0
    f = np.stack([fx, fy, fz], axis=-1)
    xyz = np.where(f ** 3 > 216.0 / 24389.0, f ** 3, (116.0 * f - 16.0) * 27.0 / 24389.0) * np.array([0.95047, 1.0, 1.08883])
    m = np.array([[3.2404542, -1.5371385, -0.4985314], [-0.9692660, 1.8760108, 0.0415560], [0.0556434, -0.2040259, 1.0572252]])
    c = np.clip(xyz @ m.T, 0.0, 1.0)
    c = np.where(c > 0.0031308, 1.055 * c ** (1.0 / 2.4) - 0.055, 12.92 * c)
    return np.clip(np.rint(c * 255.0), 0, 255).astype(np.uint8)


def hex_of(rgb):
    return '#%02x%02x%02x' % (int(rgb[0]), int(rgb[1]), int(rgb[2]))


def rgb_of(hx):
    h = hx.strip().lstrip('#')
    if len(h) == 3:
        h = ''.join(ch * 2 for ch in h)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def cmyk_of(rgb):
    """Einfache Umrechnung ohne Farbprofil -> (C, M, Y, K) in ganzen Prozent."""
    r, g, b = (float(v) / 255.0 for v in rgb[:3])
    k = 1.0 - max(r, g, b)
    if k >= 1.0 - 1e-9:
        return 0, 0, 0, 100
    return tuple(int(round(100.0 * v)) for v in ((1 - r - k) / (1 - k), (1 - g - k) / (1 - k), (1 - b - k) / (1 - k), k))


def rgb_of_cmyk(c, m, y, k):
    f = 1.0 - k / 100.0
    return tuple(int(round(255.0 * (1.0 - v / 100.0) * f)) for v in (c, m, y))


def value_text(rgb, mode='rgb'):
    if mode == 'cmyk':
        return 'C%d M%d Y%d K%d' % cmyk_of(rgb)
    return hex_of(rgb).upper()


# Namen (deutsch; die englischen stehen in i18n_en2) mit einer typischen Farbe; gewaehlt wird die naechste in CIELAB
NAMES = (
    ('Schwarz', (0, 0, 0)), ('Dunkelgrau', (70, 70, 70)), ('Grau', (128, 128, 128)), ('Hellgrau', (195, 195, 195)),
    ('Weiß', (255, 255, 255)), ('Creme', (255, 244, 214)), ('Beige', (228, 208, 172)),
    ('Dunkelrot', (130, 10, 20)), ('Rot', (215, 30, 35)), ('Hellrot', (250, 125, 110)), ('Rosa', (255, 190, 205)),
    ('Pink', (255, 75, 160)), ('Magenta', (200, 0, 130)),
    ('Orange', (255, 135, 0)), ('Hellorange', (255, 185, 110)),
    ('Gelb', (255, 212, 30)), ('Hellgelb', (255, 240, 150)), ('Ocker', (200, 155, 30)),
    ('Hellbraun', (190, 140, 90)), ('Braun', (130, 80, 40)), ('Dunkelbraun', (70, 40, 20)),
    ('Oliv', (125, 125, 40)), ('Gelbgrün', (170, 215, 45)), ('Hellgrün', (150, 220, 125)), ('Grün', (40, 160, 60)),
    ('Dunkelgrün', (15, 90, 40)), ('Mint', (170, 235, 205)),
    ('Türkis', (30, 190, 190)), ('Petrol', (0, 105, 115)),
    ('Hellblau', (150, 205, 250)), ('Blau', (30, 100, 220)), ('Dunkelblau', (15, 40, 120)),
    ('Flieder', (200, 170, 235)), ('Violett', (130, 60, 200)), ('Dunkelviolett', (70, 20, 110)),
)
_NAMES_LAB = None


def color_name(rgb):
    global _NAMES_LAB
    if _NAMES_LAB is None:
        _NAMES_LAB = rgb_to_lab(np.array([c for _n, c in NAMES], dtype=np.float64))
    lab = rgb_to_lab(np.array(rgb[:3], dtype=np.float64))
    if lab[0] < 9.0:
        return 'Schwarz'
    return NAMES[int(np.argmin(((_NAMES_LAB - lab) ** 2).sum(1)))][0]


# ------------------------------------------------------------------ Bild
def load_image(path):
    """Bilddatei (alles, was Pillow lesen kann) -> RGBA uint8 (H, W, 4). Bei mehreren Bildern das erste."""
    from PIL import Image, ImageOps
    im = Image.open(path)
    try:
        im.seek(0)
    except Exception:  # noqa
        pass
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:  # noqa
        pass
    return np.asarray(im.convert('RGBA'), dtype=np.uint8).copy()


def _work_image(rgba):
    from PIL import Image
    h, w = rgba.shape[:2]
    side = max(h, w)
    if side > MAX_SIDE:
        f = MAX_SIDE / float(side)
        im = Image.fromarray(rgba, 'RGBA').convert('RGBa').resize((max(1, int(round(w * f))), max(1, int(round(h * f)))),
                                                                   Image.LANCZOS).convert('RGBA')
        return np.asarray(im, dtype=np.uint8).copy(), f
    if side < MIN_SIDE:
        f = int(min(4, math.ceil(MIN_SIDE / float(side))))
        im = Image.fromarray(rgba, 'RGBA').convert('RGBa').resize((w * f, h * f), Image.BICUBIC).convert('RGBA')
        return np.asarray(im, dtype=np.uint8).copy(), float(f)
    return rgba, 1.0


# ------------------------------------------------------------------ Hintergrund
def _linked(ok, eq_h, eq_v):
    """Zusammenhang ueber erlaubte Nachbarschaften: ok (H,W) Pixel, eq_h (H,W-1) / eq_v (H-1,W) erlaubte Uebergaenge.
    -> (Nummern (H,W) ab 1, 0 = nicht ok; Anzahl)."""
    from scipy import ndimage
    h, w = ok.shape
    grid = np.zeros((2 * h - 1, 2 * w - 1), dtype=bool)
    grid[::2, ::2] = ok
    grid[::2, 1::2] = eq_h & ok[:, 1:] & ok[:, :-1]
    grid[1::2, ::2] = eq_v & ok[1:] & ok[:-1]
    lab, n = ndimage.label(grid)
    return lab[::2, ::2], n


def _flood(rgb, seeds, ref, g, big, allowed):
    """Fuellung von den Startpixeln aus: von Pixel zu Pixel hoechstens g Unterschied (weiche Schatten laufen mit, harte
    Kanten halten auf) und insgesamt hoechstens 'big' dunkler bzw. big/4 heller als die Startfarbe."""
    ref = np.asarray(ref, dtype=np.int16)
    diff = np.abs(rgb - ref).max(2)
    darker = rgb.sum(2) <= int(ref.sum())
    ok = allowed & (diff <= np.where(darker, big, max(g, big / 4.0)))
    eq_h = np.abs(rgb[:, 1:] - rgb[:, :-1]).max(2) <= g
    eq_v = np.abs(rgb[1:] - rgb[:-1]).max(2) <= g
    lab, _n = _linked(ok, eq_h, eq_v)
    ids = np.unique(lab[seeds & ok])
    ids = ids[ids > 0]
    if len(ids) == 0:
        return np.zeros(ok.shape, dtype=bool)
    hit = np.zeros(_n + 1, dtype=bool)
    hit[ids] = True
    return hit[lab]


def _border_color(rgb, opaque):
    """Einheitliche Randfarbe? -> (Farbe, Startpixel) oder (None, None)."""
    h, w = opaque.shape
    frame = np.zeros((h, w), dtype=bool)
    b = 2 if min(h, w) > 8 else 1
    frame[:b] = frame[-b:] = True
    frame[:, :b] = frame[:, -b:] = True
    frame &= opaque
    px = rgb[frame]
    if len(px) < 16:
        return None, None
    key = (px[:, 0] >> 4) * 256 + (px[:, 1] >> 4) * 16 + (px[:, 2] >> 4)
    top = int(np.bincount(key).argmax())
    col = np.median(px[key == top], axis=0)
    near = np.abs(px - col).max(1) <= 16
    if near.mean() < 0.5:
        return None, None
    col = np.median(px[near], axis=0)
    seeds = frame & (np.abs(rgb - col).max(2) <= 16)
    return col, seeds


# ------------------------------------------------------------------ Palette
def _fine_palette(px, k=FINE):
    """Vordergrundpixel (n,3) uint8 -> feine Palette ueber ein Histogramm (5 Bit je Kanal) mit gewichtetem k-means in Lab."""
    idx = (px[:, 0].astype(np.int32) >> 3) * 1024 + (px[:, 1].astype(np.int32) >> 3) * 32 + (px[:, 2].astype(np.int32) >> 3)
    cnt = np.bincount(idx, minlength=32768)
    occ = np.flatnonzero(cnt)
    w = cnt[occ].astype(np.float64)
    mean = np.stack([np.bincount(idx, weights=px[:, c].astype(np.float64), minlength=32768)[occ] / w for c in range(3)], axis=1)
    lab = rgb_to_lab(mean)
    use = w >= max(1.0, 2e-5 * w.sum())
    if use.sum() < min(len(occ), k):
        use = np.ones(len(occ), dtype=bool)
    sw = np.sqrt(w) * use
    first = int(np.argmax(w))
    cen = [lab[first]]
    d2 = ((lab - lab[first]) ** 2).sum(1)
    for _ in range(1, k):
        sc = d2 * sw
        j = int(np.argmax(sc))
        if sc[j] <= 1.0:                          # nichts Unterscheidbares mehr uebrig
            break
        cen.append(lab[j])
        d2 = np.minimum(d2, ((lab - lab[j]) ** 2).sum(1))
    cen = np.array(cen)
    asg = None
    for _ in range(14):
        d = (lab ** 2).sum(1)[:, None] - 2.0 * lab @ cen.T + (cen ** 2).sum(1)[None]
        a2 = d.argmin(1)
        if asg is not None and np.array_equal(a2, asg):
            break
        asg = a2
        ws = np.bincount(asg, weights=w, minlength=len(cen))
        keep = ws > 0
        cen = np.stack([np.bincount(asg, weights=w * lab[:, c], minlength=len(cen)) for c in range(3)], axis=1)[keep] / ws[keep][:, None]
        if not keep.all():
            asg = None
    d = (lab ** 2).sum(1)[:, None] - 2.0 * lab @ cen.T + (cen ** 2).sum(1)[None]
    asg = d.argmin(1)
    ws = np.bincount(asg, weights=w, minlength=len(cen))
    return dict(occ=occ, lab=lab, asg=asg, cen=cen, w=ws)


def _rep(cen, w, g):
    """Farbe einer Gruppe feiner Farben: Mittel um die haeufigste herum (bleibt sauber statt 'matschig')."""
    g = np.asarray(g)
    c, ww = cen[g], w[g]
    d = np.sqrt(((c[:, None] - c[None]) ** 2).sum(2))
    j = int(np.argmax(((d < 10.0) * ww[None]).sum(1)))          # dichteste Stelle (nicht bloss der groesste Einzelwert)
    m = d[j] < 6.0
    return (c[m] * ww[m][:, None]).sum(0) / ww[m].sum()


def _reduce(cen, w, n, thr):
    """Feine Palette auf n Farben verdichten (kleine und aehnliche zuerst), danach alles unter 'thr' (Lab-Abstand) verschmelzen.
    -> Liste der Gruppen (Listen feiner Nummern)."""
    k = len(cen)
    groups = [[i] for i in range(k)]
    gw = (w / w.sum()).astype(np.float64)
    gm = np.array(cen, dtype=np.float64)
    alive = np.ones(k, dtype=bool)

    def merge(i, j):
        tw = gw[i] + gw[j]
        gm[i] = (gm[i] * gw[i] + gm[j] * gw[j]) / tw
        gw[i] = tw
        groups[i] += groups[j]
        groups[j] = None
        alive[j] = False

    left = k
    while left > max(1, int(n)):
        idx = np.flatnonzero(alive)
        mm, ww = gm[idx], gw[idx]
        d2 = ((mm[:, None] - mm[None]) ** 2).sum(2)
        cost = d2 * (ww[:, None] * ww[None] / (ww[:, None] + ww[None])) ** WARD_P
        np.fill_diagonal(cost, np.inf)
        i, j = np.unravel_index(int(np.argmin(cost)), cost.shape)
        merge(int(idx[min(i, j)]), int(idx[max(i, j)]))
        left -= 1
    if thr > 0:
        rp = {int(i): _rep(cen, w, groups[i]) for i in np.flatnonzero(alive)}
        while left > 1:
            idx = np.flatnonzero(alive)
            rr = np.array([rp[int(i)] for i in idx])
            d = np.sqrt(((rr[:, None] - rr[None]) ** 2).sum(2))
            np.fill_diagonal(d, np.inf)
            i, j = np.unravel_index(int(np.argmin(d)), d.shape)
            if d[i, j] >= thr:
                break
            a, b = int(idx[min(i, j)]), int(idx[max(i, j)])
            merge(a, b)
            rp[a] = _rep(cen, w, groups[a])
            left -= 1
    return [groups[int(i)] for i in np.flatnonzero(alive)]


# ------------------------------------------------------------------ Flaechen bereinigen
def _strong(lab, n):
    """Pixel, die in einem n x n grossen Block gleicher Farbe liegen."""
    from scipy import ndimage
    if n <= 1:
        return np.ones(lab.shape, dtype=bool)
    lo = ndimage.minimum_filter(lab, size=n, mode='constant', cval=-3)
    hi = ndimage.maximum_filter(lab, size=n, mode='constant', cval=-3)
    return ndimage.maximum_filter((lo == hi).view(np.uint8), size=n, mode='constant', cval=0, origin=0 if n % 2 else -1) > 0


def _edge_pixels(lab, grow):
    """Vordergrundpixel, die hoechstens 'grow' Schritte von einer Farbgrenze entfernt sind."""
    from scipy import ndimage
    e = np.zeros(lab.shape, dtype=bool)
    d = lab[:, 1:] != lab[:, :-1]
    e[:, 1:] |= d
    e[:, :-1] |= d
    d = lab[1:] != lab[:-1]
    e[1:] |= d
    e[:-1] |= d
    if grow > 0:
        e = ndimage.binary_dilation(e, structure=np.ones((3, 3), dtype=bool), iterations=grow)
    return e & (lab >= 0)


def _defringe(lab, binloc, dist, pal_lab, r):
    """Saeume zwischen zwei Farben aufloesen: ein hoechstens r Pixel breiter Streifen, dessen Farbe ZWISCHEN den Farben
    links und rechts von ihm liegt, ist die Kantenglaettung des Bildes. Jedes seiner Pixel geht an die Seite, deren
    Farbe seiner eigenen (im Bild) naeher ist."""
    n = len(pal_lab)
    if n < 3 or r < 1:
        return lab
    pd = np.sqrt(((pal_lab[:, None] - pal_lab[None]) ** 2).sum(2))
    between = (pd[:, :, None] + pd[:, None, :]) <= 1.25 * pd[None, :, :] + 1e-9     # [p, a, b]: p liegt zwischen a und b
    ys, xs = np.nonzero(_edge_pixels(lab, r - 1))
    if len(ys) == 0:
        return lab
    h, w = lab.shape
    lp = np.full((h + 2 * r, w + 2 * r), -2, dtype=lab.dtype)
    lp[r:r + h, r:r + w] = lab
    own = lab[ys, xs]
    bl = binloc[ys, xs]
    best = np.full(len(ys), np.inf, dtype=np.float32)
    new = own.copy()
    for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
        side = []
        for sg in (1, -1):
            first = np.full(len(ys), -9, dtype=lab.dtype)
            for st in range(1, r + 1):
                sh = lp[ys + r + sg * st * dy, xs + r + sg * st * dx]
                m = (first == -9) & (sh != own)
                first[m] = sh[m]
            side.append(first)
        a, b = side
        ok = (a >= 0) & (b >= 0) & (a != b)
        a0, b0 = np.where(ok, a, 0), np.where(ok, b, 0)
        ok &= between[own, a0, b0]
        da, db = dist[bl, a0], dist[bl, b0]
        cd = np.minimum(da, db)
        up = ok & (cd < best)
        new[up] = np.where(da <= db, a0, b0)[up]
        best[up] = cd[up]
    out = lab.copy()
    out[ys, xs] = new
    return out


def _ring(lab, binloc, dist, k):
    """Rand zum Hintergrund: schmale Streifen (hoechstens k Pixel) direkt am Hintergrund sind meist Mischfarben aus
    Motiv und Hintergrund bzw. Schatten -> sie uebernehmen die Farbe des Motivs dahinter."""
    from scipy import ndimage
    fg = lab >= 0
    if k < 1 or fg.all() or not fg.any():
        return lab
    deep = ndimage.binary_erosion(fg, structure=np.ones((3, 3), dtype=bool), iterations=k, border_value=1)
    todo = fg & ~deep
    if not todo.any():
        return lab
    todo &= ~_strong(lab, k + 1)
    ys, xs = np.nonzero(todo)
    if len(ys) == 0:
        return lab
    h, w = lab.shape
    cur = np.full((h + 2, w + 2), -1, dtype=lab.dtype)
    cur[1:-1, 1:-1] = lab
    cur[ys + 1, xs + 1] = -1
    own = lab[ys, xs]
    bl = binloc[ys, xs]
    alive = np.ones(len(ys), dtype=bool)
    for _ in range(k + 1):
        best = np.full(len(ys), np.inf, dtype=np.float32)
        got = np.full(len(ys), -1, dtype=lab.dtype)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            sh = cur[ys + 1 + dy, xs + 1 + dx]
            ok = alive & (sh >= 0)
            d = np.where(sh == own, -1.0, dist[bl, np.maximum(sh, 0)])          # eigene Farbe dahinter: behalten
            up = ok & (d < best)
            got[up] = sh[up]
            best[up] = d[up]
        hit = got >= 0
        if not hit.any():
            break
        cur[ys[hit] + 1, xs[hit] + 1] = got[hit]
        alive &= ~hit
    cur[ys[alive] + 1, xs[alive] + 1] = own[alive]
    return cur[1:-1, 1:-1].copy()


def _components(lab):
    """Zusammenhaengende Flaechen gleicher Farbe (4er-Nachbarschaft) -> (Nummern ab 1, 0 = Hintergrund; Anzahl)."""
    return _linked(lab >= 0, lab[:, 1:] == lab[:, :-1], lab[1:] == lab[:-1])


def _despeckle(lab, min_area, thin=True, rounds=4):
    """Flaechen unter min_area Pixel gehen an den Nachbarn mit der laengsten gemeinsamen Grenze (ohne farbigen Nachbarn:
    an den Hintergrund). thin: ebenso Flaechen, die nirgends breiter als 2 Pixel sind (Reste duenner Linien)."""
    from scipy import ndimage
    if min_area <= 1 and not thin:
        return lab
    n_lab = int(lab.max()) + 2
    for _ in range(rounds):
        comp, n = _components(lab)
        area = np.bincount(comp.ravel(), minlength=n + 1)
        small = area < min_area
        if thin:
            core = ndimage.minimum_filter(lab, size=3, mode='nearest') == ndimage.maximum_filter(lab, size=3, mode='nearest')
            small |= np.bincount(comp[core], minlength=n + 1) == 0
        small[0] = False
        if not small.any():
            break
        ca, la = [], []
        y, x = np.nonzero(comp[:, 1:] != comp[:, :-1])
        ca += [comp[y, x], comp[y, x + 1]]
        la += [lab[y, x + 1], lab[y, x]]
        y, x = np.nonzero(comp[1:] != comp[:-1])
        ca += [comp[y, x], comp[y + 1, x]]
        la += [lab[y + 1, x], lab[y, x]]
        ca, la = np.concatenate(ca), np.concatenate(la)
        m = small[ca]
        if not m.any():
            break
        uk, cnt = np.unique(ca[m].astype(np.int64) * n_lab + (la[m].astype(np.int64) + 1), return_counts=True)
        cid, nl = uk // n_lab, uk % n_lab - 1
        score = cnt + (nl >= 0) * 10 ** 9
        order = np.lexsort((score, cid))
        cs = cid[order]
        last = np.r_[cs[1:] != cs[:-1], True]
        best = np.full(n + 1, -2, dtype=np.int64)
        best[cs[last]] = nl[order][last]
        tgt = best[comp]
        m = small[comp] & (tgt > -2)
        lab = lab.copy()
        lab[m] = tgt[m].astype(lab.dtype)
    return lab


# ------------------------------------------------------------------ Grenzketten
def _unit(x, y):
    n = math.hypot(x, y)
    return (x / n, y / n) if n > 1e-12 else (0.0, 0.0)


def _fit(q, t1, t2, tol2, lin, out, sub=False, f1=False, f2=False):
    """Punktfolge q (n,2) -> Strecken / Kubik-Kurven an 'out' (kleinste Quadrate, Parameter nach der Bogenlaenge, bei Bedarf
    teilen). t1 / t2 = Endtangenten (t2 zeigt vom Ende zurueck in die Kurve); f1 / f2 = das Ende ist frei (eine Ecke oder ein
    Knotenpunkt: dort ist keine Richtung vorgegeben). An Teilungsstellen gilt die Tangente fuer beide Seiten -> kein Knick.
    lin: so weit darf ein Stueck zwischen zwei Ecken von der Geraden abweichen, um eine Strecke zu werden; nach einer
    Teilung (sub) gilt ein Viertel davon - sonst bekaeme ein Bogen flache Stellen."""
    n = len(q)
    x0, y0, x3, y3 = float(q[0, 0]), float(q[0, 1]), float(q[-1, 0]), float(q[-1, 1])
    if n <= 2:
        out.append(('L', (x3, y3)))
        return
    xs, ys = q[:, 0], q[:, 1]
    cx, cy = x3 - x0, y3 - y0
    ln = math.hypot(cx, cy)
    if ln > 1e-9:
        dev = np.abs((xs - x0) * cy - (ys - y0) * cx)
        lim = 0.25 * lin if sub else lin
        if float(dev.max()) <= lim * ln:
            pr = (xs - x0) * cx + (ys - y0) * cy
            if float(pr.min()) >= -lin * ln and float(pr.max()) <= ln * ln + lin * ln:
                out.append(('L', (x3, y3)))
                return
    d = np.hypot(np.diff(xs), np.diff(ys))
    u = np.empty(n)
    u[0] = 0.0
    np.cumsum(d, out=u[1:])
    tot = float(u[-1])
    if tot < 1e-9:
        out.append(('L', (x3, y3)))
        return
    u /= tot
    imax = n // 2
    for it in range(3):
        v = 1.0 - u
        b0, b3 = v * v * v, u * u * u
        b1 = 3.0 * u * v * v
        b2 = 3.0 * u * u * v
        s11, s22, s12 = float(b1 @ b1), float(b2 @ b2), float(b1 @ b2)
        rx = xs - x0 * b0 - x3 * b3                     # = c1 * b1 + c2 * b2 (gesucht)
        ry = ys - y0 * b0 - y3 * b3
        g1x, g1y, g2x, g2y = float(b1 @ rx), float(b1 @ ry), float(b2 @ rx), float(b2 @ ry)
        c1 = c2 = None
        if f1 and f2:
            det = s11 * s22 - s12 * s12
            if abs(det) > 1e-12 and n >= 4:
                c1 = ((g1x * s22 - g2x * s12) / det, (g1y * s22 - g2y * s12) / det)
                c2 = ((s11 * g2x - s12 * g1x) / det, (s11 * g2y - s12 * g1y) / det)
        elif f2 and s22 > 1e-12:                        # Anfang mit Richtung t1, Ende frei
            # c1 = p0 + a * t1; c2 frei: a aus der verkleinerten Gleichung, dann c2
            hx, hy = g1x - x0 * s11, g1y - y0 * s11     # b1 . (r - p0 * b1)
            kx, ky = g2x - x0 * s12, g2y - y0 * s12     # b2 . (r - p0 * b1)
            den = s11 - s12 * s12 / s22
            if den > 1e-12:
                a = ((hx * t1[0] + hy * t1[1]) - s12 / s22 * (kx * t1[0] + ky * t1[1])) / den
                if a > 1e-3 * tot:
                    c1 = (x0 + a * t1[0], y0 + a * t1[1])
                    c2 = ((g2x - c1[0] * s12) / s22, (g2y - c1[1] * s12) / s22)
        elif f1 and s11 > 1e-12:                        # Anfang frei, Ende mit Richtung t2
            hx, hy = g2x - x3 * s22, g2y - y3 * s22
            kx, ky = g1x - x3 * s12, g1y - y3 * s12
            den = s22 - s12 * s12 / s11
            if den > 1e-12:
                a = ((hx * t2[0] + hy * t2[1]) - s12 / s11 * (kx * t2[0] + ky * t2[1])) / den
                if a > 1e-3 * tot:
                    c2 = (x3 + a * t2[0], y3 + a * t2[1])
                    c1 = ((g1x - c2[0] * s12) / s11, (g1y - c2[1] * s12) / s11)
        if c1 is not None and max(math.hypot(c1[0] - x0, c1[1] - y0), math.hypot(c2[0] - x3, c2[1] - y3)) > 2.0 * tot:
            c1 = None                                   # Ausreisser: lieber mit geschaetzten Tangenten
        if c1 is None:                                  # beide Enden mit Richtung (Schneider)
            t12 = t1[0] * t2[0] + t1[1] * t2[1]
            tx, ty = rx - x0 * b1 - x3 * b2, ry - y0 * b1 - y3 * b2
            r0 = float(b1 @ (tx * t1[0] + ty * t1[1]))
            r1 = float(b2 @ (tx * t2[0] + ty * t2[1]))
            c01 = s12 * t12
            det = s11 * s22 - c01 * c01
            if abs(det) > 1e-12:
                a1, a2 = (r0 * s22 - r1 * c01) / det, (s11 * r1 - c01 * r0) / det
            else:
                a1 = a2 = tot / 3.0
            if a1 < 1e-3 * tot or a2 < 1e-3 * tot or a1 > 2.0 * tot or a2 > 2.0 * tot:
                a1 = a2 = tot / 3.0
            c1 = (x0 + a1 * t1[0], y0 + a1 * t1[1])
            c2 = (x3 + a2 * t2[0], y3 + a2 * t2[1])
        ex = c1[0] * b1 + c2[0] * b2 - rx
        ey = c1[1] * b1 + c2[1] * b2 - ry
        e2 = ex * ex + ey * ey
        imax = int(e2.argmax())
        err = float(e2[imax])
        if err <= tol2:
            out.append(('C', (float(c1[0]), float(c1[1])), (float(c2[0]), float(c2[1])), (x3, y3)))
            return
        if err > 9.0 * tol2 or it == 2:
            break
        c1x, c1y, c2x, c2y = c1[0], c1[1], c2[0], c2[1]
        d1x = 3.0 * ((c1x - x0) * v * v + 2.0 * (c2x - c1x) * u * v + (x3 - c2x) * u * u)
        d1y = 3.0 * ((c1y - y0) * v * v + 2.0 * (c2y - c1y) * u * v + (y3 - c2y) * u * u)
        d2x = 6.0 * ((c2x - 2.0 * c1x + x0) * v + (x3 - 2.0 * c2x + c1x) * u)
        d2y = 6.0 * ((c2y - 2.0 * c1y + y0) * v + (y3 - 2.0 * c2y + c1y) * u)
        den = d1x * d1x + d1y * d1y + ex * d2x + ey * d2y
        un = np.clip(u - (ex * d1x + ey * d1y) / np.where(np.abs(den) < 1e-12, 1.0, den), 0.0, 1.0)
        un[0], un[-1] = 0.0, 1.0
        if (np.diff(un) <= 0).any():
            break
        u = un
    if n == 3:
        out.append(('L', (float(q[1, 0]), float(q[1, 1]))))
        out.append(('L', (x3, y3)))
        return
    i = min(max(imax, 1), n - 2)
    w = min(i, n - 1 - i, max(1, n // 12))              # Tangente an der Teilung ueber ein Stueck Weg (ruhiger)
    tc = _unit(float(q[i - w, 0] - q[i + w, 0]), float(q[i - w, 1] - q[i + w, 1]))
    if tc == (0.0, 0.0):
        tc = _unit(float(q[i - 1, 0] - q[i, 0]), float(q[i - 1, 1] - q[i, 1]))
    _fit(q[:i + 1], t1, tc, tol2, lin, out, True, f1, False)
    _fit(q[i:], (-tc[0], -tc[1]), t2, tol2, lin, out, True, False, f2)


def _merge_lines(start, segs):
    """Aufeinanderfolgende Strecken gleicher Richtung zusammenfassen."""
    out = []
    px, py = start
    for s in segs:
        if s[0] == 'L' and out and out[-1][0] == 'L':
            ax, ay = out[-2][-1] if len(out) > 1 else start
            bx, by = out[-1][1]
            cx, cy = s[1]
            if abs((bx - ax) * (cy - by) - (by - ay) * (cx - bx)) < 1e-9 and (bx - ax) * (cx - bx) + (by - ay) * (cy - by) > 0:
                out[-1] = s
                continue
        out.append(s)
    return out


def _trace(reg, smooth, corner_deg, tol):
    """Flaechenbild reg (H,W; -1 = Hintergrund) -> Ketten: dict(a, b Knoten; left, right Flaeche; start; segs; closed)."""
    h, w = reg.shape
    rp = np.full((h + 2, w + 2), -1, dtype=np.int32)
    rp[1:-1, 1:-1] = reg
    up, dn = rp[:-1, 1:-1], rp[1:, 1:-1]               # waagrechte Kanten: Zeilenlinie 0..h, Spalte 0..w-1
    lf, rt = rp[1:-1, :-1], rp[1:-1, 1:]               # senkrechte Kanten: Zeile 0..h-1, Spaltenlinie 0..w
    hi, hj = np.nonzero(up != dn)
    vi, vj = np.nonzero(lf != rt)
    wn = w + 1
    n1 = np.concatenate([hi * wn + hj, vi * wn + vj]).astype(np.int64)
    n2 = np.concatenate([hi * wn + hj + 1, (vi + 1) * wn + vj]).astype(np.int64)
    # Richtung n1 -> n2: waagrecht nach +x (links davon = oben), senkrecht nach +y (links davon = die rechte Zelle)
    rl = np.concatenate([up[hi, hj], rt[vi, vj]])
    rr = np.concatenate([dn[hi, hj], lf[vi, vj]])
    ne = len(n1)
    if ne == 0:
        return []
    nodes, inv = np.unique(np.concatenate([n1, n2]), return_inverse=True)
    ea, eb = inv[:ne], inv[ne:]
    deg = np.bincount(inv, minlength=len(nodes))
    order = np.argsort(inv, kind='stable')
    es = (order % ne).tolist()
    st = (np.cumsum(deg) - deg).tolist()
    al, bl, dl = ea.tolist(), eb.tolist(), deg.tolist()
    rll, rrl = rl.tolist(), rr.tolist()
    seen = bytearray(ne)
    raw = []                                           # (Knotenfolge, links, rechts)

    def walk(v, e):
        fwd = al[e] == v
        seq = [v]
        while True:
            seen[e] = 1
            v = bl[e] if al[e] == v else al[e]
            seq.append(v)
            if dl[v] != 2:
                break
            s = st[v]
            e2 = es[s + 1] if es[s] == e else es[s]
            if seen[e2]:
                break
            e = e2
        return seq, fwd

    for v in np.flatnonzero(deg != 2).tolist():
        for k in range(st[v], st[v] + dl[v]):
            e = es[k]
            if not seen[e]:
                seq, fwd = walk(v, e)
                raw.append((seq, rll[e] if fwd else rrl[e], rrl[e] if fwd else rll[e]))
    for e in range(ne):
        if not seen[e]:
            seq, fwd = walk(al[e], e)
            raw.append((seq, rll[e] if fwd else rrl[e], rrl[e] if fwd else rll[e]))
    # alle Punkte hintereinander, damit Ecken und Glaetten fuer alle Ketten auf einmal rechnen
    closed = np.array([len(s) > 2 and s[0] == s[-1] and dl[s[0]] == 2 for s, _l, _r in raw], dtype=bool)
    lens = np.array([len(s) - (1 if c else 0) for (s, _l, _r), c in zip(raw, closed)], dtype=np.int64)
    offs = np.concatenate([[0], np.cumsum(lens)])
    flat = np.concatenate([np.asarray(s[:-1] if c else s, dtype=np.int64) for (s, _l, _r), c in zip(raw, closed)])
    lat = nodes[flat]
    pts = np.stack([(lat % wn).astype(np.float64), (lat // wn).astype(np.float64)], axis=1)
    m = len(pts)
    starts, ends = offs[:-1], offs[1:] - 1
    prev = np.arange(m) - 1
    nxt = np.arange(m) + 1
    prev[starts] = np.where(closed, ends, starts)
    nxt[ends] = np.where(closed, starts, ends)
    fixed = np.zeros(m, dtype=bool)
    fixed[starts[~closed]] = True
    fixed[ends[~closed]] = True
    if smooth <= 0:
        fixed[:] = True
    else:
        if corner_deg < 179.0:
            s = pts
            for _ in range(2):
                sn = 0.25 * s[prev] + 0.5 * s + 0.25 * s[nxt]
                sn[fixed] = s[fixed]
                s = sn
            k = 3
            pk, nk = prev, nxt
            hops_p, hops_n = [prev], [nxt]
            for _ in range(k - 1):
                pk, nk = prev[pk], nxt[nk]
                hops_p.append(pk)
                hops_n.append(nk)
            a = s - s[pk]
            b = s[nk] - s
            ang = np.degrees(np.arctan2(np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]), a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1]))
            ang[((a ** 2).sum(1) < 1e-12) | ((b ** 2).sum(1) < 1e-12)] = 0.0
            cor = ang >= corner_deg
            for hp, hn in zip(hops_p, hops_n):
                cor &= (ang >= ang[hp]) & (ang > ang[hn])
            cor &= ~fixed & ~fixed[prev] & ~fixed[nxt] & ~fixed[hops_p[1]] & ~fixed[hops_n[1]]
            small = np.repeat(closed & (lens < 14), lens)            # winzige Ringe bleiben rund
            cor &= ~small
            fixed |= cor
        for _ in range(int(smooth)):
            pn = 0.25 * pts[prev] + 0.5 * pts + 0.25 * pts[nxt]
            pn[fixed] = pts[fixed]
            pts = pn
    tol2, lin = tol * tol, min(tol, 0.6)
    chains = []
    fx_all = fixed
    for ci, (seq, left, right) in enumerate(raw):
        o, n, cl = int(offs[ci]), int(lens[ci]), bool(closed[ci])
        q = pts[o:o + n]
        segs = []
        if cl:
            fx = np.flatnonzero(fx_all[o:o + n])
            if len(fx) == 0:
                qq = np.vstack([q, q[:1]])
                t1 = _unit(float(q[1, 0] - q[-1, 0]), float(q[1, 1] - q[-1, 1]))
                _fit(qq, t1, (-t1[0], -t1[1]), tol2, lin, segs, True)
                start = (float(q[0, 0]), float(q[0, 1]))
            else:
                qq = np.vstack([np.roll(q, -int(fx[0]), axis=0), q[fx[0]:fx[0] + 1]])
                cuts = (fx - fx[0]).tolist() + [n]
                start = (float(qq[0, 0]), float(qq[0, 1]))
                for s0, s1 in zip(cuts[:-1], cuts[1:]):
                    _piece(qq[s0:s1 + 1], tol2, lin, segs)
        else:
            start = (float(q[0, 0]), float(q[0, 1]))
            if n == 2:
                segs.append(('L', (float(q[1, 0]), float(q[1, 1]))))
            else:
                cuts = np.flatnonzero(fx_all[o:o + n]).tolist()
                for s0, s1 in zip(cuts[:-1], cuts[1:]):
                    _piece(q[s0:s1 + 1], tol2, lin, segs)
        if smooth <= 0:
            segs = _merge_lines(start, segs)
        chains.append(dict(a=int(nodes[seq[0]]), b=int(nodes[seq[-1]]), left=int(left), right=int(right), start=start,
                           segs=segs, closed=cl))
    return chains


def _piece(q, tol2, lin, out):
    n = len(q)
    if n <= 2:
        out.append(('L', (float(q[-1, 0]), float(q[-1, 1]))))
        return
    m = min(n - 1, max(3, n // 8))
    t1 = _unit(float(q[m, 0] - q[0, 0]), float(q[m, 1] - q[0, 1]))
    t2 = _unit(float(q[-1 - m, 0] - q[-1, 0]), float(q[-1 - m, 1] - q[-1, 1]))
    _fit(q, t1, t2, tol2, lin, out, False, True, True)       # zwischen zwei Ecken / Knoten: beide Enden frei


def _reverse(start, segs):
    """Kette rueckwaerts: -> (neuer Start, Abschnitte)."""
    pts = [start] + [s[-1] for s in segs]
    out = []
    for i in range(len(segs) - 1, -1, -1):
        s = segs[i]
        out.append(('L', pts[i]) if s[0] == 'L' else ('C', s[2], s[1], pts[i]))
    return pts[-1], out


def _loops(chains, shape_of, n_shapes):
    """Ketten zu geschlossenen Umrissen je Form verbinden (Flaeche immer links). Ketten zwischen zwei Flaechen derselben
    Form entfallen. -> je Form eine Liste von (start, segs, True)."""
    uses = [[] for _ in range(n_shapes)]
    rev = {}
    for ci, ch in enumerate(chains):
        sa = int(shape_of[ch['left']]) if ch['left'] >= 0 else -1
        sb = int(shape_of[ch['right']]) if ch['right'] >= 0 else -1
        if sa == sb:
            continue
        if sa >= 0:
            uses[sa].append((ci, False))
        if sb >= 0:
            uses[sb].append((ci, True))
    out = []
    for us in uses:
        subs = []
        outs = {}
        opened = []
        for ci, rv in us:
            ch = chains[ci]
            if rv and ci not in rev:
                rev[ci] = _reverse(ch['start'], ch['segs'])
            start, segs = rev[ci] if rv else (ch['start'], ch['segs'])
            if ch['closed']:
                subs.append((start, list(segs), True))
            else:
                a, b = (ch['b'], ch['a']) if rv else (ch['a'], ch['b'])
                item = [a, b, start, segs, False]
                outs.setdefault(a, []).append(item)
                opened.append(item)
        for item in opened:
            if item[4]:
                continue
            item[4] = True
            first, cur = item[0], item[1]
            segs = list(item[3])
            guard = 0
            while cur != first and guard < 10 ** 6:
                guard += 1
                nx = None
                lst = outs.get(cur, ())
                for cand in lst:
                    if not cand[4]:
                        nx = cand
                        break
                if nx is None:
                    break
                nx[4] = True
                segs += nx[3]
                cur = nx[1]
            subs.append((item[2], segs, True))
        out.append(subs)
    return out


def flatten_sub(sub, tol):
    """Ein Teilpfad -> (n,2)-Feld."""
    from . import svgimport as sv
    r = sv.flatten([sub], tol)
    return r[0] if r else None


# ------------------------------------------------------------------ Modell: Hilfen
def _num_text(v):
    return ('%.3f' % float(v)).rstrip('0').rstrip('.')


def magnet_text(form, a, b, h):
    """Kurzer Name eines Magneten, z. B. 'Ø 10 x 2 mm'."""
    if form == 'round':
        return 'Ø %s x %s mm' % (_num_text(a), _num_text(h))
    if form == 'square':
        return '%s x %s x %s mm' % (_num_text(a), _num_text(a), _num_text(h))
    return '%s x %s x %s mm' % (_num_text(a), _num_text(b), _num_text(h))


def magnet_reach(form, a, b, tol):
    """Groesster Abstand vom Mittelpunkt bis zum Rand der Aussparung (mm)."""
    if form == 'round':
        return a / 2.0 + tol
    if form == 'square':
        return math.hypot(a / 2.0 + tol, a / 2.0 + tol)
    return math.hypot(a / 2.0 + tol, b / 2.0 + tol)


def _poly_area(a):
    x, y = a[:, 0], a[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def contour_color(colors, want):
    """Konturfarbe unter den Farben der Formen ('#rrggbb'): genau diese, sonst die naechste (CIELAB) - so bleibt eine gewaehlte
    Farbe auch nach dem Neurechnen der Palette gueltig. Standard '#000000' (nichts gewaehlt) = die dunkelste Farbe (kleinstes
    L*; die naechste zu Schwarz waere oft ein Grau statt einer gesaettigten dunklen Kontur, Einhorn: #0f0648 gegen #333333).
    -> '#rrggbb' klein oder None"""
    uniq = sorted({str(c).lower() for c in colors})
    if not uniq:
        return None
    try:
        w = hex_of(rgb_of(str(want or '#000000')))
    except (TypeError, ValueError):
        w = '#000000'
    if w in uniq:
        return w
    lab = rgb_to_lab(np.array([rgb_of(c) for c in uniq], dtype=np.float64))
    if w == '#000000':
        return uniq[int(np.argmin(lab[:, 0]))]
    t = rgb_to_lab(np.array([rgb_of(w)], dtype=np.float64))
    return uniq[int(np.argmin(((lab - t) ** 2).sum(1)))]


def _contour(base, ci, d):
    """Konturverstaerkung (in place), siehe _contour_move. Danach jede Flaeche bereinigen (_clean): die Booleschen Rechnungen
    lassen Nadel-Dreiecke ohne Breite stehen, und an einem einzigen scheitert jeder spaetere Versatz der ganzen Flaeche - die
    Toleranz liess so ganze Teile verschwinden (Pruefung 0.137.0: Frieren einzeln +0,1, "Rot 1" 69 mm2 -> 0)."""
    _contour_move(base, ci, d)
    for b in base:
        b[1] = _clean(b[1])


def _clean(cs):
    """Linienzuege ohne Breite entfernen (Punkte naeher als 1 nm an der Linie ihrer Nachbarn). Ein Nadel-Dreieck von
    9e-10 mm2 bei 0,48 mm Laenge macht offset() der ganzen Flaeche leer oder sogar negativ (Clipper-Ganzzahlraster 1e-8)."""
    return cs if cs.is_empty() else cs.simplify(1e-6)


def _contour_move(base, ci, d):
    """Konturverstaerkung (in place): base = [[Form, CrossSection], ...], ci = Nummern der Formen in Konturfarbe, d in mm.
    d > 0: die Kontur waechst um d in die angrenzenden Teile (nur innerhalb des Motivs - Umriss und Loecher bleiben), die
    Nachbarn verlieren genau diese Flaeche. d < 0: die Nachbarn wachsen um |d| in die Kontur (wo zwei Nachbarn sich treffen,
    bekommt die Farbe mit der groesseren Flaeche sie). Am Rand des Motivs bleibt die Kontur stehen. Keine Ueberlappung,
    Summe = Motiv. Gewachsen wird geodaetisch (_grow): nie durch ein Nachbarteil oder ueber eine Luecke im Motiv hinweg.
    Mehrere Formen einer Farbe (nicht zusammengefasst) ergeben dieselbe Flaeche wie eine zusammengefasste."""
    import manifold3d as m
    cset = set(ci)
    C = m.CrossSection.batch_boolean([base[i][1] for i in ci], m.OpType.Add) if len(ci) > 1 else base[ci[0]][1]
    # viele Teile (Farben nicht zusammengefasst, Fotos): jedes Teil rechnet nur mit den Kacheln in seiner Naehe
    depth = 0 if len(base) < 40 else min(8, int(math.log2(len(base))) - 1)
    Ct = _tiles(C, depth)
    got = []                                            # neu verteilte Flaeche: [(Huelle, Stueck)]
    r = abs(d)

    def wide(bb):                                       # Huelle samt allem, was das Wachstum erreichen kann
        return (bb[0] - r - 0.01, bb[1] - r - 0.01, bb[2] + r + 0.01, bb[3] + r + 0.01)

    if d > 0:
        rest = [b[1] for i, b in enumerate(base) if i not in cset and not b[1].is_empty()]
        if not rest:
            return
        D = (m.CrossSection.batch_boolean(rest, m.OpType.Add) if len(rest) > 1 else rest[0]) - C   # Motiv ohne Kontur
        Dt = _tiles(D, depth)
        M = C + D
        Mt = _tiles(M, depth)
        for i in sorted(ci, key=lambda i: -base[i][1].area()):
            s = base[i][1]
            if s.is_empty():
                continue
            R = s.offset(r, m.JoinType.Round, 2.0, 24)  # gerade erreichbar
            bb = R.bounds()
            dom = _near(Dt, bb, D)
            if dom is None:
                continue
            # Hindernis ist hier nur Hintergrund (Luecken, Loecher, aussen). Keiner in Reichweite: der gerade Weg ist frei, ein
            # Versatz genuegt (Fotos: 1137 kleine Flecken, +1 mm 13,9 s schrittweise). Spalten schmaler als ein Schritt
            # zaehlen nicht - die springt auch der Schrittweg.
            mt = _near(Mt, bb, M)
            gap = R - mt if mt is not None else R
            if not gap.is_empty():
                gap = _clean(gap).offset(-0.4 * CONT_STEP, m.JoinType.Miter, 2.0)
            if gap.is_empty():
                g = _touching(_clean(R ^ dom), s)       # (hinter Spalten schmaler als ein Schritt: nur was anhaengt)
            else:
                g = _grow(s, dom, r, thin=False)        # (Gebiet ohne Nadeln: die Formen selbst)
            # durch das Wachstum anderer Formen der Konturfarbe darf es hindurch (wie zusammengefasst), vergeben wird nur der Rest
            near = _near(got, g.bounds()) if g is not None else None
            if near is not None:
                g = g - near
            if g is not None and not g.is_empty():
                base[i][1] = base[i][1] + g
                got.extend(_tiles(g, depth))
        # gewachsene Kontur neu in Kacheln (das Wachstum des grossen Liniennetzes ist EIN Stueck, das bei jedem Teil laege)
        gw = C if not got else C + m.CrossSection.batch_boolean([t for _b, t in got], m.OpType.Add)
        grown = _tiles(gw, depth)
        for i, b in enumerate(base):
            if i not in cset and not b[1].is_empty():
                near = _near(grown, b[1].bounds(), gw)
                if near is not None:
                    b[1] = b[1] - near
    else:
        bycol = {}
        for i in sorted((i for i in range(len(base)) if i not in cset and not base[i][1].is_empty()),
                        key=lambda i: -base[i][1].area()):
            bycol.setdefault(str(base[i][0]['color']).lower(), []).append(i)
        # die Farbe mit der groesseren Flaeche zuerst (zusammengefasst ist jede Farbe EIN Teil); Formen derselben Farbe
        # duerfen durch ihr Wachstum hindurch, fremdes Wachstum ist gesperrt
        for col in sorted(bycol, key=lambda c: -sum(base[i][1].area() for i in bycol[c])):
            mine = []
            for i in bycol[col]:
                bb = wide(base[i][1].bounds())
                dom = _near(Ct, bb, C)
                if dom is None:
                    continue
                near = _near(got, bb)
                if near is not None:
                    dom = dom - near
                g = _grow(base[i][1], dom, r) if not dom.is_empty() else None
                near = _near(mine, g.bounds()) if g is not None else None
                if near is not None:
                    g = g - near
                if g is not None and not g.is_empty():
                    base[i][1] = base[i][1] + g
                    mine.extend(_tiles(g, depth))
            got.extend(mine)
        if got:
            gall = m.CrossSection.batch_boolean([t for _b, t in got], m.OpType.Add) if len(got) > 1 else got[0][1]
            for i in ci:
                near = _near(got, base[i][1].bounds(), gall) if not base[i][1].is_empty() else None
                if near is not None:
                    base[i][1] = base[i][1] - near


def _grow(src, dom, dist, eps=2e-3, thin=True):
    """Geodaetisch wachsen: alles von dom, was von src aus auf einem Weg der Laenge <= dist INNERHALB von dom erreichbar ist,
    in Schritten <= CONT_STEP (je Schritt wird nur die neue Front versetzt). Ein einziger Versatz um dist griffe durch duenne
    Nachbarteile und ueber Luecken im Motiv hinweg (Pruefung 0.137.0, zwei Runden: weisse Sichel in Frierens Wange, Blau
    hinter einem Flieder-Streifen, Keil ueber eine Hintergrund-Luecke); ein Stueck nur zu nehmen, wenn es src beruehrt,
    reicht nicht - es haengt oft ueber eine Kreuzung am eigenen Wachstum. Vergeben wird alles Erreichte, weiter waechst aber
    nur, was breiter als 2*eps ist (thin): Nadeln (Sehnen runder Versaetze) leiten nicht weiter. Sperren schmaler als ein Schritt
    (unter 0,05 mm) ueberspringt es. Die Front wird vereinfacht (0,1 µm) und spitz geoeffnet: runde Versaetze von Boegen
    verdoppelten sonst je Schritt die Ecken (Frieren +0,25: 2 Mio. Ecken, 49 s). -> CrossSection oder None"""
    import manifold3d as m
    J, Mi = m.JoinType.Round, m.JoinType.Miter
    k = max(1, int(math.ceil(dist / CONT_STEP - 1e-9)))
    st = dist / k
    front, out, prev = _clean(src), None, None
    for _ in range(k):
        o = front.offset(st, J, 2.0, 24)
        g = o ^ dom
        if prev is not None and not g.is_empty():
            # neu ist nur, was der vorige Versatz nicht erreichte: er deckt alles ab, wohin dieser zurueckreicht (die
            # letzten Fronten einzeln abzuziehen liess Tausende Splitter an alten Grenzen stehen)
            g = g - prev
        if g.is_empty():
            break
        out = g if out is None else out + g             # (schrittweise - batch_boolean ueber alle Ringe: 7x langsamer)
        prev = o
        front = g.simplify(1e-4)                         # (auch: Nadel-Dreiecke vergiften den naechsten Versatz)
        if thin and not front.is_empty():
            front = _clean(front.offset(-eps, Mi, 2.0).offset(eps, Mi, 2.0))
        if front.is_empty():
            break
    # nur was mit src zusammenhaengt: ein Schritt ueberspringt Sperren schmaler als er selbst (duenne Reste fremden Wachstums,
    # Spalten im Motiv) - dahinter laegen sonst abgeloeste Inseln (Frieren -0,5: Dunkelrot 0,06 mm2 mitten in Fremdem)
    return _touching(_clean(out), src) if out is not None else None


def _touching(g, other, depth=4):
    """Nur die Stuecke von g, die other beruehren (-> CrossSection oder None). other bei vielen Stuecken in Kacheln."""
    import manifold3d as m
    pcs = g.decompose()
    if len(pcs) <= 1:
        return g if pcs and not (g.offset(1e-4, m.JoinType.Round, 2.0, 12) ^ other).is_empty() else None
    tiles = _tiles(other, depth) if len(pcs) > 6 and other.num_vert() > 4000 else [(other.bounds(), other)]
    keep = []
    for q in pcs:
        x0, y0, x1, y1 = q.bounds()
        near = _near(tiles, (x0 - 1e-3, y0 - 1e-3, x1 + 1e-3, y1 + 1e-3), other)
        if near is not None and not (q.offset(1e-4, m.JoinType.Round, 2.0, 12) ^ near).is_empty():
            keep.append(q)
    if len(keep) == len(pcs):
        return g
    if not keep:
        return None
    return keep[0] if len(keep) == 1 else m.CrossSection.batch_boolean(keep, m.OpType.Add)


def _tiles(cs, depth):
    """Flaeche in bis zu 2^depth Kacheln zerlegen (immer die laengere Seite halbieren, je Ebene kostet das einmal die ganze
    Flaeche) -> [(Huelle, Kachel)]. depth 0 = eine Kachel."""
    import manifold3d as m
    out = []

    def split(c, k):
        if c.is_empty():
            return
        x0, y0, x1, y1 = c.bounds()
        if k <= 0 or c.num_vert() < 200:
            out.append(((x0, y0, x1, y1), c))
            return
        p = 1.0
        if x1 - x0 >= y1 - y0:
            mid = 0.5 * (x0 + x1)
            a = m.CrossSection.square([mid - x0 + p, y1 - y0 + 2 * p]).translate([x0 - p, y0 - p])
            b = m.CrossSection.square([x1 - mid + p, y1 - y0 + 2 * p]).translate([mid, y0 - p])
        else:
            mid = 0.5 * (y0 + y1)
            a = m.CrossSection.square([x1 - x0 + 2 * p, mid - y0 + p]).translate([x0 - p, y0 - p])
            b = m.CrossSection.square([x1 - x0 + 2 * p, y1 - mid + p]).translate([x0 - p, mid])
        split(c ^ a, k - 1)
        split(c ^ b, k - 1)
    split(cs, depth)
    return out


def _near(tiles, bb, whole=None, many=12, eps=1e-6):
    """Vereinigung der Kacheln, deren Huelle die Huelle bb beruehrt - oder None. Beruehrt bb alle oder viele Kacheln,
    gleich die fertige ganze Flaeche (whole) - sie jedes Mal neu zu vereinigen kostete mehr, als die Kacheln sparen."""
    import manifold3d as m
    x0, y0, x1, y1 = bb
    sel = [t for (a0, b0, a1, b1), t in tiles if a0 <= x1 + eps and a1 >= x0 - eps and b0 <= y1 + eps and b1 >= y0 - eps]
    if not sel:
        return None
    if whole is not None and (len(sel) == len(tiles) or len(sel) > many):
        return whole
    return sel[0] if len(sel) == 1 else m.CrossSection.batch_boolean(sel, m.OpType.Add)


def _pieces_left(c0, fin, limit=3000):
    """Stuecke (Inseln) der urspruenglichen Kontur c0: wie viel bleibt von jedem im Ergebnis fin (Liste CrossSection)?
    -> (Stuecke, weggefallen, zu schmal = weniger als die Haelfte der Flaeche bleibt); bei mehr als limit Stuecken
    (Rechenzeit) (Stuecke, None, None). Mit Toleranz 0,1 behielt Frierens Nase nur 0,004 von 0,078 mm2 - "bleibt" waere
    da irrefuehrend."""
    import manifold3d as m
    isl = c0.decompose()
    if len(isl) > limit:
        return len(isl), None, None
    polys = [np.asarray(q, dtype=np.float64) for cs in fin for q in cs.to_polygons() if len(q) >= 3]
    if not polys:
        return len(isl), len(isl), 0
    bb = np.array([(q[:, 0].min(), q[:, 1].min(), q[:, 0].max(), q[:, 1].max()) for q in polys])
    lost = thin = 0
    for one in isl:
        x0, y0, x1, y1 = one.bounds()
        sel = np.nonzero((bb[:, 0] <= x1) & (bb[:, 2] >= x0) & (bb[:, 1] <= y1) & (bb[:, 3] >= y0))[0]
        # (nur die Linienzuege in der Naehe - gerade/ungerade bleibt dort richtig, Loecher liegen in ihrem Umriss)
        a = (one ^ m.CrossSection([polys[k] for k in sel], m.FillRule.EvenOdd)).area() if len(sel) else 0.0
        if a <= 1e-6:                                   # (Reste ohne Breite zaehlen als weg)
            lost += 1
        elif a < 0.5 * one.area():
            thin += 1
    return len(isl), lost, thin


def _spread(polys, n, reach):
    """n Punkte gleichmaessig auf einer Flaeche (Konturen in mm, Loecher gegenlaeufig) verteilen; jeder haelt 'reach' plus
    etwas Wand Abstand zum Rand. -> Liste (x, y); leer, wenn nichts hinpasst."""
    from PIL import Image, ImageDraw
    from scipy import ndimage
    if n < 1 or not polys:
        return []
    allp = np.vstack(polys)
    mn, mx = allp.min(0), allp.max(0)
    cell = max(0.1, float((mx - mn).max()) / 500.0)
    w, h = int((mx[0] - mn[0]) / cell) + 5, int((mx[1] - mn[1]) / cell) + 5
    acc = np.zeros((h, w), dtype=bool)
    for a in polys:
        im = Image.new('1', (w, h), 0)
        ImageDraw.Draw(im).polygon([(float((x - mn[0]) / cell + 2), float((y - mn[1]) / cell + 2)) for x, y in a], fill=1)
        acc ^= np.asarray(im, dtype=bool)
    dist = ndimage.distance_transform_edt(acc) * cell
    ok = dist >= reach + MAG_WALL
    if not ok.any():
        ok = dist >= reach
    if not ok.any():
        return []
    ys, xs = np.nonzero(ok)
    pts = np.column_stack([xs, ys]).astype(np.float64)
    if len(pts) > 20000:
        pts = pts[::len(pts) // 20000 + 1]
    dd = dist[pts[:, 1].astype(int), pts[:, 0].astype(int)]
    cen = [pts[int(np.argmax(dd))]]
    d2 = ((pts - cen[0]) ** 2).sum(1)
    for _ in range(1, n):
        j = int(np.argmax(d2))
        cen.append(pts[j])
        d2 = np.minimum(d2, ((pts - pts[j]) ** 2).sum(1))
    cen = np.array(cen)
    for _ in range(40):
        a = (((pts[:, None] - cen[None]) ** 2).sum(2)).argmin(1)
        new = np.array([pts[a == k].mean(0) if (a == k).any() else cen[k] for k in range(len(cen))])
        if np.abs(new - cen).max() < 1e-3:
            break
        cen = new
    out = []
    for c in cen:                                           # auf die naechste erlaubte Stelle setzen (Flaeche kann hohl sein)
        j = int(((pts - c) ** 2).sum(1).argmin())
        q = pts[j] if ((pts[j] - c) ** 2).sum() > 0.5 else c
        out.append((float((q[0] - 2) * cell + mn[0]), float((q[1] - 2) * cell + mn[1])))
    return out


# ------------------------------------------------------------------ Generator
class Generator:
    """Haelt ein Bild, die Einstellungen (self.p) und die Zwischenergebnisse. Aenderungen: set(...), dann die Abfragen."""

    def __init__(self, rgba, name=''):
        rgba = np.ascontiguousarray(rgba, dtype=np.uint8)
        if rgba.ndim != 3 or rgba.shape[2] != 4:
            raise ValueError('RGBA-Bild erwartet')
        self.name = name
        self.src_size = (int(rgba.shape[1]), int(rgba.shape[0]))
        self.work, self.scale = _work_image(rgba)
        self.H, self.W = int(self.work.shape[0]), int(self.work.shape[1])
        # saubere Grafik (wenige, exakte Farben, keine Kantenglaettung): dann nichts glaetten, Ecken bleiben pixelgenau
        sub = self.work[::3, ::3]
        sub = sub[sub[..., 3] >= 128][:, :3].astype(np.uint32)
        self.clean = bool(self.scale <= 1.0 and len(np.unique(sub[:, 0] * 65536 + sub[:, 1] * 256 + sub[:, 2])) <= 64)
        self.p = dict(DEFAULTS)
        self.color_edits = {}          # Palettenfarbe (hex) -> dict(color=, name=, off=)
        self.merges = {}               # Palettenfarbe (hex) -> Zielfarbe (hex)
        self.region_edits = []         # dict(fx, fy, color= / off=)
        self._st = {}
        self.times = {}

    def set(self, **kw):
        for k, v in kw.items():
            if k not in DEFAULTS:
                raise KeyError(k)
            self.p[k] = tuple(v) if k == 'bg_seeds' else v

    def _stage(self, name, key, fn):
        c = self._st.get(name)
        if c is not None and c[0] == key:
            return c[1]
        t = time.perf_counter()
        v = fn()
        self.times[name] = time.perf_counter() - t
        self._st[name] = (key, v)
        return v

    # -------------------------------------------------------------- Stufen
    def _k_bg(self):
        p = self.p
        return bool(p['bg_auto']), float(p['bg_tol']), tuple((round(float(x), 5), round(float(y), 5)) for x, y in p['bg_seeds'])

    def background(self):
        """-> dict(mask (True = Hintergrund), kind 'none' / 'alpha' / 'color', color)."""
        def run():
            p = self.p
            rgb = self.work[..., :3].astype(np.int16)
            transp = self.work[..., 3] < 128
            mask = transp.copy()
            t = float(p['bg_tol'])
            g, big = 4.0 + 0.3 * t, 3.0 * t
            info = dict(kind='alpha' if transp.mean() > 0.002 else 'none', color=None)
            if p['bg_auto'] and info['kind'] == 'none':
                col, seeds = _border_color(rgb, ~transp)
                if col is not None:
                    mask |= _flood(rgb, seeds, col, g, big, ~transp)
                    info = dict(kind='color', color=tuple(int(round(v)) for v in col))
            for fx, fy in p['bg_seeds']:
                x = min(self.W - 1, max(0, int(fx * self.W)))
                y = min(self.H - 1, max(0, int(fy * self.H)))
                if mask[y, x]:
                    continue
                col = np.median(rgb[max(0, y - 1):y + 2, max(0, x - 1):x + 2].reshape(-1, 3), axis=0)
                seeds = np.zeros(mask.shape, dtype=bool)
                seeds[y, x] = True
                mask |= _flood(rgb, seeds, rgb[y, x] if np.abs(rgb[y, x] - col).max() > g else col, g, big, ~mask)
                info['clicked'] = True
            if (info['kind'] == 'color' or info.get('clicked')) and not self.clean:
                # ausgefranste Raender der Fuellung beruhigen (Mehrheit im 5x5-Feld); Transparenz bleibt, wie sie ist
                from scipy import ndimage
                sm = ndimage.uniform_filter(mask.astype(np.float32), size=5, mode='nearest') > 0.5
                mask = sm | transp
            info['mask'] = mask
            info['share'] = float(mask.mean())
            return info
        return self._stage('bg', self._k_bg(), run)

    def _k_fine(self):
        return self._k_bg(), self.p['mode'] == 'gray'

    def _fine(self):
        def run():
            from PIL import Image, ImageFilter
            bg = self.background()['mask']
            im = Image.fromarray(self.work[..., :3], 'RGB')
            if self.p['mode'] == 'gray':
                im = im.convert('L').convert('RGB')
            if max(self.W, self.H) >= 700 and not self.clean:
                im = im.filter(ImageFilter.MedianFilter(3))        # Bildrauschen daempfen, Kanten bleiben
            rgb = np.asarray(im, dtype=np.uint8)
            fg = ~bg
            if not fg.any():
                raise ValueError('Vom Bild bleibt nichts übrig - der Hintergrund deckt alles ab')
            fp = _fine_palette(rgb[fg])
            idx = (rgb[..., 0].astype(np.int32) >> 3) * 1024 + (rgb[..., 1].astype(np.int32) >> 3) * 32 + (rgb[..., 2].astype(np.int32) >> 3)
            loc = np.full(32768, -1, dtype=np.int32)
            loc[fp['occ']] = np.arange(len(fp['occ']), dtype=np.int32)
            binloc = loc[idx]
            binloc[bg] = -1
            fp['binloc'] = binloc
            return fp
        return self._stage('fine', self._k_fine(), run)

    def _k_pal(self):
        p = self.p
        return self._k_fine(), int(p['colors']), bool(p['merge']), float(p['merge_strength'])

    def palette(self):
        """-> dict(rgb (N,3), lab, hex, share, lab_img (H,W; -1 = Hintergrund), dist)."""
        def run():
            p = self.p
            fp = self._fine()
            thr = 0.28 * float(p['merge_strength']) if p['merge'] else 0.0
            groups = _reduce(fp['cen'], fp['w'], max(1, int(p['colors'])), thr)
            f2g = np.zeros(len(fp['cen']), dtype=np.int32)
            for gi, g in enumerate(groups):
                f2g[g] = gi
            lab = np.array([_rep(fp['cen'], fp['w'], g) for g in groups])
            rgb = lab_to_rgb(lab)
            hexs = []
            for c in rgb:                                   # eindeutig halten (Schluessel fuer Aenderungen)
                hx = hex_of(c)
                while hx in hexs:
                    c = np.array([min(255, int(c[0]) + 1), c[1], c[2]])
                    hx = hex_of(c)
                hexs.append(hx)
            rgb = np.array([rgb_of(h) for h in hexs], dtype=np.uint8)
            lab = rgb_to_lab(rgb.astype(np.float64))
            binloc = fp['binloc']
            b2g = f2g[fp['asg']]
            img = np.where(binloc >= 0, b2g[np.maximum(binloc, 0)], -1).astype(np.int32)
            dist = np.sqrt(((fp['lab'][:, None] - lab[None]) ** 2).sum(2)).astype(np.float32)
            w = np.array([fp['w'][g].sum() for g in groups])
            return dict(rgb=rgb, lab=lab, hex=hexs, share=w / w.sum(), img=img, dist=dist)
        return self._stage('pal', self._k_pal(), run)

    def _k_reg(self):
        return self._k_pal(), int(self.p['detail'])

    def _clean_params(self):
        d = int(max(1, min(10, self.p['detail'])))
        side = max(self.W, self.H)
        r = 2 if side >= 700 else 1
        if self.scale >= 2.0:
            r = max(r, int(self.scale))
        if d >= 9:
            r = max(1, r - 1)
        elif d <= 3:
            r += 1
        area = (0.9 * (11 - d) ** 2 + 4.0) * (side / 1200.0) ** 2
        return r, max(2, int(round(area)))

    def regions(self):
        """-> dict(reg (H,W; -1 = Hintergrund), color (je Flaeche die Palettennummer), area)."""
        def run():
            pal = self.palette()
            fp = self._fine()
            r, min_area = self._clean_params()
            lab = pal['img']
            lab = _defringe(lab, fp['binloc'], pal['dist'], pal['lab'], r)
            lab = _ring(lab, fp['binloc'], pal['dist'], r)
            lab = _despeckle(lab, min_area, thin=int(self.p['detail']) <= 8)
            comp, n = _components(lab)
            _u, first = np.unique(comp.ravel(), return_index=True)
            col = lab.ravel()[first]
            if _u[0] == 0:
                col = col[1:]
            area = np.bincount(comp.ravel(), minlength=n + 1)[1:]
            return dict(reg=(comp - 1).astype(np.int32), color=col.astype(np.int32), area=area, lab=lab)
        return self._stage('reg', self._k_reg(), run)

    def _k_ch(self):
        p = self.p
        return self._k_reg(), int(p['smooth']), int(p['corner'])

    def _fit_params(self):
        s = int(max(0, min(10, self.p['smooth'])))
        c = int(max(0, min(10, self.p['corner'])))
        return int(round(1.2 * s)), (180.0 if c == 0 else max(35.0, 110.0 - 10.0 * c)), 0.35 + 0.09 * s

    def chains(self):
        def run():
            passes, cdeg, tol = self._fit_params()
            return _trace(self.regions()['reg'], passes, cdeg, tol)
        return self._stage('ch', self._k_ch(), run)

    def compute(self):
        """Alles rechnen -> kurze Angaben fuer die Anzeige."""
        t = time.perf_counter()
        bg = self.background()
        pal = self.palette()
        reg = self.regions()
        ch = self.chains()
        return dict(colors=len(set(reg['color'].tolist())), palette=len(pal['hex']), regions=len(reg['area']), chains=len(ch),
                    bg=bg['kind'], bg_share=bg['share'],
                    nodes=sum(len(c['segs']) for c in ch), seconds=time.perf_counter() - t)

    # -------------------------------------------------------------- Farben / Gruppen
    def edit_color(self, key, **kw):
        e = self.color_edits.setdefault(key, {})
        for k, v in kw.items():
            if v is None:
                e.pop(k, None)
            else:
                e[k] = v
        if not e:
            self.color_edits.pop(key, None)

    def merge_colors(self, keys):
        """Mehrere Farben zu einer zusammenfuehren (die erste bleibt)."""
        keys = [k for k in keys if not k.startswith('r:')]
        for k in keys[1:]:
            if k != keys[0]:
                self.merges[k] = keys[0]
                for s, t in list(self.merges.items()):
                    if t == k:
                        self.merges[s] = keys[0]

    def edit_region(self, fx, fy, **kw):
        """Einzelne Flaeche (ueber einen Punkt in ihr, 0..1) umfaerben (color='#rrggbb') oder weglassen (off=True)."""
        self.region_edits.append(dict(fx=float(fx), fy=float(fy), **kw))

    def reset_edits(self):
        self.color_edits.clear()
        self.merges.clear()
        del self.region_edits[:]

    def region_at(self, fx, fy):
        reg = self.regions()['reg']
        x = min(self.W - 1, max(0, int(fx * self.W)))
        y = min(self.H - 1, max(0, int(fy * self.H)))
        return int(reg[y, x])

    def _final_rgb(self, rgb):
        rgb = tuple(int(v) for v in rgb[:3])
        if self.p['mode'] == 'cmyk':
            return rgb_of_cmyk(*cmyk_of(rgb))
        if self.p['mode'] == 'gray':
            v = int(round(0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]))
            return v, v, v
        return rgb

    def groups(self, tr=None):
        """Farben fuer die Liste: dict(key, color '#rrggbb', rgb, name, auto, value, area, share, off, regions, edited)."""
        tr = tr or (lambda s: s)
        pal, reg = self.palette(), self.regions()
        hexs = pal['hex']
        n = len(hexs)
        root = list(range(n))
        pos = {h: i for i, h in enumerate(hexs)}
        for s, t in self.merges.items():
            if s in pos and t in pos:
                root[pos[s]] = pos[t]
        for i in range(n):
            j, guard = i, 0
            while root[j] != j and guard < n:
                j = root[j]
                guard += 1
            root[i] = j
        rkey = [hexs[root[c]] for c in reg['color'].tolist()]
        off_reg = set()
        nreg = len(rkey)
        for ed in self.region_edits:
            r = self.region_at(ed['fx'], ed['fy'])
            if r < 0 or r >= nreg:
                continue
            if 'off' in ed:
                (off_reg.add if ed['off'] else off_reg.discard)(r)
            if ed.get('color'):
                rkey[r] = 'r:' + hex_of(rgb_of(ed['color']))
            elif 'color' in ed:
                rkey[r] = hexs[root[int(reg['color'][r])]]
        gs = {}
        area = reg['area']
        for r, k in enumerate(rkey):
            g = gs.get(k)
            if g is None:
                g = gs[k] = dict(key=k, regions=[], area=0)
            g['regions'].append(r)
            g['area'] += int(area[r])
        tot = float(max(1, int(area.sum())))
        out = []
        for k, g in gs.items():
            ed = self.color_edits.get(k, {})
            base = rgb_of(k[2:] if k.startswith('r:') else k)
            rgb = self._final_rgb(rgb_of(ed['color']) if ed.get('color') else base)
            g.update(rgb=rgb, color=hex_of(rgb), auto=tr(color_name(rgb)), user_name=ed.get('name') or '',
                     off=bool(ed.get('off')), share=g['area'] / tot, edited=bool(ed) or k.startswith('r:'),
                     value=value_text(rgb, self.p['mode']), off_regions=[r for r in g['regions'] if r in off_reg])
            out.append(g)
        labs = rgb_to_lab(np.array([g['rgb'] for g in out], dtype=np.float64)) if out else np.zeros((0, 3))
        srt = self.p['sort']
        if srt == 'area':
            order = sorted(range(len(out)), key=lambda i: -out[i]['area'])
        elif srt == 'light':
            order = sorted(range(len(out)), key=lambda i: -labs[i][0])
        else:                                               # aehnliche nebeneinander: vom dunkelsten aus immer zur naechsten
            left = list(range(len(out)))
            order = []
            if left:
                cur = min(left, key=lambda i: labs[i][0])
                while True:
                    order.append(cur)
                    left.remove(cur)
                    if not left:
                        break
                    cur = min(left, key=lambda i: float(((labs[i] - labs[cur]) ** 2).sum()))
        out = [out[i] for i in order]
        used = {}
        for g in out:
            if g['user_name']:
                nm = g['user_name']
            else:
                c = used.get(g['auto'], 0) + 1
                used[g['auto']] = c
                nm = g['auto'] if c == 1 else '%s %d' % (g['auto'], c)
            g['name'] = nm
            g['full'] = '%s %s' % (nm, g['value']) if self.p['values'] else nm
        return out

    # -------------------------------------------------------------- Formen
    def shapes(self, tr=None):
        """Fertige Formen in Bildpunkten (Y nach unten): dict(name, color, rule, subs, key, regions, area)."""
        key = (self._k_ch(), self.p['mode'], self.p['sort'], bool(self.p['combine']), bool(self.p['values']),
               repr(sorted(self.color_edits.items())), repr(sorted(self.merges.items())), repr(self.region_edits),
               tr('Gelb') if tr else '')
        c = self._st.get('shapes')
        if c is not None and c[0] == key:
            return c[1]
        gs = self.groups(tr)
        reg = self.regions()
        chains = self.chains()
        nreg = len(reg['area'])
        shape_of = np.full(nreg + 1, -1, dtype=np.int64)
        meta = []
        for g in gs:
            if g['off']:
                continue
            rs = [r for r in g['regions'] if r not in g['off_regions']]
            if not rs:
                continue
            if self.p['combine']:
                shape_of[rs] = len(meta)
                meta.append(dict(name=g['full'], color=g['color'], key=g['key'], regions=rs, area=sum(int(reg['area'][r]) for r in rs)))
            else:
                rs = sorted(rs, key=lambda r: -int(reg['area'][r]))
                for i, r in enumerate(rs):
                    shape_of[r] = len(meta)
                    nm = g['name'] if len(rs) == 1 else '%s %d' % (g['name'], i + 1)
                    meta.append(dict(name='%s %s' % (nm, g['value']) if self.p['values'] else nm, color=g['color'],
                                     key=g['key'], regions=[r], area=int(reg['area'][r])))
        loops = _loops(chains, shape_of, len(meta))
        out = []
        for m, subs in zip(meta, loops):
            if subs:
                m.update(rule='evenodd', subs=subs)
                out.append(m)
        self._st['shapes'] = (key, out)
        return out

    def bbox(self, tr=None):
        """Huelle aller Formen in Bildpunkten (x0, y0, x1, y1) oder None."""
        shapes = self.shapes(tr)
        c = self._st.get('bbox')
        if c is not None and c[0] is shapes:
            return c[1]
        lo, hi = [], []
        for sh in shapes:
            for sub in sh['subs']:
                a = flatten_sub(sub, 0.02)                 # die Kurve selbst, nicht ihre Stuetzpunkte
                if a is not None:
                    lo.append(a.min(0))
                    hi.append(a.max(0))
        bb = None
        if lo:
            mn, mx = np.min(lo, axis=0), np.max(hi, axis=0)
            bb = (float(mn[0]), float(mn[1]), float(mx[0]), float(mx[1]))
        self._st['bbox'] = (shapes, bb)
        return bb

    def doc(self, tr=None):
        """-> svgimport.SvgDoc (Y nach oben), fertig fuer svgimport.build_parts."""
        from . import svgimport as sv
        d = sv.SvgDoc()
        hh = float(self.H)
        for sh in self.shapes(tr):
            subs = []
            for st, segs, cl in sh['subs']:
                ss = [(s[0],) + tuple((q[0], hh - q[1]) for q in s[1:]) for s in segs]
                subs.append(((st[0], hh - st[1]), ss, cl))
            d.shapes.append(dict(name=sh['name'], color=sh['color'], rule='evenodd', subs=subs))
        d.width_mm, d.height_mm = float(self.W), hh
        return d

    # -------------------------------------------------------------- Modell in mm
    def layout(self, size=None, opts=None, tr=None, mag_pos=None):
        """Alles in mm (X nach rechts, Y nach oben, Mitte der Motiv-Huelle = 0/0) fuer SVG, Vorschau und 3D:
        dict(parts [name, color, key, cs, polys / subs], plate, pockets, bounds, notes, fit, mag_uv ...).
        size = (Breite, Laenge) der Motiv-Huelle (Standard: laengste Seite 100 mm); opts wie MODEL_DEFAULTS;
        mag_pos = Liste (u, v) in der Motiv-Huelle (0..1, v nach unten) oder None = selbst verteilen."""
        import manifold3d as m
        tr = tr or (lambda t: t)
        o = dict(MODEL_DEFAULTS)
        o.update(opts or {})
        shapes = self.shapes(tr)
        bb = self.bbox(tr)
        if bb is None:
            raise ValueError('Keine Flächen gefunden')
        bw, bh = max(bb[2] - bb[0], 1e-9), max(bb[3] - bb[1], 1e-9)
        if not size:
            f = 100.0 / max(bw, bh)
            size = (bw * f, bh * f)
        size = (float(size[0]), float(size[1]))
        key = (size, tuple(sorted(o.items())), None if mag_pos is None else tuple((float(u), float(v)) for u, v in mag_pos), tr('Grundplatte'))
        c = self._st.get('layout')
        if c is not None and c[0] == key and c[2] is shapes:
            return c[1]
        fx, fy = size[0] / bw, size[1] / bh
        cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0

        def to_mm(a):
            return np.column_stack([(a[:, 0] - cx) * fx, (cy - a[:, 1]) * fy])

        def to_px(a):
            return np.column_stack([a[:, 0] / fx + cx, cy - a[:, 1] / fy])

        def polys_of(cs):
            return [np.asarray(q, dtype=np.float64) for q in cs.to_polygons() if len(q) >= 3]

        notes = []
        tolpx = 0.01 / max(fx, fy)
        fit = max(0.0, float(o['fit'])) if o['fit_on'] else 0.0

        def build_parts():
            base = []                                       # [Form, genaue Flaeche] - plain = davon die Flaechen (Grundplatte)
            for sh in shapes:
                loops = [to_mm(a) for a in (flatten_sub(x, tolpx) for x in sh['subs']) if a is not None]
                if loops:
                    base.append([sh, m.CrossSection(loops, m.FillRule.EvenOdd)])
            plain = [b[1] for b in base]
            empty0 = {i for i, b in enumerate(base) if b[1].is_empty()}       # entartete Linienzuege (Flaeche 0)
            # Konturverstaerkung (seit 0.137.0): die Grenze zwischen der Konturfarbe und ihren Nachbarteilen wandert um
            # cont (+ in die Nachbarn, - in die Kontur); Umriss und Loecher des Motivs bleiben. Danach erst die Toleranz.
            cont = min(CONT_RANGE[1], max(CONT_RANGE[0], float(o['cont_d']))) if o['cont_on'] else 0.0
            cinfo, c0, cset = None, None, set()
            if base:
                want = contour_color([b[0]['color'] for b in base], o['cont_color'])
                ci = [i for i, b in enumerate(base) if b[0]['color'].lower() == want and i not in empty0]
                if ci:
                    cset = set(ci)
                    c0 = m.CrossSection.batch_boolean([base[i][1] for i in ci], m.OpType.Add) if len(ci) > 1 else base[ci[0]][1]
                    cinfo = dict(color=want, name=base[ci[0]][0]['name'], d=cont, pieces=None, lost=None, thin=None)
                    if abs(cont) > 1e-9:
                        _contour(base, ci, cont)
                else:
                    cont = 0.0
            poly = fit > 0 or abs(cont) > 1e-9              # Teile als genau versetzte Linienzuege (sonst die Kurven)
            parts, lost, eaten = [], 0, 0
            for i, (sh, cs) in enumerate(base):
                if i in empty0:                             # wie bis 0.136: mit Toleranz unter "entfallen", sonst wie es ist
                    if fit > 0:
                        lost += 1
                    elif not poly:
                        parts.append(dict(name=sh['name'], color=sh['color'], key=sh['key'], cs=cs, polys=None, subs=sh['subs'], px=None))
                    continue
                if abs(cont) > 1e-9 and (cs.is_empty() or cs.area() < 1e-6):
                    if i not in cset:                       # (leer gewordene Konturteile zaehlt die Info der Kontur)
                        eaten += 1
                    continue
                if fit > 0:
                    # (kein grobes simplify danach: es nimmt eng liegende Punkte in Kettenreaktion weg und frisst kleine Rundungen.
                    # _clean nimmt nur Punkte naeher als 1 nm an der Linie ihrer Nachbarn: der Versatz laesst Dreiecke ohne
                    # Flaeche stehen, an denen die Triangulierung beim Extrudieren kippte - 0.137.1, Frieren test_01: Film und
                    # Flimmern an den Beinen)
                    cs = _clean(cs.offset(-fit, m.JoinType.Round, 2.0, 24))
                    if cs.is_empty():
                        lost += 1
                        continue
                polys = polys_of(cs) if poly else None
                parts.append(dict(name=sh['name'], color=sh['color'], key=sh['key'], cs=cs, polys=polys, subs=sh['subs'],
                                  px=None if polys is None else [(_poly_area(q), to_px(q)) for q in polys]))
            cnotes = []                                     # kommen hinter die Hinweise zu Platte und Magneten
            if cinfo is not None:
                cinfo['eaten'] = eaten                      # (auch in der Kontur-Info - die Statuszeile zeigt nur zwei Hinweise)
            if eaten:
                cnotes.append(('%d Teile verschwinden unter der verstärkten Kontur', eaten))
            if cinfo is not None and poly:
                # feine Stuecke der Kontur (Mund, Nase ...), die durch Toleranz / schmalere Kontur schmal werden oder wegfallen
                cinfo['pieces'], cinfo['lost'], cinfo['thin'] = _pieces_left(c0, [pt_['cs'] for pt_ in parts if pt_['color'].lower() == cinfo['color']])
                if cinfo['lost'] or cinfo['thin']:
                    cnotes.append(('%d feine Stücke der Kontur werden zu schmal oder fallen weg', cinfo['lost'] + cinfo['thin']))
            return parts, plain, lost, cnotes, cinfo, poly

        # Teile eigens zwischenspeichern: Magnete ziehen und Platten-Einstellungen rechneten sonst bei jeder Mausbewegung auch
        # Toleranz und Konturverstaerkung neu (Pruefung 0.137.0: 0,08 -> 0,3 s je Bewegung)
        pkey = (size, fit, bool(o['cont_on']), float(o['cont_d']), str(o['cont_color']).lower())
        pc = self._st.get('layout_parts')
        if pc is not None and pc[0] == pkey and pc[1] is shapes:
            parts, plain, lost, cnotes, cinfo, poly = pc[2]
        else:
            parts, plain, lost, cnotes, cinfo, poly = build_parts()
            self._st['layout_parts'] = (pkey, shapes, (parts, plain, lost, cnotes, cinfo, poly))
        if lost:
            notes.append(('%d Teile sind schmaler als die doppelte Toleranz und entfallen', lost))
        x0, y0, x1, y1 = -size[0] / 2.0, -size[1] / 2.0, size[0] / 2.0, size[1] / 2.0
        plate = pockets = None
        mag_uv = []
        if o['plate_on'] and plain:
            mg = max(0.0, float(o['plate_margin']))
            hp = max(0.05, float(o['plate_h']))
            net = mg - fit                                  # die Toleranz nimmt auch den Rand der Platte zurueck: er schliesst
            if o['plate_form'] == 'outline':                # dann mit den verkleinerten Teilen ab
                # EINE ausgefuellte Form mit dem Umriss des Motivs (ohne Hintergrund), nicht in die Farbteile zerlegt;
                # Loecher im Motiv werden gefuellt (abschaltbar: dann genaue Kopie samt Loechern)
                pcs = m.CrossSection.batch_boolean(plain, m.OpType.Add) if len(plain) > 1 else plain[0]
                if o['plate_fill']:
                    pcs = m.CrossSection([q for q in polys_of(pcs) if _poly_area(q) > 0], m.FillRule.NonZero)
                if abs(net) > 1e-9:
                    pcs = pcs.offset(net, m.JoinType.Round, 2.0, 24 if net < 0 else 64)
                    if o['plate_fill']:                     # ein Rand kann Buchten zu neuen Loechern schliessen (Pruefung 0.137.0)
                        pcs = m.CrossSection([q for q in polys_of(pcs) if _poly_area(q) > 0], m.FillRule.NonZero)
                isl = len([q for q in polys_of(pcs) if _poly_area(q) > 0])
                if isl > 1:
                    notes.append(('Die Grundplatte besteht aus %d getrennten Stücken (Form „Rechteck“ verbindet alles)', isl))
            else:
                pcs = m.CrossSection.square([max(0.01, size[0] + 2 * net), max(0.01, size[1] + 2 * net)], True)
                r = min(max(0.0, float(o['plate_radius'])), min(size) / 2.0 + net - 1e-3)
                if r > 1e-6:
                    pcs = pcs.offset(-r, m.JoinType.Round, 2.0, 96).offset(r, m.JoinType.Round, 2.0, 96)
            pcs = _clean(pcs)                               # (Dreiecke ohne Flaeche aus Vereinigung/Versatz, siehe Teile)
            pp = polys_of(pcs)
            if not pp:
                o = dict(o, plate_on=False)
                notes.append(('Von der Grundplatte bleibt bei dieser Toleranz nichts übrig', None))
        if o['plate_on'] and plain:
            plate = dict(name=tr('Grundplatte'), color=hex_of(rgb_of(o['plate_color'])), cs=pcs, polys=pp, h=hp,
                         px=[(_poly_area(q), to_px(q)) for q in pp])
            ap = np.vstack(pp)
            x0, y0, x1, y1 = min(x0, float(ap[:, 0].min())), min(y0, float(ap[:, 1].min())), max(x1, float(ap[:, 0].max())), max(y1, float(ap[:, 1].max()))
            if o['mag_on']:
                form = o['mag_form'] if o['mag_form'] in ('round', 'square', 'bar') else 'round'
                a, b, hm = max(0.5, float(o['mag_a'])), max(0.5, float(o['mag_b'])), max(0.2, float(o['mag_h']))
                mt = max(0.0, float(o['mag_tol']))
                reach = magnet_reach(form, a, b, mt)
                if mag_pos is None:
                    pos = _spread(pp, int(max(0, o['mag_n'])), reach)
                    if int(o['mag_n']) > 0 and not pos:
                        notes.append(('Der Magnet passt nicht auf die Grundplatte', None))
                else:
                    pos = [((float(u) - 0.5) * size[0], (0.5 - float(v)) * size[1]) for u, v in mag_pos]
                mag_uv = [(x / size[0] + 0.5, 0.5 - y / size[1]) for x, y in pos]
                if pos:
                    cut = []
                    for x, y in pos:
                        if form == 'round':
                            one = m.CrossSection.circle(a / 2.0 + mt, 72)
                        else:
                            one = m.CrossSection.square([a + 2 * mt, (a if form == 'square' else b) + 2 * mt], True)
                            if abs(float(o['mag_angle'])) > 1e-9:
                                one = one.rotate(float(o['mag_angle']))
                        cut.append(one.translate([x, y]))
                    ccs = m.CrossSection.batch_boolean(cut, m.OpType.Add) if len(cut) > 1 else cut[0]
                    depth = hm + mt
                    through = depth >= hp - 1e-9
                    cp = polys_of(ccs)
                    pockets = dict(cs=ccs, polys=cp, depth=min(depth, hp), through=through, pos=pos, reach=reach,
                                   px=[(_poly_area(q), to_px(q)) for q in cp], text=magnet_text(form, a, b, hm))
                    if through:
                        notes.append(('Die Grundplatte ist nicht dicker als der Magnet: die Aussparung geht ganz durch (ab %s mm bleibt ein Boden)',
                                      _num_text(math.ceil((depth + 0.6) * 10.0) / 10.0)))
                    out_n = sum(1 for q in cut if (q - pcs).area() > 1e-6)
                    if out_n:
                        notes.append(('%d Magnet(e) liegen nicht ganz auf der Grundplatte', out_n))
        notes.extend(cnotes)
        lay = dict(size=size, fx=fx, fy=fy, cx=cx, cy=cy, fit=fit, parts=parts, plate=plate, pockets=pockets, notes=notes,
                   bounds=(x0, y0, x1, y1), lost=lost, mag_uv=mag_uv, opts=o, poly=poly, contour=cinfo)
        self._st['layout'] = (key, lay, shapes)
        return lay

    def build(self, lay, height):
        """Koerper fuer das Projekt: [(name, color, A (n,3,3))]. Grundplatte von z = 0 bis zu ihrer Hoehe (Aussparungen von
        unten), die Farbteile stehen darauf."""
        import manifold3d as m
        from .svgimport import extrude_pieces          # (Stueck fuer Stueck: Inseln in Loechern triangulierte es sonst falsch)

        def tris(body):
            mesh = body.to_mesh()
            v = np.asarray(mesh.vert_properties)[:, :3].astype(np.float64)
            return v[np.asarray(mesh.tri_verts)]

        out = []
        height = max(1e-3, float(height))
        hp = 0.0
        if lay['plate'] is not None:
            hp = lay['plate']['h']
            body = extrude_pieces(lay['plate']['cs'], hp)
            pk = lay['pockets']
            if pk is not None:
                body = body - extrude_pieces(pk['cs'], (hp if pk['through'] else pk['depth']) + 1.0 + (1.0 if pk['through'] else 0.0)).translate([0.0, 0.0, -1.0])
            a = tris(body)
            if len(a):
                out.append((lay['plate']['name'], lay['plate']['color'], a))
        for pt_ in lay['parts']:
            body = extrude_pieces(pt_['cs'], height)
            if hp:
                body = body.translate([0.0, 0.0, hp])
            a = tris(body)
            if len(a):
                out.append((pt_['name'], pt_['color'], a))
        return out

    def svg(self, size=None, tr=None, title='', layout=None):
        """SVG-Text. size = (Breite, Hoehe) der Motiv-Huelle in mm (Standard: laengste Seite 100 mm) - oder ein fertiges
        layout (dann mit Grundplatte, Magnet-Aussparungen und Toleranz). Ohne Toleranz stehen die Teile als Kurven in der
        Datei (gemeinsame Grenzen), mit Toleranz als genau versetzte Linienzuege."""
        from xml.sax.saxutils import escape, quoteattr
        lay = layout or self.layout(size, None, tr)
        tr = tr or (lambda t: t)
        b = lay['bounds']
        wd, hg = b[2] - b[0], b[3] - b[1]
        fx, fy, cx, cy = lay['fx'], lay['fy'], lay['cx'], lay['cy']

        def num(v):
            t = '%.3f' % v
            return t.rstrip('0').rstrip('.') if '.' in t else t

        def pm(x, y):                                      # mm (Y nach oben) -> Datei
            return '%s,%s' % (num(x - b[0]), num(b[3] - y))

        def pp(q):                                         # Bildpunkt -> Datei
            return pm((q[0] - cx) * fx, (cy - q[1]) * fy)

        used = set()

        def ident(name):
            t = ''.join(ch if (ch.isalnum() or ch in '-_.') else '_' for ch in name).strip('_') or 'Form'
            if not (t[0].isalpha() or t[0] == '_'):
                t = '_' + t
            base, i = t, 2
            while t in used:
                t = '%s_%d' % (base, i)
                i += 1
            used.add(t)
            return t

        def lines(polys):
            d = []
            for q in polys:
                d.append('M' + pm(q[0, 0], q[0, 1]))
                d.append('L' + ' '.join(pm(x, y) for x, y in q[1:]))
                d.append('Z')
            return ' '.join(d)

        def path(name, color, d, extra=''):
            return '  <path id=%s inkscape:label=%s fill="%s" fill-rule="evenodd"%s d="%s"><title>%s</title></path>' % (
                quoteattr(ident(name)), quoteattr(name), color, extra, d, escape(name))

        out = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
               'version="1.1" width="%smm" height="%smm" viewBox="0 0 %s %s">' % (num(wd), num(hg), num(wd), num(hg))]
        if title:
            out.append('  <title>%s</title>' % escape(title))
        if lay['plate'] is not None:
            out.append(path(lay['plate']['name'], lay['plate']['color'], lines(lay['plate']['polys']),
                            ' data-height="%s"' % num(lay['plate']['h'])))
            if lay['pockets'] is not None:
                out.append(path(tr('Magnet-Aussparungen'), '#7a7a7a', lines(lay['pockets']['polys']),
                                ' data-depth="%s" data-magnet=%s' % (num(lay['pockets']['depth']), quoteattr(lay['pockets']['text']))))
        for pt_ in lay['parts']:
            if pt_['polys'] is not None:
                d = lines(pt_['polys'])
            else:
                d = []
                for st, segs, _cl in pt_['subs']:
                    d.append('M' + pp(st))
                    for sg_ in segs:
                        d.append('L' + pp(sg_[1]) if sg_[0] == 'L' else 'C' + ' '.join(pp(q) for q in sg_[1:]))
                    d.append('Z')
                d = ' '.join(d)
            extra = ''
            if self.p['mode'] == 'cmyk':
                extra = ' data-cmyk="%d %d %d %d"' % cmyk_of(rgb_of(pt_['color']))
            out.append(path(pt_['name'], pt_['color'], d, extra))
        out.append('</svg>')
        return '\n'.join(out) + '\n'

    # -------------------------------------------------------------- Bilder fuer die Vorschau
    def render(self, width, height, tr=None, bg=(54, 57, 63), select=None, ss=2, margin=8, mapping=None, layout=None):
        """2D-Ansicht der Formen (PIL RGB). select = Schluessel einer Farbe (wird umrandet). layout: dann auch Grundplatte,
        Magnet-Aussparungen (als Umriss, sie liegen auf der Rueckseite) und die um die Toleranz verkleinerten Teile.
        -> (Bild, Abbildung (f, ox, oy): Bildschirm = Bildpunkt * f + o)."""
        from PIL import Image, ImageDraw
        f, ox, oy = mapping or self.fit(width, height, margin)
        img = Image.new('RGB', (width * ss, height * ss), bg)
        dr = ImageDraw.Draw(img)
        k = f * ss

        def scr(a):
            return [(float(px * k + ox * ss), float(py * k + oy * ss)) for px, py in a]

        under = bg                                          # was durch Loecher und Fugen zu sehen ist
        below = None                                        # Platte mit Loechern: Bild der Ebene unter den Teilen
        if layout is not None and layout['plate'] is not None:
            under = rgb_of(layout['plate']['color'])
            # samt ihren Loechern (Haken "Loecher in der Platte fuellen" aus; bis 0.137.0 malte die Ansicht nur die
            # Aussenumrisse - Loecher sahen gefuellt aus): groesste zuerst, Loch = Hintergrund, Insel im Loch wieder Platte
            for ar, a in sorted(layout['plate']['px'], key=lambda t: -abs(t[0])):
                dr.polygon(scr(a), fill=under if ar > 0 else bg)
            below = np.asarray(img).copy()                  # (auch ohne Plattenloecher: Rechteck mit Eckenradius laesst Ecken frei)
        hole_col = under
        if below is not None:
            # Loecher der Teile erst in einer Merkfarbe malen und am Ende durch die Ebene darunter ersetzen (Platte oder Loch)
            used = {tuple(rgb_of(bg)) if isinstance(bg, str) else tuple(int(v) for v in bg[:3]), tuple(under)}
            used |= {tuple(rgb_of(pt_['color'])) for pt_ in layout['parts']}
            hole_col = next(c for c in ((1, 254, 3), (3, 1, 254), (254, 3, 1), (2, 2, 253), (253, 2, 2), (2, 253, 2)) if c not in used)
        items = []
        hi = []
        tol = 0.35 / max(f, 1e-6)
        if layout is not None and layout.get('poly', layout['fit'] > 0):
            for pt_ in layout['parts']:
                is_sel = select is not None and pt_['key'] == select
                for ar, a in pt_['px']:
                    items.append((abs(ar) * (1.0 + 1e-7) if ar < 0 else abs(ar), None if ar < 0 else pt_['color'], a))
                    if is_sel:
                        hi.append(a)
        else:
            for sh in self.shapes(tr):
                lp = []
                for sub in sh['subs']:
                    a = flatten_sub(sub, tol)
                    if a is None:
                        continue
                    lp.append((abs(_poly_area(a)), _poly_area(a), a))
                if not lp:
                    continue
                sgn = max(lp, key=lambda t: t[0])[1]
                is_sel = select is not None and sh['key'] == select
                for aa, ar, a in lp:
                    # Loch und die Flaeche, die es genau ausfuellt, sind gleich gross: das Loch muss zuerst gemalt werden
                    hole = ar * sgn <= 0
                    items.append((aa * (1.0 + 1e-7) if hole else aa, None if hole else sh['color'], a))
                    if is_sel:
                        hi.append(a)
        items.sort(key=lambda t: -t[0])
        for _aa, col, a in items:
            dr.polygon(scr(a), fill=col if col else hole_col)
        if below is not None:
            arr = np.asarray(img).copy()
            msk = (arr[..., 0] == hole_col[0]) & (arr[..., 1] == hole_col[1]) & (arr[..., 2] == hole_col[2])
            if msk.any():
                arr[msk] = below[msk]
                img = Image.fromarray(arr)
                dr = ImageDraw.Draw(img)
        if layout is not None and layout['pockets'] is not None:
            for _ar, a in layout['pockets']['px']:
                xy = scr(a)
                dr.line(xy + xy[:1], fill=(255, 255, 255), width=max(3, 3 * ss))
                dr.line(xy + xy[:1], fill=(30, 30, 30), width=max(1, ss))
        for a in hi:
            xy = scr(a)
            dr.line(xy + xy[:1], fill=(255, 40, 200), width=max(2, 2 * ss))
        if ss > 1:
            img = img.resize((width, height), Image.LANCZOS)
        return img, (f, ox, oy)

    def fit(self, width, height, margin=8):
        f = min((width - 2 * margin) / float(self.W), (height - 2 * margin) / float(self.H))
        return f, (width - self.W * f) / 2.0, (height - self.H * f) / 2.0

    def render_source(self, width, height, bg=(54, 57, 63), margin=8, removed=True, mapping=None):
        """Das Bild selbst; der entfernte Hintergrund erscheint als Karomuster. -> (Bild, Abbildung)."""
        from PIL import Image
        f, ox, oy = mapping or self.fit(width, height, margin)
        rgba = self.work.copy()
        if removed:
            rgba[..., 3] = np.where(self.background()['mask'], 0, 255)
        else:
            rgba[..., 3] = 255
        src = Image.fromarray(rgba, 'RGBA')
        # Ausschnitt: Bildschirm (x, y) -> Bildpunkt ((x - ox) / f, (y - oy) / f)
        im = src.transform((width, height), Image.AFFINE, (1.0 / f, 0.0, -ox / f, 0.0, 1.0 / f, -oy / f),
                           resample=Image.BILINEAR if f < 1.5 else Image.NEAREST)
        yy, xx = np.mgrid[0:height, 0:width]
        inside = (xx >= ox) & (xx < ox + self.W * f) & (yy >= oy) & (yy < oy + self.H * f)
        chk = np.where(((yy // 10) + (xx // 10)) % 2 == 0, 96, 120).astype(np.uint8)
        back = np.where(inside[..., None], np.stack([chk, chk, chk], axis=2), np.array(bg, dtype=np.uint8)[None, None])
        out = Image.fromarray(back.astype(np.uint8), 'RGB')
        out.paste(im, (0, 0), im)
        return out, (f, ox, oy)

    def region_outline(self, r, tol=0.3):
        """Umriss einer einzelnen Flaeche -> Liste von (n,2)-Feldern in Bildpunkten."""
        reg = self.regions()
        if r < 0 or r >= len(reg['area']):
            return []
        shape_of = np.full(len(reg['area']) + 1, -1, dtype=np.int64)
        shape_of[r] = 0
        out = []
        for sub in _loops(self.chains(), shape_of, 1)[0]:
            a = flatten_sub(sub, tol)
            if a is not None:
                out.append(a)
        return out

    def region_info(self, r, tr=None):
        """-> dict(name, color, share) der Farbe, zu der die Flaeche gehoert (oder None)."""
        for g in self.groups(tr):
            if r in g['regions']:
                reg = self.regions()
                return dict(name=g['name'], color=g['color'], key=g['key'], off=g['off'] or r in g['off_regions'],
                            share=float(reg['area'][r]) / float(max(1, int(reg['area'].sum()))))
        return None
