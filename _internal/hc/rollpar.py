# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Rollkugel-Rundung (morphologisches Oeffnen/Schliessen, exakt) fuer grosse Netze: in Kacheln zerlegt und parallel in eigenen
Prozessen gerechnet. Die Rundung ist oertlich - ein Punkt haengt nur vom Material im Umkreis von 2 r ab -, daher wird jede Kachel
mit einem Rand von 3 r gerechnet und nur ihr Kern uebernommen; das Ergebnis ist dasselbe wie in einem Stueck, nur schneller."""
import math
import os
import time

import numpy as np

LAST = {'time': 0.0, 'tiles': 0, 'info': ''}


def _tile_job(args):
    """Rechenkern einer Kachel (eigener Prozess): -> (verts (n,3), tris (m,3)) oder None."""
    vp, tv, a, b, r, seg, do_close = args
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (here, os.path.join(here, 'libs')):
        if p not in sys.path:
            sys.path.insert(0, p)
    import manifold3d as mf
    A = mf.Manifold(mf.Mesh(vert_properties=np.asarray(vp, dtype=np.float32), tri_verts=np.asarray(tv, dtype=np.uint32)))
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    m = 3.0 * r + 0.05

    def cube(lo, hi):
        return mf.Manifold.cube((hi - lo).tolist()).translate(lo.tolist())
    S = A ^ cube(a - m, b + m)
    if S.is_empty():
        return None
    ball = mf.Manifold.sphere(r, seg)
    try:
        if do_close:
            D = S.minkowski_sum(ball)
            C = D.minkowski_difference(ball)
            if not C.is_empty() and C.status() == mf.Error.NoError:
                S = C
        E = S.minkowski_difference(ball)
        if E.is_empty() or E.status() != mf.Error.NoError:
            return None
        O = E.minkowski_sum(ball)
    except Exception:   # noqa
        return None
    if O.is_empty() or O.status() != mf.Error.NoError:
        return None
    K = O ^ cube(a, b)
    if K.is_empty():
        return None
    mesh = K.to_mesh()
    return np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3].copy(), np.asarray(mesh.tri_verts, dtype=np.uint32).copy()


def tiles_for(lo, hi, n):
    ext = np.maximum(np.asarray(hi) - np.asarray(lo), 1e-9)
    vol = float(np.prod(ext))
    side = (vol / max(1, n)) ** (1.0 / 3.0)
    cnt = np.maximum(1, np.round(ext / side)).astype(int)
    out = []
    for i in range(cnt[0]):
        for j in range(cnt[1]):
            for k in range(cnt[2]):
                a = lo + ext * np.array([i, j, k]) / cnt
                b = lo + ext * np.array([i + 1, j + 1, k + 1]) / cnt
                out.append((a, b))
    return out


def open_close(A, r, seg, do_close=True, workers=None, n_tiles=None):
    """Manifold A -> gerundetes Manifold (Schliessen dann Oeffnen mit Kugel r) oder None."""
    from . import csg
    mf = csg._mf
    t0 = time.time()
    workers = workers or max(1, min(32, (os.cpu_count() or 2) - 1))
    n_tiles = n_tiles or max(2, 2 * workers)
    bb = A.bounding_box()
    lo, hi = np.array(bb[:3], dtype=float), np.array(bb[3:], dtype=float)
    tl = tiles_for(lo - 1e-3, hi + 1e-3, n_tiles)
    mesh = A.to_mesh()
    vp = np.asarray(mesh.vert_properties, dtype=np.float32)[:, :3].copy()
    tv = np.asarray(mesh.tri_verts, dtype=np.uint32).copy()
    jobs = [(vp, tv, a, b, float(r), int(seg), bool(do_close)) for a, b in tl]
    res = None
    try:
        from concurrent.futures import ProcessPoolExecutor
        with ProcessPoolExecutor(max_workers=min(workers, len(jobs))) as ex:
            res = list(ex.map(_tile_job, jobs))
    except Exception as e:  # noqa - z. B. in der EXE ohne Prozesse: der Reihe nach
        LAST['info'] = 'ohne Prozesse: %s' % e
        res = [_tile_job(j) for j in jobs]
    parts = []
    for out in res:
        if out is None:
            continue
        V, T = out
        vp4 = np.zeros((len(V), 4), dtype=np.float32)
        vp4[:, :3] = V
        parts.append(mf.Manifold(mf.Mesh(vert_properties=vp4, tri_verts=T)))
    if not parts:
        return None
    R = mf.Manifold.batch_boolean(parts, mf.OpType.Add)
    LAST.update(time=time.time() - t0, tiles=len(jobs))
    if R.is_empty() or R.status() != mf.Error.NoError:
        return None
    return R
