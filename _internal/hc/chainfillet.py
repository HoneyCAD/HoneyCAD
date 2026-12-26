# HoneyCAD - Copyright (C) 2026 The HoneyCAD Authors
# SPDX-License-Identifier: GPL-3.0-or-later
# Licensed under the GNU GPL v3 or later with the HoneyCAD add-on exception (see LICENSE and ADDON-EXCEPTION.md).
"""Kantenabrundung beliebiger Netze (STL/OBJ) als echte Rollkugel je Kantenzug.

Fuer jeden Zug scharfer Kanten (Knick >= min_deg, gleiche Art konvex/konkav) wird an jedem Punkt der Kugelmittelpunkt bestimmt,
der beide angrenzenden Flaechen beruehrt (Iteration ueber die naechsten Punkte des Netzes - funktioniert auch auf gebogenen
Flaechen und Facetten). Die Querschnitte (Beruehrpunkt, Kreisbogen, Beruehrpunkt, aussen) werden zu einem Schneidkoerper
verbunden: konvex abtragen, konkav auffuellen. Ecken (mehrere konvexe Zuege an einem Punkt) bekommen ein Kugelstueck.
Exakte Kreisbogen-Profile, keine Voxel, keine Fransen.
"""
import math
import time

import numpy as np

from . import csg

LAST = {}
H_OUT = 0.35          # Schneidkoerper ragen so weit (x r) ueber die Flaechen hinaus
MIN_TURN = 6.0        # darunter (Grad) gilt ein Querschnitt als flach - Zug endet dort
CORNERS = True
PRE_SIMPLIFY = 0.02   # mm
CHECK = False
TIGHT_FANS = False
TIGHT_SHRINK = True
TOPO = True
TOPO_MAX_BUILDS = 16
EXTEND = 1.0          # Ueberstand (x r) der Kantenwerkzeuge ueber konvexe Ecken
CHECK_ROUNDS = 1
VAR_RADIUS = False    # Radius je Querschnitt so gross wie moeglich, entlang des Zuges STETIG (keine Stufen), an Engstellen auslaufend
LADDER = (1.0, 0.8, 0.65, 0.5, 0.4, 0.3, 0.22, 0.15)
SLOPE = 0.35          # groesste Radiusaenderung je mm Zuglaenge
R_MIN = 0.12          # x r: darunter kein Werkzeug mehr
DEBUG = None
FLIP = True
CORNER_REACH = 1.6    # x Abstand der Beruehrpunkte: bis dorthin reicht der Uebergang der Kugelecke
CORNER_MAX_TRIS = 12000
KEEP_MIN_TRIS = 30000  # groessere Netze, die das Vereinfachen stark ausduennt (unter KEEP_RATIO), behalten ihr volles Netz
KEEP_RATIO = 0.6
TRIM_REL = 0.0        # ... bzw. kleiner als dieser Anteil des mittleren Knicks des Zuges
TAPER_START = 0.06    # x Zone: kleinster Radius am Beginn des Auslaufens
TRIM_DEG = 35.0       # freie Zugenden: Kanten mit kleinerem Knick werden abgeschnitten (die Kante verlaeuft sich dort)
FREE_MIN = 2.0        # x r je freiem Ende: kuerzere offene Zuege mit freien Enden gelten nicht als Kante
LOOK = 0.5            # mm: Richtungswechsel an einem Zugpunkt wird ueber diese Weglaenge gemessen
MICRO_EDGE = 0.12     # mm: kuerzere Kanten mitten im Zug bekommen keinen eigenen Querschnitt
EXTEND_MAX_TURN = 120.0
TAPER_FREE = True
TAPER = 3.0           # x r: an gemischten Ecken (konvexer Zug trifft konkaven) laeuft der Radius ueber diese Laenge auf 0 aus (0 = aus)
MIN_CHAIN = 0.6       # x r: kuerzere offene Zuege gelten nicht als Kante
NEW_EDGE_OFF = 0.03   # mm: Kante gilt als neu entstanden (Grat einer Fuellung), wenn sie so weit vom Original liegt
TWO_PASS = False      # erst konkave Kanten fuellen, dann auf dem Ergebnis die konvexen abtragen
TRUE_TOL = 0.25       # mm: Abstand einer Netzkante von einer echten Kante der erkannten Flaechen
NEAR = 0.6            # x r: Abstand zu einer parallelen Kante der anderen Art, unter dem nicht gerundet wird (0 = aus)


class Mesh:
    def __init__(self, T):
        q = np.round(T.reshape(-1, 3) * 1e5).astype(np.int64)
        u, inv = np.unique(q, axis=0, return_inverse=True)
        self.V = u / 1e5
        self.F = inv.reshape(-1, 3)
        N = np.cross(self.V[self.F[:, 1]] - self.V[self.F[:, 0]], self.V[self.F[:, 2]] - self.V[self.F[:, 0]])
        self.area2 = np.linalg.norm(N, axis=1)
        self.N = N / np.maximum(self.area2, 1e-30)[:, None]
        F = self.F
        E = np.concatenate([F[:, [0, 1]], F[:, [1, 2]], F[:, [2, 0]]])
        fi = np.tile(np.arange(len(F)), 3)
        nv = len(self.V)
        key = np.minimum(E[:, 0], E[:, 1]) * nv + np.maximum(E[:, 0], E[:, 1])
        o = np.argsort(key, kind='stable')
        ks, Es, fs = key[o], E[o], fi[o]
        same = np.nonzero(ks[1:] == ks[:-1])[0]
        self.ea = Es[same]                    # Kante, wie sie in Flaeche fa umlaeuft (a -> b)
        self.fa = fs[same]
        self.fb = fs[same + 1]
        c = np.einsum('ij,ij->i', self.N[self.fa], self.N[self.fb]).clip(-1, 1)
        self.turn = np.degrees(np.arccos(c))
        cb = self.V[self.F[self.fb]].mean(1)
        self.convex = np.einsum('ij,ij->i', self.N[self.fa], cb - self.V[self.ea[:, 0]]) < 0
        self.edge_of = {}
        for k, (a, b) in enumerate(self.ea.tolist()):
            self.edge_of[(a, b)] = k
            self.edge_of[(b, a)] = k
        # Flaechen-Nachbarschaft ueber nicht scharfe Kanten
        self.fnb = [[] for _ in range(len(F))]
        for k in range(len(self.fa)):
            self.fnb[self.fa[k]].append((self.fb[k], k))
            self.fnb[self.fb[k]].append((self.fa[k], k))
        self.vf = [[] for _ in range(nv)]
        for f, tri in enumerate(F.tolist()):
            for v in tri:
                self.vf[v].append(f)


def _chains(M, sharp):
    """Scharfe Kanten (Indizes) zu Zuegen: [(punkte, kanten)] - Zug endet an Punkten mit != 2 scharfen Kanten, Wechsel
    konvex/konkav oder starkem Richtungswechsel."""
    adj = {}
    for k in sharp:
        a, b = M.ea[k]
        adj.setdefault(a, []).append(k)
        adj.setdefault(b, []).append(k)
    used = set()

    def other(k, v):
        a, b = M.ea[k]
        return b if a == v else a

    def far_dir(v, k):
        """Richtung von v entlang Kante k, gemessen bis mindestens LOOK mm Weglaenge (ueber Punkte mit genau 2 scharfen
        Kanten hinweg) - Mikrokanten der STL (0,05 mm, beliebige Richtung) taeuschen sonst eine Ecke vor."""
        p0 = M.V[v]
        w, kk, ln = v, k, 0.0
        for _s in range(40):
            w2 = other(kk, w)
            ln += float(np.linalg.norm(M.V[w2] - M.V[w]))
            w = w2
            if ln >= LOOK:
                break
            nx = adj.get(w, [])
            if len(nx) != 2:
                break
            k_n = nx[0] if nx[1] == kk else nx[1]
            if M.convex[k_n] != M.convex[kk]:
                break
            kk = k_n
        return M.V[w] - p0

    def cont(v, k):
        ks = adj.get(v, [])
        if len(ks) != 2:
            return None
        k2 = ks[0] if ks[1] == k else ks[1]
        if M.convex[k2] != M.convex[k]:
            return None
        a0 = far_dir(v, k)
        a1 = far_dir(v, k2)
        c = np.dot(a0, a1) / max(np.linalg.norm(a0) * np.linalg.norm(a1), 1e-12)
        if c > -math.cos(math.radians(50)):           # Richtungswechsel > 50 Grad: Ecke
            return None
        return k2

    out = []
    for k0 in sharp:
        if k0 in used:
            continue
        used.add(k0)
        a, b = M.ea[k0]
        pts, ks = [a, b], [k0]
        # vorwaerts
        v, k = b, k0
        while True:
            k2 = cont(v, k)
            if k2 is None or k2 in used:
                break
            used.add(k2)
            v = other(k2, v)
            pts.append(v)
            ks.append(k2)
            k = k2
            if v == pts[0]:
                break
        if pts[-1] != pts[0]:
            v, k = a, k0
            while True:
                k2 = cont(v, k)
                if k2 is None or k2 in used:
                    break
                used.add(k2)
                v = other(k2, v)
                pts.insert(0, v)
                ks.insert(0, k2)
                k = k2
        out.append((pts, ks))
    return out


def _closest_on_tris(P, A, B, C):
    """Naechster Punkt je Punkt P (n,3) auf den Dreiecken (m,3): -> (punkte (n,3), dreieck (n,))."""
    best = np.full(len(P), np.inf)
    bp = np.zeros_like(P)
    bi = np.zeros(len(P), dtype=int)
    ab, ac = B - A, C - A
    for s in range(0, len(A), 512):
        a, b_, c_ = A[s:s + 512], B[s:s + 512], C[s:s + 512]
        e0, e1 = ab[s:s + 512], ac[s:s + 512]
        d00 = (e0 * e0).sum(1)
        d01 = (e0 * e1).sum(1)
        d11 = (e1 * e1).sum(1)
        det = np.maximum(d00 * d11 - d01 * d01, 1e-30)
        w = P[:, None, :] - a[None]
        d20 = (w * e0[None]).sum(2)
        d21 = (w * e1[None]).sum(2)
        v_ = (d11 * d20 - d01 * d21) / det
        w_ = (d00 * d21 - d01 * d20) / det
        inside = (v_ >= 0) & (w_ >= 0) & (v_ + w_ <= 1)
        Q = a[None] + v_[..., None] * e0[None] + w_[..., None] * e1[None]
        # Randfaelle: naechster Punkt auf den drei Kanten
        def seg(p0, p1):
            d = p1 - p0
            t = (((P[:, None, :] - p0[None]) * d[None]).sum(2) / np.maximum((d * d).sum(1), 1e-30)[None]).clip(0, 1)
            return p0[None] + t[..., None] * d[None]
        cand = [seg(a, b_), seg(b_, c_), seg(c_, a)]
        dist = [np.linalg.norm(P[:, None, :] - x, axis=2) for x in cand]
        k = np.argmin(np.stack(dist), axis=0)
        Qe = np.where((k == 0)[..., None], cand[0], np.where((k == 1)[..., None], cand[1], cand[2]))
        Q = np.where(inside[..., None], Q, Qe)
        d = np.linalg.norm(P[:, None, :] - Q, axis=2)
        j = np.argmin(d, axis=1)
        dj = d[np.arange(len(P)), j]
        upd = dj < best
        best[upd] = dj[upd]
        bp[upd] = Q[np.arange(len(P)), j][upd]
        bi[upd] = (s + j)[upd]
    return bp, bi


def _face_edges(M):
    if not hasattr(M, '_fe'):
        fe = []
        for tri in M.F.tolist():
            fe.append([M.edge_of.get((tri[0], tri[1])), M.edge_of.get((tri[1], tri[2])), M.edge_of.get((tri[2], tri[0]))])
        M._fe = fe
        M._Vl = M.V.tolist()
        M._ea = M.ea.tolist()
        M._fab = list(zip(M.fa.tolist(), M.fb.tolist()))
    return M._fe


def _trace(M, m, nrm, f, e_in, reach):
    """Schnittlinie der Ebene (Punkt m, Normale nrm) mit dem Netz, beginnend in Flaeche f (eingetreten ueber Kante e_in bei m),
    bis 'reach' von m entfernt -> Punktliste [m, ...]."""
    fe = _face_edges(M)
    V, EA, FAB = M._Vl, M._ea, M._fab
    mx, my, mz = m
    nx, ny, nz = nrm
    out = [tuple(m)]
    r2 = reach * reach
    for _s in range(600):
        nxt = None
        for e in fe[f]:
            if e is None or e == e_in:
                continue
            a, b = EA[e]
            pa, pb = V[a], V[b]
            sa = nx * (pa[0] - mx) + ny * (pa[1] - my) + nz * (pa[2] - mz)
            sb = nx * (pb[0] - mx) + ny * (pb[1] - my) + nz * (pb[2] - mz)
            if (sa <= 0 < sb) or (sb <= 0 < sa):
                t = sa / (sa - sb)
                q = (pa[0] + t * (pb[0] - pa[0]), pa[1] + t * (pb[1] - pa[1]), pa[2] + t * (pb[2] - pa[2]))
                nxt = (e, q)
                break
        if nxt is None:
            break
        e, q = nxt
        out.append(q)
        if (q[0] - mx) ** 2 + (q[1] - my) ** 2 + (q[2] - mz) ** 2 > r2:
            break
        fa, fb = FAB[e]
        f = fb if fa == f else fa
        e_in = e
    return np.asarray(out)


def _closest_on_poly(c, L):
    """naechster Punkt auf dem Linienzug L (k,3) zu c -> (punkt, segmentrichtung)."""
    a, b = L[:-1], L[1:]
    d = b - a
    t = (((c - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-30)).clip(0, 1)
    Q = a + t[:, None] * d
    j = int(np.argmin(((Q - c) ** 2).sum(1)))
    return Q[j], d[j]


def _resample(P, k):
    """Linienzug P (n,2) gleichmaessig nach Bogenlaenge auf k+1 Punkte."""
    d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    if d[-1] < 1e-12:
        return np.repeat(P[:1], k + 1, axis=0)
    t = np.linspace(0.0, d[-1], k + 1)
    return np.stack([np.interp(t, d, P[:, 0]), np.interp(t, d, P[:, 1])], axis=1)


def _poly_dist(X, L):
    """Abstand der Punkte X (n,2) zum Linienzug L (m,2)."""
    a, b = L[:-1], L[1:]
    dd = b - a
    t = (((X[:, None, :] - a[None]) * dd[None]).sum(2) / np.maximum((dd * dd).sum(1), 1e-30)[None]).clip(0, 1)
    Q = a[None] + t[..., None] * dd[None]
    return np.linalg.norm(X[:, None, :] - Q, axis=2).min(1)


def _section_at(M, m, T, k, r, convex, reach, swap=False, steps=8):
    """Querschnitt an Punkt m auf Zugkante k: exakte 2D-Rollkugel (Oeffnen bzw. Schliessen) des Schnittpolygons in der Ebene
    senkrecht zur Kante -> (kurve (K+1,3) von Seite A nach B, nA, nB, m) oder None."""
    mf = csg._mf
    ctx = _sec_ctx(M)
    if ctx is not None:
        # Rust (hc_rust.SecCtx): Schnittlinien verfolgen und nach dem Oeffnen/Schliessen (Manifold) die Kurve auswaehlen und
        # abtasten. Der 2D-Rahmen bleibt in numpy (gleiche Rundung wie die Python-Fassung -> gleiche Wahl bei Gleichstand).
        m3 = [float(x) for x in m]
        fa, fb = int(M.fa[k]), int(M.fb[k])
        if swap:
            fa, fb = fb, fa
        LA, LB = ctx.traces(m3, [float(x) for x in T], int(k), float(reach), bool(swap))
        if len(LA) < 2 or len(LB) < 2:
            return None
        LA, LB = np.asarray(LA), np.asarray(LB)
        nA0 = M.N[fa] - np.dot(M.N[fa], T) * T
        nB0 = M.N[fb] - np.dot(M.N[fb], T) * T
        bis = nA0 / max(np.linalg.norm(nA0), 1e-12) + nB0 / max(np.linalg.norm(nB0), 1e-12)
        if np.linalg.norm(bis) < 1e-9:
            return None
        bis /= np.linalg.norm(bis)
        u = bis
        v = np.cross(T, u)
        A2 = np.stack([(LA - m) @ u, (LA - m) @ v], axis=1)
        B2 = np.stack([(LB - m) @ u, (LB - m) @ v], axis=1)
        ring = np.concatenate([A2[::-1], B2[1:], np.array([[-1.5 * reach, 0.0]])])
        try:
            cs = mf.CrossSection([ring.tolist()], mf.FillRule.EvenOdd)
            seg = max(16, 4 * int(steps))
            if convex:
                op = cs.offset(-r, mf.JoinType.Round, 2.0, seg).offset(r, mf.JoinType.Round, 2.0, seg)
            else:
                op = cs.offset(r, mf.JoinType.Round, 2.0, seg).offset(-r, mf.JoinType.Round, 2.0, seg)
            polys = [np.ascontiguousarray(p, dtype=np.float64).reshape(-1, 2) for p in op.to_polygons()]
        except Exception:   # noqa
            return None
        if not polys:
            return None
        res = ctx.sec_b(polys, ring.tolist(), A2.tolist(), B2.tolist(), [float(x) for x in u], [float(x) for x in v], m3,
                        float(r), float(reach), int(steps))
        if res is None:
            return None
        return np.asarray(res[0]), np.asarray(res[1]), np.asarray(res[2])
    return _section_at_py(M, m, T, k, r, convex, reach, swap, steps)


def _sec_ctx(M):
    """Rust-Kontext fuer die Querschnitte (einmal je Netz), None ohne Rust."""
    from . import rustcore
    if rustcore.R is None:
        return None
    c = getattr(M, '_sctx', None)
    if c is None:
        fe = np.asarray([[-1 if e is None else e for e in row] for row in _face_edges(M)], dtype=np.int64).reshape(-1, 3)
        c = M._sctx = rustcore.R.SecCtx(np.ascontiguousarray(M.V, dtype=np.float64), np.ascontiguousarray(M.N, dtype=np.float64),
                                        np.ascontiguousarray(M.ea, dtype=np.int64).reshape(-1, 2), np.ascontiguousarray(M.fa, dtype=np.int64),
                                        np.ascontiguousarray(M.fb, dtype=np.int64), fe)
    return c


def _section_at_py(M, m, T, k, r, convex, reach, swap=False, steps=8):
    mf = csg._mf
    fa, fb = int(M.fa[k]), int(M.fb[k])
    if swap:
        fa, fb = fb, fa
    LA = _trace(M, m, T, fa, k, reach)
    LB = _trace(M, m, T, fb, k, reach)
    if len(LA) < 2 or len(LB) < 2:
        return None
    # 2D-Rahmen in der Schnittebene
    nA0 = M.N[fa] - np.dot(M.N[fa], T) * T
    nB0 = M.N[fb] - np.dot(M.N[fb], T) * T
    bis = nA0 / max(np.linalg.norm(nA0), 1e-12) + nB0 / max(np.linalg.norm(nB0), 1e-12)
    if np.linalg.norm(bis) < 1e-9:
        return None
    bis /= np.linalg.norm(bis)
    u = bis
    v = np.cross(T, u)
    to2 = lambda P: np.stack([(P - m) @ u, (P - m) @ v], axis=1)
    A2, B2 = to2(LA), to2(LB)
    deep = np.array([-1.5 * reach, 0.0])                # tief im Material (gegen die Winkelhalbierende)
    ring = np.concatenate([A2[::-1], B2[1:], deep[None]])
    try:
        cs = mf.CrossSection([ring.tolist()], mf.FillRule.EvenOdd)
        seg = max(16, 4 * int(steps))
        if convex:
            op = cs.offset(-r, mf.JoinType.Round, 2.0, seg).offset(r, mf.JoinType.Round, 2.0, seg)
        else:
            op = cs.offset(r, mf.JoinType.Round, 2.0, seg).offset(-r, mf.JoinType.Round, 2.0, seg)
        polys = [np.asarray(p, float) for p in op.to_polygons()]
    except Exception:   # noqa
        return None
    if not polys:
        return None
    orig = np.concatenate([A2[::-1], B2[1:]])
    best = None
    for Pg in polys:
        if len(Pg) < 3:
            continue
        dm = np.linalg.norm(Pg, axis=1).min()
        if best is None or dm < best[0]:
            best = (dm, Pg)
    if best is None:
        return None
    Pg = best[1]
    off = _poly_dist(Pg, orig) > max(1e-4, 2e-3 * r)        # Punkte der neuen Rundungskurve
    if not off.any() or off.all():
        return None
    n = len(Pg)
    # zusammenhaengenden Lauf neuer Punkte nahe m finden (zyklisch)
    idx = np.nonzero(off)[0]
    runs = []
    start = None
    for i in range(n):
        if off[i] and (start is None):
            start = i
        if not off[i] and start is not None:
            runs.append((start, i - 1)); start = None
    if start is not None:
        if runs and runs[0][0] == 0:
            runs[0] = (start, runs[0][1] + n)
        else:
            runs.append((start, n - 1))
    def rd(rn):
        ids = [j % n for j in range(rn[0], rn[1] + 1)]
        return np.linalg.norm(Pg[ids], axis=1).min()
    rn = min(runs, key=rd)
    ids = [j % n for j in range(rn[0] - 1, rn[1] + 2)]       # mit je einem Punkt auf dem Original
    C2 = Pg[ids]
    if np.linalg.norm(C2, axis=1).min() > 2.5 * r * (1.0 + reach):
        return None
    # Richtung: von Seite A nach Seite B
    if _poly_dist(C2[:1], A2)[0] > _poly_dist(C2[-1:], A2)[0]:
        C2 = C2[::-1]
    to3 = lambda P2: m + P2[:, :1] * u + P2[:, 1:] * v
    K = max(2, int(steps) * 2)
    Cr = _resample(C2, K)
    # Normalen an den Enden: aus dem Umlaufsinn des Schnittpolygons (aussen = rechts bei Gegenuhrzeigersinn)
    area = 0.5 * float(np.sum(ring[:, 0] * np.roll(ring[:, 1], -1) - np.roll(ring[:, 0], -1) * ring[:, 1]))
    rot = -1.0 if area > 0 else 1.0

    def norm_at(p):
        L2 = orig
        a_, b_ = L2[:-1], L2[1:]
        dd = b_ - a_
        t = (((p - a_) * dd).sum(1) / np.maximum((dd * dd).sum(1), 1e-30)).clip(0, 1)
        Q = a_ + t[:, None] * dd
        j = int(np.argmin(np.linalg.norm(Q - p, axis=1)))
        tt = dd[j] / max(np.linalg.norm(dd[j]), 1e-12)
        return rot * np.array([-tt[1], tt[0]])
    nA2, nB2 = norm_at(Cr[0]), norm_at(Cr[-1])
    nA3 = nA2[0] * u + nA2[1] * v
    nB3 = nB2[0] * u + nB2[1] * v
    return to3(Cr), nA3, nB3


def _one_section(M, m, T, k, sw, radii, r, convex, reach, steps):
    """Ein Querschnitt (Kurve + Aussenpunkte) mit dem ersten Radius aus 'radii', der einen einfachen Querschnitt ergibt:
    Beruehrpunkte so weit vom Zug, wie der Knickwinkel es verlangt, Kurve nicht zu lang - sonst (schmale Stufe, Schlitz,
    Topologiewechsel) kleiner. -> (Feld oder None, phi)
    steps = 0 (seit 0.185.1): Fase. Beide Raender liegen im Abstand r auf den Flaechen; gefunden mit der Kugel, die genau dort beruehrt."""
    tk = math.radians(min(float(M.turn[k]), 160.0))
    sc = None
    for rr in radii:
        if steps <= 0:
            rr = rr / max(0.2, math.tan(tk / 2.0))
            reach = max(reach, 2.0 * rr + r + 0.5)
        sc = _section_at(M, m, T, k, rr, convex, reach, sw, max(1, steps))
        if sc is None:
            continue
        curve = sc[0]
        dmax = 1.35 * rr * math.tan(tk / 2.0) + 0.05 + 0.1 * rr
        ln = float(np.linalg.norm(np.diff(curve, axis=0), axis=1).sum())
        ends = max(np.linalg.norm(curve[0] - m), np.linalg.norm(curve[-1] - m))
        if ends <= dmax and ln <= 1.4 * rr * max(tk, 0.2) + 0.1 * rr:
            break
        sc = None
    if sc is None:
        return None, 0.0
    curve, nA, nB = sc
    if steps <= 0:
        curve = np.stack([curve[0], (curve[0] + curve[-1]) / 2.0, curve[-1]])
    phi = math.acos(max(-1.0, min(1.0, float(np.dot(nA, nB)))))
    sgn = 1.0 if convex else -1.0
    h = H_OUT * r
    bis = nA + nB
    bis = bis / max(np.linalg.norm(bis), 1e-12)
    outer = [curve[-1] + sgn * h * nB, np.asarray(m) + sgn * (h + 0.05 * r) * bis, curve[0] + sgn * h * nA]
    return np.concatenate([curve, np.asarray(outer)]), phi


def _sections(M, pts, ks, r, convex, steps):
    """Querschnitte an den Mitten der Zugkanten und an den Zugenden -> Liste von Querschnitts-Feldern (oder None)."""
    V = M.V
    tmax = max(float(M.turn[k]) for k in ks)
    reach = r * (math.tan(math.radians(min(tmax, 170.0)) / 2.0) + 2.0) + 0.5
    places = []
    for i, k in enumerate(ks):
        a, b = V[pts[i]], V[pts[i + 1]]
        d = b - a
        L = float(np.linalg.norm(d))
        T = d / max(L, 1e-12)
        eps = min(1e-3, 0.05 * L)
        sw = int(M.ea[k][0]) != int(pts[i])
        if L < MICRO_EDGE and len(ks) > 2 and 0 < i < len(ks) - 1:
            continue                                    # Mikrokante mitten im Zug: Richtung ist Zufall, kein Querschnitt
        if i == 0 and pts[0] != pts[-1]:
            places.append((a + eps * T, T, k, sw))
        nsub = max(1, int(math.ceil(L / max(2.0 * r, 0.5)))) if L > 4 * r else 1
        for j in range(nsub):
            places.append((a + (j + 0.5) / nsub * d, T, k, sw))
        if i == len(ks) - 1 and pts[0] != pts[-1]:
            places.append((b - eps * T, T, k, sw))
    secs = []
    phis = []
    for m, T, k, sw in places:
        sc, phi = _one_section(M, m, T, k, sw, (r, 0.5 * r, 0.25 * r), r, convex, reach, steps)
        secs.append(sc)
        phis.append(phi)
    return secs, np.asarray(phis), places


def _places(M, pts, ks, r):
    V = M.V
    places = []
    for i, k in enumerate(ks):
        a, b = V[pts[i]], V[pts[i + 1]]
        d = b - a
        L = float(np.linalg.norm(d))
        T = d / max(L, 1e-12)
        eps = min(1e-3, 0.05 * L)
        sw = int(M.ea[k][0]) != int(pts[i])
        if L < MICRO_EDGE and len(ks) > 2 and 0 < i < len(ks) - 1:
            continue                                    # Mikrokante mitten im Zug: Richtung ist Zufall, kein Querschnitt
        if i == 0 and pts[0] != pts[-1]:
            places.append((a + eps * T, T, k, sw))
        nsub = max(1, int(math.ceil(L / max(2.0 * r, 0.5)))) if L > 4 * r else 1
        for j in range(nsub):
            places.append((a + (j + 0.5) / nsub * d, T, k, sw))
        if i == len(ks) - 1 and pts[0] != pts[-1]:
            places.append((b - eps * T, T, k, sw))
    return places


def _sections_var(M, chains, r, steps, T0, corner_v):
    """Querschnitte aller Zuege mit STETIGEM Radius: je Stelle der groesste Radius der Leiter, der einen gueltigen, formtreuen
    Querschnitt ergibt; danach entlang des Zuges begrenzt auf SLOPE je mm (laeuft an Engstellen und freien Zugenden gegen 0
    aus, statt als Stufe abzubrechen). -> [(secs, places, konvex)] je Zug."""
    from . import meshcheck
    info = []
    for pts, ks in chains:
        conv = bool(M.convex[ks[0]])
        places = _places(M, pts, ks, r)
        tmax = max(float(M.turn[k]) for k in ks)
        reach = r * (math.tan(math.radians(min(tmax, 170.0)) / 2.0) + 2.0) + 0.5
        P = np.asarray([pl[0] for pl in places])
        sarc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]) if len(P) > 1 else np.zeros(len(P))
        closed = pts[0] == pts[-1]
        total = float(sarc[-1] + np.linalg.norm(P[-1] - P[0])) if closed and len(P) > 1 else 0.0
        info.append(dict(conv=conv, places=places, reach=reach, s=sarc, closed=closed, total=total,
                         F=[None] * len(places), sec=[None] * len(places), pts=pts))

    def far_mask(items, thr):
        """items: [(ci, i, sc)] -> Menge der (ci, i) mit Punkten weiter als thr vom Original"""
        if not items:
            return set()
        Xc = np.concatenate([sc_[:-3] for _a, _b, sc_ in items])
        own = np.concatenate([[n] * (len(sc_) - 3) for n, (_a, _b, sc_) in enumerate(items)])
        far = meshcheck.far_points(T0, Xc, thr)
        return {(items[n][0], items[n][1]) for n in set(np.asarray(own)[far].tolist())}

    # Mikrostufen / duenne Stege: liegt nahe (< NEAR x r) eine fast parallele scharfe Kante der ANDEREN Art (konvex neben konkav),
    # passt dort keine Rollkugel dazwischen - getrennt gerechnete Werkzeuge wuerden sich ueberlagern (Laschen). Dort nicht runden.
    if NEAR > 0:
        segs = [(M.V[pts[i]], M.V[pts[i + 1]], bool(M.convex[ks[0]])) for pts, ks in chains for i in range(len(ks))]
        if segs:
            SA = np.asarray([s_[0] for s_ in segs])
            SB = np.asarray([s_[1] for s_ in segs])
            SC = np.asarray([s_[2] for s_ in segs])
            SD = SB - SA
            SL = np.maximum(np.linalg.norm(SD, axis=1), 1e-12)
            SU = SD / SL[:, None]
            for d in info:
                if not d['places']:
                    continue
                P = np.asarray([pl[0] for pl in d['places']])
                Tg = np.asarray([pl[1] for pl in d['places']])
                oth = SC != d['conv']
                if not oth.any():
                    continue
                A_, U_, L_ = SA[oth], SU[oth], SL[oth]
                W = P[:, None, :] - A_[None]
                t = np.clip((W * U_[None]).sum(2), 0.0, L_[None])
                dist = np.linalg.norm(W - t[..., None] * U_[None], axis=2)
                par = np.abs(Tg @ U_.T) > 0.8
                hit = ((dist < NEAR * r) & par).any(1)
                for i in np.nonzero(hit)[0].tolist():
                    d['F'][i] = 0.0
    for lev in LADDER:
        rr = lev * r
        got = []
        for ci, d in enumerate(info):
            for i, (m, T, k, sw) in enumerate(d['places']):
                if d['F'][i] is not None:
                    continue
                sc_, _phi = _one_section(M, m, T, k, sw, (rr,), r, d['conv'], d['reach'], steps)
                if sc_ is not None:
                    got.append((ci, i, sc_))
        bad = far_mask(got, 1.02 * rr + 0.01)
        for ci, i, sc_ in got:
            if (ci, i) not in bad:
                info[ci]['F'][i] = rr
                info[ci]['sec'][i] = sc_
    out = []
    redo = []
    for ci, d in enumerate(info):
        n = len(d['places'])
        F = np.asarray([f if f is not None else 0.0 for f in d['F']])
        skip = np.zeros(n, dtype=bool)
        if not d['closed'] and n:
            for e, v in ((0, d['pts'][0]), (n - 1, d['pts'][-1])):
                if v in corner_v:
                    if F[e] <= 0:
                        skip[e] = True                  # Ecke mit anderen Zuegen: Endquerschnitt fehlt einfach (kein Auslaufen)
                else:
                    F[e] = 0.0                          # freies Zugende (Kante verlaeuft sich): Radius laeuft auf 0 aus
        secs = [None] * n
        for _it in range(4):
            D = np.abs(d['s'][:, None] - d['s'][None, :])
            if d['closed'] and d['total'] > 0:
                D = np.minimum(D, d['total'] - D)
            cand = F[None, :] + SLOPE * D
            cand[:, skip] = np.inf
            R = np.minimum(F, cand.min(1)) if n else F
            again = False
            for i in range(n):
                if skip[i] or R[i] < R_MIN * r:
                    secs[i] = None
                    continue
                if d['sec'][i] is not None and abs(R[i] - d['F'][i]) < 1e-9:
                    secs[i] = d['sec'][i]
                    continue
                m, T, k, sw = d['places'][i]
                sc_, _phi = _one_section(M, m, T, k, sw, (float(R[i]),), r, d['conv'], d['reach'], steps)
                if sc_ is None:
                    F[i] = 0.6 * R[i] if R[i] > 2 * R_MIN * r else 0.0
                    again = True
                    secs[i] = None
                else:
                    secs[i] = sc_
            if not again:
                break
        if DEBUG is not None:
            DEBUG.append(dict(ci=ci, conv=d['conv'], closed=d['closed'], P=[pl[0] for pl in d['places']], F0=list(d['F']),
                              R=[None if x is None else 1 for x in secs], Rv=R.tolist(), skip=skip.tolist(), s=d['s'].tolist(),
                              ends=(d['pts'][0] in corner_v, d['pts'][-1] in corner_v)))
        out.append((secs, d['places'], d['conv']))
        redo += [(ci, i, sc_) for i, sc_ in enumerate(secs) if sc_ is not None and sc_ is not d['sec'][i]]
    for ci, i in far_mask(redo, 1.02 * r + 0.01):
        out[ci][0][i] = None
    return out


def _taper_ends(M, pts, ks, sec, r, steps, mixed, free=frozenset()):
    """Gemischte Ecken (ein konvexer Zug endet an konkaven Kanten oder umgekehrt, z. B. Rippenfuss): getrennt berechnete
    Abtrag- und Fuellwerkzeuge passen dort nicht zusammen (Splitter). Der Radius laeuft deshalb zum Zugende hin stetig auf 0
    aus - es bleibt ein kurzes scharfes Stueck statt Splittern. sec = (secs, places, konvex) -> dasselbe, neu."""
    secs, places, conv = sec
    if pts[0] == pts[-1] or not places:
        return sec
    V = M.V
    ends = [e for e in (0, -1) if pts[e] in mixed]
    if pts[0] in free and pts[-1] in free and float(np.linalg.norm(V[pts[0]] - V[pts[-1]])) < r:
        pass            # fast geschlossener Zug (nur eine Mikrokante fehlt): kein Auslaufen, die Enden treffen sich
    else:
        ends += [e for e in (0, -1) if pts[e] in free and e not in ends]
    ends.sort(reverse=True)
    if not ends:
        return sec
    seg = np.linalg.norm(np.diff(V[pts], axis=0), axis=1)
    total = float(seg.sum())
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    zone = min(TAPER * r, total / (2.0 if len(ends) == 2 else 1.0) * 0.999)
    if zone < 0.3 * r:
        return ([None] * len(secs), places, conv)                # zu kurz zum Auslaufen: scharf lassen
    tmax = max(float(M.turn[k]) for k in ks)
    reach = r * (math.tan(math.radians(min(tmax, 170.0)) / 2.0) + 2.0) + 0.5

    def place_at(sa):
        i = int(min(max(np.searchsorted(cum, sa, side='right') - 1, 0), len(ks) - 1))
        a, b = V[pts[i]], V[pts[i + 1]]
        T = (b - a) / max(float(seg[i]), 1e-12)
        return (a + (sa - cum[i]) * T, T, ks[i], int(M.ea[ks[i]][0]) != int(pts[i]))
    # Bogenlaenge der vorhandenen Stellen
    spl = []
    for (m, _T, k, _sw) in places:
        i = ks.index(k) if ks.count(k) == 1 else min(range(len(ks)), key=lambda q: abs(float(np.linalg.norm(m - V[pts[q]]))) if ks[q] == k else 1e18)
        spl.append(float(cum[i] + np.linalg.norm(m - V[pts[i]])))
    items = [(sa, pl, sc_) for sa, pl, sc_ in zip(spl, places, secs)]
    for e in ends:
        inz = (lambda sa: sa < zone) if e == 0 else (lambda sa: sa > total - zone)
        items = [it for it in items if not inz(it[0])]
        for f in (TAPER_START, 0.2, 0.4, 0.7, 1.0):
            if f == 1.0 and e == -1 and len(ends) == 2 and total - 2.0 * zone < 0.3 * r:
                continue                                # beide Zonen stossen in der Zugmitte zusammen: nur EIN Querschnitt dort
            sa = f * zone if e == 0 else total - f * zone
            pl = place_at(sa)
            rr = r * f * zone / (TAPER * r) if zone < TAPER * r else r * f
            sc_, _phi = _one_section(M, pl[0], pl[1], pl[2], pl[3], (rr,), r, conv, reach, steps)
            items.append((sa, pl, sc_))
    items.sort(key=lambda it: it[0])
    return ([it[2] for it in items], [it[1] for it in items], conv)


def _plausible(secs, places, r, M=None):
    """Umlaufsinn passend zur Zugrichtung, Flaeche kein Ausreisser (Endquerschnitte direkt an Ecken greifen sonst eine falsche
    Kurve -> lange Spitzen)."""
    def vec_area(S):
        D = S - S.mean(0)
        return 0.5 * np.cross(D, np.roll(D, -1, axis=0)).sum(0)
    info = [(vec_area(sc_), T) if sc_ is not None else None for sc_, (_m, T, _k, _sw) in zip(secs, places)]
    signs = [float(np.sign(a @ T)) for x in info if x is not None for a, T in [x]]
    if signs:
        maj = 1.0 if sum(signs) >= 0 else -1.0
        areas = [abs(float(a @ T)) for x in info if x is not None for a, T in [x]]
        med = float(np.median(areas))
        lim = max(4.0 * med, 2.0 * r * r)
        for i, x in enumerate(info):
            if x is None:
                continue
            a, T = x
            lim_i = lim
            if M is not None:
                # spitze Kanten (Messerkante 155 Grad) tragen zu Recht viel mehr ab als der Median des Zuges:
                # erwartete Abtragsflaeche r^2 (tan(phi/2) - phi/2), dazu der Ueberstand des Werkzeugs
                ph = math.radians(min(float(M.turn[places[i][2]]), 170.0))
                lim_i = max(lim, 3.0 * r * r * (math.tan(ph / 2.0) - ph / 2.0) + 2.0 * r * r)
            if abs(float(a @ T)) > lim_i:
                secs[i] = None
            elif np.sign(a @ T) != maj:
                # Seiten A/B vertauscht erkannt (kurze Schnittlinie auf einer Seite): Querschnitt umdrehen statt verwerfen -
                # sonst bleiben auf geraden Kanten Luecken (Eisschaber-Plattenrand x 34 und 59-69)
                secs[i] = np.concatenate([secs[i][:-3][::-1], secs[i][-3:][::-1]]) if FLIP else None
    return secs


def _loft(secs, closed):
    """Querschnitte (gleiche Punktzahl) -> geschlossener Koerper (manifold) oder None."""
    mf = csg._mf
    m = len(secs[0])
    S = np.asarray(secs)
    n = len(S)
    V = S.reshape(-1, 3)
    tris = []
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        i2 = (i + 1) % n
        for j in range(m):
            j2 = (j + 1) % m
            a, b, c, d = i * m + j, i * m + j2, i2 * m + j2, i2 * m + j
            tris.append((a, b, c))
            tris.append((a, c, d))
    if not closed:
        V = np.concatenate([V, S[0].mean(0)[None], S[-1].mean(0)[None]])
        c0, c1 = len(V) - 2, len(V) - 1
        for j in range(m):
            j2 = (j + 1) % m
            tris.append((c0, j2, j))
            tris.append((c1, (n - 1) * m + j, (n - 1) * m + j2))
    T = np.asarray(tris, dtype=np.int64)
    P = V[T]
    vol = np.einsum('ij,ij->i', P[:, 0], np.cross(P[:, 1], P[:, 2])).sum() / 6.0
    if vol < 0:
        T = T[:, ::-1]
    vp = np.asarray(V, dtype=np.float32)
    me = mf.Mesh(vert_properties=vp, tri_verts=T.astype(np.uint32))
    try:
        k = mf.Manifold(me)
    except Exception:   # noqa
        return None
    if k.status() != mf.Error.NoError or k.is_empty():
        return None
    return k


def _fan_hulls(S1, S2):
    """Stueck zwischen zwei Querschnitten aus konvexen Huellen (Faecher vom aeusseren Eckpunkt zu je zwei Randpunkten) - fuer
    enge Biegungen, in denen ein Loft sich selbst durchdringt."""
    mf = csg._mf
    m = len(S1)
    c = m - 2                                           # aeusserer Eckpunkt (zweiter Aussenpunkt)
    hs = []
    for j in range(m):
        j2 = (j + 1) % m
        if c in (j, j2):
            continue
        P = np.asarray([S1[c], S1[j], S1[j2], S2[c], S2[j], S2[j2]])
        try:
            h = mf.Manifold.hull_points(P)
            if not h.is_empty() and h.volume() > 1e-12:
                hs.append(h)
        except Exception:   # noqa
            pass
    return mf.Manifold.batch_boolean(hs, mf.OpType.Add) if hs else None


def _chain_tools(M, pts, ks, r, convex, steps, win=10 ** 9, secs=None, places=None):
    """Schneid-/Fuellkoerper eines Zuges -> [(Koerper, Huelle lo, hi)]. Loft zwischen aufeinanderfolgenden Querschnitten; wo
    der naechste Querschnitt nicht ganz vor dem vorigen liegt (enge Biegung, Radius ~ r), konvexe Faecher statt Loft."""
    if secs is None:
        secs, _phi, places = _sections(M, pts, ks, r, convex, steps)
        secs = _plausible(secs, places, r)
    closed = pts[0] == pts[-1]
    n = len(secs)

    def ok_pair(i, j):
        Si, Sj = secs[i], secs[j]
        mi, Ti = places[i][0], places[i][1]
        mj, Tj = places[j][0], places[j][1]
        return bool(np.all((Sj - mi) @ Ti > -1e-6) and np.all((Si - mj) @ Tj < 1e-6))
    out = []
    run = []
    pairs = list(range(n - 1)) + ([n - 1] if closed and n > 2 else [])
    loft_runs, fans = [], []
    cur = []
    for i in pairs:
        j = (i + 1) % n
        if secs[i] is None or secs[j] is None:
            if len(cur) >= 2:
                loft_runs.append(cur)
            cur = []
            continue
        good = ok_pair(i, j)
        if not good and TIGHT_SHRINK:
            # enge Biegung (Biegeradius ~ r): beide Querschnitte mit kleinerem Radius neu
            tmax = max(float(M.turn[kk]) for kk in ks)
            reach = r * (math.tan(math.radians(min(tmax, 170.0)) / 2.0) + 2.0) + 0.5
            for f_ in (0.5, 0.25):
                si, _p = _one_section(M, *places[i][:2], places[i][2], places[i][3], (f_ * r,), r, convex, reach, steps)
                sj, _p = _one_section(M, *places[j][:2], places[j][2], places[j][3], (f_ * r,), r, convex, reach, steps)
                if si is None or sj is None:
                    continue
                old_i, old_j = secs[i], secs[j]
                secs[i], secs[j] = si, sj
                if ok_pair(i, j):
                    good = True
                    break
                secs[i], secs[j] = old_i, old_j
        if good:
            if not cur:
                cur = [i]
            cur.append(j)
        else:
            if len(cur) >= 2:
                loft_runs.append(cur)
            cur = []
            fans.append((i, j))
    if len(cur) >= 2:
        loft_runs.append(cur)
    convex_corner = getattr(M, '_cvx_corner', set())
    for idx in loft_runs:
        whole = closed and len(idx) == n + 1 and idx[0] == idx[-1]
        sl = [secs[i] for i in (idx[:-1] if whole else idx)]
        if convex and EXTEND and not whole and max(float(M.turn[kk]) for kk in ks) <= EXTEND_MAX_TURN:
            # an konvexen Ecken (alle scharfen Kanten dort konvex) den Endquerschnitt ueber die Ecke hinaus verschieben: die
            # Werkzeuge der Kanten ueberlappen dann und schliessen die Ecke (sonst bleiben Spitzen/Luecken)
            e_ = EXTEND * r
            if pts[0] in convex_corner and np.linalg.norm(places[idx[0]][0] - M.V[pts[0]]) < 3.0 * r + 0.5:
                T0_ = places[idx[0]][1]
                d0 = float(np.dot(places[idx[0]][0] - M.V[pts[0]], T0_)) + e_
                sl = [sl[0] - d0 * T0_] + sl
            if pts[-1] in convex_corner and np.linalg.norm(places[idx[-1]][0] - M.V[pts[-1]]) < 3.0 * r + 0.5:
                T1_ = places[idx[-1]][1]
                d1 = float(np.dot(M.V[pts[-1]] - places[idx[-1]][0], T1_)) + e_
                sl = sl + [sl[-1] + d1 * T1_]
        k = _loft(sl, whole)
        if k is not None:
            P = np.concatenate(sl)
            out.append((k, P.min(0), P.max(0)))
    for i, j in (fans if TIGHT_FANS else []):
        k = _fan_hulls(secs[i], secs[j])
        if k is not None:
            P = np.concatenate([secs[i], secs[j]])
            out.append((k, P.min(0), P.max(0)))
    return out


def _corner_tools(M, r, steps, min_deg):
    """Kugelecken: an Punkten mit >= 3 scharfen, konvexen Kanten die exakte Rollkugel-Oeffnung des oertlichen Eck-Keils (Schnitt
    der Sektor-Ebenen) - abgetragen wird nur, was in einer Kugel um die Ecke ausserhalb dieser Oeffnung liegt."""
    from .groupfillet import _inset_vertices
    mf = csg._mf
    sharp = np.nonzero(M.turn >= min_deg)[0]
    inc = {}
    for k in sharp.tolist():
        for v in M.ea[k].tolist():
            inc.setdefault(v, []).append(k)
    tools = []
    for v, ks in inc.items():
        if len(ks) < 3 or not all(bool(M.convex[k]) for k in ks):
            continue
        # Sektoren: Flaechen um v, getrennt an scharfen Kanten
        fs = M.vf[v]
        sk = set(ks)
        par = {f: f for f in fs}

        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        for f in fs:
            for g, k in M.fnb[f]:
                if g in par and k not in sk:
                    par[find(f)] = find(g)
        groups = {}
        for f in fs:
            groups.setdefault(find(f), []).append(f)
        if len(groups) < 3:
            continue
        pv = M.V[v]
        planes = []
        for g in groups.values():
            n = sum(M.N[f] * M.area2[f] for f in g)
            n = n / max(np.linalg.norm(n), 1e-12)
            planes.append((n, float(n @ pv)))
        # Eckmittelpunkt (Kugel beruehrt alle Sektoren) und Reichweite
        Nn = np.asarray([p[0] for p in planes])
        try:
            c, *_ = np.linalg.lstsq(Nn, np.asarray([d - r for _n, d in planes]), rcond=None)
        except Exception:   # noqa
            continue
        rho = float(np.linalg.norm(c - pv)) + r
        if not np.isfinite(rho) or rho > 12.0 * r + 2.0:
            continue
        R = rho + 2.0 * r
        box = [(np.array(e, float), float(np.dot(e, pv)) + R) for e in
               ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
        pl = planes + box
        try:
            qv = _inset_vertices(pl, r)
        except Exception:   # noqa
            qv = None
        if qv is None or not len(qv):
            continue
        # Kugelpunkte: Sektor-Normalen, Boegen zwischen allen Paaren, Eckflicken (Faecher um die mittlere Normale)
        pts = [p[0] for p in planes] + [b[0] for b in box]
        k_ = max(2, int(steps))
        m = Nn.sum(0)
        m /= max(np.linalg.norm(m), 1e-12)
        for i in range(len(planes)):
            for j in range(i + 1, len(planes)):
                a_, b_ = Nn[i], Nn[j]
                ph = math.acos(max(-1.0, min(1.0, float(a_ @ b_))))
                if ph < 1e-6:
                    continue
                for t in range(1, k_):
                    u = t / k_
                    pts.append((math.sin((1 - u) * ph) * a_ + math.sin(u * ph) * b_) / math.sin(ph))
                for uu in range(1, k_):
                    for vv in range(1, k_ - uu):
                        q = uu * m + vv * a_ + (k_ - uu - vv) * b_
                        pts.append(q / np.linalg.norm(q))
        bn = np.asarray(pts) * (1.0 + 2e-4)
        O = mf.Manifold.hull_points((qv[:, None, :] + r * bn[None, :, :]).reshape(-1, 3))
        W = mf.Manifold.sphere(rho, max(24, 4 * k_)).translate(pv.tolist())
        for n, d in planes:
            # etwas ueber die Flaechen hinaus (sonst bleibt an der Eckspitze eine haarfeine Nadel stehen)
            W = W.trim_by_plane((-n).tolist(), float(-d - 0.02 - 0.01 * r))
        if W.is_empty():
            continue
        tl = W - O
        if not tl.is_empty():
            tools.append(tl)
    return tools


def true_edge_segments(T, Nc, min_deg=22.0):
    """Echte Kanten eines parametrisch importierten Netzes: Netzkanten, an denen sich die Normalen der erkannten Flaechen
    (Nc je Dreiecksecke, siehe reconstruct.corner_normals) an BEIDEN Enden um >= min_deg unterscheiden -> (A (n,3), B (n,3))."""
    M = Mesh(np.asarray(T, dtype=np.float64))
    Nc = np.asarray(Nc, dtype=np.float64).reshape(-1, 3, 3)
    if len(Nc) != len(M.F):
        return None
    Nc = Nc / np.maximum(np.linalg.norm(Nc, axis=2, keepdims=True), 1e-30)
    Fa, Fb = M.F[M.fa], M.F[M.fb]
    ang = []
    for col in (0, 1):
        v = M.ea[:, col]
        ja = (Fa == v[:, None]).argmax(1)
        jb = (Fb == v[:, None]).argmax(1)
        ang.append(np.degrees(np.arccos(np.einsum('ij,ij->i', Nc[M.fa, ja], Nc[M.fb, jb]).clip(-1, 1))))
    ok = np.minimum(ang[0], ang[1]) >= min_deg
    A, B = M.V[M.ea[ok, 0]], M.V[M.ea[ok, 1]]
    L = np.linalg.norm(B - A, axis=1)
    return A[L > 1e-6], B[L > 1e-6]


def _on_true_edges(P0, P1, A, B, tol):
    """Liegt die Strecke P0-P1 (je n) auf einer der echten Kanten A-B (Mitte und beide Viertelpunkte naeher als tol)?"""
    from . import rustcore
    if rustcore.R is not None and len(P0):
        f64 = lambda X: np.ascontiguousarray(np.asarray(X, dtype=np.float64).reshape(-1, 3))
        return np.asarray(rustcore.R.on_true_edges(f64(P0), f64(P1), f64(A), f64(B), float(tol)), dtype=bool)
    return _on_true_edges_py(P0, P1, A, B, tol)


def _on_true_edges_py(P0, P1, A, B, tol):
    D = B - A
    L2 = np.maximum((D * D).sum(1), 1e-30)
    ok = np.ones(len(P0), dtype=bool)
    for t in (0.25, 0.5, 0.75):
        X = P0 + t * (P1 - P0)
        best = np.full(len(X), np.inf)
        for i0 in range(0, len(X), 512):
            W = X[i0:i0 + 512, None, :] - A[None]
            u = np.clip((W * D[None]).sum(2) / L2[None], 0.0, 1.0)
            best[i0:i0 + 512] = np.linalg.norm(W - u[..., None] * D[None], axis=2).min(1)
        ok &= best < tol
    return ok


def _make_tools(T, r, steps, min_deg, true_edges, Tref, want, boxes, off, reg, region=None, corners_only=False):
    """Werkzeuge aller Zuege des Netzes T -> [(Koerper, lo, hi, konvex, Zugnummer, r)]. want: None = alle, True = nur konvexe,
    False = nur konkave Kanten. true_edges: nur Kanten auf echten Kanten der erkannten Flaechen (oder in den 'boxes' = von
    Fuellwerkzeugen neu geformte Bereiche). Tref: Originalnetz fuer die Formtreue."""
    from . import meshcheck
    M = Mesh(np.asarray(T, dtype=np.float64))
    M.min_deg = min_deg
    cand = np.nonzero(M.turn >= min_deg)[0]
    keep = np.ones(len(cand), dtype=bool)
    if true_edges is not None and len(true_edges[0]) and len(cand):
        # parametrischer Import: nur Kanten, die auf einer ECHTEN Kante der erkannten Flaechen liegen (siehe true_edge_segments) -
        # Facettenknicke vorhandener Rundungen und tangentiale Uebergaenge werden nicht gerundet
        P0, P1 = M.V[M.ea[cand, 0]], M.V[M.ea[cand, 1]]
        keep = _on_true_edges(P0, P1, true_edges[0], true_edges[1], TRUE_TOL)
        if boxes:
            # neu entstandene Kanten (Grat zwischen zwei Fuellungen): liegen nicht auf dem Originalnetz, aber im Bereich
            # eines Fuellwerkzeugs
            mid = 0.5 * (P0 + P1)
            inb = np.zeros(len(mid), dtype=bool)
            for lo, hi in boxes:
                inb |= np.all((mid >= lo) & (mid <= hi), axis=1)
            idx = np.nonzero(inb & ~keep)[0]
            if len(idx):
                off_ = np.zeros(len(idx), dtype=bool)
                off_[meshcheck.far_points(Tref, mid[idx], NEW_EDGE_OFF)] = True
                keep[idx[off_]] = True
        LAST['pseudo'] = LAST.get('pseudo', 0) + int((~keep).sum())
    if want is not None and len(cand):
        keep &= (M.convex[cand] == want)
    if region is not None and len(cand):
        # nur die Kanten im Wuerfel um die Ecke (Mitte c, halbe Kantenlaenge L) - nicht die Schnittkanten auf seinem Rand
        c_, L_ = region
        d0 = np.abs(M.V[M.ea[cand, 0]] - c_).max(1)
        d1 = np.abs(M.V[M.ea[cand, 1]] - c_).max(1)
        keep &= ~((d0 > L_ - 1e-4) & (d1 > L_ - 1e-4))
    M.turn = M.turn.copy()
    M.turn[cand[~keep]] = 0.0
    if NEAR > 0:
        # Mikrostufen (Hoehe < NEAR x r): eine konvexe und eine konkave Kante laufen dicht nebeneinander - dazwischen passt keine
        # Rollkugel, getrennt berechnete Abtrag-/Fuellwerkzeuge ergaeben Splitter und abstehende Spaene. Beide bleiben scharf.
        sh = np.nonzero(M.turn >= min_deg)[0]
        if len(sh):
            A_, B_ = M.V[M.ea[sh, 0]], M.V[M.ea[sh, 1]]
            D_ = B_ - A_
            L_ = np.maximum(np.linalg.norm(D_, axis=1), 1e-12)
            U_ = D_ / L_[:, None]
            cv = M.convex[sh]
            hit = np.zeros(len(sh), dtype=bool)
            for typ in (True, False):
                me, ot = np.nonzero(cv == typ)[0], np.nonzero(cv != typ)[0]
                if not len(me) or not len(ot):
                    continue
                for i0 in range(0, len(me), 256):
                    ii = me[i0:i0 + 256]
                    mid = 0.5 * (A_[ii] + B_[ii])
                    W = mid[:, None, :] - A_[ot][None]
                    t = np.clip((W * U_[ot][None]).sum(2), 0.0, L_[ot][None])
                    dist = np.linalg.norm(W - t[..., None] * U_[ot][None], axis=2)
                    par = np.abs(U_[ii] @ U_[ot].T) > 0.8
                    hit[ii] = ((dist < NEAR * r) & par).any(1)
            if hit.any():
                M.turn[sh[hit]] = 0.0
                LAST['near'] = LAST.get('near', 0) + int(hit.sum())
    sharp = np.nonzero(M.turn >= min_deg)[0].tolist()
    chains = _chains(M, sharp)
    if MIN_CHAIN > 0:
        # Kurzstuecke (Splitter, Mikrostufen) sind keine Kanten: entfernen und neu verketten - sonst zerteilen sie die echten Zuege
        for _it in range(3):
            deg = {}
            for k in sharp:
                for v in M.ea[k].tolist():
                    deg[v] = deg.get(v, 0) + 1
            short = []
            for pts, ks in chains:
                if pts[0] == pts[-1]:
                    continue
                Lc = float(np.linalg.norm(np.diff(M.V[pts], axis=0), axis=1).sum())
                free = int(deg.get(pts[0], 0) == 1) + int(deg.get(pts[-1], 0) == 1)
                # Bruchstuecke mit freien Enden (Rest einer Mikrostufe): nach dem Auslaufen (TAPER) bliebe nichts Sinnvolles
                if Lc < MIN_CHAIN * r or Lc < FREE_MIN * r * free:
                    short.append(ks)
                    continue
                # freies Ende, an dem der Knick ausklingt: dort abschneiden (Querschnitte an fast flachen Stellen sind unsicher)
                for e_, rng in ((0, range(len(ks))), (-1, range(len(ks) - 1, -1, -1))):
                    if deg.get(pts[e_], 0) != 1:
                        continue
                    cut_ = []
                    lim_ = max(TRIM_DEG, TRIM_REL * float(np.median(M.turn[ks])))
                    for q in rng:
                        if float(M.turn[ks[q]]) >= lim_ or len(cut_) >= len(ks) - 1:
                            break
                        cut_.append(ks[q])
                    if cut_:
                        short.append(cut_)
            # fast geschlossener Zug, dem nur eine (als Scheinkante entfernte) Mikrokante fehlt: wieder schliessen
            closed_ = False
            for pts, ks in chains:
                if pts[0] != pts[-1] and deg.get(pts[0], 0) == 1 and deg.get(pts[-1], 0) == 1 and len(ks) > 3:
                    k_ = M.edge_of.get((int(pts[-1]), int(pts[0])))
                    if k_ is not None and M.turn[k_] < min_deg and M.convex[k_] == M.convex[ks[0]]:
                        M.turn[k_] = max(float(min_deg), float(M.turn[ks[0]]))
                        closed_ = True
            if not short and not closed_:
                break
            for ks in short:
                M.turn[ks] = 0.0
            sharp = np.nonzero(M.turn >= min_deg)[0].tolist()
            chains = _chains(M, sharp)
    # konvexe Ecken: Punkte mit >= 2 scharfen Kanten, alle konvex
    inc = {}
    for k in sharp:
        for v in M.ea[k].tolist():
            inc.setdefault(v, []).append(k)
    M._cvx_corner = {v for v, ks_ in inc.items() if len(ks_) >= 2 and all(bool(M.convex[k]) for k in ks_)}
    allsec = []
    if VAR_RADIUS:
        corner_v = {v for v, ks_ in inc.items() if len(ks_) >= 2}
        allsec = _sections_var(M, chains, r, steps, Tref, corner_v)
    else:
        for ci, (pts, ks) in enumerate(chains):
            conv = bool(M.convex[ks[0]])
            secs, _phi, places = _sections(M, pts, ks, r, conv, steps)
            allsec.append((secs, places, conv))
    if TAPER > 0 and not VAR_RADIUS:
        mixed = {v for v, ks_ in inc.items() if len({bool(M.convex[k]) for k in ks_}) > 1}
        free = {v for v, ks_ in inc.items() if len(ks_) == 1} if TAPER_FREE else set()   # freie Zugenden (Kante verlaeuft sich)
        allsec = [_taper_ends(M, pts, ks, sec_, r, steps, mixed, free) for (pts, ks), sec_ in zip(chains, allsec)]
    # Formtreue je Querschnitt (einmal fuer alle): kein Punkt der neuen Kurve weiter als r vom Original
    cur = [(ci, i, sc_[:-3]) for ci, (secs, _p, _c) in enumerate(allsec) for i, sc_ in enumerate(secs) if sc_ is not None]
    if cur:
        Xc = np.concatenate([c for _a, _b, c in cur])
        own = np.concatenate([[n] * len(c) for n, (_a, _b, c) in enumerate(cur)])
        far = meshcheck.far_points(Tref, Xc, 1.02 * r + 0.01)
        for n in set(own[far].tolist()):
            ci, i, _c = cur[n]
            allsec[ci][0][i] = None
    tools = []
    for ci, (pts, ks) in enumerate(chains):
        secs, places, conv = allsec[ci]
        secs = _plausible(secs, places, r, M)
        reg[ci + off] = (M, pts, ks)
        if corners_only:
            continue
        for k, lo, hi in _chain_tools(M, pts, ks, r, conv, steps, secs=secs, places=places):
            tools.append((k, lo, hi, conv, ci + off, r))
    if CORNERS and want is not False:
        # Kugelecken: wo sich >= 3 konvexe Kanten treffen, ergibt der Schnitt der Kantenrundungen sonst eine Spitze
        try:
            ct = _corner_tools(M, r, steps, min_deg)
        except Exception:   # noqa
            ct = []
        for j, k in enumerate(ct):
            try:
                P = np.asarray(k.to_mesh().vert_properties)[:, :3]
            except Exception:   # noqa
                continue
            ci = off + len(chains) + j
            reg[ci] = (M, [], [])
            tools.append((k, P.min(0), P.max(0), True, ci, r))
    return tools


def round_corner_ball(T, P, r, steps=8, normals=None):
    """EINE konvexe Ecke runden, die Form bleibt sonst unveraendert (Selektives Glaetten, Ecken-Modus): eine Kugel mit Radius r,
    die alle Flaechen der Ecke beruehrt (Rollkugel in der Ecke), ersetzt die Eckspitze. Der Uebergang ist die konvexe Huelle
    aus Kugel und dem unveraenderten Koerper ab der Entfernung D von der Ecke - tangential an Flaechen und Kugel, die Kanten
    bleiben ab D scharf. Abgetragen wird nur innerhalb von D (~1,6 x Abstand der Beruehrpunkte); nichts wird hinzugefuegt.
    normals: Flaechennormalen der Ecke P der SCHARFEN Form - dann darf das Netz T an der Ecke schon gerundete Kanten haben
    (die Ecke selbst ist dann kein Netzpunkt mehr): die Huelle schliesst an gerundete Kanten als Zylinder an, an scharfe laeuft
    sie aus. So entsteht dieselbe Kugelecke wie am rundum gerundeten Koerper.
    -> Manifold oder None (keine konvexe Ecke / Radius passt nicht)."""
    if not csg.HAVE_MANIFOLD:
        return None
    mf = csg._mf
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    A = csg.manifold_from_arrays(T, np.zeros(len(T), int))
    if A is None:
        return None
    P = np.asarray(P, dtype=np.float64)
    if normals is not None:
        pv = P
        ns = [np.asarray(n_, dtype=np.float64) / max(1e-12, float(np.linalg.norm(n_))) for n_ in normals]
    else:
        M0 = Mesh(T)
        v = int(np.argmin(np.linalg.norm(M0.V - P, axis=1)))
        if np.linalg.norm(M0.V[v] - P) > 0.5 * r + 0.05:
            return None
        pv = M0.V[v]
        ns = []
        for f in M0.vf[v]:
            if M0.area2[f] > 1e-12 and not any(float(n_ @ M0.N[f]) > 0.9995 for n_ in ns):
                ns.append(M0.N[f])
    if len(ns) < 3:
        return None
    Nn = np.asarray(ns)
    c, *_ = np.linalg.lstsq(Nn, Nn @ pv - r, rcond=None)                 # Kugelmitte: Abstand r von allen Flaechen
    if np.any(Nn @ c - Nn @ pv > -0.5 * r):
        return None                                                     # Kugel liegt nicht in der Ecke (keine konvexe Ecke)
    touch = c[None] + r * Nn                                            # Beruehrpunkte auf den Flaechen
    dt = float(np.linalg.norm(touch - pv, axis=1).max())
    D = CORNER_REACH * dt
    seg = max(32, 8 * int(steps))
    ball = mf.Manifold.sphere(D, 96).translate(pv.tolist())
    big = mf.Manifold.sphere(max(D * 1.25, 1.02 * (float(np.linalg.norm(c - pv)) + r)), 96).translate(pv.tolist())
    K = A ^ big                                                          # Ausschnitt um die Ecke (die ganze Kugel liegt darin)
    far = K - ball                                                       # unveraenderter Teil ab D
    if K.is_empty() or far.is_empty():
        return None
    try:
        if len(K.decompose()) != 1:
            return None                                                 # andere Teile des Koerpers ragen in den Ausschnitt
    except Exception:   # noqa
        return None
    Vf = np.asarray(far.to_mesh().vert_properties)[:, :3]
    Sp = np.asarray(mf.Manifold.sphere(r, seg).translate(c.tolist()).to_mesh().vert_properties)[:, :3]
    H = mf.Manifold.hull_points(np.concatenate([Vf, Sp]))
    vk = K.volume()
    if (H - K).volume() > 0.004 * vk + 1e-6:
        return None                                                     # Ausschnitt nicht konvex (Innenkante, Delle): hier nicht
    # Werkzeug = Kugelbereich ausserhalb der (hauchduenn aufgeblaehten) Huelle - NICHT mit dem Koerper geschnitten: deckungs-
    # gleiche Flaechen liessen sonst an schiefen Ecken eine Nadel an der Spitze stehen
    Hp = np.concatenate([Vf, Sp])
    H2 = mf.Manifold.hull_points(c[None] + (Hp - c[None]) * (1.0 + 2e-4))
    tool = ball - H2
    if tool.is_empty():
        return None
    res = A - tool
    try:
        # haarfeine Splitter am Rand des Werkzeugs (es liegt 0,0005 mm ueber den Flaechen) zusammenfallen lassen
        r2 = res.simplify(0.003)
        # ... aber nur, wenn das den Koerper sonst nicht veraendert (feine Dellen eines verformten Netzes bleiben unberuehrt)
        if (r2.status() == mf.Error.NoError and not r2.is_empty() and r2.genus() == res.genus()
                and (r2 - res).volume() < 2e-3 and (res - r2).volume() < 2e-3):
            res = r2
    except Exception:   # noqa
        pass
    try:
        parts = res.decompose()
        n0 = max(1, len(A.decompose()))
        if len(parts) > n0:
            res = mf.Manifold.compose(sorted(parts, key=lambda p_: -abs(p_.volume()))[:n0])
    except Exception:   # noqa
        pass
    if res.is_empty() or res.genus() != A.genus():
        return None
    LAST.update(chains=0, balls=1, genus=(A.genus(), res.genus()), corner_cut=float(A.volume() - res.volume()), corner_reach=D)
    return res


def chamfer_corner(T, P, d, dirs):
    """EINE Ecke fasen (Selektives Glaetten, Ecken-Modus mit Fase): ein ebener Schnitt durch die Punkte, die auf den Kanten
    der Ecke im Abstand d von ihr liegen. Aussenecke (alle Kanten aussen): die Spitze wird abgeschnitten. Innenecke (alle
    Kanten innen): die Ecke wird bis zu dieser Ebene aufgefuellt. Gemischte Ecken (Kanten teils innen, teils aussen): None.
    dirs = [((ux, uy, uz), aussen?), ...]: Richtungen der Kanten von der Ecke weg, von der SCHARFEN Form - das Netz T darf
    an der Ecke schon gerundete oder gefaste Kanten haben. -> Manifold oder None."""
    if not csg.HAVE_MANIFOLD or len(dirs) < 3:
        return None
    mf = csg._mf
    kinds = {bool(c) for _u, c in dirs}
    if len(kinds) != 1:
        return None
    convex = kinds.pop()
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    A = csg.manifold_from_arrays(T, np.zeros(len(T), int))
    if A is None:
        return None
    P = np.asarray(P, dtype=np.float64)
    U = np.asarray([u for u, _c in dirs], dtype=np.float64)
    U = U / np.maximum(np.linalg.norm(U, axis=1), 1e-12)[:, None]
    Q = P[None] + float(d) * U
    c = Q.mean(0)
    n = np.linalg.svd(Q - c[None])[2][-1]                   # Ebene durch die Punkte (bei drei Kanten genau)
    if float(np.dot(P - c, n)) < 0:
        n = -n
    if float(np.dot(P - c, n)) < 1e-6 * max(1.0, float(d)):
        return None                                         # Kanten liegen in einer Ebene: keine Ecke
    Qp = Q - np.outer((Q - c[None]) @ n, n)
    # Werkzeug: Pyramide mit der Grundflaeche in der Schnittebene, rundum groesser als die Eckspitze (keine deckungsgleichen
    # Flaechen mit dem Koerper) - aussen wird sie abgezogen, innen dazugefuegt
    tool = mf.Manifold.hull_points(np.concatenate([c[None] + 1.6 * (Qp - c[None]), (c + 1.6 * (P - c))[None]]))
    tip = mf.Manifold.hull_points(np.concatenate([Qp, P[None]])).volume()
    v0 = A.volume()
    res = (A - tool) if convex else (A + tool)
    dv = (v0 - res.volume()) if convex else (res.volume() - v0)
    if res.is_empty() or dv < 1e-9 or dv > 1.02 * tip + 1e-6:
        return None                                         # nichts zu tun oder das Werkzeug trifft andere Teile des Koerpers
    try:
        if res.genus() != A.genus() or len(res.decompose()) != len(A.decompose()):
            return None
    except Exception:   # noqa
        return None
    LAST.update(chains=0, balls=0, genus=(A.genus(), res.genus()), corner_cut=float(dv), corner_reach=float(d))
    return res


def round_corner(T, P, r, steps=8, min_deg=22.0, ball_only=False, base=None):
    """EINE Ecke runden (Selektives Glaetten, Ecken-Modus): Kugelecke mit Radius r am Punkt P, die Kanten der Ecke laufen ueber
    TAPER x r stetig von r auf scharf aus - ueberall tangential, keine Stufe. Gerechnet wird nur im Wuerfel um die Ecke.
    ball_only: nur die Kugelecke (T = scharfe Quelle, base = schon an den Kanten gerundetes Netz, von dem abgetragen wird).
    -> Manifold oder None."""
    if not csg.HAVE_MANIFOLD:
        return None
    mf = csg._mf
    T = np.asarray(T, dtype=np.float64).reshape(-1, 3, 3)
    A = csg.manifold_from_arrays(T, np.zeros(len(T), int))
    if A is None:
        return None
    B = A
    if base is not None:
        B = csg.manifold_from_arrays(np.asarray(base, dtype=np.float64).reshape(-1, 3, 3), np.zeros(len(base), int))
        if B is None:
            return None
    P = np.asarray(P, dtype=np.float64)
    # Kanten: voller Radius im Bereich der Kugelecke (Reichweite rho: 2,7 r bei rechtwinkligen, mehr bei spitzen Ecken),
    # danach Auslaufen ueber TAPER x r
    rho = 2.8 * r
    try:
        M0 = Mesh(T)
        v = int(np.argmin(np.linalg.norm(M0.V - P, axis=1)))
        if np.linalg.norm(M0.V[v] - P) < 0.5 * r + 0.05:
            ns = []
            for f in M0.vf[v]:
                if M0.area2[f] > 1e-12 and not any(float(n_ @ M0.N[f]) > 0.9995 for n_ in ns):
                    ns.append(M0.N[f])
            if len(ns) >= 3:
                Nn = np.asarray(ns)
                c, *_ = np.linalg.lstsq(Nn, Nn @ M0.V[v] - r, rcond=None)
                rho = max(rho, min(float(np.linalg.norm(c - M0.V[v])) + r, 10.0 * r))
    except Exception:   # noqa
        pass
    L = rho + (TAPER + 0.6) * r
    box = mf.Manifold.cube([2 * L, 2 * L, 2 * L]).translate((P - L).tolist())
    loc = A ^ box
    if loc.is_empty():
        return None
    Tl = csg.manifold_to_arrays(loc)[0]
    if len(Tl) > CORNER_MAX_TRIS:
        return None                                     # Radius zu gross fuer diese Stelle (Wuerfel erfasst zu viel Netz)
    reg = {}
    LAST['pseudo'] = LAST['near'] = 0
    tools = _make_tools(Tl, r, steps, min_deg, None, Tl, None, None, 0, reg, region=(P, L), corners_only=ball_only)
    balls = [t for t in tools if not reg[t[4]][2]]
    # nur die Kugelecke an der angeklickten Stelle
    balls = [t for t in balls if np.all(t[1] <= P + 0.75 * r) and np.all(t[2] >= P - 0.75 * r)]
    tools = [t for t in tools if reg[t[4]][2]] + balls
    if not tools or (ball_only and not balls):
        return None
    res = B
    add = [t[0] for t in tools if not t[3]]
    cut = [t[0] for t in tools if t[3]]
    if add:
        res = res + mf.Manifold.batch_boolean(add, mf.OpType.Add)
    if cut:
        res = res - mf.Manifold.batch_boolean(cut, mf.OpType.Add)
    try:
        n0 = max(1, len(B.decompose()))
        parts = res.decompose()
        if len(parts) > n0:
            parts = sorted(parts, key=lambda p_: -abs(p_.volume()))[:n0]
            res = mf.Manifold.compose(parts)
    except Exception:   # noqa
        pass
    if res.is_empty() or res.genus() != B.genus():
        return None
    # Pruefung im Wuerfel um die Ecke: keine neuen Falten/Spaene, nichts weiter als r vom Vorher
    try:
        from . import meshcheck
        big = mf.Manifold.cube([2 * L + 2 * r] * 3).translate((P - L - r).tolist())
        l0, l1 = B ^ big, res ^ big
        m0, m1 = l0.to_mesh(), l1.to_mesh()
        Va, Fa = np.asarray(m0.vert_properties)[:, :3], np.asarray(m0.tri_verts)
        Vb, Fb = np.asarray(m1.vert_properties)[:, :3], np.asarray(m1.tri_verts)
        nf = len(np.asarray(meshcheck.new_folds(Vb, Fb, Va, Fa)).reshape(-1, 3))
        # nur die neu entstandenen Punkte pruefen (der Rest des Ausschnitts ist unveraendert)
        ka = set(map(tuple, np.round(Va, 4).tolist()))
        new = np.asarray([tuple(q) not in ka for q in np.round(Vb, 4).tolist()], dtype=bool)
        far = len(meshcheck.far_points(Va[Fa], Vb[new], 1.05 * r + 0.02)) if new.any() else 0
        LAST['corner_bad'] = (nf, far)
        if nf or far:
            return None
    except Exception:   # noqa
        pass
    LAST.update(chains=len(reg), balls=len(balls), genus=(B.genus(), res.genus()))
    return res


def round_mesh(T, r, steps=8, min_deg=22.0, progress=None, colors=None, true_edges=None):
    """T: Dreiecke (n,3,3) in mm. -> (Manifold-Ergebnis, Info) oder None."""
    if not csg.HAVE_MANIFOLD:
        return None
    from . import meshcheck
    mf = csg._mf
    t0 = time.time()
    A = csg.manifold_from_arrays(np.asarray(T, dtype=np.float64), np.zeros(len(T), int))
    if A is None:
        return None
    A_base = A
    if PRE_SIMPLIFY > 0:
        # Mikrostufen der STL (0,01-mm-Streifen) zusammenfallen lassen - sonst Scheinkanten mit unsinnigen Querschnitten
        try:
            n_full = A.num_tri()
            A2 = A.simplify(PRE_SIMPLIFY)
            if A2.status() == mf.Error.NoError and not A2.is_empty() and A2.genus() == A.genus():
                A = A2
                # dichte Netze (Deformer: feine Dellen): die Kanten werden auf dem vereinfachten Netz gesucht, abgetragen wird
                # aber am unveraenderten Netz - sonst wuerde die ganze Verformung vergroebert (260000 -> 23000 Dreiecke)
                A_base = A2 if (n_full <= KEEP_MIN_TRIS or A2.num_tri() >= KEEP_RATIO * n_full) else A_base
        except Exception:   # noqa
            pass
    T = csg.manifold_to_arrays(A)[0]
    reg = {}                                            # Zugnummer -> (Netz, Punkte, Kanten)
    LAST['pseudo'] = 0
    LAST['near'] = 0
    if TWO_PASS:
        # 1. konkave Kanten auffuellen (Schliessen), 2. auf DIESEM Ergebnis die konvexen Kanten abtragen (Oeffnen): die Grate, an
        # denen sich zwei Fuellungen treffen (Rippenfuss) oder eine Fuellung endet, werden so mitgerundet - getrennt auf dem
        # Original berechnete Werkzeuge passten dort nicht zusammen (Splitter an gemischten Ecken)
        tools = _make_tools(T, r, steps, min_deg, true_edges, T, False, None, 0, reg)
        A1 = A
        if tools:
            try:
                A1 = A + mf.Manifold.batch_boolean([t[0] for t in tools], mf.OpType.Add)
                if A1.status() != mf.Error.NoError or A1.is_empty():
                    A1 = A
            except Exception:   # noqa
                A1 = A
        A1s = A1
        if A1 is not A and PRE_SIMPLIFY > 0:
            # Splitter der Vereinigung entfernen (sonst zerfallen die Zuege an flaechenlosen Dreiecken entlang der Kanten)
            try:
                A2 = A1.simplify(PRE_SIMPLIFY)
                if A2.status() == mf.Error.NoError and not A2.is_empty() and A2.genus() == A1.genus():
                    A1s = A2
            except Exception:   # noqa
                pass
        T1 = csg.manifold_to_arrays(A1s)[0] if A1 is not A else T
        boxes = [(t[1] - 0.05, t[2] + 0.05) for t in tools]
        tools = tools + _make_tools(T1, r, steps, min_deg, true_edges, T, True, boxes, len(reg), reg)
    else:
        tools = _make_tools(T, r, steps, min_deg, true_edges, T, None, None, 0, reg)
    chains = reg
    t1 = time.time()
    T0 = T
    try:
        n_parts0 = max(1, len(A.decompose()))
    except Exception:   # noqa
        n_parts0 = 1
    m0 = A.to_mesh()
    V0, I0 = np.asarray(m0.vert_properties)[:, :3], np.asarray(m0.tri_verts)

    def build(tl):
        res_ = A_base
        add = [t[0] for t in tl if not t[3]]
        cut = [t[0] for t in tl if t[3]]
        if add:
            res_ = res_ + mf.Manifold.batch_boolean(add, mf.OpType.Add)
        if cut:
            res_ = res_ - mf.Manifold.batch_boolean(cut, mf.OpType.Add)
        try:
            parts = res_.decompose()
            if len(parts) > n_parts0:
                # lose Spaene (duenne Reste eines Fuellwerkzeugs neben dem Koerper): nur so viele Teile behalten, wie das
                # Original hatte (die groessten), und keine Kruemel
                parts = sorted(parts, key=lambda p: -abs(p.volume()))[:n_parts0]
                keep = [p for p in parts if abs(p.volume()) >= 0.5 * r ** 3] or parts[:1]
                res_ = mf.Manifold.compose(keep)
        except Exception:   # noqa
            pass
        return res_

    def bad_points(res_):
        mm = res_.to_mesh()
        V, I = np.asarray(mm.vert_properties)[:, :3], np.asarray(mm.tri_verts)
        far = meshcheck.far_points(T0, V, 1.05 * r + 0.02)
        nf = np.asarray(meshcheck.new_folds(V, I, V0, I0)).reshape(-1, 3)
        return np.concatenate([V[far], nf]) if len(far) else nf

    dropped = []
    res = build(tools)
    # Topologie-Schutz: Rundung darf keine Loecher stechen/schliessen (Genus) - verantwortliche Zuege per Halbierung finden,
    # mit halbem Radius neu, sonst scharf lassen
    g0 = A.genus()

    def topo_ok(tl):
        if not tl:
            return True
        return build(tl).genus() == g0

    def culprits(tl):
        if topo_ok(tl):
            return []
        if len(tl) == 1:
            return tl
        h_ = len(tl) // 2
        a_, b_ = culprits(tl[:h_]), culprits(tl[h_:])
        return (a_ + b_) if (a_ or b_) else tl
    def local_bad(t):
        """Werkzeug allein in seiner Umgebung: aendert es dort den Genus (Loch gestochen/geschlossen)?"""
        lo, hi = t[1] - 0.5, t[2] + 0.5
        box = mf.Manifold.cube((hi - lo).tolist()).translate(lo.tolist())
        C = A ^ box
        if C.is_empty():
            return False
        g1 = C.genus()
        R = (C - t[0]) if t[3] else (C + (t[0] ^ box))
        try:
            parts = R.decompose()
            if len(parts) > 1:
                keep = [p for p in parts if abs(p.volume()) >= 0.5 * r ** 3]
                R = mf.Manifold.compose(keep) if keep else R
        except Exception:   # noqa
            pass
        return R.genus() != g1

    nbuild = [0]
    _topo_ok = topo_ok

    def topo_ok(tl):                                     # noqa: F811  (begrenzt)
        nbuild[0] += 1
        if nbuild[0] > TOPO_MAX_BUILDS:
            return False
        return _topo_ok(tl)
    if TOPO and res.genus() != g0:
        bad = [t for t in tools if local_bad(t)]
        if not bad:
            bad = culprits(tools)
        bad_ch = sorted({t[4] for t in bad})
        tools = [t for t in tools if t[4] not in bad_ch]
        for ci in bad_ch:
            M, pts, ks = chains[ci]
            if not ks:                                   # Kugelecke: einfach weglassen
                dropped.append(ci)
                continue
            conv = bool(M.convex[ks[0]])
            for rr in (0.5 * r, 0.25 * r):
                secs, _phi, places = _sections(M, pts, ks, rr, conv, steps)
                secs = _plausible(secs, places, rr, M)
                tl = [(k, lo, hi, conv, ci, rr) for k, lo, hi in _chain_tools(M, pts, ks, rr, conv, steps, secs=secs, places=places)]
                if tl and not any(local_bad(t) for t in tl):
                    tools = tools + tl
                    break
            else:
                dropped.append(ci)
        res = build(tools)
        if res.genus() != g0:
            # Wechselwirkung mehrerer Werkzeuge: Halbierung (begrenzt), Verursacher scharf lassen
            bad = culprits(tools)
            if bad and len(bad) < len(tools):
                bad_ch = {t[4] for t in bad}
                dropped.extend(sorted(bad_ch))
                tools = [t for t in tools if t[4] not in bad_ch]
                res = build(tools)
    LAST['topo_fixed'] = len(dropped)
    for _round in range(CHECK_ROUNDS):
        if not CHECK:
            break
        X = bad_points(res)
        if not len(X):
            break
        keep = []
        for t in tools:
            lo, hi = t[1] - 0.05, t[2] + 0.05
            if np.any(np.all((X >= lo) & (X <= hi), axis=1)):
                dropped.append(t)
            else:
                keep.append(t)
        if len(keep) == len(tools):
            break
        tools = keep
        res = build(tools)
    LAST['bad_left'] = len(bad_points(res)) if CHECK else -1
    LAST['dropped'] = len(dropped)
    LAST['genus'] = (g0, res.genus())
    cut = [t for t in tools if t[3]]
    add = [t for t in tools if not t[3]]
    LAST.update(chains=len(chains), cut=len(cut), add=len(add), t_tools=t1 - t0, t=time.time() - t0)
    return res
