# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Gussform (Negativform) um ein Objekt, seit 0.113.0 - Rechnung ohne Tk (Fenster: hc/moldmode.py).

Block = Huelle des Objekts + `margin` mm rundum. Er wird quer zur Achse `axis` (x, y oder z) an der Stelle `cut` (mm von der
Objektmitte) geteilt: Haelfte 1 liegt auf der Minus-Seite der Achse, Haelfte 2 auf der Plus-Seite.
 * Rand: die Stecker-Haelfte bekommt am Aussenrand der Trennflaeche einen Steg (rim_w breit, rim_h hoch), die andere eine Stufe
   (rim_w + Spiel breit, rim_h + 1 tief): die Haelften greifen ineinander und liegen flach aufeinander.
 * 4 Stecker (Ecken oder Seitenmitten) mit gerundeter Spitze, in der anderen Haelfte Loecher mit Spiel und kleiner Fase. Die
   Hoehe ergibt sich aus Durchmesser und Dicke der Gegen-Haelfte. Liegt ein Stecker ueber dem Objekt, rutscht er am Rand entlang
   auf die naechste freie Stelle (Grundriss des Objekts in der Tiefe der Loecher, mit Wand WALL).
 * Giessloecher: Zylinder senkrecht zu einer Aussenseite bis ins Objekt (Strahltest), aus der zusammengesetzten Form
   geschnitten - nach Rand und Steckern: sie passen an beiden Haelften, nichts verdeckt sie.
 * Ablage: beide Haelften mit der offenen Seite nach oben nebeneinander, rechts neben dem Objekt (gedreht, nicht gespiegelt).
 * 4 Teile (seit 0.132.0, Nutzer: "optional 4 teile auswaehlen"): jede Haelfte zusaetzlich quer zur Achse `axis2` an `cut2`
   geteilt; dort richten lose Passstifte (einzeln stehend gedruckt) die Teile aus - Loecher als Tropfen, Spitze zur
   Trennflaeche (beim Drucken oben, ohne Stuetzen). Die Stecker der ersten Trennflaeche halten Abstand zur zweiten.
 * Aussenwand (seit 0.132.0, Nutzer: "einen passenden aussenwuerfel ... als zusammenhaengende wand ... mit tolleranz regler",
   Wanddicke 1-20 mm): Rohr um den Block laengs der Achse, innen `wall_clr` je Seite Spiel, Einlauf-Fasen an beiden Enden,
   Loecher ueber den Giessloechern; der Block bekommt an seinen Kanten laengs der Achse eine Fase (die Innenecken der
   gedruckten Wand sind nie ganz scharf). Sie haelt die Teile zusammen und deckt die Fugen ab - statt Schraubzwingen.
Alles mit manifold3d (mm). Intern wird so gedreht, dass die Schnittachse z ist (hollow._PERM, echte Drehung)."""
import math

import numpy as np

from . import hollow as hw

mf = hw.mf

AXES = ('x', 'y', 'z')
SIDES = ('front', 'back', 'left', 'right', 'top', 'bottom')
SIDE_NAMES = hw.SIDE_NAMES
LAYOUTS = (('corners', 'Ecken'), ('sides', 'Seitenmitten'))
DEFAULTS = dict(axis='z', cut=0.0, margin=4.0, clr=0.2, rim=True, rim_w=2.0, rim_h=3.0, pins=True, pin_d=6.0,
                pin_layout='corners', pin_half=1, pin_inset=0.0, hole_d=4.0, density=1.1, holes=None,
                parts=2, axis2='auto', cut2=0.0, wall=False, wall_t=3.0, wall_clr=0.15)
LIMITS = dict(cut=(-2000.0, 2000.0), margin=(2.0, 50.0), clr=(0.0, 1.0), rim_w=(1.0, 8.0), rim_h=(1.0, 12.0),
              pin_d=(2.0, 16.0), pin_inset=(0.0, 300.0), hole_d=(1.0, 25.0), density=(0.5, 3.0), cut2=(-2000.0, 2000.0),
              wall_t=(1.0, 20.0), wall_clr=(0.0, 1.0))
WALL = 1.5            # so viel Material bleibt mindestens zwischen Stecker, Stecker-Loch und Objekt
RIM_EXTRA = 1.0       # die Stufe ist so viel tiefer, als der Steg hoch ist (die Haelften liegen flach aufeinander)
HOLE_EXTRA = 1.0      # das Stecker-Loch ist so viel tiefer, als der Stecker lang ist
CHAMFER = 0.5         # Fase am Eingang des Stecker-Lochs
SEG = 48
LAY_GAP = 10.0        # Abstand der Haelften in der Ablage
LAY_SIDE = 15.0       # Abstand der ersten Haelfte vom Objekt
COL1, COL2 = '#f08c2a', '#f5c542'                      # Haelfte 1 / 2
COL_WALL, COL_DOWEL = '#7d8fb3', '#2f9e8f'              # Aussenwand / Passstifte (seit 0.132.0)
WALL_CH = 1.0         # Aussenwand: Einlauf-Fase innen an beiden Enden
BLOCK_CH = 0.8        # mit Aussenwand: Fase an den Kanten des Blocks laengs der Achse (Innenecken der Wand sind gerundet)
WALL_HOLE = 0.5       # Loecher der Aussenwand ueber den Giessloechern: so viel groesser (Radius)
DOWEL_CH = 0.5        # Fase an beiden Enden der Passstifte
DUST = 0.05           # Stuecke unter so viel mm3 sind Rechen-Splitter (Schnitt genau an der Oberflaeche) - weg
PIN_OK, BAD, HOLE_OK, OBJ_COL = '#2f9e8f', '#e8554e', '#3b82f6', '#9aa0ab'
XRAY_ALPHA = 0.2


class MoldError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


def default_hole(d=None):
    return dict(side='front', u=0.0, v=0.0, d=float(d or DEFAULTS['hole_d']))


def norm(d):
    """Einstellungen pruefen und ergaenzen -> neues dict (holes=None -> ein Loch vorne, mitten auf der Trennflaeche)."""
    d = dict(d or {})
    out = {}
    for k, v in DEFAULTS.items():
        x = d.get(k, v)
        if k in LIMITS:
            try:
                x = float(x)
            except (TypeError, ValueError):
                x = float(v)
            lo, hi = LIMITS[k]
            x = min(hi, max(lo, x))
        out[k] = x
    out['axis'] = out['axis'] if out['axis'] in AXES else 'z'
    out['rim'] = bool(out['rim'])
    out['pins'] = bool(out['pins'])
    out['pin_layout'] = out['pin_layout'] if out['pin_layout'] in dict(LAYOUTS) else 'corners'
    out['pin_half'] = 2 if out['pin_half'] in (2, '2') else 1
    out['parts'] = 4 if out['parts'] in (4, '4', 4.0) else 2
    out['axis2'] = out['axis2'] if out['axis2'] in AXES and out['axis2'] != out['axis'] else 'auto'
    out['wall'] = bool(out['wall'])
    holes = d.get('holes')
    if holes is None:
        holes = [default_hole(out['hole_d'])]
    hl = []
    for h in list(holes)[:12]:
        try:
            hl.append(dict(side=h.get('side') if h.get('side') in SIDES else 'front', u=float(h.get('u', 0.0)),
                           v=float(h.get('v', 0.0)),
                           d=min(LIMITS['hole_d'][1], max(LIMITS['hole_d'][0], float(h.get('d', out['hole_d']))))))
        except (TypeError, ValueError, AttributeError):
            continue
    out['holes'] = hl
    return out


def axis2_of(d, lo, hi):
    """Achse der zweiten Trennflaeche (Index): gewaehlt oder automatisch die laengere der beiden anderen Seiten"""
    k = AXES.index(d['axis'])
    if d.get('axis2') in AXES and d['axis2'] != d['axis']:
        return AXES.index(d['axis2'])
    return max((a for a in range(3) if a != k), key=lambda a: (hi[a] - lo[a], -a))


def pin_inset_auto(d):
    """Abstand der Stecker-Mitten vom Aussenrand, wenn nichts eingestellt ist (gleich hinter dem Rand)."""
    d = norm(d)
    return ((d['rim_w'] + d['clr']) if d['rim'] else 0.0) + d['pin_d'] / 2.0 + d['clr'] + 1.2


def hole_axes(side):
    """Seite -> (Achse der Bohrung, Seite +1/-1, erste und zweite Lage-Achse)"""
    a, s = hw._AX[side]
    p, q = [x for x in range(3) if x != a]
    return a, s, p, q


# ------------------------------------------------------------------ Hilfen
def _tf(R, t=(0.0, 0.0, 0.0)):
    return np.hstack([np.asarray(R, dtype=np.float64), np.asarray(t, dtype=np.float64).reshape(3, 1)])


def _frame(z):
    """Drehung (Spalten x, y, z) mit z = Richtung z (ohne Spiegeln)."""
    z = np.asarray(z, dtype=np.float64)
    z = z / np.linalg.norm(z)
    a = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    x = np.cross(a, z)
    x /= np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def _revolve(pts):
    return mf.Manifold.revolve(mf.CrossSection([[(float(x), float(y)) for x, y in pts]]), SEG)


def pin_solid(r, h, f):
    """Stecker: Zylinder r, Hoehe h ueber der Trennflaeche (z = 0 ... h), Kante oben mit Radius f gerundet (0,05 mm darunter
    ueberlappend, damit er sauber mit der Haelfte verschmilzt)."""
    pts = [(0.0, -0.05), (r, -0.05), (r, h - f)]
    for i in range(1, 9):
        w = 0.5 * math.pi * i / 8.0
        pts.append((r - f + f * math.cos(w), h - f + f * math.sin(w)))
    pts.append((0.0, h))
    return _revolve(pts)


def pin_hole(rh, depth, ch=CHAMFER):
    """Stecker-Loch: Radius rh, Tiefe depth, Fase ch (45 Grad) am Eingang (z = 0)."""
    return _revolve([(0.0, -0.3), (rh + ch + 0.3, -0.3), (rh, ch), (rh, depth), (0.0, depth)])


def _drop(r, up):
    """Tropfen-Querschnitt: Kreis r, Spitze (45 Grad) in Richtung up (2D-Einheitsvektor) - liegende Loecher ohne Stuetzen"""
    tip = np.asarray(up, dtype=np.float64) * r * math.sqrt(2.0)
    w = np.linspace(0.0, 2.0 * math.pi, SEG, endpoint=False)
    pts = [(float(r * math.cos(a)), float(r * math.sin(a))) for a in w] + [(float(tip[0]), float(tip[1]))]
    return mf.CrossSection.hull_points(pts)


def dowel_hole(rh, depth, up, ch=CHAMFER):
    """Loch fuer einen Passstift laengs +z (z = 0 ... depth), Tropfen mit Spitze in Richtung up (x, y), Fase am Eingang"""
    body = mf.Manifold.extrude(_drop(rh, up), depth - ch).translate((0.0, 0.0, ch))
    mouth = mf.Manifold.batch_hull([mf.Manifold.extrude(_drop(rh + ch + 0.3, up), 0.01).translate((0.0, 0.0, -0.3)),
                                    mf.Manifold.extrude(_drop(rh, up), 0.01).translate((0.0, 0.0, ch))])
    return body + mouth


def dowel_solid(r, L, ch=DOWEL_CH):
    """loser Passstift: Zylinder r, Laenge L (z = 0 ... L), beide Enden mit Fase ch - steht beim Drucken"""
    return _revolve([(0.0, 0.0), (r - ch, 0.0), (r, ch), (r, L - ch), (r - ch, L), (0.0, L)])


def _rect(x0, y0, x1, y1):
    return mf.CrossSection.square((x1 - x0, y1 - y0)).translate((x0, y0))


def _rrect(x0, y0, x1, y1, r):
    """Rechteck mit gerundeten Ecken (Radius r)"""
    if r <= 0.01:
        return _rect(x0, y0, x1, y1)
    return _rect(x0 + r, y0 + r, x1 - r, y1 - r).offset(r, mf.JoinType.Round, 2.0, SEG)


def _chrect(x0, y0, x1, y1, ch):
    """Rechteck mit 45-Grad-Fasen ch an den Ecken"""
    return mf.CrossSection([[(x0 + ch, y0), (x1 - ch, y0), (x1, y0 + ch), (x1, y1 - ch), (x1 - ch, y1), (x0 + ch, y1),
                             (x0, y1 - ch), (x0, y0 + ch)]])


def _pieces(m):
    """Splitter ohne Volumen (Schnitte genau an der Oberflaeche des Objekts) weglassen -> (Netz, Zahl der echten Stuecke)"""
    q = m.decompose()
    if len(q) < 2:
        return m, len(q)
    keep = [p for p in q if p.volume() > DUST]
    if not keep:
        return m, len(q)
    return (mf.Manifold.batch_boolean(keep, mf.OpType.Add) if len(keep) > 1 else keep[0]), len(keep)


def _ring(x0, y0, x1, y1, w, grow=0.0):
    """Rahmen am Aussenrand des Rechtecks: w breit (nach innen), aussen um grow vergroessert."""
    outer = mf.CrossSection.square((x1 - x0 + 2 * grow, y1 - y0 + 2 * grow)).translate((x0 - grow, y0 - grow))
    inner = mf.CrossSection.square((x1 - x0 - 2 * w, y1 - y0 - 2 * w)).translate((x0 + w, y0 + w))
    return outer - inner


def _inside(pts, polys):
    """Liegen die Punkte (n, 2) in der Flaeche aus den Umrissen (gerade-ungerade-Regel)? -> bool (n,)"""
    pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    res = np.zeros(len(pts), dtype=bool)
    px, py = pts[:, 0:1], pts[:, 1:2]
    for poly in polys:
        if len(poly) < 3:
            continue
        a = np.asarray(poly, dtype=np.float64)
        b = np.roll(a, -1, axis=0)
        ay, by, ax, bx = a[None, :, 1], b[None, :, 1], a[None, :, 0], b[None, :, 0]
        cond = (ay > py) != (by > py)
        xint = ax + (py - ay) * (bx - ax) / np.where(by != ay, by - ay, 1.0)
        res ^= (np.logical_and(cond, px < xint).sum(1) % 2) == 1
    return res


def _seg_dist(a0, a1, b0, b1, n=24):
    """kleinster Abstand zweier Strecken (genaehert ueber Stichpunkte)"""
    t = np.linspace(0.0, 1.0, n)[:, None]
    A = a0 + t * (a1 - a0)
    B = b0 + t * (b1 - b0)
    return float(np.min(np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2)))


# ------------------------------------------------------------------ Plan (schnell: fuer Vorschau und Pruefung)
def plan(M, d, cache=None):
    """Lage von Block, Trennflaeche, Rand, Steckern und Giessloechern. -> dict (siehe Code) oder MoldError.
    cache: dict des Fensters fuer dasselbe Objekt - gedrehtes Netz und Grundrisse werden wiederverwendet (grosse Netze:
    der Grundriss eines Groot mit 1 Mio. Dreiecken kostet 1 s)."""
    cache = {} if cache is None else cache
    d = norm(d)
    if mf is None:
        raise MoldError('manifold3d fehlt')
    if M is None or M.is_empty():
        raise MoldError('Das Objekt ist leer.')
    k = AXES.index(d['axis'])
    R = np.array(hw._PERM[k], dtype=np.float64)          # Welt -> gedreht: Schnittachse wird z
    bb = np.array(M.bounding_box(), dtype=np.float64)
    lo_o, hi_o = bb[:3], bb[3:]
    ctr = (lo_o + hi_o) / 2.0
    lo, hi = lo_o - d['margin'], hi_o + d['margin']
    c = float(ctr[k] + d['cut'])
    t1, t2 = c - lo[k], hi[k] - c
    if min(t1, t2) < 3.0:
        raise MoldError('Der Schnitt liegt zu nah an der Außenseite des Blocks - Lage näher zur Mitte schieben.')
    warn, notes = [], []
    if not (lo_o[k] < c < hi_o[k]):
        warn.append(('Der Schnitt trifft das Objekt nicht - es liegt ganz in einer Hälfte.', ()))
    k2 = c2 = j2 = None
    if d['parts'] == 4:                                  # 4 Teile: zweite Trennflaeche quer zu axis2 (auto: die laengere Seite)
        k2 = axis2_of(d, lo, hi)
        c2 = float(ctr[k2] + d['cut2'])
        if min(c2 - lo[k2], hi[k2] - c2) < 3.0:
            raise MoldError('Die zweite Trennfläche liegt zu nah an der Außenseite des Blocks - Lage näher zur Mitte schieben.')
        if not (lo_o[k2] < c2 < hi_o[k2]):
            warn.append(('Die zweite Trennfläche trifft das Objekt nicht.', ()))
        j2 = int(np.argmax(R[:, k2]))                    # im gedrehten Rahmen: x (0) oder y (1)
    Mz = cache.get(('Mz', k))
    if Mz is None:
        Mz = cache[('Mz', k)] = M.transform(_tf(R))
    lo_r, hi_r = R @ lo, R @ hi
    x0, y0, x1, y1 = lo_r[0], lo_r[1], hi_r[0], hi_r[1]
    ph = d['pin_half']
    sh = 1.0 if ph == 1 else -1.0                        # von der Trennflaeche in die Loch-Haelfte (Haelfte 2 liegt auf +z)
    t_hole = t2 if ph == 1 else t1
    rim_h = d['rim_h']
    if d['rim'] and rim_h + RIM_EXTRA > t_hole - 1.0:
        rim_h = max(0.5, t_hole - 1.0 - RIM_EXTRA)
        notes.append(('Randhöhe auf %s mm verringert (die Hälfte ist zu dünn).', (hw._de(rim_h),)))
    if d['rim'] and d['margin'] < d['rim_w'] + d['clr'] + 1.0:
        warn.append(('Der Rand liegt sehr nah am Objekt (weniger als 1 mm Wand) - Abstand zum Objekt vergrößern.', ()))
    r_pin = d['pin_d'] / 2.0
    rh = r_pin + d['clr']
    h = min(1.5 * d['pin_d'], t_hole - HOLE_EXTRA - 1.5)
    pins_on = d['pins']
    if pins_on and h < 2.0:
        pins_on = False
        warn.append(('Für Stecker ist die Hälfte zu dünn - die Form hat keine Stecker.', ()))
    f = min(0.3 * d['pin_d'], h / 2.0) if pins_on else 0.0
    rim_zone = (d['rim_w'] + d['clr']) if d['rim'] else 0.0
    e_min = rim_zone + rh + 0.6
    e = max(d['pin_inset'], e_min) if d['pin_inset'] > 0 else rim_zone + rh + 1.2
    pins = []
    if pins_on and 2 * e + 2 * rh + 1.0 > min(x1 - x0, y1 - y0):
        pins_on = False
        warn.append(('Die Stecker sind zu groß für die Trennfläche - kleinere Stecker wählen.', ()))
    if pins_on:
        z_a, z_b = sorted((c - sh * WALL, c + sh * (h + HOLE_EXTRA + WALL)))
        fk = ('F', k, round(z_a, 3), round(z_b, 3))
        F = cache.get(fk)
        if F is None:
            slab = Mz.trim_by_plane((0.0, 0.0, 1.0), z_a).trim_by_plane((0.0, 0.0, -1.0), -z_b)
            F = slab.project() if not slab.is_empty() else False
            if sum(1 for x in cache if x[0] == 'F') > 16:
                for x in [x for x in cache if x[0] == 'F']:
                    del cache[x]
            cache[fk] = F
        polys = []
        if F is not False:
            if F.area() > 0:
                K = F.offset(rh + WALL, mf.JoinType.Round, 2.0, 48).simplify(0.02)
                polys = [np.asarray(p, dtype=np.float64) for p in K.to_polygons()]
        xm, ym = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        T = np.array([(x0 + e, y0 + e), (x1 - e, y0 + e), (x1 - e, y1 - e), (x0 + e, y1 - e)] if d['pin_layout'] == 'corners'
                     else [(xm, y0 + e), (x1 - e, ym), (xm, y1 - e), (x0 + e, ym)])
        if j2 is not None:                               # 4 Teile: kein Stecker auf der zweiten Trennflaeche (abwechselnd daneben)
            for n_ in range(4):
                if abs(T[n_, j2] - c2) < rh + 1.5:
                    T[n_, j2] = c2 + (1.0 if n_ % 2 else -1.0) * (rh + 2.0)
        # Kandidaten: Raster in einem Band am Aussenrand (nicht naeher als e_min); jeder Stecker sucht nur in seinem Bereich
        # (am naechsten an seinem Ziel), damit keiner dem anderen die Ecke wegnimmt
        band = max(12.0, 3.0 * rh) + max(0.0, e - e_min)
        gx = np.arange(x0 + e_min, x1 - e_min + 1e-9, 0.5)
        gy = np.arange(y0 + e_min, y1 - e_min + 1e-9, 0.5)
        GX, GY = np.meshgrid(gx, gy)
        C = np.column_stack([GX.ravel(), GY.ravel()])
        edge = np.minimum(np.minimum(C[:, 0] - x0, x1 - C[:, 0]), np.minimum(C[:, 1] - y0, y1 - C[:, 1]))
        C = np.concatenate([T, C[edge <= e_min + band]])
        free = np.ones(len(C), dtype=bool)
        if polys:
            for i0 in range(0, len(C), 4000):
                free[i0:i0 + 4000] = ~_inside(C[i0:i0 + 4000], polys)
        if j2 is not None:
            free &= np.abs(C[:, j2] - c2) >= rh + 1.5
        owner = np.argmin(np.linalg.norm(C[:, None, :] - T[None, :, :], axis=2), axis=1)
        best = []
        for n in range(4):
            dist = np.linalg.norm(C - T[n], axis=1)
            idx = np.nonzero(free & (owner == n))[0]
            best.append(idx[np.argsort(dist[idx], kind='stable')] if len(idx) else idx)
        spot = {}
        for n in sorted(range(4), key=lambda n_: (np.linalg.norm(C[best[n][0]] - T[n]) if len(best[n]) else 1e9)):
            for idx in best[n]:
                if all(math.hypot(C[idx][0] - C[j][0], C[idx][1] - C[j][1]) >= 2 * rh + 2.0 for j in spot.values()):
                    spot[n] = idx
                    break
        for n in range(4):
            ok = n in spot
            uv = C[spot[n]] if ok else T[n]
            pins.append(dict(n=n + 1, uv=(float(uv[0]), float(uv[1])), ok=ok, moved=bool(ok and np.linalg.norm(uv - T[n]) > 0.3)))
            if not ok:
                warn.append(('Stecker %d findet keinen Platz neben dem Objekt - Abstand zum Objekt vergrößern oder kleinere Stecker.',
                             (n + 1,)))
        for p in pins:
            p['base'] = R.T @ np.array([p['uv'][0], p['uv'][1], c])
            p['tip'] = R.T @ np.array([p['uv'][0], p['uv'][1], c + sh * h])
    # Giessloecher
    holes = []
    for n, hd in enumerate(d['holes']):
        a, s, pa, qa = hole_axes(hd['side'])
        org = ctr.copy()
        org[k] = c
        P0 = org.copy()
        P0[pa] += hd['u']
        P0[qa] += hd['v']
        face = hi[a] if s > 0 else lo[a]
        P0[a] = face
        r = hd['d'] / 2.0
        ent = dict(n=n + 1, axis=a, sign=s, face=P0, r=r, ok=False, depth=0.0, edge=False)
        holes.append(ent)
        if not (lo[pa] + r <= P0[pa] <= hi[pa] - r and lo[qa] + r <= P0[qa] <= hi[qa] - r):
            warn.append(('Gießloch %d liegt nicht ganz auf der Außenseite - Lage ändern.', (n + 1,)))
            continue
        out = P0.copy()
        out[a] = face + s * 2.0
        far = P0.copy()
        far[a] = (lo[a] if s > 0 else hi[a]) - s * 2.0
        Lr = abs(far[a] - out[a])
        firsts, exit_c, miss_rim = [], None, False
        for j in range(9):
            off = np.zeros(3)
            if j:
                w = 2.0 * math.pi * (j - 1) / 8.0
                off[pa], off[qa] = 0.8 * r * math.cos(w), 0.8 * r * math.sin(w)
            hits = M.ray_cast(tuple(float(x) for x in out + off), tuple(float(x) for x in far + off))
            if not hits:
                if j == 0:
                    break
                miss_rim = True
                continue
            firsts.append(hits[0].distance * Lr - 2.0)
            if j == 0 and len(hits) > 1:
                exit_c = hits[1].distance * Lr - 2.0
        if not firsts:
            warn.append(('Gießloch %d trifft das Objekt nicht - Lage ändern (X-Ray zeigt es rot).', (n + 1,)))
            continue
        depth = max(firsts) + 0.8
        if exit_c is not None:
            depth = min(depth, max(firsts[0] + 0.3, exit_c - 0.3))
        ent.update(ok=True, depth=float(depth), edge=miss_rim)
        if miss_rim:
            notes.append(('Gießloch %d liegt am Rand des Objekts und ist nur teilweise offen.', (n + 1,)))
    for hl in holes:
        if not hl['ok']:
            continue
        a0 = hl['face']
        a1 = hl['face'] - hl['sign'] * hl['depth'] * np.eye(3)[hl['axis']]
        for p in pins:
            if _seg_dist(a0, a1, p['base'], p['tip']) < hl['r'] + rh + 0.3:
                warn.append(('Gießloch %d schneidet Stecker %d - eines von beiden verschieben.', (hl['n'], p['n'])))
    dowels, hd = [], 0.0
    if k2 is not None and pins_on:                       # lose Passstifte an der zweiten Trennflaeche
        hd = min(1.5 * d['pin_d'], min(c2 - lo[k2], hi[k2] - c2) - HOLE_EXTRA - 1.5)
        if hd < 2.0:
            hd = 0.0
            warn.append(('Für Passstifte liegt die zweite Trennfläche zu nah am Rand - die Teile dort ohne Passstifte.', ()))
        else:
            dowels = _dowel_spots(M, cache, d, k, c, k2, c2, lo, hi, rh, hd, rim_h, h, sh, pins, holes)
            for dw in dowels:
                if not dw['ok']:
                    warn.append(('Passstift %d findet keinen Platz neben dem Objekt - Abstand zum Objekt vergrößern oder kleinere '
                                 'Stecker.', (dw['n'],)))
    elif k2 is not None:
        notes.append(('Ohne Stecker hat die zweite Trennfläche keine Passstifte.', ()))
    return dict(d=d, k=k, R=R, M=M, Mz=Mz, bb=bb, ctr=ctr, lo=lo, hi=hi, lo_r=lo_r, hi_r=hi_r, c=c, t=(t1, t2), sh=sh,
                ph=ph, rim_h=rim_h, r_pin=r_pin, rh=rh, h=h, f=f, e=e, pins=pins, pins_on=pins_on, holes=holes,
                warn=warn, notes=notes, k2=k2, c2=c2, j2=j2, dowels=dowels, hd=hd)


def _dowel_spots(M, cache, d, k, c, k2, c2, lo, hi, rh, hd, rim_h, h, sh, pins, holes):
    """4 Teile: Plaetze der losen Passstifte an der zweiten Trennflaeche - je Haelfte zwei, moeglichst an den aeusseren Ecken der
    Schnittflaeche (dort ist meist kein Objekt). Abstand WALL zum Objekt (Grundriss in der Tiefe der Loecher), zur Aussenseite,
    zur ersten Trennflaeche (dort Rand/Stufe) und zu Steckern und Giessloechern. Die Loecher sind Tropfen mit der Spitze zur
    ersten Trennflaeche: beim Drucken (offene Seite oben) zeigt sie nach oben. -> [dict(n, half, uv=(a, b), ok, base, up)]"""
    kc = 3 - k - k2                                      # dritte Achse (quer auf beiden Trennflaechen)
    R2 = np.array(hw._PERM[k2], dtype=np.float64)        # Welt -> gedreht: k2 wird z
    M2 = cache.get(('Mz', k2))
    if M2 is None:
        M2 = cache[('Mz', k2)] = M.transform(_tf(R2))
    D = hd + HOLE_EXTRA + WALL
    fk = ('F2', k2, round(c2 - D, 3), round(c2 + D, 3))
    F = cache.get(fk)
    if F is None:
        slab = M2.trim_by_plane((0.0, 0.0, 1.0), c2 - D).trim_by_plane((0.0, 0.0, -1.0), -(c2 + D))
        F = slab.project() if not slab.is_empty() else False
        if sum(1 for x in cache if x[0] == 'F2') > 16:
            for x in [x for x in cache if x[0] == 'F2']:
                del cache[x]
        cache[fk] = F
    polys = []
    if F is not False and F.area() > 0:
        K = F.offset(rh + WALL, mf.JoinType.Round, 2.0, 48).simplify(0.02)
        polys = [np.asarray(p, dtype=np.float64) for p in K.to_polygons()]
    ia, ic = int(np.argmax(R2[:, k])), int(np.argmax(R2[:, kc]))
    e_out = rh + WALL
    e_in = rh * math.sqrt(2.0) + WALL + ((rim_h + RIM_EXTRA + 0.3) if d['rim'] else 0.0)
    n2, nk = np.eye(3)[k2], np.eye(3)[k]
    L = hd + HOLE_EXTRA
    segs = [(p['base'], p['base'] + (np.asarray(p['tip']) - p['base']) * (h + HOLE_EXTRA) / max(h, 1e-6), 2.0 * rh + 1.5)
            for p in pins if p['ok']]
    segs += [(hl['face'], hl['face'] - hl['sign'] * hl['depth'] * np.eye(3)[hl['axis']], hl['r'] + rh + 1.0)
             for hl in holes if hl['ok']]
    out, taken = [], []
    for half in (1, 2):
        a_lo, a_hi = (lo[k] + e_out, c - e_in) if half == 1 else (c + e_in, hi[k] - e_out)
        a_t = a_lo if half == 1 else a_hi
        b_lo, b_hi = lo[kc] + e_out, hi[kc] - e_out
        T = np.array([(a_t, b_lo), (a_t, b_hi)])
        spot = {}
        if a_lo <= a_hi and b_lo <= b_hi:
            GA, GB = np.meshgrid(np.arange(a_lo, a_hi + 1e-9, 0.5), np.arange(b_lo, b_hi + 1e-9, 0.5))
            C = np.concatenate([T, np.column_stack([GA.ravel(), GB.ravel()])])
            Q = np.zeros((len(C), 2))
            Q[:, ia], Q[:, ic] = C[:, 0], C[:, 1]
            free = np.ones(len(C), dtype=bool)
            if polys:
                for i0 in range(0, len(C), 4000):
                    free[i0:i0 + 4000] = ~_inside(Q[i0:i0 + 4000], polys)
            owner = np.argmin(np.linalg.norm(C[:, None, :] - T[None, :, :], axis=2), axis=1)
            for n in range(2):
                dist = np.linalg.norm(C - T[n], axis=1)
                idx = np.nonzero(free & (owner == n))[0]
                for i in idx[np.argsort(dist[idx], kind='stable')][:600]:
                    base = c2 * n2 + C[i, 0] * nk + C[i, 1] * np.eye(3)[kc]
                    if any(math.hypot(C[i, 0] - q[0], C[i, 1] - q[1]) < 2.0 * rh + 2.0 for q in taken):
                        continue
                    if any(_seg_dist(base - n2 * L, base + n2 * L, s0, s1) < lim for s0, s1, lim in segs):
                        continue
                    spot[n] = (C[i], base)
                    taken.append(C[i])
                    break
        up = nk * (1.0 if half == 1 else -1.0)           # Spitze der Tropfen-Loecher: zur ersten Trennflaeche
        for n in range(2):
            ok = n in spot
            uv = spot[n][0] if ok else T[n]
            base = spot[n][1] if ok else c2 * n2 + T[n][0] * nk + T[n][1] * np.eye(3)[kc]
            out.append(dict(n=len(out) + 1, half=half, uv=(float(uv[0]), float(uv[1])), ok=ok, base=np.asarray(base, float),
                            up=up))
    return out


# ------------------------------------------------------------------ Teile im gedrehten Rahmen (Schnittachse = z)
def _rim_parts(P):
    """(Steg an der Stecker-Haelfte, Stufe der anderen) im gedrehten Rahmen - oder (None, None)"""
    d, c, sh = P['d'], P['c'], P['sh']
    if not d['rim']:
        return None, None
    x0, y0, x1, y1 = P['lo_r'][0], P['lo_r'][1], P['hi_r'][0], P['hi_r'][1]
    rim_h = P['rim_h']
    za, zb = sorted((c - sh * 0.05, c + sh * rim_h))
    rim = hw._extr(_ring(x0, y0, x1, y1, d['rim_w']), za, zb)
    da, db = sorted((c - sh * 0.3, c + sh * (rim_h + RIM_EXTRA)))
    step = hw._extr(_ring(x0, y0, x1, y1, d['rim_w'] + d['clr'], grow=1.0), da, db)
    return rim, step


def _pin_parts(P, every=False):
    """([Stecker], [Stecker-Loecher]) im gedrehten Rahmen - nur die mit Platz (every=True: alle, fuer das X-Ray)"""
    if not P['pins_on']:
        return [], []
    c, sh = P['c'], P['sh']
    flip = (180.0, 0.0, 0.0) if sh < 0 else (0.0, 0.0, 0.0)
    pin0 = pin_solid(P['r_pin'], P['h'], P['f']).rotate(flip)
    hole0 = pin_hole(P['rh'], P['h'] + HOLE_EXTRA).rotate(flip)
    use = [p for p in P['pins'] if every or p['ok']]
    pins = [pin0.translate((p['uv'][0], p['uv'][1], c)) for p in use]
    holes = [hole0.translate((p['uv'][0], p['uv'][1], c)) for p in use]
    return pins, holes


def _back(P, X):
    return X.transform(_tf(P['R'].T))


def hole_solid(P, hl, extra=2.0):
    """Giessloch als Zylinder in Welt-Koordinaten: von extra mm vor der Aussenseite bis zu seiner Tiefe."""
    inward = -hl['sign'] * np.eye(3)[hl['axis']]
    start = hl['face'] - inward * extra
    cyl = mf.Manifold.cylinder(hl['depth'] + extra, hl['r'], hl['r'], SEG)
    return cyl.transform(_tf(_frame(inward), start))


def wall_solid(P):
    """Aussenwand (Welt): Rohr um den Block laengs der Achse, innen wall_clr je Seite Spiel, aussen wall_t dick (Ecken gerundet),
    Einlauf-Fasen innen an beiden Enden, Loecher ueber den Giessloechern der Seiten, die sie bedeckt."""
    d = P['d']
    s_, t = d['wall_clr'], d['wall_t']
    x0, y0, z0 = P['lo_r']
    x1, y1, z1 = P['hi_r']
    W = hw._extr(_rrect(x0 - s_ - t, y0 - s_ - t, x1 + s_ + t, y1 + s_ + t, min(2.0, 0.5 * t)) -
                 _rect(x0 - s_, y0 - s_, x1 + s_, y1 + s_), z0, z1)
    ch = min(WALL_CH, 0.5 * t, 0.25 * (z1 - z0))
    for ze, sg in ((z0, 1.0), (z1, -1.0)):                    # Fase 45 Grad: aussen (ch + 0,3) groesser, innen auf Mass
        g = ch + 0.3
        za, zb = ze - sg * 0.3, ze + sg * ch
        W = W - mf.Manifold.batch_hull([hw._extr(_rect(x0 - s_ - g, y0 - s_ - g, x1 + s_ + g, y1 + s_ + g), za - 0.005, za + 0.005),
                                        hw._extr(_rect(x0 - s_, y0 - s_, x1 + s_, y1 + s_), zb - 0.005, zb + 0.005)])
    W = _back(P, W)
    cuts = []
    for hl in P['holes']:
        if not hl['ok'] or hl['axis'] == P['k']:              # Loecher an den offenen Enden: frei
            continue
        inward = -hl['sign'] * np.eye(3)[hl['axis']]
        start = hl['face'] - inward * (s_ + t + 2.0)
        rr = hl['r'] + WALL_HOLE
        cuts.append(mf.Manifold.cylinder(s_ + t + 3.0, rr, rr, SEG).transform(_tf(_frame(inward), start)))
    if cuts:
        W = W - (mf.Manifold.batch_boolean(cuts, mf.OpType.Add) if len(cuts) > 1 else cuts[0])
    return W


def dowel_world(P, dw):
    """Passstift an seinem Platz (Welt), quer durch die zweite Trennflaeche"""
    n2 = np.eye(3)[P['k2']]
    L = 2.0 * P['hd'] if P['hd'] > 0 else 2.0 * P['h']
    return dowel_solid(P['r_pin'], L).transform(_tf(_frame(n2), np.asarray(dw['base']) - n2 * L / 2.0))


def _dowel_holes(P):
    """Tropfen-Loecher der Passstifte (Welt), je Stift beidseits der zweiten Trennflaeche hd + HOLE_EXTRA tief"""
    out = []
    n2 = np.eye(3)[P['k2']]
    for dw in P['dowels']:
        if not dw['ok']:
            continue
        Y = np.asarray(dw['up'], dtype=np.float64)
        for sg in (1.0, -1.0):
            Z = sg * n2
            out.append(dowel_hole(P['rh'], P['hd'] + HOLE_EXTRA, (0.0, 1.0)).transform(
                _tf(np.column_stack([np.cross(Y, Z), Y, Z]), dw['base'])))
    return out


def block(P):
    lo, hi = P['lo'], P['hi']
    return mf.Manifold.cube(tuple(float(x) for x in hi - lo)).translate(tuple(float(x) for x in lo))


def fill_volume(P):
    """Fuellmenge der geschlossenen Form in mm3 (1000 mm3 = 1 ml): der Hohlraum des Objekts und die Giesskanaele von der
    Aussenseite bis zum Objekt (Teil der Bohrung, der im Block und nicht im Objekt liegt; sich kreuzende Kanaele einmal).
    Spalte an Stecker und Rand zaehlen nicht (dort laeuft nichts hin). -> (Objekt, Kanaele, zusammen)"""
    M = P['M']
    vo = float(M.volume())
    hs = [hole_solid(P, hl) for hl in P['holes'] if hl['ok']]
    ch = 0.0
    if hs:
        H = mf.Manifold.batch_boolean(hs, mf.OpType.Add) if len(hs) > 1 else hs[0]
        ch = max(0.0, float(((H ^ block(P)) - M).volume()))
    return vo, ch, vo + ch


def xray(P, obj_color=OBJ_COL):
    """Vorschau "X-Ray": die zusammengesetzte Form durchsichtig (Haelfte 1 / 2), darin das Objekt, Rand, Stecker (gruen = passt,
    rot = kein Platz) und Giessloecher (blau, rot = trifft das Objekt nicht). -> [(Netz, Farbe[, Deckkraft])]"""
    lo, hi, c, k = P['lo'].copy(), P['hi'].copy(), P['c'], P['k']
    hi1, lo2 = hi.copy(), lo.copy()
    hi1[k], lo2[k] = c, c
    b1 = mf.Manifold.cube(tuple(float(x) for x in hi1 - lo)).translate(tuple(float(x) for x in lo))
    b2 = mf.Manifold.cube(tuple(float(x) for x in hi - lo2)).translate(tuple(float(x) for x in lo2))
    out = [(P['M'], obj_color)]
    rim, _step = _rim_parts(P)
    pin_col = COL1 if P['ph'] == 1 else COL2
    if rim is not None:
        out.append((_back(P, rim), pin_col, 0.55))
    pins, _ph = _pin_parts(P, every=True)
    for p, m in zip(P['pins'], pins):
        out.append((_back(P, m), PIN_OK if p['ok'] else BAD))
    for hl in P['holes']:
        if hl['ok']:
            out.append((hole_solid(P, hl, 0.0), HOLE_OK))
        else:
            stub = dict(hl, depth=max(4.0, 2.0 * hl['r']))
            out.append((hole_solid(P, stub, 0.0), BAD))
    for dw in P['dowels']:
        out.append((dowel_world(P, dw), COL_DOWEL if dw['ok'] else BAD))
    if P['k2'] is not None:                                  # 4 Teile: Viertel mit schmaler Fuge
        n2, c2 = np.eye(3)[P['k2']], P['c2']
        for b, col in ((b1, COL1), (b2, COL2)):
            out += [(b.trim_by_plane(tuple(-n2), -(c2 - 0.3)), col, XRAY_ALPHA), (b.trim_by_plane(tuple(n2), c2 + 0.3), col, XRAY_ALPHA)]
    else:
        out += [(b1, COL1, XRAY_ALPHA), (b2, COL2, XRAY_ALPHA)]
    if P['d']['wall']:
        out.append((wall_solid(P), COL_WALL, 0.12))
    return out


# ------------------------------------------------------------------ die Form selbst
def make(P):
    """Die Form: zusammengesetzt an Ort und Stelle (asm, h1, h2) und zum Drucken abgelegt (parts; bei 2 Teilen auch p1, p2),
    offene Seite oben, rechts neben dem Objekt. 4 Teile: die Haelften an der zweiten Trennflaeche geteilt (1a, 1b, 2a, 2b), mit
    Tropfen-Loechern fuer die losen Passstifte; Aussenwand stehend, Passstifte stehend. -> dict"""
    lo_r, hi_r, c = P['lo_r'], P['hi_r'], P['c']
    blk = mf.Manifold.cube(tuple(float(x) for x in hi_r - lo_r)).translate(tuple(float(x) for x in lo_r))
    S = blk - P['Mz']
    h1 = S.trim_by_plane((0.0, 0.0, -1.0), -c)                 # z <= c
    h2 = S.trim_by_plane((0.0, 0.0, 1.0), c)                   # z >= c
    if h1.is_empty() or h2.is_empty():
        raise MoldError('Eine Hälfte ist leer - Lage des Schnitts ändern.')
    rim, step = _rim_parts(P)
    pins, pin_holes = _pin_parts(P)
    add = ([rim] if rim is not None else []) + pins
    cut = ([step] if step is not None else []) + pin_holes
    hp, hh = (h1, h2) if P['ph'] == 1 else (h2, h1)
    if add:
        hp = mf.Manifold.batch_boolean([hp] + add, mf.OpType.Add)
    if cut:
        hh = mf.Manifold.batch_boolean([hh] + cut, mf.OpType.Subtract)
    h1, h2 = (hp, hh) if P['ph'] == 1 else (hh, hp)
    if P['d']['wall']:                                         # Fase an den Kanten laengs der Achse (Innenecken der Wand)
        pr = hw._extr(_chrect(lo_r[0], lo_r[1], hi_r[0], hi_r[1], BLOCK_CH), lo_r[2] - 1.0, hi_r[2] + 1.0)
        h1, h2 = h1 ^ pr, h2 ^ pr
    h1, h2 = _back(P, h1), _back(P, h2)
    hs = [hole_solid(P, hl) for hl in P['holes'] if hl['ok']] + (_dowel_holes(P) if P['k2'] is not None else [])
    if hs:
        H = mf.Manifold.batch_boolean(hs, mf.OpType.Add) if len(hs) > 1 else hs[0]
        h1, h2 = h1 - H, h2 - H
    for X in (h1, h2):
        if X.is_empty() or X.status() != mf.Error.NoError:
            raise MoldError('Die Gussform ließ sich nicht sauber rechnen.')
    k = P['k']
    if P['k2'] is not None:                                    # 4 Teile
        n2, c2 = np.eye(3)[P['k2']], P['c2']
        asm, loose = [], []
        for key, X, col in (('1', h1, COL1), ('2', h2, COL2)):
            a_, b_ = X.trim_by_plane(tuple(-n2), -c2), X.trim_by_plane(tuple(n2), c2)
            if a_.is_empty() or b_.is_empty():
                raise MoldError('Ein Teil ist leer - Lage der zweiten Trennfläche ändern.')
            for sub, Y in (('a', a_), ('b', b_)):
                Y, n_ = _pieces(Y)
                if n_ > 1:                                     # ein Stueck liegt lose zwischen Objekt und Trennflaechen
                    loose.append((key + sub, n_))
                asm.append((key + sub, Y, col))
        for key, n_ in loose:
            if not any(w[0].startswith('Teil %s zerfällt') for w in P['warn']):
                P['warn'].append(('Teil %s zerfällt in %d Stücke (eines liegt lose zwischen Objekt und Trennflächen) - Lage '
                                  'oder Achse der zweiten Trennfläche ändern.', (key, n_)))
    else:
        asm = [(1, h1, COL1), (2, h2, COL2)]
    if P['d']['wall']:
        asm.append(('wall', wall_solid(P), COL_WALL))
    # Ablage: Trennflaeche nach oben (Haelfte 1 zeigt mit ihr nach +Achse, Haelfte 2 nach -Achse), nebeneinander; Wand stehend
    x = P['bb'][3] + LAY_SIDE
    yc = P['ctr'][1]
    parts = []
    for key, X, col in asm:
        A, _b = hw._to_z(X, k, -1 if str(key).startswith('2') else 1)
        b = A.bounding_box()
        parts.append((key, A.translate((x - b[0], yc - (b[1] + b[4]) / 2.0, -b[2])), col))
        x += (b[3] - b[0]) + LAY_GAP
    dws = [dw for dw in P['dowels'] if dw['ok']]
    if dws:                                                    # lose Passstifte stehend, zwei Reihen
        D0 = dowel_solid(P['r_pin'], 2.0 * P['hd'])
        pitch = 2.0 * P['r_pin'] + 4.0
        for i, dw in enumerate(dws):
            parts.append(('dowel%d' % (i + 1), D0.translate((x + P['r_pin'] + (i // 2) * pitch,
                                                            yc + ((i % 2) - 0.5) * pitch, 0.0)), COL_DOWEL))
        asm += [('dowel%d' % (i + 1), dowel_world(P, dw), COL_DOWEL) for i, dw in enumerate(dws)]
    out = dict(h1=h1, h2=h2, asm=asm, parts=parts, loose=loose if P['k2'] is not None else [])
    if P['k2'] is None:
        out['p1'], out['p2'] = parts[0][1], parts[1][1]
    return out
