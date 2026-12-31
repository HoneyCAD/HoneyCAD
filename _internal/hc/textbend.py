# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Text biegen (parametrisch): Der Text-Baustein wird um seine Mitte gebogen - um X, Y und/oder Z.

    params['d0']    = (Breite, Hoehe, Dicke) des geraden Textes in mm
    params['tbend'] = (bx, by, bz) Biegewinkel in Grad ueber die ganze Ausdehnung:
        bz = Bogen in der Textebene (Grundlinie wird ein Kreisbogen, "Regenbogen"-Text)
        by = um die Y-Achse: der Text woelbt sich entlang seiner Laenge (wie ein Etikett um eine Dose)
        bx = um die X-Achse: der Text woelbt sich entlang der Buchstabenhoehe
Die Textmitte (Mitte des geraden Textes) bleibt dabei an ihrem Ort (siehe scene.text_set_bend). Reihenfolge: Z, dann Y, dann X.

Technik: Das gerade Netz (mm) wird an Ebenen quer zur Biegerichtung in schmale Streifen geschnitten (sonst blieben lange Flaechen
gerade), danach werden alle Punkte mit numpy verformt. Das geschnittene Netz wird gecacht; je Winkel wird nur neu verformt.
Dieselben Schnitt-Funktionen nutzt die Auto-Anpassung an Objektflaechen (textfit.py)."""
import math

import numpy as np

from . import npmesh

BEND_MAX = 360.0
EPS = 1e-9
_SLICED = npmesh.Vorrat(mindestens=4)      # (id(unit), d0, nx, ny) -> (unit, V (N,3), counts)
_BENT = npmesh.Vorrat(schwach=True)        # Parameter-Schluessel -> polys_unit
_BOX = {}                    # Parameter-Schluessel -> (mn, mx)


def _cut(a, b, axis, c):
    """Schnittpunkt der Kante a-b mit der Ebene coord[axis] = c - unabhaengig von der Kantenrichtung bitgleich (kein Spalt
    zwischen Nachbarflaechen)."""
    if a > b:
        a, b = b, a
    t = (c - a[axis]) / (b[axis] - a[axis])
    p = [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]
    p[axis] = c
    return (p[0], p[1], p[2])


def _split(poly, axis, c):
    """Konvexes Polygon an der Ebene teilen -> (Teil unterhalb oder None, Teil oberhalb oder None)."""
    lo, hi = [], []
    n = len(poly)
    allon = True
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        da = a[axis] - c
        db = b[axis] - c
        if da <= EPS:
            lo.append(a)
        if da >= -EPS:
            hi.append(a)
        if abs(da) > EPS:
            allon = False
        if (da < -EPS and db > EPS) or (da > EPS and db < -EPS):
            p = _cut(a, b, axis, c)
            lo.append(p)
            hi.append(p)
    if allon:
        return poly, None
    return (lo if len(lo) >= 3 else None), (hi if len(hi) >= 3 else None)


def slice_polys(polys, axis, planes):
    """Alle Polygone an den Ebenen coord[axis] = planes[k] (aufsteigend) zerschneiden."""
    if not len(planes):
        return polys
    import bisect
    planes = list(planes)
    out = []
    for poly in polys:
        vals = [q[axis] for q in poly]
        mn, mx = min(vals), max(vals)
        i0 = bisect.bisect_right(planes, mn + EPS)
        i1 = bisect.bisect_left(planes, mx - EPS)
        if i0 >= i1:
            out.append(poly)
            continue
        rest = poly
        for k in range(i0, i1):
            lo, hi = _split(rest, axis, planes[k])
            if lo is not None:
                out.append(lo)
            rest = hi
            if rest is None:
                break
        if rest is not None:
            out.append(rest)
    return out


def sliced(unit, d0, nx, ny):
    """Gerades Netz in mm (Mitte im Ursprung), in nx Streifen entlang X und ny Streifen entlang Y geschnitten.
    -> (V (N,3) float64, counts (Anzahl Ecken je Polygon)). Gecacht."""
    key = (id(unit), tuple(d0), int(nx), int(ny))
    e = _SLICED.get(key)
    if e is not None and e[0] is unit:
        return e[1], e[2]
    w, h, t = (float(v) for v in d0)
    polys = [[(float(x) * w, float(y) * h, float(z) * t) for (x, y, z) in verts] for verts, _c in unit]
    if nx > 1:
        polys = slice_polys(polys, 0, [-w / 2.0 + w * k / nx for k in range(1, nx)])
    if ny > 1:
        polys = slice_polys(polys, 1, [-h / 2.0 + h * k / ny for k in range(1, ny)])
    counts = np.fromiter((len(p) for p in polys), dtype=np.int64, count=len(polys))
    V = np.asarray([q for p in polys for q in p], dtype=np.float64).reshape(-1, 3)
    _SLICED.merken(key, (unit, V, counts), counts)
    return V, counts


def to_polys(V, counts):
    """Punktfeld + Eckenzahlen -> [(Ecken, None), ...]"""
    Vl = V.tolist()
    out = npmesh.Netz()
    s = 0
    for n in counts.tolist():
        out.append(([tuple(q) for q in Vl[s:s + n]], None))
        s += n
    return out


def normalize(V):
    """-> (Einheits-Punkte in [-0.5, 0.5]^3, min, max)"""
    mn = V.min(0)
    mx = V.max(0)
    size = np.maximum(mx - mn, 1e-6)
    return (V - (mn + mx) / 2.0) / size, tuple(float(v) for v in mn), tuple(float(v) for v in mx)


def _radius(extent, angle_rad, inner):
    """Biegeradius der Mittellinie: Ausdehnung / Winkel, aber nie kleiner als die halbe Ausdehnung quer dazu (sonst
    durchdringt sich die Innenseite)."""
    R = extent / angle_rad
    rmin = inner * 1.05 + 1e-6
    if abs(R) < rmin:
        R = math.copysign(rmin, R)
    return R


def bend_points(V, d0, tb):
    """Punkte (mm, Mitte im Ursprung) biegen: erst Z (in der Ebene), dann Y, dann X. Der Ursprung bleibt fest."""
    w, h, t = (float(v) for v in d0)
    bx, by, bz = (math.radians(max(-BEND_MAX, min(BEND_MAX, float(v)))) for v in tb)
    x = V[:, 0].copy()
    y = V[:, 1].copy()
    z = V[:, 2].copy()
    if abs(bz) > 1e-9:
        R = _radius(w, bz, h / 2.0)
        a = x / R
        x, y = (R + y) * np.sin(a), (R + y) * np.cos(a) - R
    if abs(by) > 1e-9:
        ext = float(x.max() - x.min()) if abs(bz) > 1e-9 else w
        R = _radius(ext, by, t / 2.0)
        a = x / R
        x, z = (R + z) * np.sin(a), (R + z) * np.cos(a) - R
    if abs(bx) > 1e-9:
        ext = float(y.max() - y.min()) if (abs(bz) > 1e-9) else h
        R = _radius(ext, bx, float(max(abs(z.max()), abs(z.min()))) if abs(by) > 1e-9 else t / 2.0)
        a = y / R
        y, z = (R + z) * np.sin(a), (R + z) * np.cos(a) - R
    return np.stack([x, y, z], axis=1)


def _counts(tb):
    """Anzahl der Streifen entlang X und Y passend zu den Winkeln (ca. alle 4 Grad ein Schnitt)."""
    bx, by, bz = (abs(float(v)) for v in tb)
    ax = max(by, bz)
    nx = int(min(120, max(16, 8 * math.ceil(ax / 4.0 / 8.0)))) if ax > 1e-6 else 1
    ny = int(min(96, max(8, 8 * math.ceil(bx / 4.0 / 8.0)))) if bx > 1e-6 else 1
    active = sum(1 for v in (bx, by, bz) if v > 1e-6)
    if active >= 2:                              # kombinierte Biegungen: in beiden Richtungen fein genug
        nx = max(nx, 24)
        ny = max(ny, 12)
    return nx, ny


def is_bent(p):
    tb = p.get('tbend')
    return bool(tb) and bool(p.get('d0')) and any(abs(float(v)) > 1e-6 for v in tb)


def _key(p):
    return (p.get('text'), p.get('font'), p.get('detail'), tuple(p['d0']), tuple(p['tbend']))


def _straight(p):
    from .geom import get_mesh
    q = {k: p[k] for k in ('text', 'font', 'detail') if k in p}
    return get_mesh('text', q)


def _build(p):
    k = _key(p)
    e = _BENT.get(k)
    if e is not None:
        return e
    unit = _straight(p)
    nx, ny = _counts(p['tbend'])
    V, counts = sliced(unit, p['d0'], nx, ny)
    B = bend_points(V, p['d0'], p['tbend'])
    U, mn, mx = normalize(B)
    e = to_polys(U, counts)
    while len(_BOX) >= 2000:
        _BOX.pop(next(iter(_BOX)), None)
    _BOX[k] = mn, mx
    return _BENT.merken(k, e, e)


def unit(p):
    """Gebogenes Netz im Einheitswuerfel: [(Ecken, None), ...] (wie geom.get_mesh)."""
    return _build(p)


def bbox(p):
    """(min, max) des gebogenen Textes in mm; Ursprung = Mitte des geraden Textes."""
    k = _key(p)
    if k not in _BOX:                                    # gebraucht bei jedem Anfassen und Verschieben: ohne das ganze Netz neu zu biegen (0.191.0)
        _BENT.weg(k)
        _build(p)
    return _BOX[k]
