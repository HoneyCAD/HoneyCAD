# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Strahl-Tests gegen die Szene (Auswahl, Platzieren auf Flaechen)."""
import math


def ray_box(o, d, mn, mx):
    tmin, tmax = 0.0, 1e18
    for i in range(3):
        if abs(d[i]) < 1e-12:
            if o[i] < mn[i] - 1e-3 or o[i] > mx[i] + 1e-3:
                return False
        else:
            t1 = (mn[i] - 1e-3 - o[i]) / d[i]
            t2 = (mx[i] + 1e-3 - o[i]) / d[i]
            if t1 > t2:
                t1, t2 = t2, t1
            if t1 > tmin:
                tmin = t1
            if t2 < tmax:
                tmax = t2
            if tmin > tmax:
                return False
    return True


def raycast(o, d, objs, exclude=None, fast=False):
    """Naechster Treffer -> (t, obj, punkt, normale) oder None."""
    ox, oy, oz = o
    dx, dy, dz = d
    best = None
    bt = 1e18
    for obj in objs:
        if obj is exclude:
            continue
        mn, mx = obj.aabb()
        if not ray_box(o, d, mn, mx):
            continue
        if obj.kind in ('mesh', 'group'):
            from . import npmesh
            base = obj.base_polys()
            if len(base) > (npmesh.RAY_LIMIT if fast else npmesh.NP_LIMIT):      # grosse Netze: Strahlentest vektorisiert (numpy) oder mit Kaesten (Rust)
                r = npmesh.raycast(base, obj.rot_mat(), [obj.size[i] * obj.flip[i] for i in range(3)], obj.pos, o, d)
                if r is not None and 1e-6 < r[0] < bt:
                    bt = r[0]
                    best = ('np', obj, r[1])
                continue
        for a, b, c in obj.pick_tris(fast):
            e1x, e1y, e1z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            e2x, e2y, e2z = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            px, py, pz = dy * e2z - dz * e2y, dz * e2x - dx * e2z, dx * e2y - dy * e2x
            det = e1x * px + e1y * py + e1z * pz
            if -1e-12 < det < 1e-12:
                continue
            inv = 1.0 / det
            sx, sy, sz = ox - a[0], oy - a[1], oz - a[2]
            u = (sx * px + sy * py + sz * pz) * inv
            if u < -1e-7 or u > 1.0000001:
                continue
            qx, qy, qz = sy * e1z - sz * e1y, sz * e1x - sx * e1z, sx * e1y - sy * e1x
            v = (dx * qx + dy * qy + dz * qz) * inv
            if v < -1e-7 or u + v > 1.0000001:
                continue
            t = (e2x * qx + e2y * qy + e2z * qz) * inv
            if 1e-6 < t < bt:
                bt = t
                best = (obj, e1x, e1y, e1z, e2x, e2y, e2z)
    if best is None:
        return None
    if best[0] == 'np':
        return bt, best[1], (ox + dx * bt, oy + dy * bt, oz + dz * bt), best[2]
    obj, e1x, e1y, e1z, e2x, e2y, e2z = best
    nx, ny, nz = e1y * e2z - e1z * e2y, e1z * e2x - e1x * e2z, e1x * e2y - e1y * e2x
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    nx, ny, nz = nx / ln, ny / ln, nz / ln
    if nx * dx + ny * dy + nz * dz > 0:
        nx, ny, nz = -nx, -ny, -nz
    return bt, obj, (ox + dx * bt, oy + dy * bt, oz + dz * bt), (nx, ny, nz)
