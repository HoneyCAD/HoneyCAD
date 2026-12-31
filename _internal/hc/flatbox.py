# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Flache Gussform (ohne Tk), seit 0.188.0: aus 3D-Figuren werden Hochreliefs mit flacher Rueckseite, dazu eine offene Giesswanne fuer Silikon.

Weg: Die Figur wird so gedreht, dass ihre Schauseite nach oben (+z) zeigt, und an der breitesten Stelle durchgeschnitten. Was davor liegt, behaelt
seine echte Tiefe (Hochrelief). Was dahinter liegt und von vorn zu sehen ist (Schweif, Fluegel), wird nach vorn geholt (`back`, _rear). Unter
Ueberhaengen wird bis zur Rueckseite aufgefuellt (`fill`): druckt ohne Stuetzen, und nichts verhakt sich im Silikon.

Die sichtbare Vorderseite bleibt dabei das ECHTE Netz der Figur, deshalb geht kein Detail verloren. Nur die Fuellung unter den Ueberhaengen und das
nach vorn Geholte kommen aus einem Hoehenraster (0,1 mm). Unter der Vorderseite liegt es ueberall knapp innerhalb der Figur (Minimum im Umkreis r,
danach weichgezeichnet mit demselben Umkreis: jeder Wert ist hoechstens so hoch wie die Figur an dieser Stelle). So schneiden sich die beiden Koerper
nur an den Ueberhaengen, und es bleiben keine Splitter.

Wanne: Die Figuren haben hinten eine quadratische Tasche, in der Wanne steht der passende Zapfen (Wunsch des Nutzers: einstecken und festkleben)."""
import hashlib
import json
import math
import threading

import numpy as np

try:
    import manifold3d as mf
except Exception:   # noqa
    mf = None

from . import bigmesh
from . import hollow as hw
from . import i18n
from . import preview3d as p3
from . import reliefcalc as rc
from .gearcalc import MechError, _num
from .i18n import T

SIDES = [('front', 'Vorn'), ('back', 'Hinten'), ('left', 'Links'), ('right', 'Rechts'), ('top', 'Oben'), ('bottom', 'Unten')]
# Zeilen = Bild nach rechts, Bild nach oben, zum Betrachter
ROT = {'front': ((1, 0, 0), (0, 0, 1), (0, -1, 0)), 'back': ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), 'left': ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
       'right': ((0, 1, 0), (0, 0, 1), (1, 0, 0)), 'top': ((1, 0, 0), (0, 1, 0), (0, 0, 1)), 'bottom': ((1, 0, 0), (0, -1, 0), (0, 0, -1))}
WHAT = [('mold', 'Gießwanne'), ('figs', 'Nur die Figuren')]
FITS = [('keep', 'Wie im Entwurf'), ('size', 'Alle gleich groß')]
SHAPES = [('wave', 'Folgt den Figuren'), ('rect', 'Rechteck')]
JOINS = [('pins', 'Einstecken'), ('one', 'Aus einem Stück')]
COL_TRAY, COL_FIG = '#ece7dc', '#f2b632'
PIN_H = (4.0, 3.0, 2.0, 1.2)                     # Steckzapfen: Hoehe, die groesste passende gilt
PIN_AIR, PIN_ROOF = 0.4, 1.0                     # Luft ueber dem Zapfen in der Tasche; so viel Material muss darueber bleiben
PIN_A = (2.0, 8.0)                               # halbe Breite des Zapfens: kleinste, groesste
PIN_CUT = 0.45                                   # eine Ecke ist abgeschraegt (Anteil der halben Breite): So passt die Figur nur richtig herum
STEP_MM = 0.8                                    # so deutlich steht Vorderes vor Hinterem
GRIP = (30.0, 16.0, 9.0)                         # Griff: Laenge, Breite, Hoehe
WALL_DEG = 1.5                                   # so schraeg oeffnet sich die Wanne: das Silikon geht leichter heraus
MAX_TRIS = 1500000                               # mehr Dreiecke braucht niemand: dann wird das Netz (unsichtbar fein) ausgeduennt
MERK_TRIS = 2000000                              # so viele Dreiecke haelt der Merker (rund 0.5 GB); was gerade gezeigt wird, bleibt immer
SINK = 0.5                                       # so tief stecken die Figuren im Boden der Wanne (aus einem Stueck)
DUST = 0.5                                       # (mm3) kleinere lose Stuecke fallen weg

DEF = dict(what='mold', side='front', rot=[], turn=0.0, fit='keep', size=70.0, auto=True, keep=50.0, back=10.0, thick=2.0, depth=40.0, fill=True,
           count=1, gap=8.0, shape='wave', join='pins', tol=0.15, sil_wall=8.0, sil_top=8.0, wall=2.4, floor=2.0, mark=2.0, grip=True, fill_text=True,
           density=1.1)
LIMITS = dict(turn=(-180.0, 180.0), size=(10.0, 300.0), keep=(5.0, 100.0), back=(0.0, 40.0), thick=(0.0, 15.0), depth=(10.0, 100.0), count=(1, 24),
              gap=(3.0, 40.0), tol=(0.01, 1.0), sil_wall=(3.0, 40.0), sil_top=(3.0, 40.0), wall=(1.2, 20.0), floor=(0.8, 20.0), mark=(0.0, 10.0),
              density=(0.5, 3.0))
_CH = dict(what=WHAT, side=SIDES + [('view', 'Blick')], fit=FITS, shape=SHAPES, join=JOINS)

INFO_TITLE = 'Flache Gussform – so klappt es'
INFO = (
    ('Was ist ein Hochrelief?',
     '• Die Figur steht mit ihrer echten Tiefe heraus und ist nur hinten flach. Ein Flachrelief aus einem Bild ist dagegen stark zusammengedrückt.\n'
     '• Teile, die weit hinten liegen (Schweif, Flügel), holt das Programm nach vorn, damit sie dick genug werden.\n'
     '• Die Feinheiten kommen direkt aus deiner 3D-Figur. Je feiner die Figur modelliert ist, desto feiner wird der Guss.'),
    ('Drucken',
     '• Liegend, wie es im Entwurf liegt, mit 0.08 bis 0.12 mm Schichthöhe. Stützen sind mit „Überhänge auffüllen“ nicht nötig.\n'
     '• Eine feinere Düse (0.2 mm) bringt bei kleinen Figuren sichtbar mehr als eine dünnere Schicht.\n'
     '• PLA und PETG gehen beide.'),
    ('Figuren einstecken',
     '• Die Figuren druckst du fein, die Wanne schnell und grob. Hinten in jeder Figur ist eine quadratische Tasche, am Boden der Wanne der passende Zapfen.\n'
     '• Eine Ecke ist abgeschrägt: So passt jede Figur nur richtig herum.\n'
     '• Klebe die Figuren beim Einstecken fest, zum Beispiel mit Heißkleber, und der Rand soll dicht aufliegen. Sonst läuft Silikon darunter.'),
    ('Silikon gießen',
     '• Wanne waagerecht stellen. Silikon in dünnem Strahl in eine Ecke laufen lassen, bis es von selbst über die Figuren fließt.\n'
     '• Bis zur Stufe innen auffüllen und aushärten lassen, dann am Rand lösen und herausziehen.\n'
     '• Silikon nicht auf Teile aus dem Resin-Drucker gießen, dort härtet es oft nicht aus.'),
    ('In die Silikonform gießen',
     '• Gips, Wachs, Seife, Beton oder Gießharz. Erst eine dünne Schicht einpinseln, dann auffüllen: So bleiben keine Blasen an den Feinheiten.\n'
     '• Für Schokolade und andere Lebensmittel nur Silikon nehmen, das dafür zugelassen ist.'),
)
INFO_NOTE = 'Gießen: nach Angaben von Smooth-On und MatterHackers und Erfahrungen aus Bastler-Foren.'


class FlatError(MechError):
    pass


def norm(d):
    """Einstellungen vervollstaendigen und auf die erlaubten Bereiche bringen"""
    o = dict(DEF, rot=[])
    o.update({k: v for k, v in (d or {}).items() if k in o})
    for k, (lo, hi) in LIMITS.items():
        try:
            v = float(o[k])
            v = v if math.isfinite(v) else float(DEF[k])
        except (TypeError, ValueError):
            v = float(DEF[k])
        v = max(lo, min(hi, v))
        o[k] = int(round(v)) if k == 'count' else v
    for k, items in _CH.items():
        if o[k] not in [i[0] for i in items]:
            o[k] = DEF[k]
    for k in ('auto', 'fill', 'grip', 'fill_text'):
        o[k] = bool(o[k])
    try:
        R = np.asarray(o['rot'], dtype=float).reshape(3, 3)
        ok = bool(np.allclose(R @ R.T, np.eye(3), atol=1e-3) and np.linalg.det(R) > 0.0)
    except (TypeError, ValueError):
        ok = False
    o['rot'] = [round(float(v), 6) for v in R.ravel()] if ok else []
    if o['side'] == 'view' and not ok:
        o['side'] = 'front'
    return o


# ------------------------------------------------------------------ Hoehenraster
def heights(A, c, pad=6):
    """Dreiecke (n, 3, 3) von oben gesehen -> (H (ny, nx), -1e9 = nichts da; x0, y0). Nur Flaechen, die nach oben zeigen, zaehlen."""
    q = A.reshape(-1, 3)
    lo, hi = q.min(0), q.max(0)
    x0, y0 = float(lo[0]) - pad * c, float(lo[1]) - pad * c
    nx, ny = int((hi[0] - x0) / c) + pad + 1, int((hi[1] - y0) / c) + pad + 1
    X = np.column_stack(((q[:, 0] - x0) / c + 0.5, (q[:, 1] - y0) / c + 0.5, q[:, 2]))       # top_map misst in der Mitte der Felder
    e = X.reshape(-1, 3, 3)
    u, v = e[:, 1] - e[:, 0], e[:, 2] - e[:, 0]
    up = np.nonzero(u[:, 0] * v[:, 1] - v[:, 0] * u[:, 1] > 1e-12)[0]
    H = bigmesh.top_map(X, 3 * up[:, None] + np.arange(3), nx, ny).T
    return np.where(np.isfinite(H), H, -1e9), x0, y0


def _under(H, front, base, x0, y0, c, low):
    """Koerper unter der Flaeche H, unten bei z = low: unter der Vorderseite (front) knapp darunter, sonst genau H (siehe Kopf der Datei)"""
    from scipy import ndimage as nd
    r = 2
    k = np.hypot(*np.mgrid[-r:r + 1, -r:r + 1])
    disc = k <= r + 0.01
    w = np.exp(-0.5 * (k / (0.5 * r)) ** 2) * disc
    G = nd.convolve(nd.minimum_filter(H, footprint=disc, mode='nearest'), w / w.sum(), mode='nearest') - 0.03
    if not front.all():
        rest = (~front).astype(float)                            # hinten und daneben: nur die Rasterstufen am Umriss glaetten
        soft = nd.gaussian_filter(H * rest, 0.9, mode='nearest') / np.maximum(nd.gaussian_filter(rest, 0.9, mode='nearest'), 1e-9)
        G = np.where(front, G, soft)
    if base > 0.05:                                              # bis zum Schnitt reicht der Sockel ganz an den Umriss: sonst bliebe dort eine Rille
        G = np.where(front, np.maximum(G, np.minimum(nd.gaussian_filter(np.minimum(H, base), 0.9, mode='nearest'), base - 0.03)), G)
    ny, nx = H.shape
    W, Hm = (nx - 1) * c, (ny - 1) * c
    return rc._front_solid(dict(H=np.maximum(G, low + 0.2), W=W, Hm=Hm), low, 1.0).translate((x0 + W / 2.0, y0, 0.0))


def _rear(H, c, base, thick):
    """Was hinter dem Schnitt liegt (H < base), nach vorn holen: Es soll zwischen thick und base Platz finden und trotzdem Fuelle haben. Einfach
    zusammenschieben macht einen Schweif platt wie Papier. Darum getrennt: Die grossen Tiefenunterschiede werden klein, die eigene Woelbung bleibt.
    Jedes Stueck (an Tiefenspruengen getrennt) rueckt fuer sich nach vorn; wo die Flaeche von vorn nach hinten durchlaeuft, bleibt sie ohne Absatz."""
    from scipy import ndimage as nd
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    B = (H > -1e8) & (H < base)
    front = H >= base
    if not B.any() or base - thick < 0.2:
        return np.where(B, thick, H)
    room = base - thick
    jump = max(0.8, 6.0 * c)
    idx = np.full(H.shape, -1, dtype=np.int64)
    idx[B] = np.arange(int(B.sum()))
    I, J = [], []
    for u, v in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        ok = B[u] & B[v] & (np.abs(H[u] - H[v]) < jump)
        I.append(idx[u][ok])
        J.append(idx[v][ok])
    I, J = np.concatenate(I), np.concatenate(J)
    n, lab1 = connected_components(coo_matrix((np.ones(len(I), np.int8), (I, J)), shape=(int(B.sum()),) * 2), directed=False)
    size = np.bincount(lab1)
    lab = np.full(H.shape, -1, dtype=np.int64)
    lab[B] = lab1
    near = np.zeros(H.shape, bool)                               # hier laeuft die Flaeche ohne Sprung in die Vorderseite
    for u, v in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        ok = np.abs(H[u] - H[v]) < jump
        near[u] |= ok & B[u] & front[v]
        near[v] |= ok & B[v] & front[u]
    ext = max(H.shape)
    s = 0.06 * ext
    out = np.where(front, H, -1.0)
    step = min(STEP_MM, 0.2 * room)
    big = [int(i) for i in np.nonzero(size * c * c > 3.0)[0]]
    top_of = {}
    for i, sl in enumerate(nd.find_objects(lab + 1)):
        if i not in set(big) if len(big) < 64 else size[i] * c * c <= 3.0:
            continue
        pad = int(2.5 * s)
        y0, y1 = max(0, sl[0].start - pad), min(H.shape[0], sl[0].stop + pad)
        x0, x1 = max(0, sl[1].start - pad), min(H.shape[1], sl[1].stop + pad)
        q = (slice(y0, y1), slice(x0, x1))
        m = lab[q] == i
        h = np.where(m, H[q], 0.0)
        low = rc._mean_in(h, m, s)
        lo, hi = np.percentile(low[m], [1.0, 99.0])
        k = min(1.0, 0.45 * room / max(hi - lo, 1e-6))
        t = near[q] & m
        if t.sum() * c > 2.0:                                    # haengt an der Vorderseite: dort genau anschliessen, zum Rand hin eigene Woelbung
            w = np.clip(nd.distance_transform_edt(~t) / (0.08 * ext), 0.0, 1.0)
            w = w * w * (3.0 - 2.0 * w)
            z = base + k * (low - base) + (k + (1.0 - k) * w) * (h - low)
            z = np.where(z > base, base + np.tanh(z - base), z)
            a = float(np.percentile(z[m], 0.5))
            if a < thick:
                z = np.where(z < base, base - (base - z) * room / (base - a), z)
            top_of[i] = None
        else:
            z = k * low + (h - low)
            a, b = np.percentile(z[m], [0.5, 99.8])
            f = min(1.0, (room - step) / max(b - a, 1e-6))
            z = base - step + (z - b) * f
            top_of[i] = base - step
        out[q] = np.where(m, np.maximum(z, thick), out[q])
    # Reihenfolge erhalten: Was vorn liegt, steht auch hier davor
    pairs = {}
    for u, v in ((np.s_[:, :-1], np.s_[:, 1:]), (np.s_[:-1], np.s_[1:])):
        ok = B[u] & B[v] & (lab[u] != lab[v])
        a, b, ha, hb, za, zb = lab[u][ok], lab[v][ok], H[u][ok], H[v][ok], out[u][ok], out[v][ok]
        sw = hb > ha
        f, g, zf, zg = np.where(sw, b, a), np.where(sw, a, b), np.where(sw, zb, za), np.where(sw, za, zb)
        for x, y in set(zip(f.tolist(), g.tolist())) if len(f) < 200000 else ():
            if x in top_of and top_of.get(y) is not None:
                e = (f == x) & (g == y)
                pairs.setdefault((x, y), []).append(zg[e] - zf[e])
    for (x, y), d in sorted(pairs.items(), key=lambda p: -float(H[lab == p[0][0]].max())):
        d = np.concatenate(d)
        over = float(np.percentile(d, 70.0)) + step
        if len(d) * c > 1.0 and over > 0.0:
            m = lab == y
            new = max(thick + 0.35 * room, top_of[y] - over)
            if new < top_of[y]:
                out[m] = thick + (out[m] - thick) * (new - thick) / max(top_of[y] - thick, 1e-6)
                top_of[y] = new
    small = B & (out < 0.0)                                      # Kruemel: so hoch wie das naechste groessere Stueck
    if small.any():
        src = B & ~small
        if src.any():
            i = nd.distance_transform_edt(~src, return_distances=False, return_indices=True)
            out[small] = np.minimum(out[i[0], i[1]], base - step)[small]
        else:
            out[small] = base - step
    return out


# ------------------------------------------------------------------ eine Figur
def _area(M, z):
    """Flaeche des Schnitts in der Hoehe z, ohne Loecher (hohle Figuren zaehlen voll)"""
    s = 0.0
    for p in M.slice(z).to_polygons():
        p = np.asarray(p, dtype=np.float64)
        s += max(0.0, 0.5 * float(np.sum(p[:, 0] * np.roll(p[:, 1], -1) - np.roll(p[:, 0], -1) * p[:, 1])))
    return s


def best_cut(M):
    """Wo ist die Figur am breitesten? -> z. Gibt es mehrere fast gleich breite Stellen, gilt die hinterste: Eine schon flache Figur bleibt ganz."""
    b = M.bounding_box()
    z = np.linspace(b[2], b[5], 50)
    a = np.array([_area(M, q) for q in (z[:-1] + z[1:]) / 2.0])
    i = int(np.nonzero(a >= 0.97 * a.max())[0][0])
    return float(b[2]) if i == 0 else float((z[i] + z[i + 1]) / 2.0)


def rotation(d):
    R = np.asarray(d['rot'] if d['side'] == 'view' else ROT[d['side']], dtype=np.float64).reshape(3, 3)
    a = math.radians(d['turn'])
    return np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]]) @ R


_LAGE = ('side', 'rot', 'turn', 'fit', 'size')
_FKEYS = _LAGE + ('auto', 'keep', 'back', 'thick', 'depth', 'fill')


def _hol(memo, k):
    """Gemerktes zum Schluessel k oder None. Was gebraucht wird, rueckt ans Ende (vorne steht das Aelteste)"""
    c = memo.pop(k, None) if memo is not None else None
    if c is None:
        return None
    memo[k] = c
    return c[0]


def _kuerzen(memo, figs):
    """Merker kurz halten (0.191.0: an einer Figur mit 1 Mio. Dreiecken wuchs er beim Ziehen auf mehrere GB): Fassungen, die es nicht mehr gibt
    (Figur verschoben), fallen weg, dann die aeltesten Einstellungen. figs = Schluessel der gezeigten Figuren; deren letzte Eintraege bleiben."""
    for k in [k for k in memo if k[0] not in figs]:
        del memo[k]
    summe = sum(n for _w, n in memo.values())
    for k in list(memo)[:-2 * len(figs)]:
        if summe <= MERK_TRIS:
            break
        summe -= memo.pop(k)[1]


def _lage(M, d, memo, key, tris):
    """Figur in Lage und Groesse der Einstellungen, unsichtbar fein vereinfacht -> dict(M, lang = laengste Seite in mm, zc = breiteste Stelle).
    Gemerkt: Die meisten Regler (Mindestdicke, Tiefe, Schnitt) aendern daran nichts."""
    k = (key, 'lage', json.dumps([d[q] for q in _LAGE]), tris)
    e = _hol(memo, k)
    if e is not None:
        return e
    R = rotation(d)
    M = M.transform(np.column_stack([R, np.zeros(3)]))
    b = M.bounding_box()
    long = max(b[3] - b[0], b[4] - b[1])
    s = d['size'] / max(long, 1e-9) if d['fit'] == 'size' else 1.0
    if long * s < 3.0:
        raise FlatError(T('Die Figur ist mit %s mm zu klein. Stelle „Alle gleich groß“ ein und wähle die Größe.') % _num(long * s, 1))
    if long * s > 600.0:
        raise FlatError(T('Die Figur ist mit %s mm zu groß. Stelle „Alle gleich groß“ ein und wähle die Größe.') % _num(long * s, 0))
    M = M.transform(np.column_stack([np.eye(3) * s, -s * np.array([(b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0, b[2]])]))
    for tol in (0.008, 0.015, 0.025, 0.04):                      # weit unter dem, was ein Drucker zeigt
        M = M.simplify(tol)
        if M.num_tri() < 1.6 * tris:
            break
    e = dict(M=M, lang=long * s, zc=None)
    if memo is not None:
        memo[k] = (e, M.num_tri())
    return e


def figure(M, d, memo=None, key=None, tris=MAX_TRIS):
    """Figur (Manifold in mm, wie im Entwurf) -> dict(X = Hochrelief mit flacher Rueckseite auf z = 0, X0 = dasselbe, das um SINK tiefer reicht, H, x0, y0, c,
    top = Hoehe, kept = Anteil der Tiefe in %, pieces = Zahl der Stuecke, flat = war schon flach)"""
    k = (key, json.dumps([d[q] for q in _FKEYS]), tris)
    out = _hol(memo, k)
    if out is not None:
        return out
    L = _lage(M, d, memo, key, tris)
    M, lang = L['M'], L['lang']
    zmax = float(M.bounding_box()[5])
    if d['auto'] and L['zc'] is None:
        L['zc'] = best_cut(M)
    zc = L['zc'] if d['auto'] else zmax * (1.0 - d['keep'] / 100.0)
    flat = zc < 0.02 * zmax                                      # hinten ist nichts wegzuschneiden
    if flat:
        zc = 0.0
    q = min(1.0, d['depth'] / 100.0 * lang / max(zmax - zc, 1e-6))          # tiefer als erlaubt: gleichmaessig stauchen
    back, thick = (0.0, 0.0) if flat else (d['back'] / 100.0 * lang if d['fill'] else 0.0, d['thick'])
    if zc * q < 0.5:                                             # dahinter liegt so gut wie nichts
        back = 0.0
    base = back + thick

    def squeeze(P, sz, t):
        return P.transform(np.array([[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, sz, t]], dtype=np.float64))
    over = min(0.3, 0.5 * base)                                  # die Vorderseite reicht etwas in den hinteren Teil hinein
    F = squeeze(M.trim_by_plane((0.0, 0.0, 1.0), zc - over / q) if zc > 0.0 else M, q, base - zc * q)
    if F.is_empty():
        raise FlatError(T('Von der Figur bleibt mit diesen Einstellungen nichts übrig.'))
    c = min(0.3, max(0.1, lang / 700.0))
    H, x0, y0 = heights(hw.arrays_of(squeeze(M, q, base - zc * q) if back > 0.0 else F), c)
    front = H >= (base if back > 0.0 else -1e8)
    H = _rear(H, c, base, thick) if back > 0.0 else H
    H = np.where(H < -1e8, -1.0, H)
    parts = [F]
    if d['fill']:
        parts.append(_under(H, front, base if back > 0.0 or thick > 0.0 else 0.0, x0, y0, c, -2.0))
    else:                                                        # echte Hinterschneidungen: nur die Schnittflaeche nach hinten verlaengern
        cs = F.slice(base - over + 0.01) if not flat else None
        if cs is not None and base > 0.0 and not cs.is_empty():
            parts.append(mf.Manifold.extrude(cs, base - over + 0.02 + 2.0).translate((0.0, 0.0, -2.0)))
    X0 = mf.Manifold.batch_boolean(parts, mf.OpType.Add) if len(parts) > 1 else parts[0]
    X0 = X0.trim_by_plane((0.0, 0.0, 1.0), -SINK)
    pcs = X0.decompose()
    if len(pcs) > 1:                                             # Kruemel und eingeschlossene Luft (dann ist das Volumen negativ) fallen weg
        big = [p for p in pcs if p.volume() > DUST]
        X0 = mf.Manifold.compose(big) if big else X0
        pcs = big
    X = rc._solid(X0.trim_by_plane((0.0, 0.0, 1.0), 0.0), DUST)
    if X.is_empty() or X.status() != mf.Error.NoError:
        raise FlatError(T('Von der Figur bleibt mit diesen Einstellungen nichts übrig.'))
    out = dict(X=X, X0=X0, H=H, x0=x0, y0=y0, c=c, top=float(X.bounding_box()[5]), kept=100.0 * (zmax - zc) / zmax, pieces=len(pcs), flat=flat,
               ring=_outline(H, x0, y0, c))
    if memo is not None:
        memo[k] = (out, X.num_tri() + X0.num_tri())
    return out


def _outline(H, x0, y0, c):
    """Umriss der Figur von oben als Flaeche (shapely), ohne Loecher"""
    import shapely
    from shapely.geometry import Polygon
    from skimage import measure
    P = []
    for r in measure.find_contours(np.pad(H > -0.5, 1).astype(float), 0.5):
        if len(r) > 6:
            p = Polygon(np.stack([(r[:, 1] - 1.0) * c + x0, (r[:, 0] - 1.0) * c + y0], -1)).buffer(0)
            if p.area > 0.05:
                P.append(Polygon(p.exterior) if p.geom_type == 'Polygon' else p)
    return shapely.unary_union(P).simplify(0.05)


# ------------------------------------------------------------------ Wanne
def arrange(boxes, gap):
    """Rechtecke (Breite, Hoehe) in Reihen legen, moeglichst quadratisch -> [Mitte (x, y)]"""
    n = len(boxes)
    best = None
    for cols in range(1, n + 1):
        rows = [list(range(i, min(n, i + cols))) for i in range(0, n, cols)]
        w = max(sum(boxes[i][0] for i in r) + gap * (len(r) - 1) for r in rows)
        h = sum(max(boxes[i][1] for i in r) for r in rows) + gap * (len(rows) - 1)
        cost = max(w, h) + 0.15 * min(w, h) + 0.02 * (len(rows) * cols - n) * max(w, h)
        if best is None or cost < best[0] - 1e-6:
            best = (cost, rows, h)
    _c, rows, h = best
    pos = [None] * n
    y = h / 2.0
    for r in rows:
        rh = max(boxes[i][1] for i in r)
        x = -(sum(boxes[i][0] for i in r) + gap * (len(r) - 1)) / 2.0
        for i in r:
            pos[i] = (x + boxes[i][0] / 2.0, y - rh / 2.0)
            x += boxes[i][0] + gap
        y -= rh + gap
    return pos


def _inner_ring(U, d, soft):
    """Umriss der Wanne innen: Abstand sil_wall zu allen Figuren, Buchten weich ausgerundet"""
    from shapely.geometry import Polygon, box
    if d['shape'] == 'rect':
        x0, y0, x1, y1 = U.bounds
        w = d['sil_wall']
        return rc._rounded(x0 - w, y0 - w, x1 + w, y1 + w, max(2.0, w), 16)
    G = U.buffer(d['sil_wall'], quad_segs=24)
    r = max(10.0, soft + 2.0)
    while True:
        Q = G.buffer(r, quad_segs=24).buffer(-r, quad_segs=24)
        if Q.geom_type == 'Polygon':
            break
        r *= 1.4
        if r > 400.0:
            Q = G.convex_hull
            break
    Q = Polygon(Q.exterior)
    Q = Q.buffer(-3.0, quad_segs=24).buffer(3.0, quad_segs=24) if Q.buffer(-3.0).geom_type == 'Polygon' else Q
    L = Polygon(Q.exterior).exterior
    n = int(max(120, min(2400, L.length / 0.5)))
    P = np.array([L.interpolate(t, normalized=True).coords[0] for t in np.arange(n) / n])
    P = np.asarray(Polygon(P).simplify(0.01).exterior.coords)[:-1]
    return P if Polygon(P).exterior.is_ccw else P[::-1]


def _square(a, g=0.0):
    """Steckzapfen von oben: Quadrat mit einer abgeschraegten Ecke; g = rundum groesser"""
    b = a + g
    k = PIN_CUT * a + g * (2.0 - math.sqrt(2.0))                 # auch die Schraege rueckt genau um g nach aussen
    return np.array([(-b, -b), (b, -b), (b, b - k), (b - k, b), (-b, b)])


def _pin_spot(F):
    """Beste Stelle fuer den Steckzapfen unter einer Figur -> (x, y, halbe Breite, Hoehe) oder None. Erst zaehlt die Breite, dann die Hoehe."""
    from scipy import ndimage as nd
    best = None
    for h in PIN_H:
        ok = F['H'] > h + PIN_AIR + PIN_ROOF
        t = nd.distance_transform_edt(np.pad(ok, 1))[1:-1, 1:-1] * F['c']
        a = min(PIN_A[1], 0.16 * F['c'] * max(F['H'].shape), (float(t.max()) - 1.2) / math.sqrt(2.0))
        if a >= PIN_A[0] and (best is None or a > 1.4 * best[2]):
            y, x = np.nonzero(t >= a * math.sqrt(2.0) + 1.2 - 1e-6)        # wo genug Platz ist: moeglichst nah an der Mitte
            m = np.argwhere(ok).mean(0)
            i = int(np.argmin((y - m[0]) ** 2 + (x - m[1]) ** 2))
            best = (F['x0'] + x[i] * F['c'], F['y0'] + y[i] * F['c'], a, h)
    return best


def _amounts(sil_mm3, cast_mm3, density):
    return rc._amount(sil_mm3 / 1000.0 * density), rc._amount(cast_mm3 / 1000.0)


def make(figs, d, memo=None, bed=None):
    """figs = [(Name, Manifold, Schluessel, Farbe oder None)] -> dict(parts [(Art, Manifold, Farbe, Name)], facts, notes, cast, sil, info). `sil` ist eine Funktion (erst auf Wunsch gerechnet)"""
    import shapely
    from shapely import affinity
    d = norm(d)
    if not figs:
        raise FlatError(T('Es ist keine Figur gewählt.'))
    n = len(figs) * d['count']
    each = [figure(M, d, memo, key, int(MAX_TRIS / n)) for _n, M, key, _c in figs]
    if memo is not None:
        _kuerzen(memo, {key for _n, _M, key, _c in figs})
    items = [(i, each[i]) for i in range(len(figs)) for _ in range(d['count'])]
    notes, facts = [], []
    bb = [e['X'].bounding_box() for e in each]
    pos = arrange([(bb[i][3] - bb[i][0], bb[i][4] - bb[i][1]) for i, _e in items], d['gap'])
    put = [(p[0] - (bb[i][0] + bb[i][3]) / 2.0, p[1] - (bb[i][1] + bb[i][4]) / 2.0) for (i, _e), p in zip(items, pos)]
    cast = [(e['X'].translate((x, y, 0.0)), figs[i][3] or COL_FIG) for (i, e), (x, y) in zip(items, put)]
    vol = [e['X'].volume() for e in each]
    total = sum(vol[i] for i, _e in items)
    for i, e in enumerate(each):
        nm = figs[i][0]
        facts.append((nm, T('%s × %s mm, %s mm hoch, %s ml') % (_num(bb[i][3] - bb[i][0], 1), _num(bb[i][4] - bb[i][1], 1), _num(e['top'], 1),
                                                                 _num(vol[i] / 1000.0, 1))))
        if e['pieces'] > 1:
            notes.append(T('„%s“ zerfällt in %d Stücke. Mehr „Dahinter Liegendes nach vorn holen“ oder ein anderer Schnitt verbindet sie.') % (nm, e['pieces']))
    if d['what'] == 'figs':
        parts = [('fig%d' % (k + 1), m, c, figs[items[k][0]][0]) for k, (m, c) in enumerate(cast)]
        _bed(parts, bed, notes)
        return dict(parts=parts, facts=facts, notes=notes, cast=cast, sil=None, kept=[e['kept'] for e in each], d=d)
    # --- die Wanne: Innenraum K, Aussenseite O, Figuren mit der flachen Seite auf dem Boden (z = 0)
    zt = max(e['top'] for e in each) + d['sil_top']              # so hoch steht das Silikon
    dr = math.tan(math.radians(WALL_DEG))
    mark = d['mark']
    st = rc.STEP if mark > 0.0 else 0.0
    U = shapely.unary_union([affinity.translate(e['ring'], x, y) for (_i, e), (x, y) in zip(items, put)])
    I = _inner_ring(U, d, zt * dr + d['wall'] + st + 2.0)
    N = rc._normals(I)
    top = I + N * zt * dr
    K = rc._loft(I, [(I, 0.0), (top, zt)])
    up = rc._loft(I, [(I, 0.0), (I + N * (zt + 1.0) * dr, zt + 1.0)])
    O = rc._grow(top, d['wall'] + st)
    zb, ze = -d['floor'], zt + mark
    B = rc._prism(O, zb, ze)
    if d['grip']:                                                # Griff an der Seite, wie bei der Vorlage
        L, w, h = GRIP
        j = int(np.argmin(O[:, 0]))
        xg, yg = float(O[j, 0]), float(O[j, 1])
        g = rc._rounded(xg - L, yg - w / 2.0, xg + d['wall'] + 6.0, yg + w / 2.0, 5.0)
        B = B + rc._prism(g, zb, min(zb + h, ze))
    B = B - up
    if mark > 0.0:
        B = B - rc._prism(rc._grow(top, st), zt, ze + 1.0)
    sil_v = K.volume() - total
    grams, ml = _amounts(sil_v, total, d['density'])
    inner = None
    if d['fill_text']:
        inner = rc._side_text(I, '%d ml' % ml, lambda y: (np.zeros(np.shape(y)), np.full(np.shape(y), zt)), dr, True)
        if inner is not None:
            B = B + inner
        label = rc._side_text(O, '%d g' % grams, lambda y: (np.full(np.shape(y), zb), np.full(np.shape(y), ze)))
        if label is not None:
            B = B + label
        else:
            notes.append(T('Für die Füllmenge ist an der Seite kein Platz.'))
    parts, no_pin = [], 0
    if d['join'] == 'one':
        B = B + mf.Manifold.compose([e['X0'].translate((x, y, 0.0)) for (_i, e), (x, y) in zip(items, put)]) if len(items) > 1 else \
            B + items[0][1]['X0'].translate((put[0][0], put[0][1], 0.0))
        parts.append(('tray', B, COL_TRAY, T('Gießwanne')))
    else:
        loose = []
        for k, ((i, e), (x, y)) in enumerate(zip(items, put)):
            s = _pin_spot(e)
            m = e['X']
            if s is None:
                no_pin += 1
            else:
                a, h = s[2], s[3]
                Q, tol = _square(a), d['tol']                    # oben eine Fase: setzt sich leicht auf
                B = B + rc._loft(Q, [(Q, -0.4), (Q, h - 0.5), (_square(a, -0.5), h)]).translate((x + s[0], y + s[1], 0.0))
                P = _square(a, tol)                              # unten eine kleine Fase gegen den breitgedrueckten ersten Druckrand
                m = m - rc._loft(P, [(_square(a, tol + 1.4), -1.0), (_square(a, tol + 0.4), 0.0), (P, 0.4), (P, h + PIN_AIR)]).translate((s[0], s[1], 0.0))
            loose.append((m, figs[i][3] or COL_FIG, figs[i][0], e))
        parts.append(('tray', B, COL_TRAY, T('Gießwanne')))
        bx = B.bounding_box()                                    # die Figuren liegen rechts daneben
        q = arrange([(m.bounding_box()[3] - m.bounding_box()[0], m.bounding_box()[4] - m.bounding_box()[1]) for m, _c, _n, _e in loose], 5.0)
        wd = min(p[0] - (m.bounding_box()[3] - m.bounding_box()[0]) / 2.0 for p, (m, _c, _n, _e) in zip(q, loose))
        for k, (p, (m, c, nm, _e)) in enumerate(zip(q, loose)):
            b = m.bounding_box()
            parts.append(('fig%d' % (k + 1), m.translate((bx[3] + 5.0 - wd + p[0] - (b[0] + b[3]) / 2.0, p[1] - (b[1] + b[4]) / 2.0, zb)), c, nm))
    if no_pin:
        notes.append(T('%d Figuren sind zu schmal für einen Steckzapfen, sie werden nur aufgeklebt.') % no_pin)
    for _k, m, _c, nm in parts:
        if m.is_empty() or m.status() != mf.Error.NoError:
            raise FlatError(T('Das Teil „%s“ ließ sich mit diesen Maßen nicht aufbauen.') % nm)
    parts = [(k, rc._solid(m).translate((0.0, 0.0, -zb)), c, nm) for k, m, c, nm in parts]
    b = parts[0][1].bounding_box()
    facts.insert(0, (T('Wanne'), T('%s × %s × %s mm') % tuple(_num(b[i + 3] - b[i], 1) for i in range(3))))
    facts.append((T('Silikon'), T('%s ml, etwa %s g') % (_num(sil_v / 1000.0, 0), _num(sil_v / 1000.0 * d['density'], 0))))
    facts.append((T('Gips oder Wachs'), T('%s ml für alle Figuren') % _num(total / 1000.0, 0 if total >= 10000.0 else 1)))
    if d['fill_text']:
        facts.append((T('Auf der Form steht'), T('%s (mit etwas Reserve)') % T('%d g außen, %d ml innen') % (grams, ml)))
    if min(d['sil_wall'], d['sil_top'], d['gap'] if n > 1 else 99.0) < rc.SILICONE_MIN:
        notes.append(T('Silikon unter %s mm ist lappig und reißt leicht.') % _num(rc.SILICONE_MIN, 0))
    _bed(parts[:1], bed, notes)

    def silicone():
        S = K - (mf.Manifold.compose([m for m, _c in cast]) if len(cast) > 1 else cast[0][0])
        return rc._solid(S - inner if inner is not None else S, DUST)
    return dict(parts=parts, facts=facts, notes=notes, cast=cast, sil=silicone, kept=[e['kept'] for e in each], d=d, sil_ml=sil_v / 1000.0,
                cast_ml=total / 1000.0, zt=zt)


def _bed(parts, bed, notes):
    """Hinweis, wenn etwas nicht auf die Druckplatte passt"""
    if not bed:
        return
    w, h = (bed if isinstance(bed, (tuple, list)) else (bed, bed))[:2]
    b = [m.bounding_box() for _k, m, _c, _n in parts]
    x, y = max(q[3] for q in b) - min(q[0] for q in b), max(q[4] for q in b) - min(q[1] for q in b)
    if not ((x <= w and y <= h) or (x <= h and y <= w)):
        notes.append(T('Mit %s × %s mm passt das nicht auf die Druckplatte (%s × %s mm). Kleinere Figuren oder weniger davon wählen.') % (
            _num(x, 0), _num(y, 0), _num(w, 0), _num(h, 0)))


# ------------------------------------------------------------------ fuer das Fenster: rechnet im Hilfsprozess (hc.rechner)
C_CAST, C_SIL = '#ece7dc', '#8fc3e0'
XRAY = 0.3
_HIER = dict(M={}, memo={}, letzte=None)                         # Netze der Figuren, Merker von make und die letzte Rechnung
_SCHLOSS = threading.Lock()


def figuren(figs, netze):
    """[(Name, Schluessel, Farbe, Dreiecke (mm) oder None, wenn ihr Netz schon da ist)] -> Figuren fuer make. netze = {Schluessel: Netz} bleibt
    gemerkt; was es nicht mehr gibt (verschobene Figur), faellt heraus: 0.2 GB bei 1 Mio. Dreiecken"""
    for key in set(netze) - {q[1] for q in figs}:
        del netze[key]
    for name, key, _c, A in figs:
        if key not in netze:
            try:
                netze[key] = hw.manifold_from_tris(A)
            except hw.HollowError:
                raise FlatError(T('„%s“ ist nicht geschlossen. Schließe oder repariere die Figur zuerst.') % name)
    return [(name, netze[key], key, col) for name, key, col, _A in figs]


def ansicht(r, mode):
    """Was die Vorschau in der Ansicht mode zeigt -> [(Netz, Farbe[, Deckkraft])]"""
    parts = [(m, c) for _k, m, c, _n in r['parts']]
    z = r['d']['floor'] if r['d']['what'] == 'mold' else 0.0
    up = [(m.translate((0.0, 0.0, z)), c) for m, c in r['cast']]
    if mode == 'back':                                           # umgedreht: Rueckseite mit der Tasche
        return [(m.rotate((0.0, 180.0, 0.0)), c) for m, c in (parts[1:] or up)]
    if r['sil'] is None or mode == 'print':
        return parts
    if mode == 'cast':
        return [(m, C_CAST) for m, _c in up]
    if mode == 'sil':
        return [(r['sil']().rotate((0.0, 180.0, 0.0)), C_SIL)]   # die offene Seite nach oben
    own = r['d']['join'] == 'pins'
    if mode == 'xray':
        return [(parts[0][0], parts[0][1], XRAY)] + (up if own else [])
    return [parts[0]] + (up if own else [])


def auftrag(was, figs, st, bed, sprache, mode='set'):
    """Eine Rechnung fuer das Fenster. figs wie bei figuren, st = Einstellungen, bed = Druckplatte. was: 'bild' (Vorschau, Ansicht mode) oder
    'teile' (Gussform machen) -> dict(fehlt=[Schluessel]): bitte noch einmal, mit den Dreiecken dieser Figuren; dict(fehler=Text); sonst d,
    facts, notes und bild = {(mode, None): Teile fuer preview3d.Preview} oder parts = [(Art, None, Farbe, Name)] mit arrays = [Dreiecke]"""
    with _SCHLOSS:
        if i18n.LANG != sprache:
            i18n.setze(sprache)
        H = _HIER
        fehlt = [q[1] for q in figs if q[3] is None and q[1] not in H['M']]
        if fehlt:
            return dict(fehlt=fehlt)
        try:
            frage = ([q[:3] for q in figs], st, bed, sprache)
            if H['letzte'] is None or H['letzte'][0] != frage:
                H['letzte'] = None
                H['letzte'] = frage, make(figuren(figs, H['M']), st, H['memo'], bed)
            r = H['letzte'][1]
            aus = dict(d=r['d'], facts=r['facts'], notes=r['notes'])
            if was == 'teile':
                from .mechgen import tri_array
                aus.update(parts=[(k, None, c, nm) for k, _m, c, nm in r['parts']], arrays=[tri_array(m) for _k, m, _c, _n in r['parts']])
            else:
                bild = p3.items_of(ansicht(r, mode), False)
                big = sum(len(q[1]) for q in bild) >= p3.BIG     # dann zeichnet die Grafikkarte: gleich in ihrer Genauigkeit
                aus['bild'] = {(mode, None): [(q[0].astype(np.float32) if big else q[0], q[1].astype(np.int32)) + q[2:] for q in bild]}
            return aus
        except (FlatError, hw.HollowError) as ex:
            return dict(fehler=str(ex))


def vergiss():
    """Speicher frei, falls das Programm selbst gerechnet hat (ohne Hilfsprozess)"""
    if _SCHLOSS.acquire(blocking=False):
        _HIER.update(M={}, memo={}, letzte=None)
        _SCHLOSS.release()


def suggest_side(M):
    """Schauseite vorschlagen: Was flach auf dem Bett liegt, wird von oben gezeigt, alles andere von vorn"""
    b = M.bounding_box()
    x, y, z = (b[i + 3] - b[i] for i in range(3))
    return 'top' if z < 0.45 * min(x, y) else 'front'


def key_of(*a):
    return hashlib.sha1(repr(a).encode()).hexdigest()
