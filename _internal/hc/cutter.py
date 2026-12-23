# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Zerschneider (seit 0.134.0) - Rechnung ohne Tk (Fenster: hc/cuttermode.py).

Nutzer: "Bisect nennt es sich in Blender, ich würde es eher Zerschneider nennen" - Schnitt immer aus der aktuellen Sicht, durch
das ganze Objekt, als Linie oder Freihand (mit "Glätten"), die eine oder andere Hälfte entfernen oder beide behalten;
"Ich würde bei uns das ganze immer geschlossen sehen, nicht offen" (Blender: Bisect mit "Fill").

Verfahren: Der Strich liegt in der Bildebene der Ansicht (x rechts, y oben, z zum Betrachter; orthografisch wie hc.preview3d).
Er teilt die Bildebene in zwei Seiten: Linie = Gerade, offene Freihand = an beiden Enden geradeaus verlaengert, geschlossene
Freihand (Ende am Anfang) = Innen/Aussen wie ein Ausstecher. Seite A (links vom Strich bzw. innen) wird als Prisma entlang der
Blickrichtung durch das ganze Objekt gezogen; A = Objekt ∩ Prisma, B = Objekt − Prisma (manifold3d). Beide sind exakt und
geschlossen - die Schnittflaeche wird gefuellt. Unterteilen ("Mehr Facetten") ist dafuer nicht noetig (in Blender geprueft:
auch der Wuerfel mit 8 Ecken wird exakt geteilt); die Knoepfe gibt es trotzdem: mehr = jedes Dreieck in vier (flach, Form
bleibt), weniger = Ausduennen mit Fehlergrenze (hc.deform.simplify, wie beim Import).

Ansicht: yaw/pitch wie hc.preview3d.view_matrix; der Ansichtswuerfel (hc.viewcube) zaehlt den Winkel 90 Grad versetzt
(cube_yaw/preview_yaw). Bildschirm: px = (R @ X - c).x * s + w / 2, py = h / 2 - (R @ X - c).y * s."""
import math

import numpy as np

from . import hollow as hw

mf = hw.mf

SNAP_DEG = 15.0          # Linie mit Umschalt/Strg: Winkel in 15-Grad-Schritten (wie Blender Bisect mit Strg)
CLOSE_PX = 16.0          # Freihand: Ende so nah am Anfang (Bildpunkte) -> geschlossene Form (Ausstecher)
MIN_PX = 6.0             # kuerzere Striche zaehlen nicht
WARN_TRIS = 300000       # ab so vielen Facetten warnt das Fenster (Drehen und Schneiden werden langsamer)
MAX_TRIS = 2000000       # "Mehr Facetten" hoert hier auf
SIMPLIFY_TOL = 0.02      # "Weniger Facetten": erste Fehlergrenze in mm, jeder weitere Klick verdoppelt sie
ARC_STEP = 4.0           # Grad je Stueck des grossen Bogens, der Seite A schliesst


class CutError(Exception):
    """Meldung fuer den Nutzer (deutsch)."""


# ------------------------------------------------------------------ Ansicht
def view_matrix(yaw, pitch):
    from . import preview3d as p3
    return np.asarray(p3.view_matrix(yaw, pitch), dtype=np.float64)


def preview_yaw(cube_yaw):
    """Winkel des Ansichtswuerfels (Kamera aus (cos yaw, sin yaw)) -> Winkel der Vorschau (hc.preview3d)"""
    return -cube_yaw - 90.0


def cube_yaw(prev_yaw):
    return -prev_yaw - 90.0


def to_screen(P, R, c, s, w, h):
    """Weltpunkte (n, 3) -> Bildpunkte (n, 2)"""
    V = np.asarray(P, dtype=np.float64) @ R.T - c
    return np.column_stack([V[:, 0] * s + w / 2.0, h / 2.0 - V[:, 1] * s])


def to_view(pts, s, w, h):
    """Bildpunkte (n, 2) -> Bildebene der Sicht (n, 2) in mm"""
    p = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    return np.column_stack([(p[:, 0] - w / 2.0) / s, (h / 2.0 - p[:, 1]) / s])


# ------------------------------------------------------------------ Strich
def snap_line(p0, p1, step=SNAP_DEG):
    """Endpunkt so drehen, dass die Linie einen Winkel in step-Grad-Schritten hat (gleiche Laenge)"""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    if L < 1e-9:
        return tuple(p1)
    a = math.radians(round(math.degrees(math.atan2(dy, dx)) / step) * step)
    return (p0[0] + L * math.cos(a), p0[1] + L * math.sin(a))


def _rdp(P, eps):
    """Ramer-Douglas-Peucker: Punkte weglassen, die hoechstens eps von der Verbindung abweichen (Zittern der Hand)"""
    if len(P) < 3:
        return P
    keep = np.zeros(len(P), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(P) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        a, b = P[i], P[j]
        ab = b - a
        L = np.hypot(ab[0], ab[1])
        seg = P[i + 1:j]
        if L < 1e-12:
            d = np.hypot(seg[:, 0] - a[0], seg[:, 1] - a[1])
        else:
            d = np.abs(ab[0] * (seg[:, 1] - a[1]) - ab[1] * (seg[:, 0] - a[0])) / L
        k = int(np.argmax(d))
        if d[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack += [(i, m), (m, j)]
    return P[keep]


def _chaikin(P, n, closed):
    """Chaikin: Ecken abschneiden (je Durchgang 1/4 - 3/4), naehert sich einer glatten Kurve"""
    for _ in range(n):
        if len(P) < 3:
            break
        Q = np.vstack([P, P[:1]]) if closed else P
        a, b = Q[:-1], Q[1:]
        mid = np.empty((2 * len(a), 2))
        mid[0::2] = 0.75 * a + 0.25 * b
        mid[1::2] = 0.25 * a + 0.75 * b
        P = mid if closed else np.vstack([P[:1], mid, P[-1:]])
    return P


def smooth(pts, strength=2, closed=False):
    """Freihand glaetten: erst das Zittern weglassen (RDP), dann Ecken runden (Chaikin, strength Durchgaenge).
    -> Punkte (n, 2); offen bleiben Anfang und Ende, wo sie waren"""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    if len(P) < 3 or strength <= 0:
        return P
    P = _rdp(P, 0.6 + 0.5 * strength)
    return _chaikin(P, int(strength), closed)


def is_closed(pts, tol=CLOSE_PX):
    """Freihand: Ende nah am Anfang (und der Strich ist mehr als ein Haken) -> geschlossen"""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    if len(P) < 4:
        return False
    span = np.ptp(P, axis=0).max()
    return bool(np.hypot(*(P[-1] - P[0])) <= tol and span > 3.0 * tol)


def stroke_length(pts):
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    return float(np.hypot(*np.diff(P, axis=0).T).sum()) if len(P) > 1 else 0.0


# ------------------------------------------------------------------ Seite A in der Bildebene
def _extend(p, d, center, rad):
    """Von p in Richtung d bis auf den Kreis (center, rad) - der Punkt dort"""
    q = p - center
    b = float(np.dot(q, d))
    c = float(np.dot(q, q)) - rad * rad
    t = -b + math.sqrt(max(b * b - c, 0.0))
    return p + d * max(t, 0.0)


def region(pts, closed, center, rad):
    """Seite A als CrossSection in der Bildebene (mm): offen = links vom Strich (in Zeichenrichtung), geschlossen = innen.
    center/rad: Kreis um alles (die Enden werden bis auf ihn verlaengert, ein Bogen schliesst die Seite)."""
    P = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
    keep = np.concatenate([[True], np.hypot(*np.diff(P, axis=0).T) > 1e-9])     # doppelte Punkte weg
    P = P[keep]
    if len(P) < 2:
        raise CutError('Der Strich ist zu kurz.')
    center = np.asarray(center, dtype=np.float64)
    if closed:
        if len(P) < 3:
            raise CutError('Die Form ist zu klein.')
        poly = P
    else:
        d0 = P[0] - P[1]
        d1 = P[-1] - P[-2]
        d0, d1 = d0 / np.hypot(*d0), d1 / np.hypot(*d1)
        a, b = _extend(P[0], d0, center, rad), _extend(P[-1], d1, center, rad)
        ang_b = math.atan2(*(b - center)[::-1])
        ang_a = math.atan2(*(a - center)[::-1])
        sweep = (ang_a - ang_b) % (2.0 * math.pi)                # gegen den Uhrzeigersinn vom Ende zum Anfang
        n = max(2, int(math.degrees(sweep) / ARC_STEP))
        arc = [center + rad * np.array([math.cos(ang_b + sweep * i / n), math.sin(ang_b + sweep * i / n)]) for i in range(1, n)]
        poly = np.vstack([a[None, :], P, b[None, :]] + ([np.array(arc)] if arc else []))
    cs = mf.CrossSection([[(float(x), float(y)) for x, y in poly]], mf.FillRule.NonZero)
    if cs.area() < 1e-9:
        cs = mf.CrossSection([[(float(x), float(y)) for x, y in poly[::-1]]], mf.FillRule.NonZero)
    if cs.area() < 1e-9:
        raise CutError('Aus dem Strich ergibt sich keine Seite - bitte neu zeichnen.')
    return cs


def cutter_solid(cs, R, c, depth):
    """Seite A als Prisma entlang der Blickrichtung (Sicht-z von -depth bis +depth), in Weltkoordinaten"""
    T = np.hstack([R.T, (R.T @ np.asarray(c, dtype=np.float64)).reshape(3, 1)])
    return mf.Manifold.extrude(cs, 2.0 * depth).translate((0.0, 0.0, -depth)).transform(T)


def split(parts, cutter):
    """Jedes Teil an der Schnittseite teilen -> Liste [(A, B)] (leere Seite = None)"""
    out = []
    for M in parts:
        A = M ^ cutter
        B = M - cutter
        out.append((A if not A.is_empty() and A.volume() > 1e-9 else None,
                    B if not B.is_empty() and B.volume() > 1e-9 else None))
    return out


def _band(P, eps):
    """Duenner Streifen (Breite 2 eps) um den gezeichneten Strich P (n, 2) - nur hier trennt der nicht durchgehende Schnitt"""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 2)
    rects = []
    for a, b in zip(P[:-1], P[1:]):
        d = b - a
        L = float(np.hypot(*d))
        if L < 1e-9:
            continue
        t = d / L
        q = np.array([-t[1], t[0]]) * eps
        a2, b2 = a - t * eps, b + t * eps
        rects.append(mf.CrossSection([[tuple(map(float, a2 - q)), tuple(map(float, b2 - q)), tuple(map(float, b2 + q)),
                                       tuple(map(float, a2 + q))]], mf.FillRule.NonZero))
    if not rects:
        raise CutError('Der Strich ist zu kurz.')
    return mf.CrossSection.batch_boolean(rects, mf.OpType.Add) if len(rects) > 1 else rects[0]


def _local(M, A, B, D):
    """Nicht durchgehender Schnitt (seit 0.134.3; Nutzer: "nur da geschnitten, wo sich die linie/das gezeichnete befindet, auf
    sicht aber durch"): getrennt wird nur, was der gezeichnete Teil D (duenne Scheibe um den Strich, in die Tiefe ganz durch)
    wirklich abtrennt. Stuecke, die nur die gedachte Verlaengerung des Strichs abschneiden wuerde (z. B. die Ferse unter dem
    Schwanz), bleiben am Rest. -> (A, B) wie split (None = leer)."""
    if A is None or B is None:
        return A, B
    comps = [g for g in (M - D).decompose() if g.volume() > 1e-9]
    if len(comps) < 2:                                           # der Strich trennt dieses Teil nicht
        return (M, None) if A.volume() >= B.volume() else (None, M)
    boxes = [np.asarray(g.bounding_box(), dtype=np.float64) for g in comps]
    groups = {}
    for side, X in ((0, A), (1, B)):
        for p_ in X.decompose():
            if p_.volume() <= 1e-9:
                continue
            bp = np.asarray(p_.bounding_box(), dtype=np.float64)
            cand = [k for k, bg in enumerate(boxes) if not (np.any(bp[:3] > bg[3:] + 1e-6) or np.any(bg[:3] > bp[3:] + 1e-6))]
            k = cand[0] if len(cand) == 1 else max(cand or range(len(comps)), key=lambda k_: (p_ ^ comps[k_]).volume())
            groups.setdefault(k, []).append((p_, side))
    a_list, b_list = [], []
    for lst in groups.values():
        w = [0.0, 0.0]
        for p_, side in lst:                                     # welche Seite liegt am gezeichneten Schnitt?
            w[side] += (p_ ^ D).volume()
        if w[0] <= 0.0 and w[1] <= 0.0:                          # gar nicht beruehrt: wo das meiste liegt
            for p_, side in lst:
                w[side] += p_.volume()
        (a_list if w[0] >= w[1] else b_list).extend(p_ for p_, _s in lst)
    A2 = mf.Manifold.batch_boolean(a_list, mf.OpType.Add) if a_list else None
    B2 = mf.Manifold.batch_boolean(b_list, mf.OpType.Add) if b_list else None
    return (A2 if A2 is not None and A2.volume() > 1e-9 else None), (B2 if B2 is not None and B2.volume() > 1e-9 else None)


def cut(parts, pts, closed, R, c, s, w, h, center, rad, through=True):
    """Schnitt aus Bildpunkten: -> (Liste [(A, B)], Seite A als CrossSection) oder CutError.
    through=False (seit 0.134.3, nur offene Striche): nur entlang des Gezeichneten trennen, in die Tiefe ganz durch."""
    V = to_view(pts, s, w, h)
    cs = region(V, closed, center, rad)
    depth = 4.0 * rad + float(np.abs(c).max()) + 10.0
    res = split(parts, cutter_solid(cs, R, c, depth))
    if not through and not closed:
        D = cutter_solid(_band(V, max(0.004, 2e-4 * rad)), R, c, depth)
        res = [_local(M, A, B, D) for M, (A, B) in zip(parts, res)]
        if not any(a is not None and b is not None for a, b in res):
            raise CutError('Der Strich trennt nichts ab - er muss ganz über das Teil gehen (oder „Durchgehender Schnitt“ einschalten).')
    if not any(a is not None and b is not None for a, b in res):
        raise CutError('Der Schnitt trifft das Objekt nicht - der Strich muss durch das Objekt gehen.')
    return res, cs


# ------------------------------------------------------------------ Facetten
def tri_count(parts):
    return int(sum(M.num_tri() for M in parts))


def subdivide(M):
    """Jedes Dreieck in vier (Kantenmitten, flach - die Form bleibt genau gleich) -> Manifold"""
    from . import csg
    A = hw.arrays_of(M)
    a, b, c = A[:, 0], A[:, 1], A[:, 2]
    ab, bc, ca = (a + b) / 2.0, (b + c) / 2.0, (c + a) / 2.0
    T = np.concatenate([np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1), np.stack([ca, bc, c], 1), np.stack([ab, bc, ca], 1)])
    out = csg.manifold_from_arrays(T, np.zeros(len(T), dtype=np.int64))
    if out is None:
        raise CutError('Mehr Facetten ging nicht - das Netz bleibt, wie es ist.')
    return out


def simplify(M, tol):
    """Ausduennen mit Fehlergrenze tol (mm), Form bleibt bis auf tol (hc.deform.simplify) -> Manifold oder None (nichts zu tun)"""
    from . import csg
    from . import deform as df
    A = hw.arrays_of(M)
    V, F, _ok = df.weld(A)
    res = df.simplify(V, F, tol=tol)
    if res is None:
        return None
    V2, F2 = res[0], res[1]
    if len(F2) >= len(F):
        return None
    T = np.asarray(V2, dtype=np.float64)[np.asarray(F2, dtype=np.int64)]
    out = csg.manifold_from_arrays(T, np.zeros(len(T), dtype=np.int64))
    return out if out is not None and not out.is_empty() else None


# ------------------------------------------------------------------ Passstifte (seit 0.134.0)
# Nutzer: "passstifte wären eine sehr gute ergänzung. Diese option ist standartmäßig ausgeblendet. Bei aktivierung, sollten wir
# form und größe bestimmen können. Die länge auch, sollte aber immer einen gewissen abstand zur außenwand haben damit wir keine
# dünne wand erzeugen die nicht gedruckt werden kann." - lose Stifte (einzeln stehend gedruckt), Loecher in beiden Teilen
# senkrecht zur Schnittflaeche; jedes Loch samt Wand muss ganz im Koerper liegen (geprueft am Koerper, nicht nur in der Ebene).
PIN_SHAPES = (('round', 'Rund'), ('square', 'Quadrat'), ('hex', 'Sechseck'))
PIN_DEFAULTS = dict(shape='round', size=5.0, length=10.0, clr=0.15, count=2, wall=1.5)
PIN_LIMITS = dict(size=(1.0, 30.0), length=(2.0, 200.0), clr=(0.0, 1.0), count=(1, 4), wall=(0.4, 10.0))
PIN_EXTRA = 0.5          # jedes Loch ist so viel tiefer, als der Stift hineinreicht
PIN_CH = 0.4             # Fase an beiden Enden der Stifte
PIN_MIN_HALF = 1.5       # kuerzer als 2 x so viel: kein Stift
PIN_SEG = 48
PIN_DZ = 0.2             # Abstand der Probe-Ebenen laengs des Stifts beim Suchen des Platzes


def pin_norm(d):
    out = dict(PIN_DEFAULTS)
    for k, v in (d or {}).items():
        if k not in out:
            continue
        if k == 'shape':
            out[k] = v if v in dict(PIN_SHAPES) else 'round'
            continue
        try:
            v = int(round(float(v))) if k == 'count' else float(v)
        except (TypeError, ValueError):
            continue
        lo, hi = PIN_LIMITS[k]
        out[k] = min(hi, max(lo, v))
    return out


def _profile(shape, size, grow=0.0):
    """Querschnitt eines Stifts (Mitte 0, 0): Rund = Durchmesser, Quadrat = Kante, Sechseck = Schluesselweite; grow ringsum"""
    if shape == 'square':
        h = size / 2.0 + grow
        return mf.CrossSection.square((2.0 * h, 2.0 * h), True)
    if shape == 'hex':
        r = (size / 2.0) / math.cos(math.pi / 6.0)
        cs = mf.CrossSection([[(r * math.cos(math.pi / 3.0 * i), r * math.sin(math.pi / 3.0 * i)) for i in range(6)]])
        return cs.offset(grow, mf.JoinType.Miter, 4.0) if grow != 0 else cs
    return mf.CrossSection.circle(size / 2.0 + grow, PIN_SEG)


def _frame(n):
    n = np.asarray(n, dtype=np.float64)
    n = n / np.linalg.norm(n)
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, n)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u), n


def _prism(cs, z0, z1, X, u, v, n):
    """Querschnitt in (u, v) von z0 bis z1 entlang n, an X"""
    T = np.column_stack([u, v, n, X])
    return mf.Manifold.extrude(cs, z1 - z0).translate((0.0, 0.0, z0)).transform(T)


def pin_solid(o, half):
    """Stift (Laenge 2 * half) laengs z von 0 bis 2 * half, beide Enden mit Fase - steht beim Drucken"""
    L = 2.0 * half
    ch = min(PIN_CH, 0.25 * L, 0.2 * o['size'])
    core = mf.Manifold.extrude(_profile(o['shape'], o['size']), L - 2.0 * ch).translate((0.0, 0.0, ch))
    ends = [mf.Manifold.batch_hull([mf.Manifold.extrude(_profile(o['shape'], o['size'], -ch), 0.01).translate((0, 0, z0)),
                                    mf.Manifold.extrude(_profile(o['shape'], o['size']), 0.01).translate((0, 0, z1))])
            for z0, z1 in ((0.0, ch), (L - 0.01, L - ch - 0.01))]
    return mf.Manifold.batch_boolean([core] + ends, mf.OpType.Add)


def _inside(C, polys):
    """Punkte (n, 2) in der Flaeche aus Umrissen (gerade-ungerade-Regel: Loecher der Flaeche zaehlen) -> bool (n,)"""
    inside = np.zeros(len(C), dtype=bool)
    for p in polys:
        a, b = p, np.roll(p, -1, axis=0)
        cond = (a[None, :, 1] > C[:, 1:2]) != (b[None, :, 1] > C[:, 1:2])
        xint = a[None, :, 0] + (C[:, 1:2] - a[None, :, 1]) * (b[None, :, 0] - a[None, :, 0]) / np.where(
            b[None, :, 1] != a[None, :, 1], b[None, :, 1] - a[None, :, 1], 1.0)
        inside ^= (np.logical_and(cond, C[:, 0:1] < xint).sum(1) % 2) == 1
    return inside


def _seg_dist(C, polys):
    """kleinster Abstand der Punkte C (n, 2) zu den Kanten der Umrisse"""
    A = np.concatenate(polys)
    D = np.concatenate([np.roll(p_, -1, axis=0) for p_ in polys]) - A
    L2 = np.maximum((D * D).sum(1), 1e-18)
    out = np.full(len(C), np.inf)
    for i in range(0, len(C), 256):
        P = C[i:i + 256, None, :] - A[None, :, :]
        t = np.clip((P * D[None]).sum(2) / L2[None], 0.0, 1.0)
        Q = P - t[..., None] * D[None]
        out[i:i + 256] = np.sqrt((Q * Q).sum(2)).min(1)
    return out


def plan_pins(M, X0, n, o, span=None, size_hint=True):
    """Passstifte fuer die Schnittflaeche von M mit der Ebene (X0, n): -> (Liste dict(pos, n, u, v, half), Hinweise [(Text, Werte)]).
    Platz (seit 0.134.2): auf jeder Hoehe laengs des Stifts (alle PIN_DZ mm, bis Lochtiefe + Wand) die Schnittflaeche von M um
    Lochumkreis + Wand verkleinern (hinter dem Lochende runde Wand) und alle schneiden = alle Mittelpunkte, an denen Loch, Spiel
    und Wand ganz im Koerper liegen - gesucht wird in der ganzen Flaeche (vorher nur Mitte und drei Randpunkte: am Evoli-Schwanz
    fand sich so nie ein Stift). Laenge o['length'] oder so lang wie moeglich (alle gleich, mindestens 2 x PIN_MIN_HALF).
    Ein Stift: die tiefste Stelle (groesster Abstand zum Rand); mehrere: so weit auseinander wie moeglich.
    span = (Richtung der Linie in Welt, Laenge) beim nicht durchgehenden Schnitt: nur Inseln der Schnittflaeche zwischen den
    Enden der Linie (ab X0) zaehlen. size_hint=False: ohne die Suche nach der groessten passenden Groesse (schneller)."""
    o = pin_norm(o)
    u, v, n = _frame(n)
    X0 = np.asarray(X0, dtype=np.float64)
    R = np.vstack([u, v, n])                                             # Welt -> Ebene (u, v, Hoehe laengs des Stifts)
    Mp = M.transform(np.hstack([R, (-R @ X0).reshape(3, 1)]))
    face = Mp.slice(0.0)
    keep = None
    if span is not None and not face.is_empty():                 # nur Inseln, die der gezeichnete Strich ganz ueberdeckt
        td = np.asarray(span[0], dtype=np.float64)
        tuv = np.array([td @ u, td @ v])
        tuv /= max(np.linalg.norm(tuv), 1e-12)
        kept = []
        for isl in face.decompose():
            pts = np.concatenate([np.asarray(p_, dtype=np.float64) for p_ in isl.to_polygons()]) @ tuv
            if pts.min() >= -0.05 and pts.max() <= float(span[1]) + 0.05:
                kept.append(isl)
        face = mf.CrossSection.batch_boolean(kept, mf.OpType.Add) if len(kept) > 1 else (kept[0] if kept else mf.CrossSection())
        keep = face
    if face.is_empty() or face.area() < 1e-6:
        return [], [('Keine Schnittfläche für Passstifte gefunden.', ())]
    # Umkreis des Lochs (Querschnitt + Spiel): rund r + Spiel, Sechseck / cos 30, Quadrat * Wurzel 2
    k_ = {'round': 1.0, 'hex': 1.0 / math.cos(math.pi / 6.0), 'square': math.sqrt(2.0)}[o['shape']]
    w, cnt, want = o['wall'], o['count'], o['length'] / 2.0
    sl, er = {}, {}

    def r_of(size):
        return (size / 2.0 + o['clr']) * k_

    def eroded(z, r):
        key = (round(z, 4), round(r, 4))
        if key not in er:
            if key[0] not in sl:
                sl[key[0]] = Mp.slice(key[0])
            er[key] = sl[key[0]].offset(-r, mf.JoinType.Round, 2.0, PIN_SEG)
        return er[key]

    def region(h, rh):
        """erlaubte Mittelpunkte (CrossSection in u, v) fuer halbe Laenge h und Lochumkreis rh, None = kein Platz"""
        a, b = h + PIN_EXTRA, h + PIN_EXTRA + w
        m_ = int(b / PIN_DZ)
        zs = sorted({0.0, a, -a, b, -b} | {round(j * PIN_DZ, 4) for j in range(-m_, m_ + 1)}, key=abs)
        reg = keep
        for z in zs:                                             # von der Fuge nach aussen: leer -> frueh aufhoeren
            d = max(0.0, abs(z) - a)
            cs = eroded(z, rh + math.sqrt(max(0.0, w * w - d * d)))
            reg = cs if reg is None else reg ^ cs
            if reg.is_empty() or reg.area() < 1e-9:
                return None
        return reg

    def spots(reg, rh):
        """bis zu cnt Stellen im erlaubten Bereich, mindestens Lochumkreis * 2 + Wand auseinander"""
        polys = [np.asarray(p_, dtype=np.float64) for p_ in reg.to_polygons() if len(p_) >= 3]
        if not polys:
            return []
        lo = np.min([p_.min(0) for p_ in polys], axis=0)
        hi = np.max([p_.max(0) for p_ in polys], axis=0)
        step = max(0.02, float(max(hi - lo)) / 60.0)
        GX, GY = np.meshgrid(np.arange(lo[0], hi[0] + step, step), np.arange(lo[1], hi[1] + step, step))
        C = np.column_stack([GX.ravel(), GY.ravel()])
        C = np.vstack([C[_inside(C, polys)]] + polys)            # Eckpunkte des Bereichs gelten auch (genau die Mindestwand)
        if cnt == 1:
            return [C[int(np.argmax(_seg_dist(C, polys)))]]
        ctr = C.mean(0)
        out = [C[int(np.argmax(np.hypot(*(C - ctr).T)))]]
        dd = np.hypot(*(C - out[0]).T)
        while len(out) < cnt:
            k = int(np.argmax(dd))
            if dd[k] < 2.0 * rh + w:
                break
            out.append(C[k])
            dd = np.minimum(dd, np.hypot(*(C - C[k]).T))
        return out

    def fit(h, rh):
        reg = region(h, rh)
        return spots(reg, rh) if reg is not None else []

    rh = r_of(o['size'])
    S, h, notes = fit(want, rh), want, []
    if len(S) < cnt:
        S0 = fit(PIN_MIN_HALF, rh) if want > PIN_MIN_HALF else S
        m = min(cnt, len(S0))
        if m == 0 and not size_hint:
            return [], [('Kein Platz für einen Passstift dieser Größe.', ())]
        if m == 0:
            smin = PIN_LIMITS['size'][0]
            if fit(PIN_MIN_HALF, r_of(smin)):                    # wie gross duerfte er hier sein?
                lo_, hi_ = smin, o['size']
                for _ in range(7):
                    mid = (lo_ + hi_) / 2.0
                    lo_, hi_ = (mid, hi_) if fit(PIN_MIN_HALF, r_of(mid)) else (lo_, mid)
                note = ('Kein Platz für einen Passstift dieser Größe (mit %s mm Wand) - hier passt höchstens %s mm.',
                        (_de(w), _de(math.floor(lo_ * 10.0 + 1e-9) / 10.0)))
            else:
                note = ('Hier hat auch der kleinste Passstift (1 mm) mit %s mm Wand keinen Platz.', (_de(w),))
            return [], [note]
        S, lo_, hi_ = S0[:m], PIN_MIN_HALF, want
        if want > PIN_MIN_HALF:
            for _ in range(8):                                   # groesste gemeinsame Laenge fuer m Stifte
                mid = (lo_ + hi_) / 2.0
                Sm = fit(mid, rh)
                if len(Sm) >= m:
                    lo_, S = mid, Sm[:m]
                else:
                    hi_ = mid
        h = max(PIN_MIN_HALF, math.floor(2.0 * lo_ * 10.0 + 1e-9) / 20.0)   # ganze Zehntel mm (kuerzer passt immer)
        notes.append(('Passstift auf %s mm gekürzt (sonst wäre die Wand dünner als %s mm).' if m == 1 else
                      'Passstifte auf %s mm gekürzt (sonst wäre die Wand dünner als %s mm).', (_de(2.0 * h), _de(w))))
        if m < cnt:
            notes.append(('%d von %d Passstiften haben Platz.', (m, cnt)))
    pins = [dict(pos=X0 + c_[0] * u + c_[1] * v, n=n, u=u, v=v, half=float(h)) for c_ in S[:cnt]]
    return pins, notes


def pin_shift(M, X0, n, o, span=None, need=None, max_d=8.0, step=0.5, budget=6.0):
    """Passen hier nicht genug Stifte: naechste parallele Lage des Schnitts (Versatz d mm laengs n, abwechselnd + / -), an der
    need Stifte (Vorgabe: o['count']) Platz haben -> dict(d, count, length) oder None (auch nach budget Sekunden)."""
    import time
    o = pin_norm(o)
    need = o['count'] if need is None else int(need)
    n = np.asarray(n, dtype=np.float64)
    n = n / np.linalg.norm(n)
    X0 = np.asarray(X0, dtype=np.float64)
    t0 = time.time()
    for i in range(1, int(round(max_d / step)) + 1):
        for sgn in (1.0, -1.0):
            d = sgn * i * step
            pins, _notes = plan_pins(M, X0 + d * n, n, o, span=span, size_hint=False)
            if len(pins) >= need:
                return dict(d=d, count=len(pins), length=2.0 * pins[0]['half'])
            if time.time() - t0 > budget:
                return None
    return None


def pin_holes(pins, o):
    """Loecher (Welt) fuer alle Stifte: Querschnitt + Spiel, auf beiden Seiten so tief wie der Stift + PIN_EXTRA"""
    o = pin_norm(o)
    cs = _profile(o['shape'], o['size'], o['clr'])
    return [_prism(cs, -(p['half'] + PIN_EXTRA), p['half'] + PIN_EXTRA, p['pos'], p['u'], p['v'], p['n']) for p in pins]


def pin_placed(p, o):
    """Stift an seinem Platz im Loch (Welt) - fuer die Vorschau"""
    o = pin_norm(o)
    S = pin_solid(o, p['half'])
    T = np.column_stack([p['u'], p['v'], p['n'], p['pos'] - p['n'] * p['half']])
    return S.transform(T)


def _de(v):
    return ('%.2f' % v).rstrip('0').rstrip('.').replace('.', ',')
