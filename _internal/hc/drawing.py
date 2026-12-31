# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Technische Zeichnung der Auswahl als PDF (seit 0.71.0).

Aus dem Dreiecksnetz der Objekte entstehen drei Ansichten nach Projektionsmethode 1 (Vorderansicht, Draufsicht darunter,
Seitenansicht von links rechts daneben) und ein Raumbild. Gezeichnet werden Knick-Kanten, Rand-Kanten und der Umriss je Ansicht;
verdeckte Kanten duenn gestrichelt (abschaltbar). Sichtbarkeit: Tiefenbild je Ansicht (numpy), Kanten werden stueckweise dagegen
geprueft. Bemaßt werden nur die Hauptmaße (Breite, Tiefe, Hoehe). Das PDF wird ohne fremde Bibliothek geschrieben (Linien als Vektoren,
Schrift Helvetica); dieselbe Zeichenliste kann auch als Bild (PIL) ausgegeben werden - fuer Tests und zum Ansehen."""
import datetime
import math
import os
import zlib

import numpy as np

from . import bigmesh, i18n, rustcore, version

SHEETS = {'A4': (297.0, 210.0), 'A3': (420.0, 297.0)}          # Querformat, mm
SCALES = [100, 50, 20, 10, 5, 2, 1, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001]
SHARP_DEG = 22.0          # ab diesem Knick ist eine Kante eine Koerperkante
RES = 1200                # Tiefenbild: Bildpunkte auf der laengeren Seite der Ansicht
KERN = True               # Tiefenbild in Rust (False: numpy, zum Vergleichen)
W_VIS, W_HID, W_THIN, W_FRAME = 0.5, 0.25, 0.18, 0.5           # Linienbreiten mm
DASH = (2.2, 1.1)
TXT = 3.5                 # Schrifthoehe Maßzahlen mm
VIEWS = {                 # Zeilen: nach rechts, nach oben, zum Betrachter
    'front': ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    'top': ((1, 0, 0), (0, 1, 0), (0, 0, 1)),
    'left': ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
    'back': ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    'right': ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
    'bottom': ((1, 0, 0), (0, -1, 0), (0, 0, -1)),
    'iso': ((0.7071067811865476, -0.7071067811865476, 0.0), (0.4082482904638631, 0.4082482904638631, 0.8164965809277261),
            (-0.5773502691896258, -0.5773502691896258, 0.5773502691896258)),
}
LABELS = {'front': 'Vorderansicht', 'top': 'Draufsicht', 'left': 'Seitenansicht von links', 'iso': 'Raumbild',
          'back': 'Rückansicht', 'right': 'Seitenansicht von rechts', 'bottom': 'Untersicht'}
ORTHO = ('front', 'top', 'left', 'back', 'right', 'bottom')
OPPOSITE = {'back': 'front', 'right': 'left', 'bottom': 'top'}
W_CENTER = 0.18
DASHDOT = (6.0, 1.2, 0.5, 1.2)          # Mittellinie: Strich - Punkt

# Helvetica-Zeichenbreiten (1/1000 der Schriftgroesse), Zeichen 32..126
_HW = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278,
       278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722,
       667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556,
       556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
_HX = {'ä': 556, 'ö': 556, 'ü': 556, 'Ä': 667, 'Ö': 778, 'Ü': 722, 'ß': 611, '×': 584, 'Ø': 778, '°': 400, 'é': 556, 'è': 556}


def text_width(s, size, bold=False):
    w = 0
    for ch in s:
        o = ord(ch)
        w += _HW[o - 32] if 32 <= o <= 126 else _HX.get(ch, 556)
    return w / 1000.0 * size * (1.06 if bold else 1.0)


def fmt(v, comma=True, digits=2):
    """Maßzahl: hoechstens zwei (digits) Nachkommastellen, ohne ueberfluessige Nullen."""
    s = ('%.*f' % (digits, round(float(v), digits) + 0.0)).rstrip('0').rstrip('.')
    if s in ('-0', ''):
        s = '0'
    return s.replace('.', ',') if comma else s


def scale_text(s):
    return '%g:1' % s if s >= 1 else '1:%g' % round(1.0 / s, 6)


# ---------------------------------------------------------------------------------------------------------------- Netz

def weld(P):
    """Dreiecksfeld (m, 3, 3) -> verschweisstes Netz (V (n, 3), T (m, 3)); entartete Dreiecke fallen weg."""
    P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
    if not len(P):
        return np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int64)
    diag = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0
    q = np.round((P - P.min(axis=0)) / (diag * 1e-6)).astype(np.int64)
    first, inv = bigmesh.uniq3(q)
    V = P[first]
    T = inv.reshape(-1, 3)
    ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
    T = T[ok]
    n = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    return V, T[np.linalg.norm(n, axis=1) > (diag * 1e-7) ** 2]


def mesh_from_polys(polys):
    """Liste (Ecken, Farbe) -> verschweisstes Netz."""
    tris = []
    for verts, _ in polys:
        a = verts[0]
        for i in range(1, len(verts) - 1):
            tris.append((a, verts[i], verts[i + 1]))
    return weld(tris)


def mesh_from_objs(objs):
    """Sichtbare Objekte -> Netz. Loecher werden von den Koerpern abgezogen; nur Loecher: sie selbst.
    Wenn alle Teile geschlossen sind, werden sie exakt vereinigt (manifold3d): sich durchdringende Koerper bekommen saubere
    Schnittkanten, innen Liegendes verschwindet. Sonst (offene Netze) werden die Dreiecke unveraendert genommen."""
    from . import scene as sc
    objs = [o for o in objs if not o.hidden]
    solids = [o for o in objs if not o.hole]
    holes = [o for o in objs if o.hole] if solids else []
    if not solids:
        solids = objs
    try:
        from . import hollow
        acc = None
        for o in solids:
            m = hollow.manifold_of(o)
            acc = m if acc is None else acc + m
        for o in holes:
            acc = acc - hollow.manifold_of(o)
        if acc is not None and not acc.is_empty():
            V, T = weld(hollow.arrays_of(acc))
            if len(T):
                return V, T
    except Exception:   # noqa
        pass
    polys = []
    for _, pl in sc._export_polys(objs, True):
        polys.extend(pl)
    if not polys:
        for o in objs:
            polys.extend(o.world_polys())
    return mesh_from_polys(polys)


def topology(V, T):
    """-> (Kanten (k, 2), t1, t2, fest): je Kante die zwei Nachbar-Dreiecke (oder -1) und ob sie immer gezeichnet wird
    (Knick ueber SHARP_DEG, Rand oder mehr als zwei Nachbarn). Dazu die Dreiecks-Normalen."""
    P = V[T]
    N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    ln = np.linalg.norm(N, axis=1)
    N = N / np.where(ln > 1e-300, ln, 1.0)[:, None]
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    tri = np.concatenate([np.arange(len(T))] * 3)
    key = np.sort(e, axis=1)
    code = key[:, 0] * (len(V) + 1) + key[:, 1]
    order = np.argsort(code, kind='stable')
    code, key, tri = code[order], key[order], tri[order]
    _, start, cnt = np.unique(code, return_index=True, return_counts=True)
    E = key[start]
    t1 = tri[start]
    t2 = np.where(cnt == 2, tri[np.minimum(start + 1, len(tri) - 1)], -1)
    two = cnt == 2
    dot = np.ones(len(E))
    dot[two] = np.einsum('ij,ij->i', N[t1[two]], N[t2[two]])
    fixed = (~two) | (dot < math.cos(math.radians(SHARP_DEG)))
    return E, t1, t2, fixed, N


# ------------------------------------------------------------------------------------------------------------ Ansicht

def _zbuffer(X, Y, Z, T, w, h):
    """Tiefenbild (groesser = naeher am Betrachter) durch dichtes Abtasten der Dreiecke. X, Y in Bildpunkten.
    Je Dreieck n Schritte entlang der laengsten Seite und m Schritte zur gegenueberliegenden Ecke hin (Faecher) - so kosten
    lange schmale Dreiecke (Zylinderwand) nicht mehr als ihre Flaeche. Rust (tiefe.rs) rechnet dasselbe Bit fuer Bit."""
    if KERN and hasattr(rustcore.R, 'tiefenbild'):
        x, y, z = (np.ascontiguousarray(q, dtype=np.float64) for q in (X, Y, Z))
        return rustcore.R.tiefenbild(x, y, z, np.ascontiguousarray(T, dtype=np.int64), w, h)
    buf = np.full(w * h, -np.inf, dtype=np.float32)
    P = np.stack([X[T], Y[T], Z[T]], axis=2)                  # (m, 3 Ecken, 3)
    l2 = np.stack([((P[:, (i + 1) % 3, :2] - P[:, i, :2]) ** 2).sum(1) for i in range(3)], axis=1)
    r = np.argmax(l2, axis=1)                                  # laengste Seite beginnt an Ecke r
    ar = np.arange(len(T))
    A, B, C = P[ar, r], P[ar, (r + 1) % 3], P[ar, (r + 2) % 3]
    L = np.sqrt(l2[ar, r])
    ab, ac = B[:, :2] - A[:, :2], C[:, :2] - A[:, :2]
    hgt = np.abs(ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]) / np.maximum(L, 1e-9)
    keep = hgt > 0.05                                          # hochkant stehende Flaechen verdecken nichts
    g = np.cumprod(np.r_[1.0, np.full(79, 1.25)])              # Schrittzahlen in Stufen von 25 % (wenig Ueberschuss)
    ln = np.searchsorted(g, np.maximum(1.0, L / 0.7))
    lm = np.searchsorted(g, np.maximum(1.0, hgt / 0.7))
    code = ln * 256 + lm
    A, B, C = A.astype(np.float32), B.astype(np.float32), C.astype(np.float32)
    for cd in np.unique(code[keep]):
        n, m = int(math.ceil(g[cd // 256] - 1e-9)), int(math.ceil(g[cd % 256] - 1e-9))
        idx = np.nonzero(keep & (code == cd))[0]
        s, t = np.meshgrid(np.arange(n + 1, dtype=np.float32) / n, np.arange(m + 1, dtype=np.float32) / m, indexing='ij')
        s, t = s.ravel()[None, :], t.ravel()[None, :]
        step = max(1, int(1500000 // s.shape[1]))
        for i in range(0, len(idx), step):
            k = idx[i:i + step]
            a, b, c = A[k], B[k], C[k]
            co = []
            for j in range(3):                                 # Punkt = Fusspunkt auf AB, von dort ein Stueck zur Ecke C
                base = a[:, j:j + 1] + s * (b[:, j] - a[:, j])[:, None]
                base += t * (c[:, j:j + 1] - base)
                co.append(base.ravel())
            ix = np.clip(co[0].astype(np.int32), 0, w - 1)
            iy = np.clip(co[1].astype(np.int32), 0, h - 1)
            np.maximum.at(buf, iy * w + ix, co[2])
    return buf.reshape(h, w)


def merge_collinear(vis, hid, ext):
    """Strecken, die auf derselben Geraden liegen, je Gerade zu moeglichst langen Stuecken vereinen (z. B. der Rand eines Kreises,
    der hochkant gesehen wird). Verdeckte Stuecke, ueber denen eine sichtbare Kante liegt, fallen weg. -> (sichtbar, verdeckt)"""
    S = np.concatenate([vis, hid]) if len(hid) else vis
    if len(S) < 2:
        return vis, hid
    flag = np.concatenate([np.zeros(len(vis), dtype=bool), np.ones(len(hid), dtype=bool)])
    d = S[:, 1] - S[:, 0]
    ln = np.hypot(d[:, 0], d[:, 1])
    ok = ln > ext * 1e-7
    S, flag, d, ln = S[ok], flag[ok], d[ok], ln[ok]
    d = d / ln[:, None]
    neg = (d[:, 0] < -1e-9) | ((np.abs(d[:, 0]) <= 1e-9) & (d[:, 1] < 0))
    d[neg] *= -1.0
    th = np.arctan2(d[:, 1], d[:, 0])
    th = np.where(th > math.pi / 2 - 1e-3, th - math.pi, th)      # senkrecht: +90 und -90 Grad sind dieselbe Gerade
    d = np.stack([np.cos(th), np.sin(th)], axis=1)
    mid = (S[:, 0] + S[:, 1]) / 2.0
    off = mid[:, 0] * -d[:, 1] + mid[:, 1] * d[:, 0]
    key = np.stack([np.round(th / 2e-3), np.round(off / max(ext * 4e-4, 1e-9))], axis=1).astype(np.int64)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = np.asarray(inv).ravel()
    single = cnt[inv] == 1
    outv, outh = [S[single & ~flag]], [S[single & flag]]
    order = np.argsort(inv, kind='stable')
    order = order[~single[order]]
    gid = inv[order]
    cuts = np.nonzero(np.diff(gid))[0] + 1
    eps = ext * 1e-5
    for grp in np.split(order, cuts):
        if not len(grp):
            continue
        dd = d[grp[int(np.argmax(ln[grp]))]]
        nn = np.array([-dd[1], dd[0]])
        o = float((mid[grp] @ nn).mean())
        t0, t1 = S[grp, 0] @ dd, S[grp, 1] @ dd
        lo_, hi_ = np.minimum(t0, t1), np.maximum(t0, t1)

        def union(mask):
            iv = sorted(zip(lo_[mask].tolist(), hi_[mask].tolist()))
            res = []
            for a, b in iv:
                if res and a <= res[-1][1] + eps:
                    res[-1][1] = max(res[-1][1], b)
                else:
                    res.append([a, b])
            return res

        uv = union(~flag[grp])
        uh = []
        for a, b in union(flag[grp]):                          # verdeckt minus sichtbar
            cur = a
            for va, vb in uv:
                if vb <= cur + eps or va >= b - eps:
                    continue
                if va > cur + eps:
                    uh.append([cur, va])
                cur = max(cur, vb)
            if cur < b - eps:
                uh.append([cur, b])
        base = nn * o
        for lst, out in ((uv, outv), (uh, outh)):
            if lst:
                a = np.array(lst)
                out.append(np.stack([base + a[:, :1] * dd, base + a[:, 1:] * dd], axis=1))
    return np.concatenate(outv), np.concatenate(outh)


def _chain(segs, tol):
    """Strecken (k, 2, 2) -> Linienzuege (Listen von Punkten): verbindet, was an den Enden zusammenhaengt, und laesst
    Zwischenpunkte auf einer Geraden weg. Doppelte Strecken fallen weg."""
    if not len(segs):
        return []
    q = np.round(segs / tol).astype(np.int64)
    ok = (q[:, 0] != q[:, 1]).any(1)
    segs, q = segs[ok], q[ok]
    if not len(segs):
        return []
    # Endpunkte nummerieren, doppelte Strecken weg (die erste bleibt), Nachbarn je Punkt (nur bei genau zwei geht es weiter)
    q = q - q.min((0, 1))
    _u, _first, nr = bigmesh.uniq((q[..., 0] * (int(q[..., 1].max()) + 1) + q[..., 1]).ravel())
    nr = nr.reshape(-1, 2)
    m = len(_u)
    _u, first, _inv = bigmesh.uniq(nr.min(1) * m + nr.max(1))
    first = np.sort(first)
    nr, xy = nr[first], segs[first].reshape(-1, 2)
    flach = nr.ravel()
    _u, first = np.unique(flach, return_index=True)
    pts = np.zeros((m, 2))
    pts[_u] = xy[first]
    grad = np.bincount(flach, minlength=m)
    nach = np.argsort(flach, kind='stable') // 2
    ab = np.cumsum(grad) - grad
    n0, n1 = nach[np.minimum(ab, len(nach) - 1)].tolist(), nach[np.minimum(ab + 1, len(nach) - 1)].tolist()
    pairs, pts, grad = nr.tolist(), pts.tolist(), grad.tolist()
    used = [False] * len(pairs)
    out = []

    def walk(i, frm):
        line = [frm]
        while True:
            used[i] = True
            a, b = pairs[i]
            nxt = b if a == frm else a
            line.append(nxt)
            if grad[nxt] != 2:
                return line
            j = n0[nxt] if n1[nxt] == i else n1[nxt]
            if used[j]:
                return line
            i, frm = j, nxt

    for start in (True, False):                               # erst von Enden/Verzweigungen aus, dann geschlossene Ringe
        for i in range(len(pairs)):
            if used[i]:
                continue
            a, b = pairs[i]
            if start:
                if grad[a] != 2:
                    out.append(walk(i, a))
                elif grad[b] != 2:
                    out.append(walk(i, b))
            else:
                out.append(walk(i, a))
    res = []
    for line in out:
        p = [pts[k] for k in line]
        r = [p[0]]
        for i in range(1, len(p) - 1):
            ax, ay = r[-1]
            bx, by = p[i]
            cx, cy = p[i + 1]
            cr = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            dt = (bx - ax) * (cx - bx) + (by - ay) * (cy - by)
            if abs(cr) > tol * math.hypot(cx - ax, cy - ay) * 0.5 or dt < 0:
                r.append(p[i])
        r.append(p[-1])
        res.append(r)
    return res


def closed_solid(V, T, t2):
    """Jede Kante hat zwei Nachbarn und der Rauminhalt ist positiv (Flaechen zeigen nach aussen)."""
    if not len(T) or not bool((t2 >= 0).all()):
        return False
    c = V.mean(axis=0)
    a, b, e = V[T[:, 0]] - c, V[T[:, 1]] - c, V[T[:, 2]] - c
    return float(np.einsum('ij,ij->i', a, np.cross(b, e)).sum()) > 0.0


def project(V, T, topo, view, hidden=True, res=RES):
    """Eine Ansicht rechnen -> dict(size=(b, h), vis=[Linienzuege], hid=[Linienzuege]) in Modell-mm, Ursprung links unten."""
    E, t1, t2, fixed, N = topo
    R = np.asarray(VIEWS[view] if isinstance(view, str) else view, dtype=np.float64)
    Q = V @ R.T
    lo, hi = Q.min(axis=0), Q.max(axis=0)
    Q = Q - np.array([lo[0], lo[1], 0.0])
    size = (float(hi[0] - lo[0]), float(hi[1] - lo[1]))
    ext = max(size[0], size[1], 1e-9)
    px = ext / res
    w, h = int(size[0] / px) + 5, int(size[1] / px) + 5
    X, Y, Z = Q[:, 0] / px + 2.0, Q[:, 1] / px + 2.0, Q[:, 2]
    d = N @ R[2]
    # geschlossener, richtig herum orientierter Koerper: abgewandte Flaechen liegen nie vorn -> nicht abtasten
    zb = _zbuffer(X, Y, Z, T[d > 0] if closed_solid(V, T, t2) else T, w, h)
    # dem Betrachter fernster Wert in der 3x3-Umgebung: eine Kante gilt erst als verdeckt, wenn ringsum etwas davor liegt
    pad = np.pad(zb, 1, mode='edge')
    zmin = zb.copy()
    for dy in range(3):
        for dx in range(3):
            np.minimum(zmin, pad[dy:dy + h, dx:dx + w], out=zmin)
    # Kanten: feste + Umriss (ein Nachbar zeigt zum Betrachter, der andere weg)
    s = np.sign(np.where(np.abs(d) < 1e-9, 0.0, d))
    s1 = s[t1]
    s2 = np.where(t2 >= 0, s[np.maximum(t2, 0)], 0.0)
    sil = (t2 >= 0) & (s1 * s2 <= 0) & ((s1 != 0) | (s2 != 0))
    use = fixed | sil
    a, b = E[use, 0], E[use, 1]
    P0 = np.stack([X[a], Y[a], Z[a]], axis=1)
    P1 = np.stack([X[b], Y[b], Z[b]], axis=1)
    lpx = np.hypot(P1[:, 0] - P0[:, 0], P1[:, 1] - P0[:, 1])
    ok = lpx > 1e-4
    P0, P1, lpx = P0[ok], P1[ok], lpx[ok]
    k = np.clip(np.ceil(lpx / 3.0), 1, 600).astype(np.int64)
    eid = np.repeat(np.arange(len(k)), k)
    first = np.concatenate([[0], np.cumsum(k)[:-1]])
    j = np.arange(len(eid)) - first[eid]
    tm = (j + 0.5) / k[eid]
    S = P0[eid] + tm[:, None] * (P1[eid] - P0[eid])
    ix = np.clip(S[:, 0].astype(np.int64), 0, w - 1)
    iy = np.clip(S[:, 1].astype(np.int64), 0, h - 1)
    tol = 3.5 * px + max(float(hi[2] - lo[2]), ext) * 1e-4          # hohle Kanten liegen etwas hinter ihren Nachbarn
    seen = S[:, 2] >= zmin[iy, ix] - tol
    cnt = np.add.reduceat(seen.astype(np.int64), first) if len(first) else np.zeros(0, dtype=np.int64)
    A2, B2 = P0[:, :2], P1[:, :2]
    vis, hid = [A2[cnt == k], B2[cnt == k]], [A2[cnt == 0], B2[cnt == 0]]
    m = np.nonzero(((cnt > 0) & (cnt < k))[eid])[0]           # teils verdeckt: in Stuecke teilen, wo die Sicht wechselt
    neu = np.ones(len(m) + 1, dtype=bool)
    neu[1:-1] = (eid[m[1:]] != eid[m[:-1]]) | (seen[m[1:]] != seen[m[:-1]])
    neu = np.nonzero(neu)[0]
    i0, i1 = m[neu[:-1]], m[neu[1:] - 1]                       # erster und letzter Pruefpunkt jedes Stuecks
    e, fl = eid[i0], seen[i0]
    pa = A2[e] + (j[i0] / k[e])[:, None] * (B2[e] - A2[e])
    pb = A2[e] + ((j[i1] + 1) / k[e])[:, None] * (B2[e] - A2[e])

    def pack(lst, xa, xb):
        return (np.stack([np.concatenate([lst[0], xa]), np.concatenate([lst[1], xb])], axis=1) - 2.0) * px
    sv, sh = pack(vis, pa[fl], pb[fl]), pack(hid, pa[~fl], pb[~fl])
    tolc = ext * 2e-5
    sv, sh = merge_collinear(sv, sh if hidden else sh[:0], ext)
    vl = _chain(sv, tolc)
    hl = _chain(sh, tolc) if hidden and len(sh) else []
    return {'size': size, 'vis': vl, 'hid': hl, 'R': R, 'lo': (float(lo[0]), float(lo[1]))}


# ----------------------------------------------------------------------------------------------------------- Zeichenliste

class Sheet:
    """Zeichenliste in Blatt-mm (Ursprung links unten, y nach oben)."""

    def __init__(self, w, h, title='Zeichnung'):
        self.w, self.h, self.title = w, h, title
        self.items = []

    def line(self, pts, width=W_THIN, dash=None, gray=0.0):
        self.items.append(('line', [(float(x), float(y)) for x, y in pts], width, dash, gray))

    def poly(self, pts, gray=0.0):
        self.items.append(('poly', [(float(x), float(y)) for x, y in pts], gray))

    def circle(self, x, y, r, width=W_THIN, gray=0.0):
        self.items.append(('circle', float(x), float(y), float(r), width, gray))

    def text(self, x, y, s, size=TXT, anchor='start', angle=0.0, bold=False, gray=0.0, mono=False):
        self.items.append(('text', float(x), float(y), str(s), size, anchor, angle, bold, gray, mono))

    # ------------------------------------------------------------------ PDF
    def content(self):
        """Inhalt der Seite als (gepackter) PDF-Datenstrom."""
        o = ['q', '2.834646 0 0 2.834646 0 0 cm', '1 J 1 j']
        f = lambda v: ('%.3f' % v).rstrip('0').rstrip('.') or '0'   # noqa
        for it in self.items:
            if it[0] == 'line':
                _, pts, width, dash, gray = it
                o.append('%s w %s G' % (f(width), f(gray)))
                o.append('[%s] 0 d' % ' '.join(f(v) for v in dash) if dash else '[] 0 d')
                o.append(' '.join('%s %s %s' % (f(x), f(y), 'm' if i == 0 else 'l') for i, (x, y) in enumerate(pts)) + ' S')
            elif it[0] == 'poly':
                _, pts, gray = it
                o.append('%s g' % f(gray))
                o.append(' '.join('%s %s %s' % (f(x), f(y), 'm' if i == 0 else 'l') for i, (x, y) in enumerate(pts)) + ' h f')
            elif it[0] == 'circle':
                _, x, y, r, width, gray = it
                c = 0.5522847498 * r
                o.append('%s w %s G [] 0 d' % (f(width), f(gray)))
                o.append('%s %s m' % (f(x + r), f(y)))
                for (x1, y1, x2, y2, x3, y3) in ((x + r, y + c, x + c, y + r, x, y + r), (x - c, y + r, x - r, y + c, x - r, y),
                                                 (x - r, y - c, x - c, y - r, x, y - r), (x + c, y - r, x + r, y - c, x + r, y)):
                    o.append('%s %s %s %s %s %s c' % (f(x1), f(y1), f(x2), f(y2), f(x3), f(y3)))
                o.append('h S')
            else:
                _, x, y, s, size, anchor, angle, bold, gray, mono = it
                wd = 0.6 * size * len(s) if mono else text_width(s, size, bold)
                off = 0.0 if anchor == 'start' else (wd / 2.0 if anchor == 'middle' else wd)
                ca, sa = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                x, y = x - off * ca, y - off * sa
                raw = s.encode('cp1252', 'replace').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
                o.append('BT /F%d %s Tf %s g %s %s %s %s %s %s Tm (%s) Tj ET'
                         % (3 if mono else (2 if bold else 1), f(size), f(gray), f(ca), f(sa), f(-sa), f(ca), f(x), f(y), raw.decode('latin-1')))
        o.append('Q')
        return zlib.compress('\n'.join(o).encode('latin-1'), 6)

    def pdf_bytes(self):
        return pdf_document([self])

    def save_pdf(self, path):
        return save_pdf(path, [self])

    # ------------------------------------------------------------------ Bild
    def image(self, dpi=150):
        from PIL import Image, ImageDraw
        k = dpi / 25.4
        W, H = int(round(self.w * k)), int(round(self.h * k))
        im = Image.new('RGB', (W, H), 'white')
        dr = ImageDraw.Draw(im)
        X = lambda x: x * k           # noqa
        Y = lambda y: H - y * k       # noqa
        fonts = {}

        def font(size, bold):
            key = (round(size * k), bold)
            if key not in fonts:
                from .textgen import file_font
                fonts[key] = file_font(('cour.ttf' if bold == 'mono' else ('arialbd.ttf' if bold else 'arial.ttf'),), max(4, key[0]))
            return fonts[key]

        for it in self.items:
            if it[0] == 'line':
                _, pts, width, dash, gray = it
                col = (int(gray * 255),) * 3
                wd = max(1, int(round(width * k)))
                if not dash:
                    dr.line([(X(x), Y(y)) for x, y in pts], fill=col, width=wd, joint='curve')
                    continue
                for (ax, ay, bx, by) in dash_pieces(pts, dash):
                    dr.line([(X(ax), Y(ay)), (X(bx), Y(by))], fill=col, width=wd)
            elif it[0] == 'poly':
                dr.polygon([(X(x), Y(y)) for x, y in it[1]], fill=(int(it[2] * 255),) * 3)
            elif it[0] == 'circle':
                _, x, y, r, width, gray = it
                dr.ellipse([X(x - r), Y(y + r), X(x + r), Y(y - r)], outline=(int(gray * 255),) * 3, width=max(1, int(round(width * k))))
            else:
                _, x, y, s, size, anchor, angle, bold, gray, mono = it
                fn = font(size, 'mono' if mono else bold)
                col = (int(gray * 255),) * 3
                an = {'start': 'ls', 'middle': 'ms', 'end': 'rs'}[anchor]
                if abs(angle) < 1e-6:
                    try:
                        dr.text((X(x), Y(y)), s, fill=col, font=fn, anchor=an)
                    except Exception:   # noqa
                        dr.text((X(x), Y(y) - size * k), s, fill=col, font=fn)
                    continue
                tw = int(dr.textlength(s, font=fn)) + 8
                th = int(size * k * 2.4) + 8
                tmp = Image.new('L', (2 * tw, 2 * th), 0)
                try:
                    ImageDraw.Draw(tmp).text((tw, th), s, fill=255, font=fn, anchor=an)
                except Exception:   # noqa
                    ImageDraw.Draw(tmp).text((tw, th - size * k), s, fill=255, font=fn)
                tmp = tmp.rotate(angle, resample=Image.BICUBIC, expand=False)
                im.paste(col, (int(X(x)) - tw, int(Y(y)) - th), tmp)
        return im


def dash_pieces(pts, pattern):
    """Linienzug nach Strichmuster (Strich, Luecke, Strich, Luecke ...) in Stuecke teilen -> (ax, ay, bx, by)."""
    out = []
    k, left = 0, float(pattern[0])
    for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
        ln = math.hypot(bx - ax, by - ay)
        t = 0.0
        while ln - t > 1e-9:
            step = min(left, ln - t)
            if k % 2 == 0:
                out.append((ax + (bx - ax) * t / ln, ay + (by - ay) * t / ln, ax + (bx - ax) * (t + step) / ln, ay + (by - ay) * (t + step) / ln))
            t += step
            left -= step
            if left <= 1e-9:
                k = (k + 1) % len(pattern)
                left = float(pattern[k])
    return out


def pdf_document(sheets):
    """Mehrere Blaetter -> ein PDF (je Blatt eine Seite)."""
    k = 72.0 / 25.4
    n = len(sheets)
    ttl = sheets[0].title.encode('cp1252', 'replace').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')
    objs = [b'<< /Type /Catalog /Pages 2 0 R >>',
            ('<< /Type /Pages /Kids [%s] /Count %d >>' % (' '.join('%d 0 R' % (7 + 2 * i) for i in range(n)), n)).encode('ascii'),
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
            b'<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>',
            b'<< /Title (' + ttl + b') /Creator (HoneyCAD ' + version.VERSION.encode('ascii') + b') /Producer (HoneyCAD) >>']
    for i, sh in enumerate(sheets):
        stream = sh.content()
        objs.append(('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R '
                     '/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> >>' % (sh.w * k, sh.h * k, 8 + 2 * i)).encode('ascii'))
        objs.append(b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(stream) + stream + b'\nendstream')
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offs = []
    for i, body in enumerate(objs):
        offs.append(len(out))
        out += b'%d 0 obj\n' % (i + 1) + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n' % (len(objs) + 1) + b'0000000000 65535 f \n'
    for q in offs:
        out += b'%010d 00000 n \n' % q
    out += b'trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objs) + 1, xref)
    return bytes(out)


def save_pdf(path, sheets):
    data = pdf_document(sheets)
    with open(path, 'wb') as fh:
        fh.write(data)
    return len(data)


# ------------------------------------------------------------------------------------------------------------- Bemaßung

def _arrow(sh, x, y, dx, dy, ln=2.6, half=0.45):
    """Gefuellte Pfeilspitze mit der Spitze in (x, y), zeigt in Richtung (dx, dy)."""
    nx, ny = -dy, dx
    sh.poly([(x, y), (x - dx * ln + nx * half, y - dy * ln + ny * half), (x - dx * ln - nx * half, y - dy * ln - ny * half)])


def dim_h(sh, x1, x2, y_obj, y_line, text):
    """Waagerechtes Maß zwischen x1 und x2; Maßlinie auf y_line, Hilfslinien vom Koerper (y_obj) dorthin."""
    sg = 1.0 if y_line >= y_obj else -1.0
    for x in (x1, x2):
        sh.line([(x, y_obj + sg * 1.0), (x, y_line + sg * 1.5)], W_THIN)
    tw = text_width(text, TXT)
    if x2 - x1 >= max(7.0, tw + 6.0):
        sh.line([(x1, y_line), (x2, y_line)], W_THIN)
        _arrow(sh, x1, y_line, -1, 0)
        _arrow(sh, x2, y_line, 1, 0)
        sh.text((x1 + x2) / 2.0, y_line + 1.0, text, TXT, 'middle')
    else:                                                      # zu eng: Pfeile von aussen, Zahl rechts daneben
        sh.line([(x1 - 6.0, y_line), (x2 + 6.0 + tw + 1.5, y_line)], W_THIN)
        _arrow(sh, x1, y_line, 1, 0)
        _arrow(sh, x2, y_line, -1, 0)
        sh.text(x2 + 6.5, y_line + 1.0, text, TXT, 'start')


def dim_v(sh, y1, y2, x_obj, x_line, text):
    """Senkrechtes Maß zwischen y1 und y2; Zahl von rechts lesbar (um 90 Grad gedreht)."""
    sg = 1.0 if x_line >= x_obj else -1.0
    for y in (y1, y2):
        sh.line([(x_obj + sg * 1.0, y), (x_line + sg * 1.5, y)], W_THIN)
    tw = text_width(text, TXT)
    if y2 - y1 >= max(7.0, tw + 6.0):
        sh.line([(x_line, y1), (x_line, y2)], W_THIN)
        _arrow(sh, x_line, y1, 0, -1)
        _arrow(sh, x_line, y2, 0, 1)
        sh.text(x_line - 1.0, (y1 + y2) / 2.0, text, TXT, 'middle', 90.0)
    else:
        sh.line([(x_line, y1 - 6.0), (x_line, y2 + 6.0 + tw + 1.5)], W_THIN)
        _arrow(sh, x_line, y1, 0, 1)
        _arrow(sh, x_line, y2, 0, -1)
        sh.text(x_line - 1.0, y2 + 6.5, text, TXT, 'start', 90.0)


# --------------------------------------------------------------------------------------------------------------- Blatt

FRAME = (20.0, 10.0, 10.0, 10.0)        # Rand links, rechts, oben, unten
TB_W, TB_H = 112.0, 30.0                # Schriftfeld
PAD_L, PAD_T, GAP = 22.0, 17.0, 26.0
PAD_T_TIGHT, GAP_TIGHT = 15.0, 16.0     # enger gestellt, wenn dadurch der naechstgroessere Maßstab aufs Blatt passt


def _layout(size, W, D, H, iso, s, tight=False):
    """Lage der Ansichten bei Maßstab s -> dict oder None, wenn es nicht passt. iso = Groesse des Raumbilds in Modell-mm."""
    sw, shh = size
    x0, x1, y0, y1 = FRAME[0], sw - FRAME[1], FRAME[3], shh - FRAME[2]
    tbx, tby = x1 - TB_W, y0 + TB_H
    gap, pad_t = (GAP_TIGHT, PAD_T_TIGHT) if tight else (GAP, PAD_T)
    fx, ftop = x0 + PAD_L, y1 - pad_t
    fy = ftop - H * s
    ty = fy - gap - D * s
    lx = fx + W * s + gap
    if lx + D * s + 6.0 > x1 or ty - 9.0 < y0:
        return None
    if fx + W * s + 4.0 > tbx and ty - 9.0 < tby:              # Draufsicht im Schriftfeld
        return None
    if lx + D * s + 4.0 > tbx and fy - 9.0 < tby:              # Seitenansicht im Schriftfeld
        return None
    best = None
    for (ax0, ax1, ay0, ay1) in ((lx + D * s + 14.0, x1 - 6.0, tby + 11.0, y1 - 8.0),
                                 (max(fx + W * s + 14.0, x0 + 6.0), x1 - 6.0, tby + 11.0, fy - 15.0)):
        bw, bh = ax1 - ax0, ay1 - ay0
        if bw < 12.0 or bh < 12.0:
            continue
        si = min(s, bw / max(iso[0], 1e-9), bh / max(iso[1], 1e-9))
        if best is None or si > best[0]:
            best = (si, ax0, ax1, ay0, ay1)
    return {'front': (fx, fy), 'top': (fx, ty), 'left': (lx, fy), 'iso': best}


def new_sheet(size, title):
    sh = Sheet(size[0], size[1], title)
    x0, x1, y0, y1 = FRAME[0], size[0] - FRAME[1], FRAME[3], size[1] - FRAME[2]
    sh.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], W_FRAME)
    sh.meta = {}
    return sh


def title_block(sh, name, scale_txt, dims_txt, content, page, pages, comma=True, tr=None, source=''):
    """Schriftfeld unten rechts."""
    tr = tr or (lambda t: t)
    x1, y0 = sh.w - FRAME[1], FRAME[3]
    bx, by = x1 - TB_W, y0
    c1, c2 = bx + 42.0, bx + 78.0
    sh.line([(bx, by), (bx, by + TB_H), (x1, by + TB_H)], W_FRAME)
    sh.line([(bx, by + 10.0), (x1, by + 10.0)], W_THIN)
    sh.line([(bx, by + 20.0), (x1, by + 20.0)], W_THIN)
    sh.line([(c2, by), (c2, by + TB_H)], W_THIN)
    sh.line([(c1, by + 10.0), (c1, by + 20.0)], W_THIN)

    def cell(x, y, head, val, wmax, bold=False, big=3.4):
        sh.text(x + 1.5, y + 7.2, tr(head), 2.0, gray=0.4)
        if text_width(val, big, bold) > wmax - 3.0:
            while len(val) > 3 and text_width(val + '...', big, bold) > wmax - 3.0:
                val = val[:-1]
            val = val.rstrip() + '...'
        sh.text(x + 1.5, y + 2.2, val, big, bold=bold)

    cell(bx, by + 20.0, 'Benennung', name, c2 - bx, bold=True, big=4.2)
    cell(c2, by + 20.0, 'Maßstab', scale_txt, x1 - c2, bold=True, big=4.2)
    cell(bx, by + 10.0, 'Maße B × T × H (mm)', dims_txt, c1 - bx, big=3.0)
    cell(c1, by + 10.0, 'Datum', datetime.date.today().strftime('%d.%m.%Y' if i18n.LANG == 'de' else '%Y-%m-%d'), c2 - c1)
    cell(c2, by + 10.0, 'Projektion', tr('Methode 1'), x1 - c2 - 14.0, big=2.8)
    cell(bx, by, 'Inhalt', content + ((' · ' + source) if source else ''), c2 - bx, big=2.8)
    sh.text(c2 + 1.5, by + 7.2, '%s · HoneyCAD %s' % (tr('Blatt'), version.VERSION), 2.0, gray=0.4)
    sh.text(c2 + 1.5, by + 2.2, '%d / %d' % (page, pages), 3.4)
    # Sinnbild Projektionsmethode 1: Kegelstumpf (schmales Ende links), Kreise rechts daneben
    sx, sy = x1 - 13.5, by + 15.0
    sh.line([(sx, sy - 1.3), (sx + 5.0, sy - 2.6), (sx + 5.0, sy + 2.6), (sx, sy + 1.3), (sx, sy - 1.3)], W_THIN)
    sh.circle(sx + 9.0, sy, 2.6)
    sh.circle(sx + 9.0, sy, 1.3)


def compute_views(V, T, hidden=True, keys=('front', 'top', 'left', 'iso')):
    topo = topology(V, T)
    from . import kerne                                  # 0.143.0: Ansichten gleichzeitig (Ergebnis gleich, Reihenfolge fest)
    return dict(zip(keys, kerne.map_ordered(lambda k: project(V, T, topo, k, hidden=(hidden and k != 'iso')), keys)))


def build(V, T, name='Objekt', sheet='A4', scale=None, hidden=True, comma=True, labels=None, source='', views=None, stamp=True):
    """Netz -> Uebersichtsblatt (Sheet). scale=None: groesster Norm-Maßstab, der auf das Blatt passt."""
    tr = labels or (lambda t: t)
    size = SHEETS.get(sheet, SHEETS['A4'])
    if not len(T):
        raise ValueError('Nichts zu zeichnen')
    lo, hi = V.min(axis=0), V.max(axis=0)
    W, D, H = [float(v) for v in (hi - lo)]
    views = views or compute_views(V, T, hidden)
    iso = views['iso']['size']
    lay = None
    if scale:
        lay = _layout(size, W, D, H, iso, float(scale))
        s = float(scale)
    if lay is None:
        fits = [(sc_, _layout(size, W, D, H, iso, sc_) or _layout(size, W, D, H, iso, sc_, True)) for sc_ in SCALES]
        fits = [(sc_, l) for sc_, l in fits if l is not None]
        if not fits:
            raise ValueError('Objekt passt in keinem Maßstab auf das Blatt')
        good = [(sc_, l) for sc_, l in fits if l['iso'] and l['iso'][0] >= 0.5 * sc_]
        s, lay = (good or fits)[0]
    sh = new_sheet(size, '%s - %s' % (tr('Technische Zeichnung'), name))

    def put(key, ox, oy, sc_):
        v = views[key]
        for ln in v['hid']:
            sh.line([(ox + x * sc_, oy + y * sc_) for x, y in ln], W_HID, DASH)
        for ln in v['vis']:
            sh.line([(ox + x * sc_, oy + y * sc_) for x, y in ln], W_VIS)
        sh.text(ox + v['size'][0] * sc_ / 2.0, oy - 6.5, tr(LABELS[key]), 2.6, 'middle', gray=0.35)

    fx, fy = lay['front']
    put('front', fx, fy, s)
    put('top', lay['top'][0], lay['top'][1], s)
    put('left', lay['left'][0], lay['left'][1], s)
    if lay['iso']:
        si, ax0, ax1, ay0, ay1 = lay['iso']
        put('iso', (ax0 + ax1 - iso[0] * si) / 2.0, (ay0 + ay1 - iso[1] * si) / 2.0, si)
    dim_h(sh, fx, fx + W * s, fy + H * s, fy + H * s + 9.0, fmt(W, comma))
    dim_v(sh, fy, fy + H * s, fx, fx - 10.0, fmt(H, comma))
    dim_v(sh, lay['top'][1], lay['top'][1] + D * s, fx, fx - 10.0, fmt(D, comma))
    sh.meta = dict(content=tr('Übersicht'), scale=scale_text(s))
    sh.info = {'scale': s, 'size': (W, D, H), 'sheet': sheet if sheet in SHEETS else 'A4',
               'lines': sum(len(v['vis']) + len(v['hid']) for v in views.values()), 'views': views, 'layout': lay, 'pages': 1}
    if stamp:
        title_block(sh, name, scale_text(s), '%s × %s × %s' % (fmt(W, comma), fmt(D, comma), fmt(H, comma)), sh.meta['content'], 1, 1,
                    comma, tr, source)
    return sh


# ------------------------------------------------------------------------------------------------- Formen erkennen

def _fit_circle(P):
    """Ausgleichskreis -> (mx, my, r, groesste Abweichung)"""
    x, y = P[:, 0], P[:, 1]
    A = np.stack([2.0 * x, 2.0 * y, np.ones(len(P))], axis=1)
    sol = np.linalg.lstsq(A, x * x + y * y, rcond=None)[0]
    cx, cy = float(sol[0]), float(sol[1])
    r = math.sqrt(max(float(sol[2]) + cx * cx + cy * cy, 0.0))
    return cx, cy, r, float(np.abs(np.hypot(x - cx, y - cy) - r).max())


def split_line(pts, ext):
    """Linienzug -> Stuecke: ('line', a, b), ('arc', mx, my, r, Punkte), ('curve', Punkte).
    Bogen: mindestens 3 etwa gleich lange Sehnen, alle Ecken auf einem Kreis, Sehne hoechstens 0,55 r (ab Zwoelfeck) -
    ein Sechskant bleibt so ein Sechskant."""
    P = np.asarray(pts, dtype=np.float64)
    n = len(P)
    seg = np.hypot(P[1:, 0] - P[:-1, 0], P[1:, 1] - P[:-1, 1])
    minlen = max(0.3, ext * 0.004)
    out, curve = [], []

    def flush():
        if len(curve) >= 2:
            out.append(('curve', np.array(curve)))
        curve.clear()

    i = 0
    while i < n - 1:
        best = None
        j = i + 3
        while j <= n - 1:
            sl = seg[i:j]
            if sl.max() > 1.8 * sl.min():
                break
            cx, cy, r, res = _fit_circle(P[i:j + 1])
            if r > 20.0 * ext or res > max(0.01, 0.003 * r) or sl.max() > 0.55 * r:
                break
            best = (cx, cy, r, j)
            j += 1 if j - i < 40 else 8                         # lange Boegen in groesseren Schritten pruefen
        if best is not None:
            cx, cy, r, j = best
            flush()
            out.append(('arc', cx, cy, r, P[i:j + 1]))
            i = j
            continue
        if seg[i] >= minlen:
            flush()
            out.append(('line', P[i], P[i + 1]))
        else:
            if not curve:
                curve.append(P[i])
            curve.append(P[i + 1])
        i += 1
    flush()
    return out


def features(view):
    """Ansicht -> dict(circles, arcs, lines, curves, hs, vs): alles, was bemaßt wird. Koordinaten h (waagerecht), v (senkrecht)
    ab der linken unteren Ecke der Ansicht, in mm. hidden=True: nur als verdeckte Kante zu sehen."""
    Wv, Hv = view['size']
    ext = max(Wv, Hv, 1e-9)
    q = max(0.02, ext * 2e-4)
    rnd = {}
    lines = {}
    curves = []
    for hid, lst in ((False, view['vis']), (True, view['hid'])):
        for ln in lst:
            for it in split_line(ln, ext):
                if it[0] == 'arc':
                    _, cx, cy, r, run = it
                    key = (int(round(cx / q)), int(round(cy / q)), int(round(r / q)))
                    for dk in ((0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
                        k2 = (key[0] + dk[0], key[1] + dk[1], key[2] + dk[2])
                        if k2 in rnd:
                            key = k2
                            break
                    e = rnd.setdefault(key, dict(cx=cx, cy=cy, r=r, bins=np.zeros(720, dtype=bool), hidden=True))
                    ang = np.degrees(np.unwrap(np.arctan2(run[:, 1] - cy, run[:, 0] - cx)))
                    a0, a1 = (ang[0], ang[-1]) if ang[-1] >= ang[0] else (ang[-1], ang[0])
                    if a1 - a0 >= 359.0:
                        e['bins'][:] = True
                    else:
                        b0, b1 = int(math.floor(a0 * 2.0 + 1e-6)), int(math.ceil(a1 * 2.0 - 1e-6))
                        e['bins'][np.arange(b0, max(b1, b0 + 1)) % 720] = True
                    e['hidden'] = e['hidden'] and hid
                elif it[0] == 'line':
                    a, b = (round(float(it[1][0]), 3), round(float(it[1][1]), 3)), (round(float(it[2][0]), 3), round(float(it[2][1]), 3))
                    key = (a, b) if a <= b else (b, a)
                    lines[key] = lines.get(key, True) and hid
                else:
                    P = it[1]
                    curves.append((float(P[:, 0].min()), float(P[:, 1].min()), float(P[:, 0].max()), float(P[:, 1].max()), len(P), hid))
    circles, arcs = [], []
    for e in rnd.values():
        cov = int(e['bins'].sum())
        if cov >= 700:
            circles.append(dict(cx=e['cx'], cy=e['cy'], r=e['r'], hidden=e['hidden']))
            continue
        b = e['bins']
        idx = np.nonzero(~b)[0]                                # groesste Luecke suchen: der Bogen ist der Rest
        gaps = np.split(idx, np.nonzero(np.diff(idx) != 1)[0] + 1)
        if len(gaps) > 1 and gaps[0][0] == 0 and gaps[-1][-1] == 719:
            gaps[0] = np.concatenate([gaps[-1], gaps[0]])
            gaps.pop()
        g = max(gaps, key=len)
        a0, a1 = ((int(g[-1]) + 1) % 720) / 2.0, int(g[0]) / 2.0
        if a1 <= a0:
            a1 += 360.0
        arcs.append(dict(cx=e['cx'], cy=e['cy'], r=e['r'], a0=a0, a1=a1, hidden=e['hidden']))
    circles.sort(key=lambda c: (c['hidden'], -round(c['cy'], 2), round(c['cx'], 2), c['r']))
    arcs.sort(key=lambda c: (c['hidden'], -round(c['cy'], 2), round(c['cx'], 2), c['r']))
    ll = [dict(a=k[0], b=k[1], hidden=h, len=math.hypot(k[1][0] - k[0][0], k[1][1] - k[0][1])) for k, h in lines.items()]
    ll.sort(key=lambda l: (l['hidden'], -l['len'], l['a']))
    hs, vs = {0.0: 1e9, round(Wv, 3): 1e9}, {0.0: 1e9, round(Hv, 3): 1e9}

    def put(d, val, wt):
        val = round(val, 3)
        d[val] = d.get(val, 0.0) + wt

    for l in ll:
        wt = l['len'] * (0.5 if l['hidden'] else 1.0)
        for pt in (l['a'], l['b']):
            put(hs, pt[0], wt)
            put(vs, pt[1], wt)
    for c in circles:
        put(hs, c['cx'], 10.0 + 4.0 * c['r'])
        put(vs, c['cy'], 10.0 + 4.0 * c['r'])
    for c in arcs:
        # kurze Bogenstuecke (frei geformte Netze liefern Dutzende) zaehlen fuer das Bild nicht als wichtige Kante
        wa = c['r'] if ((c['a1'] - c['a0']) % 360.0 or 360.0) >= ARC_LABEL_DEG else 0.05
        put(hs, c['cx'], wa)
        put(vs, c['cy'], wa)
        for a in (c['a0'], c['a1']):
            put(hs, c['cx'] + c['r'] * math.cos(math.radians(a)), wa)
            put(vs, c['cy'] + c['r'] * math.sin(math.radians(a)), wa)
    for c in curves:
        for val in (c[0], c[2]):
            put(hs, val, 0.1)
        for val in (c[1], c[3]):
            put(vs, val, 0.1)

    def uniq(d, top):
        vals, wts = [], []
        for v in sorted(d):
            wt = d[v]
            v = min(max(v, 0.0), top)
            if vals and v - vals[-1] <= 0.006:
                wts[-1] += wt
            else:
                vals.append(v)
                wts.append(wt)
        return vals, wts

    hv, hw = uniq(hs, round(Wv, 3))
    vv, vw = uniq(vs, round(Hv, 3))
    return dict(circles=circles, arcs=arcs, lines=ll, curves=curves, hs=hv, vs=vv, hw=hw, vw=vw)


def world_axes(view):
    """-> ((Achse, Vorzeichen, Versatz) fuer h, dasselbe fuer v, Blick-Achse, Blick-Vorzeichen): Welt = Vorzeichen * (h + Versatz)."""
    R = np.asarray(view['R'])
    res = []
    for i in (0, 1):
        a = int(np.argmax(np.abs(R[i])))
        res.append((a, 1.0 if R[i][a] > 0 else -1.0, view['lo'][i]))
    a = int(np.argmax(np.abs(R[2])))
    return res[0], res[1], a, (-1.0 if R[2][a] > 0 else 1.0)


def world_of(view, h, v):
    """Punkt der Ansicht -> {'X': .., 'Z': ..} (die zwei Welt-Achsen, die in der Ansicht liegen)."""
    ah, av, _a, _s = world_axes(view)
    return {'XYZ'[ah[0]]: ah[1] * (h + ah[2]), 'XYZ'[av[0]]: av[1] * (v + av[2])}


def _axis_text(name, spec, comma, tr):
    a, sg, off = spec
    if sg > 0:
        return '%s%s = %s %s %s' % (tr('Welt-'), 'XYZ'[a], name, '+' if off >= 0 else '-', fmt(abs(off), comma, 3))
    return '%s%s = %s - %s' % (tr('Welt-'), 'XYZ'[a], fmt(-off, comma, 3), name)


def same_as_opposite(a, b, flip_v=False):
    """Zeigt Ansicht b (Gegenseite) dasselbe wie a, nur gespiegelt? Verglichen werden die Ecken der sichtbaren Kanten."""
    def pts(v, mirror):
        out = set()
        for ln in v['vis']:
            for x, y in ln:
                if mirror:
                    x, y = (x, v['size'][1] - y) if flip_v else (v['size'][0] - x, y)
                out.add((round(x, 1), round(y, 1)))
        return out
    pa, pb = pts(a, False), pts(b, True)
    return len(pa ^ pb) <= 0.02 * max(1, len(pa | pb))


# --------------------------------------------------------------------------------------------------- Detailblatt

MAX_LABELS = 40
MAJOR_MAX = 20                   # hoechstens so viele Maße je Achse auf einem Maßblatt
MAJOR_PART = 0.06                # Anteil der Ansichtsgroesse, den die Linien an einem Maß mindestens haben muessen
DET_L, DET_R, DET_B, DET_T = 50.0, 52.0, 36.0, 24.0     # Maßblatt: Platz links (Zahlen), rechts (Nummern-Spalte), unten, oben
NUM_GAP, NUM_TXT, NUM_FAN, NUM_DRIFT = 4.0, 2.8, 12.0, 22.0   # Koordinatenmaße: Abstand der Zahlen, Schrifthoehe, Laenge des Faechers, groesster Versatz
LABEL_GAP, LABEL_TXT = 4.6, 2.8      # Kreis-/Bogen-Nummern in der Spalte rechts: Zeilenabstand, Schrifthoehe
ARC_LABEL_DEG = 45.0             # kuerzere Bogenstuecke bekommen keine Nummer am Bild (nur Maßtabelle)


def spread(pos, gap):
    """Aufsteigende Stellen so auseinanderruecken, dass der Abstand mindestens gap ist und jede Gruppe mittig ueber ihren
    Stellen bleibt -> neue Stellen."""
    blocks = []                                               # [Summe der Wunschlagen, Anzahl, erster Index]
    for i, p in enumerate(pos):
        blocks.append([p, 1, i])
        while len(blocks) > 1:
            a, b = blocks[-2], blocks[-1]
            sa = a[0] / a[1] + (a[1] - 1) * gap / 2.0          # Ende des vorderen Blocks
            sb = b[0] / b[1] - (b[1] - 1) * gap / 2.0          # Anfang des hinteren
            if sb - sa >= gap:
                break
            blocks.pop()
            a[0] += b[0]
            a[1] += b[1]
    out = []
    for sm, n, i0 in blocks:
        start = sm / n - (n - 1) * gap / 2.0
        out.extend(start + k * gap for k in range(n))
    return out


def detail_sheet(view, key, feats, name, sheet='A4', comma=True, tr=None, title=None, hatch=None, cuts=(), note=None):
    """Eine Ansicht gross mit Koordinatenbemaßung (steigend ab Ursprung links unten), Mittellinien, Kreis- und Bogen-Nummern.
    title: Name statt des Ansichtsnamens (Schnitt A–A); hatch: Umrisse der Schnittflaeche (werden schraffiert);
    cuts: [(Buchstabe, 'h' | 'v', Wert)] - Schnittverlauf als Strich-Punkt-Linie; note: zweite Kopfzeile dazu."""
    tr = tr or (lambda t: t)
    lab_name = title or tr(LABELS[key])
    size = SHEETS.get(sheet, SHEETS['A4'])
    sh = new_sheet(size, name)
    x0, x1, y0, y1 = FRAME[0], size[0] - FRAME[1], FRAME[3], size[1] - FRAME[2]
    Wv, Hv = view['size']
    tbx = x1 - TB_W
    # Platz um die Ansicht: links und unten die Koordinatenmaße, rechts die Spalte der Kreis- und Bogen-Nummern, oben der Kopf.
    # Die Ansicht steht mittig im freien Feld - entweder neben dem Schriftfeld (ganze Blatthoehe) oder ueber ihm (ganze Breite).
    s, ox, oy = None, x0 + DET_L, y0 + TB_H + DET_B
    for sc_ in SCALES:
        w, h = Wv * sc_, Hv * sc_
        # neben dem Schriftfeld braucht die Ansicht selbst rechts keinen Rand: die Nummern-Spalte steht dann ueber dem Schriftfeld
        for xr, yb, mr in ((x1, y0 + TB_H, DET_R), (tbx - 4.0, y0, 0.0)):
            aw, ah = (xr - mr) - (x0 + DET_L), (y1 - DET_T) - (yb + DET_B)
            if w <= aw and h <= ah:
                s, ox, oy = sc_, x0 + DET_L + (aw - w) / 2.0, yb + DET_B + (ah - h) / 2.0
                break
        if s is not None:
            break
    if s is None:
        s = SCALES[-1]
    X = lambda v: ox + v * s      # noqa
    Y = lambda v: oy + v * s      # noqa
    if hatch:
        for a_, b_ in hatch_lines([[(X(a), Y(b)) for a, b in poly] for poly in hatch], 2.6):
            sh.line([a_, b_], W_THIN, None, 0.45)
    for ln in view['hid']:
        sh.line([(X(a), Y(b)) for a, b in ln], W_HID, DASH)
    for ln in view['vis']:
        sh.line([(X(a), Y(b)) for a, b in ln], W_VIS)
    for letter, axis, val in cuts:                            # Schnittverlauf: Strich-Punkt-Linie mit Buchstaben an beiden Enden
        if axis == 'h' and -1e-6 <= val <= Wv + 1e-6:
            sh.line([(X(val), oy - 3.0), (X(val), oy + Hv * s + 6.0)], 0.35, DASHDOT, 0.0)
            sh.text(X(val), oy + Hv * s + 7.0, letter, 3.4, 'middle', bold=True)
        elif axis == 'v' and -1e-6 <= val <= Hv + 1e-6:
            sh.line([(ox - 3.0, Y(val)), (ox + Wv * s + 6.0, Y(val))], 0.35, DASHDOT, 0.0)
            sh.text(ox + Wv * s + 7.0, Y(val) - 1.2, letter, 3.4, 'start', bold=True)
    # Mittellinien und Nummern. Die Nummern (K1 Ø.., B1 R..) stehen NICHT im Bild, sondern untereinander in einer Spalte rechts der
    # Ansicht, jede mit einer Hinweislinie zu ihrem Kreis / Bogen: so stehen sie nie aufeinander und nie in der Zeichnung.
    def sweep(c):
        return (c['a1'] - c['a0']) % 360.0 or 360.0

    cand = []                                                # (Rang, Ankerpunkt x, y, Text, Bogen oder None)
    for i, c in enumerate(feats['circles']):
        r = c['r'] * s
        e = r + 2.5
        sh.line([(X(c['cx']) - e, Y(c['cy'])), (X(c['cx']) + e, Y(c['cy']))], W_CENTER, DASHDOT if e > 6 else None, 0.25)
        sh.line([(X(c['cx']), Y(c['cy']) - e), (X(c['cx']), Y(c['cy']) + e)], W_CENTER, DASHDOT if e > 6 else None, 0.25)
        a = math.radians(35.0)
        cand.append((1e9 + c['r'], X(c['cx']) + r * math.cos(a), Y(c['cy']) + r * math.sin(a), 'K%d Ø%s' % (i + 1, fmt(2 * c['r'], comma)), None))
    seen = []                                                # derselbe Bogen sichtbar und verdeckt / doppelt: nur einmal nennen
    for i in sorted(range(len(feats['arcs'])), key=lambda k: (feats['arcs'][k]['hidden'], -feats['arcs'][k]['r'] * sweep(feats['arcs'][k]))):
        c = feats['arcs'][i]
        r, w_ = c['r'] * s, sweep(c)
        if r < 0.8 or w_ < ARC_LABEL_DEG:
            continue
        if any(abs(c['r'] - q['r']) < 0.06 and math.hypot(c['cx'] - q['cx'], c['cy'] - q['cy']) < 0.5 for q in seen):
            continue
        seen.append(c)
        best = None
        for f_ in (0.5, 0.25, 0.75, 0.1, 0.9):               # Ankerpunkt: die Stelle des Bogens, die am weitesten rechts liegt
            a = math.radians(c['a0'] + f_ * w_)
            px, py = X(c['cx']) + r * math.cos(a), Y(c['cy']) + r * math.sin(a)
            if best is None or px > best[0]:
                best = (px, py)
        cand.append(((0.0 if c['hidden'] else 1e6) + c['r'] * w_, best[0], best[1], 'B%d R%s' % (i + 1, fmt(c['r'], comma)), c))
    xcol = X(Wv) + 18.0
    ylo = y0 + TB_H + 5.0 if xcol + 26.0 > tbx else y0 + 6.0
    yhi = y1 - DET_T + 3.0
    cap = max(0, min(MAX_LABELS, int((yhi - ylo) / LABEL_GAP)))
    cand.sort(key=lambda q: -q[0])
    shown = sorted(cand[:cap], key=lambda q: q[2])
    nolab = len(feats['circles']) + len(feats['arcs']) - len(shown)
    if shown:
        ts = spread([q[2] for q in shown], LABEL_GAP)
        d_ = max(0.0, ylo - ts[0]) - max(0.0, ts[-1] + max(0.0, ylo - ts[0]) - yhi)
        ts = [t + d_ for t in ts]
        for (_rk, px, py, txt, c), t in zip(shown, ts):
            kx = xcol - 3.0
            ln = math.hypot(kx - px, t - py) or 1.0
            sh.line([(px, py), (kx, t), (xcol - 0.8, t)], W_THIN, None, 0.3)
            _arrow(sh, px, py, (px - kx) / ln, (py - t) / ln, 2.0, 0.35)
            sh.text(xcol, t - 0.95, txt, LABEL_TXT)
            if c is not None and c['r'] * s >= 2.0:
                sh.line([(X(c['cx']) - 1.5, Y(c['cy'])), (X(c['cx']) + 1.5, Y(c['cy']))], W_CENTER, None, 0.25)
                sh.line([(X(c['cx']), Y(c['cy']) - 1.5), (X(c['cx']), Y(c['cy']) + 1.5)], W_CENTER, None, 0.25)
    # steigende Bemaßung: Ursprung links unten, Werte an den Maßhilfslinien, bei Enge in bis zu drei Reihen
    sh.circle(ox, oy, 0.9, W_THIN)
    def pick(vals, wts, to_paper, lo, hi):
        """Passen nicht alle Werte nebeneinander, die wichtigsten nehmen (lange Kanten, Kreismitten, Aussenmaße): ein Wert kommt
        nur dazu, wenn danach keine Maßzahl mehr als 12 mm neben ihrer Kante steht und alles auf dem Blatt bleibt."""
        pos = [to_paper(v) for v in vals]
        if len(vals) <= 500:
            t = spread(pos, NUM_GAP)
            if all(abs(a_ - b_) <= NUM_DRIFT for a_, b_ in zip(t, pos)) and (not t or (t[0] >= lo and t[-1] <= hi)):
                return list(vals)
        keep = []
        for k in sorted(range(len(vals)), key=lambda k: -wts[k])[:160]:
            trial = sorted(keep + [k])
            tp = [pos[i] for i in trial]
            t = spread(tp, NUM_GAP)
            if all(abs(a_ - b_) <= NUM_DRIFT for a_, b_ in zip(t, tp)) and t[0] >= lo and t[-1] <= hi:
                keep = trial
        return [vals[k] for k in keep]

    # die Zahlen der beiden Reihen duerfen sich in der Ecke links unten nicht treffen: keine Reihe reicht hinter den Ursprung zurueck
    def major(vals, wts):
        """Fuer das Bild nur die Maße der wichtigen Kanten: Werte, die auf dem Papier naeher als 1 mm beieinander liegen, gelten als
        eine Kante (die gewichtigere bleibt); eine Kante zaehlt, wenn an ihr zusammen mindestens MAJOR_PART der Ansichtsgroesse an
        Linien haengt (verdeckte halb), dazu Kreismitten und die Aussenmaße. Alle Werte stehen in der Maßtabelle."""
        gap = max(1e-6, 1.0 / s)
        thr = MAJOR_PART * max(Wv, Hv)
        cv, cw = [], []
        for v, w in zip(vals, wts):
            if cv and v - cv[-1] < gap:
                if w > cw[-1] or (cw[-1] >= 1e8 <= w):
                    cv[-1] = v if w > cw[-1] else cv[-1]
                cw[-1] = max(cw[-1], w) if max(cw[-1], w) >= 1e8 else cw[-1] + w
            else:
                cv.append(v)
                cw.append(w)
        keep = [(v, w) for v, w in zip(cv, cw) if w >= thr]
        if len(keep) > MAJOR_MAX:                                # ein Blatt soll lesbar bleiben: die gewichtigsten
            cut = sorted((w for _v, w in keep), reverse=True)[MAJOR_MAX - 1]
            keep = [(v, w) for v, w in keep if w >= cut][:MAJOR_MAX + 4]
        return [v for v, _w in keep], [w for _v, w in keep]

    hv_, hw_ = major(feats['hs'], feats['hw'])
    vv_, vw_ = major(feats['vs'], feats['vw'])
    hsel = pick(hv_, hw_, X, ox - 9.0, x1 - 3.0)
    vsel = pick(vv_, vw_, Y, oy - 9.0, y1 - 16.0)
    skipped = len(feats['hs']) - len(hsel) + len(feats['vs']) - len(vsel)
    for v, t in zip(hsel, spread([X(v) for v in hsel], NUM_GAP)):
        p = X(v)
        sh.line([(p, oy - 1.5), (p, oy - 4.0), (t, oy - 4.0 - NUM_FAN), (t, oy - 6.0 - NUM_FAN)], W_THIN)
        sh.text(t + 1.05, oy - 7.0 - NUM_FAN, fmt(v, comma), NUM_TXT, 'end', 90.0)
    for v, t in zip(vsel, spread([Y(v) for v in vsel], NUM_GAP)):
        p = Y(v)
        sh.line([(ox - 1.5, p), (ox - 4.0, p), (ox - 4.0 - NUM_FAN, t), (ox - 6.0 - NUM_FAN, t)], W_THIN)
        sh.text(ox - 7.0 - NUM_FAN, t - 1.05, fmt(v, comma), NUM_TXT, 'end')
    ah, av, la, ls = world_axes(view)
    head = '%s  –  %s %s  –  %s' % (lab_name, tr('Maßstab'), scale_text(s),
                                    tr('Koordinatenmaße ab Ursprung links unten: h waagerecht, v senkrecht (mm)'))
    sh.text(x0 + 3.0, y1 - 5.0, head, 2.8, bold=True)
    sh.text(x0 + 3.0, y1 - 9.0, '%s;  %s;  %s %s%s' % (_axis_text('h', ah, comma, tr), _axis_text('v', av, comma, tr), tr('Blickrichtung'),
                                                        '+' if ls > 0 else '-', 'XYZ'[la]), 2.5, gray=0.25)
    yy = y1 - 13.0
    if note:
        sh.text(x0 + 3.0, yy, note, 2.5, gray=0.25)
        yy -= 4.0
    if skipped or nolab:
        sh.text(x0 + 3.0, yy, tr('Gezeigt sind die Maße der wichtigen Kanten - alle Werte stehen in den Maßtabellen im Anhang.'), 2.5, gray=0.25)
    sh.meta = dict(content='%s – %s' % (lab_name, tr('Maße')), scale=scale_text(s), skipped=skipped, shown=len(hsel) + len(vsel))
    return sh


# ---------------------------------------------------------------------------------------------------- Textblaetter

STYLES = {'h': (3.4, True, False), 'h2': (2.8, True, False), 't': (2.6, False, False), 'm': (2.25, False, True)}


def text_sheets(blocks, name, content, sheet='A4'):
    """Textbloecke [(Art, Text)] in Spalten auf so viele Blaetter verteilen wie noetig. Art: h, h2, t, m (feste Breite)."""
    size = SHEETS.get(sheet, SHEETS['A4'])
    x0, x1, y0, y1 = FRAME[0], size[0] - FRAME[1], FRAME[3], size[1] - FRAME[2]
    ncol = 2 if size[0] < 400 else 3
    colw = (x1 - x0 - 8.0) / ncol
    top, bottom = y1 - 7.0, y0 + TB_H + 4.0
    sheets = []
    state = {'col': ncol, 'y': 0.0, 'sh': None}

    def advance():
        state['col'] += 1
        if state['col'] >= ncol:
            state['sh'] = new_sheet(size, name)
            state['sh'].meta = dict(content=content, scale='-')
            sheets.append(state['sh'])
            state['col'] = 0
        state['y'] = top

    for style, text in blocks:
        fs, bold, mono = STYLES[style]
        if mono:
            maxc = max(20, int((colw - 3.0) / (0.6 * fs)))
            rows, cur = [], text
            while len(cur) > maxc:
                cut = cur.rfind(' ', 0, maxc)                     # nie an einem Komma trennen: das waere mitten in einer Zahl (46,024)
                if cut < maxc // 2:
                    cut = maxc
                rows.append(cur[:cut].rstrip())
                cur = '    ' + cur[cut:].lstrip()
            rows.append(cur)
        else:
            rows, cur = [], ''
            for word in text.split(' '):
                t2 = (cur + ' ' + word) if cur else word
                if cur and text_width(t2, fs, bold) > colw - 3.0:
                    rows.append(cur)
                    cur = word
                else:
                    cur = t2
            rows.append(cur)
        pitch = fs * 1.38
        if style in ('h', 'h2') and state['sh'] is not None:
            state['y'] -= fs * 0.7
        for k, row in enumerate(rows):
            need = pitch * (3 if (style in ('h', 'h2') and k == 0) else 1)       # Ueberschrift nicht allein ans Spaltenende
            if state['sh'] is None or state['y'] - need < bottom:
                advance()
            state['y'] -= pitch
            state['sh'].text(x0 + 4.0 + state['col'] * colw, state['y'], row, fs, bold=bold, mono=mono)
    return sheets


def table_blocks(view, key, feats, comma=True, tr=None, max_rows=400, title=None):
    """Maßtabelle einer Ansicht als Textbloecke."""
    tr = tr or (lambda t: t)
    lab_name = title or tr(LABELS[key])
    f = lambda v: fmt(v, comma, 3)      # noqa
    ah, av, la, ls = world_axes(view)
    B = [('h', '%s – %s' % (lab_name, tr('Maßtabelle'))),
         ('t', tr('Alle Werte in mm. Ursprung = linke untere Ecke der Ansicht; h nach rechts, v nach oben.')),
         ('t', '%s;  %s;  %s %s%s.' % (_axis_text('h', ah, comma, tr), _axis_text('v', av, comma, tr), tr('Blickrichtung'), '+' if ls > 0 else '-', 'XYZ'[la])),
         ('t', '%s: %s × %s' % (tr('Größe der Ansicht (h × v)'), f(view['size'][0]), f(view['size'][1]))),
         ('h2', tr('Waagerechte Koordinaten h (jede Kante, jede Mitte)')), ('m', '; '.join(f(v) for v in feats['hs'])),
         ('h2', tr('Senkrechte Koordinaten v (jede Kante, jede Mitte)')), ('m', '; '.join(f(v) for v in feats['vs']))]
    vis = lambda c: tr('verdeckt') if c['hidden'] else tr('sichtbar')      # noqa

    def wtxt(h, v):
        w = world_of(view, h, v)
        return '  '.join('%s %s' % (k, f(val)) for k, val in sorted(w.items()))

    if feats['circles']:
        B.append(('h2', tr('Kreise K (Bohrung, Zapfen, Zylinder): Nr | Ø | Mitte h | v | Mitte Welt | Linie')))
        for i, c in enumerate(feats['circles'][:max_rows]):
            B.append(('m', 'K%-3d Ø %-9s h %-9s v %-9s | %s | %s' % (i + 1, f(2 * c['r']), f(c['cx']), f(c['cy']), wtxt(c['cx'], c['cy']), vis(c))))
    if feats['arcs']:
        B.append(('h2', tr('Bögen B (Rundung): Nr | R | Mitte h | v | von° | bis° (gegen den Uhrzeigersinn, 0° = +h) | Mitte Welt | Linie')))
        for i, c in enumerate(feats['arcs'][:max_rows]):
            B.append(('m', 'B%-3d R %-8s h %-9s v %-9s %6s° %6s° | %s | %s' % (i + 1, f(c['r']), f(c['cx']), f(c['cy']), fmt(c['a0'] % 360.0, comma, 1),
                                                                               fmt(c['a1'] % 360.0 or 360.0, comma, 1), wtxt(c['cx'], c['cy']), vis(c))))
    if feats['lines']:
        B.append(('h2', tr('Gerade Kanten L: Nr | h1 v1 -> h2 v2 | Länge | Winkel zu +h | Linie')))
        for i, l in enumerate(feats['lines'][:max_rows]):
            (a, b) = l['a'], l['b']
            ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0
            B.append(('m', 'L%-3d %s %s -> %s %s | %s | %s° | %s' % (i + 1, f(a[0]), f(a[1]), f(b[0]), f(b[1]), f(l['len']), fmt(ang, comma, 1), vis(l))))
    if feats['curves']:
        B.append(('h2', tr('Freie Kurven F (weder Gerade noch Kreisbogen): Nr | Bereich h | Bereich v | Punkte | Linie')))
        for i, c in enumerate(feats['curves'][:60]):
            B.append(('m', 'F%-3d h %s..%s | v %s..%s | %d | %s' % (i + 1, f(c[0]), f(c[2]), f(c[1]), f(c[3]), c[4], tr('verdeckt') if c[5] else tr('sichtbar'))))
    rest = max(0, len(feats['circles']) - max_rows) + max(0, len(feats['arcs']) - max_rows) + max(0, len(feats['lines']) - max_rows) \
        + max(0, len(feats['curves']) - 60)
    if rest:
        B.append(('t', tr('%d weitere Einträge sind nicht aufgeführt (zu viele für die Tabelle).') % rest))
    return B


# -------------------------------------------------------------------------------------------------------- Bauplan

def _num(v):
    v = round(float(v), 4)
    return int(v) if v == int(v) else v


def plan_steps(objs, refs=None):
    """Objekte -> Schritte fuer die MCP-Werkzeuge, mit denen sich das Modell genau nachbauen laesst.
    Schritt = dict(ref, tool, args, note). In args stehen statt Nummern die Namen frueherer Schritte ('S1'; 'S5.body' = Feld body
    der Antwort von S5, 'S5.extra1' = erster Eintrag im Feld extra); wer die Schritte ausfuehrt, setzt dafuer die id ein, die
    jener Schritt geliefert hat. tool=None: laesst sich so nicht nachbauen (Hinweis). refs (Liste): bekommt je Objekt den Namen
    des Schritts, der es liefert."""
    import json
    from . import origin as og
    from . import scene as sc
    from . import textsign as ts
    steps = []
    done = {}                # id(Objekt der obersten Ebene) -> Schritt
    made = {}                # Herkunft uid -> [dict(ref, used, roles)]: Werkzeug-Aufrufe, die mehrere Objekte liefern (Deckel)

    def add(tool, args, note=''):
        ref = 'S%d' % (len(steps) + 1)
        steps.append(dict(ref=ref, tool=tool, args=args, note=note))
        return ref

    def place(ref, o, base_pos, base_size, force=False):
        """Nachtraegliche Lage einer Gruppe / eines Netzes: Spiegelung, dann Groesse / Drehung / Ort."""
        for i, fl in enumerate(o.flip):
            if fl < 0:
                add('mirror_objects', {'ids': [ref], 'axis': 'xyz'[i]})
        ch = {}
        if force or any(abs(a - b) > 1e-6 for a, b in zip(o.size, base_size)):
            ch['size'] = [_num(v) for v in o.size]
        if force or any(abs(a) > 1e-9 for a in o.rot):
            ch['rotation'] = [_num(v) for v in o.rot]
        if ch or any(abs(a - b) > 1e-6 for a, b in zip(o.pos, base_pos)):
            ch['position'] = [_num(v) for v in o.pos]
            add('update_object', dict(id=ref, **ch))

    def feats(ref, o):
        """Merkmale, die an jedem Objekt haengen koennen: Aushoehlung."""
        sh = (o.params or {}).get('shell')
        if sh and steps[int(ref.split('.')[0][1:]) - 1]['tool']:
            add('hollow_object', {'id': ref, 'wall': _num(sh[0]), 'open_sides': list(sh[1]), 'edges': sh[2],
                                  'stack_height': _num(sh[3]) if len(sh) > 3 and sh[3] else 0, 'frame': 'object'},
                'Aushöhlung: Wand %s mm' % _num(sh[0]))
        return ref

    def from_origin(o, org):
        """Netz, das ein Werkzeug gerechnet hat (Deckel, angepasster Koerper, Zubehoer, schraeg ausgehoehlter Koerper)."""
        if any(not s.get('tool') for s in org['steps']):
            return None
        role = org['role']
        inst = next((m for m in made.get(org['uid'], []) if role not in m['used']), None)
        if inst is None:
            src = None
            cand = next((q for q in objs if org.get('src_id') is not None and q.id == org['src_id'] and not q.hidden), None)
            if cand is not None:                                 # der Ausgangskoerper steht unveraendert im Modell: ihn nehmen
                probe = json.loads(json.dumps(plan_steps([cand])))
                if [(s['tool'], s['args']) for s in probe] == [(s['tool'], s['args']) for s in org['steps']]:
                    src = top(cand)
            used = set()
            if src is not None:
                used.add('body')
            else:
                m = {}

                def rm(v):
                    if isinstance(v, list):
                        return [rm(x) for x in v]
                    if isinstance(v, str):
                        head, dot, tail = v.partition('.')
                        return m[head] + dot + tail if head in m else v
                    return v
                for s in org['steps']:
                    m[s['ref']] = add(s['tool'], {k: (rm(v) if k in ('id', 'ids') else v) for k, v in s['args'].items()},
                                      s.get('note', ''))
                src = rm(org['src'])
            op = org['op']
            R = add(op['tool'], dict(id=src, **op['args']))
            inst = dict(ref=R, used=used, roles=list(org.get('roles') or [role]))
            made.setdefault(org['uid'], []).append(inst)
        inst['used'].add(role)
        ref = inst['ref'] if role == org.get('main') else '%s.%s' % (inst['ref'], role)
        place(ref, o, org['pos'], org['size'])
        ch = {}
        if o.name != org.get('name'):
            ch['name'] = o.name
        if o.color != org.get('color'):
            ch['color'] = o.color
        if o.hole:
            ch['hole'] = True
        if ch:
            add('update_object', dict(id=ref, **ch))
        return ref

    def emit(o):
        if ts.is_sign(o):
            d = ts.get(o)[0]
            ref = add('add_text_sign', dict(d, name=o.name), 'Text-Schild "%s"' % d['text'])
            place(ref, o, None, None, True)
            if o.hole:
                add('update_object', {'id': ref, 'hole': True})
            return feats(ref, o)
        if o.kind == 'group' and getattr(o, 'children', None):
            n0 = len(steps)
            refs_ = [emit(c) for c in o.children]
            refs_ = [r for r in refs_ if r and steps[int(r.split('.')[0][1:]) - 1]['tool']]
            if len(refs_) < 2 or len(refs_) < len(o.children):
                del steps[n0:]                                   # keine halben Gruppen bauen
                for k in list(made):
                    made[k] = [m for m in made[k] if int(m['ref'][1:]) <= n0]
                return add(None, {}, 'Gruppe "%s" enthält Teile, die sich nicht nachbauen lassen.' % o.name)
            g = add('group_objects', {'ids': refs_}, 'Gruppe "%s"' % o.name)
            place(g, o, o.c0, o.s0)
            return feats(g, o)
        org = og.get(o) if o.kind == 'mesh' else None
        if org is not None:
            r = from_origin(o, org)
            if r is not None:
                return feats(r, o)
        allowed = sc.DEFAULT_PARAMS.get(o.kind)
        if o.kind in ('group', 'mesh') or allowed is None or getattr(o, 'merge_members', None) or getattr(o, 'wrap', None) \
                or getattr(o, 'fillet_src', None) is not None:
            mn, mx = o.aabb()
            return add(None, {}, 'Objekt "%s" (%s) ist ein freies Netz ohne Bauvorschrift - Maße siehe Ansichten. Hülle: min %s, max %s.'
                       % (o.name, o.kind, [_num(v) for v in mn], [_num(v) for v in mx]))
        par, extra, rnda = {}, [], None
        for k, v in o.params.items():
            if k.startswith('_') or k in ('shell', 'tolg'):         # (tolg: Anteil der Toleranz in den Massen, nur fuer "Zuruecksetzen")
                continue
            if k == 'rnda' and v:
                rnda = v
            elif k in allowed and (isinstance(v, str) or (isinstance(v, (int, float)) and not isinstance(v, bool))):
                par[k] = v if isinstance(v, str) else _num(v)
            elif v not in (None, (), [], 0, 0.0, False, ''):
                extra.append(k)
        flipped = any(f < 0 for f in o.flip)
        args = dict(kind=o.kind, name=o.name, position=[_num(v) for v in o.pos], size=[_num(v) for v in o.size],
                    rotation=[0, 0, 0] if flipped else [_num(v) for v in o.rot], color=o.color, hole=bool(o.hole), params=par)
        note = ''
        if extra:
            note = 'Nicht über MCP einstellbar (nur in HoneyCAD selbst): %s.' % ', '.join(sorted(extra))
        ref = add('add_shape', args, note)
        if rnda:
            if len(rnda) > 1 and int(rnda[1]) <= 0:         # Schritte 0 = Fase
                add('round_edges', {'ids': [ref], 'radius': _num(rnda[0]), 'chamfer': True})
            else:
                add('round_edges', {'ids': [ref], 'radius': _num(rnda[0]), 'steps': int(rnda[1]) if len(rnda) > 1 else 8})
        if flipped:
            for i, fl in enumerate(o.flip):
                if fl < 0:
                    add('mirror_objects', {'ids': [ref], 'axis': 'xyz'[i]})
            if any(abs(a) > 1e-9 for a in o.rot):
                add('update_object', {'id': ref, 'rotation': [_num(v) for v in o.rot], 'position': [_num(v) for v in o.pos]})
        return feats(ref, o)

    def top(o):
        if id(o) not in done:
            done[id(o)] = emit(o)
        return done[id(o)]

    for o in objs:
        if not o.hidden:
            r = top(o)
            if refs is not None:
                refs.append(r if steps[int(r.split('.')[0][1:]) - 1]['tool'] else None)
    for insts in made.values():                                  # was ein Aufruf nebenher liefert und nicht zum Modell gehoert
        for inst in insts:
            rest = [inst['ref'] if r == 'lid' else '%s.%s' % (inst['ref'], r) for r in inst['roles'] if r not in inst['used']]
            if rest:
                add('delete_objects', {'ids': rest}, 'Gehört nicht zum gezeichneten Modell (entstand nur nebenher).')
    return steps


def execute_plan(steps, call):
    """Bauplan ausfuehren: call(tool, args) -> Ergebnis (dict mit 'id'). -> {Schritt: id}"""
    ids = {}

    def sub(v):
        if isinstance(v, str) and v in ids:
            return ids[v]
        if isinstance(v, list):
            return [sub(x) for x in v]
        return v

    for st in steps:
        if not st['tool']:
            continue
        args = {k: (sub(v) if k in ('id', 'ids') else v) for k, v in st['args'].items()}
        res = call(st['tool'], args)
        if isinstance(res, dict) and 'id' in res:
            ids[st['ref']] = res['id']
            for k in ('lid', 'body'):
                if isinstance(res.get(k), int):
                    ids['%s.%s' % (st['ref'], k)] = res[k]
            for i, v in enumerate(res.get('extra') or () if isinstance(res.get('extra'), (list, tuple)) else ()):
                ids['%s.extra%d' % (st['ref'], i + 1)] = v
        elif st['tool'] in ('round_edges', 'mirror_objects', 'update_object'):
            ids[st['ref']] = args.get('id') or (args.get('ids') or [None])[0]
    return ids


def plan_blocks(steps, tr=None):
    import json
    tr = tr or (lambda t: t)
    B = [('h', tr('Bauplan zum Nachbauen mit den HoneyCAD-MCP-Werkzeugen')),
         ('t', tr('Die Schritte der Reihe nach ausführen. S1, S2 ... stehen für die id, die der jeweilige Schritt zurückgibt. '
                  'Maße in mm, Winkel in Grad, position = Mitte des Objekts, Dezimalpunkt. hole=true ist ein Loch: '
                  'es wird beim Gruppieren abgezogen.'))]
    if any('.' in str(x) for st in steps for k in ('id', 'ids') for x in ([st['args'].get(k)] if k == 'id' else st['args'].get(k) or [])):
        B.append(('t', tr('S5.body und S5.extra1 stehen für die id im Feld body bzw. den ersten Eintrag im Feld extra der Antwort von S5.')))
    for st in steps:
        if st['tool']:
            B.append(('m', '%s = %s %s' % (st['ref'], st['tool'], json.dumps(st['args'], ensure_ascii=False, separators=(', ', ': ')))))
        if st['note']:
            B.append(('t', '%s: %s' % (st['ref'], tr(st['note']) if st['tool'] else st['note'])))
    if not any(st['tool'] for st in steps):
        B.append(('t', tr('Für diese Auswahl gibt es keine Bauvorschrift (nur freie Netze). Die Maße stehen in den Ansichten und Maßtabellen.')))
    return B


def hatch_lines(polys, gap=2.6, angle=45.0):
    """Schraffur: Strecken im Abstand gap unter angle Grad, nur innerhalb der Umrisse (gerade/ungerade: Loecher bleiben frei)."""
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    E0, E1 = [], []
    for poly in polys:
        P = np.asarray(poly, dtype=np.float64)
        if len(P) < 3:
            continue
        U = np.stack([P[:, 0] * ca + P[:, 1] * sa, -P[:, 0] * sa + P[:, 1] * ca], 1)      # um -angle gedreht: Schraffur waagerecht
        E0.append(U)
        E1.append(np.roll(U, -1, axis=0))
    if not E0:
        return []
    E0, E1 = np.concatenate(E0), np.concatenate(E1)
    out = []
    y = math.floor(E0[:, 1].min() / gap) * gap + gap * 0.5
    top = E0[:, 1].max()
    while y < top:
        m = (E0[:, 1] <= y) != (E1[:, 1] <= y)
        if m.any():
            t = (y - E0[m, 1]) / (E1[m, 1] - E0[m, 1])
            xs = np.sort(E0[m, 0] + t * (E1[m, 0] - E0[m, 0]))
            for k in range(0, len(xs) - 1, 2):
                if xs[k + 1] - xs[k] > 0.15:
                    out.append(((xs[k] * ca - y * sa, xs[k] * sa + y * ca), (xs[k + 1] * ca - y * sa, xs[k + 1] * sa + y * ca)))
        y += gap
    return out


SECTION_OF = (('A', 'front'), ('B', 'left'), ('C', 'top'))      # Schnitt A-A liegt wie die Vorderansicht, B-B wie die Seitenansicht ...


def section_view(V, T, view):
    """Schnitt durch den Koerper, gesehen wie die Ansicht view (Schnittebene parallel zum Blatt, in der Mitte des Koerpers; liegt dort
    nichts, etwas daneben). -> dict wie eine Ansicht (size, vis, hid, R, lo) + polys (Umrisse der Schnittflaeche), axis / world (Lage
    der Ebene), area, new (zeigt der Schnitt etwas, das die Ansicht nicht zeigt?) - oder None (Netz nicht geschlossen, kein Schnitt)."""
    try:
        import manifold3d as mf
    except Exception:   # noqa
        return None
    R = np.asarray(view['R'], dtype=np.float64)
    lo = view['lo']
    Q = np.asarray(V, dtype=np.float64) @ R.T
    Q = Q - np.array([lo[0], lo[1], 0.0])
    Tt = np.asarray(T, dtype=np.uint32)
    if np.linalg.det(R) < 0:
        Tt = Tt[:, ::-1]
    try:
        M = mf.Manifold(mf.Mesh(vert_properties=np.ascontiguousarray(Q, dtype=np.float32), tri_verts=np.ascontiguousarray(Tt)))
        if M.is_empty() or M.volume() <= 0:
            return None
        z0, z1 = float(Q[:, 2].min()), float(Q[:, 2].max())
        cs, z = None, None
        for part in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8):
            z = z0 + (z1 - z0) * part
            c = M.slice(z)
            if not c.is_empty() and c.area() > 1e-6:
                cs = c
                break
        if cs is None:
            return None
        polys = [np.asarray(q, dtype=np.float64) for q in cs.to_polygons() if len(q) >= 3]
        shadow = M.project()
        new = len(polys) != len(shadow.to_polygons()) or abs(shadow.area() - cs.area()) > 0.01 * max(shadow.area(), 1e-9)
    except Exception:   # noqa
        return None
    if not polys:
        return None
    a = int(np.argmax(np.abs(R[2])))
    vis = [[(float(x), float(y)) for x, y in q] + [(float(q[0][0]), float(q[0][1]))] for q in polys]
    return dict(size=view['size'], vis=vis, hid=[], R=view['R'], lo=view['lo'], polys=[[(float(x), float(y)) for x, y in q] for q in polys],
                axis=a, world=float(z / R[2][a]), area=float(cs.area()), new=bool(new))


def cut_marks(sections, view):
    """Wo die Schnitte in dieser Ansicht verlaufen -> [(Buchstabe, 'h' | 'v', Wert)]"""
    ah, av, _la, _ls = world_axes(view)
    out = []
    for letter, sec in sections:
        for nm, (ax, sign, off) in (('h', ah), ('v', av)):
            if ax == sec['axis']:
                out.append((letter, nm, sec['world'] / sign - off))
    return out


# ---------------------------------------------------------------------------------------------------- Zeichnungssatz

def build_set(V, T, name='Objekt', sheet='A4', scale=None, hidden=True, comma=True, labels=None, source='', detail=True, steps=None):
    """Netz -> Liste von Blaettern: Uebersicht, je Ansicht ein Maßblatt, Schnitte, Bauplan (steps), im Anhang die Maßtabellen."""
    tr = labels or (lambda t: t)
    views = compute_views(V, T, hidden, ('front', 'top', 'left', 'iso') + (('back', 'right', 'bottom') if detail else ()))
    first = build(V, T, name, sheet, scale, hidden, comma, labels, source, views=views, stamp=False)
    sheets = [first]
    title = first.title
    feats = {}
    sections = []
    if detail:
        keys = [k for k in ORTHO if k not in OPPOSITE or not same_as_opposite(views[OPPOSITE[k]], views[k], flip_v=(k == 'bottom'))]
        # Schnitte: nur die, die etwas zeigen, was man von aussen nicht sieht (Hohlraeume, Wandstaerken, Durchbrueche)
        for letter, k in SECTION_OF:
            sec = section_view(V, T, views[k])
            if sec is not None and sec['new']:
                sections.append((letter, sec))
        tables = []
        for k in keys:
            feats[k] = features(views[k])
            sheets.append(detail_sheet(views[k], k, feats[k], title, sheet, comma, tr, cuts=cut_marks(sections, views[k])))
            tables.append((table_blocks(views[k], k, feats[k], comma, tr), '%s – %s' % (tr(LABELS[k]), tr('Maßtabelle'))))
        for letter, sec in sections:
            nm = '%s %s–%s' % (tr('Schnitt'), letter, letter)
            fs = features(sec)
            feats['section_' + letter] = fs
            note = '%s: %s = %s mm  (%s)' % (tr('Schnittebene'), 'XYZ'[sec['axis']], fmt(sec['world'], comma),
                                             tr('der Schnittverlauf ist in den Ansichten als Strich-Punkt-Linie eingezeichnet'))
            sheets.append(detail_sheet(sec, None, fs, title, sheet, comma, tr, title=nm, hatch=sec['polys'], note=note))
            tables.append((table_blocks(sec, None, fs, comma, tr, title=nm), '%s – %s' % (nm, tr('Maßtabelle'))))
        skipped = [tr(LABELS[k]) for k in OPPOSITE if k not in keys]
        if skipped:
            first.text(FRAME[0] + 3.0, FRAME[3] + 3.0, tr('Ohne eigenes Blatt, weil spiegelgleich zur Gegenseite: ') + ', '.join(skipped), 2.4, gray=0.3)
    if steps is not None:
        sheets.extend(text_sheets(plan_blocks(steps, tr), title, tr('Bauplan'), sheet))
    if detail:                                               # Anhang: alle Werte zum Nachschlagen
        for blocks, content in tables:
            sheets.extend(text_sheets(blocks, title, tr('Anhang') + ': ' + content, sheet))
    W, D, H = first.info['size']
    dims = '%s × %s × %s' % (fmt(W, comma), fmt(D, comma), fmt(H, comma))
    for i, sh in enumerate(sheets):
        title_block(sh, name, sh.meta.get('scale', '-'), dims, sh.meta.get('content', ''), i + 1, len(sheets), comma, tr, source)
    first.info.update(pages=len(sheets), features=feats, steps=steps, sections=[(l_, 'XYZ'[c_['axis']], c_['world']) for l_, c_ in sections])
    return sheets


def export_pdf(path, objs, name=None, sheet='A4', scale=None, hidden=True, comma=True, labels=None, source='', detail=True, plan=True):
    """Zeichnung der Objekte als PDF speichern -> erstes Blatt (mit .info; .sheets = alle Blaetter)."""
    V, T = mesh_from_objs(objs)
    vis = [o for o in objs if not o.hidden]
    if name is None:
        name = vis[0].name if len(vis) == 1 else '%d Objekte' % len(vis)
    sheets = build_set(V, T, name=name, sheet=sheet, scale=scale, hidden=hidden, comma=comma, labels=labels, source=source, detail=detail,
                       steps=plan_steps(vis) if plan else None)
    first = sheets[0]
    first.sheets = sheets
    first.info['bytes'] = save_pdf(path, sheets)
    first.info['path'] = os.path.abspath(path)
    return first
