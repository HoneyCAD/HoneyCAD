# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung als morphologisches Opening ("Knetmasse"): Mit einer Kugel vom Radius r wird von innen gedrueckt;
alles, was die Kugel nicht erreicht, wird entfernt. Es wird nichts hinzugefuegt - spitze Kanten, Lippen und Zapfen
verschwinden von selbst, uebrig bleibt eine saubere Rundung.

Umsetzung ueber ein Abstandsfeld nur im Bereich um die scharfen Kanten:
  1. exakte Tiefe delta(x) (innen positiv) auf einem feinen Gitter (Dreiecksabstand),
  2. M(x) = max delta ueber die Kugel um x (Stichproben + exakte Gradientenrichtung, trilinear interpoliert),
  3. Opening O = {M >= r}; Feld psi = r - M, flache Flaechen bleiben exakt (psi = -delta),
  4. Marching Cubes -> Ersatzkoerper fuer den Kantenbereich, der mit dem Original verrechnet wird.
Die Massenrechnungen (1, 2 und das Schieben auf die exakte Rundung) macht rust/hc_rust/src/knete.rs.
Liefert None, wenn etwas nicht klappt (dann rechnet der Aufrufer mit dem alten Verfahren)."""
import math
import os

import numpy as np

from . import csg, rustcore
from . import fillet as F

try:
    from scipy import ndimage
    from skimage import measure
    HAVE = csg.HAVE_MANIFOLD and hasattr(rustcore.R, 'Knete')
except Exception:      # pragma: no cover
    HAVE = False

if HAVE:
    mf = csg._mf

H_DIV = float(os.environ.get('HC_HDIV', '10.0'))      # Gitterabstand h = r / H_DIV
MAX_TOTAL_VOX = float(os.environ.get('HC_MAXTOT', '60e6'))     # 60e6: auch 0,3 mm am Eisschaber
MAX_TRIS_TOTAL = int(os.environ.get('HC_MAXTRISTOT', '200000'))
MAX_TRIS = int(os.environ.get('HC_MAXTRIS', '220000'))
MAX_VOX = float(os.environ.get('HC_MAXVOX', '8e6'))  # max. Voxel je Bereich
N_DIR = int(os.environ.get('HC_NDIR', '256'))


def _fib_dirs(n):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)


def _polys_to_tris(polys, colidx):
    tri, col = [], []
    for p in polys:
        v = p.v
        ci = colidx.setdefault(p.col, len(colidx))
        for i in range(1, len(v) - 1):
            tri.append((v[0], v[i], v[i + 1]))
            col.append(ci)
    T = np.asarray(tri, dtype=np.float64).reshape(-1, 3, 3)
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(n, axis=1)
    keep = ln > 1e-14
    T, n, ln = T[keep], n[keep], ln[keep]
    n = n / ln[:, None]
    return T, n, np.asarray(col, dtype=np.int32)[keep]


def _fill_signs(delta, maxd):
    """Voxel ohne Dreieck in der Naehe: Vorzeichen aus zusammenhaengenden Bereichen uebernehmen."""
    mask = np.isnan(delta)
    if not mask.any():
        return delta
    labels, n = ndimage.label(mask)
    known = np.where(mask, 0.0, np.sign(delta))
    acc = np.zeros(n + 1)
    for ax in range(3):
        for sh in (1, -1):
            nb = np.roll(known, sh, axis=ax)
            m = mask & (nb != 0)
            if m.any():
                np.add.at(acc, labels[m], nb[m])
    sign = np.where(acc > 0, 1.0, -1.0)
    out = delta.copy()
    out[mask] = (sign[labels[mask]] * maxd).astype(np.float32)
    return out


def _cluster_edges(edges, pad):
    """Kanten, deren Umgebungskaesten sich beruehren, zu Bereichen zusammenfassen -> Liste (mn, mx)."""
    boxes = []
    for e in edges:
        a, b = e['C0'], e['C1']
        boxes.append([[min(a[i], b[i]) - pad for i in range(3)], [max(a[i], b[i]) + pad for i in range(3)]])
    n = len(boxes)
    par = list(range(n))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    order = sorted(range(n), key=lambda i: boxes[i][0][0])
    for oi, i in enumerate(order):
        for j in order[oi + 1:]:
            if boxes[j][0][0] > boxes[i][1][0]:
                break
            if all(boxes[j][0][k] <= boxes[i][1][k] and boxes[i][0][k] <= boxes[j][1][k] for k in (1, 2)):
                par[find(i)] = find(j)
    groups = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out = []
    for ids in groups.values():
        mn = [min(boxes[i][0][k] for i in ids) for k in range(3)]
        mx = [max(boxes[i][1][k] for i in ids) for k in range(3)]
        out.append((mn, mx))
    return out


def _plan(mn, mx, r, h0, edges):
    """-> (h, [(cell_mn, cell_mx, outer_flags)]) - einzelner Bereich oder Kacheln, wenn zu viele Voxel."""
    h = h0
    hmax = max(r / 3.0, h0)
    small = CELL_MAX > 0 and max(mx[i] - mn[i] for i in range(3)) > CELL_MAX
    while not small:
        pad = 1.5 * r + 3 * h
        dims = [(mx[i] - mn[i] + 2 * pad) / h + 1 for i in range(3)]
        if dims[0] * dims[1] * dims[2] <= MAX_VOX:
            return h, [(list(mn), list(mx))]
        if h >= hmax - 1e-9:
            break
        h = min(h * 1.2, hmax)
    if not small:
        h = hmax
    side = int(MAX_VOX ** (1.0 / 3.0))
    l_in = side * h - 2 * (1.5 * r + 3 * h)
    if CELL_MAX > 0:
        l_in = min(l_in, CELL_MAX)       # kleine Zellen: eine fehlerhafte Zelle kostet nur ein kleines Stueck Rundung
    if l_in < 4 * r:
        return h, None
    n = [max(1, int(math.ceil((mx[i] - mn[i]) / l_in))) for i in range(3)]
    cells = []
    for ix in range(n[0]):
        for iy in range(n[1]):
            for iz in range(n[2]):
                lo = [mn[0] + (mx[0] - mn[0]) * ix / n[0], mn[1] + (mx[1] - mn[1]) * iy / n[1],
                      mn[2] + (mx[2] - mn[2]) * iz / n[2]]
                hi = [mn[0] + (mx[0] - mn[0]) * (ix + 1) / n[0], mn[1] + (mx[1] - mn[1]) * (iy + 1) / n[1],
                      mn[2] + (mx[2] - mn[2]) * (iz + 1) / n[2]]
                # Kachel nur, wenn eine Kante in ihrer Naehe liegt
                near = False
                for e in edges:
                    a_, b_ = e['C0'], e['C1']
                    ok_ = True
                    for k in range(3):
                        if max(a_[k], b_[k]) + 3 * r < lo[k] or min(a_[k], b_[k]) - 3 * r > hi[k]:
                            ok_ = False
                            break
                    if ok_:
                        near = True
                        break
                if near:
                    cells.append((lo, hi))
    if len(cells) > MAX_CELLS:
        return h, None
    return h, cells


def _region(tris, nrm, tcol, mn, mx, r, h, steps=64, max_tris=None):
    """Opening im Bereich [mn, mx] -> (verts (N,3), faces (M,3), face_color (M,)) oder None."""
    pad = 1.5 * r + 3 * h
    lo = np.array(mn) - pad
    hi = np.array(mx) + pad
    dims = np.ceil((hi - lo) / h).astype(int) + 1
    maxd = 1.4 * r
    sel = np.all((tris.max(axis=1) >= lo - maxd) & (tris.min(axis=1) <= hi + maxd), axis=1)
    T = np.ascontiguousarray(tris[sel])
    N = np.ascontiguousarray(nrm[sel])
    C = tcol[sel]
    if len(T) == 0:
        return None
    cs = max(1.5 * r, 6 * h)
    K = rustcore.R.Knete(T, N, lo.tolist(), cs, (np.ceil((hi - lo) / cs).astype(int) + 1).tolist(), maxd)
    delta = _fill_signs(K.tiefe(h, dims.tolist()), maxd)
    dirs = _fib_dirs(N_DIR)
    psi = K.rund(delta, h, r, dirs)
    psi[0, :, :] = psi[-1, :, :] = 1.0
    psi[:, 0, :] = psi[:, -1, :] = 1.0
    psi[:, :, 0] = psi[:, :, -1] = 1.0
    if not (psi < 0).any() or not (psi > 0).any():
        return None
    # Iso-Flaeche um INFL nach aussen (aufgeblaeht): wo sich nichts aendert, liegt der Ersatzkoerper knapp AUSSERHALB des
    # Originals; beim Verrechnen (Original geschnitten mit dem Ersatzkoerper) bleibt die Originalflaeche dort exakt erhalten -
    # keine Naehte/Splitter an den Bereichsgrenzen. Nur in der Rundung (tiefer innen) wirkt die neue Flaeche.
    eps = INFL * min(r, 2.0) if INFL > 0 else 0.0
    verts, faces, _n, _v = measure.marching_cubes(psi, level=eps, spacing=(h, h, h), gradient_direction='ascent',
                                                  allow_degenerate=False)
    verts = verts + lo

    def zone_w(vs):
        dv = ndimage.map_coordinates(delta, ((vs - lo) / h).T, order=1, mode='nearest') + eps
        w_ = np.clip(np.abs(dv) / (0.12 * r), 0.0, 1.0)
        return np.where(w_ < 0.02, 0.0, w_)

    def project(vs, ww, iters):
        return K.schieben(np.ascontiguousarray(vs, np.float64), np.ascontiguousarray(ww, np.float64), delta, h, r, dirs, iters)

    def nearest(vs):
        return K.naechstes(np.ascontiguousarray(vs, np.float64))
    w = zone_w(verts)
    nv_ = np.zeros_like(verts)
    if (w > 0).any() and 'noproj' not in F.DBG:
        verts, nv_ = project(verts, w, 4)
        w = zone_w(verts)
    # Normalen: Rundungszone aus der Projektion, sonst Normale des naechsten Originaldreiecks
    flat_idx = np.where(np.linalg.norm(nv_, axis=1) < 0.5)[0]
    if len(flat_idx):
        nv_[flat_idx] = N[nearest(verts[flat_idx])]
    # Kruemmungsadaptive Verfeinerung: Kante teilen, wenn sich die Normale zu stark aendert (Zielwinkel je Segment)
    target = (math.pi / 2.0) / max(1, steps) * (0.6 if steps <= QUANT_MAX else 1.0)
    cos_t = math.cos(target)
    for it in range(8):
        if len(faces) > (max_tris or MAX_TRIS):
            break
        Nv = len(verts)
        e3 = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]).astype(np.int64)
        e3.sort(axis=1)
        ek = np.unique(e3[:, 0] * Nv + e3[:, 1])
        ed = np.stack([ek // Nv, ek % Nv], axis=1)
        na, nb = nv_[ed[:, 0]], nv_[ed[:, 1]]
        cosang = np.einsum('ij,ij->i', na, nb)
        el = np.linalg.norm(verts[ed[:, 0]] - verts[ed[:, 1]], axis=1)
        sel = (cosang < cos_t) & (w[ed[:, 0]] > 0) & (w[ed[:, 1]] > 0) & (el > 0.02 * r)
        if not sel.any():
            break
        keys = ed[sel]
        budget = (max_tris or MAX_TRIS)
        if len(faces) + 2 * len(keys) > budget:
            # nur so viele Kanten teilen, wie ins Dreiecksbudget passen - staerkste Kruemmung zuerst
            kmax = max(0, (budget - len(faces)) // 2)
            if kmax < 200:
                break
            order = np.argsort(cosang[sel])[:kmax]
            keys = keys[order]
        n0 = len(verts)
        verts, faces, mid = _split_edges(verts, faces, keys)
        nnew = len(verts) - n0
        vv = nv_[keys[:, 0]] + nv_[keys[:, 1]]
        ln = np.linalg.norm(vv, axis=1)
        nm = np.where(ln[:, None] > 1e-9, vv / np.maximum(ln, 1e-12)[:, None], nv_[keys[:, 0]])
        nv_ = np.vstack([nv_, nm])
        newidx = np.arange(n0, len(verts))
        wn = zone_w(verts[newidx])
        w = np.concatenate([w, wn])
        if (wn > 0).any() and 'noproj' not in F.DBG:
            pv, pn = project(verts[newidx], wn, 3)
            good = np.linalg.norm(pn, axis=1) > 0.5
            verts[newidx] = pv
            nv_[newidx[good]] = pn[good]
            w[newidx] = zone_w(pv)
    if steps <= QUANT_MAX and 'noquant' not in F.DBG and (w > 0).any():
        verts, nq_ = _quantize(verts, nv_, w, r, steps, lambda E: K.beruehrt(E, r))
    if SMOOTH_IT > 0 and (w > 0).any():
        verts = _taubin(verts, faces, w, SMOOTH_IT)
    fc = nearest(verts[faces].mean(axis=1))
    return verts, faces, C[fc], lo + 2 * h, hi - 2 * h


def _split_edges(verts, faces, keys):
    """Teilt die Kanten in keys (Array (K,2), a < b, eindeutig) und zerlegt Dreiecke passend (ohne Risse), vektorisiert.
    -> verts2, faces2, mid_index (Array K: Index des Mittelpunkts je Kante in der Reihenfolge von keys)"""
    N = len(verts)
    keys = np.asarray(keys, dtype=np.int64)
    K = len(keys)
    kk = keys[:, 0] * N + keys[:, 1]
    order = np.argsort(kk)
    kks = kk[order]
    mid_sorted = N + order            # Index des Mittelpunkts zu sortierter Position
    newv = 0.5 * (verts[keys[:, 0]] + verts[keys[:, 1]])

    def lookup(u, v):
        lo = np.minimum(u, v)
        hi = np.maximum(u, v)
        k = lo * N + hi
        pos = np.clip(np.searchsorted(kks, k), 0, K - 1)
        found = kks[pos] == k
        return np.where(found, mid_sorted[pos], -1)
    f = faces.astype(np.int64)
    a, b, c = f[:, 0], f[:, 1], f[:, 2]
    m0, m1, m2 = lookup(a, b), lookup(b, c), lookup(c, a)
    code = (m0 >= 0).astype(np.int64) + 2 * (m1 >= 0) + 4 * (m2 >= 0)
    parts = []

    def add(mask, *tris):
        if not mask.any():
            return
        for t in tris:
            parts.append(np.stack([t[0][mask], t[1][mask], t[2][mask]], axis=1))
    add(code == 0, (a, b, c))
    add(code == 1, (a, m0, c), (m0, b, c))
    add(code == 2, (a, b, m1), (a, m1, c))
    add(code == 4, (a, b, m2), (m2, b, c))
    add(code == 3, (a, m0, c), (m0, b, m1), (m0, m1, c))
    add(code == 5, (a, m0, m2), (m0, b, c), (m0, c, m2))
    add(code == 6, (a, b, m2), (b, m1, m2), (m1, c, m2))
    add(code == 7, (a, m0, m2), (m0, b, m1), (m2, m1, c), (m0, m1, m2))
    faces2 = np.concatenate(parts, axis=0)
    verts2 = np.vstack([verts, newv])
    return verts2, faces2, N + np.arange(K)


SMOOTH_IT = int(os.environ.get('HC_SMIT', '8'))


def _taubin(verts, faces, w, iters):
    """Taubin-Glaettung (kein Schrumpfen); w in [0,1] je Punkt - flache Flaechen (w=0) bleiben exakt."""
    from scipy import sparse
    n = len(verts)
    i = np.concatenate([faces[:, 0], faces[:, 1], faces[:, 2], faces[:, 1], faces[:, 2], faces[:, 0]])
    j = np.concatenate([faces[:, 1], faces[:, 2], faces[:, 0], faces[:, 0], faces[:, 1], faces[:, 2]])
    Aadj = sparse.coo_matrix((np.ones(len(i)), (i, j)), shape=(n, n)).tocsr()
    Aadj.data[:] = 1.0
    deg = np.asarray(Aadj.sum(axis=1)).ravel()
    deg[deg == 0] = 1.0
    v = verts.copy()
    lam, mu = 0.55, -0.58
    for _ in range(iters):
        for f in (lam, mu):
            avg = (Aadj @ v) / deg[:, None]
            v = v + (f * w)[:, None] * (avg - v)
    return v


QUANT_MAX = int(os.environ.get('HC_QMAX', '32'))      # bis zu dieser Schrittzahl werden die Segmente eingerastet


def _slerp(a, b, t):
    """Sphaerische Interpolation (Zeilenweise), t je Zeile."""
    d = np.clip(np.einsum('ij,ij->i', a, b), -1.0, 1.0)
    om = np.arccos(d)
    so = np.sin(om)
    so = np.where(so < 1e-9, 1.0, so)
    ca = np.sin((1 - t) * om) / so
    cb = np.sin(t * om) / so
    return a * ca[:, None] + b * cb[:, None]


def _quantize(verts, nv, w, r, steps, contacts):
    """Normalen der Rundung auf N gleiche Winkelschritte einrasten (wie bei Tinkercad: 1 = Fase, 4 = vier gerade
    Flaechen ...): Kanten zwischen zwei Beruehrflaechen, Ecken (drei Beruehrflaechen) mit dreieckigem Winkelraster,
    das an den Kantenboegen exakt anschliesst."""
    idx = np.where((w > 0) & (np.linalg.norm(nv, axis=1) > 0.5))[0]
    if len(idx) == 0:
        return verts, 0
    E = verts[idx] - r * nv[idx]
    n123, cnt = contacts(np.ascontiguousarray(E, np.float64))          # bis zu drei Richtungen Kugelmitte -> Beruehrpunkt
    out = verts.copy()
    done = 0
    # ---- Kanten (zwei Beruehrflaechen)
    m = cnt == 2
    if m.any():
        ii = idx[m]
        a1, a2, nn, Em = n123[m, 0], n123[m, 1], nv[ii], E[m]
        dv = np.clip(np.einsum('ij,ij->i', a1, a2), -1.0, 1.0)
        phi = np.arccos(dv)
        ok = (phi > 0.12) & (phi < np.pi - 0.1)
        if ok.any():
            ii, a1, a2, nn, dv, phi, Em = ii[ok], a1[ok], a2[ok], nn[ok], dv[ok], phi[ok], Em[ok]
            u2 = a2 - dv[:, None] * a1
            u2 /= np.maximum(np.linalg.norm(u2, axis=1), 1e-12)[:, None]
            ang = np.arctan2(np.einsum('ij,ij->i', nn, u2), np.einsum('ij,ij->i', nn, a1))
            t = np.clip(ang / phi, 0.0, 1.0)
            Np = np.maximum(1, np.rint(steps * phi / (np.pi / 2.0))).astype(float)
            k = np.rint(t * Np)
            a = k * phi / Np
            nq = a1 * np.cos(a)[:, None] + u2 * np.sin(a)[:, None]
            out[ii] = Em + r * nq
            done += int(len(ii))
    # ---- Ecken (drei Beruehrflaechen): gleiche Normalen je Ecke -> Raster gemeinsam berechnen
    m3 = np.where(cnt == 3)[0]
    if len(m3):
        tri = n123[m3]                                                         # (K, 3, 3)
        # Reihenfolge der drei Richtungen: nach den gerundeten Zahlen (gleich an jedem Punkt derselben Ecke)
        key = np.rint(tri * 100.0).astype(np.int64) + 1000
        order = np.argsort((key[..., 0] * 4000 + key[..., 1]) * 4000 + key[..., 2], axis=1, kind='stable')
        tri = np.take_along_axis(tri, order[..., None], axis=1)
        _k, first, which = np.unique(np.rint(tri.reshape(len(tri), 9) * 100.0).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        which = which.ravel()
        for g_ in range(len(first)):
            A1, A2, A3 = tri[first[g_]]
            ph = [math.acos(max(-1.0, min(1.0, float(x)))) for x in (A1 @ A2, A2 @ A3, A1 @ A3)]
            if min(ph) < 0.12 or max(ph) > math.pi - 0.1:
                continue
            Nc = max(1, int(round(steps * (sum(ph) / 3.0) / (math.pi / 2.0))))
            # Gitterpunkte P(i,j): Bogen n2-n3 bei j/(i+j), dann zu n1 mit (N-i-j)/N
            i, j = np.nonzero(np.add.outer(np.arange(Nc + 1), np.arange(Nc + 1)) <= Nc)
            q = np.maximum(i + j, 1)
            base = _slerp(np.broadcast_to(A2, (len(i), 3)), np.broadcast_to(A3, (len(i), 3)), j / q)
            base /= np.linalg.norm(base, axis=1)[:, None]
            f = (Nc - i - j) / float(Nc)
            pts = np.where((f > 0)[:, None], _slerp(base, np.broadcast_to(A1, (len(i), 3)), f), base)
            pts[i + j == 0] = A1
            pts /= np.linalg.norm(pts, axis=1)[:, None]
            ids = m3[which == g_]
            vi = idx[ids]
            sims = nv[vi] @ pts.T
            best = pts[np.argmax(sims, axis=1)]
            out[vi] = E[ids] + r * best
            done += int(len(vi))
    return out, done


def _to_manifold(verts, faces, fcol):
    """Dreiecksnetz (gemeinsame Punkte) -> Manifold; bei einer Farbe ohne teures Zusammenfuehren."""
    faces = np.asarray(faces, dtype=np.uint32)
    for flip in (False, True):
        tv = faces[:, ::-1].copy() if flip else faces
        if len(np.unique(fcol)) == 1:
            vp = np.empty((len(verts), 4), dtype=np.float32)
            vp[:, :3] = verts
            vp[:, 3] = float(fcol[0])
            mesh = mf.Mesh(vert_properties=vp, tri_verts=tv)
            m = mf.Manifold(mesh)
            if m.status() != mf.Error.NoError:
                mesh = mf.Mesh(vert_properties=vp, tri_verts=tv)
                mesh.merge()
                m = mf.Manifold(mesh)
        else:
            P = verts[tv].reshape(-1, 3)
            vp = np.empty((len(P), 4), dtype=np.float32)
            vp[:, :3] = P
            vp[:, 3] = np.repeat(fcol.astype(np.float32), 3)
            mesh = mf.Mesh(vert_properties=vp, tri_verts=np.arange(len(P), dtype=np.uint32).reshape(-1, 3))
            mesh.merge()
            m = mf.Manifold(mesh)
        if m.status() == mf.Error.NoError and not m.is_empty() and m.volume() > 0:
            return m
    return None


def _expected_loss(edges, r):
    tot = 0.0
    for e in edges:
        phi = e['phi']
        tot += math.dist(e['C0'], e['C1']) * r * r * (math.tan(phi / 2) - phi / 2)
    return tot


VOX_DIV = float(os.environ.get('HC_VOX', '8'))      # Voxelgroesse h = r / VOX_DIV
INFL = float(os.environ.get('HC_INFL', '0.03'))     # Aufblaehen des Ersatzkoerpers (Anteil von r) gegen Naehte
CELL_MAX = float(os.environ.get('HC_CELLMAX', '30'))  # groesste Zelle (mm): fehlerhafte Zelle kostet nur ihr Stueck Rundung
MAX_CELLS = int(os.environ.get('HC_MAXCELLS', '2000'))
FINE_VOX = float(os.environ.get('HC_FINEVOX', '8e6'))   # Voxelbudget fuer die feine Aufloesung (sonst groeber)
H_COARSE = float(__import__('os').environ.get('HC_HCOARSE', '1.6'))   # groebste Voxelgroesse: Radius / H_COARSE
SAG = float(__import__('os').environ.get('HC_SAG', '0.0004'))   # maximale Sehnenabweichung der Rundung in mm
MAX_CONC = int(__import__('os').environ.get('HC_MAXCONC', '250'))   # mehr konkave Kanten: verrauscht, nicht auffuellen
CONC_K = float(__import__('os').environ.get('HC_CK', '1.0'))   # Auffuell-Radius relativ zum Rundungsradius


LOCAL_PROTECT = False    # True: Fehlerstellen nur oertlich (Wuerfel) beim Original lassen statt ganze Zellen verwerfen - mehr
#                          gerundet (Eisschaber 1 mm 81 statt 69 %), aber sichtbare Stufen an den Wuerfelgrenzen; daher aus
LOCAL_ROUNDS = 6
LOCAL_GRID = 2.0         # Rastergroesse der Schutzwuerfel (x r)
LOCAL_MARGIN = 1.0       # Rand um die Rasterzelle (x r, plus 0,3 mm)


def _mesh_of(final):
    try:
        mm = csg._to_manifold(csg._from_manifold(final, [None]), {}).to_mesh()     # gepruefte Geometrie = gespeicherte
    except Exception:   # noqa
        mm = final.to_mesh()
    return np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts)


def _bad_points(V, I, T0, V0, I0, r):
    from . import meshcheck
    bad = list(V[meshcheck.far_points(T0, V, 1.05 * r + 0.02)])
    nf = meshcheck.new_folds(V, I, V0, I0)
    return np.asarray(bad + list(nf)).reshape(-1, 3)


def _compose(work, cells, P=None):
    cut = mf.Manifold.batch_boolean([c[0] for c in cells], mf.OpType.Add)
    add = mf.Manifold.batch_boolean([c[1] for c in cells], mf.OpType.Add)
    return work - ((cut - add) - P) if P is not None else work - (cut - add)


def _drop_bad_cells(final, work, A, polys, cell_list, r, rounds=8):
    """Formtreue-Pruefung (hc.meshcheck) je Rechenzelle: Zellen, in denen das Ergebnis Falten/Laschen hat oder weiter als r vom
    Original abweicht, werden verworfen (dort bleibt das Original) - der Rest bleibt gerundet. Kein Neurechnen noetig."""
    from . import meshcheck
    T0 = meshcheck.tris_of(polys)
    m0 = A.to_mesh()
    V0, I0 = np.asarray(m0.vert_properties)[:, :3], np.asarray(m0.tri_verts)
    cells = list(cell_list)
    dropped = 0
    P = None
    clean = False
    F.LAST['protected'] = 0
    # 1. zuerst oertlich: um jede Fehlerstelle bleibt nur ein kleiner Wuerfel (Rastergroesse 2r, plus Rand) beim Original - die
    #    restliche Zelle bleibt gerundet (vorher fiel eine ganze 30-mm-Zelle wegen eines Punktes aus)
    if LOCAL_PROTECT and cells:
        cut = mf.Manifold.batch_boolean([c[0] for c in cells], mf.OpType.Add)
        add = mf.Manifold.batch_boolean([c[1] for c in cells], mf.OpType.Add)
        keys = set()
        _t0 = __import__('time').time()
        g = LOCAL_GRID * r
        h = 0.5 * g + LOCAL_MARGIN * r + 0.3
        for _k in range(LOCAL_ROUNDS):
            V, I = _mesh_of(final)
            pts = _bad_points(V, I, T0, V0, I0, r)
            if __import__('os').environ.get('HC_DBG_CHECK'):
                print('  Pruefung', _k, '%.1fs' % (__import__('time').time() - _t0), flush=True)
            if not len(pts):
                clean = True
                break
            new = {tuple(k) for k in np.floor(pts / g).astype(int).tolist()} - keys
            if not new:
                break
            keys |= new
            P = mf.Manifold.batch_boolean([mf.Manifold.cube([2 * h] * 3).translate(list((np.asarray(k) + 0.5) * g - h))
                                           for k in keys], mf.OpType.Add)
            final = work - ((cut - add) - P)
            if final.status() != mf.Error.NoError or final.is_empty():
                return None
            if __import__('os').environ.get('HC_DBG_CHECK'):
                print('  Schutz Runde', _k, 'Fehlerpunkte', len(pts), 'neue Wuerfel', len(new), '%.1fs' % (__import__('time').time() - _t0), flush=True)
        F.LAST['protected'] = len(keys)
    for _k in range(0 if clean else rounds):
        V, I = _mesh_of(final)
        pts = _bad_points(V, I, T0, V0, I0, r)
        if not len(pts):
            break
        keep = []
        for c in cells:
            lo_, hi_ = c[2] - 0.5, c[3] + 0.5           # Ersatzkoerper ragen etwas ueber ihre Zelle hinaus (Ueberlappung)
            if np.any(np.all((pts >= lo_) & (pts <= hi_), axis=1)):
                dropped += 1
            else:
                keep.append(c)
        if len(keep) == len(cells):
            if work is not A:
                # Fehler ausserhalb aller Zellen: stammen vom Auffuellen der Innenkanten -> ohne Auffuellen neu zusammensetzen
                work = A
                if not cells:
                    final = work
                    break
                final = _compose(work, cells, P)
                continue
            break
        cells = keep
        if not cells:
            final = work
            break
        final = _compose(work, cells, P)
        if final.status() != mf.Error.NoError or final.is_empty():
            return None
    F.LAST['skipped'] = dropped
    F.LAST['cells'] = len(cell_list)
    if __import__('os').environ.get('HC_DBG_CHECK'):
        print('Zellen', len(cell_list), 'verworfen', dropped, 'Groessen', sorted(set(tuple(np.round(c[3] - c[2], 0)) for c in cell_list))[:6])
    return final


def round_edges3(polys, r, min_deg=22.0, progress=None, steps=8):
    """-> (CPoly-Liste, Anzahl Kanten) oder None."""
    if not HAVE or not polys:
        return None
    r = max(0.1, min(float(r), 50.0))
    # Mehr Segmente als die Sehnenabweichung SAG (mm) verlangt, sind unsichtbar, blaehen das Netz aber um ein
    # Vielfaches auf (1 mm Radius: 20 Schritte = 0.0008 mm Abweichung -> 8 reichen fuer 0.004 mm)
    steps_eff = int(math.ceil(90.0 / math.degrees(2.0 * math.acos(max(0.0, 1.0 - SAG / r)))))
    steps = max(2, min(steps, steps_eff))
    colidx = {}
    A = csg._to_manifold(polys, colidx)
    if A is None:
        return None
    edges_all = F.find_sharp_edges(polys, min_deg)
    for thr in (30.0, 40.0, 50.0, 60.0):
        if len(edges_all) <= F.MAX_EDGES * 2:
            break
        min_deg = thr
        edges_all = F.find_sharp_edges(polys, thr)
    from . import fillet2 as _f2
    edges_all, _dup = _f2.drop_seams(edges_all, r)              # STL-Nahtstellen (doppelte Kanten) scharf lassen
    convex = [e for e in edges_all if e['convex']]
    F.LAST['min_deg'] = min_deg
    F.LAST['r'] = r
    F.LAST['clamped'] = False
    if not edges_all:
        return list(polys), 0
    v0 = A.volume()
    # konkave Kanten (Auffuellen) mit dem Rollkugel-Verfahren
    work = A
    if len(convex) < len(edges_all):
        from . import fillet2
        try:
            cedges = [e for e in edges_all]
            for e in cedges:
                e['r'] = r * (CONC_K if not e['convex'] else 1.0)
                e['col'] = e.get('col') or polys[0].col
            fillet2.EXACT = False
            B = fillet2._Builder(colidx)
            conc = [e for e in cedges if not e['convex']]
            work = fillet2._pass(A, cedges, False, max(4, min(steps, 24)), B, None)
            if work.status() != mf.Error.NoError or work.is_empty():
                return None
            # Plausibilitaet: Auffuellen darf nur wenig Material hinzufuegen (kleine Kehlen an den Kanten).
            # Bei verrauschten Netzen (Scans, Importe) entstehen sonst Klumpen und Rippen -> dann ohne Auffuellen.
            added = work.volume() - A.volume()
            exp_add = _expected_loss(conc, r)
            mn0, mx0 = A.bounding_box()[:3], A.bounding_box()[3:]
            mn1, mx1 = work.bounding_box()[:3], work.bounding_box()[3:]
            grew = any(mn1[i] < mn0[i] - 0.05 * r or mx1[i] > mx0[i] + 0.05 * r for i in range(3))
            if grew or added > 3.0 * exp_add + 0.002 * v0 or len(conc) > MAX_CONC:
                work = A
        except Exception:     # noqa
            return None
    cur_polys = polys
    if work is not A:
        colors0 = [None] * len(colidx)
        for c, i in colidx.items():
            colors0[i] = c
        cur_polys = csg._from_manifold(work, colors0)
    if not convex:
        colors = [None] * len(colidx)
        for c, i in colidx.items():
            colors[i] = c
        return csg._from_manifold(work, colors), len(edges_all)
    # Radius ggf. verkleinern, wenn zu viel Material verschwindet (duenne Waende)
    tris, nrm, tcol = _polys_to_tris(cur_polys, colidx)
    rr = r
    result = None
    for attempt in range(4):
        h = rr / VOX_DIV
        regions = _cluster_edges(convex, 3.0 * rr)
        cut = None
        add = None
        while True:
            ok = True
            plans = []
            total_vox = 0.0
            for mn, mx in regions:
                h_, cells = _plan(mn, mx, rr, h, convex)
                if cells is None:
                    ok = False
                    break
                pad_ = 1.5 * rr + 3 * h_
                for (cmn, cmx) in cells:
                    total_vox += float(np.prod([(cmx[k] - cmn[k] + 2 * pad_) / h_ + 1 for k in range(3)]))
                plans.append((mn, mx, h_, cells))
            lim_vox = FINE_VOX if h < rr / 3.2 - 1e-9 else MAX_TOTAL_VOX
            if ok and total_vox > lim_vox and h < rr / H_COARSE:
                # sehr grosse Flaeche / kleiner Radius: groebere Voxel (die Punkte werden ohnehin exakt auf die
                # Oberflaeche projiziert), statt auf das ungenauere Verfahren auszuweichen
                h = min(rr / H_COARSE, h * 1.08 * (total_vox / lim_vox) ** (1.0 / 3.0))
                continue
            break
        if not ok or total_vox > MAX_TOTAL_VOX:
            return None             # zu aufwendig (sehr kleiner Radius): schnelleres Verfahren verwenden
        n_cells = max(1, sum(len(c[3]) for c in plans))
        cell_budget = max(20000, int(MAX_TRIS_TOTAL / n_cells))
        cell_list = []                                     # (Schnittkasten, Ersatzkoerper, min, max) je Zelle
        for mn, mx, h_, cells in plans:
            ext = 1.5 * rr + h_
            for (cmn, cmx) in cells:
                res = _region(tris, nrm, tcol, cmn, cmx, rr, h_, steps, cell_budget)
                if res is None:
                    if INFL > 0:
                        continue                     # Zelle ohne Aenderung (oder nicht berechenbar): Original behalten
                    ok = False
                    break
                verts, faces, fcol, _imn, _imx = res
                m = _to_manifold(verts, faces, fcol)
                if m is None:
                    if INFL > 0:
                        continue
                    ok = False
                    break
                # Ersatzbereich: Kachel, nach aussen (Bereichsgrenze) um ext erweitert, innen buendig
                bmn = [cmn[k] - (ext if abs(cmn[k] - mn[k]) < 1e-9 else 0.0) for k in range(3)]
                bmx = [cmx[k] + (ext if abs(cmx[k] - mx[k]) < 1e-9 else 0.0) for k in range(3)]
                box = mf.Manifold.cube([bmx[k] - bmn[k] for k in range(3)]).translate(bmn)
                if len(cells) > 1:
                    if INFL > 0:
                        # benachbarte Zellen ueberlappen lassen (sonst haarfeine Spalte an der gemeinsamen Grenze: jede Zelle
                        # baut die Flaeche minimal anders nach); der Ersatzkoerper ist aufgeblaeht, Ueberlappung schadet nicht
                        ov = 3.0 * h_
                        m = m ^ mf.Manifold.cube([bmx[k] - bmn[k] + 2 * ov for k in range(3)]).translate([bmn[k] - ov for k in range(3)])
                    else:
                        m = m ^ box
                cut = box if cut is None else cut + box
                add = m if add is None else add + m
                cell_list.append((box, m, np.asarray(bmn), np.asarray(bmx)))
            if not ok:
                break
        if not ok:
            return None
        final = (work - (cut - add)) if INFL > 0 else (work - cut) + add
        if final.status() != mf.Error.NoError or final.is_empty():
            return None
        if INFL > 0 and 'nocheck' not in F.DBG:
            final = _drop_bad_cells(final, work, A, polys, cell_list, rr)
            if final is None:
                return None
        loss = v0 - final.volume() if work is A else work.volume() - final.volume()
        if loss <= 3.0 * _expected_loss(convex, rr) + 0.02 * v0 or attempt == 3:
            result = final
            break
        rr *= 0.7
        F.LAST['clamped'] = True
    if result is None:
        return None
    try:
        if 'nosimp' not in F.DBG:
            # erlaubte Abweichung = Sehnenfehler eines Segments (wenige Schritte -> kantig und wenig Polygone)
            seg = (math.pi / 2.0) / max(1, steps)
            floor = min(0.005, 0.15 / max(1, steps)) * min(rr, 6.0)       # hohe Schritte -> kleinere Toleranz
            tol = max(floor, rr * (1.0 - math.cos(seg / 2.0)) * 0.9)
            if steps <= QUANT_MAX:
                tol = 0.002 * min(rr, 6.0)        # Segmente sind eingerastet: nur Koplanares zusammenfassen
            simp = result.simplify(max(tol, 0.75 * SAG))
            if INFL > 0 and 'nocheck' not in F.DBG:
                # Vereinfachen darf keine neuen Falten erzeugen (sonst wuerde die Formtreue-Pruefung danach scheitern)
                from . import meshcheck
                m0_ = A.to_mesh()
                ms_ = csg._to_manifold(csg._from_manifold(simp, [None]), {})
                if ms_ is not None:
                    mm_ = ms_.to_mesh()
                    nf_ = meshcheck.new_folds(np.asarray(mm_.vert_properties)[:, :3], np.asarray(mm_.tri_verts),
                                              np.asarray(m0_.vert_properties)[:, :3], np.asarray(m0_.tri_verts))
                    if not len(nf_):
                        result = simp
            else:
                result = simp
    except Exception:    # noqa
        pass
    colors = [None] * len(colidx)
    for c, i in colidx.items():
        colors[i] = c
    try:
        # winzige lose Splitter und winzige Hohlraeume im Inneren (negatives Volumen) entfernen
        parts = result.decompose()
        if len(parts) > 1:
            keep = [p for p in parts if (p.volume() >= 0.5 * rr ** 3) or (p.volume() < 0 and -p.volume() >= 40.0 * rr ** 3)]
            if keep and len(keep) < len(parts):
                result = mf.Manifold.compose(keep)
    except Exception:    # noqa
        pass
    return csg._from_manifold(result, colors), len(edges_all)
