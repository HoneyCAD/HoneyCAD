# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Generator "Text-Großbuchstabe" (ohne Tk): ein grosser Anfangsbuchstabe und darueber der ganze Name in kleiner Schrift.

Drei Arten (join):
  'on'    die Schrift liegt auf dem Buchstaben (auf Wunsch ein Stueck eingelassen)
  'in'    die Schrift sitzt buendig IM Buchstaben - beide Vorderseiten in einer Ebene, ohne Luft dazwischen. Umgedreht gedruckt liegt die
          ganze Vorderseite auf der Platte: keine Stuetzen, und eine Effektplatte praegt beide Farben.
  'pins'  Buchstabe und Schrift getrennt gedruckt und mit losen Sechskant-Stiften zusammengesteckt. Die Schrift liegt mit der Vorderseite
          auf der Platte (gespiegelt), die Stifte liegen daneben.

Alles Waagerechte ist 2D (manifold3d.CrossSection): L = Grossbuchstabe, S = Schrift, beide in mm in der Lage, die man von vorn sieht. Die
Mitte des Buchstabens liegt im Ursprung, seine Rueckseite auf z = 0. Die Kanten rundet hc.textedge.

Halt: fuer jeden Buchstaben der Schrift wird gemessen, welcher Teil seiner Flaeche auf dem Grossbuchstaben liegt; zu wenig wird gemeldet.
Lose Teile (i-Punkt, Umlaut-Punkte, einzelne Buchstaben neben dem grossen) verbinden schmale Stege auf der Rueckseite.
"""
import math

import manifold3d as mf
import numpy as np

from . import textedge as te
from . import textgen
from .gearcalc import MechError
from .i18n import T

# Vorgabe (zuerst) und Ersatz, wenn eine Schrift fehlt; Archivo Black und Comic Relief liegen HoneyCAD bei (textgen.OWN_FONTS)
FONTS_L = ('Archivo Black', 'Arial Black', 'Arial Bold', 'Arial')
FONTS_S = ('Comic Relief', 'Comic Sans MS', 'Arial')
SAFE = 0.8                 # mm: so duenn darf eine Wand noch sein (2 Linien der 0,4er Duese)
WEAK = 1.0 / 3.0           # Anteil der Flaeche eines Buchstabens auf dem grossen: darunter "wenig Halt" (das "o" im Testaufbau des Nutzers,
#                            das er selbst knapp fand, lag zu 27 % auf)
HOLD = 0.2                 # ... ab hier haelt ein einzelnes Teil (i-Punkt, Buchstabe ohne Verbindung) von allein
BARE = 0.03                # ... darunter liegt er praktisch gar nicht auf
PIN_SIZES = (4.0, 3.5, 3.0, 2.5, 2.2, 2.0, 1.8, 1.6, 1.4, 1.2, 1.0)
PIN_AIM = 1.4              # mm: so dick sollen die Stifte wenigstens werden, wenn die Schrift von selbst verstaerkt wird
BOLD_MAX = 0.8             # mm: mehr wird nie von selbst verstaerkt (sonst laufen die Schlaufen zu)
PIN_END = 0.2              # Luft an jedem Stiftende (mm)
PIN_FLOOR = 0.8            # so viel Material bleibt vor dem Loch in der Schrift (Vorderseite) und hinter dem im Buchstaben
GAP = 6.0                  # Abstand der Teile auf der Druckplatte
GRIP_COLORS = dict(ok='#3f9b57', weak='#f2a516', bare='#e0622a', loose='#d32f2f')
_outl, _body, _shift = {}, {}, {}
FANS = []                  # (fuer Messungen) Baender, die trianguliert statt als Streifen gelegt wurden
PLAIN = []                 # (fuer Tests) Rundungen, bei denen ein Band einfach trianguliert oder die Kante weggelassen wurde


def _num(v, nd=1):
    s = ('%.' + str(nd) + 'f') % v
    return (s.rstrip('0').rstrip('.') if '.' in s else s)


# ------------------------------------------------------------------ Schriften und Umrisse
def font_or(name, choices):
    """Name einer vorhandenen Schrift: die gewaehlte, sonst die erste vorhandene der Vorschlaege -> (Name, war sie da?)"""
    if name and textgen._resolve(name):
        return name, True
    s = textgen.similar(name) if name else None                  # Arial, Comic Sans MS ... fehlen: die freie Schrift, die ihnen gleicht
    for c in ((s[1],) if s else ()) + tuple(choices):
        if textgen._resolve(c):
            return c, not name
    return 'Arial', not name


def _loops(img_text, f, anchor):
    """Umrisse eines gezeichneten Textes in Bildpunkten (y nach oben, 0 = Grundlinie), Unterpixel-genau"""
    from PIL import Image, ImageDraw
    from skimage import measure
    l, t, r, b = f.getbbox(img_text)
    pad = 6
    w, h = int(math.ceil(r - l)) + 2 * pad, int(math.ceil(b - t)) + 2 * pad
    if w <= 2 * pad or h <= 2 * pad:
        return []
    img = Image.new('L', (w, h), 0)
    ImageDraw.Draw(img).text((pad - l, pad - t), img_text, fill=255, font=f)
    arr = np.asarray(img, dtype=np.float32)
    out = []
    for c in measure.find_contours(arr, 127.5):
        if len(c) >= 6:
            out.append(np.stack([c[:-1, 1] - pad + l, anchor - (c[:-1, 0] - pad + t)], axis=1))
    return out


def outline(text, font, px):
    """-> dict(cs, cap, glyphs [(Zeichen, CrossSection oder None)], at / adv (Stelle im Text und Breite je Zeichen), miss [fehlende Zeichen])
    in Bildpunkten bei Schriftgroesse px"""
    key = (text, font, px)
    r = _outl.get(key)
    if r is not None:
        return r
    f = textgen._load_font(font, px)
    try:
        asc = float(f.getmetrics()[0])
    except Exception:   # noqa
        asc = 0.8 * px

    def sec(s, dx=0.0):
        lo = _loops(s, f, asc)
        if not lo:
            return None
        cs = mf.CrossSection([p + (dx, 0.0) for p in lo], mf.FillRule.EvenOdd).simplify(0.06)
        return None if cs.is_empty() else cs
    cs = sec(text)
    glyphs, at, adv = [], [], []
    for i, ch in enumerate(text):
        if not ch.isspace():
            glyphs.append((ch, sec(ch, float(f.getlength(text[:i + 1])) - float(f.getlength(ch))) if len(text) > 1 else cs))
            at.append(i)
            adv.append(float(f.getlength(ch)))
    none = bytes(f.getmask('\U0010fffe'))                        # so zeichnet die Schrift ein Zeichen, das sie nicht hat (leer oder ein Kaestchen)
    miss = [c for c, g in glyphs if g is None or bytes(f.getmask(c)) == none]
    l, t, _r, b = f.getbbox('H')
    cap = float(b - t) if b - t > 0.2 * px else 0.7 * px
    if len(_outl) > 60:
        _outl.clear()
    _outl[key] = r = dict(cs=cs, cap=cap, glyphs=glyphs, at=at, adv=adv, miss=list(dict.fromkeys(miss)))
    return r


def spaced(o, gap):
    """Buchstaben um gap (Bildpunkte) weiter auseinander (+) oder zusammen (-); Leerzeichen zaehlen mit. Enger als bis zu 60 % des schmalsten
    Buchstabens geht es nicht, sonst stuende er vor seinem Vorgaenger. -> (Umriss, glyphs, wirklicher Abstand)"""
    if abs(gap) < 1e-9 or len(o['glyphs']) < 2:
        return o['cs'], o['glyphs'], gap
    gap = max(gap, -0.6 * min(a for a in o['adv']))
    gl = [(c, None if g is None else g.translate((i * gap, 0.0))) for i, (c, g) in zip(o['at'], o['glyphs'])]
    return mf.CrossSection.batch_boolean([g for _c, g in gl if g is not None], mf.OpType.Add), gl, gap


def _raster(mm, frac):
    """Schriftgroesse in Bildpunkten: rund 0,05 mm je Punkt, in Stufen (Zwischenspeicher)"""
    want = mm / frac / 0.05
    return next((p for p in (600, 1000, 1600) if p >= want), 2400)


def initial(d):
    """Der Text des Grossbuchstabens: der eingetragene, sonst der erste Buchstabe des Namens, gross"""
    s = ' '.join(str(d.get('letter') or '').split())
    if s:
        return s[:3]
    t = ' '.join(str(d.get('text') or '').split())
    return (t[:1].upper() or 'H')[:2]


def name_of(d):
    return ' '.join(str(d.get('text') or '').split())


def shapes(d):
    """2D-Formen ohne Lage der Schrift: -> dict(L, S, glyphs [(Zeichen, CrossSection)], fonts, notes). S und glyphs: Mitte der Breite und halbe
    Hoehe der Grossbuchstaben im Ursprung, schon gedreht und verstaerkt."""
    notes = []
    fl, okl = font_or(d['l_font'], FONTS_L)
    fs, oks = font_or(d['s_font'], FONTS_S)
    for want, ok, got in ((d['l_font'], okl, fl), (d['s_font'], oks, fs)):
        if not ok:
            notes.append(T('Die Schrift „%s“ ist nicht installiert - ersetzt durch „%s“.') % (want, got))
    big = initial(d)
    eps = (0.03, 0.01, 0.006, 0.004)[int(d['fine'])]
    o = outline(big, fl, _raster(d['l_size'], 0.7))
    if o['cs'] is None:
        raise MechError(T('Die Schrift „%s“ hat kein Zeichen für „%s“.') % (fl, big))
    for ch in o['miss']:
        notes.append(T('Die Schrift „%s“ hat kein Zeichen für „%s“ - wähle eine andere Schrift.') % (fl, ch))
    b = o['cs'].bounds()
    k = d['l_size'] / max(b[3] - b[1], 1e-6)
    L = o['cs'].translate((-(b[0] + b[2]) / 2.0, -(b[1] + b[3]) / 2.0)).scale((k, k)).simplify(eps)
    name = name_of(d)
    if not name:
        raise MechError(T('Gib einen Namen oder ein Wort ein.'))
    o = outline(name, fs, _raster(d['s_size'], 0.7))
    if o['cs'] is None:
        raise MechError(T('Die Schrift „%s“ hat kein Zeichen für „%s“.') % (fs, name))
    for ch in o['miss']:
        notes.append(T('Die Schrift „%s“ hat kein Zeichen für „%s“ - wähle eine andere Schrift.') % (fs, ch))
    k = d['s_size'] / o['cap']
    cs, glyphs, gap = spaced(o, d['s_gap'] / k)
    if gap > d['s_gap'] / k + 1e-6:
        notes.append(T('Die Buchstaben lassen sich höchstens %s mm zusammenschieben, sonst stehen sie übereinander.') % _num(-gap * k, 1))
    b = cs.bounds()

    def put(cs):
        cs = cs.translate((-(b[0] + b[2]) / 2.0, -o['cap'] / 2.0)).scale((k, k)).simplify(0.8 * eps)
        if d['s_bold'] > 1e-6:
            cs = cs.offset(d['s_bold'], mf.JoinType.Round, 2.0, 48).simplify(0.8 * eps)
        return cs.rotate(d['s_rot']) if abs(d['s_rot']) > 1e-6 else cs
    return dict(L=L, S=put(cs), glyphs=[(c, put(g)) for c, g in glyphs if g is not None], fonts=(fl, fs), notes=notes,
                big=big, name=name)


def needed_bold(sh, d):
    """Verstaerkung, die die Schrift zum Drucken braucht (0,1er Schritte, hoechstens BOLD_MAX): keine laengeren Haarlinien unter 0,8 mm;
    mit Stiften so viel, dass jeder aufliegende Buchstabe einen Stift von PIN_AIM mm bekommt."""
    S = sh['S'].translate(sh['shift'])
    b = bolder(S, SAFE / 2.0) if thin_share(S) >= 3.0 else 0.0
    if d['join'] == 'pins' and d['pins_on'] and d['s_thick'] >= 1.0 + PIN_FLOOR:
        s = d['pin_s'] if d['pin_mode'] != 'auto' else PIN_AIM
        plan = PinPlan(S, rests_on(sh['L'], d), [(c, g.translate(sh['shift'])) for c, g in sh['glyphs']], d['pin_wall'], d['tol'])
        lack = [plan.need(s) - plan.have[i] for i in range(plan.n) if plan.on[i] > 2.0 and plan.have[i] > 0.0]
        if lack and max(lack) > 0.0:
            b = max(b, math.ceil(max(lack) * 10.0 + 0.5) / 10.0)         # (+ 0,05: die Mitte des Strichs liegt selten genau richtig)
    return min(b, BOLD_MAX)


# ------------------------------------------------------------------ Lage und Halt
def rests_on(L, d):
    """Wo auf der Vorderseite des Buchstabens die Schrift wirklich aufliegt: ohne die gerundete Kante"""
    if d['join'] == 'in' or d['edge'] == 'none' or d['l_edge'] < 0.05:
        return L
    c = L.offset(-max(0.0, d['l_edge'] - d['sink']), mf.JoinType.Round, 2.0, 24)
    return L if c.is_empty() else c


def _falte(a, b):
    """Faltung, nur die Stellen, an denen b ganz in a liegt: Zahl fuer Zahl wie scipy.signal.fftconvolve(a, b, mode='valid'), das aber erst
    0.2 s lang Statistik und mehr laedt"""
    from scipy import fft
    s = [m + n - 1 for m, n in zip(a.shape, b.shape)]
    f = [fft.next_fast_len(k, True) for k in s]
    c = fft.irfftn(fft.rfftn(a, f) * fft.rfftn(b, f), f)[:s[0], :s[1]]
    h, w = (m - n + 1 for m, n in zip(a.shape, b.shape))
    j, i = (s[0] - h) // 2, (s[1] - w) // 2
    return c[j:j + h, i:i + w]


def best_shift(sh, d):
    """Lage der Schrift, in der jeder ihrer Buchstaben moeglichst viel Halt hat (gesucht rund um die uebliche Lage) -> (dx, dy)"""
    L = rests_on(sh['L'], d)
    key = tuple(hash(np.round(np.concatenate(te.polys(c)), 3).tobytes()) for c in (L, sh['S']))
    if key in _shift:
        return _shift[key]
    px = max(0.4, d['l_size'] / 220.0)
    lo = te.polys(L)
    A = np.concatenate(lo)
    a0, a1 = A.min(0), A.max(0)
    sb = sh['S'].bounds()
    W, H = sb[2] - sb[0], d['l_size']
    home = -0.29 * H
    rx, ry = 0.35 * max(W, a1[0] - a0[0]), 0.85 * H          # in der Hoehe ueber den ganzen Buchstaben (T, F: der Balken oben haelt am besten)
    x0, y0 = a0[0] - rx - W, a0[1] - 1.2 * ry - (sb[3] - sb[1])
    w, h = int((a1[0] + rx + W - x0) / px) + 4, int((a1[1] + 1.2 * ry + (sb[3] - sb[1]) - y0) / px) + 4
    ML = te.mask_of(lo, x0, y0, px, w, h).astype(np.float32)
    nx, ny = int(rx / px), int(ry / px)
    DX, DY = np.meshgrid(np.arange(-nx, nx + 1) * px, home + np.arange(-ny, ny + 1) * px)
    tot, low = np.zeros_like(DX), np.full_like(DX, 9.0)
    n = 0
    for _c, g in sh['glyphs']:
        gl = te.polys(g)
        if not gl:
            continue
        G = np.concatenate(gl)
        g0, g1 = G.min(0) - px, G.max(0) + px
        gw, gh = int((g1[0] - g0[0]) / px) + 2, int((g1[1] - g0[1]) / px) + 2
        MG = te.mask_of(gl, g0[0], g0[1], px, gw, gh).astype(np.float32)
        area = float(MG.sum())
        if area < 3:
            continue
        C = _falte(ML, MG[::-1, ::-1]) / area                # C[j, i] = Anteil, wenn die Maske bei (i, j) beginnt
        i = np.clip(np.round((g0[0] + DX - x0) / px).astype(int), 0, C.shape[1] - 1)
        j = np.clip(np.round((g0[1] + DY - y0) / px).astype(int), 0, C.shape[0] - 1)
        r = C[j, i]
        tot += r
        low = np.minimum(low, np.minimum(r / 0.5, 1.0))
        n += 1
    if not n:
        return 0.0, home
    # der schlechteste Buchstabe zaehlt viel (bis er zur Haelfte aufliegt), dann die aufliegende Flaeche aller; bei gleichem Halt moeglichst
    # mittig und in der ueblichen Hoehe (0.153.1: bis dahin zog die uebliche Hoehe zu stark - „n“ 41 % statt 99 % beim Nutzer)
    score = 1.2 * low + 2.5 * tot / n - 0.45 * np.abs(DX) / max(rx, 1e-6) - 0.2 * np.abs(DY - home) / ry
    k = np.unravel_index(int(np.argmax(score)), score.shape)
    if len(_shift) > 200:
        _shift.clear()
    _shift[key] = r = (round(float(DX[k]) * 2.0) / 2.0, round(float(DY[k]) * 2.0) / 2.0)
    return r


def found_shift(d):
    """Die Lage, die "Bester Halt" fuer diese Einstellungen findet"""
    return best_shift(shapes(d), d)


def _points(cs, h):
    return np.concatenate([te._dense(p, h) for p in te.polys(cs)])


def connect(comps, held, width):
    """Stege zwischen losen Teilen: jedes Teil ohne Halt kommt auf dem kuerzesten Weg an seinen Nachbarn, bis alles an einem Teil mit Halt
    haengt. comps = [CrossSection], held = [bool] -> ([CrossSection der Stege], Zahl der angebundenen Teile)"""
    from scipy.spatial import cKDTree
    n = len(comps)
    if n < 2:
        return [], 0
    P = [_points(c, 0.3) for c in comps]
    Tn = [cKDTree(p) for p in P]
    group = list(range(n))
    bars = []
    todo = sum(1 for h in held if not h)
    for _ in range(n):
        loose = {}
        for i in range(n):
            loose.setdefault(group[i], []).append(i)
        loose = [m for m in loose.values() if not any(held[i] for i in m)]
        if not loose or len(set(group)) < 2:
            break
        best = None
        for m in loose:
            for j in range(n):
                if group[j] == group[m[0]]:
                    continue
                for i in m:
                    dd, k = Tn[j].query(P[i])
                    q = int(dd.argmin())
                    if best is None or dd[q] < best[0]:
                        best = (float(dd[q]), i, j, P[i][q], P[j][k[q]])
        if best is None:
            break
        dist, i, j, a, b = best
        u = (b - a) / dist if dist > 1e-6 else np.array([0.0, 1.0])
        e = 0.7 * width                                          # so weit reicht der Steg in beide Teile hinein
        p, q, v = a - e * u, b + e * u, np.array([-u[1], u[0]]) * width / 2.0
        bars.append(mf.CrossSection([np.array([p - v, q - v, q + v, p + v])], mf.FillRule.NonZero))
        g0, g1 = group[i], group[j]
        group = [g1 if g == g0 else g for g in group]
    return bars, todo


def thin_share(S, half=SAFE / 2.0):
    """Striche, die schmaler sind als 2 * half: laengstes zusammenhaengendes Stueck in mm (Spitzen und Enden zaehlen kaum)"""
    if half <= 0.02:
        return 0.0
    core = S.offset(-half, mf.JoinType.Round, 2.0, 16)
    rest = S if core.is_empty() else S - core.offset(half + 0.06, mf.JoinType.Round, 2.0, 16)
    out = 0.0
    for q in rest.decompose():
        a = q.area()
        if a < 0.15:
            continue
        out = max(out, sum(float(np.sqrt(((np.roll(p, -1, 0) - p) ** 2).sum(1)).sum()) for p in te.polys(q)) / 2.0)
    return out


def bolder(S, half):
    """Um wie viel muss die Schrift kraeftiger werden, damit keine laengere Haarlinie unter 2 * half bleibt (0,1er Schritte)"""
    for k in range(1, 16):
        if thin_share(S, half - 0.1 * k) < 3.0:
            return 0.1 * k
    return 1.5


# ------------------------------------------------------------------ Sechskant-Stifte
def hexagon(s, ang=0.0):
    """Sechskant mit Schluesselweite s um den Ursprung, ang = Drehung (0: zwei Flaechen waagerecht)"""
    a = np.radians(ang + 60.0 * np.arange(6))
    return np.stack([np.cos(a), np.sin(a)], axis=1) * (s / math.sqrt(3.0))


def _bodies(cs, z0, z1, kind, r, fine):
    """te.extrude mit Zwischenspeicher (Regler, die nur die Lage aendern, rechnen die Rundung nicht neu)"""
    if kind == 'none' or r < 0.05:
        return mf.Manifold.extrude(cs, z1 - z0).translate((0.0, 0.0, z0)), 0.0
    lo = te.polys(cs)
    A = np.concatenate(lo)
    c = A.min(0)
    key = (hash(np.round(A - c, 4).tobytes()), len(lo), round(z1 - z0, 5), kind, round(r, 4), fine)
    hit = _body.get(key)
    if hit is None:
        M = te.extrude(cs, 0.0, z1 - z0, kind, r, (4, 8, 12, 16)[fine], tol=(0.02, 0.008, 0.004, 0.003)[fine])
        FANS.append(te.LAST.get('fans', 0))
        if te.LAST.get('plain_bands') or te.LAST.get('fail') or te.LAST.get('r', 0.0) < 0.05:
            PLAIN.append(dict(te.LAST))
        if len(_body) > 24:
            _body.clear()
        _body[key] = hit = (M.translate((-c[0], -c[1], 0.0)), te.LAST.get('r', 0.0))
    return hit[0].translate((float(c[0]), float(c[1]), float(z0))), hit[1]


class PinPlan:
    """Stifte setzen: jeder Buchstabe der Schrift bekommt nach Moeglichkeit mindestens einen. Ein Loch haelt ringsum 'wall' Abstand zum Rand
    des Strichs (Vorgabe: 2 Linien der 0,4er Duese) und 1,2 mm zum Rand des Grossbuchstabens."""

    def __init__(self, S, Lc, glyphs, wall, tol, block=None):
        from scipy import ndimage
        self.wall, self.tol = wall, tol
        C = S ^ Lc
        if block is not None:
            C = C - block
        self.n = len(glyphs)
        self.pts, self.dS, self.dL = np.zeros((0, 2)), np.zeros(0), np.zeros(0)      # (nichts liegt auf: kein Platz)
        self.own = np.zeros((self.n, 0), dtype=bool)
        self.on = [float((g ^ Lc).area()) for _c, g in glyphs]
        self.held = [False] * self.n
        self.have = [0.0] * self.n                               # halbe Strichbreite an der dicksten Stelle auf dem Buchstaben
        if C.is_empty():
            return
        self.DS = te.Dist(te.polys(S), 0.12)
        DL = te.Dist(te.polys(Lc), 0.12)
        b = C.bounds()
        px = max(0.12, max(b[2] - b[0], b[3] - b[1]) / 900.0)
        w, h = int((b[2] - b[0]) / px) + 5, int((b[3] - b[1]) / px) + 5
        x0, y0 = b[0] - 2 * px, b[1] - 2 * px
        M = te.mask_of(te.polys(C), x0, y0, px, w, h)
        ys, xs = np.nonzero(M)
        X = np.stack([x0 + xs * px, y0 + ys * px], axis=1)
        dS, dL = self.DS(X)[0], DL(X)[0]
        G = np.zeros((h, w))
        G[ys, xs] = dS
        ridge = (dS >= ndimage.maximum_filter(G, 5)[ys, xs] - 0.35 * px)              # Mitte der Striche
        X, dS, dL, xs, ys = X[ridge], dS[ridge], dL[ridge], xs[ridge], ys[ridge]
        self.pts, self.dS, self.dL = X, dS, dL
        self.own = np.zeros((self.n, len(X)), dtype=bool)
        for i, (_c, g) in enumerate(glyphs):
            q = te.polys(g)
            if q:
                self.own[i] = te.mask_of(q, x0, y0, px, w, h)[ys, xs]
            if self.own[i].any():
                self.have[i] = float(dS[self.own[i]].max())

    def need(self, s):
        """halbe Strichbreite, die ein Stift der Schluesselweite s mindestens braucht"""
        return (s + self.tol) / 2.0 + self.wall

    def fits(self, s):
        """-> (Luft zum Rand, Drehung) je Kandidat; -1 = passt nicht"""
        hs = s + self.tol
        ok = (self.dS >= hs / 2.0 + self.wall - 1e-6) & (self.dL >= hs / math.sqrt(3.0) + 1.2)
        best, ang = np.full(len(self.pts), -1.0), np.zeros(len(self.pts))
        ii = np.nonzero(ok)[0]
        if not len(ii):
            return best, ang
        for a in range(0, 60, 10):                               # Flaechen moeglichst laengs zum Strich drehen
            H = hexagon(hs, a)
            H = np.concatenate([H + f * (np.roll(H, -1, axis=0) - H) for f in (0.0, 0.25, 0.5, 0.75)])     # (Kerben zwischen Buchstaben)
            Q = (self.pts[ii][:, None] + H[None]).reshape(-1, 2)
            c = self.DS(Q)[0].reshape(len(ii), -1).min(1)
            up = c > best[ii]
            best[ii[up]], ang[ii[up]] = c[up], a
        best[best < self.wall - 1e-4] = -1.0
        return best, ang

    def place(self, s, most):
        """-> [(x, y, Drehung, Nummer des Buchstabens)]. Erst bekommt jeder Buchstabe einen - der mit dem wenigsten Platz zuerst -, dann die
        weiteren. Wo Buchstaben ineinander geschoben sind, zaehlt ein Stift fuer alle, die er trifft."""
        c, ang = self.fits(s)
        good = c > 0
        out = []
        gap = max(3.0 * s, 5.0)
        at = []                                                  # Kandidat jedes gesetzten Stifts
        room = [int((good & self.own[i]).sum()) for i in range(self.n)]
        todo = sorted(range(self.n), key=lambda i: room[i])
        for k in range(most):
            for i in (todo if k == 0 else range(self.n)):
                jj = np.nonzero(good & self.own[i])[0]
                if not len(jj) or sum(1 for q in at if self.own[i][q]) > k:
                    continue
                P = self.pts[jj]
                far = np.full(len(jj), 1e9)
                for x, y, _a, _i in out:
                    far = np.minimum(far, np.hypot(P[:, 0] - x, P[:, 1] - y))
                mine = [q for q in at if self.own[i][q]]
                if k == 0 and mine:
                    continue
                use = far >= (max(gap, 10.0) if mine else gap if k == 0 and (far >= gap).any() else min(gap, 2.2 * s))
                if not use.any():
                    continue
                if mine:                                         # weitere Stifte: weit weg vom ersten
                    sc = np.where(use, np.minimum(far, 40.0) + 4.0 * np.minimum(c[jj], self.wall + 1.0), -1e9)
                else:                                            # der erste: wo der Strich am kraeftigsten ist
                    mid = P.mean(0)
                    sc = np.where(use, np.minimum(c[jj], self.wall + 1.0) - 0.01 * np.hypot(*(P - mid).T), -1e9)
                q = int(np.argmax(sc))
                out.append((float(P[q, 0]), float(P[q, 1]), float(ang[jj[q]]), i))
                at.append(jj[q])
        self.held = [any(self.own[i][q] for q in at) for i in range(self.n)]       # Buchstabe hat einen Stift (auch einen gemeinsamen)
        return out

    def auto(self, most):
        """Groesste Schluesselweite, mit der so viele Buchstaben wie moeglich einen Stift bekommen -> (s, Stifte)"""
        best = None
        for s in PIN_SIZES:
            c, _a = self.fits(s)
            n = sum(1 for i in range(self.n) if (self.own[i] & (c > 0)).any())
            if n and (best is None or n > best[0]):
                best = (n, s)
            if n == sum(1 for a in self.on if a > 0.5):
                break
        if best is None:
            return PIN_SIZES[-1], []
        return best[1], self.place(best[1], most)


def pin_body(s, length):
    """Stift liegend auf einer Flaeche, Achse laengs x ab 0, Enden angefast, Unterseite z = 0"""
    c = min(0.3, 0.15 * s, 0.2 * length)
    ps = []
    for x, q in ((0.0, s - 2 * c), (c, s), (length - c, s), (length, s - 2 * c)):
        H = hexagon(q, 0.0)                                      # zwei Flaechen waagerecht: oben und unten
        ps.append(np.column_stack([np.full(6, x), H[:, 0], H[:, 1]]))
    return mf.Manifold.hull_points(np.concatenate(ps)).translate((0.0, 0.0, s / 2.0))


# ------------------------------------------------------------------ Bauen
def _clean(M, vmin=0.02):
    """Splitter ohne nennenswertes Volumen weg (wo sich zwei Waende genau decken)"""
    ps = M.decompose()
    if len(ps) < 2:
        return M
    keep = [p for p in ps if p.volume() > vmin]
    return mf.Manifold.compose(keep) if len(keep) < len(ps) and keep else M


def _magnets(L, d, notes):
    from . import svggen as sg
    form, a, b, h, t = d['mag_form'], d['mag_a'], d['mag_b'], d['mag_h'], d['mag_tol']
    reach = sg.magnet_reach(form, a, b, t)
    pos = sg._spread(te.polys(L), int(d['mag_n']), reach)
    if not pos:
        notes.append(T('Der Magnet passt nicht in den Großbuchstaben - wähle einen kleineren (Wand ringsum mindestens 1 mm).'))
        return None
    if len(pos) > 1:                                             # zu viele gewuenscht: Aussparungen duerfen sich nicht beruehren
        keep = []
        for p in pos:
            if all(math.hypot(p[0] - q[0], p[1] - q[1]) >= 2.0 * reach + 1.0 for q in keep):
                keep.append(p)
        if len(keep) < len(pos):
            notes.append(T('Nur %d von %d Magneten passen nebeneinander.') % (len(keep), len(pos)))
        pos = keep
    if form == 'round':
        one = mf.CrossSection.circle(a / 2.0 + t, 72)
    else:
        one = mf.CrossSection.square((a + 2 * t, (a if form == 'square' else b) + 2 * t), True)
    cs = mf.CrossSection.batch_boolean([one.translate(p) for p in pos], mf.OpType.Add)
    return dict(cs=cs, pos=pos, depth=h + t, text=sg.magnet_text(form, a, b, h))


def _grip(sh, S, glyphs, Lc, comps, held, linked):
    """Halt je Buchstabe: [dict(ch, share, state, cs)]"""
    out = []
    for ch, g in glyphs:
        a = float(g.area())
        if a < 1e-6:
            continue
        on = float((g ^ Lc).area()) / a
        st = 'ok' if on >= WEAK else ('weak' if on >= BARE else 'bare')
        if st == 'bare' and not linked:
            mine = [i for i, c in enumerate(comps) if float((c ^ g).area()) > 0.5 * a]
            if mine and not any(held[i] for i in mine):
                st = 'loose'
        out.append(dict(ch=ch, share=on, state=st, cs=g))
    return out


def _quote(chars):
    return ', '.join('„%s“' % c for c in chars)


def build(d):
    """-> dict(parts, facts, notes, asm, grip, shift ...) wie die anderen Generatoren. parts[0] ist immer der Grossbuchstabe."""
    del PLAIN[:], FANS[:]
    sh = shapes(d)
    sh['shift'] = dx, dy = best_shift(sh, d) if d['pos'] == 'best' else (d['dx'], d['dy'])
    bold = d['s_bold']
    if d['bold_auto']:
        b = needed_bold(sh, d)
        if b > 0.0:
            bold = round(bold + b, 2)
            sh = dict(shapes(dict(d, s_bold=bold)), shift=(dx, dy))
    notes = list(sh['notes'])
    L, mode = sh['L'], d['join']
    S = sh['S'].translate((dx, dy))
    glyphs = [(c, g.translate((dx, dy))) for c, g in sh['glyphs']]
    Tk, t, fine = d['l_thick'], d['s_thick'], d['fine']
    Lc = rests_on(L, d)
    kind = d['edge']
    # ---- Teile der Schrift, die nichts haelt
    comps = [c for c in S.decompose() if c.area() > 0.02]
    held = [float((c ^ Lc).area()) >= max(2.5, HOLD * float(c.area())) for c in comps]
    big_parts = L.decompose()
    if len(big_parts) > 1:                                       # Ö, Ü, Ä ...: die Punkte des Grossbuchstabens
        a = [float(c.area()) for c in big_parts]
        bars, _n = connect(big_parts, [v == max(a) for v in a], max(3.0, 0.05 * d['l_size']))
        if bars and d['link']:
            L = mf.CrossSection.batch_boolean([L] + bars, mf.OpType.Add)
            Lc = rests_on(L, d)
            notes.append(T('Die einzelnen Teile von „%s“ sind mit Stegen verbunden.') % sh['big'])
        elif bars:
            notes.append(T('„%s“ besteht aus einzelnen Teilen, die nichts verbindet - schalte „Lose Teile verbinden“ ein.') % sh['big'])
    sink = 0.0 if mode == 'in' else min(d['sink'], Tk - 1.0, t - 0.4)
    if mode != 'in' and d['sink'] > sink + 1e-6:
        notes.append(T('Einlassen auf %s mm begrenzt.') % _num(sink, 2))
    if mode == 'in' and t > Tk - 0.8:
        t = Tk - 0.8
        notes.append(T('Die Schrift reicht höchstens bis 0.8 mm vor die Rückseite: %s mm tief.') % _num(t, 2))
    # ---- Magnete (Rueckseite)
    mag = _magnets(L, d, notes) if d['mag_on'] else None
    free = Tk - (t if mode == 'in' else sink)                    # Material hinter der Schrift
    if mag and free - mag['depth'] < 0.4:
        raise MechError(T('Magnet (%s mm tief) und Schrift passen nicht hintereinander in den Großbuchstaben (%s mm dick). Mach ihn mindestens %s mm dick.')
                        % (_num(mag['depth'], 2), _num(Tk, 1), _num(Tk - free + mag['depth'] + 0.8, 1)))
    if mag and free - mag['depth'] < 0.79:
        notes.append(T('Vor dem Magneten bleiben nur %s mm - ab 0.8 mm ist es sicher dicht.') % _num(free - mag['depth'], 2))
    # ---- Stifte
    pins, psize, plan, pin_len = [], 0.0, None, 0.0
    if mode == 'pins' and d['pins_on']:
        hs = min(t - PIN_FLOOR, t)                               # Loch in der Schrift
        hl = min(d['pin_in'], free - PIN_FLOOR)
        block = None
        if mag and hl > free - mag['depth'] - 0.6:
            if free - mag['depth'] - 0.6 >= 2.0:
                hl = free - mag['depth'] - 0.6
            else:                                                # kein Platz hinter dem Loch: Stifte neben die Magnete
                block = mag['cs'].offset(3.2, mf.JoinType.Round, 2.0, 24)
        if hs < 1.0:
            notes.append(T('Die Schrift ist zu dünn für Stifte: ab %s mm Dicke passt ein Loch hinein (davor bleiben %s mm).') % (
                _num(1.0 + PIN_FLOOR, 1), _num(PIN_FLOOR, 1)))
        else:
            plan = PinPlan(S, Lc, glyphs, d['pin_wall'], d['tol'], block)
            if d['pin_mode'] == 'auto':
                psize, pins = plan.auto(int(d['pin_max']))
            else:
                psize = d['pin_s']
                pins = plan.place(psize, int(d['pin_max'])) if len(plan.pts) else []
            pin_len = hs + hl - 2.0 * PIN_END
        if pins:                                                 # ein Teil mit Stift haelt, auch wenn es wenig aufliegt
            got = [any(float((c ^ mf.CrossSection.circle(0.05, 8).translate(p[:2])).area()) > 1e-4 for p in pins) for c in comps]
            held = got
    # ---- Stege
    bars, linked = [], 0
    if d['link'] and not all(held):
        bars, linked = connect(comps, held, d['link_w'])
    elif not all(held):
        n = sum(1 for h in held if not h)
        notes.append(T('%d loses Teil der Schrift hat keinen Halt (Punkte, einzelne Buchstaben) - schalte „Lose Teile verbinden“ ein.') % n if n == 1 else
                     T('%d lose Teile der Schrift haben keinen Halt (Punkte, einzelne Buchstaben) - schalte „Lose Teile verbinden“ ein.') % n)
    if bars:
        notes.append(T('%d Stege auf der Rückseite halten lose Teile der Schrift.') % len(bars) if len(bars) > 1 else
                     T('Ein Steg auf der Rückseite hält ein loses Teil der Schrift.'))
    B = mf.CrossSection.batch_boolean(bars, mf.OpType.Add) if bars else None
    # ---- Koerper (zusammengebaut, Vorderseite oben)
    rl, rs = d['l_edge'], d['s_edge']
    if mode == 'in':
        # beide Vorderseiten in einer Ebene. Gerundet wird der GEMEINSAME Umriss: die Fuge zwischen den Farben bleibt geschlossen,
        # die Kante laeuft ohne Absatz von einer Farbe in die andere
        r = min(rl, t - 0.4)
        if kind != 'none' and rl > r + 1e-6:
            notes.append(T('Kante auf %s mm begrenzt (die eingelassene Schrift ist %s mm dick).') % (_num(r, 2), _num(t, 1)))
        z0 = Tk - t
        U, _r = _bodies(L + S, z0, Tk, kind, r, fine)            # nur die Schicht der Schrift; darunter steht der Buchstabe allein
        # getrennt wird nur an der Fuge zwischen den Farben; aussen gehen die Schnittkoerper 1 mm ueber den Umriss hinaus - Waende, die
        # genau aufeinander liegen, ergaeben haarfeine Splitter
        over = S.offset(1.0, mf.JoinType.Round, 2.0, 24)
        Lx = L.offset(0.002, mf.JoinType.Miter, 2.0)
        cut = mf.Manifold.extrude(over - (Lx - S), t + 2.0).translate((0.0, 0.0, z0 - 1.0))
        small = U ^ cut
        big = (U - cut) + mf.Manifold.extrude(L, z0)
        zs = z0
    else:
        big, r = _bodies(L, 0.0, Tk, kind, min(rl, Tk - 0.4), fine)
        if kind != 'none' and rl > Tk - 0.4:
            notes.append(T('Kante des Großbuchstabens auf %s mm begrenzt.') % _num(Tk - 0.4, 2))
        zs = Tk - sink
        r2 = min(rs, t - sink - 0.4) if sink > 0 else min(rs, t - 0.4)
        if kind != 'none' and rs > r2 + 1e-6:
            notes.append(T('Kante der Schrift auf %s mm begrenzt.') % _num(max(r2, 0.0), 2))
        small, _r = _bodies(S, zs, zs + t, kind, max(r2, 0.0), fine)
        if sink > 0:
            play = d['tol'] / 2.0 if mode == 'pins' else 0.0     # getrennt gedruckt: Luft ringsum
            P = S if B is None else S + B
            P = P.offset(play, mf.JoinType.Round, 2.0, 24) if play > 0 else P
            big = big - mf.Manifold.extrude(P, sink + 50.0).translate((0.0, 0.0, zs))
    if B is not None:
        edge = 0.0 if kind == 'none' else (min(rl, t - 0.4) if mode == 'in' else min(rs, t - 0.4))
        bh = max(min(t - edge, max(0.8, 0.6 * t)), min(0.6, t))
        W = mf.Manifold.extrude(B, bh).translate((0.0, 0.0, zs))
        small = small + W
        if mode == 'in':
            big = big - W
    if mag:
        big = big - mf.Manifold.extrude(mag['cs'], mag['depth'] + 1.0).translate((0.0, 0.0, -1.0))
    loose = []
    if pins:
        hc = mf.CrossSection.batch_boolean([mf.CrossSection([hexagon(psize + d['tol'], a) + (x, y)], mf.FillRule.NonZero) for x, y, a, _i in pins],
                                           mf.OpType.Add)
        small = small - mf.Manifold.extrude(hc, hs + 1.0).translate((0.0, 0.0, zs - 1.0))
        big = big - mf.Manifold.extrude(hc, hl + 50.0).translate((0.0, 0.0, zs - hl))
        one = pin_body(psize, pin_len)
        for x, y, a, _i in pins:                                 # eingesteckt: Achse senkrecht
            loose.append(one.translate((0.0, 0.0, -psize / 2.0)).rotate((0.0, -90.0, 0.0)).rotate((0.0, 0.0, a + 90.0)).translate((x, y, zs - hl + PIN_END)))
    big, small = _clean(big), _clean(small)
    if small.is_empty() or big.is_empty():
        raise MechError(T('Mit diesen Maßen bleibt von einem der beiden Teile nichts übrig.'))
    # ---- Halt
    grip = _grip(sh, S, glyphs, Lc, comps, held, bool(bars) or all(held))
    bare = [g['ch'] for g in grip if g['state'] in ('bare', 'loose')]
    weak = [g for g in grip if g['state'] == 'weak']
    if bare:
        notes.append(T('Kein Halt: %s liegt nicht auf dem großen „%s“ und hängt nur an den Nachbarn. Verschiebe oder vergrößere die Schrift.') % (_quote(bare), sh['big'])
                     if len(bare) == 1 else
                     T('Kein Halt: %s liegen nicht auf dem großen „%s“ und hängen nur an den Nachbarn. Verschiebe oder vergrößere die Schrift.') % (_quote(bare), sh['big']))
    if weak:
        ls = ', '.join('„%s“ (%d %%)' % (g['ch'], round(100 * g['share'])) for g in weak)
        notes.append(T('Wenig Halt: %s - nur so viel der Fläche liegt auf dem großen „%s“.') % (ls, sh['big']))
    if plan is not None:
        miss = [i for i in range(len(glyphs)) if not plan.held[i]]
        smin = psize if d['pin_mode'] != 'auto' else PIN_SIZES[-1]
        thin = [i for i in miss if plan.on[i] > 0.5]
        off = [i for i in miss if plan.on[i] <= 0.5 and glyphs[i][0] not in bare]
        if thin:
            more = max(plan.need(smin) - plan.have[i] for i in thin)
            s = T('Kein Stift für %s: der Strich ist dort zu dünn oder liegt zu knapp auf.') % _quote([glyphs[i][0] for i in thin])
            if 0.0 < more <= 1.5:
                s += ' ' + T('Mit „Striche kräftiger“ +%s mm wäre Platz.') % _num(math.ceil(more * 10.0 - 1e-6) / 10.0, 1)
            notes.append(s)
        if off:
            notes.append(T('Kein Stift für %s: liegt nicht auf dem großen Buchstaben.') % _quote([glyphs[i][0] for i in off]))
        if pins and psize < PIN_AIM - 1e-6:
            notes.append(T('Die Stifte sind nur %s mm dick - mit einer kräftigeren Schrift werden sie stärker.') % _num(psize, 1))
        if len(pins) == 1:
            notes.append(T('Nur ein Stift hat Platz - klebe die Schrift zusätzlich fest.'))
        if not pins:
            notes.append(T('Es passt kein Stift: Schrift kräftiger oder größer machen, oder die Teile kleben.'))
    lt = thin_share(S)
    if lt >= 3.0:
        notes.append(T('Haarlinien unter %s mm druckt eine 0.4er Düse nicht sicher: „Striche kräftiger“ +%s mm hilft.') % (
            _num(SAFE, 1), _num(bolder(S, SAFE / 2.0), 1)))
    # ---- Teile, Farben, Ablage
    cl, cs_ = d['color'], d['color2']
    nl, ns, np_ = T('Großbuchstabe') + ' ' + sh['big'], T('Schrift') + ' ' + sh['name'], T('Stifte')
    asm = [(big, cl, nl), (small, cs_, ns)] + ([(mf.Manifold.compose(loose), cl, np_)] if loose else [])
    show = []
    for g in grip:
        if not g['cs'].is_empty():
            show.append((mf.Manifold.extrude(g['cs'], t).translate((0.0, 0.0, zs)), GRIP_COLORS[g['state']], g['ch']))
    grip3d = [(mf.Manifold.extrude(L, max(zs, 0.4)), '#c9c4ba', nl)] + show
    flip = lambda M, h: M.rotate((0.0, 180.0, 0.0)).translate((0.0, 0.0, h))      # noqa: E731  (umdrehen: Vorderseite nach unten)
    if mode == 'pins' and d['layout'] == 'print':
        bb = big.bounding_box()
        A = flip(big, Tk) if d['face'] == 'down' else big
        Sp = flip(small, zs + t) if d['s_face'] == 'down' else small.translate((0.0, 0.0, -zs))
        sb = Sp.bounding_box()
        y = bb[1] - GAP
        Sp = Sp.translate((-(sb[0] + sb[3]) / 2.0, y - sb[4], 0.0))
        parts = [(A, cl, nl), (Sp, cs_, ns)]
        if pins:
            y -= sb[4] - sb[1] + GAP
            per = max(1, int((max(bb[3] - bb[0], sb[3] - sb[0]) + 3.0) // (pin_len + 3.0)))
            rows = []
            for k in range(len(pins)):
                r_, c_ = divmod(k, per)
                n_ = min(per, len(pins) - r_ * per)
                rows.append(one.translate(((c_ - n_ / 2.0) * (pin_len + 3.0) + 1.5, y - r_ * (psize + 3.0) - psize / 2.0, 0.0)))
            parts.append((mf.Manifold.compose(rows), cl, np_))
    elif d['face'] == 'down' and mode == 'in':
        parts = [(flip(M, Tk), c, n) for M, c, n in asm]
    else:
        parts = asm
    # ---- Kennwerte
    b, q = L.bounds(), S.bounds()
    facts = [(nl, '%s × %s × %s mm' % (_num(b[2] - b[0]), _num(b[3] - b[1]), _num(Tk))),
             (ns, '%s × %s × %s mm' % (_num(q[2] - q[0]), _num(q[3] - q[1]), _num(t)))]
    if bold > d['s_bold'] + 1e-6:
        facts.append((T('Verstärkt'), T('Striche von selbst %s mm breiter, %s') % (
            _num(2.0 * (bold - d['s_bold']), 1), T('damit die Stifte Platz haben') if pins and psize >= PIN_AIM - 1e-6 else T('damit sie druckbar sind'))))
    if d['pos'] == 'best':
        facts.append((T('Lage'), (T('%s mm nach links') if dx < 0 else T('%s mm nach rechts')) % _num(abs(dx)) + ', ' + (
            T('%s mm nach unten') if dy < 0 else T('%s mm nach oben')) % _num(abs(dy)) + ' ' + T('(bester Halt)')))
    n = len([c for c in (S if B is None else S + B).decompose() if c.area() > 0.02])
    facts.append((T('Zusammenhang'), T('die Schrift ist ein Stück') if n == 1 else T('die Schrift besteht aus %d einzelnen Stücken') % n))
    nok = sum(1 for g in grip if g['state'] == 'ok')
    facts.append((T('Halt'), T('alle Buchstaben liegen gut auf') if nok == len(grip) else T('%d von %d Buchstaben liegen gut auf') % (nok, len(grip))))
    if pins:
        facts.append((T('Stifte'), T('%d Stück, Sechskant %s mm, %s mm lang (Loch %s mm)') % (len(pins), _num(psize, 2), _num(pin_len, 1), _num(psize + d['tol'], 2))))
    if mag:
        facts.append((T('Magnete'), '%d × %s' % (len(mag['pos']), mag['text'])))
    return dict(parts=[dict(mesh=M, color=c, name=n) for M, c, n in parts], facts=facts, notes=notes, asm=asm, grip3d=grip3d, grip=grip, pins=pins,
                pin_size=psize, pin_len=pin_len, plain=list(PLAIN), fans=sum(FANS), shift=(dx, dy), bold=bold, fonts=sh['fonts'], L=L, S=S, bars=bars, magnets=mag, zs=zs)
