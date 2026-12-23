# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Triangulierung, Extrusion und erweiterte Formen/Generatoren (Zahnrad, Feder ...)."""
import math

from .geom import _dedupe, _extrude_y, normalize, v_cross, v_dot, v_sub


def _area2(poly):
    a = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a


def _cr(o, u, v):
    return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])


def _seg_inter(p, q, a, b):
    d1, d2 = _cr(p, q, a), _cr(p, q, b)
    d3, d4 = _cr(a, b, p), _cr(a, b, q)
    return ((d1 > 1e-12 and d2 < -1e-12) or (d1 < -1e-12 and d2 > 1e-12)) and \
           ((d3 > 1e-12 and d4 < -1e-12) or (d3 < -1e-12 and d4 > 1e-12))


def _bridge(outer, hole):
    """Verbindet ein Loch mit der Aussenkontur -> ein einfaches Polygon."""
    hi = max(range(len(hole)), key=lambda k: hole[k][0])
    m = hole[hi]
    cands = sorted(range(len(outer)),
                   key=lambda k: (outer[k][0] - m[0]) ** 2 + (outer[k][1] - m[1]) ** 2)
    oi = cands[0]
    for cand in cands:
        v = outer[cand]
        ok = True
        for loop in (outer, hole):
            n = len(loop)
            for k in range(n):
                a, b = loop[k], loop[(k + 1) % n]
                if a == v or b == v or a == m or b == m:
                    continue
                if _seg_inter(m, v, a, b):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            oi = cand
            break
    h = hole[hi:] + hole[:hi]
    return outer[:oi + 1] + h + [h[0], outer[oi]] + outer[oi + 1:]


def triangulate(outline, holes=()):
    """Ear-Clipping. outline CCW, holes CW (werden angepasst) -> [(a, b, c)]."""
    outer = list(outline)
    if _area2(outer) < 0:
        outer.reverse()
    hs = []
    for h in holes:
        h = list(h)
        if _area2(h) > 0:
            h.reverse()
        hs.append(h)
    for h in sorted(hs, key=lambda h: -max(p[0] for p in h)):
        outer = _bridge(outer, h)
    poly = outer
    tris = []
    guard = 0
    while len(poly) > 3 and guard < 200000:
        guard += 1
        n = len(poly)
        ear = None
        for i in range(n):
            a, b, c = poly[i - 1], poly[i], poly[(i + 1) % n]
            if _cr(a, b, c) <= 1e-12:
                continue
            inside = False
            for q in poly:
                if q == a or q == b or q == c:
                    continue
                if _cr(a, b, q) >= -1e-12 and _cr(b, c, q) >= -1e-12 and _cr(c, a, q) >= -1e-12:
                    inside = True
                    break
            if not inside:
                ear = i
                break
        if ear is None:
            ear = 0
            for i in range(n):
                if abs(_cr(poly[i - 1], poly[i], poly[(i + 1) % n])) <= 1e-12:
                    ear = i
                    break
        a, b, c = poly[ear - 1], poly[ear], poly[(ear + 1) % n]
        if _cr(a, b, c) > 1e-12:
            tris.append((a, b, c))
        poly.pop(ear)
    if len(poly) == 3 and _cr(*poly) > 1e-12:
        tris.append(tuple(poly))
    return tris


def extrude(outline, holes=(), twist=0.0, layers=1, z0=-0.5, z1=0.5):
    """Prisma aus Kontur + Loechern entlang Z; optional verdrillt (twist in Grad)."""
    outer = list(outline)
    if _area2(outer) < 0:
        outer.reverse()
    hs = []
    for h in holes:
        h = list(h)
        if _area2(h) > 0:
            h.reverse()
        hs.append(h)
    layers = max(1, int(layers)) if twist else 1

    def rot(p, ang):
        if not ang:
            return p
        c, s = math.cos(ang), math.sin(ang)
        return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)

    def at(loop, k):
        ang = math.radians(twist) * k / layers
        z = z0 + (z1 - z0) * k / layers
        return [(*rot(p, ang), z) for p in loop]

    polys = []
    top = math.radians(twist)
    for a, b, c in triangulate(outer, hs):
        polys.append([(*a, z0), (*b, z0), (*c, z0)][::-1])
        polys.append([(*rot(a, top), z1), (*rot(b, top), z1), (*rot(c, top), z1)])
    for loop in [outer] + hs:
        n = len(loop)
        for k in range(layers):
            L0, L1 = at(loop, k), at(loop, k + 1)
            for i in range(n):
                j = (i + 1) % n
                if twist:
                    polys.append([L0[i], L0[j], L1[j]])
                    polys.append([L0[i], L1[j], L1[i]])
                else:
                    polys.append([L0[i], L0[j], L1[j], L1[i]])
    return polys


def _circle(n, r, start=0.0):
    return [(r * math.cos(start + 2 * math.pi * i / n), r * math.sin(start + 2 * math.pi * i / n))
            for i in range(n)]


def mesh_star(points, inner):
    n = max(3, int(points))
    pts = []
    for i in range(2 * n):
        r = 0.5 if i % 2 == 0 else 0.5 * inner
        a = math.pi / 2 + math.pi * i / n
        pts.append((r * math.cos(a), r * math.sin(a)))
    return normalize(extrude(pts))


def mesh_heart():
    pts = []
    for i in range(64):
        t = 2 * math.pi * i / 64
        pts.append((16 * math.sin(t) ** 3,
                    13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)))
    return normalize(extrude(pts))


def mesh_rbox(radius, seg=6):
    r = max(0.01, min(0.5, radius))
    pts = []
    for cx, cy, a0 in ((0.5 - r, 0.5 - r, 0), (-0.5 + r, 0.5 - r, 90),
                       (-0.5 + r, -0.5 + r, 180), (0.5 - r, -0.5 + r, 270)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90.0 * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return normalize(extrude(pts))


def mesh_paraboloid(seg):
    seg = max(6, int(seg))
    J = 10
    rings = []
    for j in range(J + 1):
        r = 0.5 * (1 - j / J)
        z = -0.5 + (1 - (r / 0.5) ** 2)
        rings.append([(r * math.cos(2 * math.pi * i / seg), r * math.sin(2 * math.pi * i / seg), z)
                      for i in range(seg)])
    polys = [rings[0][::-1]]
    for k in range(J):
        A, B = rings[k], rings[k + 1]
        for i in range(seg):
            j2 = (i + 1) % seg
            q = _dedupe([A[i], A[j2], B[j2], B[i]])
            if q:
                polys.append(q)
    return normalize(polys)


def mesh_roundroof(n=24):
    prof = [(0.5 * math.cos(math.pi * i / n), -0.5 + math.sin(math.pi * i / n)) for i in range(n + 1)]
    return _extrude_y(prof)


def mesh_icosahedron():
    t = (1 + math.sqrt(5)) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t),
         (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4),
         (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8),
         (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    polys = []
    for a, b, c in f:
        tri = [v[a], v[b], v[c]]
        n = v_cross(v_sub(tri[1], tri[0]), v_sub(tri[2], tri[0]))
        cen = [sum(p[i] for p in tri) for i in range(3)]
        if v_dot(n, cen) < 0:
            tri.reverse()
        polys.append(tri)
    return normalize(polys)


def mesh_gear(teeth, depth, bore, twist):
    n = max(5, int(teeth))
    depth = max(0.03, min(0.45, depth))
    ro, rr = 0.5, 0.5 * (1 - depth)
    A = 2 * math.pi / n
    pts = []
    for k in range(n):
        c = k * A
        for dA, r in ((-0.30, rr), (-0.15, ro), (0.15, ro), (0.30, rr), (0.5, rr)):
            a = c + dA * A
            pts.append((r * math.cos(a), r * math.sin(a)))
    holes = []
    if bore > 0.02:
        holes.append(_circle(32, 0.5 * min(bore, 0.8) * (1 - depth)))
    layers = max(1, int(abs(twist) / 6) + 1) if twist else 1
    return normalize(extrude(pts, holes, twist, layers))


def mesh_spring(turns, wire, seg=14):
    turns = max(1, min(40, int(turns)))
    wmax = 0.9 / (2 + 2 * turns)
    w = min(max(0.005, wire), wmax)
    steps = turns * 20
    Rh = 0.5 - w
    rings = []
    for i in range(steps + 1):
        t = 2 * math.pi * turns * i / steps
        zc = -0.5 + w + (1 - 2 * w) * i / steps
        cx, cy = math.cos(t), math.sin(t)
        ring = []
        for j in range(seg):
            ph = 2 * math.pi * j / seg
            rad = Rh + w * math.cos(ph)
            ring.append((rad * cx, rad * cy, zc + w * math.sin(ph)))
        rings.append(ring)
    polys = []
    for i in range(steps):
        A, B = rings[i], rings[i + 1]
        for j in range(seg):
            j2 = (j + 1) % seg
            polys.append([A[j], B[j], B[j2], A[j2]])
    polys.append(rings[0][::-1])
    polys.append(rings[-1])
    vol = 0.0
    for poly in polys:
        a = poly[0]
        for i in range(1, len(poly) - 1):
            vol += v_dot(a, v_cross(poly[i], poly[i + 1]))
    if vol < 0:
        polys = [p[::-1] for p in polys]
    return normalize(polys)
