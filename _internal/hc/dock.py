# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Andocken (Taste S): gewaehlte Objekte auf die Flaeche eines anderen setzen - frei (wie Tinkercads "Cruise" und layerlings Taste
C) oder mit Magnet (passgenau an Ecken, Kanten und Mitten der Flaeche). Nur Rechnung (numpy); die Bedienung steht in dockmode.py.

Vorbild layerling (`apps/web/src/lib/carryOntoFace.ts`, gelesen, nichts uebernommen - AGPL): die Unterseite des fuehrenden Teils
(seine lokale -Z-Seite) wird auf die Flaeche unter dem Zeiger gedreht, seine eigene Drehung um die Hochachse bleibt. Der Fusspunkt
(Mitte der Unterseite der ganzen Auswahl) liegt auf dem Treffpunkt. Rahmen einer Flaeche: liegend x entlang der Platte, stehend oder
schraeg x waagerecht und y die Schraege hinauf - ein Teil behaelt so von Flaeche zu Flaeche seine Kanten in Linie.

Eigene Zutat (Nutzerwunsch 2026-11-24): der Magnet. Er dreht die Auswahl um die Flaechennormale, bis ihre Kanten parallel zu den
Kanten der Zielflaeche liegen, und rastet in der Flaeche ein: je Richtung der Flaeche (u, v) passt einer der drei Bezuege der Auswahl
(Rand links/rechts bzw. unten/oben, Mitte) auf eine Linie der Flaeche (ihre Raender, ihre Mitte, ihr Schwerpunkt, die Linien durch
ihre Ecken) - so entstehen Ecke auf Ecke, Kante buendig, Mitte auf Mitte, Mitte auf Kante. Gerastet wird nur, wenn der Abstand unter
SNAP_PX Bildpunkten liegt; sonst bleibt die Auswahl frei unter dem Zeiger. Auf der leeren Platte rastet der Magnet ins Raster.

Ungedreht (Strg, 0.180.0): die Auswahl behaelt ihre Drehung und legt sich mit der Seite an, die zur Flaeche zeigt (extents). An
schraegen und runden Flaechen beruehrt sie dabei oft woanders als am Treffpunkt - close schiebt sie dann bis zur wirklichen Beruehrung."""
import math
import time

import numpy as np

from . import bigmesh, csg, scene as sc

SNAP_PX = 18.0           # Magnet: so nah (Bildpunkte am Bildschirm) muss eine Linie der Flaeche kommen, damit sie einrastet
COPLANAR_DEG = 0.6       # Dreiecke, deren Normalen weniger als so viel voneinander abweichen, gehoeren zur selben ebenen Flaeche
CORNER_DEG = 15.0        # ab diesem Knick im Rand einer Flaeche gilt ein Randpunkt als Ecke (Kreisflaechen haben so keine Ecken)
AXIS_DEG = 2.0           # eine Achse des Zielobjekts gilt als Kantenrichtung der Flaeche, wenn sie hoechstens so weit aus ihr ragt
PREFER = {('rand', 'rand'): 0.7, ('mitte', 'mitte'): 0.8}       # Rangfolge beim Einrasten (kleiner = lieber)
BLOCK = 256              # Dreiecke je Block im Strahltest
MAX_LINES = 24           # hoechstens so viele Eck-Linien je Richtung (dichte Netze: nur Rand und Mitte)
SMALL = 40000            # Ungedreht: bis zu so vielen Dreiecken (Auswahl + Ziel) wird die Beruehrung schon beim Ziehen gerechnet
_CACHE = {}
_SOLID = {}


# ---------------------------------------------------------------- Dreiecke der Zielobjekte (je Fassung zwischengespeichert)
def _entry(o):
    key = (o.id, o.version)
    c = _CACHE.get(id(o))
    if c is not None and c[0] == key and c[1]['obj'] is o:
        return c[1]
    A = np.asarray(sc.world_tri_array(o)[0], dtype=np.float64).reshape(-1, 3, 3)
    e1, e2 = A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]
    n = np.cross(e1, e2)
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-12
    A, e1, e2, n, ln = A[ok], e1[ok], e2[ok], n[ok], ln[ok]
    if len(A) > BLOCK:
        # Dreiecke raeumlich sortieren (Morton-Ordnung der Mittelpunkte): ein Block aus BLOCK Nachbarn hat dann eine kleine Huelle,
        # und der Strahl prueft nur die Bloecke, deren Huelle er trifft
        cen = A.mean(1)
        lo_, hi_ = cen.min(0), cen.max(0)
        qn = np.clip(((cen - lo_) / np.maximum(hi_ - lo_, 1e-12) * 1023.0).astype(np.int64), 0, 1023)
        order = np.argsort(_part1by2(qn[:, 0]) | (_part1by2(qn[:, 1]) << 1) | (_part1by2(qn[:, 2]) << 2), kind='stable')
        A, e1, e2, n, ln = A[order], e1[order], e2[order], n[order], ln[order]
    N = n / ln[:, None]
    nb = (len(A) + BLOCK - 1) // BLOCK
    starts = np.arange(nb) * BLOCK
    if len(A):
        V = A.reshape(-1, 9)
        blo = np.minimum.reduceat(np.minimum(np.minimum(V[:, 0:3], V[:, 3:6]), V[:, 6:9]), starts)
        bhi = np.maximum.reduceat(np.maximum(np.maximum(V[:, 0:3], V[:, 3:6]), V[:, 6:9]), starts)
    else:
        blo = bhi = np.zeros((0, 3))
    ent = dict(obj=o, A=A, e1=e1, e2=e2, N=N, D=(N * A[:, 0]).sum(1), area=0.5 * ln, blo=blo, bhi=bhi,
               R=np.asarray(o.rot_mat(), dtype=np.float64),
               lo=A.reshape(-1, 3).min(0) if len(A) else np.zeros(3), hi=A.reshape(-1, 3).max(0) if len(A) else np.zeros(3))
    if len(_CACHE) > 200:
        _CACHE.clear()
    _CACHE[id(o)] = (key, ent)
    return ent


def vergessen():
    """Dreiecke und Koerper der Zielobjekte freigeben (160 Byte je Dreieck; sie hielten auch geloeschte Objekte fest)"""
    _CACHE.clear()
    _SOLID.clear()


def _part1by2(x):
    """Bits von x (bis 10 Bit) auf jede dritte Stelle spreizen (Morton-Code)."""
    x = x & 0x3FF
    x = (x | (x << 16)) & 0x030000FF
    x = (x | (x << 8)) & 0x0300F00F
    x = (x | (x << 4)) & 0x030C30C3
    x = (x | (x << 2)) & 0x09249249
    return x


def _ray_box(ro, rd, mn, mx, pad=1e-3):
    t0, t1 = 0.0, 1e18
    for i in range(3):
        if abs(rd[i]) < 1e-12:
            if ro[i] < mn[i] - pad or ro[i] > mx[i] + pad:
                return False
            continue
        a, b = (mn[i] - pad - ro[i]) / rd[i], (mx[i] + pad - ro[i]) / rd[i]
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


def raycast(ro, rd, objs):
    """Naechster Treffer des Strahls auf den Dreiecken der Objekte (numpy, Moeller-Trumbore).
    -> dict(t, obj, k (Dreieck), P (Treffpunkt), n (Normale zur Kamera hin)) oder None."""
    ro = np.asarray(ro, dtype=np.float64)
    rd = np.asarray(rd, dtype=np.float64)
    best = None
    for o in objs:
        mn, mx = o.aabb()
        if not _ray_box(ro, rd, mn, mx):
            continue
        e = _entry(o)
        if not len(e['A']):
            continue
        # Bloecke, deren Huelle der Strahl trifft (Platten-Test fuer alle Bloecke auf einmal)
        with np.errstate(divide='ignore', invalid='ignore'):
            inv_d = np.where(np.abs(rd) > 1e-12, 1.0 / np.where(np.abs(rd) > 1e-12, rd, 1.0), 1e18)
            ta = (e['blo'] - 1e-3 - ro) * inv_d
            tb = (e['bhi'] + 1e-3 - ro) * inv_d
        tn = np.minimum(ta, tb).max(1)
        tf = np.maximum(ta, tb).min(1)
        par = np.abs(rd) <= 1e-12
        if par.any():                                     # parallel zu einer Achse: nur Bloecke, die den Strahl umfassen
            inside = ((ro >= e['blo'] - 1e-3) & (ro <= e['bhi'] + 1e-3))[:, par].all(1)
            tf = np.where(inside, tf, -1.0)
        blk = np.flatnonzero((tf >= np.maximum(tn, 0.0)) & (tf > 0))
        if not len(blk):
            continue
        idx = (blk[:, None] * BLOCK + np.arange(BLOCK)[None, :]).ravel()
        idx = idx[idx < len(e['A'])]
        A0, E1, E2 = e['A'][idx, 0], e['e1'][idx], e['e2'][idx]
        p = np.cross(rd[None, :], E2)
        det = (E1 * p).sum(1)
        ok = np.abs(det) > 1e-14
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        s = ro[None, :] - A0
        u = (s * p).sum(1) * inv
        q = np.cross(s, E1)
        v = (q @ rd) * inv
        t = (E2 * q).sum(1) * inv
        hit = ok & (u >= -1e-7) & (u <= 1.0 + 1e-7) & (v >= -1e-7) & (u + v <= 1.0 + 1e-7) & (t > 1e-6)
        if not hit.any():
            continue
        hh = np.flatnonzero(hit)
        j = int(hh[np.argmin(t[hh])])
        k = int(idx[j])
        t = np.full(len(e['A']), np.inf)
        t[k] = float((E2[j] * q[j]).sum() * inv[j])
        if best is None or t[k] < best[0]:
            best = (float(t[k]), o, k)
    if best is None:
        return None
    t, o, k = best
    n = _entry(o)['N'][k].copy()
    if float(n @ rd) > 0:
        n = -n                                            # Flaeche von innen gesehen: die Normale zeigt zur Kamera
    return dict(t=t, obj=o, k=k, P=ro + rd * t, n=n)


# ---------------------------------------------------------------- Flaeche und ihr Rahmen
def plane_frame(n):
    """Rahmen einer Flaeche mit der Normalen n (Spalten x, y, n): liegend x entlang der Platte, stehend / schraeg x waagerecht und
    y die Schraege hinauf (wie layerling)."""
    n = np.asarray(n, dtype=np.float64)
    n = n / (np.linalg.norm(n) or 1.0)
    if abs(n[2]) > 0.999:
        x = np.array([1.0, 0.0, 0.0]) - n[0] * n
    else:
        x = np.cross([0.0, 0.0, 1.0], n)
    x /= np.linalg.norm(x)
    return np.column_stack([x, np.cross(n, x), n])


def face(o, k):
    """Die ebene, zusammenhaengende Flaeche des Objekts o um sein Dreieck k. -> dict(N (Normale der Dreiecke), pts (Punkte), seg
    (Randstrecken (m,2,3)), corners (Eckpunkte), centroid) oder None."""
    e = _entry(o)
    N, D, A = e['N'], e['D'], e['A']
    span = float(np.max(e['hi'] - e['lo'])) or 1.0
    tol = 1e-4 * max(1.0, span)
    sel = np.flatnonzero(((N @ N[k]) > math.cos(math.radians(COPLANAR_DEG))) & (np.abs(D - D[k]) < tol))
    if not len(sel):
        return None
    sub = A[sel]
    q = max(1e-6, 2e-6 * span)
    keys = np.round(sub.reshape(-1, 3) / q).astype(np.int64)
    first, inv = bigmesh.uniq3(keys)
    F = inv.reshape(-1, 3)
    V = sub.reshape(-1, 3)[first]
    m = len(F)
    if m > 1:
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        nv = len(V)
        rows = np.repeat(np.arange(m), 3)
        g = coo_matrix((np.ones(3 * m), (rows, m + F.ravel())), shape=(m + nv, m + nv))
        _nc, lab = connected_components(g, directed=False)
        kk = int(np.flatnonzero(sel == k)[0])
        keep = lab[:m] == lab[kk]
        F, sel = F[keep], sel[keep]
    E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
    Es = np.sort(E, axis=1)
    ue, cnt = np.unique(Es, axis=0, return_counts=True)
    bnd = ue[cnt == 1]
    used = np.unique(F)
    pts = V[used]
    ar = e['area'][sel]
    cen = (A[sel].mean(1) * ar[:, None]).sum(0) / max(float(ar.sum()), 1e-30)
    corners = []
    if len(bnd):
        inc = {}
        for a, b in bnd.tolist():
            inc.setdefault(a, []).append(b)
            inc.setdefault(b, []).append(a)
        cos_c = math.cos(math.radians(180.0 - CORNER_DEG))
        for vtx, nb in inc.items():
            if len(nb) != 2:
                corners.append(V[vtx])                    # Randpunkt mit mehr als zwei Randkanten: wie eine Ecke behandeln
                continue
            d1, d2 = V[nb[0]] - V[vtx], V[nb[1]] - V[vtx]
            l1, l2 = np.linalg.norm(d1), np.linalg.norm(d2)
            if l1 < 1e-12 or l2 < 1e-12:
                continue
            if float(d1 @ d2) / (l1 * l2) > cos_c:        # gerader Durchgang hat cos = -1; ab CORNER_DEG Knick: Ecke
                corners.append(V[vtx])
    return dict(N=N[k].copy(), pts=pts, seg=V[bnd] if len(bnd) else np.zeros((0, 2, 3)), corners=np.asarray(corners).reshape(-1, 3),
                centroid=cen, obj=o)


def face_axes(o, n, fc=None):
    """Kantenrichtungen (u, v) einer Flaeche mit der Normalen n: eine Achse des Zielobjekts, die in der Flaeche liegt (Quader, Keil,
    Pyramide, Zylindermantel), sonst die laengste Randkante, sonst der Rahmen der Flaeche (plane_frame)."""
    n = np.asarray(n, dtype=np.float64)
    R = np.asarray(o.rot_mat(), dtype=np.float64) if o is not None else np.eye(3)
    u = None
    if o is not None:
        d = [abs(float(R[:, i] @ n)) for i in range(3)]
        i = int(np.argmin(d))
        if d[i] < math.sin(math.radians(AXIS_DEG)):
            u = R[:, i] - float(R[:, i] @ n) * n
    if u is None and fc is not None and len(fc['seg']):
        dv = fc['seg'][:, 1] - fc['seg'][:, 0]
        j = int(np.argmax(np.linalg.norm(dv, axis=1)))
        u = dv[j] - float(dv[j] @ n) * n
    if u is None or np.linalg.norm(u) < 1e-9:
        u = plane_frame(n)[:, 0]
    u = u / np.linalg.norm(u)
    fx = plane_frame(n)[:, 0]
    if abs(float(u @ fx)) < 0.70710678:                    # die Achse naeher an der "waagerechten" Richtung der Flaeche wird u
        u = np.cross(n, u)
    if float(u @ fx) < 0:
        u = -u
    return u, np.cross(n, u)


def snap_lines(fc, u, v, frame=None):
    """Linien einer Flaeche, an denen der Magnet einrastet (absolute Werte entlang u und v): Raender, Mitte, Schwerpunkt, Ecken -
    dazu (frame = Ecken der Huelle des Zielobjekts) dessen Aussenmasse: an gerundeten Koerpern endet die ebene Flaeche schon dort, wo
    die Rundung beginnt; buendig sein sollen aber die Aussenseiten. -> (Liste u, Liste v), je [(Wert, Art)] mit Art 'rand', 'mitte',
    'ecke' - und die Ausdehnung der Flaeche je Richtung (bu, bv)."""
    out, bnds = [], []
    for ax in (u, v):
        p = fc['pts'] @ ax
        lo, hi = float(p.min()), float(p.max())
        L = [(lo, 'rand'), (hi, 'rand'), (0.5 * (lo + hi), 'mitte'), (float(fc['centroid'] @ ax), 'mitte')]
        if frame is not None and len(frame):
            fp = np.asarray(frame, dtype=np.float64) @ ax
            L += [(float(fp.min()), 'rand'), (float(fp.max()), 'rand'), (0.5 * float(fp.min() + fp.max()), 'mitte')]
        cs = (fc['corners'] @ ax) if len(fc['corners']) else np.zeros(0)
        if 0 < len(cs) <= 4 * MAX_LINES:
            for c in np.unique(np.round(cs, 6))[:MAX_LINES]:
                L.append((float(c), 'ecke'))
        uniq = []
        for val, kind in L:
            if not any(abs(val - w) < 1e-6 for w, _k in uniq):
                uniq.append((val, kind))
        out.append(uniq)
        bnds.append((lo, hi))
    return dict(u=out[0], v=out[1], bu=bnds[0], bv=bnds[1])


# ---------------------------------------------------------------- Setzen
def _rot_about(n, ang):
    """Drehmatrix um die Achse n (Einheitsvektor) um ang (Bogenmass)."""
    n = np.asarray(n, dtype=np.float64)
    c, s = math.cos(ang), math.sin(ang)
    K = np.array([[0.0, -n[2], n[1]], [n[2], 0.0, -n[0]], [-n[1], n[0], 0.0]])
    return np.eye(3) * c + s * K + (1.0 - c) * np.outer(n, n)


def frame_corners(pos, R, c_loc, ext):
    """Die acht Ecken des Rahmens (Huelle in eigener Lage) eines Objekts in der Welt."""
    s = np.array([[sx, sy, sz] for sx in (-0.5, 0.5) for sy in (-0.5, 0.5) for sz in (-0.5, 0.5)])
    return np.asarray(pos, dtype=np.float64) + (np.asarray(c_loc, dtype=np.float64) + s * np.asarray(ext, dtype=np.float64)) @ np.asarray(R).T


def extents(pts, u, v, n):
    """Wirkliche Ausdehnung der Punkte (m, 3) entlang u, v, n (Flaeche: u, v in ihr, n = Normale). -> (lo (3,), hi (3,), Bereich
    (u0, u1, v0, v1) der Punkte, die der Flaeche am naechsten sind - dort beruehrt eine ungedrehte Auswahl)."""
    Q = np.asarray(pts, dtype=np.float64).reshape(-1, 3) @ np.stack([np.asarray(a, dtype=np.float64) for a in (u, v, n)], axis=1)
    lo, hi = Q.min(0), Q.max(0)
    c = Q[Q[:, 2] <= lo[2] + 1e-4 * max(1.0, float((hi - lo).max()))]
    return lo, hi, (float(c[:, 0].min()), float(c[:, 0].max()), float(c[:, 1].min()), float(c[:, 1].max()))


def solid(A):
    """Dreiecke (T, 3, 3) in der Welt -> Koerper fuer close oder None (Netz nicht zu schliessen)."""
    k = len(csg.REPAIRS)
    try:
        return csg.manifold_from_arrays(np.asarray(A, dtype=np.float64), np.zeros(len(A), dtype=np.int64), repair=True)
    except Exception:  # noqa
        return None
    finally:
        del csg.REPAIRS[k:]                               # nur eine Abstandsrechnung: kein Reparatur-Hinweis an den Nutzer


def solid_of(o):
    """Koerper des Objekts o in der Welt, je Fassung zwischengespeichert."""
    c = _SOLID.get(id(o))
    if c is None or c[0] != (o.id, o.version) or c[1] is not o:
        if len(_SOLID) > 50:
            _SOLID.clear()
        c = _SOLID[id(o)] = ((o.id, o.version), o, solid(sc.world_tri_array(o)[0]))
    return c[2]


def close(movers, target, shift, n, limit, budget=1.0):
    """Wie weit (mm) die um shift verschobenen Koerper movers entgegen n geschoben werden muessen, bis sie target beruehren - 0, wenn
    sie es schon tun oder darin stecken, und 0, wenn auf dem Weg limit nichts kommt. Schrittweise um den kleinsten Abstand: so weit
    darf man sicher schieben, ohne einzudringen. Die Suchweite waechst nur langsam, bei feinen Netzen bleibt sie klein - sonst
    vergliche min_gap jedes Dreieck mit jedem (gemessen: 980 000 x 180 000 Dreiecke, Suchweite 10 mm = 55 s, 0,3 mm = 4 ms)."""
    n = np.asarray(n, dtype=np.float64)
    ms = [m for m in movers if m is not None]
    if target is None or not ms:
        return 0.0
    def edge(m):
        return math.sqrt(max(m.surface_area(), 1e-12) / max(1, m.num_tri()))
    cap = min(limit, max(0.05, 4.0 * min([edge(target)] + [edge(m) for m in ms])))
    d, L, t0 = 0.0, min(cap, 0.25), time.perf_counter()
    for _ in range(400):
        s = tuple(float(x) for x in np.asarray(shift, dtype=np.float64) - n * d)
        g = min(m.translate(s).min_gap(target, L) for m in ms)
        if g < (1e-3 if d == 0.0 else 2e-5):              # beruehrt (die Koerper rechnen mit einfacher Genauigkeit, ~1e-5 mm)
            return d
        d += g
        if d > limit or time.perf_counter() - t0 > budget:
            return 0.0
        L = min(cap, 2.0 * L if g >= L else g)            # nichts in Reichweite: weiter schauen; sonst wird der Abstand nur kleiner
    return d


def place(movers, lead, P, n, magnet=False, axes=None, lines=None, thr=(0.0, 0.0), grid=0.0, sink=False, keep=None):
    """Lage der Auswahl auf der Flaeche (Treffpunkt P, Normale n).
    movers: [(pos0 (3,), R0 (3,3), Mitte der Huelle lokal (3,), Ausdehnung (3,))] im Ausgangszustand; lead = Index des fuehrenden Teils.
    magnet: Kanten parallel zu axes = (u, v) der Flaeche drehen und an den Linien lines (snap_lines, absolut) einrasten, wenn naeher
    als thr = (mm entlang u, mm entlang v) - nur so, dass die Auswahl die Flaeche noch beruehrt (sonst schwebte sie daneben).
    Buendige Raender und Mitte auf Mitte haben leichten Vorrang (PREFER). grid > 0: statt Linien das Raster der Platte.
    sink: versenken (Shift, wie layerling #940) - die OBERSEITE der Auswahl liegt in der Flaeche, der Koerper steckt im Ziel.
    keep: ungedreht (Strg) - extents der Auswahl im Ausgangszustand entlang axes und n; sie legt sich mit ihrer der Flaeche
    zugewandten Seite an (sink: mit der abgewandten). info['touch']: beruehrt sie die Flaeche dort, wo sie liegt?
    -> ([(pos, R)] je Teil, info)."""
    P = np.asarray(P, dtype=np.float64)
    n = np.asarray(n, dtype=np.float64)
    n = n / (np.linalg.norm(n) or 1.0)
    if keep is not None:
        return _place_keep(movers, P, n, magnet, axes, lines, thr, grid, sink, keep)
    C0 = np.concatenate([frame_corners(*m) for m in movers])
    R0L = np.asarray(movers[lead][1], dtype=np.float64)
    up = R0L[:, 2] / np.linalg.norm(R0L[:, 2])
    side = np.array([0.0, 0.0, 1.0]) if abs(up[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u0 = np.cross(up, side)
    u0 /= np.linalg.norm(u0)
    v0 = np.cross(up, u0)
    cu, cv, cz = C0 @ u0, C0 @ v0, C0 @ up
    foot = up * (cz.max() if sink else cz.min()) + u0 * 0.5 * (cu.min() + cu.max()) + v0 * 0.5 * (cv.min() + cv.max())
    S = plane_frame(up).T @ R0L                           # eigene Drehung des fuehrenden Teils um seine Hochachse
    T = plane_frame(n) @ S @ R0L.T                        # dreht dessen Unterseite auf die Flaeche
    fu, fv = axes if axes is not None else (plane_frame(n)[:, 0], plane_frame(n)[:, 1])
    fu, fv = np.asarray(fu, dtype=np.float64), np.asarray(fv, dtype=np.float64)
    info = dict(P=P, n=n, u=fu, v=fv, snap_u=None, snap_v=None, magnet=bool(magnet), sink=bool(sink))
    if magnet:
        x = (T @ R0L)[:, 0]
        phi = math.atan2(float(n @ np.cross(fu, x)), float(fu @ x))
        step = 0.5 * math.pi
        T = _rot_about(n, round(phi / step) * step - phi) @ T          # Kanten parallel zu den Kanten der Flaeche
    Cr = (C0 - foot) @ T.T                               # gedrehte Ecken, Fusspunkt im Ursprung
    au, av = Cr @ fu, Cr @ fv
    ext_u, ext_v = (float(au.min()), float(au.max())), (float(av.min()), float(av.max()))
    off = _snap(P, fu, fv, ext_u, ext_v, lines, thr, grid, info) if magnet else [0.0, 0.0]
    shift = P - foot + off[0] * fu + off[1] * fv
    out = []
    for pos0, R0, _c, _e in movers:
        pos0 = np.asarray(pos0, dtype=np.float64)
        out.append((foot + T @ (pos0 - foot) + shift, T @ np.asarray(R0, dtype=np.float64)))
    info.update(foot=foot + shift, ext_u=ext_u, ext_v=ext_v, T=T)
    return out, info


def _place_keep(movers, P, n, magnet, axes, lines, thr, grid, sink, keep):
    """place ohne Drehung (Strg): nur verschieben. Mitte der Auswahl (in der Flaeche gemessen) auf dem Treffpunkt."""
    fu, fv = axes if axes is not None else (plane_frame(n)[:, 0], plane_frame(n)[:, 1])
    fu, fv = np.asarray(fu, dtype=np.float64), np.asarray(fv, dtype=np.float64)
    info = dict(P=P, n=n, u=fu, v=fv, snap_u=None, snap_v=None, magnet=bool(magnet), sink=bool(sink), keep=True)
    lo, hi, con = keep
    mu, mv = 0.5 * float(lo[0] + hi[0]), 0.5 * float(lo[1] + hi[1])
    foot = n * float(hi[2] if sink else lo[2]) + fu * mu + fv * mv
    ext_u, ext_v = (float(lo[0]) - mu, float(hi[0]) - mu), (float(lo[1]) - mv, float(hi[1]) - mv)
    off = _snap(P, fu, fv, ext_u, ext_v, lines, thr, grid, info) if magnet else [0.0, 0.0]
    shift = P - foot + off[0] * fu + off[1] * fv
    info.update(foot=foot + shift, ext_u=ext_u, ext_v=ext_v, T=np.eye(3), depth=float(hi[2] - lo[2]), touch=True)
    if lines is not None:
        su, sv = float(shift @ fu), float(shift @ fv)
        info['touch'] = all(a + s_ <= bd[1] + 1e-6 and b + s_ >= bd[0] - 1e-6
                            for a, b, s_, bd in ((con[0], con[1], su, lines['bu']), (con[2], con[3], sv, lines['bv'])))
    return [(np.asarray(m[0], dtype=np.float64) + shift, np.asarray(m[1], dtype=np.float64)) for m in movers], info


def _snap(P, fu, fv, ext_u, ext_v, lines, thr, grid, info):
    """Magnet: Versatz [entlang u, entlang v], mit dem die Auswahl (Ausdehnung ext_u, ext_v um den Fusspunkt) an einer Linie der
    Flaeche einrastet; traegt snap_u / snap_v in info ein."""
    off = [0.0, 0.0]
    Pu, Pv = float(P @ fu), float(P @ fv)
    for i, (ax_lo, ax_hi), Pa, ln_, bd, th in ((0, ext_u, Pu, lines['u'] if lines else None, lines['bu'] if lines else None, thr[0]),
                                               (1, ext_v, Pv, lines['v'] if lines else None, lines['bv'] if lines else None, thr[1])):
        anchors = ((ax_lo, 'rand'), (0.5 * (ax_lo + ax_hi), 'mitte'), (ax_hi, 'rand'))
        best = None
        if grid and grid > 0:
            a = Pa + ax_lo                            # Raster: die untere Kante der Auswahl auf eine Rasterlinie
            s_ = round(a / grid) * grid - a
            best = (abs(s_), s_, None, 'raster')
        elif ln_:
            for tval, tkind in ln_:
                for aval, akind in anchors:
                    s_ = (tval - Pa) - aval
                    if abs(s_) > th:
                        continue
                    lo_, hi_ = Pa + ax_lo + s_, Pa + ax_hi + s_
                    if bd is not None and (hi_ <= bd[0] + 1e-6 or lo_ >= bd[1] - 1e-6):
                        continue                      # die Auswahl laege ganz neben der Flaeche
                    sc_ = abs(s_) * PREFER.get((akind, tkind), 1.0)
                    if best is None or sc_ < best[0] - 1e-9:
                        best = (sc_, s_, tval, '%s/%s' % (akind, tkind))
        if best is not None:
            off[i] = best[1]
            info['snap_u' if i == 0 else 'snap_v'] = (best[2], best[3])
    return off


# ---------------------------------------------------------------- genaues Setzen (MCP)
FACES = {'top': (0, 0, 1), 'bottom': (0, 0, -1), 'right': (1, 0, 0), 'left': (-1, 0, 0), 'back': (0, 1, 0), 'front': (0, -1, 0)}


def support_face(o, face):
    """Seite face (FACES, im eigenen System des Objekts o) als Ebene: (Punkt, Normale) - der Punkt ist der aeusserste Punkt des
    Objekts in dieser Richtung, auf der Mittellinie seiner Huelle (Quader: Mitte der Seite; Kugel: Pol; Zylinder-Seite: Mantellinie)."""
    e = _entry(o)
    R = np.asarray(o.rot_mat(), dtype=np.float64)
    n = R @ np.asarray(FACES[face], dtype=np.float64)
    c = np.asarray(o.pos, dtype=np.float64)
    h = float(((e['A'].reshape(-1, 3) - c) @ n).max()) if len(e['A']) else 0.5 * float(np.abs(np.asarray(o.size) @ np.abs(FACES[face])))
    return c + n * h, n


def place_exact(movers, lead, P, n, axes, align=('center', 'center'), bounds=None, offset=(0.0, 0.0), sink=False, parallel=True):
    """Lage der Auswahl auf der Ebene (P, n) ohne Zeiger (MCP): wie place, aber genau ausgerichtet. align je Richtung u, v der
    Flaeche: 'min' / 'max' = Rand der Auswahl buendig mit dem Rand der Flaeche (innen), 'center' = Mitte auf Mitte, 'free' = Fuss
    auf P. bounds = ((umin, umax), (vmin, vmax)) der Flaeche (absolut entlang u, v); offset = (du, dv) mm zusaetzlich.
    parallel: Kanten parallel zur Flaeche drehen (wie der Magnet). -> ([(pos, R)], info)."""
    res, info = place(movers, lead, P, n, magnet=bool(parallel), axes=axes, lines=None, thr=(0.0, 0.0), grid=0.0, sink=sink)
    fu, fv = info['u'], info['v']
    foot = info['foot']
    shift = np.zeros(3)
    for i, (ax, ext, al) in enumerate(((fu, info['ext_u'], align[0]), (fv, info['ext_v'], align[1]))):
        f = float(foot @ ax)
        if al == 'free' or bounds is None:
            s_ = 0.0
        elif al == 'min':
            s_ = bounds[i][0] - (f + ext[0])
        elif al == 'max':
            s_ = bounds[i][1] - (f + ext[1])
        elif al == 'center':
            s_ = 0.5 * (bounds[i][0] + bounds[i][1]) - (f + 0.5 * (ext[0] + ext[1]))
        else:
            raise ValueError('align: min, center, max oder free')
        shift += (s_ + float(offset[i])) * ax
    out = [(pos + shift, R) for pos, R in res]
    info['foot'] = foot + shift
    return out, info
