# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kettengeflecht (Generator): bewegliche Flaechen aus einzelnen, ineinander verketteten Gliedern - in einem Stueck druckbar.

Rechnung ohne Tk. Seit 0.166.0 eigene Konstruktionen (vorher nach vermessenen Vorlagen nachgebaut, siehe WISSEN/Patente_Marken.md):

'hex'       HoneyCAD-Gewebe: duenne Sechseckplatte; an jeder Ecke ein runder BUEGEL vom Fuss nahe der Nachbarecke ueber die Kante
            hinaus zur Plattenmitte und ein PFOSTEN bis auf seine Mittellinie. Buegel und Pfosten nach "NASA Fabric Hexagons" von
            keeeal (Lizenz CC BY), veraendert: oben ein STERN (Nabe mit sechs Speichen) statt des Rings, dickeres Rohr.
'bogen'     Bogenwabe: Sechseckplatte, Nabe in der Mitte, je Kante EIN runder Bogen vom Fuss ueber die Kante zur Nabe.
'tri'       Dreieck: dasselbe mit drei Boegen auf einer Dreieckplatte mit runden Ecken.
'dragon'    Schuppen: Ring als "H" auf zwei Ebenen, darauf eine geneigte Schuppe mit Grat (Umriss: Spitzbogen).
'rings'     derselbe Ring ohne Quersteg und Schuppe.

Die Boegen von 'bogen' und 'tri' sind gerechnet (build/t79/bogen.py): kurz, ueberall die Toleranz Luft, mindestens 38 Grad steil,
bis sie die Nabe erreichen. Geschlossene runde Boegen, weil sie die Kraft auf zwei Enden verteilen und nie quer zu den Schichten
allein stehen. Alles aus runden Rohren, deren MITTELLINIEN sich treffen (kein duenner Hals). Der kleinste Abstand zwischen zwei
Gliedern wird am gebauten Glied gemessen (min_gap).
"""
import contextlib
import json
import math

import manifold3d as mf
import numpy as np

from .i18n import T

STYLES = [('hex', 'HoneyCAD-Gewebe'), ('tri', 'Dreieck-Gewebe'), ('bogen', 'Bogenwaben'),
          ('dragon', 'Drachenschuppen'), ('rings', 'Klassische Ringe')]
# Arten bis 0.165.0: beim Laden wird daraus die neue Art mit ihren Massen (Anzahl, Form, Farbe, Oesen bleiben)
OLD_STYLES = {'nasa_hex': 'hex', 'nasa_sq': 'hex', 'nasa_tri': 'tri', 'mit': 'bogen'}
SHAPES = [('rect', 'Rechteck'), ('square', 'Quadrat'), ('circle', 'Kreis'), ('tri', 'Dreieck'), ('hex', 'Sechseck')]
CONNS = [('none', 'Keine'), ('eye', 'Ösen am Rand')]
FINES = [(0, 'Grob'), (1, 'Entwurf'), (2, 'Fein'), (3, 'Sehr fein')]
STYLE_HELP = {
    'hex': 'Dünne Sechseckplatten; an jeder Ecke ein runder Bügel, der über die Kante in den Bügel des Nachbarn greift, '
           'dazu ein Pfosten. Ein Stern in der Mitte hält alle Bügel.',
    'tri': 'Dreieckplatten mit runden Ecken; drei dicke, runde Bögen laufen über die Kanten zur Nabe in der Mitte und greifen in die der Nachbarn.',
    'bogen': 'Sechseckplatten mit sechs dicken, runden Bögen, die wie ein Springbrunnen in der Mitte zusammenlaufen. Sehr zugfest.',
    'dragon': 'Schräge Schuppen mit Grat auf verketteten Ringen; die Spitzen liegen über der nächsten Reihe.',
    'rings': 'Eckige Ringe auf zwei Ebenen wie beim Kettenhemd, jeder Ring greift in vier Nachbarn.',
}
# Vorgaben je Art (Groesse = Rastermass; bei den Dreiecken die Seitenlaenge des Gitters)
STYLE_DEF = {
    'hex': dict(size=13.75, bar=1.4, plate=0.45, tol=0.15, color='#f2b632'),
    'tri': dict(size=17.0, bar=2.0, plate=1.0, tol=0.3, color='#3b6fd6'),
    'bogen': dict(size=15.0, bar=1.8, plate=0.8, tol=0.3, color='#e8e8ea'),
    'dragon': dict(size=10.5, bar=1.5, plate=3.0, tol=0.3, color='#3f8f6b'),
    'rings': dict(size=10.5, bar=1.5, plate=1.4, tol=0.3, color='#c0c4cc'),
}
DEFAULT = dict(style='hex', shape='rect', nx=3, ny=3, size=13.75, tol=0.15, plate=0.45, bar=1.4, tilt=20.0, fine=2,
               chamfer=True, conn='none', conn_d=2.0, conn_every=1, color='#f2b632')
MAX_LINKS = 1600
MAX_TRIS = 3000000
RINGLIKE = ('rings', 'dragon')      # Ringe liegen auf dem Bett, keine Platte
PLATED = ('hex', 'tri', 'bogen')    # Platten mit freien Kanten: Oesen moeglich
CHAMFER = 0.25              # Ruecksprung der ersten Schicht (gegen den "Elefantenfuss")
SIZE_MIN, SIZE_MAX = 6.0, 60.0
TOL_MIN, TOL_MAX = 0.1, 1.5
PLATE_MIN, PLATE_MAX = 0.4, 6.0
SEG = 40
QUALITY = {0: (8, 15.0), 1: (14, 9.0), 2: (24, 6.0), 3: (36, 4.0)}   # Feinheit: (Seiten der Rohre, Grad je Bogenstueck)
_Q = dict(sides=24, dang=math.radians(6.0))


def set_quality(fine):
    s, a = QUALITY.get(int(fine), QUALITY[2])
    _Q['sides'], _Q['dang'] = s, math.radians(a)


class ChainError(Exception):
    pass


def norm(d=None):
    """Einstellungen vervollstaendigen und begrenzen (fehlende Masse kommen aus den Vorgaben der Art)."""
    d = dict(d or {})
    st = d.get('style', DEFAULT['style'])
    if st in OLD_STYLES:                                        # Projekt von vor 0.166.0: die alten Masse passen nicht zur neuen Art
        st = OLD_STYLES[st]
        d = {k: v for k, v in d.items() if k not in ('size', 'bar', 'plate', 'tol')}
    if st not in dict(STYLES):
        st = DEFAULT['style']
    o = dict(DEFAULT)
    o.update(STYLE_DEF[st])
    o.update({k: v for k, v in d.items() if k in DEFAULT})
    o['style'] = st
    if o['shape'] not in dict(SHAPES):
        o['shape'] = DEFAULT['shape']
    if o['conn'] not in dict(CONNS):
        o['conn'] = 'none'
    for k in ('nx', 'ny'):
        o[k] = int(max(1, min(60, round(float(o[k])))))
    o['size'] = float(max(SIZE_MIN, min(SIZE_MAX, float(o['size']))))
    o['tol'] = float(max(TOL_MIN, min(TOL_MAX, float(o['tol']))))
    o['plate'] = float(max(PLATE_MIN, min(PLATE_MAX, float(o['plate']))))
    o['bar'] = float(max(0.8, min(4.0, float(o['bar']))))
    o['tilt'] = float(max(12.0, min(35.0, float(o['tilt']))))
    o['fine'] = int(max(0, min(3, round(float(o['fine'])))))
    o['conn_d'] = float(max(1.0, min(8.0, float(o['conn_d']))))
    o['conn_every'] = int(max(1, min(10, round(float(o['conn_every'])))))
    o['chamfer'] = bool(o['chamfer'])
    o['color'] = str(o['color'])
    return o


# ---------------------------------------------------------------- Kurven und Rohre
def _mesh(V, F):
    M = mf.Manifold(mf.Mesh(vert_properties=np.asarray(V, dtype=np.float32), tri_verts=np.asarray(F, dtype=np.uint32)))
    if M.volume() < 0:
        M = mf.Manifold(mf.Mesh(vert_properties=np.asarray(V, dtype=np.float32), tri_verts=np.asarray(F, dtype=np.uint32)[:, ::-1]))
    return M


def arc3(p0, pm, p1, ext0=0.0, ext1=0.0, tangents=False):
    """Kreisbogen durch drei Punkte (von p0 ueber pm nach p1), an den Enden um ext0 / ext1 mm verlaengert. -> Punkte (n, 3);
    mit tangents=True zusaetzlich die Laufrichtung in p0 und in p1."""
    p0, pm, p1 = (np.asarray(q, dtype=np.float64) for q in (p0, pm, p1))
    a, b = pm - p0, p1 - p0
    n = np.cross(a, b)
    nn = float(n @ n)
    c = p0 + ((b @ b) * np.cross(n, a) + (a @ a) * np.cross(b, n)) / (2.0 * nn)
    R = float(np.linalg.norm(p0 - c))
    e1 = (p0 - c) / R
    e2 = np.cross(n / math.sqrt(nn), e1)
    ang = lambda p: math.atan2(float((p - c) @ e2), float((p - c) @ e1))   # noqa
    tm, t1 = ang(pm) % (2 * math.pi), ang(p1) % (2 * math.pi)
    if t1 < tm:
        t1 += 2 * math.pi
    t0, t1 = -ext0 / R, t1 + ext1 / R
    k = max(3, int(math.ceil(abs(t1 - t0) / _Q['dang'])) + 1)
    th = np.linspace(t0, t1, k)
    pts = c + R * (np.cos(th)[:, None] * e1 + np.sin(th)[:, None] * e2)
    if tangents:
        te = t1 - ext1 / R
        return pts, e2.copy(), -math.sin(te) * e1 + math.cos(te) * e2
    return pts


def bend(p0, t0, p1, t1):
    """Glatter Uebergang von p0 (Richtung t0) nach p1 (Richtung t1): kubische Kurve, die beide Richtungen genau trifft
    (fuer einen Kreisbogen bis etwa 130 Grad auf wenige hundertstel Millimeter genau). -> Punkte (n, 3)"""
    p0, p1, t0, t1 = (np.asarray(q, dtype=np.float64) for q in (p0, p1, t0, t1))
    ang = math.acos(max(-1.0, min(1.0, float(t0 @ t1))))
    chord = float(np.linalg.norm(p1 - p0))
    R = chord / (2.0 * math.sin(ang / 2.0)) if ang > 1e-6 else chord
    h = 4.0 / 3.0 * math.tan(ang / 4.0) * R
    c1, c2 = p0 + t0 * h, p1 - t1 * h
    n = max(2, int(math.ceil(ang / _Q['dang'])))
    for _ in range(3):
        u = np.linspace(0.0, 1.0, n + 1)[:, None]
        P = (1 - u) ** 3 * p0 + 3 * (1 - u) ** 2 * u * c1 + 3 * (1 - u) * u ** 2 * c2 + u ** 3 * p1
        d = np.diff(P, axis=0)
        d /= np.linalg.norm(d, axis=1)[:, None]
        k = float(np.arccos(np.clip((d[1:] * d[:-1]).sum(1), -1.0, 1.0)).max())      # engste Stelle: dort feiner teilen
        if k <= 1.1 * _Q['dang']:
            break
        n = int(math.ceil(n * k / _Q['dang']))
    return P


def fillet_path(pts, radii):
    """Linienzug durch die Eckpunkte, jede innere Ecke mit ihrem Radius ausgerundet (wie ein gebogenes Rohr). -> Punkte (n, 3)"""
    P = [np.asarray(p, dtype=np.float64) for p in pts]
    out = [P[0]]
    for i in range(1, len(P) - 1):
        A, B, C = P[i - 1], P[i], P[i + 1]
        u, v = (A - B) / np.linalg.norm(A - B), (C - B) / np.linalg.norm(C - B)
        ang = math.acos(max(-1.0, min(1.0, float(u @ v))))        # Winkel an der Ecke
        R = radii[i - 1]
        t = R / math.tan(ang / 2.0)
        w = (u + v) / np.linalg.norm(u + v)
        ctr = B + w * (R / math.sin(ang / 2.0))
        T1, T2 = B + u * t, B + v * t
        e1 = (T1 - ctr) / R
        e2 = (T2 - ctr) - e1 * float((T2 - ctr) @ e1)
        e2 /= np.linalg.norm(e2)
        sweep = math.pi - ang
        n = max(2, int(math.ceil(sweep / _Q['dang'])))
        for a in np.linspace(0.0, sweep, n + 1):
            out.append(ctr + R * (math.cos(a) * e1 + math.sin(a) * e2))
    out.append(P[-1])
    return np.array(out)


def smooth_curve(pts, m):
    """Glatte Kurve durch die Punkte (natuerliche kubische Kurve, Zeit = Wurzel der Abstaende), m gleichmaessig verteilte Punkte."""
    P = np.asarray(pts, dtype=np.float64)
    n = len(P)
    h = np.sqrt(np.linalg.norm(np.diff(P, axis=0), axis=1))
    t = np.r_[0.0, np.cumsum(h)]
    A, b = np.zeros((n, n)), np.zeros((n, 3))
    A[0, 0] = A[-1, -1] = 1.0
    for i in range(1, n - 1):
        A[i, i - 1], A[i, i], A[i, i + 1] = h[i - 1], 2.0 * (h[i - 1] + h[i]), h[i]
        b[i] = 6.0 * ((P[i + 1] - P[i]) / h[i] - (P[i] - P[i - 1]) / h[i - 1])
    M = np.linalg.solve(A, b)
    q = np.linspace(0.0, t[-1], 180)
    k = np.clip(np.searchsorted(t, q, side='right') - 1, 0, n - 2)
    H, a, c = h[k][:, None], (t[k + 1] - q)[:, None], (q - t[k])[:, None]
    K = M[k] * a ** 3 / (6 * H) + M[k + 1] * c ** 3 / (6 * H) + (P[k] / H - M[k] * H / 6) * a + (P[k + 1] / H - M[k + 1] * H / 6) * c
    L = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(K, axis=0), axis=1))]
    u = np.linspace(0.0, L[-1], m)
    return np.stack([np.interp(u, L, K[:, j]) for j in range(3)], axis=1)


def tube(P, r, round0=False, round1=False):
    """Rundes Rohr entlang eines Linienzugs (r = Radius, auch je Punkt); Enden flach (stecken in anderen Teilen) oder als Halbkugel gerundet."""
    P = np.asarray(P, dtype=np.float64)
    keep = np.r_[True, np.linalg.norm(np.diff(P, axis=0), axis=1) > 1e-7]
    rr = np.broadcast_to(np.asarray(r, dtype=np.float64), (len(P),))[keep]
    P, r0, r1 = P[keep], float(rr[0]), float(rr[-1])
    sides = _Q['sides']
    Tn = np.gradient(P, axis=0)
    Tn /= np.linalg.norm(Tn, axis=1)[:, None]
    C, TT, RR = [P], [Tn], [rr]
    mcap = max(3, sides // 4)
    th = np.arange(1, mcap) * (math.pi / 2.0 / mcap)
    if round0:
        C.insert(0, P[0] - Tn[0] * (r0 * np.sin(th[::-1]))[:, None])
        TT.insert(0, np.repeat(Tn[:1], mcap - 1, axis=0))
        RR.insert(0, r0 * np.cos(th[::-1]))
    if round1:
        C.append(P[-1] + Tn[-1] * (r1 * np.sin(th))[:, None])
        TT.append(np.repeat(Tn[-1:], mcap - 1, axis=0))
        RR.append(r1 * np.cos(th))
    C, TT, RR = np.concatenate(C), np.concatenate(TT), np.concatenate(RR)
    pole0 = P[0] - Tn[0] * r0 if round0 else P[0]
    pole1 = P[-1] + Tn[-1] * r1 if round1 else P[-1]
    m = len(C)
    ref = np.array([0.0, 0.0, 1.0]) if abs(TT[0][2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    N = np.zeros_like(C)
    v = np.cross(TT[0], ref)
    N[0] = v / np.linalg.norm(v)
    for i in range(1, m):
        v = N[i - 1] - TT[i] * float(N[i - 1] @ TT[i])
        N[i] = v / np.linalg.norm(v)
    B = np.cross(TT, N)
    a = np.arange(sides) * (2 * math.pi / sides)
    V = C[:, None, :] + RR[:, None, None] * (np.cos(a)[None, :, None] * N[:, None, :] + np.sin(a)[None, :, None] * B[:, None, :])
    V = np.concatenate([V.reshape(-1, 3), [pole0], [pole1]])
    i = np.repeat(np.arange(m - 1), sides)
    k = np.tile(np.arange(sides), m - 1)
    k2 = (k + 1) % sides
    q0, q1, q2, q3 = i * sides + k, i * sides + k2, (i + 1) * sides + k, (i + 1) * sides + k2
    F = [np.c_[q0, q3, q2], np.c_[q0, q1, q3]]
    ks = np.arange(sides)
    c0, c1, base = m * sides, m * sides + 1, (m - 1) * sides
    F.append(np.c_[np.full(sides, c0), (ks + 1) % sides, ks])
    F.append(np.c_[np.full(sides, c1), base + ks, base + (ks + 1) % sides])
    return _mesh(V, np.concatenate(F))


def _union(parts):
    parts = [p for p in parts if p is not None and not p.is_empty()]
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def _box(x0, x1, y0, y1, z0, z1):
    return mf.Manifold.cube((x1 - x0, y1 - y0, z1 - z0)).translate((x0, y0, z0))


def _low_outline(cs, d):
    """Umriss der zurueckgesetzten ersten Schicht - oder None (ausgeschaltet oder Platte zu duenn dafuer)"""
    if not d['chamfer'] or d['plate'] <= CHAMFER + 0.2:
        return None
    low = cs.offset(-CHAMFER, mf.JoinType.Miter, 4.0)
    return None if low.is_empty() else low


def _plate3d(cs, d):
    """Platte aus ihrem Umriss; die erste Schicht auf Wunsch zurueckgesetzt (Stufe)."""
    tp = d['plate']
    low = _low_outline(cs, d)
    if low is not None:
        return low.extrude(CHAMFER + 0.01) + cs.extrude(tp - CHAMFER).translate((0, 0, CHAMFER))
    return cs.extrude(tp)


def _eye_boss(cs, d):
    """Oesen und ihr Fuss dicker als die Platte (cs = (Umriss, Verstaerkung) aus _with_eyes)"""
    tp = d['plate']
    if cs is None or tp >= EYE_H - 0.01:
        return []
    return [(cs[1] ^ cs[0]).extrude(EYE_H - tp + 0.02).translate((0, 0, tp - 0.02))]


def _first_layer(E):
    """Erste Schicht ringsum zuruecksetzen (gegen den Elefantenfuss), ohne dass eine duenne Schneide stehen bleibt:
    unterhalb von CHAMFER bleibt nur, was im eingerueckten Umriss der Unterseite liegt."""
    foot = E.slice(0.01).offset(-CHAMFER, mf.JoinType.Miter, 4.0)
    if foot.is_empty():
        return E
    return _union([E.trim_by_plane((0.0, 0.0, 1.0), CHAMFER), E ^ foot.extrude(CHAMFER + 0.01)])


FOOT_W = 0.7                        # Sockel am Rohrfuss: so viel breiter als das Rohr ...
FOOT_H = 1.0                        # ... und so hoch laeuft er am Rohr aus


def _feet(P, r, tp, both, cs):
    """Sockel, wo eine Rohr-Mittellinie durch die Plattenoberseite geht: Scheibe auf der Platte (r + FOOT_W), die
    zum Rohr hin kegelig auslaeuft. Der Fuss steht damit breit auf der Flaeche statt auf einer schmalen Kante."""
    P = np.asarray(P, float)
    out = []
    for Q in ((P, P[::-1]) if both else (P,)):
        i = next((k for k in range(len(Q) - 1) if Q[k][2] <= tp < Q[k + 1][2]), None)
        if i is None:
            continue
        t = (tp - Q[i][2]) / (Q[i + 1][2] - Q[i][2])
        f = Q[i] + (Q[i + 1] - Q[i]) * t
        j = next((k for k in range(i + 1, len(Q)) if Q[k][2] >= tp + FOOT_H), len(Q) - 1)
        disc = mf.CrossSection.circle(r + FOOT_W, _Q['sides']).translate((f[0], f[1])) ^ cs
        top = mf.CrossSection()
        while j > i and top.area() < 0.3 * r * r:                # oben: Rohrquerschnitt, soweit er ueber der Platte liegt
            top = mf.CrossSection.circle(r * 0.98, _Q['sides']).translate((Q[j][0], Q[j][1])) ^ cs
            j -= 1
        if disc.is_empty() or top.area() < 0.3 * r * r:
            continue
        out.append(mf.Manifold.batch_hull([disc.extrude(0.05).translate((0, 0, tp - 0.03)), top.extrude(0.05).translate((0, 0, Q[j + 1][2] - 0.05))]))
    return out


def _rot(P, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    P = np.asarray(P, dtype=np.float64)
    return np.c_[c * P[:, 0] - s * P[:, 1], s * P[:, 0] + c * P[:, 1], P[:, 2]]


# ---------------------------------------------------------------- HoneyCAD-Gewebe
# Anordnung (sechs Buegel mit Pfosten) nach "NASA Fabric Hexagons" von keeeal (CC BY), veraendert. Masse in mm bei Raster HEX_P, z ab
# Plattenunterseite, Draht an der Ecke bei 90 Grad; jeder Bogen durch drei Punkte seines Kreises. Seit 0.168.0 ist die Bogenform selbst
# gerechnet (build/t83/form.py): bei gleicher Verkettung, Laenge und Steilheit moeglichst viel Luft in Ruhe, gebogen, gedehnt und
# gestaucht - vorher lagen die Buegel nur 0,17 mm auseinander, gedruckt war das Gewebe zu steif.
HEX_P = 12.75
HEX_AP = 6.062                      # halbe Schluesselweite der Platte
HEX_B = ((-4.206, 2.457, 0.0), (-4.661, 5.525, 2.754), (-2.692, 6.846, 5.016))     # Buegel: vom Fuss nach aussen-oben
HEX_C = ((0.191, 3.248, 4.997), (0.061, 1.522, 2.586), (-1.200, 0.676, 0.0))       # Buegel: hinunter zur Plattenmitte
HEX_A = ((0.045, 5.854, 0.0), (0.128, 5.409, 2.143), (1.052, 4.601, 5.713))       # Pfosten: von der Ecke auf den Buegel


def hex_curves(d):
    """Mittellinien eines Drahts (Ecke bei 90 Grad) im Massstab des Glieds: (Buegel, Pfosten)"""
    k = d['size'] / HEX_P
    r = d['bar'] / 2.0
    sc = lambda pts: [tuple(k * c for c in p) for p in pts]   # noqa
    B, _t, tB = arc3(*sc(HEX_B), ext0=r + 0.6, tangents=True)
    C, tC, _t = arc3(*sc(HEX_C), ext1=r + 0.6, tangents=True)
    Tt = bend(B[-1], tB, C[0], tC)                               # Scheitel - trifft beide Boegen tangential
    hoop = np.concatenate([B, Tt[1:], C[1:]])
    a0, am, a1 = (np.array(q) for q in sc(HEX_A))
    j = int(np.argmin(np.linalg.norm(hoop - a1, axis=1)))        # der Pfosten endet GENAU auf der Mittellinie des Buegels
    best = hoop[j]
    for i in (j - 1, j):
        if 0 <= i < len(hoop) - 1:
            p, q = hoop[i], hoop[i + 1]
            t = max(0.0, min(1.0, float((a1 - p) @ (q - p)) / float((q - p) @ (q - p))))
            c = p + t * (q - p)
            if np.linalg.norm(c - a1) < np.linalg.norm(best - a1):
                best = c
    return hoop, arc3(a0, am, best, ext0=r + 0.4)


def _hex_star(post, r):
    """Stern statt eines Rings: Nabe in der Mitte, sechs Speichen zu den Koepfen der Pfosten. Er verbindet alle Buegel (gerechnet so
    zugfest wie der fruehere Ring) und traegt zur Mitte hin ab."""
    e = np.asarray(post[-1], dtype=np.float64)
    drop = 0.45 * r                                              # zur Mitte leicht fallend: die Nabe schaut nicht heraus
    c = np.array([0.0, 0.0, e[2] - drop])
    n = max(4, int(np.linalg.norm(e - c)))
    u = np.linspace(0.0, 1.0, n + 1)
    arm = tube(e + (c - e) * u[:, None], r * (1.0 + 0.25 * u ** 2), round0=True)
    sides = _Q['sides'] * 2
    hub = mf.Manifold.cylinder(c[2], 2.9 * r, 1.75 * r, sides)
    cap = mf.Manifold.sphere(1.9 * r, sides).scale((1.0, 1.0, 0.72)).translate(tuple(c))
    return [arm.rotate((0.0, 0.0, 60.0 * i)) for i in range(6)] + [hub, cap]


def _hex_plate2d(d):
    S = d['size']
    g = max(d['tol'], S * (1.0 - 2 * HEX_AP / HEX_P))            # Fuge zwischen den Platten (Vorlage 0,63 bei 12,75)
    Rc = (S - g) / math.sqrt(3.0)
    return mf.CrossSection([[(Rc * math.cos(math.radians(30 + 60 * i)), Rc * math.sin(math.radians(30 + 60 * i))) for i in range(6)]])


def plate_ref(d):
    """Plattendicke, fuer die Boegen, Fuesse und Nabe dieser Art gerechnet sind (Vorgabe der Art)."""
    return STYLE_DEF[d['style']]['plate']


def _on_plate(W, d, cs):
    """Boegen, Fuesse und Nabe (gerechnet fuer die Plattendicke plate_ref) auf die gewaehlte Platte setzen: alles wandert nur in der
    HOEHE (seit 0.166.1; vorher wuchs das Rastermass, bis die Boegen ueber die dickere Platte passten). Dicker: angehoben, was neben
    der Platte bis aufs Bett reicht, laeuft gerade hinunter. Duenner: abgesenkt und am Bett abgeschnitten. Der Abstand zweier Glieder
    kann dabei nur gleich bleiben oder wachsen - gleiche Hoehen behalten ihren Abstand, und der gerade Teil hat den Querschnitt am Bett.
    cs = Umriss der Platte: ist ihre erste Schicht zurueckgesetzt, schaut dort auch kein Rohrfuss heraus."""
    W = W.trim_by_plane((0.0, 0.0, 1.0), 0.0)
    up = d['plate'] - plate_ref(d)
    if up > 1e-6:
        W = _union([W.translate((0.0, 0.0, up)), W.slice(0.005).extrude(up + 0.01)])
    elif up < -1e-6:
        W = W.translate((0.0, 0.0, up)).trim_by_plane((0.0, 0.0, 1.0), 0.0)
    low = _low_outline(cs, d)
    if low is not None:
        W = _union([W.trim_by_plane((0.0, 0.0, 1.0), CHAMFER), W ^ low.extrude(CHAMFER + 0.01)])
    return W


def _hex_element(d, cs=None):
    r, tp = d['bar'] / 2.0, plate_ref(d)
    hoop, post = hex_curves(d)
    w = _union([tube(hoop, r), tube(post, r, round1=True)])
    base = _hex_plate2d(d)
    ft = _union(_feet(hoop, r, tp, True, base.offset(-0.05, mf.JoinType.Miter, 4.0)))          # Sockel nur am Buegel: am Pfosten laeuft der Buegel des Nachbarn vorbei
    wires = _union([w.rotate((0.0, 0.0, 60.0 * i)) for i in range(6)])
    base = _hex_plate2d(d)
    feet = _union([ft.rotate((0.0, 0.0, 60.0 * i)) for i in range(6)]) ^ base.extrude(tp + FOOT_H + 4 * r)   # Sockel nie ueber den Plattenrand
    # die Rohre laufen wie in der Vorlage neben der Plattenecke rund bis aufs Druckbett (bis 0.88.0 auf Hoehe der Platten-
    # oberseite flach abgeschnitten: von unten sichtbare Nasen und ein frei haengender Absatz 0,45 mm ueber dem Bett)
    parts = [_on_plate(_union([feet, wires] + _hex_star(post, r)), d, base), _plate3d(cs[0] if cs is not None else base, d)]
    parts += _eye_boss(cs, d)
    return _union(parts).trim_by_plane((0.0, 0.0, 1.0), 0.0)


# ---------------------------------------------------------------- Boegen: Dreieck und Bogenwabe
# Je Kante ein runder Bogen, im Rahmen der Kante (s laengs, n nach aussen, z hoch; Kantenmitte bei 0): Fuss auf der Platte, weitester
# Punkt ueber der Platte des Nachbarn, Rueckweg nach innen, Nabe. Der Nachbar hat denselben Bogen, um die Kantenmitte um 180 Grad
# gedreht - so greifen die zwei ineinander (Verschlingungszahl 1). P = Raster, fuer das die Punkte gerechnet sind (mm).
ARC = {'tri': dict(P=17.0, foot=(3.85, -2.91), out=(-0.16, 1.22, 5.40), back=(-1.52, -0.75, 7.00), hub=7.45, rn=0.85, flare=0.35, corner=1.6),
       'bogen': dict(P=15.0, foot=(2.78, -2.70), out=(0.26, 1.06, 4.80), back=(-1.83, -1.13, 8.45), hub=9.55, rn=1.10, flare=1.05, corner=1.2)}
ARC_FOOT = 1.2                      # Fuss des Bogens so viel dicker als das Rohr, laeuft nach oben aus


def arc_curve(d, rho):
    """Mittellinie eines Bogens im Rahmen seiner Kante (rho = Abstand Kante - Mitte der Zelle). -> Punkte (n, 3), Fuss -> Nabe"""
    q = ARC[d['style']]
    k = d['size'] / q['P']
    P = [(k * q['foot'][0], k * q['foot'][1], 0.0), tuple(k * c for c in q['out']), tuple(k * c for c in q['back']),
         (0.0, -rho, k * q['hub'])]                              # alle Boegen enden in EINEM Punkt auf der Achse der Nabe
    m = max(24, int(math.ceil(280.0 / math.degrees(_Q['dang']))) + 8)       # der Bogen dreht insgesamt um etwa 230 Grad
    return smooth_curve(P, m)


def _arc_plate2d(d, poly):
    rr = ARC[d['style']]['corner'] * d['size'] / ARC[d['style']]['P']
    return mf.CrossSection([[tuple(p) for p in poly]]).offset(-d['tol'] / 2.0 - rr, mf.JoinType.Miter, 4.0).offset(rr, mf.JoinType.Round, 2.0, 48)


def _arc_element(d, poly, cs=None):
    """Glied aus Platte, Nabe und einem Bogen je Kante (poly gegen den Uhrzeigersinn um die Mitte)."""
    q = ARC[d['style']]
    r, tp = d['bar'] / 2.0, plate_ref(d)
    n = len(poly)
    rho = abs(poly[0][0] * poly[1][1] - poly[0][1] * poly[1][0]) / math.hypot(poly[1][0] - poly[0][0], poly[1][1] - poly[0][1])
    K = arc_curve(d, rho)
    v = K[0] - K[1]
    K = np.concatenate([[K[0] + v / np.linalg.norm(v) * (1.3 * r + 0.3)], K])                    # Fuss durch die Platte verlaengert
    u = np.clip(K[:, 2] / (tp + 1.6 * d['bar']), 0.0, 1.0)
    T = tube(K, r * (ARC_FOOT + (1.0 - ARC_FOOT) * u), round1=True)
    parts = []
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        sx, sy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
        parts.append(T.transform([[sx, sy, 0.0, (a[0] + b[0]) / 2.0], [sy, -sx, 0.0, (a[1] + b[1]) / 2.0], [0.0, 0.0, 1.0, 0.0]]))
    zh, rn, sides = float(K[-1][2]), q['rn'] * d['bar'], _Q['sides'] * 2
    fl = min(q['flare'] * d['bar'], 0.45 * zh)                                                  # Nabe: unten breit, oben ein Trichter (45 Grad), der die Boegen stuetzt
    parts.append(mf.Manifold.cylinder(zh, rn * 1.35, rn, sides))
    parts.append(mf.Manifold.cylinder(fl, rn * 0.98, rn + fl * 0.98, sides).translate((0.0, 0.0, zh - fl)))
    parts.append(mf.Manifold.sphere(rn + fl, sides).scale((1.0, 1.0, min(1.0, 1.12 * r / (rn + fl)))).translate((0.0, 0.0, zh)))
    base = _arc_plate2d(d, poly)
    parts = [_on_plate(_union(parts), d, base), _plate3d(cs[0] if cs is not None else base, d)] + _eye_boss(cs, d)
    return _union(parts).trim_by_plane((0.0, 0.0, 1.0), 0.0)


# ---------------------------------------------------------------- Drachenschuppen / Ringe
DR_P = 10.5                         # Raster, auf das sich die kleinen Rundungen beziehen


def ring_dims(d):
    """Masse des Rings im eigenen Rahmen (u, w = Diagonalen des Rasters)."""
    S, b, c = d['size'], d['bar'], d['tol']
    k = S / DR_P
    P = S / math.sqrt(2.0)
    cw = 1.25 * b                                                # Breite des oberen Querstegs
    cross = d['style'] == 'dragon'
    hw = P - (cw / 2.0 if cross else b * 0.25) - c - 0.02        # halbe Ringbreite quer: die Eckpfosten der Nachbarn bleiben frei
    hu = (P - b / 2.0 - c - 0.02) if cross else hw - 0.4 * b    # laengs: der untere Quersteg des Nachbarn bleibt frei
    t1, t2 = 0.95 * b, 0.8 * b
    cz = max(1.0, c + 0.3)
    return dict(S=S, k=k, P=P, b=b, c=c, cw=cw, hw=hw, hu=hu, t1=t1, t2=t2, cz=cz, h=t1 + cz + t2, cross=cross)


def _rounded(cs, rho):
    """Aussen- und Innenecken eines Umrisses mit dem Radius rho runden."""
    return cs.offset(-rho, mf.JoinType.Round, 2.0, 24).offset(2 * rho, mf.JoinType.Round, 2.0, 24).offset(-rho, mf.JoinType.Round, 2.0, 24)


def _ring_element(d):
    q = ring_dims(d)
    b, hu, hw, t1, cz, h = q['b'], q['hu'], q['hw'], q['t1'], q['cz'], q['h']
    if hu - b < b * 0.6 or hw - b < b * 0.6:
        raise ChainError(T('Die Glieder sind für diese Stegdicke und Toleranz zu klein.'))
    z2 = t1 + cz
    rho = 0.3 * b
    sq = lambda x0, x1, y0, y1: mf.CrossSection.square((x1 - x0, y1 - y0)).translate((x0, y0))   # noqa
    low = sq(-hu, hu, hw - b, hw) + sq(-hu, hu, -hw, -hw + b)                           # unten: zwei Seiten laengs u
    high = sq(hu - b, hu, -hw, hw) + sq(-hu, -hu + b, -hw, hw)                          # oben: zwei Seiten laengs w
    posts = sq(hu - b, hu, hw - b, hw) + sq(hu - b, hu, -hw, -hw + b) + sq(-hu, -hu + b, hw - b, hw) + sq(-hu, -hu + b, -hw, -hw + b)
    if q['cross']:
        low = low + sq(-b / 2, b / 2, -(hw - b) - 0.05, hw - b + 0.05)                  # unterer Quersteg (laengs w)
        high = high + sq(-hu + 0.05, hu - 0.05, -q['cw'] / 2, q['cw'] / 2)             # oberer Quersteg (laengs u)
        posts = posts + sq(-b / 2, b / 2, -b / 2, b / 2)                                # Mittelpfosten
    if not q['cross']:                                           # Klassische Ringe (ohne Vorlage): schlicht, mit Dachschraege
        ramp = min(1.3 * q['k'], hw - b - 0.2)
        roof = mf.Manifold.batch_hull([_box(-hu - 1, hu + 1, -hw, hw, z2 - 0.01, z2), _box(-hu - 1, hu + 1, -(hw - ramp), hw - ramp, h - 0.01, h)])
        return _union([_rounded(low, rho).extrude(t1), _rounded(high, rho).extrude(h - z2).translate((0, 0, z2)) ^ roof,
                       _rounded(posts, rho * 0.8).extrude(z2 + 0.06)])
    rr = min(1.2 * q['k'], (h - z2) * 0.98, hw - b - 0.2)        # obere Aussenkanten an den Enden gerundet (Vorlage: Bogen R 1,2)
    prof = mf.CrossSection.square((2 * (hw - rr), h + 4.0 - rr)).translate((-(hw - rr), -4.0)).offset(rr, mf.JoinType.Round, 2.0, max(24, _Q['sides'] * 2))
    env = prof.extrude(2 * hu + 2.0).translate((0, 0, -hu - 1.0)).transform([[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])   # (w, z, u) -> (u, w, z)
    seg = max(24, _Q['sides'] * 2)
    rt = min(0.4 * q['k'], t1 * 0.4, b * 0.4)                    # untere Stege: aeussere Oberkanten gerundet (Vorlage R 0,4)
    top_env = mf.CrossSection.square((2 * (hw - rt), t1 + 4.0 - rt)).translate((-(hw - rt), -4.0)).offset(rt, mf.JoinType.Round, 2.0, seg)         .extrude(2 * hu + 2.0).translate((0, 0, -hu - 1.0)).transform([[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    parts = [_rounded(low, rho).extrude(t1) ^ top_env,
             _rounded(high, rho).extrude(h - z2).translate((0, 0, z2)) ^ env,
             _rounded(posts, rho * 0.8).extrude(z2 + 0.06)]
    T3 = [[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]                     # (w, z, u) -> (u, w, z)
    rh = min(0.6 * q['k'], cz - max(0.38 * q['k'], q['c'] + 0.08), hw - b - 0.3)   # Vouten unter den oberen Stegen an den Pfosten
    if rh > 0.1:                                                 # (Vorlage R 0,6; unter der Voute bleibt die Luft der Vorlage, 0,38)
        for sg in (1.0, -1.0):
            v = (mf.CrossSection.square((rh + 0.02, rh + 0.02)).translate((-rh, -rh))
                 - mf.CrossSection.circle(rh, max(24, _Q['sides'] * 2)).translate((-rh, -rh))).translate((hw - b + 0.01, z2 + 0.01))
            if sg < 0:
                v = v.mirror((1.0, 0.0))
            for su in (1.0, -1.0):
                parts.append(v.extrude(b * 0.94).translate((0, 0, su * (hu - b / 2) - b * 0.47)).transform(T3))
    if q['cross']:                                               # Kehle am Fuss des Mittelpfostens (Vorlage R 0,7): kein scharfer Absatz
        rf = min(0.7 * q['k'], cz + 0.0, hw - b - b / 2 - 0.3)
        if rf > 0.15:
            fil = mf.CrossSection.square((b + 2 * rf, rf + 0.02)).translate((-b / 2 - rf, t1 - 0.02))
            for sg in (1.0, -1.0):
                fil = fil - mf.CrossSection.circle(rf, max(24, _Q['sides'] * 2)).translate((sg * (b / 2 + rf), t1 + rf))
            parts.append(fil.extrude(b * 0.94).translate((0, 0, -b * 0.47)).transform([[0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]]))
    rb = min(1.0 * q['k'], t1 * 0.7, b * 0.66)                   # Stegenden: untere Aussenecke gerundet (Vorlage R 1 - die
    foot = mf.CrossSection.square((2 * (hu - rb), h + 8.0 - 2 * rb)).translate((-(hu - rb), rb)).offset(rb, mf.JoinType.Round, 2.0, seg)         .extrude(2 * hw + 2.0).translate((0, 0, -hw - 1.0)).transform([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0], [0.0, 1.0, 0.0, 0.0]])   # (u, z, t) -> (u, -t, z)
    return _union(parts) ^ foot                                  # Enden heben sich in einem Bogen vom Bett)


def scale_outline(d):
    """Umriss der Schuppe im Ringrahmen (u = Laengsachse, Spitze bei -u): Spitzbogen aus zwei Kreisboegen, hinten sanft schmaler."""
    P = ring_dims(d)['P']
    W, u0, tip, back, wb = 0.735 * P, 0.16 * P, 1.30 * P, 0.80 * P, 0.62 * P    # halbe Breite, dort, Spitze, hinteres Ende, Breite hinten
    L = u0 + tip
    R = (L * L + W * W) / (2.0 * W)                              # Kreis, der bei u0 laengs laeuft und durch die Spitze geht
    a1 = math.asin(L / R)
    half = [(u0 - R * math.sin(a), W - R + R * math.cos(a)) for a in np.linspace(a1, 0.0, 25)]
    half += [(u0 + (back - u0) * t, W - (W - wb) * t * t) for t in np.linspace(0.0, 1.0, 13)[1:]]
    half[0] = (half[0][0], 0.0)
    pts = half + [(u, -w) for u, w in reversed(half[1:])]
    cs = mf.CrossSection([pts])
    if cs.area() <= 0:
        cs = mf.CrossSection([pts[::-1]])
    rr = 0.055 * P                                               # Spitze und hintere Ecken gerundet
    return cs.offset(-rr, mf.JoinType.Round, 2.0, 48).offset(rr, mf.JoinType.Round, 2.0, 48)


def _scale(d, lift=0.0):
    """Schuppe mit Steg im Ringrahmen: sitzt hinten auf dem oberen Steg des Rings und steigt zur Spitze an. Oben ein Grat (zwei
    Dachflaechen), unten ein flacher Kiel; darunter ein Steg ueber dem Quersteg des Rings, vorn unter 45 Grad (druckt ohne Stuetzen)."""
    q = ring_dims(d)
    h, P = q['h'], q['P']
    a = math.tan(math.radians(d['tilt']))
    T0, W = d['plate'], 0.735 * P
    rim = min(0.9, 0.6 * T0)                                     # Dicke am Rand
    s_top, s_bot = 0.56 * (T0 - rim) / W, 0.44 * (T0 - rim) / W
    out = scale_outline(d)
    big = 6.0 * q['S'] + 40.0
    D = h + lift + 0.42 * T0 + a * q['hu']                       # Hoehe des Grats bei u = 0
    col = out.extrude(big).translate((0, 0, -5.0))
    for sw in (1.0, -1.0):
        n = np.array([a, sw * s_top, 1.0])
        ln = float(np.linalg.norm(n))
        col = col.trim_by_plane(tuple(-n / ln), -D / ln)
        n = np.array([a, -sw * s_bot, 1.0])
        ln = float(np.linalg.norm(n))
        col = col.trim_by_plane(tuple(n / ln), (D - T0) / ln)
    u1, tip = -0.15 * P, -1.30 * P                               # die Spitze laeuft duenn aus: oben etwas flacher, unten etwas steiler
    for top, part in ((True, 0.45), (False, 0.55)):
        a2 = a + (-1.0 if top else 1.0) * part * (T0 - rim) / (u1 - tip)
        z1 = D - a * u1 - (0.0 if top else T0)
        n = np.array([a2, 0.0, 1.0])
        ln = float(np.linalg.norm(n))
        col = col.trim_by_plane(tuple(-n / ln), -(z1 + a2 * u1) / ln) if top else col.trim_by_plane(tuple(n / ln), (z1 + a2 * u1) / ln)
    ca, sa = math.cos(math.radians(d['tilt'])), math.sin(math.radians(d['tilt']))
    rear = -(ca * q['hu'] - sa * h)                              # hinten senkrecht zur Schuppe, an der Aussenkante des oberen Stegs
    col = col.trim_by_plane((-ca, 0.0, sa), rear)
    x0 = -0.62 * q['hu']                                         # Steg: Vorderkante steigt unter 45 Grad nach vorn
    rib = [(q['hu'] + 2.0, h - 0.3), (q['hu'] + 2.0, h + big), (x0 - big, h + big), (x0, h - 0.3)]
    hw_r = q['cw'] / 2.0
    cr = mf.CrossSection([rib])
    if cr.area() <= 0:
        cr = mf.CrossSection([rib[::-1]])
    R = cr.extrude(2 * hw_r).translate((0, 0, -hw_r)).transform([[1.0, 0.0, 0.0, 0.0], [0.0, 0.0, -1.0, 0.0], [0.0, 1.0, 0.0, 0.0]])
    n = np.array([a, 0.0, 1.0])
    ln = float(np.linalg.norm(n))
    R = R.trim_by_plane(tuple(-n / ln), -(D - 0.35 * T0) / ln) ^ out.extrude(big).translate((0, 0, -5.0))
    return _union([col, R.trim_by_plane((-ca, 0.0, sa), rear)])


# ---------------------------------------------------------------- Merken (seit 0.191.0 an einer Stelle)
class Fehlt(Exception):
    """nur_gemerktes: dafuer muesste gerechnet werden"""


_MERK = {}                          # Art -> {Schluessel: Wert}, zuletzt Gebrauchtes hinten
_LAGE = dict(nur=False, spur=None)  # nur: nichts rechnen, lieber Fehlt; spur: alles Gebrauchte mitschreiben (Hilfsprozess)


def _merke(art, key, rechne, platz=300):
    m = _MERK.setdefault(art, {})
    if key in m:
        v = m.pop(key)
    elif _LAGE['nur']:
        raise Fehlt(art)
    else:
        v = rechne()
        while len(m) >= platz:
            m.pop(next(iter(m)))
    m[key] = v
    if _LAGE['spur'] is not None:
        _LAGE['spur'][art, key] = v
    return v


@contextlib.contextmanager
def nur_gemerktes():
    """Darin gilt nur, was schon gerechnet ist; fehlt etwas, kommt sofort die Ausnahme Fehlt"""
    _LAGE['nur'], vor = True, _LAGE['nur']
    try:
        yield
    finally:
        _LAGE['nur'] = vor


def _lift_key(d):
    return tuple(d[k] for k in ('size', 'tol', 'bar', 'plate', 'tilt'))


def _ring_keep(d, ring, offs):
    """Die Ringe der Nachbarn, ringsum um die Toleranz dicker (teuer, haengt aber nicht von der Schuppe ab: gemerkt). Ein Ring ist laengs
    und quer gleich: Ein Viertel wird dicker gemacht und dann gespiegelt (0.20 statt 0.66 s)."""
    def rechne():
        q = ring.trim_by_plane((0.0, 0.0, 1.0), 0.4 * ring_dims(d)['t1'])        # tiefer kommt keine Schuppe
        q = q.trim_by_plane((1.0, 0.0, 0.0), 0.0).trim_by_plane((0.0, 1.0, 0.0), 0.0)
        q = q.minkowski_sum(mf.Manifold.sphere(d['tol'] * 1.1, 12))
        q = q + q.mirror((1.0, 0.0, 0.0))
        q = q + q.mirror((0.0, 1.0, 0.0))
        return _union([q.translate((x, y, 0.0)) for x, y in offs])
    return _merke('keep', tuple(d[k] for k in ('size', 'tol', 'bar')), rechne, 60)


def _dragon_element(d):
    """Ring + Schuppe; die Schuppe wird so weit angehoben, dass sie von den Ringen der Nachbarn frei bleibt."""
    key, gem = _lift_key(d), _MERK.get('lift', {})
    base = _ring_element(d)
    P = ring_dims(d)['P']
    offs = [(P, P), (P, -P), (-P, P), (-P, -P), (2 * P, 0.0), (-2 * P, 0.0), (0.0, 2 * P), (0.0, -2 * P)]
    # An der Unterseite wird weggenommen, was dem Ring eines Nachbarn naeher als die Toleranz kaeme (statt die ganze Schuppe
    # anzuheben). Angehoben wird nur noch, wenn danach etwas fehlt.
    keep_out = _ring_keep(d, base, offs[:4])
    lift = gem.get(key, 0.0)
    for _ in range(8):
        E = _union([base, _scale(d, lift) - keep_out])
        if key in gem:
            break
        g = min(E.min_gap(E.translate((o[0], o[1], 0.0)), d['tol'] * 2.0 + 0.5) for o in offs)
        if g >= d['tol'] * 0.985:
            break
        lift += (d['tol'] - g) * 1.15 + 0.03
    _merke('lift', key, lambda: lift)
    return E


# ---------------------------------------------------------------- Gitter
def pitch(style, d):
    S = d['size']
    if style in ('hex', 'bogen'):
        return S, S * math.sqrt(3.0) / 2.0
    if style in RINGLIKE:
        return S, S
    return S / 2.0, S * math.sqrt(3.0) / 2.0


def _cell(style, d, i, j):
    """Zelle (i, j) -> (Art, Mitte, Ecken um die Mitte gegen den Uhrzeigersinn)"""
    S = d['size']
    if style in ('hex', 'bogen'):
        R = S / math.sqrt(3.0)
        return 0, (S * (i + 0.5 * (j % 2)), j * S * math.sqrt(3.0) / 2.0), \
            [(R * math.cos(math.radians(30 + 60 * k)), R * math.sin(math.radians(30 + 60 * k))) for k in range(6)]
    if style in RINGLIKE:
        h = S / 2.0
        return 0, (i * S, j * S), [(-h, -h), (h, -h), (h, h), (-h, h)]
    a, h = S, S * math.sqrt(3.0) / 2.0
    x0, y0 = i * a / 2.0, j * h
    if (i + j) % 2 == 0:
        c = (x0 + a / 2.0, y0 + h / 3.0)
        pts = [(x0, y0), (x0 + a, y0), (x0 + a / 2.0, y0 + h)]
        return 0, c, [(p[0] - c[0], p[1] - c[1]) for p in pts]
    c = (x0 + a / 2.0, y0 + 2.0 * h / 3.0)
    pts = [(x0 + a / 2.0, y0), (x0 + a, y0 + h), (x0, y0 + h)]
    return 1, c, [(p[0] - c[0], p[1] - c[1]) for p in pts]


def _inside(shape, p, c0, W):
    x, y = p[0] - c0[0], p[1] - c0[1]
    e = 1e-6 * max(1.0, W)
    if shape == 'circle':
        return math.hypot(x, y) <= W / 2.0 + e
    if shape == 'hex':
        r = W / 2.0 * math.sqrt(3.0) / 2.0
        return all(x * math.cos(math.radians(a)) + y * math.sin(math.radians(a)) <= r + e for a in (30, 90, 150, 210, 270, 330))
    if shape == 'tri':
        r = W * math.sqrt(3.0) / 6.0
        return all(x * math.cos(math.radians(a)) + y * math.sin(math.radians(a)) <= r + e for a in (30, 150, 270))
    return True


def cells_of(d):
    """Die Zellen des Geflechts: Liste von dict(kind, c, poly, ij)."""
    st, sh = d['style'], d['shape']
    nx, ny = d['nx'], (d['nx'] if sh != 'rect' else d['ny'])
    out = []
    tri = st == 'tri'

    def add(i, j):
        r = _cell(st, d, i, j)
        out.append(dict(kind=r[0], c=r[1], poly=r[2], ij=(i, j)))
    if sh in ('rect', 'square'):
        for j in range(ny):
            for i in range(nx):
                add(i, j)
    elif sh == 'tri' and tri:
        for j in range(nx):
            for i in range(j, 2 * nx - 1 - j):
                add(i, j)
    else:
        px, _py = pitch(st, d)
        n = nx
        m = n + 3
        if tri:
            W = n * 2 * px
            rng_i, rng_j = range(-2 * m, 2 * m + 1), range(-m, m + 1)
        else:
            W = (n - 1) * px + 0.02 * px if sh != 'tri' else n * px
            if sh == 'hex':
                W *= 2.0 / math.sqrt(3.0)
            rng_i, rng_j = range(-m, m + 1), range(-m, m + 1)
        for j in rng_j:
            for i in rng_i:
                r = _cell(st, d, i, j)
                if _inside(sh, r[1], (0.0, 0.0), W):
                    out.append(dict(kind=r[0], c=r[1], poly=r[2], ij=(i, j)))
    if not out:
        raise ChainError(T('Das Geflecht wäre leer.'))
    if len(out) > MAX_LINKS:
        raise ChainError(T('Das sind %d Glieder - höchstens %d. Bitte die Anzahl kleiner wählen.') % (len(out), MAX_LINKS))
    return out


def _neighbours(cells):
    """Nachbarn ueber gemeinsame Kanten: nb[i][k] = Nummer der Zelle an Kante k von Zelle i oder -1."""
    key = lambda x, y: (int(round(x * 200)), int(round(y * 200)))   # noqa
    nb = [[-1] * len(c['poly']) for c in cells]
    seen = {}
    for i, c in enumerate(cells):
        P = c['poly']
        for k in range(len(P)):
            a, b = P[k], P[(k + 1) % len(P)]
            q = key(c['c'][0] + (a[0] + b[0]) / 2.0, c['c'][1] + (a[1] + b[1]) / 2.0)
            if q in seen:
                j, kj = seen[q]
                nb[i][k], nb[j][kj] = j, i
            else:
                seen[q] = (i, k)
    return nb


def _largest(cells, nb):
    """Nur das groesste zusammenhaengende Stueck behalten (lose Glieder am Rand fallen weg)."""
    n = len(cells)
    comp = [-1] * n
    sizes = []
    for s in range(n):
        if comp[s] >= 0:
            continue
        stack, cnt = [s], 0
        comp[s] = len(sizes)
        while stack:
            u = stack.pop()
            cnt += 1
            for v in nb[u]:
                if v >= 0 and comp[v] < 0:
                    comp[v] = len(sizes)
                    stack.append(v)
        sizes.append(cnt)
    if len(sizes) == 1:
        return cells, nb, 0
    best = max(range(len(sizes)), key=lambda q: sizes[q])
    keep = [i for i in range(n) if comp[i] == best]
    new = {o: k for k, o in enumerate(keep)}
    return ([cells[i] for i in keep], [[new.get(v, -1) if v >= 0 else -1 for v in nb[i]] for i in keep], n - len(keep))


# ---------------------------------------------------------------- Glied, Abstand, Mindestgroesse
def element(d, kind=0, poly=None, cs=None):
    """Ein Glied um seine Mitte (Unterseite z = 0), in der Feinheit d['fine']."""
    st = d['style']
    set_quality(d.get('fine', 2))
    if st == 'hex':
        return _hex_element(d, cs)
    if st == 'dragon':
        return _dragon_element(d).rotate((0.0, 0.0, 45.0))
    if st == 'rings':
        return _ring_element(d).rotate((0.0, 0.0, 45.0))
    if poly is None:
        poly = _cell(st, d, 0 if kind == 0 else 1, 0)[2]
    return _arc_element(d, poly, cs)


def _key(d):
    return tuple(d[k] for k in ('style', 'size', 'tol', 'bar', 'plate', 'tilt', 'chamfer'))


def _glied(d, kind=0, poly=None, augen=()):
    """element, gemerkt; augen: Kanten mit Oesen"""
    def rechne():
        cs = None
        if augen:
            base = _hex_plate2d(d) if d['style'] == 'hex' else _arc_plate2d(d, poly)
            cs = _with_eyes(d, base, poly, augen)
        return element(d, kind, poly, cs)
    return _merke('glied', _key(d) + (d['fine'], kind, augen) + ((d['conn_d'],) if augen else ()), rechne, 60)


def _paare(d):
    """Ein Glied und alle Glieder in seiner Naehe -> [(Glied, Nachbar an seinem Platz)]"""
    st, S = d['style'], d['size']
    if st == 'tri':
        E = (_glied(d, 0), _glied(d, 1))
        c0 = _cell(st, d, 0, 0)[1]
        out = []
        for j in range(-2, 3):
            for i in range(-4, 5):
                kd, c, _p = _cell(st, d, i, j)
                dx, dy = c[0] - c0[0], c[1] - c0[1]
                if (i, j) != (0, 0) and math.hypot(dx, dy) < 1.25 * S:
                    out.append((E[0], E[kd].translate((dx, dy, 0.0))))
        return out
    E = _glied(d)
    if st in RINGLIKE:
        offs = [(S, 0.0), (0.0, S), (S, S), (S, -S), (2 * S, 0.0), (0.0, 2 * S)]
    else:
        offs = [(S, 0.0), (S / 2.0, S * math.sqrt(3.0) / 2.0), (-S / 2.0, S * math.sqrt(3.0) / 2.0)]
    return [(E, E.translate((x, y, 0.0))) for x, y in offs]


def measured_gap(d, fine=2):
    """Kleinster Abstand zwischen einem Glied und allen Gliedern in seiner Naehe (gemessen). None, wenn es sich nicht bauen laesst."""
    d = norm(d)
    d['fine'] = fine                                            # gemessen wird immer in derselben Feinheit (0 = nur zum schnellen Suchen)

    def rechne():
        try:
            P = _paare(d)
        except ChainError:
            return None
        w, weit = d['tol'] * 1.2, d['tol'] * 3.0 + 1.0
        while True:                                             # erst ganz nah suchen, sonst doppelt so weit: die Suchweite kostet
            g = min(a.min_gap(b, w) for a, b in P)              # am meisten (Dreieck-Gewebe 14 statt 183 ms)
            if g < w or w >= weit:
                return g
            w = min(weit, 2.0 * w)
    return _merke('gap', _key(d) + (fine,), rechne, 400)


def fits(d, quick=False):
    """Bleibt ueberall die Toleranz? quick: schnelle Naeherung zum Suchen (grobe Rohre; Schuppen und Ringe nur je unter sich)."""
    d = norm(d)
    d['fine'] = 0 if quick else 2
    eng = lambda P: any(a.min_gap(b, d['tol']) < d['tol'] * 0.97 for a, b in P)   # noqa

    def rechne():
        try:
            if d['style'] == 'dragon':
                p = ring_dims(d)['P']
                for E in (_ring_element(d), _scale(d)) if quick else (_ring_element(d),):      # (genau: schon die Ringe allein zu nah?)
                    if eng([(E, E.translate((x * p, y * p, 0.0))) for x, y in ((1, 1), (1, -1), (2, 0), (0, 2))]):
                        return False
                if quick:
                    return True
            return not eng(_paare(d))
        except ChainError:
            return False
    return _merke('passt', _key(d) + (quick,), rechne, 400)


SIZE_STEP = 0.25
# Faustregel fuer die Suche nach dem kleinsten Rastermass, in Schritten: a + b * Toleranz + c * Rohrdicke. Nur ein Startwert, gemessen wird immer
RASTER = {'hex': (5, 30, 26), 'tri': (12, 25, 24), 'bogen': (7, 24, 26), 'rings': (1, 17, 19), 'dragon': (8, 15, 16)}


def _schwelle(at, n, lo, hi, schritt=1):
    """Das kleinste n aus lo..hi mit at(n) (keins: hi + 1). at wechselt einmal von nein auf ja; gesucht wird von n aus in wachsenden
    Schritten, dann durch Halbieren. Stimmt die Vermutung n, sind es zwei Messungen."""
    a, b, s = lo - 1, hi + 1, schritt                            # at(a) gilt nicht, at(b) gilt
    n = max(lo, min(hi, n))
    while b - a > 1:
        if at(n):
            b = n
        else:
            a = n
        n = max(lo, b - s) if a < lo else min(hi, a + s) if b > hi else (a + b) // 2
        s *= 2
    return b


def _nachbar(art, key, gewicht, weit):
    """Gemerktes Ergebnis der aehnlichsten Einstellungen (am Regler: die vorige Stellung) -> (Schluessel, Wert) oder None"""
    def ab(k):
        return sum(g * abs(x - y) for g, x, y in zip(gewicht, k[2:], key[2:]))
    nah = min(((ab(k), k, v) for k, v in _MERK.get(art, {}).items() if k[:2] == key[:2] and v is not None), key=lambda q: q[0], default=None)
    return nah[1:] if nah is not None and nah[0] <= weit else None


def min_size(d):
    """Kleinste Gliedgroesse (auf 0,25 mm), bei der ueberall mindestens die Toleranz Luft bleibt. None: geht nicht."""
    d = norm(d)
    if d['style'] in PLATED:                                     # die Plattendicke aendert nur die Hoehe (_on_plate), nie das Raster
        d['plate'] = plate_ref(d)
    key = tuple(d[k] for k in ('style', 'chamfer', 'tol', 'bar', 'plate', 'tilt'))

    def rechne():
        lo, hi = int(round(SIZE_MIN / SIZE_STEP)), int(round(SIZE_MAX / SIZE_STEP))
        at = lambda n, quick: fits(dict(d, size=n * SIZE_STEP), quick)   # noqa
        a, b, c = RASTER[d['style']]
        nah = _nachbar('min', key, (b, c, 4.0, 1.0), 12.0)
        if nah is not None:                                      # um den Unterschied verschoben, gleich am genauen Glied
            n = int(round(nah[1] / SIZE_STEP + b * (d['tol'] - nah[0][2]) + c * (d['bar'] - nah[0][3])))
        else:                                                    # der Abstand waechst mit der Groesse: erst mit groben Rohren suchen
            n = _schwelle(lambda n: at(n, True), int(a + b * d['tol'] + c * d['bar']), lo, hi)
        n = _schwelle(lambda n: at(n, False), n, lo, hi)
        return n * SIZE_STEP if n <= hi else None
    return _merke('min', key, rechne)


def max_plate(d):
    """Dickste Platte bzw. Schuppe, die in DIESES Raster passt. Unter einer Platte ist immer Platz; Schuppen liegen uebereinander
    und stossen irgendwann an die naechste Reihe (haengt an Raster und Neigung)."""
    d = norm(d)
    if d['style'] != 'dragon':
        return PLATE_MAX
    key = tuple(d[k] for k in ('style', 'chamfer', 'tol', 'bar', 'size', 'tilt'))

    def rechne():
        lo, hi = int(round(PLATE_MIN * 20)), int(round(PLATE_MAX * 20))          # in Schritten von 0,05 mm
        eng = lambda n, genau: not fits(dict(d, plate=n / 20.0), True) or (genau and not fits(dict(d, plate=n / 20.0)))   # noqa
        nah = _nachbar('max', key, (10.0, 5.0, 4.0, 1.0), 6.0)
        n = int(round(nah[1] * 20)) + 1 if nah is not None else _schwelle(lambda n: eng(n, False), hi, lo + 1, hi, 56)
        return (_schwelle(lambda n: eng(n, True), n - 1, lo + 1, hi) - 1) / 20.0
    return _merke('max', key, rechne)


# ---------------------------------------------------------------- Oesen
def _eye(d):
    ro = d['conn_d'] / 2.0 + max(1.2, d['bar'])
    return ro, ro * 0.7


def _eyes(d, cells, nb):
    """Oesen an freien Kanten des Rands: {Zelle: [Kanten]} - nur wo sie niemandem in die Quere kommen."""
    ro, cx = _eye(d)
    g = d['tol']
    cand = []
    for i, c in enumerate(cells):
        P = c['poly']
        for k, v in enumerate(nb[i]):
            if v >= 0:
                continue
            a, b = P[k], P[(k + 1) % len(P)]
            ex, ey = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(ex, ey)
            if ln < 2 * ro * 0.9:
                continue
            ex, ey = ex / ln, ey / ln
            cand.append((i, k, (c['c'][0] + (a[0] + b[0]) / 2.0 + ey * cx, c['c'][1] + (a[1] + b[1]) / 2.0 - ex * cx)))
    if not cand:
        return {}
    mx = sum(q[2][0] for q in cand) / len(cand)
    my = sum(q[2][1] for q in cand) / len(cand)
    cand = sorted((math.atan2(q[2][1] - my, q[2][0] - mx), q[0], q[1], q[2]) for q in cand)
    out, placed = {}, []
    reach = 2.0 * d['size'] + 2 * ro

    def seg_dist(p, a, b):
        vx, vy = b[0] - a[0], b[1] - a[1]
        t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / max(1e-12, vx * vx + vy * vy)))
        return math.hypot(p[0] - a[0] - t * vx, p[1] - a[1] - t * vy)
    last, n = None, 0
    for _a, i, k, p in cand:
        if i == last or any(math.hypot(p[0] - q[0], p[1] - q[1]) < 2 * ro + g for q in placed):
            continue
        ok = True
        for j, c in enumerate(cells):
            if j == i or math.hypot(c['c'][0] - p[0], c['c'][1] - p[1]) > reach:
                continue
            P = c['poly']
            if any(seg_dist(p, (c['c'][0] + P[e][0], c['c'][1] + P[e][1]),
                            (c['c'][0] + P[(e + 1) % len(P)][0], c['c'][1] + P[(e + 1) % len(P)][1])) < ro + g for e in range(len(P))):
                ok = False
                break
        if not ok:
            continue
        last = i
        n += 1
        if (n - 1) % d['conn_every']:
            continue
        out.setdefault(i, []).append(k)
        placed.append(p)
    return out


EYE_H = 1.2                         # Oese mindestens so dick (die Sechseckplatte ist duenner)
EYE_FIL = 0.8                       # Ausrundung der Kehle zwischen Platte und Oese


def _with_eyes(d, cs, poly, edges):
    """Platte mit Oesen. -> (Umriss, Verstaerkung): jede Oese sitzt auf einem breiten Fuss (Tangenten vom Ring zur
    Plattenkante, Kehlen ausgerundet); die Verstaerkung ist der Bereich, der auf EYE_H aufgedickt wird."""
    ro, cx = _eye(d)
    feet, holes = [], []
    for k in edges:
        a, b = poly[k], poly[(k + 1) % len(poly)]
        ex, ey = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(ex, ey)
        ex, ey = ex / ln, ey / ln
        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        p = (mx + ey * cx, my - ex * cx)
        w = max(ro * 0.75, min(ln / 2.0 - 1.0 - d['tol'], 1.6 * ro))        # halbe Fussbreite an der Kante
        q = [(mx + ex * t - ey * 0.5, my + ey * t + ex * 0.5) for t in (-w, w)]   # 0,5 in der Platte
        feet.append(mf.CrossSection.batch_hull([mf.CrossSection.circle(ro, SEG).translate(p), mf.CrossSection([q + [(mx - ey * 0.6, my + ex * 0.6)]])]))
        holes.append(mf.CrossSection.circle(d['conn_d'] / 2.0, SEG).translate(p))
    foot = feet[0]
    for f in feet[1:]:
        foot = foot + f
    cs = (cs + foot).offset(EYE_FIL, mf.JoinType.Round, 2.0, 48).offset(-EYE_FIL, mf.JoinType.Round, 2.0, 48)
    for h in holes:
        cs = cs - h
        foot = foot - h
    return cs, foot


# ---------------------------------------------------------------- Aufbau
_LAST = {}


def _stufen(d, baue):
    """baue(d) in der gewaehlten Feinheit; waere es zu gross (MAX_TRIS), eine Stufe groeber. -> (Feinheit, Ergebnis)"""
    for fine in range(d['fine'], -1, -1):
        try:
            return fine, baue(dict(d, fine=fine))
        except _TooBig:
            pass
    raise ChainError(T('Das Geflecht hätte über %d Dreiecke. Bitte die Anzahl der Glieder kleiner wählen.') % MAX_TRIS)


def build(defn=None, check=True):
    """Das Geflecht aufbauen. -> dict(netz (Ecken, Dreiecke), mesh, bodies, count, links, size, notes, defn, dropped, eyes, gap, height, fine_used)
    Waere es in der gewaehlten Feinheit zu gross (MAX_TRIS), wird die Feinheit von selbst gesenkt (Hinweis)."""
    d = norm(defn)
    key = (json.dumps(d, sort_keys=True), bool(check))
    if _LAST.get('key') == key:                                  # Vorschau und Entwurf fragen dasselbe nacheinander ab
        return _LAST['res']
    fine, res = _stufen(d, lambda q: _build(q, check))
    res['defn'] = d
    res['fine_used'] = fine
    if fine < d['fine']:
        res['notes'].append(T('Für so viele Glieder wurde die Feinheit auf „%s“ gesenkt (%s Dreiecke).')
                            % (T(dict(FINES)[fine]), '{:,}'.format(len(res['netz'][1])).replace(',', '\u00a0')))
    _LAST.clear()
    _LAST.update(key=key, res=res)
    return res


class _TooBig(Exception):
    pass


def _teile(d, check):
    """Zellen und ihre Glieder -> dict(cells, bau {Zelle: Glied}, links, dropped, eyes, gap, lift, notes)"""
    st = d['style']
    if check:
        if not fits(d):
            need = min_size(d)
            raise ChainError(T('Die Glieder sind für diese Stegdicke und Toleranz zu klein. Mindestens %s mm (oder Stege dünner / '
                               'Toleranz kleiner wählen).') % (('%g' % need) if need else '?'))
    cells = cells_of(d)
    nb = _neighbours(cells)
    cells, nb, dropped = _largest(cells, nb)
    notes = []
    if dropped:
        notes.append(T('%d lose Glieder am Rand weggelassen.') % dropped)
    if len(cells) < 2:
        notes.append(T('Nur ein Glied - für ein Geflecht die Anzahl erhöhen.'))
    links = sum(1 for row in nb for v in row if v >= 0) // 2
    eye_at = _eyes(d, cells, nb) if (d['conn'] == 'eye' and st in PLATED) else {}
    eyes = sum(len(v) for v in eye_at.values())
    bau, arten = [], {}
    for i, c in enumerate(cells):
        key = (c['kind'], tuple(sorted(eye_at.get(i, ()))))
        M = arten.get(key)
        if M is None:
            M = arten[key] = _glied(d, c['kind'], c['poly'], key[1])
            if M.num_tri() * len(cells) > MAX_TRIS:
                raise _TooBig()
        bau.append(M)
    gap = measured_gap(d) if check else None
    if st == 'dragon' and check:
        lift = _merke('lift', _lift_key(d), lambda: 0.0)         # (steht fest, sobald es das Glied gibt)
        if lift > 0.05:
            notes.append(T('Schuppen um %s mm angehoben, damit sie von den Ringen der Nachbarn frei bleiben.') % ('%.1f' % lift))
    return dict(cells=cells, bau=bau, links=links, dropped=dropped, eyes=eyes, gap=gap, notes=notes)


class _Geflecht(dict):
    """Ergebnis von build. Fenster und Entwurf nehmen die Felder (netz); die Koerper (bodies: jedes Glied an seinem Platz, mesh: alle in
    einem) entstehen erst, wenn jemand danach fragt - bei 240 Gliedern dauert das 1 s."""

    def __missing__(self, k):
        if k == 'bodies':
            self[k] = [M.translate((x, y, 0.0)) for M, (x, y) in self['bau']]
        elif k == 'mesh':
            self[k] = mf.Manifold.compose(self['bodies']).translate(self['weg'])
        else:
            raise KeyError(k)
        return self[k]


def _build(d, check):
    t = _teile(d, check)
    N, V, F, n = {}, [], [], 0
    for M, c in zip(t['bau'], t['cells']):                       # jedes Glied einmal als Felder, dann an jeden Platz
        if id(M) not in N:
            m = M.to_mesh64()
            N[id(M)] = np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts).astype(np.int32)
        v, f = N[id(M)]
        V.append(v + (c['c'][0], c['c'][1], 0.0))
        F.append(f + n)
        n += len(v)
    V, F = np.concatenate(V), np.concatenate(F)
    lo, hi = V.min(0), V.max(0)
    weg = (-(lo[0] + hi[0]) / 2.0, -(lo[1] + hi[1]) / 2.0, -lo[2])
    V += weg
    size = tuple(float(x) for x in hi - lo)
    return _Geflecht(netz=(V, F), bau=[(M, c['c']) for M, c in zip(t['bau'], t['cells'])], weg=weg, count=len(t['bau']), links=t['links'], size=size,
                     notes=t['notes'], defn=d, dropped=t['dropped'], eyes=t['eyes'], gap=t['gap'], height=size[2])


# ---------------------------------------------------------------- fuer das Fenster (hc.chainmode)
FORM = ('style', 'size', 'tol', 'bar', 'plate', 'tilt', 'chamfer')      # davon haengt ab, ob die Glieder ineinander passen


def aendern(d, key, value):
    """Eine Einstellung aendern, noch ohne die Folgen fuer das Rastermass"""
    d = dict(d)
    if key == 'style' and value != d['style'] and value in STYLE_DEF:
        eigen = d['color'] if d['color'] != STYLE_DEF[d['style']]['color'] else None      # eine selbst gewaehlte Farbe bleibt
        d.update(STYLE_DEF[value], tilt=DEFAULT['tilt'])         # Mass, Dicken und Toleranz der neuen Art
        d['color'] = eigen or d['color']
    d[key] = value
    return norm(d)


def folgen(d, want, schritte=()):
    """Aenderungen [(Schluessel, Wert)] der Reihe nach, mit den Folgen. -> dict(d, want, need, top): Einstellungen, gewuenschtes und
    kleinstes Rastermass, dickste Platte.
    Rastermass (seit 0.166.1): es bleibt, was eingestellt ist. Nur wenn Rohr, Toleranz oder Neigung sonst nicht hineinpassen, waechst es
    so weit wie noetig - und geht beim Zurueckstellen wieder auf den Wunsch zurueck."""
    for key, value in schritte:
        vor, d = d, aendern(d, key, value)
        if key in ('style', 'size'):
            want = d['size']
        if key in FORM:
            if key == 'plate':                                   # eine dickere Platte aendert das Raster nie; Schuppen haben eine Grenze
                d['size'] = vor['size']
                d['plate'] = min(d['plate'], max_plate(d))
            need = min_size(d)
            if need is not None:
                d['size'] = max(want, need)
    return dict(d=d, want=want, need=min_size(d), top=max_plate(d))


def auftrag(d, want, schritte):
    """Im Hilfsprozess (hc.rechner): alles rechnen, was folgen und build danach brauchen -> Liste fuer uebernimm"""
    _LAGE['spur'] = spur = {}
    try:
        _stufen(folgen(d, want, schritte)['d'], lambda q: _teile(q, True))
    except ChainError:                                           # (die Meldung entsteht im Fenster noch einmal)
        pass
    finally:
        _LAGE['spur'] = None
    return [(art, key, v) for (art, key), v in spur.items() if art != 'keep']      # (den dicken Ring braucht nur, wer Glieder baut)


def uebernimm(liste):
    for art, key, v in liste:
        _merke(art, key, lambda: v)


def gap_of(bodies, search):
    """Kleinster Abstand zwischen zwei verschiedenen Gliedern (hoechstens search)."""
    best = search
    bbs = [b.bounding_box() for b in bodies]
    for i in range(len(bodies)):
        for j in range(i + 1, len(bodies)):
            a, b = bbs[i], bbs[j]
            if any(a[q] > b[q + 3] + best or b[q] > a[q + 3] + best for q in range(3)):
                continue
            best = min(best, bodies[i].min_gap(bodies[j], best))
    return best


# ---------------------------------------------------------------- Objekt
def make_obj(defn=None, name='Kettengeflecht', check=True):
    """Das Geflecht als EIN Netz-Objekt (alle Glieder lose darin), Unterseite auf z = 0, Mitte bei x = y = 0.
    check=False (nur fuer das Kachelbild): ohne die Messung der Mindestgroesse - dieselbe Form, aber viel schneller."""
    from . import scene as sc
    res = build(defn or DEFAULT, check)
    o = sc.mesh_from_array(res['netz'], res['defn']['color'], name)
    o.params = dict(o.params or {}, chain=json.dumps(res['defn']))   # als Text: Parameter muessen als Schluessel taugen
    o.pos = [0.0, 0.0, o.size[2] / 2.0]
    o.touch()
    return o, res


def is_chain(o):
    return o is not None and getattr(o, 'kind', None) == 'mesh' and isinstance((o.params or {}).get('chain'), str)


def get(o):
    try:
        return norm(json.loads(o.params['chain']))
    except Exception:   # noqa
        return norm(None)


# ---------------------------------------------------------------- Material-Hinweise (Info-Fenster)
# Erfahrungswerte fuer in einem Stueck gedruckte Geflechte (FDM, Duese 0,4 mm; Harz: MSLA). Keine Messwerte, ohne Gewaehr.
MATERIALS = [
    ('PLA', 'Einfach zu drucken, saubere Brücken und Überhänge - die beste Wahl für den ersten Versuch.',
     'Steif und formtreu, die Glieder bewegen sich frei.',
     'Hält Zug gut aus, bricht aber spröde: dünne Stege knicken bei Schlag oder starkem Verdrehen.',
     'Wird ab etwa 55-60 °C weich (Auto, Sonne): verzieht sich dann bleibend.'),
    ('PLA+ / PLA zäh', 'Druckt wie PLA.', 'Wie PLA, etwas nachgiebiger.',
     'Deutlich zäher als PLA: Stege brechen später. Gut für Schmuck, Fidget und Kostümteile.',
     'Wärme wie PLA.'),
    ('PETG', 'Zieht Fäden und klebt leichter zusammen: Toleranz 0.1-0.2 mm größer wählen, gut kühlen.',
     'Etwas weicher, federt statt zu brechen.',
     'Zäh und reißfest - die haltbarste einfache Wahl für tragbare Teile und Dauerbelastung.',
     'Formstabil bis etwa 70-75 °C, wetterfest.'),
    ('ABS / ASA', 'Braucht geschlossenen Bauraum; die erste Schicht verzieht sich gern (große Flächen aus vielen kleinen Platten '
     'sind aber gutmütig). Brücken hängen eher durch: Stege nicht zu lang.',
     'Steif, leicht.', 'Zäh, schlagfest; ASA zusätzlich UV-beständig für draußen.',
     'Formstabil bis etwa 95 °C.'),
    ('TPU (weich)', 'Schwierig: Fäden, weiche Brücken. Toleranz mindestens 0.6-0.8 mm, langsam drucken.',
     'Jedes Glied gibt selbst nach: fühlt sich wie Stoff oder Gummi an.',
     'Reißt praktisch nicht, Stege dehnen sich. Sehr angenehm zu tragen (Cosplay).',
     'Bleibt weich, verformt sich unter Dauerlast.'),
    ('Nylon (PA)', 'Muss trocken sein, verzieht sich; für Geübte.',
     'Zäh-elastisch, gleitet gut: die Glieder laufen leicht.',
     'Am belastbarsten und abriebfest - für echte Dauerbelastung.',
     'Nimmt Feuchtigkeit auf und wird dann weicher.'),
    ('Harz (Resin)', 'Sehr feine Glieder möglich; hier liegen die Platten nicht auf dem Bett: schräg stellen und stützen, '
     'Toleranz 0.3-0.4 mm, gut auswaschen (sonst verkleben die Gelenke).',
     'Standardharz ist hart und formtreu.',
     'Standardharz ist spröde: Stege brechen leicht. Zähes ("ABS-like", "tough") oder flexibles Harz nehmen.',
     'Altert im Sonnenlicht, wird mit der Zeit spröder.'),
]
MATERIAL_HEAD = ('Material', 'Druck', 'Verformung', 'Belastbarkeit', 'Wärme / Alterung')
MATERIAL_NOTES = [
    'Die Angaben sind Erfahrungswerte für dünne Stege (1-1.5 mm), keine Messwerte. Ein kleines Probestück (3 × 3 Glieder) '
    'vor dem großen Druck zeigt, ob Toleranz und Material zusammenpassen.',
    'Die Stege reißen zuerst zwischen den Schichten. Dickere Stege, etwas höhere Düsentemperatur und weniger Lüfter '
    'machen sie haltbarer; eine kleinere Schichthöhe (0.12-0.16 mm) macht die geneigten Bögen sauberer.',
    'Kleben nach dem Druck Glieder zusammen: Geflecht einmal kräftig in alle Richtungen walken. Hilft das nicht, die Toleranz '
    'um 0.1 mm erhöhen und die Fase der ersten Schicht eingeschaltet lassen.',
]
