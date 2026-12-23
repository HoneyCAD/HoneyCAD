# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Bausteine der negativen Gussform nach dem Vorbild Moldboxer (seit 0.144.0): Dichtleisten ("Sealing Barriers") an den Fugen,
Rillen der Trennplatte und kleine Hilfen fuer die Trennplatte. Reine Geometrie (manifold3d, shapely) ohne die Daten von
hc.negmold.

Dichtleiste: Feder (Trapez mit 45-Grad-Flanken - stehend wie liegend ohne Stuetzen druckbar) an der einen Seite einer Fuge,
Nut mit Spiel an der anderen, entlang des Hohlraum-Schnitts in der Fugenebene in festem Abstand (Labyrinth: Silikon, das in
die Fuge dringt, muss um jeden Steg herum). Gebaut als Minkowski-Summe der Mittellinie (Linienzug in der Ebene) mit einem
Kegelstumpf (Achse senkrecht zur Ebene): je Abschnitt die konvexe Huelle zweier Kegelstuempfe, alles vereinigt - exakt, glatt,
an engen Kurven ohne Selbstueberschneidung. Danach mit dem erlaubten Gebiet (als Prisma) geschnitten: dort endet sie flach
(an Ober- und Unterkante buendig, an Klemmen und Passkegeln ausgespart)."""
import math

import numpy as np

from . import hollow as hw

mf = hw.mf

SEG_S = 16               # Kegelstumpf: Ecken des Kreises (Sehnenfehler bei r 1 mm: 0,02 mm)
SEAL_GAP = 1.2           # zwischen zwei Stegen am Fuss frei (Wand zwischen zwei Nuten: 1,2 - 2 * Spiel * Wurzel 2)
TOP_MIN = 0.4            # Steg oben mindestens so breit (sonst wird er flacher)
EPS = 0.05               # Federn/Nuten reichen so weit ueber die Flaeche (saubere Vereinigung bzw. saubere Kante)
SIMPLIFY = 0.005         # Mittellinien so fein vereinfacht (mm)
ARC = 48                 # Kreisbogen-Ecken der Versatzlinien (je Vollkreis)


def h_eff(w, h, top=TOP_MIN):
    """Hoehe so, dass der Steg oben noch top breit ist (45-Grad-Flanken)"""
    return float(max(0.05, min(h, (w - top) / 2.0)))


def rings_tongue(w, h):
    """Feder/Steg: Fuss w breit, h hoch, oben w - 2h; reicht EPS in das Teil hinein -> [(t, r)]"""
    return [(-EPS, w / 2.0), (0.0, w / 2.0), (h, w / 2.0 - h)]


def rings_groove(w, h, s):
    """Nut zur Feder: die Feder rundum um s versetzt (senkrecht zu den 45-Grad-Flanken, waagrecht also s * Wurzel 2), EPS vor
    der Flaeche beginnend -> [(t, r)]"""
    r0 = w / 2.0 + s * math.sqrt(2.0)
    return [(-EPS, r0 + EPS), (h + s, max(0.05, r0 - h - s))]


def rings_same(w, h):
    """Nut genau wie die Feder (ohne Spiel, Rillen der Trennplatte), EPS vor der Flaeche beginnend -> [(t, r)]"""
    return [(-EPS, w / 2.0 + EPS), (h, w / 2.0 - h)]


def sweep(paths, rings, O, ea, eb, et, seg=SEG_S):
    """Minkowski-Summe der Linienzuege (Koordinaten (a, b) in der Ebene O + a ea + b eb) mit dem Kegelstumpf rings [(t, r)]
    (Achse et) -> Manifold oder None"""
    O, ea, eb, et = (np.asarray(v, dtype=np.float64) for v in (O, ea, eb, et))
    ang = np.linspace(0.0, 2.0 * math.pi, seg, endpoint=False)
    cs = np.column_stack([np.cos(ang), np.sin(ang)])
    tmpl = np.vstack([(r * cs) @ np.vstack([ea, eb]) + t * et for t, r in rings])
    hulls = []
    for P in paths:
        P = np.asarray(P, dtype=np.float64)
        if not len(P):
            continue
        W = O + P[:, :1] * ea + P[:, 1:2] * eb
        if len(W) == 1:
            hulls.append(mf.Manifold.hull_points(np.ascontiguousarray(tmpl + W[0])))
            continue
        for i in range(len(W) - 1):
            hulls.append(mf.Manifold.hull_points(np.ascontiguousarray(np.vstack([tmpl + W[i], tmpl + W[i + 1]]))))
    if not hulls:
        return None
    return hulls[0] if len(hulls) == 1 else mf.Manifold.batch_boolean(hulls, mf.OpType.Add)


def prism(cs, O, ea, eb, et, t0, t1):
    """Gebiet cs (Koordinaten (a, b)) senkrecht zur Ebene von t0 bis t1 (laengs et) -> Manifold (rechtshaendig gedreht)"""
    E = np.column_stack([ea, eb, et]).astype(np.float64)
    if np.linalg.det(E) < 0.0:
        E[:, 2] *= -1.0
        t0, t1 = -t1, -t0
    M = np.column_stack([E, np.asarray(O, dtype=np.float64)])
    return mf.Manifold.extrude(cs, float(t1 - t0)).translate((0.0, 0.0, float(t0))).transform(M)


def grid_cs(V, o2, h):
    """Gebiet V > 0 eines 2D-Rasterfeldes (Ursprung o2, Weite h; linear zwischen den Rasterpunkten wie Marching Cubes) als
    CrossSection oder None"""
    from skimage.measure import find_contours
    W = np.pad(np.asarray(V, dtype=np.float64), 1, constant_values=-1.0)
    o2 = np.asarray(o2, dtype=np.float64)
    polys = [o2 + h * (c - 1.0) for c in find_contours(W, 0.0) if len(c) >= 4]
    if not polys:
        return None
    cs = mf.CrossSection([np.ascontiguousarray(q) for q in polys], mf.FillRule.EvenOdd)
    return None if cs.is_empty() else cs


def loops(cs, d):
    """Randlinien des um d versetzten Gebiets (d < 0: nach innen; runde Ecken), geschlossen -> [array (k, 2)]"""
    if cs is None:
        return []
    o = cs.offset(float(d), mf.JoinType.Round, 2.0, ARC) if d else cs
    out = []
    for P in o.to_polygons():
        P = np.asarray(P, dtype=np.float64)
        if len(P) >= 3:
            out.append(np.vstack([P, P[:1]]))
    return out


def shp(cs):
    """CrossSection -> shapely (gerade/ungerade gefuellt: Inseln in Loechern bleiben)"""
    from shapely.geometry import Polygon
    g = Polygon()
    for r in cs.to_polygons():
        r = np.asarray(r, dtype=np.float64)
        if len(r) >= 3:
            g = g.symmetric_difference(Polygon(r).buffer(0))
    return g


def clip(paths, region, grow=0.0):
    """Linienzuege auf das Gebiet beschraenken (um grow vergroessert - geschnitten wird spaeter genau am Gebiet) und
    vereinfachen -> [array (k, 2)]"""
    from shapely.geometry import LineString
    if region is None or region.is_empty() or not paths:
        return []
    R = shp(region.offset(grow, mf.JoinType.Round, 2.0, ARC) if grow else region)
    out = []
    for P in paths:
        if len(P) < 2:
            continue
        g = LineString(P).intersection(R)
        for q in getattr(g, 'geoms', [g]):
            if q.is_empty or q.geom_type != 'LineString' or q.length < 1e-3:
                continue
            out.append(np.asarray(q.simplify(SIMPLIFY).coords, dtype=np.float64))
    return out


def nz(m):
    """leer -> None"""
    return None if m is None or m.is_empty() else m


def barrier(C, region, frame, w, h, s, d, n):
    """Dichtleiste einer Fuge: n Stege um das Gebiet C (Hohlraum-Schnitt in der Fugenebene); zwischen seinem Rand und der Nut
    des ersten bleibt die Wand d (an der Flaeche, die Nut ist dort s * Wurzel 2 breiter als die Feder), je w + SEAL_GAP weiter
    aussen der naechste; nur im erlaubten Gebiet region (dort flach abgeschnitten).
    frame = (O, ea, eb, et): die Feder ragt nach +et, die Nut wird von der Flaeche aus nach +et geschnitten.
    -> (Feder, Nut, Mittellinien) - Feder/Nut None, wenn nichts Platz hat"""
    if C is None or region is None or region.is_empty():
        return None, None, []
    hh = h_eff(w, h)
    paths = []
    sw = s * math.sqrt(2.0)                                       # die Nut ist an der Flaeche je Seite so viel breiter
    for k in range(int(n)):                                       # zwischen zwei Nuten bleiben SEAL_GAP (Pruefer: sonst Grate)
        paths += loops(C, d + sw + w / 2.0 + k * (w + SEAL_GAP + 2.0 * sw))
    paths = clip(paths, region, w)
    if not paths:
        return None, None, []
    O, ea, eb, et = frame
    T = sweep(paths, rings_tongue(w, hh), O, ea, eb, et)
    G = sweep(paths, rings_groove(w, hh, s), O, ea, eb, et)
    if T is not None:
        T = T ^ prism(region, O, ea, eb, et, -EPS - 0.1, hh + 0.1)
    if G is not None:
        G = G ^ prism(region.offset(s, mf.JoinType.Round, 2.0, ARC), O, ea, eb, et, -EPS - 0.1, hh + s + 0.1)
    return nz(T), nz(G), paths


def rect(x0, y0, x1, y1):
    return mf.CrossSection.square((float(x1 - x0), float(y1 - y0))).translate((float(x0), float(y0)))


def expand_y(cs, ys, tp):
    """Gebiet (x, y) an y = ys um tp auseinandergeschoben: der Teil y > ys rueckt um tp, die Luecke fuellt der Schnitt bei ys
    (Trennplatte: Grundflaeche in der Lage des Silikongusses)"""
    if cs is None or tp <= 0.0:
        return cs
    b = cs.bounds()
    lo = cs ^ rect(b[0] - 1.0, b[1] - 1.0, b[2] + 1.0, ys)
    hi = (cs ^ rect(b[0] - 1.0, ys, b[2] + 1.0, b[3] + 1.0)).translate((0.0, float(tp)))
    out = lo + hi
    band = cs ^ rect(b[0] - 1.0, ys - 1e-3, b[2] + 1.0, ys + 1e-3)
    for q in (band.decompose() if not band.is_empty() else []):
        qb = q.bounds()
        out = out + rect(qb[0], ys - 2e-3, qb[2], ys + tp + 2e-3)
    return out
